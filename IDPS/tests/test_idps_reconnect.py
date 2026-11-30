"""Actual C client + C worker: late query response, reconnect and bypass evidence."""
import ctypes as ct
import hashlib
import json
import os
from pathlib import Path
import signal
import select
import socket
import struct
import subprocess
import time

import pytest

from IDPS.tests.test_idps_client_faults import native, Frame, Stats, frame
from IDPS.tests.test_idps_process import worker, policy_file, rows, packet, DEFINITION

ROOT = Path(__file__).resolve().parents[2]


def wait_until(condition, proc):
    deadline = time.monotonic() + 3
    while not condition():
        assert proc.poll() is None, proc.communicate()
        assert time.monotonic() < deadline, 'worker did not reach the test boundary'
        time.sleep(.001)


@pytest.fixture(scope='module')
def delayed_reply(tmp_path_factory):
    library = tmp_path_factory.mktemp('delay-reply') / 'delay.so'
    subprocess.run(['cc', '-shared', '-fPIC', '-Wall', '-Wextra', '-Werror',
                    str(ROOT / 'IDPS/tests/support/delay_idps_reply.c'), '-o', str(library)], check=True)
    return library


@pytest.mark.parametrize('repeat', range(5))
def test_timeout_reconnect_records_exactly_one_bypass_and_preserves_next_frame(
        native, worker, delayed_reply, tmp_path, repeat):
    # Without worker-side recovery the repeated sequence closes the new connection.
    policy = policy_file(tmp_path, [{'id': 'TEST', 'can_id': 0x100, 'dlc': 8,
        'mask': 'ff00000000000000', 'value': '1200000000000000'}], 'sil_test')
    endpoint = tmp_path / 'sensor.sock'
    proc = subprocess.Popen([str(worker), '--socket', str(endpoint), '--policy', str(policy),
        '--mode', 'enforce', '--output-dir', str(tmp_path/'result')],
        env={**os.environ, 'LD_PRELOAD': str(delayed_reply), 'IDPS_TEST_REPLY_GATE': str(tmp_path)},
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    client = None
    try:
        wait_until(endpoint.exists, proc)
        client = native.canidps_client_create(str(endpoint).encode(), 1, 20_000,
            hashlib.sha256(policy.read_bytes()).hexdigest().encode(), 1)
        assert client
        first = frame(1)
        first.definition_hash[:] = bytes.fromhex(DEFINITION)
        first.data[0] = 0x12
        assert native.canidps_client_decide(client, ct.byref(first)) == 3
        assert (tmp_path/'ready').exists(), 'delay was not reached in the real worker'
        assert native.canidps_client_applied(client, ct.byref(first), 0, 1) == 0
        (tmp_path/'release').touch()
        observations = tmp_path/'result/observations.jsonl'
        wait_until(lambda: any(r['bypassed'] for r in rows(observations)), proc)
        second = frame(2)
        second.definition_hash[:] = bytes.fromhex(DEFINITION)
        assert native.canidps_client_decide(client, ct.byref(second)) == 0
        assert native.canidps_client_applied(client, ct.byref(second), 0, 0) == 0
        applications = tmp_path/'result/applications.jsonl'
        wait_until(lambda: any(r['sequence'] == 2 for r in rows(applications)), proc)
        stats = Stats()
        native.canidps_client_get_stats(client, ct.byref(stats))
        assert (stats.queue_drops, stats.bypasses, stats.sent) == (0, 1, 2)
        native.canidps_client_destroy(client); client = None
        proc.send_signal(signal.SIGTERM)
        _, err = proc.communicate(timeout=3)
        assert proc.returncode == 0, err
        manifest = json.loads((tmp_path/'result/manifest.json').read_text())
        assert (manifest['frames'], manifest['protocol_errors'], manifest['unconfirmed'],
                manifest['sequence_gaps'], manifest['applied_drops']) == (2, 0, 0, 0, 0)
        bypass = [r for r in rows(observations) if r['bypassed']]
        assert len(bypass) == 1
        assert (bypass[0]['sequence'], bypass[0]['action']) == (1, 'forwarded')
        assert [r['sequence'] for r in rows(applications)] == [2]
    finally:
        (tmp_path/'release').touch()
        if client: native.canidps_client_destroy(client)
        if proc.poll() is None: proc.kill(); proc.communicate()


@pytest.mark.parametrize('change', ['no-bypass', 'data', 'timestamp', 'applied', 'drop', 'duplicate'])
def test_reconnect_exception_does_not_accept_other_replays(worker, tmp_path, change):
    policy = policy_file(tmp_path, [{'id': 'TEST', 'can_id': 0x100, 'dlc': 8,
        'mask': 'ff00000000000000', 'value': '1200000000000000'}], 'sil_test')
    endpoint = tmp_path/'sensor.sock'
    proc = subprocess.Popen([str(worker), '--socket', str(endpoint), '--policy', str(policy),
        '--mode', 'enforce', '--output-dir', str(tmp_path/'result')],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        wait_until(endpoint.exists, proc)
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as first:
            first.settimeout(3); first.connect(str(endpoint))
            first.send(packet(kind=2)); assert len(first.recv(56)) == 56
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as second:
            second.settimeout(3); second.connect(str(endpoint))
            recovery = bytearray(packet())
            recovery[39] = 0 if change == 'no-bypass' else 1
            if change == 'data': recovery[40] ^= 1
            if change == 'timestamp': recovery[23] ^= 1
            if change == 'applied': recovery[7] = 3
            if change == 'drop': recovery[33] = 2
            second.send(recovery)
            if change == 'duplicate': second.send(recovery)
            second.shutdown(socket.SHUT_WR)
            assert second.recv(56) == b''
        proc.send_signal(signal.SIGTERM)
        _, err = proc.communicate(timeout=3)
        assert proc.returncode == 0, err
        m = json.loads((tmp_path/'result/manifest.json').read_text())
        assert m['protocol_errors'] == 1 and m['frames'] == 1
        assert m['unconfirmed'] == (0 if change == 'duplicate' else 1)
        bypass = [r for r in rows(tmp_path/'result/observations.jsonl') if r['bypassed']]
        assert len(bypass) == (1 if change == 'duplicate' else 0)
    finally:
        if proc.poll() is None: proc.kill(); proc.communicate()


def test_new_pid_cannot_resolve_previous_process_query(worker, tmp_path):
    policy = policy_file(tmp_path, [{'id': 'TEST', 'can_id': 0x100, 'dlc': 8,
        'mask': 'ff00000000000000', 'value': '1200000000000000'}], 'sil_test')
    endpoint = tmp_path/'sensor.sock'
    proc = subprocess.Popen([str(worker), '--socket', str(endpoint), '--policy', str(policy),
        '--mode', 'enforce', '--output-dir', str(tmp_path/'result')],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        wait_until(endpoint.exists, proc)
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as first:
            first.settimeout(3); first.connect(str(endpoint))
            first.send(packet(kind=2)); assert len(first.recv(56)) == 56
        bypass = bytearray(packet()); bypass[39] = 1
        import sys
        subprocess.run([sys.executable, '-c',
            'import socket,sys; s=socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET); '
            's.settimeout(3); s.connect(sys.argv[1]); s.send(bytes.fromhex(sys.argv[2])); '
            's.shutdown(socket.SHUT_WR); assert s.recv(56)==b""',
            str(endpoint), bypass.hex()], check=True, timeout=5)
        proc.send_signal(signal.SIGTERM); _, err = proc.communicate(timeout=3)
        assert proc.returncode == 0, err
        m = json.loads((tmp_path/'result/manifest.json').read_text())
        assert (m['unconfirmed'], m['frames'], m['protocol_errors']) == (1, 2, 0)
    finally:
        if proc.poll() is None: proc.kill(); proc.communicate()


def test_unread_late_reply_disconnect_is_not_a_protocol_error(worker, tmp_path):
    policy = policy_file(tmp_path, [{'id': 'TEST', 'can_id': 0x100, 'dlc': 8,
        'mask': 'ff00000000000000', 'value': '1200000000000000'}], 'sil_test')
    endpoint = tmp_path/'sensor.sock'
    proc = subprocess.Popen([str(worker), '--socket', str(endpoint), '--policy', str(policy),
        '--mode', 'enforce', '--output-dir', str(tmp_path/'result')],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        wait_until(endpoint.exists, proc)
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as first:
            first.settimeout(3); first.connect(str(endpoint)); first.send(packet(kind=2))
            assert select.select([first], [], [], 3)[0]
            # Closing with unread reply can make the worker recv return ECONNRESET.
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as second:
            second.settimeout(3); second.connect(str(endpoint))
            bypass = bytearray(packet()); bypass[39] = 1; second.send(bypass)
            second.shutdown(socket.SHUT_WR); assert second.recv(56) == b''
        proc.send_signal(signal.SIGTERM); _, err = proc.communicate(timeout=3)
        assert proc.returncode == 0, err
        m = json.loads((tmp_path/'result/manifest.json').read_text())
        assert (m['frames'], m['protocol_errors'], m['unconfirmed']) == (1, 0, 0)
    finally:
        if proc.poll() is None: proc.kill(); proc.communicate()


@pytest.mark.parametrize('malformed', [False, True])
def test_failed_first_reconnect_cannot_recover_on_later_connection(worker, tmp_path, malformed):
    policy = policy_file(tmp_path, [{'id': 'TEST', 'can_id': 0x100, 'dlc': 8,
        'mask': 'ff00000000000000', 'value': '1200000000000000'}], 'sil_test')
    endpoint = tmp_path/'sensor.sock'
    proc = subprocess.Popen([str(worker), '--socket', str(endpoint), '--policy', str(policy),
        '--mode', 'enforce', '--output-dir', str(tmp_path/'result')],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        wait_until(endpoint.exists, proc)
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as first:
            first.settimeout(3); first.connect(str(endpoint)); first.send(packet(kind=2))
            assert len(first.recv(56)) == 56
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as failed:
            failed.settimeout(3); failed.connect(str(endpoint))
            if malformed: failed.send(b'invalid packet')
            failed.shutdown(socket.SHUT_WR); assert failed.recv(56) == b''
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as later:
            later.settimeout(3); later.connect(str(endpoint))
            bypass = bytearray(packet()); bypass[39] = 1; later.send(bypass)
            later.shutdown(socket.SHUT_WR); assert later.recv(56) == b''
        proc.send_signal(signal.SIGTERM); _, err = proc.communicate(timeout=3)
        assert proc.returncode == 0, err
        m = json.loads((tmp_path/'result/manifest.json').read_text())
        assert (m['frames'], m['unconfirmed'], m['protocol_errors']) == (1, 1, 2 if malformed else 1)
        assert not any(r['bypassed'] for r in rows(tmp_path/'result/observations.jsonl'))
    finally:
        if proc.poll() is None: proc.kill(); proc.communicate()

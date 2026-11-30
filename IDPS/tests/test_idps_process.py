"""Native live-policy execution: literal packets and real local sockets."""
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEFINITION = '42' * 32  # Explicit synthetic SIL identity, never a deployment default.

@pytest.fixture(scope='module')
def worker(tmp_path_factory):
    build = tmp_path_factory.mktemp('idps-build')
    subprocess.run(['cmake', '-S', str(ROOT / 'IDPS'), '-B', str(build)], check=True, capture_output=True)
    result = subprocess.run(['cmake', '--build', str(build), '--target', 'canidpsd'], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return build / 'canidpsd'

def policy_file(folder, rules=(), purpose='observation'):
    p = folder / 'policy.json'
    p.write_text(json.dumps({'schema_version': 1, 'kind': 'registered_frame_patterns',
                            'definition_sha256': DEFINITION, 'purpose': purpose, 'rules': list(rules)}))
    return p

def packet(sequence=1, kind=1, status=0, action=0, identity=DEFINITION, dlc=8, data=b'\x12' + bytes(7)):
    return struct.pack('!4sHHQQIIBB5xB8s32s16s', b'CIDP', 1, kind, sequence,
                       sequence * 10_000_000, 0x100, status, dlc, action, 0, data,
                       bytes.fromhex(identity), b'vxcan_gw')

def start(worker, folder, policy, mode='observe'):
    with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as local:
        try:local.bind(str(folder/'permission-probe.sock'))
        except PermissionError:pytest.skip('sandbox prohibits UNIX bind; run the CAN test environment')
    endpoint = folder / 'sensor.sock'
    proc = subprocess.Popen([str(worker), '--socket', str(endpoint), '--policy', str(policy),
                             '--mode', mode, '--output-dir', str(folder / 'result'), '--once'],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    for _ in range(200):
        if endpoint.exists() or proc.poll() is not None:
            break
        time.sleep(.005)
    assert endpoint.exists(), proc.communicate(timeout=3)
    client = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    client.settimeout(2)
    client.connect(str(endpoint))
    return proc, client

def finish(proc, client):
    client.close()
    out, err = proc.communicate(timeout=3)
    assert proc.returncode == 0, (out, err)

def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]

def test_observe_preserves_rejected_frames_and_sequence_gap(worker, tmp_path):
    p = policy_file(tmp_path)
    proc, client = start(worker, tmp_path, p)
    client.send(packet(status=3, action=1, dlc=255))
    client.send(packet(sequence=3))
    finish(proc, client)
    manifest = json.loads((tmp_path / 'result/manifest.json').read_text())
    assert manifest['frames'] == 2
    assert manifest['sequence_gaps'] == 1
    assert manifest['status'] == 'incomplete'
    assert manifest['prevention_enabled'] is False
    obs = rows(tmp_path / 'result/observations.jsonl')
    assert obs[0]['dlc'] == 255 and obs[0]['validation_status'] == 3
    assert rows(tmp_path / 'result/ids-events.jsonl')[0]['rule_id'] == 'GATEWAY_INPUT_REJECTED'

def test_registered_test_pattern_and_actual_application_are_separate(worker, tmp_path):
    p = policy_file(tmp_path, [{'id': 'SYNTHETIC_PATTERN', 'can_id': 0x100, 'dlc': 8,
                             'mask': 'ff00000000000000', 'value': '1200000000000000'}], 'sil_test')
    proc, client = start(worker, tmp_path, p, 'enforce')
    client.send(packet(kind=2))
    reply = client.recv(1024)
    assert len(reply) == 56
    magic, version, reserved, seq, verdict, zero, digest = struct.unpack('!4sHHQII32s', reply)
    assert (magic, version, reserved, seq, verdict, zero) == (b'CIDP', 1, 0, 1, 1, 0)
    assert digest.hex() == hashlib.sha256(p.read_bytes()).hexdigest()
    client.send(packet(kind=3, action=2))
    finish(proc, client)
    manifest = json.loads((tmp_path / 'result/manifest.json').read_text())
    assert manifest['status'] == 'complete' and manifest['frames'] == 1
    assert manifest['candidates'] == 1 and manifest['applied_drops'] == 1
    assert rows(tmp_path / 'result/applications.jsonl')[0]['action'] == 'idps_drop'

def test_missing_application_ack_is_not_reported_as_success(worker, tmp_path):
    p = policy_file(tmp_path, [{'id': 'TEST', 'can_id': 0x100, 'dlc': 8,
                             'mask': 'ff00000000000000', 'value': '1200000000000000'}], 'sil_test')
    proc, client = start(worker, tmp_path, p, 'enforce')
    client.send(packet(kind=2))
    client.recv(1024)
    finish(proc, client)
    m = json.loads((tmp_path / 'result/manifest.json').read_text())
    assert m['status'] == 'incomplete' and m['unconfirmed'] == 1 and m['applied_drops'] == 0

def test_wrong_definition_is_rejected(worker, tmp_path):
    p = policy_file(tmp_path)
    proc, client = start(worker, tmp_path, p)
    client.send(packet(identity='00' * 32))
    finish(proc, client)
    m = json.loads((tmp_path / 'result/manifest.json').read_text())
    assert m['frames'] == 0 and m['protocol_errors'] == 1 and m['status'] == 'incomplete'

def test_missing_initial_coverage_is_not_complete(worker,tmp_path):
    p=policy_file(tmp_path)
    proc,client=start(worker,tmp_path,p)
    client.send(packet(sequence=100))
    finish(proc,client)
    m=json.loads((tmp_path/'result/manifest.json').read_text())
    assert m['sequence_gaps']==99 and m['status']=='incomplete'

@pytest.mark.parametrize('document',[[],123,'text',None])
def test_non_object_policy_is_controlled_rejection(worker,tmp_path,document):
    p=tmp_path/'bad.json';p.write_text(json.dumps(document))
    result=subprocess.run([str(worker),'--socket',str(tmp_path/'sensor'),'--policy',str(p),
        '--mode','observe','--output-dir',str(tmp_path/'result')],capture_output=True)
    assert result.returncode==2  # Never SIGABRT from an object-only JSON API.

@pytest.mark.parametrize('mode,purpose,rules', [('enforce', 'observation', []),
    ('enforce', 'sil_test', []), ('observe', 'unknown', [])])
def test_invalid_policy_cannot_activate(worker, tmp_path, mode, purpose, rules):
    p = policy_file(tmp_path, rules, purpose)
    result = subprocess.run([str(worker), '--socket', str(tmp_path / 's'), '--policy', str(p),
                             '--mode', mode, '--output-dir', str(tmp_path / 'r')], capture_output=True)
    assert result.returncode != 0
    assert not (tmp_path / 's').exists()

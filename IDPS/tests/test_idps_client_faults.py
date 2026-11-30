"""Real C client and controlled local peers; no Python detector in runtime."""
import ctypes as ct
from pathlib import Path
import socket
import struct
import subprocess
import threading

import pytest

ROOT = Path(__file__).resolve().parents[2]
HASH = '11' * 32

class Frame(ct.Structure):
    _fields_ = [('sequence', ct.c_uint64), ('timestamp_ns', ct.c_uint64),
                ('can_id', ct.c_uint32), ('status', ct.c_uint32),
                ('dlc', ct.c_uint8), ('data', ct.c_uint8 * 8),
                ('definition_hash', ct.c_uint8 * 32), ('interface_name', ct.c_char * 16)]

class Stats(ct.Structure):
    _fields_ = [(x, ct.c_uint64) for x in (
        'observations', 'sent', 'queue_drops', 'failures', 'queries',
        'bypasses', 'drop_candidates', 'ack_failures', 'max_query_ns')]

@pytest.fixture(scope='module')
def native(tmp_path_factory):
    target = tmp_path_factory.mktemp('client-build') / 'client.so'
    subprocess.run(['cc', '-shared', '-fPIC', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-I', str(ROOT/'IDPS/include'), str(ROOT/'IDPS/src/idps_client.c'),
                    str(ROOT/'IDPS/src/idps_wire.c'), '-o', str(target)], check=True)
    lib = ct.CDLL(str(target))
    lib.canidps_client_create.argtypes = [ct.c_char_p, ct.c_int, ct.c_uint64, ct.c_char_p, ct.c_int]
    lib.canidps_client_create.restype = ct.c_void_p
    lib.canidps_client_decide.argtypes = [ct.c_void_p, ct.POINTER(Frame)]
    lib.canidps_client_decide.restype = ct.c_uint
    lib.canidps_client_applied.argtypes = [ct.c_void_p, ct.POINTER(Frame), ct.c_uint, ct.c_int]
    lib.canidps_client_applied.restype = ct.c_int
    lib.canidps_client_get_stats.argtypes = [ct.c_void_p, ct.POINTER(Stats)]
    lib.canidps_client_destroy.argtypes = [ct.c_void_p]
    return lib

@pytest.fixture
def listener(tmp_path):
    endpoint = tmp_path/'peer.sock'
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as server:
        try:
            server.bind(str(endpoint))
        except PermissionError:
            pytest.skip('sandbox prohibits UNIX bind; execute in the CAN test environment')
        endpoint.chmod(0o600)
        server.listen(2)
        server.settimeout(3)
        yield server, str(endpoint).encode()

def frame(seq):
    f = Frame(sequence=seq, timestamp_ns=seq*10_000_000, can_id=0x100, dlc=8)
    f.interface_name = b'vxcan_gw'
    return f

def reply(seq, verdict=0, digest=HASH):
    return struct.pack('!4sHHQII32s', b'CIDP', 1, 0, seq, verdict, 0, bytes.fromhex(digest))

def actor(fn):
    errors = []
    def run():
        try: fn()
        except BaseException as exc: errors.append(exc)
    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    return thread, errors

def joined(task):
    thread, errors = task
    thread.join(4)
    assert not thread.is_alive(), 'peer did not finish'
    assert not errors, errors

@pytest.mark.parametrize('timeout,accepted', [(0, False), (1, True), (20_000, True),
    (20_001, False), ((1 << 64)-1, False)])
def test_explicit_sil_timeout_range(native, tmp_path, timeout, accepted):
    client = native.canidps_client_create(str(tmp_path/'peer.sock').encode(), 1, timeout, HASH.encode(), 1)
    try:
        assert bool(client) is accepted
    finally:
        if client: native.canidps_client_destroy(client)

def test_timeout_late_drop_is_not_applied_after_reconnect(native, listener):
    server, path = listener
    release = threading.Event()
    late_finished = threading.Event()
    def peer():
        with server.accept()[0] as conn:
            conn.settimeout(3)
            assert struct.unpack('!Q', conn.recv(96)[8:16])[0] == 1
            assert release.wait(3)
            try: conn.send(reply(1, verdict=1))
            except (BrokenPipeError, ConnectionResetError): pass
        late_finished.set()
        with server.accept()[0] as conn:
            conn.settimeout(3)
            assert struct.unpack('!Q', conn.recv(96)[8:16])[0] == 2
            conn.send(reply(2))
            ack = conn.recv(96)
            assert struct.unpack('!H', ack[6:8])[0] == 3 and ack[33] == 0
    task = actor(peer)
    client = native.canidps_client_create(path, 1, 20_000, HASH.encode(), 1)
    assert client
    try:
        assert native.canidps_client_decide(client, ct.byref(frame(1))) == 3
        release.set()
        assert late_finished.wait(3)
        f = frame(2)
        assert native.canidps_client_decide(client, ct.byref(f)) == 0
        assert native.canidps_client_applied(client, ct.byref(f), 0, 0) == 0
        stats = Stats(); native.canidps_client_get_stats(client, ct.byref(stats))
        assert stats.queries == 2 and stats.bypasses == 1 and stats.drop_candidates == 0
        joined(task)
    finally:
        release.set()
        native.canidps_client_destroy(client)

@pytest.mark.parametrize('seq,digest', [(2, HASH), (1, '22'*32)])
def test_wrong_sequence_or_policy_never_becomes_drop(native, listener, seq, digest):
    server, path = listener
    def peer():
        with server.accept()[0] as conn:
            conn.settimeout(3)
            assert len(conn.recv(96)) == 96
            conn.send(reply(seq, 1, digest))
    task = actor(peer)
    client = native.canidps_client_create(path, 1, 20_000, HASH.encode(), 0)
    assert client
    try:
        assert native.canidps_client_decide(client, ct.byref(frame(1))) == 3
        stats = Stats(); native.canidps_client_get_stats(client, ct.byref(stats))
        assert stats.bypasses == 1 and stats.drop_candidates == 0
        joined(task)
    finally:
        native.canidps_client_destroy(client)

def test_observer_full_queue_reports_loss_without_waiting_for_reader(native, listener):
    server, path = listener
    client = native.canidps_client_create(path, 0, 0, None, 0)
    assert client
    try:
        assert native.canidps_client_applied(client, ct.byref(frame(1)), 0, 0) == 0
        with server.accept()[0]:  # Deliberately do not read: bounded socket queue must fill.
            for seq in range(2, 10_001):
                if native.canidps_client_applied(client, ct.byref(frame(seq)), 0, 0) < 0:
                    break
            else: pytest.fail('pressure fixture never filled the peer queue')
            stats = Stats(); native.canidps_client_get_stats(client, ct.byref(stats))
            assert stats.queue_drops == 1 and stats.sent == seq-1
            assert stats.observations == seq and stats.failures == 1
    finally:
        native.canidps_client_destroy(client)

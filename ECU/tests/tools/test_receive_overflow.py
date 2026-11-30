"""Real kernel receive overflow while the actual C client waits for a stopped peer.

UDP carries Classical CAN bytes to exercise the same socket ancillary parser
without creating interfaces. Actual vxcan verification is separate.
"""
import json
from pathlib import Path
import socket
import struct
import subprocess
import threading

ROOT = Path(__file__).resolve().parents[3]


def test_worker_stall_reports_wait_and_kernel_drops(tmp_path):
    executable = tmp_path/'receive-probe'
    client = tmp_path/'client.o'; wire = tmp_path/'wire.o'
    for source, target in [('idps_client.c', client), ('idps_wire.c', wire)]:
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-c',
            '-I', str(ROOT/'IDPS/include'), str(ROOT/'IDPS/src'/source), '-o', str(target)], check=True)
    # The probe's overflow mode uses the real CanReceive and client; remove unused
    # cache-mode sections at link time rather than replacing production code.
    subprocess.run(['c++', '-std=c++20', '-Wall', '-Wextra', '-Werror',
        '-ffunction-sections', '-Wl,--gc-sections', '-I', str(ROOT/'ECU/src/gateway'),
        '-I', str(ROOT/'ECU/tests/unit'), '-I', str(ROOT/'ECU/src/common/include'),
        '-I', str(ROOT/'IDPS/include'), '-I', str(ROOT/'build/generated'),
        str(ROOT/'ECU/tests/unit/test_can_receive.cpp'), str(client), str(wire),
        str(ROOT/'build/libsil_gateway.a'), str(ROOT/'build/libsil_can.a'),
        '-pthread', '-o', str(executable)], check=True)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as rx, \
         socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx, \
         socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as peer:
        rx.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        rx.bind(('127.0.0.1', 0))
        endpoint = tmp_path/'peer.sock'
        peer.bind(str(endpoint)); endpoint.chmod(0o600);peer.listen(1);peer.settimeout(3)
        query_seen = threading.Event(); release = threading.Event(); errors = []
        def stopped_worker():
            try:
                with peer.accept()[0] as connection:
                    connection.settimeout(3)
                    assert len(connection.recv(96)) == 96
                    query_seen.set()
                    assert release.wait(3)
            except BaseException as error: errors.append(error)
        thread = threading.Thread(target=stopped_worker, daemon=True);thread.start()
        proc = subprocess.Popen([str(executable), 'overflow', str(rx.fileno()), str(endpoint), '11'*32],
            pass_fds=[rx.fileno()], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            assert proc.stdout.readline().strip() == 'READY'
            normal = struct.pack('=IB3x8s', 0x100, 8, bytes(8))
            tx.sendto(normal, rx.getsockname()); assert query_seen.wait(3)
            for _ in range(200): tx.sendto(normal, rx.getsockname())
            assert proc.stdout.readline().strip() == 'DRAINED'
            marker = struct.pack('=IB3x8s', 0x7ff, 8, bytes(8))
            for _ in range(2): tx.sendto(marker, rx.getsockname())
            stdout, stderr = proc.communicate(timeout=3)
            assert proc.returncode == 0, (stdout, stderr)
            report = next(json.loads(row) for row in stdout.splitlines() if row.startswith('{'))
            (tmp_path/'report.json').write_text(json.dumps(report, indent=2))
            assert report['kernel_rx_drops'] > 0
            assert report['received'] + report['kernel_rx_drops'] == 203
            assert 20_000_000 <= report['max_query_ns'] < 1_000_000_000
        finally:
            release.set();thread.join(3)
            if proc.poll() is None:proc.kill();proc.communicate()
        assert not errors and not thread.is_alive(), errors

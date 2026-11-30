"""Kernel ingress timestamp + real validator/client/cache with a 15ms ALLOW peer.

UDP transports Classical CAN bytes only for this non-root queue regression.
It does not claim physical CAN validation.
"""
from pathlib import Path
import socket
import struct
import subprocess
import threading
import time

ROOT=Path(__file__).resolve().parents[3]


def test_queued_10ms_frames_stay_stale_under_15ms_allow(tmp_path):
    import sys
    sys.path.insert(0,str(ROOT/'tools'))
    from sil_can import codec,definitions
    defs=definitions.load()
    pdu=next(p for p in defs.pdus if p.can_id==0x100)
    values={s.name:min(max(0,s.raw_min),s.raw_max) for s in pdu.signals}
    values.update(rpm=1000,coolant=900,ignition_on=1)
    digest='11'*32
    endpoint=tmp_path/'peer.sock'
    errors=[]
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as rx, socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as tx, socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as server:
        rx.bind(('127.0.0.1',0));server.bind(str(endpoint));endpoint.chmod(0o600);server.listen(1);server.settimeout(3)
        def peer():
            try:
                with server.accept()[0] as conn:
                    conn.settimeout(3)
                    for seq in range(1,17):
                        query=conn.recv(96)
                        assert len(query)==96 and struct.unpack('!Q',query[8:16])[0]==seq
                        time.sleep(.015)
                        conn.send(struct.pack('!4sHHQII32s',b'CIDP',1,0,seq,0,0,bytes.fromhex(digest)))
                        ack=conn.recv(96)
                        assert len(ack)==96 and struct.unpack('!H',ack[6:8])[0]==3
            except BaseException as exc:errors.append(exc)
        worker=threading.Thread(target=peer,daemon=True);worker.start()
        proc=subprocess.Popen([str(ROOT/'build/test_can_receive'),str(rx.fileno()),str(endpoint),digest],
            pass_fds=[rx.fileno()],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            assert proc.stdout.readline().strip()=='READY'
            start=time.monotonic()
            for counter in range(16):
                target=start+counter*.010
                time.sleep(max(0,target-time.monotonic()))
                data=codec.encode(defs,pdu,values,counter)
                tx.sendto(struct.pack('=IB3x8s',0x100,8,data),rx.getsockname())
            stdout,stderr=proc.communicate(timeout=5)
            assert proc.returncode==0,(stdout,stderr)
            worker.join(3)
            assert not worker.is_alive() and not errors,errors
        finally:
            if proc.poll() is None:proc.kill();proc.communicate()


def test_engine_probe_joins_kernel_data_receive_list():
    # Catch an error-filter subscription that starves normal 0x100 input.
    # No interface creation or transmission; all-device receive registration only.
    import importlib.util
    from collections import Counter
    spec=importlib.util.spec_from_file_location('backlog_probe',ROOT/'ECU/tests/integration/idps_receive_backlog.py')
    probe=importlib.util.module_from_spec(spec);spec.loader.exec_module(probe)
    def rows(name):
        return Counter(line for line in (Path('/proc/net/can')/name).read_text().splitlines()
                       if line.split() and line.split()[0]=='any' and len(line.split())>=3)
    with socket.socket(socket.AF_CAN,socket.SOCK_RAW,socket.CAN_RAW) as receiver:
        # Socket creation can autoload CAN modules on a freshly booted host.
        before=rows('rcvlist_sff')
        probe.configure_engine_filter(receiver)
        receiver.bind(('',))
        added=list((rows('rcvlist_sff')-before).elements())
        assert any(line.split()[1].lower()=='100' for line in added), {
            'new_data_subscriptions':added,
            'error_subscriptions':Path('/proc/net/can/rcvlist_err').read_text()}

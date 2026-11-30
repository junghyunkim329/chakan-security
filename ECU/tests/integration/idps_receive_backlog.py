"""Controlled 15ms ALLOW peer and native ingress/cache probe in owned CAN test namespace.

Test fixture only. The parent runner owns/checks interfaces and sends bounded frames.
"""
import argparse
from pathlib import Path
import socket
import struct
import subprocess
import threading
import time

ROOT=Path(__file__).resolve().parents[3]


def configure_engine_filter(receiver):
    # CAN_ERR_FLAG in can_mask selects the kernel error-only receive list.
    # Subscribe to the standard data ID using the official SFF filter flags.
    mask=socket.CAN_EFF_FLAG | socket.CAN_RTR_FLAG | socket.CAN_SFF_MASK
    receiver.setsockopt(socket.SOL_CAN_RAW,socket.CAN_RAW_FILTER,struct.pack("=II",0x100,mask))


def main(iface,output):
    errors=[];endpoint=output/'peer.sock';digest='11'*32
    with socket.socket(socket.AF_CAN,socket.SOCK_RAW,socket.CAN_RAW) as rx, socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as server:
        configure_engine_filter(rx)
        rx.bind((iface,));server.bind(str(endpoint));endpoint.chmod(0o600);server.listen(1);server.settimeout(5)
        def peer():
            try:
                with server.accept()[0] as conn:
                    conn.settimeout(5)
                    for seq in range(1,17):
                        query=conn.recv(96)
                        assert len(query)==96 and struct.unpack('!Q',query[8:16])[0]==seq
                        time.sleep(.015)
                        conn.send(struct.pack('!4sHHQII32s',b'CIDP',1,0,seq,0,0,bytes.fromhex(digest)))
                        ack=conn.recv(96)
                        assert len(ack)==96 and struct.unpack('!H',ack[6:8])[0]==3
            except BaseException as exc:errors.append(repr(exc))
        thread=threading.Thread(target=peer,daemon=True);thread.start()
        proc=subprocess.Popen([str(ROOT/'build/test_can_receive'),str(rx.fileno()),str(endpoint),digest],
            pass_fds=[rx.fileno()],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            assert proc.stdout.readline().strip()=='READY'
            (output/'ready').touch()
            stdout,stderr=proc.communicate(timeout=5)
            (output/'native.stdout').write_text(stdout);(output/'native.stderr').write_text(stderr)
            thread.join(5)
            assert proc.returncode==0,(stdout,stderr)
            assert not thread.is_alive() and not errors,errors
        finally:
            if proc.poll() is None:proc.kill();proc.communicate()
    return 0

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--iface',required=True);parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args();raise SystemExit(main(args.iface,args.output))

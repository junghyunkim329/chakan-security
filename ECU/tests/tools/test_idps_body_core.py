"""Native worker -> actual Gateway cache/BodyControl decision, no root needed."""
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import time

import pytest

ROOT=Path(__file__).resolve().parents[3]


def test_registered_drop_preserves_freshness_boundary_and_body_recovery(tmp_path):
    driver=ROOT/'build/test_idps_adapter'
    worker=ROOT/'IDPS/build/canidpsd'
    assert driver.is_file() and worker.is_file(), 'Build the ECU and IDPS targets first'
    with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as probe:
        try:probe.bind(str(tmp_path/'permission-probe'))
        except PermissionError:pytest.skip('sandbox prohibits local bind; execute without sandbox restrictions')
    definition=subprocess.check_output([str(driver),'--definition'],text=True).strip()
    policy=tmp_path/'policy.json'
    policy.write_text(json.dumps({'schema_version':1,'kind':'registered_frame_patterns','definition_sha256':definition,
        'purpose':'sil_test','rules':[{'id':'TEST_ONLY_RPM_7000','can_id':256,'dlc':8,
        'mask':'ffff000000000000','value':'1b58000000000000'}]}))
    endpoint=tmp_path/'worker.sock'
    proc=subprocess.Popen([str(worker),'--socket',str(endpoint),'--policy',str(policy),'--mode','enforce',
        '--output-dir',str(tmp_path/'result'),'--once'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        deadline=time.monotonic()+3
        while not endpoint.exists() and proc.poll() is None and time.monotonic()<deadline:time.sleep(.005)
        assert endpoint.exists(),proc.communicate(timeout=3)
        result=subprocess.run([str(driver),str(endpoint),hashlib.sha256(policy.read_bytes()).hexdigest()],
            capture_output=True,text=True,timeout=10)
        assert result.returncode==0,(result.stdout,result.stderr)
        out,err=proc.communicate(timeout=3)
        assert proc.returncode==0,(out,err)
        manifest=json.loads((tmp_path/'result/manifest.json').read_text())
        assert manifest['status']=='complete' and manifest['frames']==3
        assert manifest['candidates']==manifest['applied_drops']==1
        applications=[json.loads(x) for x in (tmp_path/'result/applications.jsonl').read_text().splitlines()]
        assert [x['action'] for x in applications]==['forwarded','idps_drop','forwarded']
        assert [x['sequence'] for x in applications]==[1,2,3]
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:proc.communicate(timeout=3)
            except subprocess.TimeoutExpired:proc.kill();proc.communicate(timeout=3)

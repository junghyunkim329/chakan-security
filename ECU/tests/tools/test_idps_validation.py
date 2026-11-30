"""Verdict regression without privileged namespace dependencies."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('idps_validation_test',ROOT/'ECU/tests/integration/idps_validation.py')
validation=importlib.util.module_from_spec(spec);spec.loader.exec_module(validation)


def test_failed_full_duration_run_does_not_qualify(monkeypatch,tmp_path):
    out=tmp_path/'normal';out.mkdir();(out/'worker').mkdir()
    report={'component':'gateway','frames_read':80,'timestamp_errors':0,'idps':{'blocked_frames':0,'bypasses':0,'queue_drops':0,'ack_failures':0,
        'observations':80,'sent':80}}
    (out/'gateway.stdout').write_text(json.dumps(report))
    (out/'consumer.stdout').write_text('{}')
    (out/'worker/manifest.json').write_text(json.dumps({'status':'complete','frames':80,'candidates':0,'applied_drops':0}))
    proc=SimpleNamespace(returncode=0,poll=lambda:0,wait=lambda **kwargs:0)
    # Privileged launch is replaced at the boundary; verdict construction runs unchanged.
    monkeypatch.setattr(validation,'prepare',lambda *args:(out,None,None,None,lambda:proc,lambda duration:proc,None))
    def failed_evaluation(*args):raise RuntimeError('actual SOME/IP evaluator failed')
    c=SimpleNamespace(root=ROOT,run_id='test',veh='unused',ap='unused',vif='unused',
        launch=lambda *args:proc,stop=lambda p:None,run=failed_evaluation)
    result=validation.normal(c,'enforce',1800)
    assert result['passed'] is False
    assert result['long_run_qualified'] is False

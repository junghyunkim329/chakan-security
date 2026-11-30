"""Owned-vxcan fault fixtures and production normal flow, invoked by idps_can.py.

Fixture durations and the registered pattern are SIL test inputs, not OEM values.
BodyControl here covers the native decision/cache boundary; remote principal,
SOME/IP and LIN actuator confirmation remain a separately reported boundary.
"""
import hashlib
import json
import os
from pathlib import Path
import signal
import time
from datetime import datetime
from zoneinfo import ZoneInfo


def last_report(path):
    rows=[]
    for line in path.read_text().splitlines():
        try: value=json.loads(line)
        except json.JSONDecodeError: continue
        if value.get('component')=='gateway':rows.append(value)
    if not rows:raise RuntimeError(f'No Gateway report: {path}')
    return rows[-1]


def prepare(c,name,mode,recovery='restart'):
    out=c.out/name;out.mkdir();os.chown(out,c.user.pw_uid,c.user.pw_gid)
    local=c.runtime/name;local.mkdir(mode=0o700);os.chown(local,c.user.pw_uid,c.user.pw_gid)
    policy=out/'policy.json';policy.write_bytes((c.out/'enforce/policy.json').read_bytes())
    config=json.loads((c.root/'config/vsomeip/gateway.json').read_text())
    config['network']=f'idps-{c.run_id}-{name}';config['logging']['console']='false'
    conf=out/'vsomeip.json';conf.write_text(json.dumps(config))
    sock=local/'decision.sock'
    def worker(folder='worker',once=True):
        command=[c.root/'IDPS/build/canidpsd','--socket',sock,'--policy',policy,'--mode',mode,'--output-dir',out/folder]
        if once:command+=['--once']
        p=c.launch(c.gw,command,out/(folder+'-process'))
        c.wait(sock.exists,p,'worker');return p
    def gateway(duration):
        command=['env',f'VSOMEIP_CONFIGURATION={conf}',c.root/'build/vehicle_gateway','--iface',c.cif,
                 '--duration-s',str(duration),'--idps-socket',sock,'--idps-mode',mode,
                 '--idps-recovery',recovery,'--idps-marker',c.marker,'--idps-run-id',c.run_id]
        if mode=='enforce':command+=['--idps-timeout-us',str(c.timeout_us),'--idps-policy-sha256',hashlib.sha256(policy.read_bytes()).hexdigest()]
        p=c.launch(c.gw,command,out/'gateway')
        c.wait(lambda:'[gateway] start iface=' in (out/'gateway.stderr').read_text(),p,'Gateway')
        return p
    def inject(counter,rpm,label,rounds=10,interval=.02):
        c.run('ip','netns','exec',c.veh,'python3','-I',c.inject_script,'--inject',c.vif,str(counter),str(rpm),
              out/(label+'-labels.jsonl'),c.tx_marker,c.run_id,str(rounds),str(interval))
    return out,sock,policy,conf,worker,gateway,inject


def faults(c,repeat):
    results=[]
    for kind in ['worker_delayed','worker_reconnect','observer_saturated']:
        name=f'{kind}-r{repeat}'
        print(f'[CAN IDPS extended] {name}',flush=True)
        mode='observe' if kind=='observer_saturated' else 'enforce'
        recovery='reconnect' if kind!='worker_delayed' else 'restart'
        out,sock,policy,conf,start_worker,start_gateway,inject=prepare(c,name,mode,recovery)
        worker=start_worker(once=kind!='observer_saturated');gateway=start_gateway(10)
        inject(0,1000,'normal')
        fault={'kind':name,'started_monotonic_ns':time.monotonic_ns()}
        if kind=='worker_reconnect':
            c.stop(worker,abrupt=True)
            inject(10,7000,'unavailable')
            if gateway.poll() is not None:raise RuntimeError('Gateway exited before recovery')
            # This path was created by this runner and the owning process is dead.
            sock.unlink(missing_ok=True)
            worker=start_worker('worker-restarted')
            inject(20,1000,'recovered-normal');inject(30,7000,'recovered-pattern')
        else:
            os.killpg(worker.pid,signal.SIGSTOP)
            if kind=='observer_saturated':inject(10,1000,'pressure',1000,.005)
            else:inject(10,7000,'delayed')
            fault['resumed_monotonic_ns']=time.monotonic_ns()
            os.killpg(worker.pid,signal.SIGCONT)
            if kind=='observer_saturated':
                c.wait(lambda:len((out/'worker/observations.jsonl').read_text().splitlines())>40,worker,'resumed observer')
                inject(1010,1000,'after-pressure')
        fault['gateway_alive_after_fault']=gateway.poll() is None
        (out/'fault.json').write_text(json.dumps(fault,indent=2))
        gateway.wait(timeout=15)
        if worker.poll() is None:c.stop(worker)
        report=last_report(out/'gateway.stdout');s=report['idps']
        expected=4080 if kind=='observer_saturated' else 160 if kind=='worker_reconnect' else 80
        passed=(gateway.returncode==0 and fault['gateway_alive_after_fault'] and report['frames_read']==expected and
                report['timestamp_errors']==0 and report['unattributed_errors']==0 and report['lost_frames']==0 and
                report['kernel_rx_drops']==0 and report['rx_metadata_errors']==0 and
                sum(p['rejected'] for p in report['pdus'])==0)
        if kind=='worker_delayed':passed=passed and s['bypasses']==40 and s['blocked_frames']==0 and s['last_rpm']==7000 and s['max_query_ns']>=c.timeout_us*1000
        elif kind=='worker_reconnect':
            manifest=json.loads((out/'worker-restarted/manifest.json').read_text())
            passed=passed and s['bypasses']==40 and s['blocked_frames']==10 and s['last_rpm']==1000
            passed=passed and manifest['frames']==80 and manifest['applied_drops']==10 and manifest['sequence_gaps']==80
            passed=passed and manifest['protocol_errors']==manifest['unconfirmed']==0 and s['ack_failures']==0
        else:
            observations=[json.loads(line) for line in (out/'worker/observations.jsonl').read_text().splitlines()]
            # Receiving every CAN frame is insufficient: prove the observer actually resumed.
            passed=passed and s['queue_drops']>0 and s['blocked_frames']==0 and s['last_rpm']==1000
            passed=passed and bool(observations) and observations[-1]['sequence']==expected
        result={'case':name,'passed':bool(passed),'gateway_report':report}
        (out/'verdict.json').write_text(json.dumps(result,indent=2));results.append(result)
        print(f'[CAN IDPS extended] {name}: {"PASS" if passed else "FAIL"}',flush=True)
    return results


def body(c):
    out,sock,policy,conf,start_worker,_,_=prepare(c,'body_core','enforce')
    worker=start_worker()
    probe=c.launch(c.gw,[c.root/'build/test_idps_adapter',sock,hashlib.sha256(policy.read_bytes()).hexdigest()],out/'probe')
    probe.wait(timeout=10);worker.wait(timeout=5)
    m=json.loads((out/'worker/manifest.json').read_text())
    passed=probe.returncode==0 and worker.returncode==0 and m['status']=='complete' and m['frames']==3 and m['applied_drops']==1
    result={'case':'body_core','passed':bool(passed),'boundary':'native worker + adapter + production cache ignition gate + BodyControl decision; no remote authorization or LIN actuation claim'}
    (out/'verdict.json').write_text(json.dumps(result,indent=2))
    print(f'[CAN IDPS extended] body_core: {"PASS" if passed else "FAIL"}',flush=True)
    return result


def receive_backlog(c):
    name='receive_backlog'
    print('[CAN IDPS] receive_backlog: 10ms CAN input, 15ms ALLOW, 20ms timeout',flush=True)
    out=c.out/name;out.mkdir();os.chown(out,c.user.pw_uid,c.user.pw_gid)
    # Keep the private IPC socket path short and within this run's owned runtime.
    local=c.runtime/name;local.mkdir(mode=0o700);os.chown(local,c.user.pw_uid,c.user.pw_gid)
    probe=c.launch(c.gw,['python3','-I',c.root/'ECU/tests/integration/idps_receive_backlog.py',
        '--iface',c.cif,'--output',local],out/'probe')
    c.wait(lambda:(local/'ready').exists(),probe,'CAN backlog probe')
    c.run('ip','netns','exec',c.veh,'python3','-I',c.inject_script,'--inject',c.vif,'0','1000',
        out/'labels.jsonl',c.tx_marker,c.run_id,'16','0.01')
    probe.wait(timeout=10)
    for name in ['native.stdout','native.stderr']:
        if (local/name).exists():(out/name).write_bytes((local/name).read_bytes())
    result={'case':'receive_backlog','passed':probe.returncode==0,
        'boundary':'actual vxcan ingress helper + validator + C IPC + cache ignition gate; controlled ALLOW peer, not full Gateway/LIN'}
    (out/'verdict.json').write_text(json.dumps(result,indent=2))
    print(f'[CAN IDPS] receive_backlog: {"PASS" if result["passed"] else "FAIL"}',flush=True)
    return result


def normal(c,mode,duration):
    name='normal_'+mode
    print(f'[CAN IDPS normal] {mode}: {duration}s; production ECU → Gateway → AP consumer',flush=True)
    out,sock,policy,conf,start_worker,start_gateway,_=prepare(c,name,mode)
    started=datetime.now(ZoneInfo('Asia/Seoul')).isoformat()
    worker=start_worker()
    ecus=[]
    for role in ['engine','brake','steering']:
        ecus.append(c.launch(c.veh,[c.root/f'build/ecu_{role}','--iface',c.vif,'--duration-s',str(duration+15)],out/('ecu-'+role)))
    gateway=start_gateway(duration+8)
    consumer_config=json.loads((c.root/'config/vsomeip/consumer.json').read_text())
    consumer_config['network']=f'idps-ap-{c.run_id}-{name}'
    consumer_config['logging']['console']='false'
    consumer_conf=out/'consumer-config.json';consumer_conf.write_text(json.dumps(consumer_config))
    consumer_started=time.monotonic()
    consumer=c.launch(c.ap,['env',f'VSOMEIP_CONFIGURATION={consumer_conf}',c.root/'build/vehicle_state_consumer',
        '--duration-s',str(duration),'--warmup-s','3'],out/'consumer')
    deadline=time.monotonic()+duration+20;last_progress=0;metrics=[]
    while consumer.poll() is None:
        if time.monotonic()>deadline:raise RuntimeError('Normal consumer exceeded test deadline')
        if gateway.poll() is not None or worker.poll() is not None:raise RuntimeError('Normal Gateway or worker exited early')
        if any(p.poll() is not None for p in ecus):raise RuntimeError('Production ECU exited before normal consumer completion')
        # Identify native descendants, not the root runuser wrappers.
        sample={'monotonic_ns':time.monotonic_ns(),'processes':[]}
        for wrapper in [gateway,worker,consumer,*ecus]:
            todo=[wrapper.pid]
            while todo:
                pid=todo.pop()
                try:
                    children=Path(f'/proc/{pid}/task/{pid}/children').read_text().split()
                    todo.extend(map(int,children))
                    executable=Path(f'/proc/{pid}/exe').resolve()
                    if executable.parent in {c.root/'build',c.root/'IDPS/build'}:
                        sample['processes'].append({'pid':pid,'exe':str(executable),
                            'stat':Path(f'/proc/{pid}/stat').read_text(),'status':Path(f'/proc/{pid}/status').read_text()})
                except (FileNotFoundError,ProcessLookupError,PermissionError):pass
        metrics.append(sample)
        if time.monotonic()-last_progress>=60:
            print(f'[CAN IDPS normal] {mode}: running, samples={len(metrics)}',flush=True);last_progress=time.monotonic()
        time.sleep(1)
    consumer_elapsed=time.monotonic()-consumer_started
    gateway.wait(timeout=20);worker.wait(timeout=10)
    ecu_exit_before_cleanup=[p.poll() for p in ecus]
    for ecu in ecus:c.stop(ecu)
    (out/'metrics.json').write_text(json.dumps({'sampling':'1s; /proc stat CPU ticks and VmHWM/RSS, native descendants only',
        'clock_ticks_per_second':os.sysconf('SC_CLK_TCK'),'samples':metrics}))
    # Existing evaluator and criteria; it expects these report filenames.
    (out/'gateway.json').write_bytes((out/'gateway.stdout').read_bytes())
    (out/'consumer.json').write_bytes((out/'consumer.stdout').read_bytes())
    try:
        c.run('python3','-I',c.root/'ECU/tests/integration/eval_someip_run.py',out,str(duration),'3')
        transport_ok=True
    except Exception as exc:
        transport_ok=False;(out/'evaluation-error.txt').write_text(str(exc))
    report=last_report(out/'gateway.stdout');s=report['idps']
    manifest=json.loads((out/'worker/manifest.json').read_text())
    passed=(transport_ok and all(code is None for code in ecu_exit_before_cleanup) and
        consumer.returncode==gateway.returncode==worker.returncode==0 and
        report['frames_read']>0 and report['timestamp_errors']==0 and s['blocked_frames']==s['bypasses']==s['queue_drops']==s['ack_failures']==0 and
        s['observations']==s['sent']==report['frames_read'] and manifest['status']=='complete' and
        manifest['frames']==report['frames_read'] and manifest['candidates']==manifest['applied_drops']==0)
    if duration>=1800:passed=passed and consumer_elapsed>=1800
    result={'case':name,'passed':bool(passed),'duration_s':duration,'consumer_elapsed_s':consumer_elapsed,
        'long_run_qualified':bool(passed and duration>=1800 and consumer_elapsed>=1800),
        'ecu_exit_before_cleanup':ecu_exit_before_cleanup,
        'started':started,'finished':datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),'gateway_report':report,
        'policy_boundary':'synthetic registered RPM=7000 pattern; no OEM false-positive claim','kernel_socket_drops':None}
    (out/'idps-verdict.json').write_text(json.dumps(result,indent=2))
    print(f'[CAN IDPS normal] {mode}: {"PASS" if passed else "FAIL"}',flush=True)
    return result


def verify(c,duration):
    results=[]
    for repeat in range(1,6): # project.md: deterministic attack fixtures repeated five times.
        results.extend(faults(c,repeat))
        if not all(r['passed'] for r in results):return results
    results.append(body(c))
    # Never spend an hour qualifying a run whose short fault checks already failed.
    if duration and all(r['passed'] for r in results):
        for mode in ['observe','enforce']:
            result=normal(c,mode,duration);results.append(result)
            if not result['passed']:break
    return results

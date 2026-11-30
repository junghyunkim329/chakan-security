"""Production Gateway + native IDPS on a newly owned, isolated vxcan pair.

The registered RPM=7000 signature is a synthetic, valid-range test fixture,
not an OEM threat signature. It tests actual additional cache blocking.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import pwd
import signal
import socket
import struct
import subprocess
import sys
import time
import uuid
import stat
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import deque

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'tools'))
from sil_can import codec,definitions

def run(*args):
    proc=subprocess.Popen([str(a) for a in args],text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    try:
        stdout,stderr=proc.communicate()
    except BaseException:
        stop(proc)
        raise
    if proc.returncode:raise subprocess.CalledProcessError(proc.returncode,proc.args,stdout,stderr)
    return stdout

def inject(iface,start,rpm,log,marker_path,run_id,rounds=10,interval=.02):
    if rounds<=0 or rounds>2500 or interval<=0:raise SystemExit('Invalid bounded injection fixture')
    fd=os.open(marker_path,os.O_RDONLY|os.O_NOFOLLOW)
    with os.fdopen(fd) as source:
        info=os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
            raise SystemExit('Injector requires a root-owned, non-writable ownership marker')
        marker=json.load(source)
    actual=json.loads(run('ip','-details','-json','link','show',iface))[0]
    if not (marker.get('run_id')==run_id and marker.get('interface')==iface and marker.get('kind')=='vxcan' and
            marker.get('namespace_inode')==Path('/proc/self/ns/net').stat().st_ino and
            marker.get('ifindex')==actual['ifindex'] and actual.get('linkinfo',{}).get('info_kind')=='vxcan'):
        raise SystemExit('Injector refuses physical, unowned, wrong-namespace or stale interfaces')
    defs=definitions.load()
    sent=[];window=deque();began=time.monotonic()
    with socket.socket(socket.AF_CAN,socket.SOCK_RAW,socket.CAN_RAW) as can:
        can.bind((iface,))
        for counter in range(start,start+rounds):
            for pdu in defs.pdus:
                now=time.monotonic()
                if now-began>=10 or len(sent)>=10000:raise SystemExit('Injection duration/frame limit reached')
                while window and window[0]<=now-1:window.popleft()
                if len(window)>=1000:raise SystemExit('Injection rate limit reached')
                values={s.name:min(max(0,s.raw_min),s.raw_max) for s in pdu.signals}
                if pdu.can_id==0x100:
                    values['rpm']=rpm
                    values['coolant']=900
                    values['ignition_on']=1
                data=codec.encode(defs,pdu,values,counter%16)
                can.send(struct.pack('=IB3x8s',pdu.can_id,len(data),data))
                window.append(time.monotonic())
                sent.append({'monotonic_ns':time.monotonic_ns(),'can_id':pdu.can_id,'data':data.hex(),'test_rpm':rpm})
            time.sleep(interval)  # Explicit integration stimulus, not a period qualification test.
    Path(log).write_text(''.join(json.dumps(x)+'\n' for x in sent))

def stop(proc, *, abrupt=False):
    if proc.poll() is None:
        try:os.killpg(proc.pid,signal.SIGKILL if abrupt else signal.SIGTERM)
        except ProcessLookupError:return
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            try:os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            proc.wait(timeout=5)

def wait_for(check,proc,what):
    deadline=time.monotonic()+8  # Test setup deadline only.
    while time.monotonic()<deadline:
        if check():return
        if proc.poll() is not None:raise RuntimeError(f'{what} exited: {proc.returncode}')
        time.sleep(.02)
    raise RuntimeError(f'{what} did not become ready; inspect local logs')

def main(timeout_us,extended=False,normal_duration_s=0):
    if os.geteuid()!=0:raise SystemExit('Run this CAN integration test as root.')
    user=pwd.getpwuid(ROOT.stat().st_uid)
    if user.pw_uid==0:raise SystemExit('A non-root workspace owner is required.')
    for path in [ROOT/'build/vehicle_gateway',ROOT/'IDPS/build/canidpsd']:
        if not path.is_file():raise SystemExit(f'Build first as the workspace owner: {path}')
    identity=hashlib.sha256(':'.join(hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in
        ['config/signals/can.yaml','config/diagnostics/uds.yaml','ECU/src/common/include/sil/pdu_codec.h']).encode()).hexdigest()
    generated=json.loads((ROOT/'build/generated/idps-observe-policy.json').read_text())
    if generated['definition_sha256']!=identity:raise SystemExit('Stale build: rebuild before testing.')
    suffix=uuid.uuid4().hex[:8]
    gw,veh,ap=[f'idps_{role}_{suffix}' for role in ['gw','veh','ap']]
    cif,vif,gif,aif=['ig'+suffix,'iv'+suffix,'eg'+suffix,'ea'+suffix]
    out=ROOT/'IDPS/docs/results'/f'{time.strftime("%Y%m%d-%H%M%S")}_idps_can_{suffix}'
    out.mkdir(parents=True)
    source_paths=['ECU/tests/integration/idps_can.py','ECU/tests/integration/idps_validation.py',
        'ECU/tests/unit/test_idps_adapter.cpp','ECU/tests/unit/test_can_receive.cpp',
        'ECU/tests/integration/idps_receive_backlog.py','ECU/src/gateway/can_receive.hpp','ECU/src/gateway/gateway_main.cpp',
        'ECU/src/gateway/vehicle_state_cache.cpp','ECU/src/gateway/vehicle_state_cache.hpp',
        'ECU/src/gateway/idps_adapter.cpp','ECU/src/gateway/idps_environment.cpp',
        'IDPS/src/idps_main.c','IDPS/src/idps_client.c','IDPS/src/idps_wire.c',
        'config/signals/can.yaml','config/diagnostics/uds.yaml']
    binaries=['build/vehicle_gateway','IDPS/build/canidpsd','build/ecu_engine','build/ecu_brake',
        'build/ecu_steering','build/vehicle_state_consumer','build/test_idps_adapter','build/test_can_receive']
    (out/'run-manifest.json').write_text(json.dumps({'schema_version':1,'run_id':suffix,
        'started':datetime.now(ZoneInfo('Asia/Seoul')).isoformat(),'command':sys.argv,
        'commit':run('runuser','-u',user.pw_name,'--','git','-C',ROOT,'rev-parse','HEAD').strip(),
        'kernel':os.uname().release,'machine':os.uname().machine,'cpu_count':os.cpu_count(),
        'definition_sha256':identity,'timeout_us_test_input':timeout_us,'extended':extended,
        'normal_duration_s_per_mode':normal_duration_s,'kernel_socket_drop_measurement':'SO_RXQ_OVFL last-delivered cumulative snapshot; unreported tail possible',
        'source_sha256':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in source_paths if (ROOT/p).is_file()},
        'binary_sha256':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in binaries if (ROOT/p).is_file()}},indent=2))
    runtime=Path('/run/vehicle-sil')/f'idps-{suffix}'
    runtime.mkdir(parents=True,mode=0o700)
    os.chown(runtime,user.pw_uid,user.pw_gid)
    created=[]; procs=[]; handles=[]; verdicts=[]
    def launch(ns,command,stem):
        stdout=open(stem.with_suffix('.stdout'),'w'); stderr=open(stem.with_suffix('.stderr'),'w'); handles.extend([stdout,stderr])
        proc=subprocess.Popen(['ip','netns','exec',ns,'runuser','-u',user.pw_name,'--']+[str(x) for x in command],
            stdout=stdout,stderr=stderr,start_new_session=True)
        procs.append(proc);return proc
    try:
        for ns in [gw,veh,ap]:
            if Path('/run/netns',ns).exists():raise RuntimeError('Refusing an existing namespace')
            try:run('ip','netns','add',ns)
            finally:
                if Path('/run/netns',ns).exists():created.append(ns)
            run('ip','-n',ns,'link','set','lo','up')
        run('ip','link','add',cif,'netns',gw,'type','vxcan','peer','name',vif,'netns',veh)
        run('ip','-n',gw,'link','set',cif,'up');run('ip','-n',veh,'link','set',vif,'up')
        run('ip','link','add',gif,'netns',gw,'type','veth','peer','name',aif,'netns',ap)
        for ns,iface,ip in [(gw,gif,'10.10.0.1/24'),(ap,aif,'10.10.0.10/24')]:
            run('ip','-n',ns,'addr','add',ip,'dev',iface);run('ip','-n',ns,'link','set',iface,'up')
            run('ip','-n',ns,'route','add','224.0.0.0/4','dev',iface)
        actual=json.loads(run('ip','-n',gw,'-details','-json','link','show',cif))[0]
        if actual['linkinfo']['info_kind']!='vxcan':raise RuntimeError('Not vxcan')
        marker=runtime/'owned-interfaces.json'
        marker.write_text(json.dumps({'schema_version':1,'run_id':suffix,'interface':cif,
            'namespace_inode':Path('/run/netns',gw).stat().st_ino,'ifindex':actual['ifindex'],'kind':'vxcan'}))
        marker.chmod(0o444)
        tx_actual=json.loads(run('ip','-n',veh,'-details','-json','link','show',vif))[0]
        tx_marker=runtime/'owned-tx-interface.json'
        tx_marker.write_text(json.dumps({'schema_version':1,'run_id':suffix,'interface':vif,
            'namespace_inode':Path('/run/netns',veh).stat().st_ino,'ifindex':tx_actual['ifindex'],'kind':'vxcan'}))
        tx_marker.chmod(0o444)
        (out/'network.json').write_text(json.dumps({'namespace':gw,'interface':actual,'run_id':suffix},indent=2))
        for case in ['observe','enforce','worker_failed']:
            print(f'[CAN IDPS] {case}: real vxcan → Gateway → native worker/cache',flush=True)
            caseout=out/case;caseout.mkdir();os.chown(caseout,user.pw_uid,user.pw_gid)
            local=runtime/case;local.mkdir(mode=0o700);os.chown(local,user.pw_uid,user.pw_gid)
            policy=caseout/'policy.json'
            policy.write_text(json.dumps({'schema_version':1,'kind':'registered_frame_patterns','definition_sha256':identity,
                'purpose':'sil_test','rules':[{'id':'TEST_ONLY_RPM_7000','can_id':256,'dlc':8,
                    'mask':'ffff000000000000','value':'1b58000000000000'}]},sort_keys=True))
            config=json.loads((ROOT/'config/vsomeip/gateway.json').read_text())
            config['network']=f'idps-{suffix}-{case}'
            config['logging']['console']='false'
            conf=caseout/'vsomeip.json';conf.write_text(json.dumps(config))
            sock=local/'decision.sock'; mode='observe' if case=='observe' else 'enforce'
            worker=launch(gw,[ROOT/'IDPS/build/canidpsd','--socket',sock,'--policy',policy,'--mode',mode,
                '--output-dir',caseout/'worker','--once'],caseout/'worker-process')
            wait_for(sock.exists,worker,'IDPS worker')
            command=['env',f'VSOMEIP_CONFIGURATION={conf}',ROOT/'build/vehicle_gateway','--iface',cif,'--duration-s','2',
                '--idps-socket',sock,'--idps-mode',mode,'--idps-recovery','restart','--idps-marker',marker,'--idps-run-id',suffix]
            if mode=='enforce':command+=['--idps-timeout-us',str(timeout_us),'--idps-policy-sha256',hashlib.sha256(policy.read_bytes()).hexdigest()]
            gateway=launch(gw,command,caseout/'gateway')
            wait_for(lambda:'[gateway] start iface=' in (caseout/'gateway.stderr').read_text(),gateway,'Gateway')
            run('ip','netns','exec',veh,'python3','-I',__file__,'--inject',vif,'0','1000',caseout/'normal-labels.jsonl',tx_marker,suffix)
            if case=='worker_failed':
                fault_started=time.monotonic_ns()
                # Kill this test's whole worker group, including runuser. Waiting
                # for its TERM grace period can outlast the live Gateway run.
                stop(worker,abrupt=True)
                alive=gateway.poll() is None
                (caseout/'fault.json').write_text(json.dumps({'signal':'SIGKILL','started_monotonic_ns':fault_started,
                    'finished_monotonic_ns':time.monotonic_ns(),'gateway_alive_before_followup':alive}))
                if not alive:raise RuntimeError('Gateway exited before post-fault CAN injection; fail-open was not exercised')
            run('ip','netns','exec',veh,'python3','-I',__file__,'--inject',vif,'10','7000',caseout/'pattern-labels.jsonl',tx_marker,suffix)
            gateway.wait(timeout=8)
            if worker.poll() is None:
                try:worker.wait(timeout=3)
                except subprocess.TimeoutExpired:stop(worker)
            reports=[]
            for line in (caseout/'gateway.stdout').read_text().splitlines():
                try:value=json.loads(line)
                except json.JSONDecodeError:continue
                if value.get('component')=='gateway':reports.append(value)
            if not reports:raise RuntimeError(f'Gateway report missing: {caseout}')
            report=reports[-1];stats=report['idps']
            expected=1000 if case=='enforce' else 7000
            ok=(gateway.returncode==0 and report['frames_read']==80 and report['timestamp_errors']==0 and stats['last_rpm']==expected and
                stats['blocked_frames']==(10 if case=='enforce' else 0))
            if case=='worker_failed':ok=ok and stats['bypasses']>0
            if case!='worker_failed':
                manifest=json.loads((caseout/'worker/manifest.json').read_text())
                ok=ok and manifest['status']=='complete' and manifest['frames']==80
                if case=='enforce':ok=ok and manifest['applied_drops']==10
            verdicts.append({'case':case,'passed':bool(ok),'gateway_report':report})
            print(f'[CAN IDPS] {case}: {"PASS" if ok else "FAIL"}, frames={report["frames_read"]}, rpm={stats["last_rpm"]}, blocked={stats["blocked_frames"]}',flush=True)
        if all(v['passed'] for v in verdicts):
            import importlib.util
            from types import SimpleNamespace
            spec=importlib.util.spec_from_file_location('idps_validation',ROOT/'ECU/tests/integration/idps_validation.py')
            module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
            ctx=SimpleNamespace(root=ROOT,out=out,runtime=runtime,gw=gw,veh=veh,ap=ap,cif=cif,vif=vif,
                marker=marker,tx_marker=tx_marker,run_id=suffix,identity=identity,user=user,launch=launch,
                run=run,stop=stop,wait=wait_for,timeout_us=timeout_us,inject_script=Path(__file__))
            verdicts.append(module.receive_backlog(ctx))
            if extended and verdicts[-1]['passed']:
                verdicts.extend(module.verify(ctx,normal_duration_s))
        success=all(v['passed'] for v in verdicts)
        (out/'verdict.json').write_text(json.dumps({'passed':success,'cases':verdicts,'fixture':'synthetic registered valid-range pattern',
            'timeout_us_test_input':timeout_us,'physical_can_tested':False,
            'kernel_rx_drops':{v['case']:v['gateway_report']['kernel_rx_drops'] for v in verdicts if 'gateway_report' in v},
            'kernel_rx_drops_tail_unknown':True},indent=2))
        print(f'Results: {out}',flush=True)
        return 0 if success else 1
    except BaseException as exc:
        (out/'failure.json').write_text(json.dumps({'status':'failed_or_interrupted','error':repr(exc)}))
        print(f'Results: {out}',flush=True)
        raise
    finally:
        for p in reversed(procs):stop(p)
        for h in handles:h.close()
        for ns in reversed(created):subprocess.run(['ip','netns','del',ns],capture_output=True)
        for p in sorted(runtime.rglob('*'),key=lambda x:len(x.parts),reverse=True):
            if p.is_symlink():p.unlink()
            elif p.is_dir():p.rmdir()
            else:p.unlink()
        runtime.rmdir()
        for p in [out,*out.rglob('*')]:os.chown(p,user.pw_uid,user.pw_gid,follow_symlinks=False)

if __name__=='__main__':
    def terminate(signum,_frame):raise KeyboardInterrupt(f'termination signal {signum}')
    signal.signal(signal.SIGTERM,terminate)
    if len(sys.argv)>1 and sys.argv[1]=='--inject':
        if len(sys.argv) not in (8,10):raise SystemExit('--inject requires iface, counter, rpm, output, marker, run-id [rounds interval]')
        extra=(int(sys.argv[8]),float(sys.argv[9])) if len(sys.argv)==10 else ()
        inject(sys.argv[2],int(sys.argv[3]),int(sys.argv[4]),sys.argv[5],sys.argv[6],sys.argv[7],*extra);raise SystemExit(0)
    parser=argparse.ArgumentParser()
    parser.add_argument('--decision-timeout-us',type=int,required=True,help='Explicit test input; not an OEM/deployment default')
    parser.add_argument('--extended',action='store_true',help='Run fault, BodyControl core and normal-flow validation')
    parser.add_argument('--normal-duration-s',type=int,default=0,help='Explicit duration PER observe/enforce normal run; 1800 required for qualification')
    args=parser.parse_args()
    if not 1<=args.decision_timeout_us<=20_000:parser.error('timeout must be within 1..20000 us (SIL setting cap; no default)')
    if args.normal_duration_s<0 or (args.normal_duration_s and not args.extended):parser.error('normal duration requires --extended')
    raise SystemExit(main(args.decision_timeout_us,args.extended,args.normal_duration_s))

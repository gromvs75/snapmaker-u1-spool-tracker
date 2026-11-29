"""Headless HTTP acceptance: slow G-code, three heads, tangle and resume.

Use --exe for the extracted delivery binary; otherwise run this checkout.
Only a loopback simulator and new temporary profiles are accessed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

BASE=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(BASE/'src'))
sys.path.insert(0,str(BASE/'dev/labs/stop_error_runout'))
from acceptance import port,wait,request
from backup import create_backup
from storage import Store


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--exe',type=Path)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    root=Path(tempfile.mkdtemp(prefix='tracker-long-print-'))
    sim=app=None;checks=[];observations={}
    def check(name,value):
        checks.append(dict(name=name,passed=bool(value)))
        if not value:raise AssertionError(name)
    with (out/'acceptance.log').open('w') as log:
        try:
            p=port();url=f'http://127.0.0.1:{p}'
            sim=subprocess.Popen([sys.executable,str(Path(__file__).with_name('simulator.py')),str(p),'--slow-multimaterial'],stdout=log,stderr=log)
            wait(lambda:request(url+'/ready'))
            event=lambda action,**kw:request(url+'/event',dict(action=action,**kw))
            profile=root/'profile'
            command=[str(args.exe.resolve())] if args.exe else [sys.executable,str(BASE/'run_tracker.py')]
            app=subprocess.Popen(command,cwd=BASE,env=dict(os.environ,TRACKER_BENCH_HEADLESS='1',TRACKER20_DATA_DIR=str(profile)),stdout=log,stderr=log)
            wait(lambda:(profile/'instance.json').exists())
            descriptor=json.loads((profile/'instance.json').read_text())
            api=lambda path,body=None:request(f'http://127.0.0.1:{descriptor["port"]}/api/'+path,body,descriptor['token'])
            state=lambda:api('state')
            wait(state)
            seed=Store(root/'seed')
            def fixture(d):
                d['printer'].update(host='127.0.0.1',port=p)
                d['spools']={f'spool-{h}':dict(name=f'Test T{h}',material='PLA',remaining_g=500) for h in (0,2,3)}
                d['slots']={'1':'spool-0','2':'','3':'spool-2','4':'spool-3'}
            seed.update(fixture);package=create_backup(seed,'1.3.3')
            preview=api('validate_backup',dict(package=package))
            api('restore_backup',dict(package=package,expected_revision=preview['current_revision'],confirmed=True))
            api('connections_start',dict(confirmed=True))
            wait(lambda:request(url+'/ready')['result']['motion_clients'])
            wait(lambda:len(state()['manual_assignments'])==3 and all(a['confirmed'] for a in state()['manual_assignments']))
            event('start',filename='Tail_PLA_5h53m.gcode')
            wait(lambda:state()['jobs'])
            wait(lambda:request(url+'/ready')['result']['file_reads']>=2)
            early=state()
            check('history binds before the slow file completes',len(early['jobs'])==1 and early['jobs'][0]['history_status']=='in_progress')
            check('file failure does not invalidate spool continuity',early['jobs'][0]['mapping_valid']==1)
            started=time.monotonic()
            wait(lambda:state()['recovery_plans'],timeout=35)
            observations['file_wait_seconds']=round(time.monotonic()-started,2)
            check('file takes longer than the old eight second deadline',observations['file_wait_seconds']>8)
            def forecast():return api('desktop/data')['current_print_forecast']
            wait(lambda:len(forecast())==3)
            observations['forecast_before_error']=forecast()
            event('motion',head=0,stamp=1,length=100)
            event('motion',head=0,stamp=2,length=-2)
            event('motion',head=0,stamp=3,length=12)
            event('motion',head=2,stamp=1,length=200)
            event('pause_error')
            wait(lambda:api('desktop/data')['monitor']['state']=='paused')
            check('error pause neither deducts nor creates another job',not state()['debits'] and len(state()['jobs'])==1)
            event('resume')
            wait(lambda:api('desktop/data')['monitor']['state']=='printing')
            wait(lambda:len(forecast())==3)
            check('forecast survives resumed print',len(forecast())==3)
            event('motion',head=3,stamp=1,length=300)
            event('complete')
            wait(lambda:len(state()['debits'])==3,timeout=35)
            final=state();key=final['jobs'][0]['job_key']
            detail=api('history_detail',dict(job_key=key))
            actual={d['spool_id']:d['delta_mg'] for d in final['debits']}
            check('net motion booked once per original spool',actual=={'spool-0':328,'spool-2':597,'spool-3':895})
            check('one completed job without extra confirmation',len(final['jobs'])==1 and detail['review_block']=='already_accounted')
            observations['final']=dict(debits=final['debits'],job=final['jobs'][0],detail=detail)
            time.sleep(12)
            check('terminal file verification cannot debit twice',state()['debits']==final['debits'])
            check('history has one row',len(api('desktop/data')['runs'])==1)
            api('connections_stop',dict(confirmed=True))
        except Exception as exc:
            observations['failure']=repr(exc)
        finally:
            for proc in (app,sim):
                if proc:
                    proc.terminate()
                    try:proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
    result=dict(passed=bool(checks) and all(c['passed'] for c in checks) and 'failure' not in observations,
        checks=checks,observations=observations,real_printer_used=False,native_windows_opened=False,
        executable_sha256=hashlib.sha256(args.exe.read_bytes()).hexdigest() if args.exe else None)
    (out/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(json.dumps(dict(passed=result['passed'],checks=len(checks),failure=observations.get('failure'))))
    return 0 if result['passed'] else 1


if __name__=='__main__':raise SystemExit(main())

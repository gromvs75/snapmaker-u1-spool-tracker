"""Acceptance audit of the packaged candidate binary; only loopback fixtures."""
import argparse,hashlib,json,os,socket,subprocess,sys,tempfile,time,uuid
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.error import HTTPError

BASE=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(BASE/'src'))
from backup import create_backup
from storage import Store

def port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]

def wait(fn,timeout=25):
    end=time.monotonic()+timeout;last=None
    while time.monotonic()<end:
        try:
            value=fn()
            if value:return value
        except (OSError,ValueError,KeyError) as exc:last=str(exc)
        time.sleep(.15)
    raise TimeoutError(str(last))

def request(url,body=None,token=None):
    headers={'Content-Type':'application/json'}
    if token:headers['X-Tracker-Token']=token
    try:
        with urlopen(Request(url,data=None if body is None else json.dumps(body).encode(),headers=headers),timeout=10) as r:return json.load(r)
    except HTTPError as exc:raise ValueError(exc.read().decode()) from exc

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--exe',type=Path,required=True);ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--cases',nargs='*');args=ap.parse_args()
    os.environ['TRACKER_BENCH_HEADLESS']='1'
    out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    root=Path(tempfile.mkdtemp(prefix='tracker-stop-acceptance-'))
    cases=args.cases or ['user_cancel','pause_resume','pause_cancel','paused_error_resume','paused_error_cancel',
                        'error_state_resume','error_state_cancel','critical_shutdown','runout_manual','runout_manual_cancel','runout_uid']
    results=[]
    for label in cases:
        app=sim=None;log=(out/(label+'.log')).open('w');profile=root/label
        observations={};checks=[]
        def check(name,condition):checks.append(dict(name=name,passed=bool(condition)))
        try:
            p=port();url=f'http://127.0.0.1:{p}';reader=label=='runout_uid'
            sim=subprocess.Popen([sys.executable,str(Path(__file__).with_name('simulator.py')),str(p)]+(['--reader'] if reader else []),stdout=log,stderr=log)
            wait(lambda:request(url+'/ready'))
            event=lambda action,**kw:request(url+'/event',dict(action=action,**kw))
            app=subprocess.Popen([str(args.exe.resolve())],env=dict(os.environ,TRACKER20_DATA_DIR=str(profile)),stdout=log,stderr=log)
            wait(lambda:(profile/'instance.json').exists())
            descriptor=json.loads((profile/'instance.json').read_text())
            api=lambda path,body=None:request(f'http://127.0.0.1:{descriptor["port"]}/api/'+path,body,descriptor['token'])
            state=lambda:api('state')
            wait(state)
            seed=Store(root/(label+'-seed'))
            def fixture(d):
                d['language']='ru';d['printer'].update(host='127.0.0.1',port=p)
                d['spools']={'spool-a':dict(name='Spool A',material='PLA',remaining_g=500),
                             'spool-b':dict(name='Spool B',material='PLA',remaining_g=500)}
                d['slots']={'1':'spool-a','2':'','3':'','4':''}
            seed.update(fixture);package=create_backup(seed,'1.3.3')
            preview=api('validate_backup',dict(package=package))
            api('restore_backup',dict(package=package,expected_revision=preview['current_revision'],confirmed=True))
            api('connections_start',dict(confirmed=True));wait(lambda:request(url+'/ready')['result']['motion_clients'])
            wait(lambda:state()['manual_assignments'][0]['confirmed'])
            pid=state()['printers'][0]['id']
            if reader:
                for head,uid,sid in [(0,'04112233','spool-a'),(1,'04AABBCC','spool-b')]:
                    event('tag',head=head,uid=uid)
                    scan=wait(lambda:api('tag_preview',dict(printer_id=pid,channel=str(head),uid=uid)))
                    candidate=next(s for s in scan['candidates'] if s['spool_id']==sid)
                    api('tag_register',dict(printer_id=pid,channel=str(head),uid=uid,
                        expected_observation=scan['observation_revision'],expected_spool=candidate['revision'],
                        spool_id=sid,confirmed=True,request_id=uuid.uuid4().hex))
                event('tag',head=1)
                time.sleep(1.5)
            event('start',filename=label+'.gcode');wait(lambda:state()['recovery_plans'])
            event('motion',stamp=1,length=100)
            key=state()['jobs'][0]['job_key']
            def capture(name):
                s=state();d=api('history_detail',dict(job_key=key));desktop=api('desktop/data')
                observations[name]=dict(state=s,detail=d,monitor=desktop['monitor'])
                return s,d
            if label=='user_cancel':
                event('cancel');event('motion',stamp=2,length=-2,count_usage=False)
                wait(lambda:state()['debits']);s,d=capture('final')
                check('automatic 298 mg after explicit cancellation',sum(v['delta_mg'] for v in s['debits'])==298)
                check('no confirmation after accounted cancellation',not d['can_review'] and d['review_block']=='already_accounted')
            elif label=='critical_shutdown':
                event('fatal');time.sleep(6);s,d=capture('critical')
                check('critical shutdown does not invent an automatic debit',not s['debits'])
                check('critical terminal history retains a 298 mg proposal',(d.get('usage_proposal') or {}).get('totals_mg')=={'0':298})
            elif label.startswith('runout_'):
                event('runout');time.sleep(4);s,d=capture('awaiting_replacement')
                check('runout remains paused, without final debit',not s['debits'] and observations['awaiting_replacement']['monitor']['state']=='paused')
                if reader:
                    event('tag',head=0);time.sleep(2);event('tag',head=0,uid='04AABBCC')
                    wait(lambda:state()['replacement_events'])
                else:
                    try:
                        from playwright.sync_api import sync_playwright,expect
                        with sync_playwright() as pw:
                            browser=pw.chromium.launch();page=browser.new_page(viewport=dict(width=1280,height=950))
                            page.goto(f'http://127.0.0.1:{descriptor["port"]}/desktop')
                            page.locator('#nav-spools').click()
                            page.locator('.inventory-tabs button').nth(1).click()
                            page.locator('#spool-picker-slot_1').click()
                            page.locator('#spool-picker-slot_1-options [data-value="spool-b"]').click()
                            page.locator('#t-save-slots').click()
                            expect(page.locator('#graphite-confirm-dialog')).to_be_visible()
                            page.screenshot(path=str(out/(label+'-replacement-confirm.png')),full_page=True)
                            page.locator('#graphite-confirm-apply').click()
                            expect(page.locator('#desktop-assignment-result')).to_contain_text('Расположение подтверждено')
                            page.screenshot(path=str(out/(label+'-replacement-saved.png')),full_page=True)
                            browser.close()
                        observations['assignment_result']=state()['replacement_events']
                        accepted=True
                    except Exception as exc:observations['assignment_result']={'error':str(exc)};accepted=False
                    check('manual new spool can be assigned during runout pause',accepted)
                event('insert');time.sleep(2);capture('replacement_inserted')
                event('resume');time.sleep(2);event('motion',stamp=2,length=50)
                event('cancel' if label.endswith('_cancel') else 'complete');time.sleep(9);s,d=capture('final')
                totals={}
                for row in s['debits']:totals[row['spool_id']]=totals.get(row['spool_id'],0)+row['delta_mg']
                check('usage split between old and new physical spool',totals=={'spool-a':298,'spool-b':149})
                check('manual replacement never uses an automatic head transition',all(not p['auto_replenish'] for p in s['recovery_plans']))
            else:
                phase='pause' if label in ('pause_resume','pause_cancel') else 'pause_error' if label.startswith('paused_') else 'error'
                event(phase);time.sleep(5);s,d=capture('waiting_for_user')
                check('pause/error wait does not debit',not s['debits'])
                check('no final accounting confirmation before user choice',not d['can_review'])
                if label.endswith('_resume'):
                    event('resume');time.sleep(1);event('motion',stamp=2,length=50);event('complete')
                    wait(lambda:state()['debits']);s,d=capture('final')
                    check('continued same print accounts both segments once',sum(v['delta_mg'] for v in s['debits'])==447 and len(s['jobs'])==1)
                else:
                    event('cancel');event('motion',stamp=2,length=-2,count_usage=False);time.sleep(8)
                    s,d=capture('final')
                    check('cancel after error requires manual confirmation',not s['debits'] and d['can_review'])
                    check('cancel after error retains actual usage proposal',(d.get('usage_proposal') or {}).get('totals_mg')=={'0':298})
                    if d['can_review']:
                        payload=dict(job_key=key,action='account',expected_revision=d['revision'],request_id=uuid.uuid4().hex,
                            confirmed=True,completed=True,allocations_mg={'spool-a':298},note='Synthetic acceptance confirmation')
                        api('history_decide',payload)
                        repeated=api('history_decide',payload)
                        s,d=capture('confirmed')
                        check('confirmation debits actual amount exactly once',sum(v['delta_mg'] for v in s['debits'])==298 and repeated['status']=='duplicate')
            before=state()['debits'];api('connections_stop',dict(confirmed=True));app.terminate();app.wait(15);app=None
            app=subprocess.Popen([str(args.exe.resolve())],env=dict(os.environ,TRACKER20_DATA_DIR=str(profile)),stdout=log,stderr=log)
            old_token=descriptor['token']
            def restarted():
                nonlocal descriptor
                descriptor=json.loads((profile/'instance.json').read_text())
                return descriptor['token']!=old_token and state()
            wait(restarted);check('restart does not repeat debit',state()['debits']==before)
            result=dict(case=label,passed=all(c['passed'] for c in checks),checks=checks,observations=observations)
        except Exception as exc:
            result=dict(case=label,passed=False,infrastructure_error=repr(exc),checks=checks,observations=observations)
        finally:
            for proc in [app,sim]:
                if proc is not None and proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(15)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait()
            log.close()
        (out/(label+'.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2))
        results.append({k:v for k,v in result.items() if k!='observations'})
        print(json.dumps(results[-1],ensure_ascii=False),flush=True)
    from tracker_app import VERSION
    summary=dict(version=VERSION,executable=str(args.exe.resolve()),
                 executable_sha256=hashlib.sha256(args.exe.read_bytes()).hexdigest(),headless=True,real_printer_used=False,
                 installed_profile_used=False,results=results,test_profiles=str(root))
    (out/'results.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    if not all(result['passed'] for result in results):raise SystemExit(1)

if __name__=='__main__':main()

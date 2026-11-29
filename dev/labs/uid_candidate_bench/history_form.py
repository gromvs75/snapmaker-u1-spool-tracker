"""Full correction form on an offline diagnostic copy, never installed data.

Headless browser; no connection-start call. All mutations target disposable copies.
"""
import argparse,hashlib,json,os,shutil,sqlite3,subprocess,sys,tempfile
from pathlib import Path
BASE=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(BASE/'dev/labs/stop_error_runout'))
from acceptance import wait,request
from playwright.sync_api import sync_playwright,expect


def main():
    p=argparse.ArgumentParser();p.add_argument('--exe',type=Path);p.add_argument('--snapshot',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path);p.add_argument('--filename',required=True)
    args=p.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    source_hash=hashlib.sha256(args.snapshot.read_bytes()).hexdigest();results=[]
    for case in ('open','closed','partial','unavailable'):
        folder=out/case;folder.mkdir(exist_ok=True)
        profile=Path(tempfile.mkdtemp(prefix='tracker-form-review-'))
        shutil.copy2(args.snapshot,profile/'tracker.sqlite')
        with sqlite3.connect(profile/'tracker.sqlite') as db:
            key=db.execute('SELECT key FROM uid_motion_captures WHERE filename=? ORDER BY observed DESC LIMIT 1',(args.filename,)).fetchone()[0]
            tools=db.execute('SELECT channel,spool_id FROM uid_job_tools WHERE job_key=? ORDER BY channel',(key,)).fetchall()
            assert len(tools)==4
            # Deliberately identical labels: IDs/head/color must stay distinct.
            db.execute('UPDATE uid_spools SET name=? WHERE spool_id IN (?,?)',('Generic Basis',tools[0][1],tools[1][1]))
            if case=='closed':db.execute("UPDATE uid_jobs SET state='resolved' WHERE job_key=?",(key,))
            if case=='partial':
                db.execute('INSERT INTO uid_debits VALUES(?,?,?,?)',(key,0,tools[0][1],300))
                db.execute('UPDATE uid_jobs SET last_sequence=0 WHERE job_key=?',(key,))
                db.execute('UPDATE uid_spools SET remaining_mg=remaining_mg-300 WHERE spool_id=?',(tools[0][1],))
            if case=='unavailable':db.execute('UPDATE uid_motion_captures SET evidence=NULL WHERE key=?',(key,))
        log=(folder/'process.log').open('w')
        command=[str(args.exe.resolve())] if args.exe else [sys.executable,str(BASE/'src/tracker_app.py')]
        app=subprocess.Popen(command,env=dict(os.environ,TRACKER_BENCH_HEADLESS='1',TRACKER20_DATA_DIR=str(profile)),stdout=log,stderr=log)
        try:
            wait(lambda:(profile/'instance.json').exists());descriptor=json.loads((profile/'instance.json').read_text())
            base=f'http://127.0.0.1:{descriptor["port"]}'
            api=lambda path,body=None:request(base+'/api/'+path,body,descriptor['token'])
            data=api('desktop/data');detail=api('history_detail',dict(job_key=key))
            assert not api('state')['connections']['connected']
            expected=['0.478' if case=='partial' else '0.778','1.032','1.747','1.487'] if case!='unavailable' else ['']*4
            before={s: data['spools'][s]['remaining_g'] for _,s in tools}
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True);page=browser.new_page(viewport=dict(width=1280,height=1000));errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)));page.goto(base+'/desktop')
                def open_form():
                    page.locator('#nav-history').click()
                    page.locator('#history-content .history-row').filter(has_text=args.filename).locator('.uid-expand').click()
                    page.locator('#uid-history-edit').click()
                open_form();inputs=page.locator('#uid-history-dialog .uid-extra-amount')
                assert inputs.evaluate_all('(els)=>els.map(x=>x.value)')==expected
                assert inputs.evaluate_all('(els)=>els.map(x=>x.dataset.spool)')==[s for _,s in tools]
                for i,(_,sid) in enumerate(tools):
                    label=inputs.nth(i).locator('..');expect(label.locator('.uid-spool-head')).to_have_text('T'+str(i)+' ·')
                    dot=label.locator('.spool-picker-dot');expect(dot).to_have_count(1)
                    assert dot.evaluate('(e)=>e.style.backgroundColor')==page.evaluate('(color)=>{let e=document.createElement("span");e.style.backgroundColor=color;return e.style.backgroundColor}',data['spools'][sid]['color'])
                    if case!='unavailable':expect(label.locator('.uid-usage-help')).to_contain_text(['0,778','1,032','1,747','1,487'][i])
                expect(page.locator('.uid-saved-plan .spool-picker-dot')).to_have_count(4)
                for width in (1280,700):
                    page.set_viewport_size(dict(width=width,height=1000))
                    assert page.locator('#uid-history-dialog .gd-body').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
                    page.screenshot(path=str(folder/f'form-{width}.png'),full_page=True)
                page.set_viewport_size(dict(width=1280,height=1000))
                page.locator('#uid-history-dialog .gd-close').click();open_form()
                assert inputs.evaluate_all('(els)=>els.map(x=>x.value)')==expected
                current=api('desktop/data');assert before=={s:current['spools'][s]['remaining_g'] for _,s in tools}
                if case=='open':
                    payloads=[]
                    page.on('request',lambda r:payloads.append(r.post_data_json) if r.url.endswith('/api/history_decide') else None)
                    inputs.nth(0).fill('0.8');page.locator('#uid-review-ack').check();page.locator('#uid-review-apply').click()
                    page.wait_for_function("!document.getElementById('uid-history-dialog').open")
                    assert api('history_detail',dict(job_key=key))['accounted_mg']==5066
                    assert api('history_decide',payloads[-1])['status']=='duplicate'
                    final=api('desktop/data')
                    for i,(_,sid) in enumerate(tools):assert round((before[sid]-final['spools'][sid]['remaining_g'])*1000)==[800,1032,1747,1487][i]
                assert not errors
                browser.close()
            results.append(dict(case=case,passed=True,field_values=expected,colors=True,head_order=True,no_open_side_effects=True,edited_confirmation_once=case=='open'))
        finally:app.terminate();app.wait(15);log.close()
    assert hashlib.sha256(args.snapshot.read_bytes()).hexdigest()==source_hash
    result=dict(passed=True,results=results,headless=True,real_printer_used=False,installed_profile_modified=False,
        executable_sha256=hashlib.sha256(args.exe.read_bytes()).hexdigest() if args.exe else None)
    (out/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result))


if __name__=='__main__':main()

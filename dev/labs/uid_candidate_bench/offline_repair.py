"""Check an isolated copy of a historical DB in the packaged, headless app."""
import argparse,json,os,shutil,sqlite3,subprocess,sys,tempfile
from pathlib import Path
BASE=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(BASE/'dev/labs/stop_error_runout'))
from acceptance import wait,request


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--exe',type=Path,required=True)
    ap.add_argument('--snapshot',type=Path,required=True)
    ap.add_argument('--output',type=Path,required=True)
    ap.add_argument('--filename',required=True)
    args=ap.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    profile=Path(tempfile.mkdtemp(prefix='tracker-history-copy-'))
    shutil.copy2(args.snapshot,profile/'tracker.sqlite')
    with (out/'offline-repair.log').open('w') as log:
        app=subprocess.Popen([str(args.exe.resolve())],env=dict(os.environ,TRACKER_BENCH_HEADLESS='1',TRACKER20_DATA_DIR=str(profile)),stdout=log,stderr=log)
        try:
            wait(lambda:(profile/'instance.json').exists())
            descriptor=json.loads((profile/'instance.json').read_text());base=f'http://127.0.0.1:{descriptor["port"]}'
            api=lambda path,body=None:request(base+'/api/'+path,body,descriptor['token'])
            data=api('desktop/data');rows=[r for r in data['runs'].values() if r['filename']==args.filename]
            assert len(rows)==1
            detail=api('history_detail',dict(job_key=rows[0]['job_key']))
            assert detail['can_review'] and all(not s['reserved'] for s in detail['candidates'])
            assert api('state')['connections']['connected'] is False
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True);page=browser.new_page()
                page.goto(base+'/desktop');page.locator('#nav-history').click()
                row=page.locator('#history-content .history-row').filter(has_text=args.filename)
                row.get_by_role('button',name='Проверить',exact=True).click()
                page.get_by_role('button',name='Да — проверить списание',exact=True).click()
                select=page.locator('#uid-history-spool');select.wait_for()
                options=select.locator('option').evaluate_all('(options)=>options.map(o=>({value:o.value,disabled:o.disabled}))')
                assert all(not o['disabled'] for o in options)
                page.screenshot(path=str(out/'offline-repair.png'),full_page=True)
                browser.close()
        finally:
            app.terminate();app.wait(timeout=15)
    with sqlite3.connect(args.snapshot.as_uri()+'?mode=ro',uri=True) as before,sqlite3.connect(profile/'tracker.sqlite') as after:
        for sql in ['select * from uid_debits order by job_key,sequence,spool_id','select * from uid_spools order by spool_id']:
            assert before.execute(sql).fetchall()==after.execute(sql).fetchall()
    report=dict(passed=True,history_rows=len(rows),correction_available=True,all_spools_selectable=True,connected=False,balances_unchanged=True)
    (out/'offline-repair-results.json').write_text(json.dumps(report,indent=2));print(report)


if __name__=='__main__':main()

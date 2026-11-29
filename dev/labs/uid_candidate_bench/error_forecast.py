"""Packaged release audit: stop / recoverable error, forecast UI, single receipt.

Uses only loopback simulation, synthetic spool balances and headless Chromium.
Never launches a native window or uses an installed profile.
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

BASE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BASE/'src'))
sys.path.insert(0, str(BASE/'dev/labs/stop_error_runout'))
from acceptance import port, wait, request
from backup import create_backup
from storage import Store
from playwright.sync_api import sync_playwright, expect


def exercise(exe, out, scenario, pw, version):
    out.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix='tracker-error-forecast-'))
    profile = root/'profile'
    descriptor = {}
    app = sim = browser = None
    checks = []; observations = {}; errors = []
    def check(name, condition):
        checks.append(dict(name=name, passed=bool(condition)))
        if not condition:
            raise AssertionError(name)
    def base(): return f'http://127.0.0.1:{descriptor["port"]}'
    def api(path, body=None): return request(base()+'/api/'+path, body, descriptor['token'])
    def state(): return api('state')
    def desktop(): return api('desktop/data')
    def balances(s): return {v['spool_id']:v['remaining_mg'] for v in s['spools']}
    def launch(log):
        nonlocal app, descriptor
        old = descriptor.get('token')
        app = subprocess.Popen([str(exe)], env=dict(os.environ,
            TRACKER_BENCH_HEADLESS='1', TRACKER20_DATA_DIR=str(profile)), stdout=log, stderr=log)
        def ready():
            nonlocal descriptor
            descriptor = json.loads((profile/'instance.json').read_text())
            return descriptor['token'] != old and state()
        wait(ready)
    def save(name):
        s = state(); d = desktop()
        observations[name] = dict(spools=s['spools'], debits=s['debits'], jobs=s['jobs'],
                                  runs=d['runs'], forecast=d['current_print_forecast'], monitor=d['monitor'])
        return s, d
    with (out/'process.log').open('w') as log:
        try:
            p = port(); url = f'http://127.0.0.1:{p}'
            sim = subprocess.Popen([sys.executable, str(Path(__file__).with_name('simulator.py')), str(p)], stdout=log, stderr=log)
            wait(lambda:request(url+'/ready'))
            event = lambda action, **kw:request(url+'/event', dict(action=action, **kw))
            launch(log)
            seed = Store(root/'seed')
            def fixture(d):
                d['language'] = 'ru'; d['printer'].update(host='127.0.0.1', port=p)
                d['spools'] = {'test-spool':dict(name='PLA — стенд', material='PLA', color='#ff7f26', remaining_g=500)}
                d['slots'] = {'1':'test-spool', '2':'', '3':'', '4':''}
            seed.update(fixture); package = create_backup(seed, '1.3.3')
            preview = api('validate_backup', dict(package=package))
            api('restore_backup', dict(package=package, expected_revision=preview['current_revision'], confirmed=True))
            api('connections_start', dict(confirmed=True))
            wait(lambda:request(url+'/ready')['result']['motion_clients'])
            wait(lambda:state()['manual_assignments'][0]['confirmed'])
            before, _ = save('before')
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(viewport=dict(width=1280, height=1000))
            page.on('pageerror', lambda e:errors.append(str(e)))
            page.goto(base()+'/desktop')
            filename = scenario+'.gcode'
            event('start', filename=filename)
            wait(lambda:state()['recovery_plans'])
            wait(lambda:len(desktop()['current_print_forecast']) == 1)
            expect(page.locator('.dash-head-forecast')).to_have_count(1)
            check('packaged interface matches '+version, page.evaluate('DESKTOP_VERSION') == version)
            forecast = page.locator('.dash-head-forecast').inner_text()
            check('visible forecast includes planned grams and remaining balance', '18,42' in forecast and '481,6' in forecast)
            # Observe the rendered forecast across multiple automatic polling cycles.
            def watch(label, seconds=9):
                samples=[]; until=time.monotonic()+seconds
                while time.monotonic()<until:
                    samples.append(page.evaluate('''()=>({count:document.querySelectorAll('.dash-head-forecast').length,
                        text:document.querySelector('.dash-head-forecast')?.textContent,
                        dialog:!!document.querySelector('#uid-history-dialog[open]')})'''))
                    page.wait_for_timeout(200)
                observations[label+'_ui_samples'] = samples
                check(label+': forecast never disappears between polls', all(s['count']==1 and '18,42' in (s['text'] or '') for s in samples))
                check(label+': no premature accounting dialog', all(not s['dialog'] for s in samples))
                s,d=save(label)
                check(label+': one job and one history row', len(s['jobs'])==len(d['runs'])==1)
                page.screenshot(path=str(out/(label+'.png')), full_page=True)
            event('motion', stamp=1, length=100)
            watch('printing')
            if not scenario.startswith('user_stop'):
                event('pause_error' if scenario=='paused_error_resume' else 'error')
                wait(lambda:desktop()['monitor']['state'] == ('paused' if scenario=='paused_error_resume' else 'error'))
                watch('error_pause' if scenario=='paused_error_resume' else 'firmware_error')
                s=state()
                check('recoverable error does not deduct or create a second job', not s['debits'] and len(s['jobs'])==1)
                check('balance unchanged while waiting for resume', balances(s)==balances(before))
                event('resume')
                wait(lambda:desktop()['monitor']['state']=='printing')
                expect(page.locator('.dash-head-forecast')).to_have_count(1)
                watch('resumed')
                event('motion', stamp=2, length=50)
                event('complete')
                expected = 447
            else:
                event('cancel', history_total=99.32052 if scenario=='user_stop_history_drift' else 100)
                event('motion', stamp=2, length=-2, count_usage=False)
                expected = 298
            wait(lambda:len(state()['debits'])==1, timeout=40)
            # Terminal capture and history retries must not create a second receipt.
            page.wait_for_timeout(12000)
            final, d = save('final')
            key=final['jobs'][0]['job_key']; detail=api('history_detail', dict(job_key=key))
            observations['final_detail']=detail
            check('automatic exact debit once', len(final['debits'])==1 and final['debits'][0]['delta_mg']==expected)
            check('remaining balance equals initial minus debit', balances(final)=={'test-spool':500000-expected})
            check('one history row after terminal polling', len(final['jobs'])==len(d['runs'])==1)
            check('accounted history requires no manual confirmation', detail['review_block']=='already_accounted' and not detail['can_review'])
            page.locator('#nav-history').click()
            row=page.locator('#history-content .history-row').filter(has_text=filename)
            expect(row).to_have_count(1); expect(row).to_contain_text('Учтено')
            expect(row).not_to_contain_text('Нужна проверка')
            page.screenshot(path=str(out/'history-accounted.png'), full_page=True)
            page.close()
            api('connections_stop', dict(confirmed=True));app.terminate();app.wait(15);app=None
            launch(log)
            api('connections_start', dict(confirmed=True))
            wait(lambda:request(url+'/ready')['result']['motion_clients'])
            page=browser.new_page(viewport=dict(width=1280,height=1000))
            page.on('pageerror', lambda e:errors.append(str(e)))
            page.goto(base()+'/desktop');page.wait_for_timeout(12000)
            restarted,d=save('restarted')
            check('restart/reconnect never repeats the debit', restarted['debits']==final['debits'])
            check('restart/reconnect preserve balance and one history row', balances(restarted)==balances(final) and len(d['runs'])==len(restarted['jobs'])==1)
            page.locator('#nav-history').click()
            row=page.locator('#history-content .history-row').filter(has_text=filename)
            expect(row).to_have_count(1);expect(row).to_contain_text('Учтено');expect(row).not_to_contain_text('Нужна проверка')
            page.screenshot(path=str(out/'history-after-restart.png'), full_page=True)
            check('no JavaScript errors', not errors)
            notices=(profile/'logs/tracker.log').read_text().count('Print-end reminder state=')
            observations['print_end_reminders']=notices
            check('one completion reminder including after restart',notices==1)
            api('connections_stop', dict(confirmed=True))
        except Exception as exc:
            observations['failure']=repr(exc)
            try:save('failure_state')
            except Exception:pass
        finally:
            if browser:browser.close()
            for proc in (app,sim):
                if proc and proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(15)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait(5)
    result=dict(scenario=scenario,passed=bool(checks) and all(c['passed'] for c in checks) and 'failure' not in observations,
                checks=checks,observations=observations,errors=errors,profile=str(profile))
    (out/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    return {k:v for k,v in result.items() if k not in ('observations','profile')}


def main():
    p=argparse.ArgumentParser();p.add_argument('--exe',required=True,type=Path);p.add_argument('--output',required=True,type=Path)
    p.add_argument('--scenarios',nargs='+',default=['user_stop','user_stop_history_drift','paused_error_resume','error_state_resume'])
    p.add_argument('--version',default='2.1.1');p.add_argument('--expected-sha',required=True)
    args=p.parse_args();exe=args.exe.resolve();out=args.output.resolve();out.mkdir(parents=True,exist_ok=True)
    digest=hashlib.sha256(exe.read_bytes()).hexdigest()
    assert digest==args.expected_sha, 'Executable does not match the release artifact'
    results=[]
    with sync_playwright() as pw:
        for scenario in args.scenarios:
            result=exercise(exe,out/scenario,scenario,pw,args.version);results.append(result)
            print(json.dumps(result,ensure_ascii=False),flush=True)
    summary=dict(version=args.version,executable_sha256=digest,results=results,headless=True,
                 installed_profile_used=False,real_printer_used=False,native_macos_gui_tested=False,windows_gui_tested=False)
    (out/'results.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
    return 0 if all(r['passed'] for r in results) else 1


if __name__=='__main__':raise SystemExit(main())

"""Headless dropdown acceptance against source or the final packaged executable."""
import argparse, hashlib, json, os, subprocess, sys, tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(BASE / 'src'))
sys.path.insert(0, str(BASE / 'dev/labs/stop_error_runout'))
from acceptance import wait, request
from tracker_uid_catalog import UidCatalog
from tracker_uid_accounting import UidAccounting
from tracker_uid_library import Library


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--exe', type=Path)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--baseline', action='store_true')
    args = ap.parse_args()
    out = args.output.resolve(); out.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix='tracker-picker-'))
    catalog = UidCatalog(profile / 'tracker.sqlite')
    library = Library(UidAccounting(catalog))
    library.save_settings({'language':'ru', 'printers':[dict(id='bench', name='U1 — стенд', url='http://127.0.0.1:19845')]}, library.settings()['revision'])
    for sid, color in [('black','#151A1C'), ('white','#FFFFFF'), ('orange','#FF7F26'), ('green','#299467'), ('unknown',''), ('invalid','red;display:none')]:
        catalog.register_manual('Generic Basis' if sid in ('black','white') else sid, 390800,
                                spool_id=sid, details=dict(material='PLA', color=color))
    tagged = catalog.register('04112233', 'Tagged PLA', 500000)['spool_id']
    with catalog.db:
        catalog.db.execute('INSERT INTO spool_details VALUES(?,?)', (tagged,json.dumps(dict(material='PLA', color='#ff0000'))))
    catalog.register_manual('Archived spool', 10000, spool_id='archived', details=dict(archived=True, color='#ff00ff'))
    catalog.close()
    command = [str(args.exe.resolve())] if args.exe else [sys.executable, str(BASE/'run_tracker.py')]
    with (out/'app.log').open('w') as log:
        app = subprocess.Popen(command, env=dict(os.environ, TRACKER_BENCH_HEADLESS='1', TRACKER20_DATA_DIR=str(profile)), stdout=log, stderr=log)
        try:
            wait(lambda:(profile/'instance.json').exists())
            descriptor = json.loads((profile/'instance.json').read_text())
            base = f'http://127.0.0.1:{descriptor["port"]}'
            api = lambda path: request(base+'/api/'+path, token=descriptor['token'])
            before = api('state')
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                page = browser.new_page(viewport=dict(width=1280,height=950)); errors=[]
                page.on('pageerror', lambda error:errors.append(str(error)))
                page.goto(base+'/desktop')
                page.locator('#nav-spools').click()
                page.locator('[data-inventory-tab=slots]').click()
                page.wait_for_function("!fullLoadInFlight && document.querySelector('[name=slot_1] option[value=white]')")
                if not args.baseline:
                    assert page.evaluate('DESKTOP_VERSION') == '2.1.1'
                if args.baseline:
                    page.screenshot(path=str(out/'before.png'), full_page=True)
                else:
                    check_picker(page, out, tagged)
                assert not errors, errors
                browser.close()
            after = api('state')
            for field in ('spools','debits','manual_assignments'):
                assert after[field] == before[field], field
            assert not after['connections']['connected']
        finally:
            app.terminate(); app.wait(timeout=15)
    result = dict(passed=True, headless=True, baseline=args.baseline, balances_unchanged=True, real_printer_used=False,
                  executable=str(args.exe) if args.exe else 'source',
                  executable_sha256=hashlib.sha256(args.exe.read_bytes()).hexdigest() if args.exe else None)
    (out/'results.json').write_text(json.dumps(result, indent=2)); print(result)


def check_picker(page, out, tagged):
    from playwright.sync_api import expect
    trigger = page.locator('#spool-picker-slot_1')
    popup = page.locator('#spool-picker-slot_1-options')
    option = lambda sid:popup.locator(f'[data-value="{sid}"]')
    select = page.locator('[name=slot_1]')
    trigger.click()
    expect(popup).to_be_visible()
    assert option('black').inner_text() == option('white').inner_text()
    assert option('black').locator('.spool-picker-dot').evaluate('(e)=>getComputedStyle(e).backgroundColor') == 'rgb(21, 26, 28)'
    assert option('white').locator('.spool-picker-dot').evaluate('(e)=>getComputedStyle(e).backgroundColor') == 'rgb(255, 255, 255)'
    assert option(tagged).locator('.spool-picker-dot').count() == 0
    for sid in ('unknown','invalid'):
        assert option(sid).locator('.spool-picker-dot-unknown').count() == 1
    assert option('archived').count() == 0
    page.screenshot(path=str(out/'dropdown.png'), full_page=True)
    option('white').click()
    assert select.input_value() == 'white'
    assert page.evaluate("new FormData(document.getElementById('slots-form')).get('slot_1')") == 'white'
    expect(trigger.locator('.spool-picker-dot')).to_have_css('background-color','rgb(255, 255, 255)')
    expect(page.locator('.gd-head-copy').first).to_contain_text('Выбор ещё не сохранён')
    # Esc and Tab dismiss an exploratory choice without changing the form.
    trigger.press('ArrowDown');trigger.press('End');trigger.press('Escape')
    assert select.input_value() == 'white'
    trigger.press('ArrowDown');trigger.press('Home');trigger.press('Tab')
    assert select.input_value() == 'white'
    expect(popup).not_to_be_visible()
    trigger.focus();trigger.press('ArrowDown');trigger.press('Home');trigger.press('Enter')
    assert select.input_value() == ''
    trigger.press('g');trigger.press('Enter')
    assert select.input_value() == 'black'  # First equal-name spool by ID.
    trigger.click();option('white').click()
    # Balance polling changes labels without resetting the pending white choice.
    trigger.click()
    page.evaluate("document.querySelector('[name=slot_1] option[value=white]').textContent='Generic Basis (388,8 гр., PLA)'")
    expect(option('white')).to_contain_text('388,8')
    assert select.input_value() == 'white'
    expect(trigger).to_be_focused()
    page.locator('#t-slots-hdr').click();expect(popup).not_to_be_visible()
    # Upward placement, small window, long list: popup stays within viewport.
    page.set_viewport_size(dict(width=540,height=600))
    last = page.locator('#spool-picker-slot_4');last.scroll_into_view_if_needed();last.click()
    box = page.locator('#spool-picker-slot_4-options').bounding_box()
    assert box['x'] >= 0 and box['x']+box['width'] <= 541
    assert box['y'] >= 0 and box['y']+box['height'] <= 601
    page.screenshot(path=str(out/'dropdown-small.png'), full_page=True)
    last.press('Escape')
    page.set_viewport_size(dict(width=1280,height=950))
    page.evaluate('loadData()')
    assert page.locator('.spool-picker-popup').count() == 4
    assert select.input_value() == ''  # Unsaved form has not written an assignment.
    trigger.click();option('orange').click()
    page.screenshot(path=str(out/'selected.png'), full_page=True)


if __name__ == '__main__':
    main()

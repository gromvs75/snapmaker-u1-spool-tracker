"""Verify the public Windows release in its own WebView2 window and Win32 menu."""
import json
import os
import platform
import re
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import win32gui
from PIL import ImageGrab
from playwright.sync_api import expect, sync_playwright
from pywinauto import Desktop
from pywinauto.keyboard import send_keys

ROOT = Path(__file__).resolve().parents[3]
sys.path.extend([str(ROOT/'dev'), str(ROOT/'dev/labs/stop_error_runout')])
from acceptance import create_backup, port, request, Store, wait
from observer_fixture import payload
from tracker_tray_locale import labels
from tracker_forecast_labels import TEXT

OUT = ROOT/'output/windows-224'
OUT.mkdir(parents=True, exist_ok=True)
POPUPS = {'NotifyIconOverflowWindow', 'TopLevelWindowForOverflowXamlIsland'}


def menu_rows(case, lang):
    desktop = Desktop(backend='uia')
    bar = desktop.window(class_name='Shell_TrayWnd')

    def tray_icon():
        buttons = bar.descendants(control_type='Button')
        for window in desktop.windows():
            if window.element_info.class_name in POPUPS:
                buttons.extend(window.descendants(control_type='Button'))
        return next((b for b in buttons if b.window_text() == 'Tracker 2.2.4' and b.is_visible()), None)

    icon = tray_icon()
    if not icon:
        expand = next(b for b in bar.descendants(control_type='Button') if 'hidden icons' in b.window_text().lower())
        expand.click_input()
        icon = wait(tray_icon)
    icon.click_input(button='right')
    try:
        # Read the actual popup HMENU produced by the packaged pystray backend.
        import ctypes
        from ctypes import wintypes
        user = ctypes.windll.user32
        user.SendMessageW.restype = wintypes.LPARAM
        user.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user.GetMenuItemCount.argtypes = [wintypes.HMENU]
        user.GetMenuStringW.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT]
        popup = wait(lambda: win32gui.FindWindow('#32768', None))
        menu = wait(lambda: user.SendMessageW(popup, 0x01E1, 0, 0))
        rows = []
        for i in range(user.GetMenuItemCount(menu)):
            buf = ctypes.create_unicode_buffer(2048)
            user.GetMenuStringW(menu, i, buf, len(buf), 0x400)
            if buf.value:
                rows.append(buf.value)
        (OUT/(case+'-tray.json')).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
        ImageGrab.grab().save(OUT/(case+'-tray.png'))
        assert all(labels(lang)[k] in rows for k in ('open', 'configure', 'quit')), rows
        if lang in ('de', 'en', 'es'):
            assert not re.search('[А-Яа-яЁё]', '\n'.join(rows)), rows
        return rows
    finally:
        send_keys('{ESC}')
        time.sleep(.4)


def exercise(exe):
    assert platform.machine().lower() in ('amd64','x86_64') and struct.calcsize('P') == 8
    with exe.open('rb') as binary:
        binary.seek(0x3c)
        binary.seek(int.from_bytes(binary.read(4), 'little'))
        assert binary.read(6) == b'PE\x00\x00\x64\x86'
    root = Path(tempfile.mkdtemp())
    profile = root/'profile'
    p, cdp = port(), port()
    base = f'http://127.0.0.1:{p}'
    sim = subprocess.Popen([sys.executable, str(Path(__file__).with_name('simulator.py')), str(p), '--single-t3'])
    app = None
    try:
        wait(lambda: request(base+'/ready'))
        app = subprocess.Popen([str(exe)], env=dict(os.environ, TRACKER20_DATA_DIR=str(profile), TRACKER_BENCH_WEBVIEW_PORT=str(cdp)))
        inst = wait(lambda: json.loads((profile/'instance.json').read_text(encoding='utf-8')))
        def api(path, body=None):
            return request(f'http://127.0.0.1:{inst["port"]}/api/'+path, body, inst['token'])
        seed = Store(root/'seed')
        def fixture(data):
            data['printer'].update(name='U1', host='127.0.0.1', port=p)
            data['spools'] = {key:dict(name=name, material='PLA', remaining_g=g)
                              for key,name,g in [('white','White PLA',862.206),('red','Red PLA',108.47)]}
            data['slots'] = {'1':'','2':'','3':'white','4':'red'}
        seed.update(fixture)
        pkg = create_backup(seed,'1.3.3')
        revision = api('validate_backup',dict(package=pkg))['current_revision']
        api('restore_backup',dict(package=pkg,expected_revision=revision,confirmed=True))
        api('connections_start', dict(confirmed=True))
        wait(lambda: request(base+'/ready')['result']['motion_clients'])
        def ledger():
            state = api('state')
            return sorted(x['remaining_mg'] for x in state['spools']), state['debits']
        before = ledger()
        assert before == ([108470,862206], [])
        target = profile/'slices/Dec_10/demo#42#1/Metadata/.42.1.gcode'
        target.parent.mkdir(parents=True, exist_ok=True)
        def slice_for(weights):
            scratch = target.with_suffix('.tmp')
            scratch.write_bytes(payload(weights))
            scratch.replace(target)
        slice_for('0,0,17.75,0')
        wait(lambda: request(f'http://127.0.0.1:{cdp}/json/version'))
        handle = wait(lambda: win32gui.FindWindow(None, 'Snapmaker U1 Spool Tracker 2.2.4'))
        assert win32gui.IsWindowVisible(handle)
        from urllib.request import urlopen
        gui = f'http://127.0.0.1:{inst["port"]}'
        with urlopen(gui, timeout=10) as response:
            print('Desktop HTTP', response.status, 'language picker present:', b'lang-picker' in response.read(), flush=True)
        def targets():
            return [t.get('url','').split('?')[0] for t in request(f'http://127.0.0.1:{cdp}/json/list') if t.get('type')=='page']
        try:
            wait(lambda: any(t.startswith(gui) for t in targets()), timeout=45)
        finally:
            print('WebView2 page URLs:', targets(), flush=True)
        with sync_playwright() as pw:
            browser = pw.chromium.connect_over_cdp(f'http://127.0.0.1:{cdp}')
            pages = [p for c in browser.contexts for p in c.pages]
            print('Attached pages:', [p.url.split('?')[0] for p in pages], flush=True)
            page = next((p for p in pages if p.url.startswith(gui)), pages[0])
            page.wait_for_url(gui+'/**',timeout=45000)
            page.set_default_timeout(45000)
            cards = page.locator('#sidebar-slots .sidebar-slot')
            def inspect(case, lang, tool, balance, active=False):
                decimal = '.' if lang=='en' else ','
                usage = '17'+decimal+'75'
                result = balance.replace('.',decimal)
                forecast = cards.nth(tool).locator('.dash-next-forecast' if active else '.dash-head-forecast')
                expect(forecast).to_contain_text(usage, timeout=45000)
                expect(forecast).to_contain_text(result)
                expect(forecast).to_be_visible()
                expect(cards.nth(5-tool).locator('.dash-next-forecast' if active else '.dash-head-forecast')).to_have_count(0)
                if active:
                    current=cards.nth(3).locator('.dash-head-forecast').first
                    expect(current).to_contain_text('90,42', timeout=45000)
                page.screenshot(path=str(OUT/(case+'-window.png')), full_page=True)
                time.sleep(2)
                rows=menu_rows(case,lang)
                assert TEXT[lang]['next' if active else 'idle'] in rows, rows
                estimates=[r for r in rows if r.startswith(('T0','T1','T2','T3')) and usage in r]
                assert len(estimates)==1 and estimates[0].startswith(f'T{tool} ·') and result in estimates[0], rows
                if active:
                    assert TEXT[lang]['current'] in rows and any(r.startswith('T3 ·') and '90,42' in r for r in rows), rows
                print('PASS',case,estimates[0],flush=True)

            for lang in ('en','uk','es','ru','de'):
                page.locator('#lang-picker').select_option(lang)
                inspect('idle-'+lang,lang,2,'844.46')
            slice_for('0,0,0,17.75')
            inspect('changed-to-T3','de',3,'90.72')
            slice_for('0,0,17.75,0')
            inspect('back-to-T2','de',2,'844.46')
            request(base+'/event',dict(action='start',filename='red-job.gcode'))
            wait(lambda: api('desktop/data')['current_print_forecast'], timeout=60)
            inspect('current-T3-next-T2','de',2,'844.46',active=True)
            assert ledger() == before
            print('PASS forecasts leave both balances and the debit ledger intact',flush=True)
    except Exception:
        ImageGrab.grab().save(OUT/'failure-desktop.png')
        log = profile/'logs/tracker.log'
        if log.exists():
            import shutil
            shutil.copyfile(log,OUT/'isolated-tracker.log')
        raise
    finally:
        if app and app.poll() is None:
            app.terminate()
            app.wait(20)
        sim.terminate()
        sim.wait(10)


if __name__ == '__main__':
    exercise(Path(sys.argv[1]).resolve())

import threading
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

from dev.klipper.tracker_uid import decode_json_tag
from test_accounting import setup_plan
from test_desktop_services import Fleet
from test_uid_motion_adapter import evidence, history
from tracker_uid_gui import serve
from tracker_uid_recovery import mass
from tracker_uid_session import Session


@pytest.fixture
def printing(tmp_path):
    profile = tmp_path / 'profile'
    url = 'http://127.0.0.1:22091'
    app = Session(profile, fleet_factory=Fleet, allowed_urls=[url])
    try:
        app.call('save_settings', values=dict(language='ru', printers=[dict(id='a', name='U1 · стенд', url=url)]),
                 expected_revision=app.call('settings')['revision'])
        app.call('connect_printers', confirmed=True)
        app.call('register_manual', 'PLA Basic', 500000, spool_id='manual', details={
            'material': 'PLA', 'color': '#73a2f1', 'nominal_weight_g': 500})
        app.call('assign_manual', 'a', '0', 'manual', confirmed=True)
        uid = '04112233445566'
        sid = app.call('register', uid, 'SnapSpeed PLA', 120000)['spool_id']
        tag = decode_json_tag(bytes.fromhex(uid), b'{"brand":"Snapmaker","material":"PLA","color":"e85641"}')
        app.fleet.fleet.value['a']['channels']['3'] = dict(state='present', uid=uid, tag=tag)
        app.call('register_manual', 'PETG Basic', 850000, spool_id='idle', details={
            'material': 'PETG', 'color': '#a7b49c', 'nominal_weight_g': 1000})
        app.call('assign_manual', 'a', '1', 'idle', confirmed=True)
        store, *_ = setup_plan(tmp_path)
        capture = evidence(store)
        capture['start'] = app.call('inventory_snapshot', 'a')
        capture['profile']['logical_weights'] = [30, 0, 0, 12]
        capture['heads'][0]['net_mm'] = 7500
        capture['heads'][3]['net_mm'] = 3000
        capture['comparison']['printer_total_mm'] = 10500
        capture['terminal_state'] = 'completed'
        started = app.call('start', 'a', filename='job.gcode', observed_at=1010,
                           capture_id=capture['capture_id'], epoch=capture['epoch'],
                           start=capture['start'], channels=['0', '3'])
        assert started['status'] == 'started'
        app.call('history', 'a', [history()])
        yield app, sid, capture, started['job_key']
    finally:
        app.close()


def observe(app, state='printing'):
    app.call('monitor_status', 'a', {
        'print_stats': {'state': state, 'filename': 'job.gcode', 'print_duration': 492},
        'display_status': {'progress': .72}, 'toolhead': {'extruder': 'extruder'},
    })


def record(app, capture, manual, tagged):
    observe(app)
    app.call('live_usage', 'a', capture['epoch'], capture['capture_id'], {'0': manual, '3': tagged})


def test_last_usage_survives_disconnect_instead_of_spending_it(printing):
    app, tagged, capture, _ = printing
    record(app, capture, 4, 1)
    first = app.call('desktop_snapshot')
    assert first['live_spools']['manual'] == dict(printer_id='a', tool='T0', used_g=4, remaining_g=496, state='live')
    assert first['spools']['manual']['remaining_g'] == 500
    observe(app, 'paused')
    assert app.call('desktop_snapshot')['live_spools'][tagged]['state'] == 'paused'
    app.call('live_usage', 'a', capture['epoch'], capture['capture_id'], {'0': 4.2, '3': 1})
    app.call('disconnected', 'a')
    record(app, capture, 10, 10)
    sample = app.call('desktop_snapshot')['live_spools']
    assert sample['manual']['state'] == 'last'
    assert sample['manual']['used_g'] == 4.2
    observe(app, 'complete')
    assert app.call('desktop_snapshot')['live_spools']['manual']['state'] == 'last'
    assert not app.call('inspect')['debits']
    package = app.call('backup_package')
    app.call('disconnect_printers', confirmed=True)
    review = app.call('validate_backup', package=package)
    assert review['migrated_tables'] == []
    app.call('restore_backup', package=package, expected_revision=review['current_revision'], confirmed=True)
    assert not app.call('desktop_snapshot')['live_spools']


def test_history_shows_last_sample_after_hard_stop(printing):
    app, _, capture, key = printing
    plan = dict(capture['profile'], file_sha256='a'*64, replenished=[0, 1, 2, 3])
    assert app.call('recovery_profile', 'a', history(), plan) == 'saved'
    record(app, capture, 4.2, 1)
    app.call('disconnected', 'a')
    job = history('klippy_shutdown')
    job.pop('filament_used', None)
    app.call('history', 'a', [job])
    detail = app.call('history_detail', job_key=key)
    assert detail['usage_proposal']['basis'] == 'last_motion_estimate'
    assert detail['accounted_mg'] == 5200
    assert not detail['can_review']
    data = app.call('desktop_snapshot')
    assert data['spools']['manual']['remaining_g'] == 495.8
    assert data['spools'][capture['start']['slots']['4']]['remaining_g'] == 119
    assert not data['live_spools']

    server = serve(app, app.fleet)
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page()
            page.goto(f'http://127.0.0.1:{server.server_port}/desktop')
            page.locator('#nav-history').click()
            row = page.locator('.graphite-history-list .history-row').filter(has_text='job.gcode')
            expect(row).to_contain_text('Учтено')
            row.get_by_role('button', name='Открыть', exact=True).click()
            dialog = page.locator('#uid-history-dialog')
            expect(dialog).to_contain_text('Последнее измерение: 5,2 г')
            expect(dialog).to_contain_text('Всего уже учтено: 5,2 г')
            browser.close()
    finally:
        server.shutdown()
        worker.join()
        server.server_close()


def test_live_cards_follow_two_spools_then_only_final_totals_are_booked(printing):
    app, tagged, capture, key = printing
    record(app, capture, 10.1, 2.34)
    server = serve(app, app.fleet)
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport=dict(width=1280, height=1040))
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.add_init_script('''
                window.animatedText = [];
                const animate = Element.prototype.animate;
                Element.prototype.animate = function(...args) {
                    if (this.matches('.head-remaining,.dash-live-usage strong,.graphite-balance'))
                        window.animatedText.push(this.textContent);
                    return animate.apply(this,args);
                };
            ''')
            page.goto(f'http://127.0.0.1:{server.server_port}/desktop')
            cards = page.locator('#sidebar-slots .sidebar-slot')
            t0, t1, t3 = cards.nth(0), cards.nth(1), cards.nth(3)
            expect(t0.locator('.head-remaining')).to_have_text('≈ 489,9 гр.')
            expect(t0.locator('.dash-live-usage strong')).to_have_text('≈ 10,1 гр.')
            expect(t0.locator('[role=meter]')).to_have_attribute('aria-valuenow', '489.9')
            expect(t1.locator('.dash-live-usage')).to_be_hidden()
            expect(t3.locator('.head-remaining')).to_have_text('≈ 117,66 гр.')
            record(app, capture, 18.42, 4.8)
            expect(t0.locator('.head-remaining')).to_have_text('≈ 481,58 гр.')
            assert page.evaluate('animatedText.includes("≈ 481,58 гр.")')
            assert t0.locator('.dash-balance-track span').evaluate('(e)=>getComputedStyle(e).transitionDuration') == '0.55s'
            out = Path('output/live-spool-balances')
            out.mkdir(parents=True, exist_ok=True)
            page.locator('#sidebar-slots').screenshot(path=str(out/'overview.png'), animations='disabled')
            for width in (960, 390):
                page.set_viewport_size(dict(width=width, height=1040))
                assert t0.evaluate('(e)=>e.scrollWidth<=e.clientWidth+1')
            page.set_viewport_size(dict(width=1280, height=1040))
            page.emulate_media(reduced_motion='reduce')
            before = page.evaluate('animatedText.length')
            record(app, capture, 19.48, 5)
            page.evaluate('pollLive()')
            expect(t0.locator('.head-remaining')).to_have_text('≈ 480,52 гр.')
            assert page.evaluate('animatedText.length') == before
            assert t0.locator('.dash-balance-track span').evaluate('(e)=>getComputedStyle(e).transitionDuration') == '0s'
            page.locator('#nav-spools').click()
            library = page.locator('#spools-table tr[data-spool-id=manual]')
            expect(library.locator('.graphite-balance')).to_have_text('≈ 480,52 гр.')
            expect(library.locator('input').first).to_have_value('500')
            observe(app, 'paused')
            page.evaluate('pollLive()')
            expect(library.locator('.graphite-live-caption')).to_have_text('T0 · На паузе')
            expect(library.locator('.graphite-balance')).to_have_text('≈ 480,52 гр.')
            assert not app.call('inspect')['debits']
            observe(app, 'complete')
            page.evaluate('pollLive()')
            expect(library.locator('.graphite-live-caption')).to_have_text('T0 · Сверяем расход')
            assert app.call('terminal', 'a', capture)['status'] == 'pending'
            completed = history('completed')
            assert app.call('history', 'a', [completed])[0]['status'] == 'applied'
            assert app.call('history', 'a', [completed])[0]['status'] == 'duplicate'
            page.evaluate('pollLive()')
            expect(library.locator('.graphite-live-caption')).to_be_hidden()
            assert not app.call('desktop_snapshot')['live_spools']
            delta_t0 = mass(7500, capture['profile']['parameters'][0])
            delta_t3 = mass(3000, capture['profile']['parameters'][3])
            debits = app.call('history_detail', job_key=key)['debits']
            assert sorted((d['spool_id'], d['delta_mg']) for d in debits) == sorted([
                ('manual', delta_t0), (tagged, delta_t3),
            ])
            balances = {s['spool_id']: s['remaining_mg'] for s in app.call('inspect')['spools']}
            assert balances == {'manual': 500000-delta_t0, tagged: 120000-delta_t3, 'idle': 850000}
            page.locator('#nav-history').click()
            expect(page.locator('.graphite-history-list .history-row').filter(has_text='job.gcode')).to_have_count(1)
            expect(page.locator('.graphite-history-list .history-row').filter(has_text='job.gcode')).to_contain_text('Учтено')
            assert not errors
            browser.close()
    finally:
        server.shutdown()
        worker.join()
        server.server_close()

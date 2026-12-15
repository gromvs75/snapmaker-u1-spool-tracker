"""Offline desktop acceptance test. Only synthetic catalog and slice data."""
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright, expect

from backup import create_backup
from dev.observer_fixture import payload
from storage import Store
from tracker_uid_forecast import SliceForecast
from tracker_uid_gui import serve
from tracker_uid_session import Session


def test_replacement_storage_and_scale_history(tmp_path):
    old = Store(tmp_path / 'old')
    def seed(db):
        db.update(language='ru', safety_margin_g=10)
        db['printer'].update(host='127.0.0.1', port=19991, enabled=True)
        for sid, weight in [('Loaded', 43), ('White PLA', 96), ('Extra', 150), ('Black', 20)]:
            db['spools'][sid] = dict(name=sid, material='PLA', remaining_g=weight, color='#ffffff')
        db['spools']['Loaded']['name'] = 'PLA Basic'
        db['spools']['Black']['color'] = '#151a1c'
        db['slots'].update({'1': 'Loaded', '2': 'Black'})
    old.update(seed)
    folder = tmp_path / 'slices' / 'Test project' / 'Metadata'
    folder.mkdir(parents=True)
    (folder / '.42.3.gcode').write_bytes(payload('78, 0, 0, 0').replace(
        b'; printer_model', b'; filament_colour = #FFFFFFFF\n; filament_type = PLA\n; printer_model'))
    (folder / 'model_settings.config').write_text(
        '<config><plate><metadata key="plater_id" value="2"/>'
        '<metadata key="gcode_file" value="Metadata/.42.3.gcode"/></plate></config>')
    app = Session(tmp_path / 'profile', allowed_urls=[])
    package = create_backup(old, '1.3.3')
    preview = app.call('validate_backup', package=package)
    app.call('restore_backup', package=package, expected_revision=preview['current_revision'], confirmed=True)
    forecast = SliceForecast(app, tmp_path / 'slices')
    forecast.poll()
    forecast.observer.settle = 0
    forecast.poll()
    server = serve(app, app.fleet, forecast=forecast)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    screens = Path('output/spool-tools')
    screens.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport=dict(width=1100, height=920))
            page.set_default_timeout(5000)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{server.server_port}/desktop')
            ui = page.locator
            best = ui('#forecast-replacements .forecast-option').first
            expect(best).to_contain_text('White PLA')
            expect(best.locator('.fc-outcome strong')).to_have_text('≈ 18 г')
            expect(ui('.fc-need strong')).to_have_text('Нужно 88 г')
            expect(ui('.forecast-current .fc-identity b')).to_have_text('43 г')
            expect(ui('.forecast-current .fc-outcome strong')).to_have_text('45 г')
            ui('#forecast-replacements summary').click()
            expect(ui('#forecast-replacements details')).to_contain_text('Extra')
            ui('#forecast-replacements summary').click()
            ui('#forecast-check-heads').click()
            expect(ui('#slots-form')).to_be_visible()
            assert app.call('desktop_snapshot')['slots']['1'] == 'Loaded'
            ui('[data-inventory-tab=library]').click()
            ui('#inventory-create').click()
            ui('#new-name').fill('Spare')
            ui('#new-mat').fill('PETG')
            ui('#new-location').fill('Бокс №2')
            ui('#t-add-btn').click()
            expect(ui('.library-location')).to_have_text('Бокс №2')
            row = ui('#spools-table tr[data-spool-id="White PLA"]')
            row.locator('.inventory-param-button').click()
            ui('#cal-location').fill('Верхняя полка')
            ui('#cal-tare').fill('200')
            with page.expect_response('**/api/desktop/spools/calibration') as response:
                ui('#cal-save').click()
            assert response.value.ok, response.value.text()
            expect(row.locator('.library-location')).to_have_text('Верхняя полка')
            ui('#inventory-search').fill('полка')
            expect(ui('#spools-table tr:visible')).to_have_count(1)
            ui('#inventory-search').fill('')
            page.screenshot(path=str(screens/'library.png'), full_page=True)
            forecast.poll()
            ui('#nav-overview').click()
            expect(best).to_contain_text('Верхняя полка')
            ui('#slice-forecast').screenshot(path=str(screens/'forecast.png'))
            details = ui('#desktop-forecast-details')
            details.locator('summary').click()
            expect(details.locator('.fc-calc-reserve strong')).to_have_text('10 г')
            expect(details.locator('.fc-material-details strong')).to_have_text('78 г')
            expect(details.locator('#desktop-forecast-source')).to_contain_text('Test project')
            expect(details.locator('#forecast-no-debit')).to_be_visible()
            details.locator('.fc-calc').screenshot(path=str(screens/'calculation.png'))
            ui('#slice-forecast').screenshot(path=str(screens/'forecast-details.png'))
            ui('#forecast-replacements summary').click()
            page.set_viewport_size(dict(width=1100,height=1150))
            ui('#slice-forecast').screenshot(path=str(screens/'forecast-expanded.png'))
            ui('#forecast-replacements summary').click()
            details.locator('summary').click()
            for width in (820, 480):
                page.set_viewport_size(dict(width=width,height=920))
                ui('#slice-forecast').screenshot(path=str(screens/f'forecast-{width}.png'))
                assert ui('#slice-forecast').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            page.set_viewport_size(dict(width=1100,height=920))
            details.locator('summary').click()
            for lang, caption in [('de','Ersatz aus der Bibliothek'), ('en','Library replacement'),
                                  ('es','Repuesto de la biblioteca'), ('uk','Заміна з бібліотеки'),
                                  ('ru','Замена из библиотеки')]:
                ui('#lang-picker').select_option(lang)
                expect(ui('#forecast-replacements')).to_contain_text(caption)
                expect(best).to_contain_text('Верхняя полка')
                expect(details.locator('.fc-calc')).to_be_visible()
                for width in (820, 480):
                    page.set_viewport_size(dict(width=width,height=920))
                    assert details.evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            details.locator('.fc-calc').screenshot(path=str(screens/'calculation-480.png'))
            page.set_viewport_size(dict(width=1100,height=920))
            details.locator('summary').click()
            ui('#nav-spools').click()
            row.locator('.graphite-actions-open').click()
            ui('[data-action=weigh]').click()
            expect(ui('#scale-tare')).to_have_value('200')
            ui('#scale-gross').fill('199')
            expect(ui('#graphite-balance-save')).to_be_disabled()
            ui('#scale-gross').fill('290')
            expect(ui('#scale-preview')).to_contain_text('-6 г')
            ui('#graphite-balance-ack').check()
            ui('#scale-gross').fill('285.25')
            expect(ui('#graphite-balance-ack')).not_to_be_checked()
            expect(ui('#scale-preview')).to_contain_text('-10,75 г')
            assert app.call('desktop_snapshot')['spools']['White PLA']['remaining_g'] == 96
            ui('#graphite-balance-dialog').screenshot(path=str(screens/'scale.png'))
            ui('#graphite-balance-ack').check()
            def lose_reply(route):
                assert route.fetch().ok
                route.abort()
            page.route('**/api/desktop/spools/weigh', lose_reply)
            ui('#graphite-balance-save').click()
            expect(ui('#graphite-balance-result')).to_contain_text('Ответ не получен')
            page.unroute('**/api/desktop/spools/weigh', lose_reply)
            ui('#graphite-balance-ack').check()
            with page.expect_response('**/api/desktop/spools/weigh') as response:
                ui('#graphite-balance-save').click()
            assert response.value.json()['status'] == 'duplicate'
            expect(ui('#graphite-balance-dialog')).not_to_be_visible()
            ui('#nav-history').click()
            ui('#scale-history summary').click()
            expect(ui('#scale-history')).to_contain_text('White PLA · -10,75 г')
            ui('#scale-history').screenshot(path=str(screens/'history.png'))
            forecast.poll()
            ui('#nav-overview').click()
            expect(best).to_contain_text('Extra')
            # A second head needs black PLA. Its shortage cannot reuse the white spare.
            (folder / '.42.3.gcode').write_bytes(payload('78, 40, 0, 0').replace(
                b'; printer_model', b'; filament_colour = #ffffff;#151a1c\n; filament_type = PLA;PLA\n; printer_model'))
            forecast.poll()
            forecast.poll()
            expect(ui('.fc-comparison')).to_have_count(2)
            expect(ui('.fc-comparison').last.locator('.fc-empty')).to_be_visible()
            expect(ui('.fc-comparison').first.locator('.forecast-option')).to_contain_text('Extra')
            app.call('create_spool', 'X'*100, 54, details=dict(
                material='PLA', color='#151a1c', storage_location='Ф'*100))
            forecast.poll()
            expect(ui('.fc-comparison').last.locator('.forecast-location')).to_have_text('Ф'*100)
            for width in (820, 480):
                page.set_viewport_size(dict(width=width,height=920))
                assert ui('#slice-forecast').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            ui('#desktop-forecast-details summary').click()
            expect(ui('#forecast-no-debit')).to_be_visible()
            expect(ui('.fc-material-details>span')).to_have_count(2)
            second = ui('.fc-material-details>span').last
            expect(second.locator('b')).to_have_text('T1')
            expect(second.locator('strong')).to_have_text('40 г')
            (folder / '.42.3.gcode').unlink()
            forecast.poll()
            expect(ui('.fc-comparison')).to_have_count(0)
            expect(ui('#forecast-check-heads')).not_to_be_visible()
            expect(ui('#forecast-status')).to_contain_text('Ожидаем')
            assert not errors
            browser.close()
        assert not app.connected and not app.call('inspect')['debits']
        assert app.call('desktop_snapshot')['slots']['1'] == 'Loaded'
        backup = app.call('backup_package')
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        app.close()
    copy = Session(tmp_path / 'restored', allowed_urls=[])
    try:
        check = copy.call('validate_backup', package=backup)
        copy.call('restore_backup', package=backup, expected_revision=check['current_revision'], confirmed=True)
        data = copy.call('desktop_snapshot')
        assert data['spools']['White PLA']['storage_location'] == 'Верхняя полка'
        assert data['spools']['White PLA']['tare_g'] == 200
        assert data['spools']['White PLA']['remaining_g'] == 85.25
        edit, = data['adjustments']
        assert edit['adjustment_mg'] == -10750 and not data['runs']
    finally:
        copy.close()

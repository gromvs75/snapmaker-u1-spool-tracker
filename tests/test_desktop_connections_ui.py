"""A late full-screen refresh must not undo a completed connection action."""
import threading
from playwright.sync_api import expect, sync_playwright
from tracker_uid_session import Session
from tracker_uid_gui import serve
from test_desktop_services import Fleet


def test_add_while_connected_keeps_existing_monitor_and_backup_cards(tmp_path):
    a = 'http://127.0.0.1:19101'
    b = 'http://127.0.0.1:19102'
    app = Session(tmp_path/'profile', allowed_urls=[a,b], fleet_factory=Fleet)
    app.call('save_settings', values=dict(language='ru', printers=[dict(id='a', name='Bench', url=a)],
                                           selected_printer='a'), expected_revision=app.call('settings')['revision'])
    app.call('connect_printers', confirmed=True)
    app.call('monitor_status', 'a', {'print_stats': {'state':'printing', 'filename':'active.gcode'}})
    original = app.fleet.fleet
    server = serve(app,app.fleet)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={'width':1100,'height':750})
            page.goto(f'http://127.0.0.1:{server.server_port}/desktop')
            connection = page.locator('#desktop-printer-connection')
            expect(connection).to_have_text('Подключён')
            expect(connection).to_have_attribute('data-connected','true')
            expect(page.locator('#desktop-printer-picker + #desktop-printer-connection + #desktop-printer-add')).to_be_enabled()
            page.locator('#desktop-printer-add').click()
            page.locator('#desktop-printer-name').fill('Second')
            page.locator('#printer-host').fill('127.0.0.1')
            page.locator('#printer-port').fill('19102')
            with page.expect_response('**/api/add_printer') as response:
                page.locator('#printer-save').click()
            assert response.value.ok,response.value.text()
            expect(page.locator('#desktop-printer-picker option')).to_have_count(2)
            assert app.connected and app.fleet.fleet is original and original.started
            page.locator('#desktop-printer-picker').select_option('a')
            expect(connection).to_have_text('Подключён')
            expect(page.locator('#overview-file')).to_have_text('active.gcode')
            page.locator('#nav-settings').click()
            page.locator('[data-settings-section=backup]').click()
            cards = page.locator('.gd-backup-card')
            expect(cards).to_have_count(2)
            expect(cards.nth(1)).to_contain_text('Восстановление')
            expect(cards.nth(1).locator('#backup-import')).to_be_visible()
            browser.close()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        app.close()


def test_late_refresh_cannot_restore_connected_controls(tmp_path):
    app=Session(tmp_path/'profile',allowed_urls=['http://127.0.0.1:19101'],fleet_factory=Fleet)
    app.call('save_settings',values=dict(language='ru',printers=[dict(id='a',name='Bench',url='http://127.0.0.1:19101')],selected_printer='a'),expected_revision=app.call('settings')['revision'])
    app.call('connect_printers',confirmed=True)
    server=serve(app,app.fleet);thread=threading.Thread(target=server.serve_forever);thread.start()
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch();page=browser.new_page()
            page.goto(f'http://127.0.0.1:{server.server_port}/desktop')
            page.wait_for_function('desktopFormData?.connections?.connected')
            page.locator('#nav-settings').click();page.locator('[data-settings-section=printer]').click()
            held=[]
            def delay_first(route):
                if not held:
                    response=route.fetch();held.append((route,response));page.evaluate('window.delayedRefreshHeld=true')
                else:route.continue_()
            page.route('**/api/desktop/data',delay_first)
            page.evaluate('()=>{window.delayedRefresh=loadData()}')
            page.wait_for_function('window.delayedRefreshHeld')
            assert held
            with page.expect_response('**/api/connections_stop') as response:page.locator('#desktop-connections-toggle').click()
            assert response.value.ok and not app.connected
            page.wait_for_function('!desktopFormData.connections.connected')
            route,response=held[0];route.fulfill(response=response)
            page.evaluate('window.delayedRefresh')
            assert page.evaluate('desktopFormData.connections.connected') is False
            assert page.evaluate('desktopLatestData.connections.connected') is False
            assert 'Подключить' in page.locator('#desktop-connections-toggle').inner_text()
            browser.close()
    finally:server.shutdown();server.server_close();thread.join();app.close()

"""Actual rc3 collectors against a local HTTP/WebSocket U1 simulator, no RFID."""
import json
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.request import Request,urlopen
import pytest
from backup import create_backup
from storage import Store
from tracker_uid_session import Session
from tracker_uid_collectors import create_workers
from test_legacy_backup_restore import restore


def until(fn, timeout=20):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        value=fn()
        if value:return value
        time.sleep(.1)
    raise AssertionError('Local simulator condition timed out')


@pytest.mark.parametrize('scenario', ['move-spool', 'reload-spool', 'silent-motion', 'history-leads-motion'])
def test_u1_power_cycle_recovers_without_restarting_tracker(tmp_path, scenario):
    reload_same_spool = scenario != 'move-spool'
    silent_motion = scenario in ('silent-motion', 'history-leads-motion')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    url = f'http://127.0.0.1:{port}'
    simulator = Path(__file__).resolve().parents[1] / 'dev/labs/uid_candidate_bench/simulator.py'
    uid = '04112233'
    with (tmp_path / 'power-cycle-simulator.log').open('w') as log:
        process = subprocess.Popen([sys.executable, str(simulator), str(port), '--reader'], stdout=log, stderr=log)
        app = None

        def request(path, payload=None):
            body = json.dumps(payload).encode() if payload else None
            with urlopen(Request(url + path, data=body, headers={'Content-Type':'application/json'}), timeout=3) as reply:
                return json.load(reply)['result']

        def ready():
            try:
                return request('/ready')
            except OSError:
                return None

        def event(action, **values):
            return request('/event', dict(action=action, **values))

        try:
            until(ready)
            app = Session(tmp_path / 'profile', allowed_urls=[url], worker_factory=create_workers,
                          rfid_auto_sync=reload_same_spool)
            app.call('save_settings', values=dict(printers=[dict(id='u1-lab', name='Virtual U1', url=url)],
                     selected_printer='u1-lab', guard_modes={'u1-lab':'off'}),
                     expected_revision=app.call('settings')['revision'])
            app.call('register', uid, 'Test tagged PLA', 500000)
            event('rfid-ready', uid=uid, channel=1, epoch='before-power-cycle')
            if reload_same_spool:
                event('feeders', loaded=[1])
            app.call('connect_printers', confirmed=True)
            fleet = lambda: app.fleet.snapshot()['u1-lab']
            until(lambda: fleet()['channels']['1']['uid'] == uid)
            identity = fleet()['client_session']
            until(lambda: ready()['motion_clients'])

            def recognized(channel):
                app.call('refresh')
                desktop = app.call('desktop_snapshot')
                return desktop if desktop['slot_status'].get(str(channel + 1)) == 'recognized' else None

            head = 1 if reload_same_spool else 0
            if reload_same_spool:
                before = until(lambda: recognized(head))['slots']['2']
            if reload_same_spool and not silent_motion:
                event('feeders', loaded=[])
                until(lambda: fleet()['feeders']['1']['state'] == 'empty')
                assert recognized(head) is None and fleet()['channels']['1']['uid'] == uid
            event('power-off', silent_motion=silent_motion)
            if silent_motion:
                assert ready()['silent_motion_clients'] == 1
            until(lambda: not fleet()['printer_connected'] and not ready()['motion_clients'])
            event('power-on', defer_feeders=reload_same_spool and not silent_motion)
            until(lambda: fleet()['printer_connected'] and fleet()['state'] == 'module_missing')
            connected = until(lambda: app.call('desktop_snapshot')['monitor']['connected'])
            assert connected
            generation = fleet()['generation']
            event('rfid-ready', uid=uid, channel=head, epoch='after-power-cycle')
            until(lambda: fleet()['channels'][str(head)]['uid'] == uid, timeout=10)
            assert fleet()['client_session'] == identity and fleet()['epoch'] == 'after-power-cycle'
            assert fleet()['generation'] > generation
            assert fleet()['channels'][str(1 - head)]['uid'] is None
            if reload_same_spool and not silent_motion:
                # The tag stays on its holder. Feeders become available after RFID.
                assert recognized(head) is None
                event('feeders', loaded=[])
                until(lambda: fleet()['feeders'].get('1', {}).get('state') == 'empty', timeout=10)
                event('feeders', loaded=[1])

            desktop = until(lambda: recognized(head))
            spool_id = desktop['slots'][str(head + 1)]
            assert desktop['spools'][spool_id]['remaining_g'] == 500
            if reload_same_spool:
                assert spool_id == before
                assert not app.call('inspect')['debits']
            # HTTP status and RFID may recover while the old motion socket is silent.
            until(lambda: ready()['motion_clients'], timeout=15)
            assert ready()['silent_motion_clients'] == 0
            history_lead = 46.362 if scenario == 'history-leads-motion' else 0
            runs = [100, 150] if history_lead else [100]
            expected_debits = []
            for index, length in enumerate(runs, 1):
                # The second record can also sort before the completed first
                # print by wall time. The active IDs must still remain distinct.
                lead = history_lead + 15 if history_lead and index == 2 else history_lead
                event('start', filename='after-power-cycle.gcode', head=head, history_lead_seconds=lead)
                # The profile and capture must use the active history ID even when
                # its wall-clock timestamp is more than 30s before extrusion startup.
                until(lambda: len(app.call('inspect')['recovery_plans']) == index, timeout=12)
                event('motion', stamp=1, length=length, head=head)
                until(lambda: app.call('desktop_snapshot')['live_spools'].get(spool_id, {}).get('state') == 'live')
                event('cancel' if reload_same_spool else 'complete')
                until(lambda: len(app.call('inspect')['debits']) == index)
                rows = app.call('inspect')['debits']
                expected_debits.append((spool_id, 298 if length == 100 else 447))
                assert [(row['spool_id'], row['delta_mg']) for row in rows] == expected_debits
            assert len({row['job_key'] for row in rows}) == len(runs)
            assert app.call('desktop_snapshot')['spools'][spool_id]['remaining_g'] == (500000-sum(mg for _,mg in expected_debits))/1000
        finally:
            if app:
                app.close()
            process.terminate()
            process.wait(timeout=10)


@pytest.mark.parametrize('scenario',[
    'counter-kept', 'counter-reset', 'counter-reset-unannounced', 'quick-standby',
    'cancel-then-reprint',
])
def test_real_collectors_complete_manual_spool(tmp_path,scenario):
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    url=f'http://127.0.0.1:{port}'
    simulator=Path(__file__).resolve().parents[1]/'dev/labs/uid_candidate_bench/simulator.py'
    app=None
    with (tmp_path/'simulator.log').open('w') as log:
        process=subprocess.Popen([sys.executable,str(simulator),str(port)],stdout=log,stderr=log)
        def http(path,body=None):
            req=Request(url+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
            with urlopen(req,timeout=3) as r:return json.load(r)['result']
        def ready():
            try:return http('/ready')
            except OSError:return False
        def event(action,**values):return http('/event',dict(action=action,**values))
        try:
            until(ready)
            old=Store(tmp_path/'old')
            def seed(data):
                data['printer'].update(host='127.0.0.1',port=port)
                data['spools']['manual']=dict(name='Manual PLA',material='PLA',remaining_g=500)
                data['slots']['1']='manual'
            old.update(seed)
            app=Session(tmp_path/'profile',allowed_urls=[url],worker_factory=create_workers);restore(app,create_backup(old,'1.3.3'))
            app.call('connect_printers',confirmed=True)
            def connected():
                app.call('refresh')
                return ready()['motion_clients'] and app.call('inspect')['manual_assignments'][0]['confirmed']
            until(connected)
            if scenario=='cancel-then-reprint':
                event('start',filename='same.gcode')
                until(lambda:app.call('inspect')['recovery_plans'])
                event('cancel')
                until(lambda:app.call('inspect')['jobs'][0]['history_status']=='cancelled')
                cancelled=app.call('inspect')['jobs'][0]['job_key']
                event('start',filename='same.gcode')
                until(lambda:len(app.call('inspect')['recovery_plans'])==2)
                until(lambda:app.call('desktop_snapshot')['monitor']['state']=='printing')
                jobs=app.call('inspect')['jobs']
                assert {job['state'] for job in jobs}=={'review','active'}
                completed=next(job['job_key'] for job in jobs if job['state']=='active')
                assert app.call('history_detail',job_key=cancelled)['can_review']
                event('motion',stamp=1,length=100)
                event('complete')
                until(lambda:app.call('inspect')['debits'])
                rows=app.call('inspect')['debits']
                assert [(row['job_key'],row['delta_mg']) for row in rows]==[(completed,298)]
                app.call('disconnect_printers',confirmed=True)
                app.call('connect_printers',confirmed=True)
                until(connected)
                assert app.call('inspect')['debits']==rows
                return
            short_print=scenario=='quick-standby'
            reset_counter=scenario.startswith('counter-reset')
            omit_counter=scenario=='counter-reset-unannounced'
            event('start',filename='short.gcode' if short_print else 'tangled.gcode')
            until(lambda:app.call('inspect')['recovery_plans'])
            event('motion',stamp=1,length=69.452 if short_print else 100)
            if not short_print:
                event('error')
                until(lambda:app.call('inspect')['jobs'][0]['history_status']=='error')
                assert not app.call('inspect')['debits']
                event('resume',reset_counter=reset_counter,omit_counter=omit_counter)
                time.sleep(1)
                event('motion',stamp=2,length=200 if omit_counter else 50)
            event('complete')
            if short_print:
                time.sleep(.8)
                event('standby')
                assert not app.call('inspect')['debits']
            # A counter mismatch waits 30 seconds for late motion packets.
            until(lambda:app.call('inspect')['debits'], timeout=45 if reset_counter else 20)
            state=app.call('inspect')
            # Total motion is 150mm. With a reset aggregate counter, preserve
            # original placement and use the verified full-file estimate.
            expected=207 if short_print else 18420 if reset_counter else 447
            assert sum(d['delta_mg'] for d in state['debits'])==expected,state
            assert state['spools'][0]['remaining_mg']==500000-expected
            key=state['jobs'][0]['job_key']
            assert state['jobs'][0]['state']=='completed'
            app.call('disconnect_printers',confirmed=True)
            app.call('connect_printers',confirmed=True)
            time.sleep(1.2)
            assert len(app.call('inspect')['debits'])==1
            out=Path('output/resumed-print-live');out.mkdir(parents=True,exist_ok=True)
            (out/scenario).with_suffix('.json').write_text(json.dumps(dict(success=True,real_printer_used=False,rfid_module=False,expected_mg=expected,job=state['jobs'][0],debits=state['debits']),indent=2))
            app.close();app=None
            app=Session(tmp_path/'profile',allowed_urls=[])
            assert app.call('history_detail',job_key=key)['accounted_mg']==expected
            assert len(app.call('inspect')['debits'])==1
        finally:
            if app:app.close()
            process.terminate();process.wait(timeout=10)

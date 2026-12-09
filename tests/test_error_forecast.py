"""A resumable error preserves a verified forecast, never debit authority."""
import copy
import time
from types import SimpleNamespace
import pytest

from test_uid_collectors import Client
from test_uid_motion_adapter import bench, evidence, history
from tracker_uid_collectors import ProfileHistory, ReadOnlyMoonraker
from tracker_uid_motion_lifecycle import MotionLifecycle
from tracker_desktop_model import current_print_forecast


def test_status_requests_mcu_health_for_recoverable_error_detection():
    client = ReadOnlyMoonraker('http://127.0.0.1:1')
    requested = []
    client.read = lambda path: requested.append(path) or {'status': {'webhooks': {'state': 'ready'}}}
    assert client.status()['webhooks']['state'] == 'ready'
    assert 'webhooks' in requested[0].split('?')[1].split('&')


def forecast_fixture(bench):
    store, catalog, fleet, adapter = bench
    life = MotionLifecycle(adapter); ev = evidence(store)
    key = life.start('a', filename='job.gcode', observed_at=1011, capture_id=ev['capture_id'],
                     epoch=ev['epoch'], start=ev['start'], channels=['0'])['job_key']
    life.recovery_profile('a', history(), dict(filename='job.gcode', started_at=1010.,
        file_sha256='a'*64, mapping=[0,1,2,3], replenished=[0,1,2,3],
        logical_weights=[20,0,0,0], auto_replenish=False))
    status = dict(print_stats=dict(state='printing', filename='job.gcode'),
                  webhooks=dict(state='ready'), print_task_config=dict(
                      extruder_map_table=[0,1,2,3], extruders_replenished=[0,1,2,3], auto_replenish_filament=False))
    life.replacement_observe('a', history(), status)
    sid = catalog.spool('04112233')['spool_id']
    data = dict(monitor=dict(connected=True, checked_at=time.time(), state='error', filename='job.gcode'),
                selected_printer='a', slots={'1':sid}, slot_status={'1':'recognized'},
                safety_margin_g=5, spools={sid:dict(remaining_g=500)})
    return life, key, catalog, status, data


@pytest.mark.parametrize('history_status', ['in_progress','error'])
def test_long_resumable_error_refreshes_forecast_without_writes(bench, monkeypatch, history_status):
    life, key, catalog, status, data = forecast_fixture(bench)
    before = [tuple(r) for r in catalog.db.execute('SELECT * FROM uid_spools')]
    status = copy.deepcopy(status);status['print_stats']['state']='error'
    now = time.monotonic()
    monkeypatch.setattr('time.monotonic', lambda:now+60)
    assert current_print_forecast(data, life) == []  # The old observation expired.
    life.replacement_observe('a', history(history_status), status)
    for _ in range(3):
        rows=current_print_forecast(data, life)
        assert [(r['used'],r['after']) for r in rows] == [(20,480)]
    assert [tuple(r) for r in catalog.db.execute('SELECT * FROM uid_spools')] == before
    assert not catalog.db.execute('SELECT * FROM uid_debits').fetchall()
    assert catalog.db.execute('SELECT count(*) FROM uid_jobs').fetchone()[0] == 1
    assert life.adapter.service.accounting.job(key)['state'] == 'active'
    status['print_stats']['state']='printing';data['monitor']['state']='printing'
    life.replacement_observe('a',history(),status)
    assert current_print_forecast(data,life)[0]['after']==480


def test_current_print_forecast_reads_latest_sqlite_measurement(bench):
    life, key, catalog, _, data = forecast_fixture(bench)
    data['monitor']['state'] = 'printing'
    capture = evidence(bench[0])
    life.live_usage('a', capture['epoch'], capture['capture_id'], {'0': 3.2})
    life.live_usage('a', capture['epoch'], capture['capture_id'], {'0': 4.5})
    row, = current_print_forecast(data, life)
    assert row['live_used'] == 4.5
    assert life.adapter.service.accounting.job(key)['state'] == 'active'


@pytest.mark.parametrize('fault', ['cancelled','completed','klippy_shutdown','klippy_disconnect',
    'interrupted','shutdown','missing_mcu','another_job','another_file','wrong_spool',
    'changed_mapping','quarantined','stale_monitor','stale_observation','offline','unverified_mapping',
    'completed_accounting','terminal_phase'])
def test_error_never_reuses_unsafe_forecast(bench, fault):
    life,key,catalog,status,data=forecast_fixture(bench)
    status=copy.deepcopy(status);status['print_stats']['state']='error';h=history('error')
    if fault in ('cancelled','completed','klippy_shutdown','klippy_disconnect','interrupted'):h['status']=fault
    if fault=='shutdown':status['webhooks']['state']='shutdown'
    if fault=='missing_mcu':status.pop('webhooks')
    if fault=='another_job':h['job_id']='different'
    if fault=='another_file':status['print_stats']['filename']='other.gcode'
    if fault=='wrong_spool':data['slots']['1']=catalog.spool('04AABBCC')['spool_id']
    if fault=='changed_mapping':status['print_task_config']['extruder_map_table']=[1,0,2,3]
    if fault=='quarantined':catalog.db.execute('UPDATE uid_recovery_profiles SET quarantined=1')
    if fault=='stale_monitor':data['monitor']['checked_at']-=10
    if fault=='offline':data['monitor']['connected']=False
    if fault=='unverified_mapping':catalog.db.execute('UPDATE uid_jobs SET mapping_valid=0')
    if fault=='completed_accounting':catalog.db.execute("UPDATE uid_jobs SET state='completed'")
    if fault=='terminal_phase':life.print_state.observe(key,dict(status,print_stats=dict(state='cancelled',filename='job.gcode')))
    catalog.db.commit()
    life.replacement_observe('a',h,status)
    if fault=='stale_observation':
        hk,stamp,name,saved=life.forecast_observations['a'];life.forecast_observations['a']=(hk,stamp-10,name,saved)
    assert current_print_forecast(data,life)==[]
    assert not catalog.db.execute('SELECT * FROM uid_debits').fetchall()


def test_collector_refreshes_error_without_another_file_scan_guard_or_debit():
    class ReadyClient(Client):
        def status(self):return dict(super().status(),webhooks=dict(state='ready'))
    c=ReadyClient();observed=[];guards=[];profiles=[];terminal=[]
    reader=ProfileHistory(c,SimpleNamespace(),profile_sink=lambda *args:profiles.append(args),
                          observation_sink=lambda *args:observed.append(args),
                          guard_sink=lambda *args:guards.append(args),terminal_sink=lambda *args:terminal.append(args))
    reader();assert c.calls==1
    c.state='error';c.job['status']='error'
    for _ in range(4):reader()
    assert len(observed)==5 and observed[-1][1]['print_stats']['state']=='error'
    assert c.calls==len(profiles)==len(guards)==1
    assert terminal==[]
    # Critical history is forwarded so the owner drops its previously fresh forecast.
    c.job['status']='klippy_shutdown';reader()
    assert observed[-1][0]['status']=='klippy_shutdown'


def test_ambiguous_history_cannot_refresh_an_error_forecast():
    c=Client();observed=[];reader=ProfileHistory(c,SimpleNamespace(),observation_sink=lambda *args:observed.append(args))
    reader();c.state='error';c.job['status']='error'
    c.history=lambda:[dict(c.job),dict(c.job)]
    reader();assert len(observed)==1

import copy
import time
import pytest
from test_uid_motion_adapter import bench, evidence, history
from test_uid_accounting import snapshot
from tracker_uid_motion_lifecycle import MotionLifecycle
from tracker_uid_motion_adapter import UidMotionAdapter
from tracker_uid_accounting import TrackerUidService
from tracker_uid_catalog import UidCatalog
from tracker_uid_library import Library
from tracker_forecast_context import print_context
from tracker_user_tray import tray_model


def start(life, pid, e, observed=1011):
    return life.start(pid, filename='job.gcode', observed_at=observed,
                      capture_id=e['capture_id'], epoch=e['epoch'], start=e['start'],
                      channels=[str(x['head']) for x in e['heads'] if x['net_mm'] > 0])


def terminal(store, head=0):
    e = evidence(store, head)
    e['terminal_state'] = 'cancelled'
    return e


@pytest.mark.parametrize('fault', [None, 'wrong_uid', 'conflict', 'wrong_job', 'disconnect', 'restart'])
def test_stock_tag_estimate_keeps_t1_live_when_module_reading_is_stale(bench, fault):
    store, catalog, fleet, adapter = bench
    Library(adapter.service.accounting)
    fleet.states = {'a': snapshot('a', {'1': '04112233', '3': '04AABBCC'})}
    life = MotionLifecycle(adapter)
    capture = evidence(store, head=1)
    capture['start'] = catalog.inventory_snapshot('a', fleet.states)
    key = life.start('a', filename='job.gcode', observed_at=1011,
                     capture_id=capture['capture_id'], epoch=capture['epoch'],
                     start=capture['start'], channels=['1', '3'])['job_key']
    # Mirror the incident: continuity was already fenced when the module's
    # observation became uncertain, but the stock capture kept its UID.
    for channel in ('1', '3'):
        fleet.states['a']['channels'][channel] = {'state': 'unknown', 'uid': None}
    adapter.service.accounting.observe(fleet.states)
    assert adapter.service.accounting.invalidated_channels(key) == {'1', '3'}
    fleet.states['a']['channels']['1']['state'] = 'conflict' if fault == 'conflict' else 'stale'
    monitor = {'a': dict(connected=True, state='printing', checked_at=time.time(),
                         filename='different.gcode' if fault == 'wrong_job' else 'job.gcode')}
    spool = catalog.spool('04112233')
    spools = {spool['spool_id']: spool}
    for used in (1.25, 2.5):
        uid = '04AABBCC' if fault == 'wrong_uid' else '04112233'
        life.live_usage('a', capture['epoch'], capture['capture_id'], {'1': used}, {'1': uid})
        if fault == 'disconnect':
            life.disconnected('a')
        elif fault == 'restart':
            life = MotionLifecycle(adapter)
        samples = life.live_spool_usage(spools, monitor, include_stale_rfid=True)
        if fault is None:
            row, = samples.values()
            assert row == dict(printer_id='a', tool='T1', used_g=used, remaining_g=500-used, state='live')
            heads = [dict(channel=str(i), spool=spool if i == 1 else None) for i in range(4)]
            context = print_context(life, 'a', monitor['a'], heads)
            current, = context['rows']
            assert current['after'] is None and current['live_remaining'] == 500-used
            tray = tray_model(dict(selected_printer='a', printers={'a': dict(heads=heads, current_print=context)}), 'ru')
            assert ('498,75' if used == 1.25 else '497,50') in tray['inventory_heads'][1]['title']
            assert heads[1]['active_print_mg'] is None
        else:
            assert not samples
        assert not life.live_spool_usage(spools, monitor)
        assert not catalog.db.execute('SELECT * FROM uid_motion_live_usage').fetchall()
        assert not catalog.db.execute('SELECT * FROM uid_debits').fetchall()
        assert catalog.spool('04112233')['remaining_mg'] == 500000


def test_two_quick_stopped_prints_of_same_file_keep_separate_receipts(bench):
    store,c,fleet,adapter=bench
    life=MotionLifecycle(adapter)
    e1=terminal(store)
    first=start(life,'a',e1)['job_key']
    h1=history('cancelled')
    life.terminal('a',e1)
    assert life.history('a',[h1])[0]['status']=='applied'
    e2=copy.deepcopy(e1);e2['capture_id']='second-capture'
    e2['profile']['started_at']=1020.0
    second=start(life,'a',e2,observed=1021)['job_key']
    h2=history('in_progress',ident='second',start=1020.0)
    life.history('a',[h2,h1])
    life.terminal('a',e2)
    h2['status']='cancelled'
    results=life.history('a',[h2,h1])
    assert {r['status'] for r in results}=={'applied','duplicate'}
    for key in (first,second):
        assert adapter.service.accounting.job(key)['state']=='cancelled'
        assert adapter.service.accounting.job(key)['mapping_valid']==1
    assert sum(r[0] for r in c.db.execute('SELECT delta_mg FROM uid_debits'))==596
    assert all(r['status']=='duplicate' for r in life.history('a',[h2,h1]))


@pytest.mark.parametrize('history_first', [True, False])
def test_automatic_late_history_and_durable_duplicate(bench, tmp_path, history_first):
    store, c, fleet, adapter = bench
    life = MotionLifecycle(adapter)
    e = terminal(store)
    assert start(life, 'a', e)['status'] == 'started'
    if history_first: assert life.history('a', [history('cancelled')]) == [{'status': 'pending'}]
    result = life.terminal('a', e)
    if not history_first: result = life.history('a', [history('cancelled')])[0]
    assert result['status'] == 'applied'
    assert life.history('a', [history('cancelled')])[0]['status'] == 'duplicate'
    c.close()
    reopened = UidCatalog(tmp_path / 'uid.sqlite')
    try:
        resumed = MotionLifecycle(UidMotionAdapter(TrackerUidService(fleet, reopened)))
        assert resumed.history('a', [history('cancelled')])[0]['status'] == 'duplicate'
        assert reopened.spool('04112233')['remaining_mg'] == 499702
        assert reopened.db.execute('SELECT count(*) FROM uid_debits').fetchone()[0] == 1
    finally: reopened.close()


@pytest.mark.parametrize('fault', ['disconnect', 'restart', 'uid_change', 'ambiguous', 'wrong_time', 'wrong_file', 'terminal_mismatch'])
def test_failed_join_or_gap_never_debits(bench, fault):
    store, c, fleet, adapter = bench
    life = MotionLifecycle(adapter); e = terminal(store)
    start(life, 'a', e)
    if fault == 'disconnect': life.disconnected('a'); life.disconnected('a')
    if fault == 'restart': life = MotionLifecycle(adapter)
    if fault == 'uid_change': fleet.states['a']['generation'] = 2
    life.terminal('a', e)
    jobs = [history('cancelled')]
    if fault == 'ambiguous': jobs.append(history('cancelled', ident='other', start=1012))
    if fault == 'wrong_time': jobs[0]['start_time'] = 1100
    if fault == 'wrong_file': jobs[0]['filename'] = 'other.gcode'
    if fault == 'terminal_mismatch': jobs[0]['status'] = 'completed'
    life.history('a', jobs)
    assert c.spool('04112233')['remaining_mg'] == 500000


def test_two_printers_gap_does_not_block_other(bench):
    store, c, fleet, adapter = bench
    life = MotionLifecycle(adapter)
    ea, eb = terminal(store), terminal(store, 1)
    start(life, 'a', ea); start(life, 'b', eb)
    life.disconnected('a')
    life.terminal('a', ea); life.terminal('b', eb)
    assert life.history('a', [history('cancelled')])[0]['status'] == 'review'
    assert life.history('b', [history('cancelled')])[0]['status'] == 'applied'
    assert c.spool('04112233')['remaining_mg'] == 500000
    assert c.spool('04AABBCC')['remaining_mg'] == 299702


def test_transfer_then_old_history_uses_saved_binding(bench):
    store, c, fleet, adapter = bench
    life = MotionLifecycle(adapter); e = terminal(store)
    start(life, 'a', e); life.terminal('a', e)
    life.history('a', [history('cancelled')])
    fleet.states = {'a': snapshot('a', {}), 'b': snapshot('b', {'2': '04112233'})}
    moved = terminal(store, 2); moved['capture_id'] = 'second'
    moved['profile']['started_at'] = 1100.0
    start(life, 'b', moved, observed=1101)
    life.terminal('b', moved)
    assert life.history('b', [history('cancelled', ident='second', start=1100.0)])[0]['status'] == 'applied'
    assert life.history('a', [history('cancelled')])[0]['status'] == 'duplicate'
    assert c.spool('04112233')['remaining_mg'] == 499404


def test_ambiguity_stays_blocked_when_history_page_changes(bench):
    store, c, fleet, adapter = bench
    life = MotionLifecycle(adapter); e = terminal(store)
    start(life, 'a', e); life.terminal('a', e)
    life.history('a', [history('cancelled'), history('cancelled', ident='other', start=1012)])
    assert life.history('a', [history('cancelled')])[0]['status'] == 'review'
    assert c.spool('04112233')['remaining_mg'] == 500000


def test_klipper_start_rejects_nearby_history_for_another_run_of_the_same_file(bench):
    store, catalog, fleet, adapter = bench
    life = MotionLifecycle(adapter)
    capture = evidence(store)
    key = life.start('a', filename='job.gcode', observed_at=1011,
                     capture_id=capture['capture_id'], epoch=capture['epoch'],
                     start=capture['start'], channels=['0'], printer_start_clock=90.67)['job_key']
    old = history(ident='another-run', start=1010)
    assert life.history('a', [old]) == []
    assert life.history('a', [old], bind_only=True, printer_start_clock=80) == []
    assert catalog.db.execute('SELECT history_key FROM uid_motion_captures WHERE key=?', (key,)).fetchone()[0] is None
    current = history(ident='current-run', start=964.638)
    assert life.history('a', [current], bind_only=True, printer_start_clock=90.7) == [{'status': 'bound'}]
    assert life.history('a', [dict(old, status='cancelled')]) == []
    assert not catalog.db.execute('SELECT 1 FROM uid_debits').fetchone()


def test_collector_socket_exception_marks_job_invalid_and_reconnect_does_not_start(bench, monkeypatch):
    import importlib.util
    from pathlib import Path
    import time
    store, c, fleet, adapter = bench
    life = MotionLifecycle(adapter)
    path = Path(__file__).resolve().parents[1] / 'dev/labs/uid_motion_bench/recorder_fixture.py'
    spec = importlib.util.spec_from_file_location('lifecycle_recorder', path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    monkeypatch.setattr(time, 'time', lambda: 1010.0)
    recorder = module.MotionStreamRecorder(store, lifecycle=life, printer_id='a', channels=['0'])
    class Socket:
        def __init__(self, initial):
            self.messages = [{'id': 10, 'result': {'status': {'print_stats': {'state': initial, 'filename': 'job.gcode'}}}},
                             *[{'id': i, 'result': {}} for i in range(1,5)],
                             {'method': 'notify_tracker_status', 'params': {'status': {'print_stats': {'state': 'printing', 'filename': 'job.gcode'}}}}]
        def send(self, payload): pass
        def receive(self):
            if self.messages: return self.messages.pop(0)
            raise module.StreamError('simulated EOF')
    try:
        with pytest.raises(module.StreamError): recorder._capture(Socket('standby'), store.read()['printer'])
        assert c.db.execute('SELECT mapping_valid FROM uid_jobs').fetchone()[0] == 0
        with pytest.raises(module.StreamError): recorder._capture(Socket('printing'), store.read()['printer'])
        assert c.db.execute('SELECT count(*) FROM uid_jobs').fetchone()[0] == 1
        # Reconnect reports the same gap; retain one diagnostic, not one per retry.
        assert c.db.execute('SELECT count(*) FROM uid_motion_review').fetchone()[0] == 1
        assert c.spool('04112233')['remaining_mg'] == 500000
    finally: recorder.stop()


def test_repeated_gap_and_review_are_deduplicated(bench):
    store,c,fleet,adapter=bench
    life=MotionLifecycle(adapter);e=terminal(store)
    key=start(life,'a',e)['job_key']
    for _ in range(50):
        life.disconnected('a','socket unavailable')
        adapter._review(key,'socket unavailable')
    rows=c.db.execute('SELECT reason FROM uid_motion_review WHERE job_key=?',(key,)).fetchall()
    assert [r[0] for r in rows]==['socket unavailable']
    life.disconnected('a','different evidence')
    assert c.db.execute('SELECT count(*) FROM uid_motion_review WHERE job_key=?',(key,)).fetchone()[0]==2
    assert c.db.execute('SELECT mapping_valid FROM uid_jobs WHERE job_key=?',(key,)).fetchone()[0]==0
    assert c.spool('04112233')['remaining_mg']==500000


def test_manual_resolution_fences_late_terminal_and_history(bench):
    import time
    store,c,fleet,adapter=bench
    life=MotionLifecycle(adapter);e=terminal(store)
    key=start(life,'a',e)['job_key'];life.disconnected('a')
    accounting=adapter.service.accounting
    obs={'state':'cancelled','checked_at':time.monotonic(),'connection_token':c.connection_token(fleet.snapshot()['a'])}
    accounting.resolve_interrupted(key,accounting.resolution_version(accounting.job(key)),obs,fleet.snapshot(),confirmed=True,accept_unaccounted=True)
    life.terminal('a',e)
    for _ in range(5):
        assert life.history('a',[history('cancelled')])[0]['status']=='resolved_without_debit'
    assert c.spool('04112233')['remaining_mg']==500000
    assert accounting.job(key)['state']=='resolved'
    assert c.db.execute('SELECT count(*) FROM uid_debits').fetchone()[0]==0

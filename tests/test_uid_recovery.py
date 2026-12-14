import copy
import io
import time
import pytest
from test_uid_motion_adapter import bench, evidence, history
from test_uid_motion_lifecycle import start
from tracker_uid_motion_lifecycle import MotionLifecycle
from tracker_uid_gcode_estimate import layer_estimates
from tracker_uid_history_review import HistoryReview
from test_uid_accounting import snapshot


def prepare(bench):
    store,c,fleet,adapter=bench;life=MotionLifecycle(adapter);e=evidence(store)
    key=start(life,'a',e)['job_key'];profile=copy.deepcopy(e['profile'])
    profile.update(file_sha256='a'*64,logical_weights=[1,0,0,0],mapping=[0,1,2,3],replenished=[0,1,2,3])
    profile['layers']={'2':dict(low_mm=[10,0,0,0],high_mm=[20,0,0,0])}
    life.recovery_profile('a',history('in_progress'),profile)
    life.disconnected('a','Computer slept')
    return life,key,c


def test_completed_plan_survives_gap_and_replay_without_debit(bench):
    life,key,c=prepare(bench)
    for _ in range(3):life.history('a',[history('completed')])
    p=life.recovery_preview(key)
    assert p['basis']=='completed_slicer_estimate' and p['totals_mg']=={'0':1000}
    assert p['requires_confirmation'] and not p['authorizes_debit']
    assert not c.db.execute('SELECT * FROM uid_debits').fetchall()
    reopened=MotionLifecycle(life.adapter)
    assert reopened.recovery_preview(key)['totals_mg']=={'0':1000}


def test_history_counter_preferred_and_error_layer_is_range(bench):
    life,key,c=prepare(bench);h=history('error');h['filament_used']=100
    life.history('a',[h]);p=life.recovery_preview(key)
    assert p['basis']=='printer_history_estimate' and p['totals_mg']=={'0':298}
    # Separate proposal from the same terminal status, no debit and no full-plan fallback.
    del h['filament_used'];life.history('a',[h])
    with pytest.raises(ValueError):life.recovery_preview(key)
    p=life.recovery_preview(key,2)
    assert p['basis']=='layer_range_estimate' and p['ranges_mg']=={'0':[30,60]}


@pytest.mark.parametrize('fault', [
    None, 'manual_accounted', 'manual_closed', 'changed_file', 'changed_uid', 'stale_uid',
    'duplicate_uid', 'changed_mapping', 'replenished', 'multiple_heads', 'missing_counter',
    'counter_mismatch', 'no_feed', 'resume', 'uncertain_plan', 'changed_balance', 'pre_cancel_read',
])
def test_cancelled_printer_counter_is_booked_once_to_verified_t1(bench, fault):
    store, catalog, fleet, adapter = bench
    fleet.states = {'a': snapshot('a', {'1': '04112233', '3': '04AABBCC'})}
    life = MotionLifecycle(adapter)
    review = HistoryReview(adapter.service.accounting)
    capture = evidence(store, head=1)
    capture['start'] = catalog.inventory_snapshot('a', fleet.states)
    key = life.start('a', filename='job.gcode', observed_at=1011, capture_id=capture['capture_id'],
                     epoch=capture['epoch'], start=capture['start'], channels=['1', '3'])['job_key']
    feeders = {'filament_feed left': {'extruder1': dict(module_exist=True, filament_detected=True)}}
    weights = [0, 22.26, 0, 0] if fault != 'multiple_heads' else [0, 22.26, 0, 5]
    profile = dict(capture['profile'], file_sha256='a'*64, logical_weights=weights, mapping=[0,1,2,3],
                   replenished=[0,1,2,3], auto_replenish=True, feed_start=copy.deepcopy(feeders))
    life.recovery_profile('a', history(), profile)
    life.disconnected('a')
    job = dict(history('cancelled'), filament_used=2646.641757676211, end_time=time.time()-1)
    fleet.states['a']['channels']['1']['age_seconds'] = 40 if fault == 'pre_cancel_read' else .5
    status = dict(print_stats=dict(state='cancelled', filename='job.gcode', filament_used=job['filament_used']),
                  print_task_config=dict(extruder_map_table=[0,1,2,3], extruders_replenished=[0,1,2,3],
                                         auto_replenish_filament=True),
                  webhooks=dict(state='ready'), **feeders)
    if fault == 'missing_counter':
        job.pop('filament_used')
    assert life.history('a', [job])[0]['status'] == 'review'
    assert not catalog.db.execute('SELECT * FROM uid_debits').fetchall()
    if fault == 'changed_uid':
        fleet.states['a'] = snapshot('a', {'1': '04DDFFFF'})
    if fault == 'stale_uid':
        fleet.states['a']['channels']['1'] = dict(state='stale', uid=None)
    if fault == 'duplicate_uid':
        fleet.states['b'] = snapshot('b', {'1': '04112233'})
    if fault == 'changed_mapping':
        status['print_task_config']['extruder_map_table'] = [0,3,2,1]
    if fault == 'replenished':
        status['print_task_config']['extruders_replenished'] = [0,3,2,3]
    if fault == 'counter_mismatch':
        status['print_stats']['filament_used'] = 1
    if fault == 'no_feed':
        status['filament_feed left']['extruder1']['filament_detected'] = False
    if fault == 'resume':
        with catalog.db:
            catalog.db.execute('INSERT INTO uid_replacement_state VALUES(?,?)', (key, '{"blocked": true}'))
    if fault == 'uncertain_plan':
        with catalog.db:
            catalog.db.execute('UPDATE uid_recovery_profiles SET quarantined=1')
    sid = catalog.spool('04112233')['spool_id']
    if fault == 'changed_balance':
        with catalog.db:
            catalog.db.execute('UPDATE uid_spools SET remaining_mg=499000 WHERE spool_id=?', (sid,))
    if fault in ('manual_accounted', 'manual_closed'):
        request = dict(job_key=key, expected_revision=review.detail(key)['revision'],
                       request_id='cancelled-test-decision', confirmed=True, completed=True,
                       note='Verified manually', fleet={})
        if fault == 'manual_accounted':
            review.decide(action='account', allocations_mg={sid:7894}, **request)
        else:
            review.decide(action='close', allocations_mg={sid:0}, **request)
    digest = 'b'*64 if fault == 'changed_file' else 'a'*64
    if fault is None:
        from types import SimpleNamespace
        from tracker_uid_collectors import ProfileHistory
        outcomes = []
        client = SimpleNamespace(history=lambda: [dict(job)], status=lambda: copy.deepcopy(status),
                                 inspect=lambda filename: {'file_sha256': digest})

        def book_cancellation(job, status, digest):
            outcome = life.recovery_terminal('a', job, status, digest)
            outcomes.append(outcome)
            return outcome

        collector = ProfileHistory(client, SimpleNamespace(), terminal_sink=book_cancellation,
                                   binding_sink=lambda jobs: life.history('a', jobs))
        collector()
        collector()
        outcome, = outcomes
        assert outcome['status'] == 'applied', outcome
        assert review.detail(key)['receipt']['estimate_source'] == 'printer_history_estimate'
        assert not review.detail(key)['can_review']
    else:
        outcome = life.recovery_terminal('a', job, status, digest)
        if fault == 'manual_accounted':
            assert outcome['status'] == 'duplicate'
            assert review.detail(key)['receipt']['estimate_source'] == 'manual_reconciliation'
        elif fault == 'manual_closed':
            assert outcome['status'] == 'resolved_without_debit'
        else:
            assert outcome['status'] == 'review', outcome

    life = MotionLifecycle(adapter)
    life.recovery_terminal('a', job, status, digest)
    rows = catalog.db.execute('SELECT spool_id,delta_mg FROM uid_debits WHERE delta_mg>0').fetchall()
    assert [tuple(row) for row in rows] == ([(sid, 7894)] if fault in (None, 'manual_accounted') else [])


def test_automatic_change_and_quarantined_plan_block_preview(bench):
    life,key,c=prepare(bench);life.history('a',[history('completed')])
    life.disconnected('a','Automatic transition requires research; debit blocked')
    with pytest.raises(ValueError,match='Automatic'):life.recovery_preview(key)
    c.db.execute('DELETE FROM uid_motion_review');c.db.execute('UPDATE uid_recovery_profiles SET quarantined=1');c.db.commit()
    with pytest.raises(ValueError,match='trusted'):life.recovery_preview(key)


def test_gcode_layer_range_uses_extrusion_not_layer_fraction():
    raw=b'M83\nG1 E10\nSET_PRINT_STATS_INFO CURRENT_LAYER=1\nG1 E2\nG1 E-1\nG1 E1\nSET_PRINT_STATS_INFO CURRENT_LAYER=2\nG1 E30\n'
    layers=layer_estimates(io.BytesIO(raw))
    assert layers['1']==dict(low_mm=[10,0,0,0],high_mm=[12,0,0,0])
    assert layers['2']==dict(low_mm=[12,0,0,0],high_mm=[42,0,0,0])
    assert layer_estimates(io.BytesIO(b'M83\nG1 E3'))=={}
    with pytest.raises(ValueError):layer_estimates(io.BytesIO(b'M200 D1.75'))


def test_changed_saved_plan_is_quarantined(bench):
    life,key,c=prepare(bench)
    row=c.db.execute('SELECT history_key,profile FROM uid_recovery_profiles').fetchone()
    import json
    p=json.loads(row['profile']);p['logical_weights']=[2,0,0,0]
    with pytest.raises(ValueError,match='changed'):life.recovery.remember(row['history_key'],p)
    life.history('a',[history('completed')])
    with pytest.raises(ValueError,match='trusted'):life.recovery_preview(key)


@pytest.mark.parametrize('line',[b'G1 E1E3',b'G1X1E2',b'G1 EINF',b'G1 ENAN'])
def test_unsupported_extrusion_syntax_is_not_silently_estimated(line):
    with pytest.raises(ValueError):layer_estimates(io.BytesIO(line))


def test_live_start_evidence_does_not_change_a_saved_file_plan():
    import sqlite3
    from tracker_uid_recovery import Recovery

    with sqlite3.connect(':memory:') as db:
        recovery = Recovery(db)
        profile = {'file_sha256': 'a' * 64, 'filename': 'same.gcode'}
        assert recovery.remember('job', profile) == 'saved'
        assert recovery.remember('job', dict(profile, printer_start_clock=90.67)) == 'duplicate'

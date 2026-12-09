"""Same-job pause/cancel decisions and confirmed untagged runout boundaries."""
import copy
import json
import pytest
from test_uid_motion_adapter import bench, evidence, history
from test_uid_motion_lifecycle import start
from test_uid_accounting import snapshot
from test_manual_without_uid import stock
from tracker_uid_accounting import AccountingConflict
from tracker_uid_motion_lifecycle import MotionLifecycle
from tracker_uid_history_review import HistoryReview


def setup(bench):
    store,c,fleet,adapter=bench
    fleet.states={'a':stock(snapshot('a',{}))}
    for sid in ('old','new','third'):c.register_manual(sid,500000,spool_id=sid)
    adapter.service.accounting.assign_manual('a','0','old',fleet.states,confirmed=True)
    life=MotionLifecycle(adapter);e=evidence(store);e['start']=c.inventory_snapshot('a',fleet.states)
    key=start(life,'a',e)['job_key']
    plan=dict(e['profile'],file_sha256='a'*64,replenished=[0,1,2,3],auto_replenish=False)
    e['profile']=copy.deepcopy(plan);e['mapping_consistent']=True
    life.recovery_profile('a',history(),plan)
    status=dict(print_stats=dict(state='printing',filename='job.gcode',filament_used=100),
        print_task_config=dict(extruder_map_table=[0,1,2,3],extruders_replenished=[0,1,2,3],auto_replenish_filament=False),
        **{'filament_feed left':{'extruder0':dict(filament_detected=True,module_exist=True,disable_auto=False)}})
    def observe(phase=None,**kwargs):
        if phase:status['print_stats']['state']=phase
        status['print_stats'].update(kwargs)
        fleet.states['a']['print_state']=status['print_stats']['state']
        life.phase('a',e['epoch'],e['capture_id'],copy.deepcopy(status))
    observe()
    return life,key,status,e,c,fleet,observe


@pytest.mark.parametrize('phase',['paused','error'])
@pytest.mark.parametrize('choice',['resume','cancel'])
@pytest.mark.parametrize('history_first', [False, True])
def test_error_waits_for_decision_then_books_verified_cancellation_once(bench,phase,choice,history_first):
    life,key,status,e,c,fleet,observe=setup(bench)
    review=HistoryReview(life.adapter.service.accounting)
    observe(phase,message='Synthetic heater error')
    if phase=='error':life.history('a',[history('error')])
    assert not review.detail(key)['can_review']
    assert c.db.execute('SELECT count(*) FROM uid_debits').fetchone()[0]==0
    if choice=='resume':observe('printing',message='')
    observe('cancelled',message='')
    e['terminal_state']='cancelled'
    terminal = dict(history('cancelled'), filament_used=100)
    if history_first:
        assert life.history('a', [terminal])[0]['status'] == 'pending'
        result = life.terminal('a', e)
    else:
        assert life.terminal('a', e)['status'] == 'pending'
        result = life.history('a', [terminal])[0]
    detail=review.detail(key)
    assert result['status']=='applied'
    assert detail['accounted_mg']==298 and not detail['can_review']
    assert MotionLifecycle(life.adapter).history('a',[terminal])[0]['status']=='duplicate'
    assert [r['delta_mg'] for r in c.db.execute('SELECT delta_mg FROM uid_debits')] == [298]


def replace(life,c,fleet,sid='new'):
    version=c.db.execute("SELECT version FROM manual_assignments WHERE channel='0'").fetchone()[0]
    return life.adapter.service.accounting.assign_manual('a','0',sid,fleet.states,confirmed=True,expected_version=version)


def test_cancel_from_pause_with_unverified_motion_stays_in_review(bench):
    life,key,status,e,c,fleet,observe=setup(bench)
    observe('paused',message='');observe('cancelled',message='')
    e['terminal_state']='cancelled'
    e['comparison']['matches']=False
    life.terminal('a',e)
    assert life.history('a',[dict(history('cancelled'),filament_used=100)])[0]['status']=='review'
    d=HistoryReview(life.adapter.service.accounting).detail(key)
    assert d['can_review'] and d['usage_proposal']['totals_mg']=={'0':298} and not d['debits']


@pytest.mark.parametrize('state', ['cancelled', 'klippy_shutdown', 'klippy_disconnect', 'interrupted'])
def test_stopped_print_books_last_measured_usage_once(bench, state):
    life, key, _, evidence, catalog, _, observe = setup(bench)
    life.live_usage('a', evidence['epoch'], evidence['capture_id'], {'0': .298})
    life.live_usage('a', evidence['epoch'], evidence['capture_id'], {'0': .358})
    sample = catalog.db.execute('SELECT totals_mg FROM uid_motion_live_usage WHERE job_key=?', (key,)).fetchone()
    assert json.loads(sample['totals_mg']) == {'0': 358}
    observe('error')
    assert life.history('a', [history('error')])[0]['status'] == 'pending'
    assert not catalog.db.execute('SELECT * FROM uid_debits').fetchall()
    life.disconnected('a')
    life = MotionLifecycle(life.adapter)
    assert life.history('a', [history(state)])[0]['status'] == 'applied'
    assert life.history('a', [history(state)])[0]['status'] == 'duplicate'
    assert life.terminal('a', dict(evidence, terminal_state='cancelled'))['status'] == 'duplicate'
    detail = HistoryReview(life.adapter.service.accounting).detail(key)
    assert not detail['can_review']
    assert detail['usage_proposal']['basis'] == 'last_motion_estimate'
    assert detail['usage_proposal']['totals_by_spool_mg'] == {'old': 358}
    assert detail['accounted_mg'] == 358
    assert [(r['spool_id'], r['delta_mg']) for r in detail['debits']] == [('old', 358)]


def test_cancel_without_final_motion_uses_saved_measurement_after_settling(bench, monkeypatch):
    life, key, _, evidence, catalog, _, observe = setup(bench)
    life.live_usage('a', evidence['epoch'], evidence['capture_id'], {'0': .358})
    observe('cancelled')
    clock = iter((1., 37.))
    with monkeypatch.context() as patch:
        patch.setattr('tracker_uid_motion_lifecycle.time.monotonic', lambda: next(clock))
        assert life.history('a', [history('cancelled')])[0]['status'] == 'pending'
        assert not catalog.db.execute('SELECT * FROM uid_debits').fetchall()
        assert not HistoryReview(life.adapter.service.accounting).detail(key)['can_review']
        assert life.history('a', [history('cancelled')])[0]['status'] == 'applied'
    assert HistoryReview(life.adapter.service.accounting).detail(key)['accounted_mg'] == 358


@pytest.mark.parametrize('terminal',['completed','cancelled'])
@pytest.mark.parametrize('history_total',[150,149.32052,0])
def test_manual_runout_resume_split_is_atomic_and_not_replayed(bench,terminal,history_total):
    life,key,status,e,c,fleet,observe=setup(bench)
    status['filament_feed left']['extruder0']['filament_detected']=False
    observe('paused')
    assert replace(life,c,fleet)['status']=='replaced'
    assert not c.db.execute('SELECT * FROM uid_debits').fetchall()
    status['filament_feed left']['extruder0']['filament_detected']=True
    observe('paused');observe('printing');observe('complete' if terminal=='completed' else 'cancelled',filament_used=150)
    e['terminal_state']=terminal;e['heads'][0]['net_mm']=150;e['comparison']['printer_total_mm']=150
    e['feed']['insertions'][0]=True;e['feed']['covered'][0]=False
    life.terminal('a',e)
    h=dict(history(terminal),filament_used=history_total)
    result=life.history('a',[h])[0];assert result['status']=='applied',result
    assert {r['spool_id']:r['delta_mg'] for r in c.db.execute('SELECT * FROM uid_debits')}=={'old':298,'new':149}
    assert not HistoryReview(life.adapter.service.accounting).detail(key)['can_review']
    life=MotionLifecycle(life.adapter)
    assert life.history('a',[h])[0]['status']=='duplicate'
    assert c.db.execute('SELECT count(*) FROM uid_debits').fetchone()[0]==2


@pytest.mark.parametrize('fault',['ordinary_pause','printing','counter_motion','stale','gap','restart','tag','target_assigned','target_archived','auto_head_change'])
def test_manual_runout_rejects_unproven_or_unavailable_replacement(bench,fault):
    life,key,status,e,c,fleet,observe=setup(bench)
    if fault!='ordinary_pause':status['filament_feed left']['extruder0']['filament_detected']=False
    observe('paused')
    if fault=='printing':observe('printing')
    if fault=='counter_motion':observe(filament_used=101)
    if fault=='gap':life.disconnected('a')
    if fault=='restart':life=MotionLifecycle(life.adapter)
    if fault=='stale':
        p=json.loads(c.db.execute('SELECT payload FROM uid_replacement_state').fetchone()[0]);p['observed']=0
        with c.db:c.db.execute('UPDATE uid_replacement_state SET payload=?',(json.dumps(p),))
    if fault=='tag':fleet.states['a']['channels']['0']=dict(state='present',uid='04BBBBBB')
    if fault=='target_assigned':
        with c.db:c.db.execute("INSERT INTO manual_assignments VALUES('other','0','new','reserved','saved',1)")
    if fault=='target_archived':
        c.db.execute("UPDATE spool_details SET payload=? WHERE spool_id='new'",(json.dumps(dict(archived=True)),));c.db.commit()
    if fault=='auto_head_change':
        status['print_task_config']['extruders_replenished']=[1,1,2,3]
        observe()
    with pytest.raises((AccountingConflict,ValueError)):replace(life,c,fleet)
    assert not life.replacements.events(key)
    assert not c.db.execute('SELECT * FROM uid_debits').fetchall()


def test_runout_sensor_before_pause_and_two_replacements_then_error_cancel(bench):
    life,key,status,e,c,fleet,observe=setup(bench)
    status['filament_feed left']['extruder0']['filament_detected']=False
    observe('printing') # Filament may still travel to the head before pausing.
    observe('paused',filament_used=110)
    replace(life,c,fleet)
    status['filament_feed left']['extruder0']['filament_detected']=True
    observe('paused');observe('printing',filament_used=150)
    status['filament_feed left']['extruder0']['filament_detected']=False
    observe('paused')
    replace(life,c,fleet,'third')
    status['filament_feed left']['extruder0']['filament_detected']=True
    observe('paused');observe('printing',filament_used=200)
    observe('paused',message='Heater fault');observe('cancelled',message='')
    e['terminal_state']='cancelled';e['heads'][0]['net_mm']=200;e['comparison']['printer_total_mm']=200
    life.terminal('a',e)
    result=life.history('a',[dict(history('cancelled'),filament_used=200)])[0]
    assert result['status']=='applied'
    d=HistoryReview(life.adapter.service.accounting).detail(key)
    assert not d['can_review']
    assert {r['spool_id']:r['delta_mg'] for r in d['debits']}=={'old':328,'new':119,'third':150}


def test_terminal_evidence_survives_idle_and_old_backup_migrates(bench):
    from tracker_uid_backup import export,validate
    from tracker_uid_print_state import PrintState
    from tracker_uid_library import Library
    from tracker_uid_delivery import Delivery
    life,key,status,e,c,fleet,observe=setup(bench)
    Library(life.adapter.service.accounting);Delivery(life.adapter.service.accounting)
    observe('paused',message='Heater fault');observe('cancelled',message='')
    terminal=life.print_state.get(key)
    observe('standby',filament_used=0)
    assert life.print_state.get(key)==terminal
    with c.db:c.db.execute('DROP TABLE uid_print_state')
    package=export(c.db)
    PrintState(c.db)
    assert 'uid_print_state' in validate(package,c.db)['migrated_tables']

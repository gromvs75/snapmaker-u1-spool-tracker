import json
import pytest
from test_uid_motion_adapter import bench, evidence, history
from test_uid_history_review import args
from test_uid_motion_lifecycle import start
from tracker_uid_motion_lifecycle import MotionLifecycle
from tracker_uid_history_review import HistoryReview


@pytest.mark.parametrize('state',['open','closed','partial'])
def test_saved_motion_reaches_correction_after_close_or_partial_debit(bench,state):
    store,c,fleet,adapter=bench
    life=MotionLifecycle(adapter);review=HistoryReview(adapter.service.accounting)
    e=evidence(store);e['terminal_state']='cancelled'
    e['start']=c.inventory_snapshot('a',fleet.snapshot())
    e['profile'].update(file_sha256='a'*64,replenished=[0,1,2,3])
    key=start(life,'a',e)['job_key']
    life.recovery_profile('a',history(),e['profile'])
    life.disconnected('a','Computer slept')
    life.terminal('a',e)
    life.history('a',[dict(history('cancelled'),filament_used=1)])
    sid=review.detail(key)['candidates'][0]['spool_id']
    if state=='closed':
        review.decide(**args(review,key,'close',0))
    if state=='partial':
        with c.db:
            c.db.execute('INSERT INTO uid_debits VALUES(?,?,?,?)',(key,0,sid,100))
            c.db.execute('UPDATE uid_jobs SET last_sequence=0 WHERE job_key=?',(key,))
            c.db.execute('UPDATE uid_spools SET remaining_mg=remaining_mg-100 WHERE spool_id=?',(sid,))
    before=list(c.db.execute('SELECT * FROM uid_debits'))
    d=review.detail(key);s=d['candidates'][0]
    assert d['usage_proposal']['basis']=='observed_motion_estimate'
    assert s['estimated_total_mg']==298
    assert s['channels']==['0']
    assert s['suggested_additional_mg']==(198 if state=='partial' else 298)
    assert d['usage_proposal']['authorizes_debit'] is False
    assert list(c.db.execute('SELECT * FROM uid_debits'))==before
    if state!='open':
        with pytest.raises(ValueError,match='Already accounted or resolved'):
            life.recovery.preview(key) # Non-display recovery keeps its existing gate.

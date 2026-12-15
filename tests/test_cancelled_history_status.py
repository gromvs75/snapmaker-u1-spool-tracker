"""Final cancelled usage is accounted; partial or unproven usage still needs review."""
import json
import pytest

from test_uid_motion_adapter import bench, evidence, history
from test_uid_motion_lifecycle import start
from tracker_uid_motion_lifecycle import MotionLifecycle
from tracker_uid_history_review import HistoryReview
from tracker_uid_library import Library
from tracker_desktop_model import snapshot


def cancelled(bench, length=100):
    store, catalog, fleet, adapter = bench
    lifecycle = MotionLifecycle(adapter)
    e = evidence(store)
    key = start(lifecycle, 'a', e)['job_key']
    e = evidence(store, length=length)
    e['terminal_state'] = 'cancelled'
    lifecycle.terminal('a', e)
    terminal = dict(history('cancelled'), filament_used=length)
    if length:
        assert lifecycle.history('a', [terminal])[0]['status']=='applied'
    else:
        # Provide explicit executed evidence before history can close the job for review.
        accounting=adapter.service.accounting
        assert accounting.apply(key,1,{'0':0},state='cancelled',
                                source=accounting.job(key)['source'],basis='executed_gcode')=='applied'
        assert lifecycle.history('a', [terminal])[0]['status']=='duplicate'
    return key, HistoryReview(adapter.service.accounting)


@pytest.mark.parametrize('length,amount', [(100,298),(0,0)])
def test_final_cancelled_usage_is_accounted_and_cannot_be_debited_again(bench,length,amount):
    key, review = cancelled(bench,length)
    _, catalog, fleet, adapter = bench
    before = catalog.spool('04112233')['remaining_mg']
    for service in (review, HistoryReview(adapter.service.accounting)):
        detail = service.detail(key)
        assert detail['job']['state']=='cancelled'
        assert detail['accounted_mg']==amount
        assert detail['review_block']=='already_accounted'
        assert not detail['can_review']
        with pytest.raises(ValueError,match='уже закрыто или учтено'):
            service.decide(key,'account',detail['revision'],'second-debit-attempt',
                           confirmed=True,allocations_mg={detail['candidates'][0]['spool_id']:500},
                           completed=True,note='No duplicate allowed',fleet={})
    library = Library(adapter.service.accounting)
    library.save_settings({'printers':[{'id':'a','name':'Test','url':'http://127.0.0.1:19845'}]},
                          library.settings()['revision'])
    run = snapshot(library,review,fleet.snapshot())['runs'][key]
    assert run['status']=='committed'
    assert run['terminal_status']=='cancelled'
    assert run['accounted_g']==amount/1000
    assert catalog.spool('04112233')['remaining_mg']==before
    assert catalog.db.execute('SELECT count(*) FROM uid_history_decisions').fetchone()[0]==0
    assert catalog.db.execute('SELECT count(*) FROM uid_debits WHERE job_key=?',(key,)).fetchone()[0]==1


@pytest.mark.parametrize('fault',['missing','active','source','totals','sequence','malformed'])
def test_cancelled_state_and_partial_debit_are_not_final_evidence(bench,fault):
    key, review = cancelled(bench)
    db = review.db
    row = db.execute('SELECT sequence,payload FROM uid_usage_events WHERE job_key=?',(key,)).fetchone()
    event=json.loads(row['payload'])
    with db:
        if fault=='missing':db.execute('DELETE FROM uid_usage_events WHERE job_key=?',(key,))
        elif fault=='sequence':db.execute('UPDATE uid_jobs SET last_sequence=last_sequence+1 WHERE job_key=?',(key,))
        else:
            if fault=='active':event[0]='active'
            if fault=='source':event[1]='unrelated'
            if fault=='totals':event[3]={'0':1}
            db.execute('UPDATE uid_usage_events SET payload=? WHERE job_key=?',
                       ('invalid' if fault=='malformed' else json.dumps(event),key))
    detail=review.detail(key)
    assert detail['can_review']
    assert detail['review_block']!='already_accounted'


def test_empty_motion_without_executed_evidence_needs_review(bench):
    store, catalog, fleet, adapter = bench
    life = MotionLifecycle(adapter)
    key = start(life, 'a', evidence(store))['job_key']
    life.terminal('a', dict(evidence(store, length=0), terminal_state='cancelled'))
    result = life.history('a', [dict(history('cancelled'), filament_used=0)])[0]
    assert result['status'] == 'review'
    assert not HistoryReview(adapter.service.accounting).detail(key)['debits']

import pytest
from test_uid_motion_adapter import bench, history
from test_uid_history_review import setup_review


def test_stopped_print_uses_counter_not_full_plan(bench):
    life,key,c,review=setup_review(bench)
    life.history('a',[dict(history('cancelled'),filament_used=436.78333)])
    d=review.detail(key)
    assert d['accounted_mg']==0
    assert d['usage_proposal']['basis']=='printer_history_estimate'
    assert d['candidates'][0]['suggested_additional_mg']==1303 # PLA density 1.24 fixture
    assert d['plan'][0]['planned_mg']==1000
    assert not c.db.execute('SELECT * FROM uid_debits').fetchall()


@pytest.mark.parametrize('counter',[None,0,-1,True])
def test_stopped_print_without_counter_never_defaults_to_plan(bench,counter):
    life,key,c,review=setup_review(bench)
    life.history('a',[dict(history('cancelled'),filament_used=counter)])
    d=review.detail(key)
    assert d['usage_proposal'] is None
    assert all(s['suggested_additional_mg'] is None for s in d['candidates'])
    assert not c.db.execute('SELECT * FROM uid_debits').fetchall()

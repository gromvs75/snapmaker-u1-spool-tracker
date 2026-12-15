"""Observed four-head cancellation counters from the 2026-11-28 regression.

Only numerical motion values are retained; identities and stock are synthetic.
"""
import copy
import pytest
from test_accounting import setup_plan
from test_uid_motion_adapter import evidence, history
from test_uid_motion_lifecycle import start
from test_uid_accounting import snapshot
from test_manual_without_uid import stock
from tracker_uid_catalog import UidCatalog
from tracker_uid_accounting import TrackerUidService
from tracker_uid_motion_adapter import UidMotionAdapter
from tracker_uid_motion_lifecycle import MotionLifecycle
from tracker_uid_history_review import HistoryReview


@pytest.mark.parametrize('fault,after_error,unused',[
    (None,False,False), ('motion_gap',False,False), ('placement_change',False,False),
    ('insertion',False,False), ('counter_mismatch',False,False),
    pytest.param(None,True,False,id='error_cancel'),
    pytest.param(None,True,True,id='error_cancel_unused_head'),
    pytest.param('motion_gap',True,False,id='gap_error_cancel'),
    pytest.param('motion_gap',True,True,id='gap_error_cancel_unused_head'),
])
def test_real_four_head_motion_is_authority_but_continuity_still_required(tmp_path,fault,after_error,unused):
    store,*_=setup_plan(tmp_path)
    catalog=UidCatalog(tmp_path/'uid.sqlite')
    class Fleet:
        def snapshot(self):return {'a':stock(snapshot('a',{}))}
    fleet=Fleet();service=TrackerUidService(fleet,catalog)
    life=MotionLifecycle(UidMotionAdapter(service))
    try:
        for i in range(4):
            catalog.register_manual('PLA',500000,spool_id=str(i),details={'material':'PLA'})
            service.accounting.assign_manual('a',str(i),str(i),fleet.snapshot(),confirmed=True)
        e=evidence(store)
        e['heads']=[dict(head=i,net_mm=n) for i,n in enumerate((260.936,345.899,585.670,498.478))]
        e['comparison']=dict(matches=True,printer_total_mm=1690.983,head_total_mm=1690.983)
        e['start']=catalog.inventory_snapshot('a',fleet.snapshot())
        e['profile'].update(logical_weights=[12.54,14.91,18.54,7.21],auto_replenish=True)
        e['profile'].update(file_sha256='a'*64,replenished=[0,1,2,3])
        e['terminal_state']='cancelled'
        key=start(life,'a',e)['job_key'];life.history('a',[history()])
        life.recovery_profile('a',history(),e['profile'])
        if fault=='placement_change':service.accounting.release_manual('a','0')
        if fault=='insertion':e['feed']['insertions'][0]=True
        if fault=='counter_mismatch':e['comparison']['printer_total_mm']=1680
        if unused:
            e['heads'][2]['net_mm']=0
            e['comparison']['printer_total_mm']=sum(h['net_mm'] for h in e['heads'])
            e['comparison']['head_total_mm']=e['comparison']['printer_total_mm']
        if after_error:
            life.print_state.observe(key,dict(print_stats=dict(state='error',message='Synthetic error')))
        if fault=='motion_gap':life.disconnected('a','Motion socket closed')
        if after_error:
            life.print_state.observe(key,dict(print_stats=dict(state='cancelled')))
        assert life.terminal('a',e)['status']=='pending'
        h=dict(history('cancelled'),filament_used=1690.303130001499)
        result=life.history('a',[h])[0]
        totals={'0':778,'1':1032,'2':0 if unused else 1747,'3':1487}
        if fault:
            assert result['status']=='review'
            assert not catalog.db.execute('SELECT * FROM uid_debits').fetchall()
            if after_error:
                proposal=HistoryReview(service.accounting).detail(key)['usage_proposal']
                assert proposal['basis']=='observed_motion_estimate'
                assert proposal['totals_mg']==totals
                assert proposal['authorizes_debit'] is False
        else:
            assert result==dict(status='applied',totals_mg=totals)
            assert life.history('a',[dict(h,filament_used=0)])[0]['status']=='duplicate'
            assert catalog.db.execute('SELECT sum(delta_mg) FROM uid_debits').fetchone()[0]==sum(totals.values())
            detail=HistoryReview(service.accounting).detail(key)
            assert detail['review_block']=='already_accounted' and not detail['can_review']
            assert catalog.db.execute('SELECT count(*) FROM uid_jobs').fetchone()[0]==1
    finally:catalog.close()

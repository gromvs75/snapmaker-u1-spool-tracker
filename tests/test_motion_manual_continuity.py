"""Stock manual placement follows the observed motion stream, not UID polling."""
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


@pytest.mark.parametrize('fault',['poll_gap','poll_reconnect','motion_gap','placement_change','tag','invalid_uid','restart'])
def test_independent_motion_continuity(tmp_path,fault):
    store,*_=setup_plan(tmp_path)
    c=UidCatalog(tmp_path/'uid.sqlite')
    class Fleet:
        states={'a':stock(snapshot('a',{}))}
        def snapshot(self):return copy.deepcopy(self.states)
    fleet=Fleet();service=TrackerUidService(fleet,c);life=MotionLifecycle(UidMotionAdapter(service))
    try:
        c.register_manual('PLA',500000,spool_id='manual')
        service.accounting.assign_manual('a','0','manual',fleet.snapshot(),confirmed=True)
        e=evidence(store);e['start']=c.inventory_snapshot('a',fleet.snapshot());e['terminal_state']='cancelled'
        key=start(life,'a',e)['job_key']
        life.history('a',[history()])
        if fault in ('poll_gap','poll_reconnect'):
            fleet.states['a'].update(state='offline',printer_connected=False)
            service.refresh()
            if fault=='poll_reconnect':fleet.states['a']['generation']=2
            stock(fleet.states['a'])
        elif fault=='motion_gap':life.disconnected('a','Motion socket closed')
        elif fault=='placement_change':service.accounting.release_manual('a','0')
        elif fault=='tag':
            c.register('04112233','Other',100000)
            fleet.states['a']=snapshot('a',{'0':'04112233'})
        elif fault=='invalid_uid':fleet.states['a']['state']='invalid_data'
        elif fault=='restart':life=MotionLifecycle(UidMotionAdapter(service))
        service.refresh()
        life.terminal('a',e)
        result=life.history('a',[dict(history('cancelled'),filament_used=100)])[0]
        if fault in ('poll_gap','poll_reconnect'):
            assert result['status']=='applied'
            assert service.accounting.job(key)['state']=='cancelled'
            assert service.accounting.job(key)['tools'][0]['used_mg']==298
            assert life.history('a',[dict(history('cancelled'),filament_used=100)])[0]['status']=='duplicate'
        else:
            assert result['status']=='review'
            assert not c.db.execute('SELECT * FROM uid_debits').fetchall()
    finally:c.close()

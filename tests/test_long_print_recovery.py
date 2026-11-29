"""Failures seen in beta.7: slow file, orphaned capture and blocked correction."""
from io import BytesIO
from types import SimpleNamespace
import json
import pytest

from test_uid_collectors import Client
from test_uid_motion_adapter import bench, evidence, history
from tracker_uid_collectors import ReadOnlyMoonraker, ProfileHistory, ProfileReadError
from tracker_uid_motion_lifecycle import MotionLifecycle
from tracker_uid_history_review import HistoryReview


def test_streaming_file_can_take_more_than_eight_seconds(monkeypatch):
    clock=[0.]
    monkeypatch.setattr('time.monotonic',lambda:clock[0])
    raw=(b'; filament used [g] = 2.43,0,37.34,38.74\n'
         b'; filament_density = 1.24,1.25,1.24,1.24\n'
         b'; filament_diameter = 1.75,1.75,1.75,1.75\n'+b'; padding\n'*20000)
    class Stream(BytesIO):
        def read(self,size=-1):
            clock[0]+=3
            return super().read(size)
    client=ReadOnlyMoonraker('http://127.0.0.1:1')
    client.opener=SimpleNamespace(open=lambda *args,**kwargs:Stream(raw))
    client.read=lambda path:dict(size=len(raw),modified=10.)
    plan=client.inspect('Tail.gcode')
    assert clock[0]>8
    assert plan['logical_weights']==[2.43,0,37.34,38.74]
    assert len(plan['file_sha256'])==64


def test_failed_file_scan_still_binds_history_and_can_retry(bench):
    store,catalog,fleet,adapter=bench
    life=MotionLifecycle(adapter);e=evidence(store)
    key=life.start('a',filename='job.gcode',observed_at=1010.,capture_id=e['capture_id'],
                   epoch=e['epoch'],start=e['start'],channels=['0'])['job_key']
    client=Client();client.job=history();client.fault='error'
    reader=ProfileHistory(client,SimpleNamespace(),binding_sink=lambda jobs:life.history('a',jobs))
    with pytest.raises(ProfileReadError):reader()
    assert catalog.db.execute('SELECT history_key FROM uid_motion_captures WHERE key=?',(key,)).fetchone()[0]
    assert adapter.service.accounting.job(key)['mapping_valid']==1
    review=HistoryReview(adapter.service.accounting)
    review.observe_history('a',[history('completed')])
    assert review.unaccounted_history('a')==[]
    client.fault=None
    reader()
    assert reader.store._motion_slicer_profile is not None


def test_short_job_finishing_during_file_scan_keeps_observed_plan():
    client=Client()
    inspect=client.inspect
    def finish(filename):
        plan=inspect(filename)
        client.state='complete';client.job['status']='completed'
        return plan
    client.inspect=finish
    saved=[]
    reader=ProfileHistory(client,SimpleNamespace(),profile_sink=lambda job,plan:saved.append(plan))
    reader()
    assert saved[0]['history_job_id']=='1'


def test_existing_manual_draft_releases_only_its_unique_orphan(bench):
    store,catalog,fleet,adapter=bench
    life=MotionLifecycle(adapter);review=HistoryReview(adapter.service.accounting)
    e=evidence(store)
    original=life.start('a',filename='job.gcode',observed_at=1010.,capture_id=e['capture_id'],
                   epoch=e['epoch'],start=e['start'],channels=['0'])['job_key']
    review.observe_history('a',[history('completed')])
    hk=review.unaccounted_history('a')[0]['history_key']
    draft=review.prepare_history(hk)['job_key']
    sid=catalog.spool('04112233')['spool_id']
    assert next(s for s in review.detail(draft)['candidates'] if s['spool_id']==sid)['reserved']
    life.history('a',[history('completed')],bind_only=True)
    d=review.detail(draft)
    assert not next(s for s in d['candidates'] if s['spool_id']==sid)['reserved']
    assert not review.detail(original)['can_review']
    assert review.detail(original)['review_job_key']==draft
    assert not catalog.db.execute('SELECT * FROM uid_debits').fetchall()
    e['terminal_state']='completed'
    assert life.terminal('a',e)['status']=='held_manual_history'
    request=dict(job_key=draft,action='account',expected_revision=d['revision'],request_id='tail-repair-test',
        confirmed=True,completed=True,allocations_mg={sid:1234},fleet={})
    assert review.decide(**request)['additional_mg']==1234
    assert review.decide(**request)['status']=='duplicate'
    life.history('a',[history('completed')])
    assert catalog.db.execute('SELECT sum(delta_mg) FROM uid_debits').fetchone()[0]==1234


def test_resumable_error_does_not_release_orphan_reservations(bench):
    store,catalog,fleet,adapter=bench
    life=MotionLifecycle(adapter);review=HistoryReview(adapter.service.accounting);e=evidence(store)
    life.start('a',filename='job.gcode',observed_at=1010.,capture_id=e['capture_id'],
               epoch=e['epoch'],start=e['start'],channels=['0'])
    review.observe_history('a',[history('error')]);draft=review.prepare_history(review.unaccounted_history('a')[0]['history_key'])['job_key']
    life.history('a',[history('error')],bind_only=True)
    assert not catalog.db.execute('SELECT * FROM uid_history_capture_links').fetchall()
    assert not review.detail(draft)['can_review']


def test_regular_retraction_is_not_a_counter_reset(tmp_path,monkeypatch):
    from test_uid_recorder_cancel import record,status,motion
    from test_cancel_motion import move
    events=[(.1,motion(move(1,100))),(.1,status(filament_used=100)),
        (.1,motion(move(2,-2))),(.1,status(filament_used=98)),
        (.1,motion(move(3,12))),(.1,status(filament_used=110)),
        (.1,status(state='cancelled',filament_used=110))]
    captured,=record(tmp_path,monkeypatch,events)
    assert captured['counter_reset'] is False
    assert captured['comparison']['matches']

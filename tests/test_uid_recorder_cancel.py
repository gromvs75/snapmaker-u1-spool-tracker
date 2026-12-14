"""Exercise the production recorder, including packet arrival order and settling."""
import copy
import json
import time
import pytest

from test_accounting import setup_plan
from test_stream_accounting import make_evidence
from test_cancel_motion import move
from tracker_uid_recorder import MotionStreamRecorder


def status(**stats):
    return {'method': 'notify_tracker_status', 'params': {'status': {'print_stats': stats}}}


def motion(*rows):
    return {'method': 'notify_tracker_head_0', 'params': {'data': list(rows)}}


def record(tmp_path, monkeypatch, events, *, retry=False, expected_records=1,
           initial_status=None, live_samples=None, stock_samples=None):
    store, *_ = setup_plan(tmp_path)
    profile = make_evidence(store)['profile']
    clock = [1010.0]
    monkeypatch.setattr(time, 'time', lambda: clock[0])
    monkeypatch.setattr(time, 'monotonic', lambda: clock[0])
    received, starts = [], []
    class Lifecycle:
        def start(self, pid, **kw): starts.append(kw)
        def disconnected(self, *args): pass
        def live_usage(self, pid, epoch, capture_id, amounts, stock_uids=None):
            if live_samples is not None:
                live_samples.append(amounts)
            if stock_samples is not None and amounts:
                stock_samples.append(stock_uids)
        def terminal(self, pid, e):
            received.append(copy.deepcopy(e))
            if retry and len(received)==1:
                return {'status':'review','reason':'Spool continuity lost; review additional consumption'}
            return {'status': 'applied' if e['comparison']['matches'] else 'review',
                    'reason': 'Motion differs from printer total'}
    recorder = MotionStreamRecorder(store, Lifecycle(), 'a', channels=['0'])
    standby = {'print_stats': {'state': 'standby'}, **(initial_status or {})}
    queue = [(0, {'id': 10, 'result': {'status': standby}}),
             *[(0, {'id': n, 'result': {}}) for n in range(1, 5)],
             (0, status(state='printing', filename='job.gcode', filament_used=0)), *events]
    class Socket:
        probe = None
        def send(self, payload):
            request = json.loads(payload)
            if request['method'] == 'objects/query':
                self.probe = dict(id=request['id'], result={'status': {'webhooks': {'state': 'ready'}}})
        def receive(self):
            nonlocal profile
            if self.probe is not None:
                response, self.probe = self.probe, None
                return response
            if queue:
                dt, item = queue.pop(0)
                clock[0] += dt
                if '_profile' in item:
                    profile=dict(profile,**item['_profile'])
                    item={}
                if starts: store._motion_slicer_profile = profile
                return item
            clock[0] += 1
            if (len(received)>=(2 if retry else expected_records)) or clock[0] > 1060: recorder.stop_event.set()
            return None
    try:
        recorder._capture(Socket(), store.read()['printer'])
    finally:
        recorder.stop()
    return received


def test_live_motion_estimate_ignores_rfid_on_unused_heads(tmp_path, monkeypatch):
    observed = {
        'filament_feed left': {'extruder0': {
            'module_exist': True, 'disable_auto': False, 'filament_detected': True}},
        'filament_detect': {'state': [0, 1, 1, 1], 'info': [{'CARD_UID': 0}] * 4},
    }
    samples = []
    events = [(1, motion(move(1, 100))), (1, status(filament_used=100)),
              (1, motion(move(2, 100))), (1, status(filament_used=200)),
              (1, status(state='cancelled', filament_used=200))]
    record(tmp_path, monkeypatch, events, initial_status=observed, live_samples=samples)
    measured = [sample for sample in samples if sample]
    assert len(measured) == 2 and all(sample.keys() == {'0'} for sample in measured)
    assert measured[0]['0'] == pytest.approx(.298, abs=.001)
    assert measured[1]['0'] == pytest.approx(.597, abs=.001)
    assert samples[-1] is None


@pytest.mark.parametrize('duplicate', [False, True])
def test_stock_uid_preview_requires_unique_unchanged_tag(tmp_path, monkeypatch, duplicate):
    uid = [4, 17, 34, 51]
    observed = {
        'filament_feed left': {'extruder0': {
            'module_exist': True, 'disable_auto': False, 'filament_detected': True}},
        'filament_detect': {'state': [0, 0, 0, 0], 'info': [
            {'CARD_UID': value} for value in (uid, 0, 0, uid if duplicate else 0)
        ]},
    }
    samples = []
    events = [(1, motion(move(1, 100))), (1, status(filament_used=100)),
              (1, status(state='cancelled', filament_used=100))]
    record(tmp_path, monkeypatch, events, initial_status=observed, stock_samples=samples)
    assert samples == [({} if duplicate else {'0': '04112233'})]


@pytest.mark.parametrize('fresh_profile',[True,False])
def test_new_stopped_print_never_uses_previous_print_profile(tmp_path,monkeypatch,fresh_profile):
    events=[(0.1,motion(move(1,100))), (0.1,status(state='cancelled',filament_used=100)),
            *[(1,{}) for _ in range(6)],
            (0.1,status(state='printing',filename='job.gcode',filament_used=0)),
            # Replacing the dict with a copy must not make old identity fresh.
            (0.1,{'_profile':{}}), (0.1,motion(move(1,50))),
            (0.1,status(state='cancelled',filament_used=50)),
            *[(1,{}) for _ in range(6)]]
    if fresh_profile:
        events.append((0.1,{'_profile':{'started_at':1016.3,'history_job_id':'second'}}))
    records=record(tmp_path,monkeypatch,events,expected_records=2)
    assert len(records)==(2 if fresh_profile else 1)
    assert records[0]['heads'][0]['net_mm']==100
    if fresh_profile:
        assert records[1]['profile']['history_job_id']=='second'
        assert records[1]['heads'][0]['net_mm']==50


def test_retry_keeps_submitted_terminal_evidence(tmp_path,monkeypatch):
    events=[(0.1,motion(move(1,100))), (0.1,status(state='cancelled',filament_used=100)),
            *[(1,{}) for _ in range(6)], (0.1,status(filament_used=99.98))]
    records=record(tmp_path,monkeypatch,events,retry=True)
    assert len(records)>=2 and all(r==records[0] for r in records)


@pytest.mark.parametrize('before_status', [True, False])
def test_service_retract_before_or_after_cancel_is_excluded(tmp_path, monkeypatch, before_status):
    tail = [(0.1, motion(move(2, -2))), (0.005, status(state='cancelled'))]
    if not before_status: tail.reverse()
    events = [(0.1, motion(move(1, 100))), (0.1, status(filament_used=100)), *tail]
    evidence, = record(tmp_path, monkeypatch, events)
    assert evidence['comparison']['matches']
    assert evidence['heads'][0]['net_mm'] == 100


def test_late_final_counter_and_motion_replace_initial_cancel_total(tmp_path, monkeypatch):
    events = [(0.1, motion(move(1, 100))), (0.1, status(filament_used=100)),
              (0.1, status(state='cancelled')),
              (2, motion(move(2, 5), move(3, -2))), (1, status(filament_used=105))]
    evidence, = record(tmp_path, monkeypatch, events)
    assert evidence['comparison']['printer_total_mm'] == 105
    assert evidence['heads'][0]['net_mm'] == 105


def test_delayed_forward_batch_can_settle_before_evidence_is_persisted(tmp_path, monkeypatch):
    events = [(0.1, motion(move(1, 99))), (0.1, status(state='cancelled', filament_used=100)),
              # Empty packets let the actual retry loop run past four seconds.
              *[(1, {}) for _ in range(7)], (0.1, motion(move(2, 1), move(3, -2)))]
    evidence, = record(tmp_path, monkeypatch, events)
    assert evidence['comparison']['matches'] and evidence['heads'][0]['net_mm'] == 100


def test_unexplained_mismatch_stays_review(tmp_path, monkeypatch):
    evidence, = record(tmp_path, monkeypatch, [
        (0.1, motion(move(1, 97))), (0.1, status(state='cancelled', filament_used=100))])
    assert not evidence['comparison']['matches']


def test_idle_counter_reset_does_not_replace_cancelled_job_counter(tmp_path, monkeypatch):
    evidence, = record(tmp_path, monkeypatch, [
        (0.1, motion(move(1, 100))), (0.1, status(state='cancelled', filament_used=100)),
        (0.1, status(state='standby', filename='', filament_used=0)), (0.1, motion(move(2, -2)))])
    assert evidence['comparison']['printer_total_mm'] == 100
    assert evidence['heads'][0]['net_mm'] == 100


def test_continuing_motion_cannot_be_committed_at_settlement_deadline(tmp_path, monkeypatch):
    events = [(0.1, motion(move(1, 100))), (0.1, status(state='cancelled', filament_used=100))]
    for t in range(2, 37):
        events.extend([(1, motion(move(t, 1))), (0, status(filament_used=99 + t))])
    assert record(tmp_path, monkeypatch, events) == []

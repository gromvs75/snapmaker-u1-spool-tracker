"""Offline replay of a saved U1 cancellation through the actual recorder.

Reads exported evidence only. Uses a fake socket, temporary log directory and
an in-memory terminal sink; no printer, installed application or database writes.
Initial subscription state is reconstructed from the saved start evidence.
"""
import argparse
import copy
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source', 'capture', 'events', 'output'):
        parser.add_argument('--' + name, type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.source.resolve() / 'src'))
    from tracker_uid_recorder import MotionStreamRecorder
    from motion_allocation import provisional_allocation

    saved = json.loads(args.capture.read_text())
    source = saved['evidence']
    start = saved['history']['start_time']
    events = [json.loads(line) for line in args.events.open()]
    # Keep the pre-start margin: history's timestamp can be milliseconds later
    # than the live printing notification that establishes the observed start.
    events = [r for r in events if r['kind'] == 'event']
    start = min(start, events[0]['time']) - .001
    channel = dict(module_exist=True, disable_auto=False, filament_detected=True)
    initial = {'print_stats': {'state': 'standby'},
               'print_task_config': {'extruder_map_table': source['profile']['mapping'],
                                     'extruders_replenished': source['profile']['replenished']},
               'filament_detect': {'state': [0] * 4, 'info': [{'CARD_UID': 0} for _ in range(4)]},
               'filament_feed left': {'extruder0': channel, 'extruder1': channel},
               'filament_feed right': {'extruder2': channel, 'extruder3': channel}}
    queue = [(start, {'id': 10, 'result': {'status': initial}}),
             *[(start, {'id': i, 'result': {}}) for i in range(1, 5)],
             *[(r['time'], {'method': r['method'], 'params': r['params']}) for r in events]]
    clock = [start]
    captured, starts = [], []
    class Sink:
        def start(self, pid, **kw): starts.append(kw)
        def disconnected(self, *a): pass
        def terminal(self, pid, evidence):
            captured.append(copy.deepcopy(evidence))
            return {'status': 'applied' if evidence['comparison']['matches'] else 'review',
                    'reason': 'Motion differs from printer total'}
    with tempfile.TemporaryDirectory(prefix='cancel-replay-') as directory:
        store = SimpleNamespace(directory=Path(directory), read=lambda: copy.deepcopy(source['start']))
        recorder = MotionStreamRecorder(store, Sink(), 'replay')
        class Socket:
            def send(self, payload): pass
            def receive(self):
                if captured:
                    recorder.stop_event.set()
                    return None
                if queue:
                    at, item = queue.pop(0)
                    clock[0] = at
                    if starts: store._motion_slicer_profile = source['profile']
                    return item
                clock[0] += .5
                if clock[0] > events[-1]['time'] + 40: recorder.stop_event.set()
                return None
        try:
            with patch('time.time', lambda: clock[0]), patch('time.monotonic', lambda: clock[0]):
                recorder._capture(Socket(), store.read()['printer'])
        finally:
            recorder.stop()
    if not captured: raise RuntimeError('Recorder produced no terminal evidence')
    e = captured[-1]
    allocation = provisional_allocation(e['heads'], e['start'], e['start'], e['profile'])
    report = {'source': str(args.source), 'raw_events': len(events), 'observed_starts': len(starts),
              'network_used': False, 'inventory_written': False,
              'initial_subscription': 'reconstructed from saved evidence, not captured live',
              'comparison': e['comparison'], 'heads': e['heads'], 'allocation': allocation}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({k: report[k] for k in ('raw_events', 'observed_starts', 'comparison', 'allocation')}, ensure_ascii=False))


if __name__ == '__main__':
    main()

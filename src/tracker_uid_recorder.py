"""UID-only U1 stream recorder promoted from the verified lifecycle bench.

Amounts are estimates; untagged spool identity follows the user's assignment.
Klipper provides no sequence numbers, so matching the aggregate counter is a
consistency check, not proof of measured physical consumption or spool identity.
"""
import copy
import json
import logging
import math
from logging.handlers import RotatingFileHandler
import socket
import threading
import time
import uuid
from motion_analysis import HeadMotionSummary, MotionDataError
from cancel_motion import CancellationMotionWindow
from motion_allocation import provisional_allocation
from print_statistics import klipper_print_start, same_klipper_start
from feed_evidence import FeedEvidence
from tag_evidence import TagEvidence, known_on_head
from tool_mapping import validate_mapping, MappingError

class StreamError(Exception):
    pass


MOTION_PROBE_ID = 20
MOTION_IDLE_SECONDS = 6
MOTION_PROBE_TIMEOUT = 3


def subscribe_motion(ws):
    """Subscribe read-only to status and the four physical extrusion queues."""
    requests = [
        {'id': 10, 'method': 'objects/subscribe', 'params': {'objects': {'print_stats': None, 'filament_detect': None, 'print_task_config': None, 'system_stats': None, 'filament_feed left': None, 'filament_feed right': None}, 'response_template': {'method': 'notify_tracker_status'}}}
    ]
    for i in range(4):
        requests.append({'id': i + 1, 'method': 'motion_report/dump_trapq',
                         'params': {'name': 'extruder' if i == 0 else f'extruder{i}',
                                    'response_template': {'method': f'notify_tracker_head_{i}'}}})
    for request in requests:
        ws.send(json.dumps(request).encode('utf-8'))
    return {request['id'] for request in requests}


def accept_subscription(message, pending):
    request_id = message.get('id')
    if request_id not in pending:
        return False
    if 'error' in message or not isinstance(message.get('result'), dict):
        raise StreamError(f'Subscription {request_id} failed')
    pending.remove(request_id)
    return True


class MotionStreamRecorder:
    def __init__(self, store, lifecycle, printer_id, channels=None, *, on_subscribed=None):
        self.on_subscribed = on_subscribed
        self.lifecycle = lifecycle
        self.printer_id = printer_id
        self.channels = None if channels is None else tuple(channels)
        if lifecycle is None or not printer_id:raise ValueError("UID lifecycle and printer identity required")
        self.store = store
        self.stop_event = threading.Event()
        self.thread = None
        self.logger = logging.getLogger('tracker_uid.motion.'+printer_id+'.'+uuid.uuid4().hex)
        self.logger.propagate = False
        self.logger.setLevel(logging.INFO)
        store.directory.mkdir(parents=True, exist_ok=True)
        self.handler = RotatingFileHandler(store.directory / 'motion-diagnostic.jsonl', maxBytes=32_000_000,
                                           backupCount=4, encoding='utf-8')
        self.logger.addHandler(self.handler)
        self.lifecycle_logger = logging.getLogger('tracker_uid.lifecycle.'+printer_id+'.'+uuid.uuid4().hex)
        self.lifecycle_logger.propagate = False
        self.lifecycle_logger.setLevel(logging.INFO)
        self.lifecycle_handler = RotatingFileHandler(store.directory / 'motion-lifecycle.jsonl', maxBytes=2_000_000,
                                                      backupCount=2, encoding='utf-8')
        self.lifecycle_logger.addHandler(self.lifecycle_handler)

    def _write(self, kind, **fields):
        import time
        record = json.dumps({'time': time.time(), 'kind': kind, **fields}, ensure_ascii=False, separators=(',', ':'))
        self.logger.info(record)
        if kind not in ('event', 'motion_summary'):
            self.lifecycle_logger.info(record)

    def _capture(self, ws, config):
        try:
            return self._capture_connected(ws, config)
        finally:
            if self.lifecycle is not None:
                self.lifecycle.disconnected(self.printer_id, 'Motion capture stopped or disconnected')

    def _capture_connected(self, ws, config):
        self._write('connecting', note='Experimental estimated accounting; uncertain jobs require review')
        pending = subscribe_motion(ws)
        subscription_deadline = time.monotonic() + 5
        last_stream_message = time.monotonic()
        probe_deadline = None
        last_check = 0
        summary = HeadMotionSummary()
        print_state = None
        filename = ''
        started_mid_print = True
        attachment_profile = None
        attachment_time = None
        estimated_start = None
        last_summary = 0
        spool_snapshot = None
        observed_start = None
        printer_start_clock = None
        printer_total_mm = None
        counter_reset = False
        feed = FeedEvidence()
        tags = TagEvidence()
        capture_epoch = uuid.uuid4().hex
        capture_id = None
        completion_time = None
        terminal = None
        submitted_evidence = None
        cancel_window = CancellationMotionWindow()
        terminal_activity = None
        start_ready = False
        next_live_update = 0
        last_live_update = None
        previous_attempt = 0
        previous_profile = getattr(self.store, '_motion_slicer_profile', None)
        start_profile_baseline = previous_profile
        task_config = {}
        initial_mapping = None
        mapping_changed = False
        observed_mappings = []
        error_job_start = None
        def observe_phase(state, stats):
            if self.lifecycle is None or not capture_id or not hasattr(self.lifecycle,'phase'): return
            channels=feed.report()['channels']
            self.lifecycle.phase(self.printer_id,capture_epoch,capture_id,dict(
                print_stats=dict(stats,state=state,filename=stats.get('filename',filename),filament_used=printer_total_mm),
                print_task_config=dict(task_config),
                **{name:{'extruder'+str(i):channels[i] or {} for i in indices}
                   for name,indices in [('filament_feed left',(0,1)),('filament_feed right',(2,3))]}))
        def observe_mapping(status):
            nonlocal mapping_changed
            update = status.get('print_task_config') if isinstance(status, dict) else None
            if update is None:
                return
            if not isinstance(update, dict):
                mapping_changed = True
                return
            task_config.update(update)
            try:
                if 'extruder_map_table' in update:
                    observed_mappings.append(validate_mapping(update['extruder_map_table']))
                if 'extruders_replenished' in update and validate_mapping(update['extruders_replenished']) != [0, 1, 2, 3]:
                    mapping_changed = True
            except MappingError:
                mapping_changed = True
        def current_profile():
            profile = getattr(self.store, '_motion_slicer_profile', None)
            if attachment_profile is not None:
                if (isinstance(profile, dict) and profile['filename'] == filename
                        and all(profile.get(k) == attachment_profile[k] for k in
                                ('history_job_id', 'started_at', 'file_sha256', 'mapping'))):
                    return profile
                return None
            same_previous_job = (isinstance(profile, dict) and isinstance(start_profile_baseline, dict)
                                 and all(profile.get(k)==start_profile_baseline.get(k)
                                         for k in ('filename','history_job_id','started_at')))
            if (not isinstance(profile, dict) or same_previous_job or profile.get('filename') != filename
                    or started_mid_print or observed_start is None
                    or isinstance(profile.get('started_at'), bool)
                    or not isinstance(profile.get('started_at'), (int, float))
                    or not math.isfinite(profile['started_at'])):
                return None
            if printer_start_clock is not None:
                if not same_klipper_start(printer_start_clock, profile.get('printer_start_clock')):
                    return None
            elif abs(profile['started_at'] - observed_start) > 30:
                return None
            return profile
        def write_summary(note):
            heads = summary.result()
            allocation, allocation_error = [], None
            try:
                profile = current_profile()
                allocation = provisional_allocation(heads, spool_snapshot, self.store.read(), profile)
            except (ValueError, TypeError, KeyError) as exc:
                allocation_error = str(exc)
            comparison = None
            try:
                comparison = summary.compare_printer_total(printer_total_mm)
            except MotionDataError:
                pass
            self._write('motion_summary', filename=filename, heads=heads, allocation=allocation,
                        allocation_error=allocation_error, started_mid_print=started_mid_print,
                        printer_comparison=comparison, feeder_evidence=feed.report(), tag_evidence=tags.report(feed.report()),
                        provisional=True, note=note)
        def live_estimate():
            if (not start_ready or started_mid_print or not summary.valid or counter_reset
                    or mapping_changed or print_state not in ('printing', 'paused', 'error')):
                return None
            profile = current_profile()
            if profile is None or any(m != profile['mapping'] for m in observed_mappings):
                return None
            feeder = feed.report()
            tagged = tags.report(feeder)
            if not feeder['valid']:
                return None
            try:
                motion = provisional_allocation(summary.result(), spool_snapshot, spool_snapshot, profile)
            except (ValueError, KeyError, TypeError):
                return None
            for row in motion:
                i = row['head']
                if (
                    not feeder['covered'][i] or feeder['insertions'][i]
                    or not known_on_head(tagged, i) or not tagged['unchanged'][i]
                    or row['estimated_g'] is None
                ):
                    return None
            totals = {str(row['head']): row['estimated_g'] for row in motion}
            initial, final = tagged['initial'], tagged['final']
            stock_uids = {}
            if initial is not None and final is not None:
                for row in motion:
                    i = row['head']
                    uid = initial[i]
                    if (uid and final[i] == uid and final.count(uid) == initial.count(uid) == 1
                            and not feeder['runouts'][i]):
                        stock_uids[str(i)] = uid.upper()
            return totals, stock_uids

        def terminal_snapshot(state):
            report = feed.report()
            return dict(state=state, filename=filename, profile=current_profile(),
                        printer_total_mm=printer_total_mm, counter_reset=counter_reset,
                        feed=report, tags=tags.report(report), mapping_changed=mapping_changed,
                        mappings=tuple(observed_mappings))

        def try_commit():
            nonlocal submitted_evidence, previous_profile
            if submitted_evidence is not None:
                result = self.lifecycle.terminal(self.printer_id, submitted_evidence)
                if result['status']=='review':
                    raise ValueError(result['reason'])
                return result['status'] in ('applied','duplicate')
            profile = terminal['profile']
            if profile is None and print_state == terminal['state'] and filename == terminal['filename']:
                profile = current_profile()
            if not start_ready or not summary.valid or profile is None:
                raise ValueError('Start, stream or verified profile unavailable')
            previous_profile = profile
            if terminal['mapping_changed']:
                self.lifecycle.disconnected(self.printer_id, 'Automatic transition requires research; debit blocked')
                raise ValueError('Automatic transition requires research; debit blocked')
            if self.lifecycle is not None:
                cancelled = terminal['state'] == 'cancelled'
                cancel_heads = None
                try:
                    if cancelled:
                        cancel_heads, comparison = cancel_window.select(summary, terminal['printer_total_mm'], time.monotonic())
                    else:
                        comparison = summary.compare_printer_total(terminal['printer_total_mm'])
                except MotionDataError:
                    # Preserve observed feeder/placement continuity when the
                    # printer has no usable aggregate motion counter.
                    comparison = {'matches': False, 'printer_total_mm': None}
                if comparison.get('matches') is not True and time.monotonic() - completion_time < 30:
                    # Do not persist immutable terminal evidence before delayed
                    # motion/status packets have had a chance to settle.
                    raise ValueError('Motion differs from printer total')
                evidence = {'complete': attachment_profile is None, 'observed_from_attachment': attachment_profile is not None,
                            'continuous': True,
                            'counter_reset': terminal['counter_reset'],
                            'comparison': comparison,
                            'mapping_consistent': ((initial_mapping is None or initial_mapping == profile['mapping'])
                                                   and all(m == profile['mapping'] for m in terminal['mappings'])),
                            'feed': terminal['feed'], 'tags': terminal['tags'],
                            'heads': (cancel_heads or summary.result()) if cancelled else summary.result(),
                            'profile': profile, 'start': spool_snapshot, 'epoch': capture_epoch,
                            'capture_id': capture_id,
                            'terminal_state': 'cancelled' if cancelled else 'completed'}
                # Once submitted, retry this same terminal record. Later idle
                # packets must not replace it or obscure the first review cause.
                submitted_evidence = copy.deepcopy(evidence)
                result = self.lifecycle.terminal(self.printer_id, submitted_evidence)
                if result['status'] == 'review':
                    raise ValueError(result['reason'])
                return result['status'] in ('applied', 'duplicate')
        while not self.stop_event.is_set():
            now = time.monotonic()
            if pending and now >= subscription_deadline:
                raise StreamError("Timed out waiting for motion subscriptions")
            if not pending:
                if probe_deadline is not None and now >= probe_deadline:
                    raise StreamError('Motion connection did not answer a Klipper status query')
                if probe_deadline is None and now - last_stream_message >= MOTION_IDLE_SECONDS:
                    # A powered-off U1 can leave the old WebSocket open. Query
                    # Klipper over that socket so quiet healthy printers stay connected.
                    ws.send(json.dumps(dict(id=MOTION_PROBE_ID, method='objects/query',
                                            params={'objects': {'webhooks': ['state']}})).encode('utf-8'))
                    probe_deadline = now + MOTION_PROBE_TIMEOUT
            if (not pending and estimated_start is not None and not start_ready
                    and print_state in ('printing', 'paused') and now - previous_attempt >= 1):
                profile = getattr(self.store, '_motion_slicer_profile', None)
                if (isinstance(profile, dict) and profile.get('history_job_id') and profile['filename'] == filename
                        and abs(profile['started_at'] - estimated_start) <= 30
                        and profile['started_at'] <= attachment_time):
                    previous_attempt = now
                    capture_id = uuid.uuid4().hex
                    placement = self.lifecycle.attach_active(self.printer_id, profile, attachment_time,
                                                           capture_epoch, capture_id)
                    if placement is not None:
                        attachment_profile = profile
                        spool_snapshot = placement
                        start_ready = True
                        self._write('attached_active_job', filename=filename, history_job_id=profile['history_job_id'])
            if (completion_time is not None and now - completion_time >= 4 and now - previous_attempt >= 2
                    and (terminal['state'] != 'cancelled' or now - terminal_activity >= 4 or now - completion_time >= 30)):
                previous_attempt = now
                if terminal['state'] == 'cancelled' and now - terminal_activity < 4:
                    self.lifecycle.disconnected(self.printer_id, 'Cancellation motion did not settle')
                    self._write('auto_accounting_review', reason='Cancellation motion did not settle')
                    completion_time = None
                elif now - completion_time > 35:
                    if terminal['state'] == 'cancelled':
                        self.lifecycle.disconnected(self.printer_id, 'Cancellation motion did not settle')
                    self._write('auto_accounting_review', reason='Complete verified evidence unavailable')
                    completion_time = None
                else:
                    try:
                        if try_commit():
                            self._write('auto_accounting_committed', filename=terminal['filename'],
                                        note='Estimated usage; untagged spool identity follows user slot assignment')
                        completion_time = None
                    except (ValueError, MotionDataError, KeyError, TypeError) as exc:
                        if now - completion_time >= 30:
                            if terminal['state'] == 'cancelled':
                                self.lifecycle.disconnected(self.printer_id, 'Cancellation motion did not settle')
                            self._write('auto_accounting_review', reason=str(exc)[:200])
                            completion_time = None
            if capture_id and now >= next_live_update and hasattr(self.lifecycle, 'live_usage'):
                next_live_update = now + .5
                estimate = live_estimate()
                update = (capture_id, *(estimate if estimate is not None else (None, {})))
                if update != last_live_update:
                    self.lifecycle.live_usage(self.printer_id, capture_epoch, *update)
                    last_live_update = update
            if now - last_check >= 3:
                latest = self.store.read()['printer']
                if not latest['enabled'] or (latest['host'], latest['port']) != (config['host'], config['port']):
                    self._write('stopped', reason='Monitor configuration changed')
                    return
                last_check = now
            try:
                message = ws.receive()
            except socket.timeout:
                continue
            if message is None:
                continue
            if not isinstance(message, dict):
                raise StreamError('Invalid notification')
            if message.get('id') == MOTION_PROBE_ID:
                if probe_deadline is not None:
                    result = message.get('result', {})
                    if result.get('status', {}).get('webhooks', {}).get('state') != 'ready':
                        raise StreamError('Klipper is not ready on the motion connection')
                    last_stream_message = time.monotonic()
                    probe_deadline = None
                continue
            if accept_subscription(message, pending):
                self._write('subscription', id=message['id'], result=message['result'])
                if message['id'] == 10:
                    initial_status = message['result'].get('status', {})
                    observe_mapping(initial_status)
                    feed.apply(initial_status)
                    tags.apply(initial_status)
                    stats = initial_status.get('print_stats', {})
                    print_state = stats.get('state')
                    filename = stats.get('filename', '')
                    started_mid_print = print_state in ('printing', 'paused')
                    if started_mid_print:
                        duration = stats.get('total_duration')
                        if type(duration) in (float, int) and duration >= 0:
                            attachment_time = time.time()
                            estimated_start = attachment_time - duration
                        spool_snapshot = self.store.read()
                if not pending:
                    last_stream_message = time.monotonic()
                    if self.on_subscribed:
                        self.on_subscribed()
                    self._write('subscribed', note='Subscriptions accepted; receipt of motion is not yet verified')
            method = message.get('method', '')
            if method in ('notify_klippy_disconnected', 'notify_klippy_shutdown'):
                raise StreamError('Klipper disconnected')
            if method == 'notify_tracker_status' or method in {f'notify_tracker_head_{i}' for i in range(4)}:
                last_stream_message = time.monotonic()
                probe_deadline = None
                self._write('event', method=method, params=message.get('params'))
                params = message.get('params')
                if method == 'notify_tracker_status' and isinstance(params, dict):
                    status = params.get('status', {})
                    stats = status.get('print_stats', {})
                    if not isinstance(stats, dict) or stats.get('state') != 'complete':
                        observe_mapping(status)
                    feed.apply(status)
                    tags.apply(status)
                    if isinstance(stats, dict):
                        state = stats.get('state', print_state)
                        # Resume notifications may be the only place where
                        # the printer exposes a counter rewind. Preserve it
                        # before the same-job fast path below returns.
                        if 'filament_used' in stats:
                            value=stats['filament_used']
                            if (print_state in ('paused','error') and state == 'printing'
                                    and type(value) in (int,float) and math.isfinite(value) and value>=0
                                    and type(printer_total_mm) in (int,float) and math.isfinite(printer_total_mm)
                                    and value < printer_total_mm-.1):
                                counter_reset=True
                                self._write('printer_counter_reset',filename=filename,before_mm=printer_total_mm,after_mm=value)
                            printer_total_mm=value
                        if state != print_state and 'state' in stats:
                            self._write('print_state', previous=print_state, state=state,
                                        filename=stats.get('filename') or filename)
                        if state == 'printing' and print_state not in ('printing', 'paused'):
                            profile_before_resume = current_profile()
                            same_resumed_job = (print_state == 'error' and error_job_start is not None
                                                and isinstance(profile_before_resume, dict)
                                                and profile_before_resume.get('started_at') == error_job_start
                                                and (not stats.get('filename') or stats['filename'] == filename))
                            if same_resumed_job:
                                observe_phase(state,stats)
                                print_state = state
                                continue
                            if print_state == 'error':
                                # Without a verified same-job identity do not
                                # treat this transition as a fresh capture.
                                started_mid_print = True
                                print_state = state
                                continue
                            estimated_start = attachment_profile = None
                            summary = HeadMotionSummary()
                            started_mid_print = False
                            observed_start = time.time()
                            printer_start_clock = klipper_print_start(params.get('eventtime'), stats.get('total_duration'))
                            spool_snapshot = self.store.read()
                            printer_total_mm = None
                            counter_reset = False
                            feed = feed.for_new_job()
                            tags = tags.for_new_job()
                            observed_mappings.clear()
                            try:
                                initial_mapping = validate_mapping(task_config.get('extruder_map_table'))
                            except MappingError:
                                initial_mapping = None
                            try:
                                mapping_changed = ('extruders_replenished' in task_config and
                                                   validate_mapping(task_config['extruders_replenished']) != [0, 1, 2, 3])
                            except MappingError:
                                mapping_changed = True
                            capture_id = uuid.uuid4().hex
                            start_profile_baseline = previous_profile
                            # Klipper sends object deltas: reprinting the same
                            # file may change only state. Use the filename from
                            # this connection's subscribed status, never a saved
                            # plan or another connection's cache.
                            start_filename = stats.get('filename', filename)
                            start_ready = not pending and isinstance(start_filename, str) and bool(start_filename)
                            if self.lifecycle is not None and start_ready:
                                self.lifecycle.start(self.printer_id, filename=start_filename,
                                    observed_at=observed_start, capture_id=capture_id, epoch=capture_epoch,
                                    printer_start_clock=printer_start_clock,
                                    start=spool_snapshot, channels=self.channels if self.channels is not None else [str(i) for i in range(4) if spool_snapshot['slots'].get(str(i+1))])
                            completion_time = None
                            terminal = None
                            submitted_evidence = None
                            cancel_window = CancellationMotionWindow()
                            terminal_activity = None
                            error_job_start = None
                        if 'filament_used' in stats:
                            printer_total_mm = stats['filament_used']
                        if 'filename' in stats:
                            filename = stats['filename'] if isinstance(stats['filename'], str) else ''
                        if (completion_time is not None and state == terminal['state']
                                and filename == terminal['filename'] and 'filament_used' in stats
                                and state in ('complete', 'cancelled')):
                            if terminal['printer_total_mm'] != printer_total_mm:
                                terminal_activity = now
                            terminal['printer_total_mm'] = printer_total_mm
                        if state == 'complete' and print_state in ('printing', 'paused') and summary.valid:
                            # Idle updates can clear the job, counter and verified
                            # profile before the final motion batches settle.
                            terminal = terminal_snapshot(state)
                            write_summary('Diagnostic estimate only; completion batches may arrive later; no debit')
                            completion_time = now
                            previous_profile = getattr(self.store, '_motion_slicer_profile', None)
                        elif state == 'error':
                            profile_at_error = current_profile()
                            error_job_start = profile_at_error.get('started_at') if isinstance(profile_at_error, dict) else None
                            completion_time = None
                        elif state == 'cancelled':
                            # Wait for late motion and history, just as for a
                            # completion. Only the motion path can debit a
                            # partial print; the full slicer plan cannot.
                            profile_at_cancel = current_profile()
                            same_failed_job = (print_state == 'error' and error_job_start is not None
                                               and isinstance(profile_at_cancel, dict)
                                               and profile_at_cancel.get('started_at') == error_job_start)
                            if (print_state in ('printing', 'paused') or same_failed_job) and summary.valid:
                                terminal = terminal_snapshot(state)
                                completion_time = now
                                terminal_activity = now
                                if profile_at_cancel is not None:
                                    previous_profile = profile_at_cancel
                            error_job_start = None
                        print_state = state
                        observe_phase(state,stats)
                elif method.startswith('notify_tracker_head_') and summary.valid:
                    try:
                        head = int(method[-1])
                        rows = params.get('data') if isinstance(params, dict) else None
                        cancel_window.add(summary, head, rows, now)
                        if completion_time is not None and terminal['state'] == 'cancelled' and rows:
                            terminal_activity = now
                        if now - last_summary >= 30:
                            write_summary('Diagnostic estimate only; no debit')
                            last_summary = now
                    except MotionDataError as exc:
                        self._write('motion_summary_invalid', error=str(exc))
        self._write('stopped', reason='Tracker exited')

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=7)
        self.logger.removeHandler(self.handler)
        self.handler.close()
        self.lifecycle_logger.removeHandler(self.lifecycle_handler)
        self.lifecycle_handler.close()

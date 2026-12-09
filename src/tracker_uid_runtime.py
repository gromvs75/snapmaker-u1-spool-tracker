"""Queued multi-printer integration. SQLite belongs exclusively to the owner.

Transports/recorders are injected explicitly; this module discovers no installed
configuration and opens no network connections by itself. Stop producers before
closing the owner. Recorder callbacks wait for acknowledgement (backpressure).
"""
import copy
from concurrent.futures import Future
from queue import Queue, Full
import threading
import socket

from tracker_uid_catalog import UidCatalog
from tracker_uid_accounting import TrackerUidService
from tracker_uid_motion_adapter import UidMotionAdapter
from tracker_uid_motion_lifecycle import MotionLifecycle


def history_read_timeout(error):
    # socket.timeout is a distinct OSError in the bundled Python 3.9.
    return isinstance(getattr(error, 'reason', error), (TimeoutError, socket.timeout))


class _SnapshotFleet:
    def __init__(self): self.value = {}
    def snapshot(self): return copy.deepcopy(self.value)


class AccountingOwner:
    def __init__(self, path, fleet, *, capacity=128):
        if capacity < 1: raise ValueError('Positive queue capacity required')
        self.fleet = fleet
        self.queue = Queue(capacity)
        self.lock = threading.Lock()
        self.closed = False
        self.ready = Future()
        self.thread = threading.Thread(target=self._run, args=(path,), name='uid-sqlite-owner')
        self.thread.start()
        self.ready.result()

    def submit(self, operation, *args, **kwargs):
        # Snapshot at ingress, not after arbitrary queue latency. In particular,
        # start must bind the observed UID, not a later replacement in the slot.
        payload = copy.deepcopy((args, kwargs))
        snapshot = copy.deepcopy(self.fleet.snapshot())
        future = Future()
        while True:
            with self.lock:
                if self.closed: raise RuntimeError('Accounting owner closed')
                try:
                    self.queue.put((operation, payload, snapshot, future), timeout=.05)
                    return future
                except Full:
                    pass  # Release admission lock so shutdown/failure can proceed.

    def call(self, operation, *args, **kwargs):
        return self.submit(operation, *args, **kwargs).result()

    def _run(self, path):
        catalog = None
        try:
            catalog = UidCatalog(path)
            fleet = _SnapshotFleet()
            service = TrackerUidService(fleet, catalog)
            lifecycle = MotionLifecycle(UidMotionAdapter(service))
            from tracker_uid_library import Library
            library = Library(service.accounting)
            from tracker_uid_delivery import Delivery
            delivery = Delivery(service.accounting)
            from tracker_uid_reconciliation import Reconciliation
            reconciliation = Reconciliation(lifecycle.recovery, service.accounting)
            from tracker_uid_history_review import HistoryReview
            history_review = HistoryReview(service.accounting)
            # Repair only identity/reservation bookkeeping from persisted
            # terminal facts. This never estimates or deducts any grams.
            persisted = catalog.db.execute('SELECT * FROM uid_printer_history').fetchall()
            for pid in {r['printer_id'] for r in persisted}:
                lifecycle.history(pid,[dict(job_id=r['job_id'],start_time=r['started_at'],
                    filename=r['filename'],status=r['status']) for r in persisted if r['printer_id']==pid],bind_only=True)
            from tracker_uid_tags import Tags
            tags = Tags(service.accounting)
            from tracker_rfid import RfidRegistry
            rfid = RfidRegistry(library, delivery)
            from tracker_uid_guard import Guard
            guard=Guard(library)
            from tracker_uid_discovery import Discovery
            discovery=Discovery(library, enabled=bool(getattr(self.fleet,'rfid_auto_sync',False)))
            self.ready.set_result(threading.get_ident())
            while True:
                item = self.queue.get()
                if item is None:
                    # Stopping ownership interrupts any still-active capture.
                    for row in catalog.db.execute("SELECT DISTINCT printer_id FROM uid_jobs WHERE state='active'").fetchall():
                        lifecycle.disconnected(row[0], 'SQLite owner stopped')
                    self.queue.task_done()
                    break
                operation, (args, kwargs), snapshot, future = item
                try:
                    fleet.value = snapshot
                    if operation in ('desktop_snapshot','refresh','discovery_snapshot'):
                        fleet.value = self.fleet.snapshot()
                        discovery.refresh(fleet.snapshot())
                    if operation == 'discovery_snapshot':result=discovery.snapshot(fleet.snapshot())
                    elif operation == 'discovery_complete':result=discovery.complete(*args,fleet=self.fleet.snapshot(),**kwargs)
                    elif operation in ('rfid_prepare','rfid_claim','rfid_commit','rfid_approve_usage','rfid_pair','rfid_recheck','rfid_candidates','rfid_approve','rfid_pair_review'):
                        result=getattr(rfid,operation.removeprefix('rfid_'))(*args,fleet=self.fleet.snapshot(),**kwargs)
                    elif operation in ('tag_preview','tag_register'):
                        # Registration commits against current observations, not a queued stale scan.
                        result=getattr(tags,operation.removeprefix('tag_'))(*args,fleet=self.fleet.snapshot(),**kwargs)
                    elif operation == 'observe_history':
                        result = history_review.observe_history(*args)
                    elif operation == 'history_detail':
                        result = history_review.detail(*args, **kwargs)
                    elif operation == 'history_prepare':
                        key=args[0] if args else kwargs['history_key']
                        row=catalog.db.execute('SELECT * FROM uid_printer_history WHERE history_key=?',(key,)).fetchone()
                        if row:
                            rows=catalog.db.execute('SELECT * FROM uid_printer_history WHERE printer_id=?',(row['printer_id'],)).fetchall()
                            lifecycle.history(row['printer_id'],[dict(job_id=r['job_id'],start_time=r['started_at'],
                                filename=r['filename'],status=r['status']) for r in rows],bind_only=True)
                        result = history_review.prepare_history(*args, **kwargs)
                    elif operation == 'forecast_inventory':
                        result = library.forecast_inventory(fleet=fleet.snapshot())
                        for printer_id, printer in result['printers'].items():
                            heads = printer['heads']
                            pending = lifecycle.pending_print_usage(printer_id, guard.live.get(printer_id, {}), heads)
                            for head in heads:
                                if head['spool']:
                                    head['active_print_mg'] = None if pending is None else pending.get(head['spool']['spool_id'], 0)
                    elif operation == 'live_usage':result=lifecycle.live_usage(*args,**kwargs)
                    elif operation == 'monitor_status':result=guard.status(*args,**kwargs)
                    elif operation == 'monitor_clear':result=guard.live.pop(args[0],None)
                    elif operation == 'monitor_error':
                        guard.live[args[0]]=dict(connected=False,state='disconnected',filename='',checked_at=__import__('time').time(),error='Status unavailable');result=None
                    elif operation == 'guard_arm':
                        guard.armed[args[0]]=__import__('time').time();result=None
                    elif operation == 'guard_snapshot':result=guard.snapshot(*args,**kwargs)
                    elif operation == 'guard_check':result=guard.check(*args,fleet=self.fleet.snapshot(),**kwargs)
                    elif operation == 'guard_decision':result=guard.decision(*args,**kwargs)
                    elif operation == 'guard_result':result=guard.result(*args,**kwargs)
                    elif operation == 'print_end_state':
                        from tracker_print_end import observed_prints
                        result=observed_prints(catalog.db)
                    elif operation == 'desktop_snapshot':
                        from tracker_desktop_model import current_print_forecast, snapshot as desktop_snapshot
                        result=desktop_snapshot(library,history_review,fleet.snapshot())
                        result['discovered_spools']=discovery.snapshot(fleet.snapshot())
                        observed=guard.snapshot(result['selected_printer']);live=observed['monitor']
                        if live and 0<=__import__('time').time()-live['checked_at']<5:result['monitor'].update(live)
                        result['current_print_forecast']=current_print_forecast(result,lifecycle)
                        result['live_spools']=lifecycle.live_spool_usage(result['spools'], guard.live)
                        result['last_guard']=observed['guard']
                        if observed['guard']:
                            from tracker_uid_migration import history_identity
                            g=observed['guard'];j=g['job']
                            capture=catalog.db.execute('SELECT key FROM uid_motion_captures WHERE history_key=?',(history_identity(result['selected_printer'],j['job_id'],j['start_time']),)).fetchone()
                            if capture:g['job_key']=capture[0]
                            result['last_preflight']=g
                    elif operation == 'desktop_statistics':
                        from tracker_desktop_statistics import statistics
                        result=statistics(library)
                    elif operation == 'desktop_inventory':
                        from tracker_desktop_inventory import DesktopInventory
                        result=DesktopInventory(library).execute(*args,fleet=self.fleet.snapshot(),**kwargs)
                    elif operation in ('desktop_spoolman_status','desktop_spoolman_compare','desktop_spoolman_change','desktop_spoolman_configure'):
                        import tracker_desktop_spoolman as sm
                        if operation=='desktop_spoolman_status':result=sm.status(library,self.fleet.snapshot())
                        elif operation=='desktop_spoolman_compare':result=sm.comparison(library)
                        elif operation=='desktop_spoolman_configure':result=sm.configure(library,*args,**kwargs)
                        else:result=sm.change(library,*args,fleet=self.fleet.snapshot(),**kwargs)
                    elif operation in ('export_preview','export_save'):
                        result=getattr(library,operation)(*args,fleet=fleet.snapshot(),**kwargs)
                    elif operation == 'history_decide':
                        result = history_review.decide(*args, fleet=self.fleet.snapshot(), **kwargs)
                    elif operation == 'reconcile_preview':
                        result = reconciliation.preview(*args, **kwargs)
                    elif operation == 'reconcile_apply':
                        result = reconciliation.apply(*args, fleet=self.fleet.snapshot(), **kwargs)
                    elif operation in ('delivery_list','delivery_audit','delivery_decide','delivery_claim','delivery_finish'):
                        result=getattr(delivery,operation.removeprefix('delivery_'))(*args,**kwargs)
                    elif operation in ('settings','save_settings','cache_catalog','catalog_refresh_context','remote_catalog','compare_name','rename_from_remote','library_snapshot','update_spool'):
                        result = getattr(library, 'snapshot' if operation=='library_snapshot' else operation)(*args, **kwargs)
                    elif operation in ('create_spool','detach_spool'):
                        result = getattr(library, 'create' if operation=='create_spool' else 'detach')(*args, fleet=fleet.snapshot(), **kwargs)
                    elif operation == 'register': result = catalog.register(*args, **kwargs)
                    elif operation == 'inventory_snapshot': result = catalog.inventory_snapshot(*args, fleet=fleet.snapshot(), **kwargs)
                    elif operation == 'register_manual': result = catalog.register_manual(*args, **kwargs)
                    elif operation == 'assign_manual': result = service.accounting.assign_manual(*args, fleet=fleet.snapshot(), **kwargs)
                    elif operation == 'transfer_manual': result = service.accounting.transfer_manual(*args, fleet=fleet.snapshot(), **kwargs)
                    elif operation == 'resolve_interrupted': result = service.accounting.resolve_interrupted(*args,fleet=fleet.snapshot(),**kwargs)
                    elif operation == 'release_manual': result = service.accounting.release_manual(*args, **kwargs)
                    elif operation == 'backup_package':
                        from tracker_uid_backup import export
                        result=export(catalog.db)
                    elif operation == 'validate_backup':
                        from tracker_uid_backup import validate
                        result=validate(kwargs['package'],catalog.db)
                    elif operation == 'restore_backup':
                        from tracker_uid_backup import restore
                        result=restore(kwargs['package'],catalog.db,kwargs['expected_revision'])
                        service=TrackerUidService(fleet,catalog)
                        lifecycle=MotionLifecycle(UidMotionAdapter(service))
                        library=Library(service.accounting)
                        delivery=Delivery(service.accounting)
                        tags=Tags(service.accounting)
                        rfid=RfidRegistry(library, delivery)
                        reconciliation=Reconciliation(lifecycle.recovery, service.accounting)
                        history_review=HistoryReview(service.accounting)
                        guard=Guard(library)
                        discovery=Discovery(library, enabled=bool(getattr(self.fleet,'rfid_auto_sync',False)))
                    elif operation == 'export_backup':
                        import sqlite3, tempfile, base64
                        from pathlib import Path
                        with tempfile.TemporaryDirectory(prefix='uid-backup-') as folder:
                            target=Path(folder)/'tracker.sqlite'
                            backup=sqlite3.connect(target)
                            try: catalog.db.backup(backup)
                            finally: backup.close()
                            result={'filename':'tracker-2.0-backup.sqlite','base64':base64.b64encode(target.read_bytes()).decode()}
                    elif operation == 'active_spools': result = [r[0] for r in catalog.db.execute("SELECT t.spool_id FROM uid_job_tools t JOIN uid_jobs j USING(job_key) WHERE j.state='active'")]
                    elif operation == 'inspect':
                        result = {'thread_id': threading.get_ident(),
                                  'spools': [dict(r) for r in catalog.db.execute('SELECT * FROM uid_spools')],
                                  'manual_assignments': [dict(r) for r in catalog.db.execute('SELECT * FROM manual_assignments')],
                                  'jobs': [dict(r, history_status=__import__('json').loads(r['terminal_history'])['status'] if r['terminal_history'] else None, resolution_version=service.accounting.resolution_version(r),unlock=service.accounting.unlock_state(r['job_key']),spool_ids=[t[0] for t in catalog.db.execute('SELECT spool_id FROM uid_job_tools WHERE job_key=?',(r['job_key'],))]) for r in catalog.db.execute('SELECT j.*,c.filename,c.history AS terminal_history FROM uid_jobs j LEFT JOIN uid_motion_captures c ON c.key=j.job_key')],
                                  'replacement_events': [dict(r) for r in catalog.db.execute('SELECT * FROM uid_replacement_events ORDER BY job_key,ordinal')],
                                  'recovery_plans': [dict(history_key=r['history_key'],quarantined=bool(r['quarantined']),auto_replenish=__import__('json').loads(r['profile']).get('auto_replenish')) for r in catalog.db.execute('SELECT * FROM uid_recovery_profiles')],
                                  'recovery_receipts': [dict(r) for r in catalog.db.execute('SELECT * FROM uid_recovery_receipts')],
                                  'history_decisions': [dict(r) for r in catalog.db.execute('SELECT * FROM uid_history_decisions')],
                                  'resolutions': [dict(r) for r in catalog.db.execute('SELECT * FROM uid_manual_resolutions')],
                                  'debits': [dict(r) for r in catalog.db.execute('SELECT * FROM uid_debits')],
                                  'reviews': [dict(r) for r in catalog.db.execute('SELECT * FROM uid_motion_review')]}
                    elif operation == 'refresh': result = service.refresh()
                    elif operation in ('start', 'attach_active', 'history_timeout', 'terminal', 'history', 'disconnected', 'recovery_profile', 'recovery_preview', 'recovery_terminal', 'replacement_observe', 'phase'):
                        result = getattr(lifecycle, operation)(*args, **kwargs)
                    else: raise ValueError('Unknown accounting operation')
                    if not future.cancelled(): future.set_result(result)
                except Exception as exc:
                    if not future.cancelled(): future.set_exception(exc)
                finally:
                    self.queue.task_done()
        except BaseException as exc:
            if not self.ready.done(): self.ready.set_exception(exc)
            # Unexpected owner failure must not leave producers waiting forever.
            with self.lock:
                self.closed = True
            while not self.queue.empty():
                item = self.queue.get_nowait()
                if item is not None and not item[3].done(): item[3].set_exception(exc)
                self.queue.task_done()
        finally:
            if catalog is not None: catalog.close()

    def close(self):
        with self.lock:
            enqueue_stop = not self.closed
            self.closed = True
        if enqueue_stop:
            while self.thread.is_alive():
                try:
                    self.queue.put(None, timeout=.05)
                    break
                except Full:
                    continue
        self.thread.join()


class QueuedLifecycle:
    """Recorder-facing facade; never exposes a connection or lifecycle object."""
    def __init__(self, owner): self.owner = owner
    def start(self, printer_id, **kwargs): return self.owner.call('start', printer_id, **kwargs)
    def attach_active(self, *args): return self.owner.call('attach_active', *args)
    def terminal(self, printer_id, evidence): return self.owner.call('terminal', printer_id, evidence)
    def phase(self, *args): return self.owner.call('phase', *args)
    def live_usage(self, *args): return self.owner.call('live_usage', *args)
    def disconnected(self, printer_id, reason='Motion disconnected'):
        return self.owner.call('disconnected', printer_id, reason)


class PrinterWorkers:
    """Independent motion + history workers for one persistent printer ID.

    recorder_factory(proxy, printer_id) must construct a recorder with legacy
    debit disabled. socket_factory returns a bounded-timeout motion socket;
    history_reader is a read-only history() callable with bounded I/O. Neither
    worker invokes the old polling/accounting pipeline.
    """
    def __init__(self, owner, printer_id, recorder_factory, socket_factory, history_reader,
                 config, *, poll_interval=3, reconnect_interval=1, status_reader=None):
        self.owner, self.printer_id = owner, printer_id
        self.proxy = QueuedLifecycle(owner)
        self.recorder_factory, self.socket_factory = recorder_factory, socket_factory
        self.history_reader, self.config = history_reader, copy.deepcopy(config)
        self.poll_interval, self.reconnect_interval = poll_interval, reconnect_interval
        self.status_reader = status_reader
        self.stop_event = threading.Event()
        self.errors = Queue()
        self.socket_lock = threading.Lock()
        self.socket = None
        self.recorder = None
        self.motion_state = "connecting"
        self.threads = [threading.Thread(target=self._motion, name=f'motion-{printer_id}'),
                        threading.Thread(target=self._history, name=f'history-{printer_id}')]
        if status_reader is not None:
            self.threads.append(threading.Thread(target=self._status, name=f'status-{printer_id}'))

    def start(self):
        for thread in self.threads: thread.start()

    def _gap(self, error, *, history_timeout=False):
        self.errors.put(str(error))
        if str(error)!=getattr(self,'_last_logged_gap',None):
            import logging
            logging.getLogger('tracker20').warning('Observation gap printer=%s reason=%s',self.printer_id,str(error))
            self._last_logged_gap=str(error)
        if history_timeout:
            self.owner.call('history_timeout', self.printer_id, str(error))
        else:
            self.proxy.disconnected(self.printer_id, str(error))

    def motion_subscribed(self):
        self.motion_state = "subscribed"

    def _motion(self):
        try:
            self.recorder = self.recorder_factory(self.proxy, self.printer_id)
            while not self.stop_event.is_set():
                sock = None
                try:
                    sock = self.socket_factory()
                    with self.socket_lock:
                        self.socket = sock
                    if self.stop_event.is_set(): break
                    self.recorder._capture(sock, self.config)
                except Exception as exc:
                    from tracker_uid_collectors import MotionWebInterface
                    self.motion_state = 'web_interface' if isinstance(exc, MotionWebInterface) else 'unavailable'
                    if not self.stop_event.is_set():
                        self._gap(exc)
                finally:
                    if self.motion_state == 'subscribed':
                        self.motion_state = 'unavailable'
                    if sock is not None: sock.close()
                    with self.socket_lock: self.socket = None
                self.stop_event.wait(self.reconnect_interval)
        except Exception as exc:
            self.motion_state = 'unavailable'
            self._gap(exc)
        finally:
            if self.recorder is not None: self.recorder.stop()
            self.proxy.disconnected(self.printer_id, 'Motion worker stopped')

    def _history(self):
        while not self.stop_event.is_set():
            try:
                jobs = self.history_reader()
                self.owner.call('history', self.printer_id, jobs)
            except Exception as exc:
                from tracker_uid_collectors import ProfileReadError
                if isinstance(exc, ProfileReadError):
                    # Retrying a file scan does not invalidate spool continuity
                    # observed by the separate socket worker.
                    self.errors.put(str(exc))
                    if str(exc)!=getattr(self,'_last_profile_error',None):
                        import logging
                        logging.getLogger('tracker20').warning('G-code acquisition printer=%s reason=%s',self.printer_id,str(exc))
                        self._last_profile_error=str(exc)
                else:
                    self._gap(exc, history_timeout=history_read_timeout(exc))
            self.stop_event.wait(self.poll_interval)

    def _status(self):
        # Display telemetry is independent of UID/motion/history eligibility.
        # A failed accounting capture must not hide a successful print-state read.
        while not self.stop_event.is_set():
            try:
                status = self.status_reader()
                if not self.stop_event.is_set():
                    self.owner.call('monitor_status', self.printer_id, status)
            except Exception:
                if not self.stop_event.is_set():
                    self.owner.call('monitor_error', self.printer_id)
            self.stop_event.wait(self.poll_interval)

    def stop(self, timeout=15):
        self.stop_event.set()
        if self.recorder is not None: self.recorder.stop_event.set()
        with self.socket_lock:
            if self.socket is not None: self.socket.close()
        for thread in self.threads:
            if thread.ident is not None:
                thread.join(timeout)
                if thread.is_alive(): raise TimeoutError(f'Worker did not stop: {thread.name}')


class ModelInventoryStore:
    """Read-only collector view of the 2.0 inventory, through the owner queue.

    Only diagnostic log directory and explicit bench connection config are local.
    Material profiles may be attached by the independent history/profile reader.
    """
    def __init__(self, owner, printer_id, directory, config):
        from pathlib import Path
        self.owner, self.printer_id = owner, printer_id
        self.directory = Path(directory)
        self.config = copy.deepcopy(config)

    def read(self):
        result=self.owner.call('inventory_snapshot',self.printer_id)
        result['printer']=copy.deepcopy(self.config)
        return result

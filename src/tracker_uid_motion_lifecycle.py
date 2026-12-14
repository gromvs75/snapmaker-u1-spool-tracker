"""Single controlling-thread bridge for recorder callbacks and history batches.

Reserves UID bindings immediately under a capture identity; history is an alias,
never a reason to consult current slots. No network or legacy debit operations.
"""
import json
import math
import time
import uuid
from print_statistics import same_klipper_start
from tool_mapping import physical_weights, validate_mapping
from tracker_uid_accounting import job_key, mg
from tracker_uid_recovery import Recovery, STOPPED, TERMINAL


class MotionLifecycle:
    def __init__(self, adapter):
        self.adapter = adapter
        self.db = adapter.db
        self.session = uuid.uuid4().hex
        self.forecast_observations = {}
        self.live_estimates = {}
        self.rfid_display_estimates = {}
        self.pending_cancellations = {}
        self.recovery = Recovery(self.db)
        from tracker_uid_replacements import Replacements
        self.replacements = Replacements(self.db)
        from tracker_uid_print_state import PrintState
        self.print_state = PrintState(self.db)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS uid_motion_captures (
                key TEXT PRIMARY KEY, printer_id TEXT NOT NULL, source TEXT NOT NULL,
                observed REAL NOT NULL, filename TEXT NOT NULL, history_key TEXT UNIQUE,
                history TEXT, evidence TEXT, session TEXT NOT NULL,
                UNIQUE(printer_id,source));
            CREATE TABLE IF NOT EXISTS uid_history_capture_links (
                capture_key TEXT PRIMARY KEY, review_key TEXT NOT NULL UNIQUE,
                history_key TEXT NOT NULL, reason TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS uid_motion_live_usage (
                job_key TEXT PRIMARY KEY REFERENCES uid_motion_captures(key),
                totals_mg TEXT NOT NULL, sampled_at REAL NOT NULL);
        ''')
        # A new owner cannot certify uninterrupted motion from a previous owner.
        for row in self.db.execute("SELECT DISTINCT c.printer_id FROM uid_motion_captures c JOIN uid_jobs j ON j.job_key=c.key WHERE j.state='active'").fetchall():
            self.replacements.gap(row[0])
            adapter.observation_gap(row[0], 'Motion lifecycle restarted')

    def start(self, printer_id, *, filename, observed_at, capture_id, epoch, start, channels, printer_start_clock=None):
        if type(observed_at) not in (float, int) or not math.isfinite(observed_at) or observed_at <= 0 or not filename:
            raise ValueError('Invalid observed start')
        source = self.adapter.source(epoch, capture_id)
        previous = self.db.execute('''SELECT c.key FROM uid_motion_captures c JOIN uid_jobs j ON j.job_key=c.key
            WHERE c.printer_id=? AND j.state='active' AND c.observed<? AND c.source<>?
            AND c.history_key IS NOT NULL AND json_extract(c.history,'$.status')='cancelled' ''',
            (printer_id, observed_at, source)).fetchone()
        if previous and self._finish(previous['key'])['status'] == 'pending':
            # A different observed start ends settling for a cancellation
            # already confirmed by printer history. Keep its saved evidence.
            key = previous['key']
            result = self.adapter._review(key, 'New print started before cancellation evidence settled')
            self._hold_cancelled_for_review(key, result)
        history = dict(job_id='capture:' + source, start_time=observed_at, filename=filename, status='in_progress')
        result = self.adapter.observe_start(printer_id, history, observed=True, capture_id=capture_id,
                                            epoch=epoch, start=start, channels=channels,
                                            printer_start_clock=printer_start_clock)
        if result['status'] != 'started': return result
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO uid_motion_captures(key,printer_id,source,observed,filename,session) VALUES(?,?,?,?,?,?)',
                            (result['job_key'], printer_id, source, observed_at, filename, self.session))
        return result

    def attach_active(self, printer_id, profile, observed_at, epoch, capture_id):
        """A verified running print can use a completed-file estimate on prior manual placements."""
        started = float(profile['started_at'])
        jid = profile['history_job_id']
        key = job_key(printer_id, jid, str(started))
        accounting = self.adapter.service.accounting
        if accounting.job(key) or accounting.legacy_history(printer_id, jid, started):
            return None
        if self.db.execute('SELECT 1 FROM uid_motion_captures WHERE history_key=?', (key,)).fetchone():
            return None
        channels = sorted({str(profile['mapping'][i]) for i, w in enumerate(profile['logical_weights']) if w > 0})
        if not channels or profile['replenished'] != [0, 1, 2, 3]:
            return None
        fleet = self.adapter.service.fleet.snapshot()
        start = accounting.catalog.inventory_snapshot(printer_id, fleet)
        for ch in channels:
            row = self.db.execute("""SELECT a.spool_id FROM manual_assignments a
                JOIN manual_placement_times p USING(printer_id,channel,version)
                WHERE a.printer_id=? AND a.channel=? AND a.confirmed=1 AND a.token=? AND p.saved<=?""",
                (printer_id, ch, accounting.catalog.SAVED_PLACEMENT, started)).fetchone()
            if not row or start['slots'].get(str(int(ch)+1)) != row['spool_id']:
                return None
        history = dict(job_id=jid, start_time=started, filename=profile['filename'], status='in_progress')
        result = self.adapter.bind_active(printer_id, history, capture_id, epoch, start, channels)
        if result['status'] != 'started':
            return None
        with self.db:
            self.db.execute('INSERT INTO uid_motion_captures VALUES(?,?,?,?,?,?,?,NULL,?)',
                (key, printer_id, self.adapter.source(epoch,capture_id), observed_at, history['filename'],
                 key, json.dumps(history), self.session))
        self.recovery.remember(key, profile)
        return start

    def history_timeout(self, printer_id, reason):
        # Both observed starts and late attachments have an independent motion
        # stream. An HTTP timeout is not evidence that this stream disconnected.
        # Keep only captures already bound to a trusted active-job plan; terminal
        # accounting still verifies motion/feed continuity, placement and file.
        # Binding and the verified plan may still be arriving. A missing HTTP
        # response proves neither a socket gap nor a changed spool. Terminal
        # accounting still requires both identity and a verified plan.
        pass

    def recovery_profile(self, printer_id, history, profile):
        if history.get('status')!='in_progress':raise ValueError('Plan must be saved while job is active')
        if profile.get('filename')!=history['filename'] or profile.get('started_at')!=history['start_time']:
            raise ValueError('Profile/history mismatch')
        printer_start_clock = profile.get('printer_start_clock')
        self.history(printer_id, [history], printer_start_clock=printer_start_clock)
        hk=job_key(printer_id,history['job_id'],str(float(history['start_time'])))
        capture=self.db.execute('SELECT key,session FROM uid_motion_captures WHERE history_key=?',(hk,)).fetchone()
        if capture is None:return 'pending_observed_start'
        if capture['session']=='manual_history':return 'held_manual_history'
        return self.recovery.remember(hk,profile)

    def replacement_observe(self,printer_id,history,status):
        hk=job_key(printer_id,history['job_id'],str(float(history['start_time'])))
        stats = status.get('print_stats', {})
        previous = self.forecast_observations.get(printer_id)
        active = history['status'] == 'in_progress' and stats.get('state') in ('printing', 'paused')
        finishing = previous and previous[0] == hk and stats.get('state') == 'complete'
        resumable_error = (previous and previous[0] == hk
                           and history['status'] in ('in_progress', 'error')
                           and stats.get('state') == 'error'
                           and status.get('webhooks', {}).get('state') == 'ready')
        if (active or finishing or resumable_error) and stats.get('filename') == history['filename']:
            self.forecast_observations[printer_id] = (hk, time.monotonic(), history['filename'], status)
        elif stats.get('state') == 'error':
            # A critical terminal status or a different job must immediately
            # discard the previous forecast, even while its TTL is still fresh.
            self.forecast_observations.pop(printer_id, None)
        # A history-only draft has no observed print lifecycle. A late terminal
        # poll must not change its form revision while the user enters grams.
        row=self.db.execute("SELECT key FROM uid_motion_captures WHERE history_key=? AND session!='manual_history'",(hk,)).fetchone()
        if row:
            self.print_state.observe(row['key'],status)
            self.replacements.observe(row['key'],status,self.adapter.service.fleet.snapshot())

    def phase(self, printer_id, epoch, capture_id, status):
        source=self.adapter.source(epoch,capture_id)
        row=self.db.execute('SELECT key,filename FROM uid_motion_captures WHERE printer_id=? AND source=?',(printer_id,source)).fetchone()
        if row and status.get('print_stats',{}).get('filename')==row['filename']:
            self.print_state.observe(row['key'],status)
            self.replacements.observe(row['key'],status,self.adapter.service.fleet.snapshot())

    def live_usage(self, printer_id, epoch, capture_id, estimates, stock_uids=None):
        source = self.adapter.source(epoch, capture_id)
        display = self.rfid_display_estimates.get(printer_id)
        if display and display[1] == source:
            self.rfid_display_estimates.pop(printer_id, None)
        previous = self.live_estimates.get(printer_id)
        if estimates is None:
            if previous and previous[1] == source:
                self.live_estimates.pop(printer_id, None)
            return
        job = self.db.execute('''SELECT c.key FROM uid_motion_captures c JOIN uid_jobs j ON j.job_key=c.key
            WHERE c.printer_id=? AND c.source=? AND c.session=? AND j.state='active' AND j.mapping_valid=1''',
            (printer_id, source, self.session)).fetchone()
        if not job:
            return
        key = job['key']
        tools = {row[0] for row in self.db.execute('SELECT channel FROM uid_job_tools WHERE job_key=?', (key,))}
        invalidated = self.adapter.service.accounting.invalidated_channels(key)
        saved = self.db.execute('SELECT totals_mg FROM uid_motion_live_usage WHERE job_key=?', (key,)).fetchone()
        previous_channels = json.loads(saved['totals_mg']).keys() if saved else set()
        if not estimates.keys() <= tools:
            self.live_estimates.pop(printer_id, None)
            return
        if stock_uids:
            self.rfid_display_estimates[printer_id] = (
                key, source, {channel: (uid, mg(estimates[channel]))
                              for channel, uid in stock_uids.items() if channel in estimates})
        if invalidated & (estimates.keys() | previous_channels):
            self.live_estimates.pop(printer_id, None)
            return
        totals = json.dumps({channel: mg(grams) for channel, grams in estimates.items()}, sort_keys=True)
        with self.db:
            self.db.execute('''INSERT INTO uid_motion_live_usage VALUES(?,?,?)
                ON CONFLICT(job_key) DO UPDATE SET totals_mg=excluded.totals_mg,sampled_at=excluded.sampled_at
                WHERE excluded.totals_mg <> uid_motion_live_usage.totals_mg''',
                (key, totals, time.time()))
        self.live_estimates[printer_id] = (key, source)

    def live_spool_usage(self, spools, monitors, *, include_stale_rfid=False):
        """Read in-progress usage per reserved spool while the final ledger settles."""
        now = time.time()
        result = {}
        readings = self.db.execute('''SELECT j.job_key,j.printer_id,j.mapping_valid,c.filename,t.spool_id,t.channel,
                reading.value AS used_mg,
                MAX(0,s.remaining_mg-MAX(0,reading.value-t.used_mg)) AS remaining_mg,
                EXISTS(SELECT 1 FROM uid_motion_review r WHERE r.job_key=j.job_key) AS needs_review,
                EXISTS(SELECT 1 FROM uid_job_invalidated_channels i
                    WHERE i.job_key=j.job_key AND i.channel=t.channel) AS invalidated
            FROM uid_motion_live_usage sample JOIN uid_jobs j USING(job_key)
            JOIN uid_motion_captures c ON c.key=j.job_key JOIN uid_job_tools t ON t.job_key=j.job_key
            JOIN uid_spools s ON s.spool_id=t.spool_id
            JOIN json_each(sample.totals_mg) AS reading ON reading.key=t.channel
            WHERE j.state='active' AND reading.value>0''').fetchall()
        if not readings and not (include_stale_rfid and self.rfid_display_estimates):
            return result
        uncertain = {row[0] for row in self.db.execute(
            "SELECT spool_id FROM uid_remote_outbox WHERE state IN ('sending','uncertain')")}
        for job in readings:
            key, pid = job['job_key'], job['printer_id']
            sample = self.live_estimates.get(pid)
            live = sample is not None and sample[0] == key
            monitor = monitors.get(pid, {})
            phase = monitor.get('state')
            current = (monitor.get('connected') and monitor.get('filename') == job['filename']
                       and 0 <= now - monitor.get('checked_at', 0) < 5)
            if current and job['mapping_valid'] and not job['needs_review'] and phase in ('complete', 'cancelled'):
                state = 'settling'
            elif current and job['mapping_valid'] and phase == 'paused':
                state = 'paused'
            elif current and job['mapping_valid'] and live and phase == 'printing':
                state = 'live'
            else:
                state = 'last'
            sid = job['spool_id']
            if sid in spools:
                result[sid] = dict(printer_id=pid, tool='T'+job['channel'], used_g=job['used_mg']/1000,
                    remaining_g=None if sid in uncertain else job['remaining_mg']/1000,
                    state='last' if job['invalidated'] else state)
        if include_stale_rfid and self.rfid_display_estimates:
            self._show_stock_uid_estimates(result, spools, monitors, uncertain, now)
        return result

    def _show_stock_uid_estimates(self, result, spools, monitors, uncertain, now):
        # Stock tag continuity can support an on-screen estimate while the
        # module's reading is stale. It cannot change saved samples or planned usage.
        fleet = self.adapter.service.fleet.snapshot()
        for pid, (key, _, estimates) in self.rfid_display_estimates.items():
            monitor = monitors.get(pid, {})
            snapshot = fleet.get(pid, {})
            if (not monitor.get('connected') or monitor.get('state') != 'printing'
                    or not 0 <= now - monitor.get('checked_at', 0) < 5
                    or snapshot.get('state') != 'ready'):
                continue
            channels = snapshot.get('channels', {})
            stale = {channel for channel in estimates if channels.get(channel, {}).get('state') == 'stale'}
            if not stale:
                continue
            rows = self.db.execute("""SELECT t.channel,t.uid,t.spool_id,t.used_mg,s.remaining_mg
                FROM uid_jobs j JOIN uid_motion_captures c ON c.key=j.job_key
                JOIN uid_job_tools t USING(job_key) JOIN uid_spools s ON s.spool_id=t.spool_id
                JOIN uid_locations l ON l.printer_id=j.printer_id AND l.channel=t.channel AND l.uid=t.uid
                WHERE j.job_key=? AND j.state='active' AND j.mapping_valid=1 AND c.filename=?
                  AND s.uid=t.uid AND NOT EXISTS (
                    SELECT 1 FROM uid_locations other WHERE other.uid=t.uid
                        AND (other.printer_id<>l.printer_id OR other.channel<>l.channel))""",
                (key, monitor.get('filename'))).fetchall()
            for row in rows:
                channel, sid = row['channel'], row['spool_id']
                measurement = estimates.get(channel)
                if channel not in stale or sid not in spools or sid in uncertain:
                    continue
                uid, used = measurement
                if uid != row['uid'] or used <= 0:
                    continue
                remaining = max(0, row['remaining_mg'] - max(0, used - row['used_mg']))
                result[sid] = dict(printer_id=pid, tool='T'+channel, used_g=used/1000,
                                   remaining_g=remaining/1000, state='live')

    def pending_print_usage(self, printer_id, monitor, heads):
        """Estimated usage still to be booked by spool, or None if uncertain."""
        spools = {head['channel']: head['spool']['spool_id'] for head in heads if head['spool']}
        plan = self.print_usage_plan(printer_id, monitor, spools)
        if plan is None:
            return None
        pending = {}
        for row in plan.values():
            sid = row['spool_id']
            pending[sid] = pending.get(sid, 0) + row['pending_mg']
        return pending

    def print_usage_plan(self, printer_id, monitor, spools):
        """Verified G-code usage for the current spool on each physical head."""
        observation = self.forecast_observations.get(printer_id)
        state = monitor.get('state')
        active = state in ('printing', 'paused', 'error')
        # A terminal poll can arrive before the final debit. Hold the plan
        # through that boundary until the accounting row changes atomically.
        terminal = state in ('complete', 'cancelled', 'error')
        if not observation:
            return None if active else {}
        history_key, checked_at, filename, status = observation
        job = self.db.execute("""SELECT c.source,j.job_key,j.state,j.mapping_valid,p.profile,p.quarantined
            FROM uid_motion_captures c JOIN uid_jobs j ON j.job_key=c.key
            LEFT JOIN uid_recovery_profiles p USING(history_key)
            WHERE c.printer_id=? AND c.history_key=?""", (printer_id, history_key)).fetchone()
        if not monitor.get('connected') or not 0 <= time.time() - monitor['checked_at'] < 5:
            return None if job is None or job['state'] == 'active' else {}
        if not (active or terminal) or monitor.get('filename') != filename:
            return None if active else {}
        if job and job['state'] != 'active':
            return {}
        if state == 'error':
            phase = self.print_state.get(job['job_key']) if job else {}
            if (status.get('webhooks', {}).get('state') != 'ready'
                    or phase.get('phase') in ('cancelled', 'complete')
                    or phase.get('status', {}).get('webhooks', {}).get('state') in ('shutdown', 'error')):
                return None
        events=self.replacements.events(job['job_key']) if job else []
        if (job is None or (not job['mapping_valid'] and not events) or job['quarantined'] != 0
                or time.monotonic() - checked_at >= 5 or state == 'cancelled'):
            return None
        try:
            plan = json.loads(job['profile'])
            task = status['print_task_config']
            mapping = validate_mapping(task['extruder_map_table'])
            if (status['print_stats']['filename'] != filename or plan['filename'] != filename
                    or plan['mapping'] != mapping or plan['replenished'] != [0, 1, 2, 3]
                    or task.get('auto_replenish_filament') != plan.get('auto_replenish')
                    or validate_mapping(task['extruders_replenished']) != [0, 1, 2, 3]):
                return None
            planned = physical_weights(plan['logical_weights'], mapping)
            if events:
                from tracker_uid_recovery import mass
                used=[i for i,w in enumerate(plan['logical_weights']) if w>0]
                if len(used)!=1 or any(not e['proven'] for e in events):return None
                channel=str(mapping[used[0]]);last=events[-1]
                journal=self.db.execute('SELECT payload FROM uid_replacement_state WHERE job_key=?',(job['job_key'],)).fetchone()
                journal=json.loads(journal[0]) if journal else {}
                if journal.get('gap') or journal.get('blocked') or spools.get(channel)!=last['new_spool_id']:return None
                remaining=max(0,mg(plan['logical_weights'][used[0]])-mass(last['counter_mm'],plan['parameters'][used[0]]))
                return {channel:dict(spool_id=last['new_spool_id'],planned_g=remaining/1000,pending_mg=remaining)}
        except (ValueError, KeyError, TypeError):
            return None
        tools = {row['channel']: row for row in self.db.execute(
            'SELECT channel,spool_id,used_mg FROM uid_job_tools WHERE job_key=?', (job['job_key'],))}
        invalidated = self.adapter.service.accounting.invalidated_channels(job['job_key'])
        rows = {}
        for channel, grams in enumerate(planned):
            if grams <= 0:
                continue
            channel = str(channel)
            tool = tools.get(channel)
            if channel in invalidated or tool is None or spools.get(channel) != tool['spool_id']:
                return None
            rows[channel] = dict(spool_id=tool['spool_id'], planned_g=grams,
                                 pending_mg=max(0, mg(grams) - tool['used_mg']))
        observation = self.live_estimates.get(printer_id)
        if active and observation and observation[0] == job['job_key']:
            sample = self.db.execute('SELECT totals_mg FROM uid_motion_live_usage WHERE job_key=?', (job['job_key'],)).fetchone()
            estimates = json.loads(sample['totals_mg']) if sample else {}
            if estimates.keys() <= rows.keys() and all(tools[ch]['used_mg'] == 0 for ch in rows):
                for channel, row in rows.items():
                    row['live_g'] = estimates.get(channel, 0) / 1000
        return rows or None

    def recovery_terminal(self, printer_id, history, status, digest):
        self.history(printer_id,[history])
        hk=job_key(printer_id,history['job_id'],str(float(history['start_time'])))
        row=self.db.execute('SELECT key,session FROM uid_motion_captures WHERE history_key=?',(hk,)).fetchone()
        if row is None:return {'status':'review','reason':'No observed start'}
        # Explicit manual review owns this history-only job. Background recovery
        # must not append a synthetic failure and invalidate an open form.
        if row['session']=='manual_history':
            return {'status':'held_manual_history'}
        if history['status'] == 'cancelled':
            outcome = self._finish(row['key'])
            if outcome['status'] != 'review':
                return outcome
            try:
                return self.recovery.calculate_cancelled(row['key'], status, digest,
                    self.adapter.service.accounting, self.adapter.service.fleet.snapshot())
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                return {'status': 'review', 'reason': str(exc)}
        try:
            return self.recovery.calculate(row['key'],status,digest,self.adapter.service.accounting,self.adapter.service.fleet.snapshot())
        except (ValueError,KeyError,TypeError,IndexError) as exc:
            return self.adapter._review(row['key'],'Recovery: '+str(exc))

    def recovery_preview(self, key, layer=None):
        return self.recovery.preview(key,layer)

    def disconnected(self, printer_id, reason='Motion connection lost'):
        self.live_estimates.pop(printer_id, None)
        self.rfid_display_estimates.pop(printer_id, None)
        self.replacements.gap(printer_id)
        self.adapter.observation_gap(printer_id, reason)
        for row in self.db.execute('''SELECT c.key,c.history FROM uid_motion_captures c
            JOIN uid_jobs j ON j.job_key=c.key WHERE c.printer_id=? AND j.state='active'
            AND c.history IS NOT NULL''', (printer_id,)).fetchall():
            if json.loads(row['history'])['status'] in STOPPED:
                self._finish(row['key'])

    def terminal(self, printer_id, evidence):
        source = self.adapter.source(evidence['epoch'], evidence['capture_id'])
        row = self.db.execute('SELECT * FROM uid_motion_captures WHERE printer_id=? AND source=?', (printer_id, source)).fetchone()
        if row is None: return self.adapter._review(source, 'Terminal capture without observed start')
        payload = json.dumps(evidence, sort_keys=True, allow_nan=False)
        if row['evidence'] and row['evidence'] != payload:
            return self.adapter._review(row['key'], 'Terminal capture evidence changed')
        with self.db:
            self.db.execute('UPDATE uid_motion_captures SET evidence=? WHERE key=?', (payload, row['key']))
        return self._finish(row['key'])

    def history(self, printer_id, jobs, *, bind_only=False, printer_start_clock=None):
        """Process a complete polling batch; ambiguous matches never pick a winner.

        A verified live observation pairs the immutable history ID with the
        same Klipper print start. Captures without Klipper timing keep the
        legacy 30-second fallback. Both directions must be unambiguous.
        """
        unique = {}
        imported = []
        for job in jobs:
            t = job.get('start_time')
            if type(t) not in (int, float) or not math.isfinite(t) or t <= 0:
                continue
            if job.get('status') not in TERMINAL | {'in_progress'}: continue
            legacy = self.adapter.service.accounting.legacy_history(printer_id, job['job_id'], t)
            if legacy:
                imported.append({'status': 'legacy_duplicate' if legacy['status']=='committed' else 'review', 'reason': 'Imported history is fenced', 'legacy_key': legacy['legacy_key']})
                continue
            key = job_key(printer_id, job['job_id'], str(float(t)))
            if key in unique and unique[key] != job:
                return [self.adapter._review(key, 'Conflicting history records')]
            unique[key] = job
        # Imported receipts already have a fenced 1.x identity. They cannot
        # be a start observation for a subsequent print with the same name.
        captures = self.db.execute("""SELECT c.*, j.state AS job_state, j.mapping_valid,
            json_extract(s.context, '$.printer_start_clock') AS printer_start_clock
            FROM uid_motion_captures c JOIN uid_jobs j ON j.job_key=c.key
            LEFT JOIN uid_motion_starts s ON s.job_key=c.key
            WHERE c.printer_id=? AND c.session NOT IN ('legacy','manual_history')""",
                                   (printer_id,)).fetchall()
        # A previously established history identity is immutable. It must not
        # compete with a new print of the same file inside the 30-second window.
        bound = {r['history_key'] for r in captures if r['history_key']}
        def matches(row, key, job):
            if job['filename'] != row['filename']:
                return False
            if row['history_key']:
                return key == row['history_key']
            if key in bound:
                return False
            if row['printer_start_clock'] is None:
                return abs(job['start_time'] - row['observed']) <= 30
            return (len(unique) == 1 and job['status'] == 'in_progress'
                    and row['session'] == self.session and row['job_state'] == 'active' and row['mapping_valid']
                    and same_klipper_start(row['printer_start_clock'], printer_start_clock))

        candidates = {row['key']: [key for key, job in unique.items() if matches(row, key, job)] for row in captures}
        results = imported
        for row in captures:
            if bind_only and row['history_key']:
                continue
            keys = candidates[row['key']]
            if not keys: continue
            if len(keys) != 1 or sum(keys[0] in ks for ks in candidates.values()) != 1:
                with self.db:
                    self.db.execute('UPDATE uid_jobs SET mapping_valid=0 WHERE job_key=?', (row['key'],))
                results.append(self.adapter._review(row['key'], 'Ambiguous history/start match'))
                continue
            hk = keys[0]
            manual = self.db.execute("SELECT key FROM uid_motion_captures WHERE history_key=? AND session='manual_history'",(hk,)).fetchone()
            if manual:
                # Older collectors withheld history when a file fetch failed.
                # Keep the user's manual draft as the sole accounting owner;
                # retain the orphan and its starting inventory as audit evidence.
                # Never consolidate an ambiguous match or any automatic debit.
                terminal = unique[hk]['status'] in ('completed','cancelled','klippy_shutdown','klippy_disconnect','interrupted')
                debited = self.db.execute('SELECT 1 FROM uid_debits WHERE job_key IN (?,?) LIMIT 1',
                                          (row['key'],manual['key'])).fetchone()
                if terminal and not debited and not row['history_key']:
                    with self.db:
                        self.db.execute('INSERT OR IGNORE INTO uid_history_capture_links VALUES(?,?,?,?)',
                            (row['key'],manual['key'],hk,'Unique observed start linked to existing manual history draft'))
                        self.db.execute("UPDATE uid_jobs SET state='resolved',mapping_valid=0 WHERE job_key=?",(row['key'],))
                else:
                    with self.db:self.db.execute('UPDATE uid_jobs SET mapping_valid=0 WHERE job_key=?',(row['key'],))
                results.append(self.adapter._review(row['key'],'History already reserved for explicit manual accounting'))
                continue
            if row['history_key'] and row['history_key'] != hk:
                results.append(self.adapter._review(row['key'], 'History identity changed'))
                continue
            job = unique[hk]
            old = json.loads(row['history']) if row['history'] else None
            if old and old['status'] in TERMINAL and old['status'] != job['status']:
                # Polling a stale active row must not regress a terminal receipt.
                if job['status'] == 'in_progress': continue
                # U1 can report an error (e.g. tangled filament), then resume
                # this exact history identity and eventually finish or cancel.
                # Keep the original capture/placement; all continuity checks
                # still apply. Other terminal changes remain conflicts.
                if not (old['status']=='error' and job['status'] in STOPPED | {'completed'}):
                    results.append(self.adapter._review(row['key'], 'Terminal history changed'))
                    continue
            with self.db:
                context = json.loads(self.db.execute('SELECT context FROM uid_motion_starts WHERE job_key=?', (row['key'],)).fetchone()[0])
                context['start_time'] = job['start_time']
                self.db.execute('UPDATE uid_motion_starts SET context=? WHERE job_key=?', (json.dumps(context, sort_keys=True), row['key']))
                self.db.execute('UPDATE uid_motion_captures SET history_key=?,history=? WHERE key=?', (hk, json.dumps(job, sort_keys=True), row['key']))
            results.append({'status':'bound'} if bind_only else self._finish(row['key']))
        return results

    def _finish(self, key):
        if self.db.execute('SELECT 1 FROM uid_history_capture_links WHERE capture_key=?',(key,)).fetchone():
            return {'status':'held_manual_history'}
        if self.db.execute('SELECT 1 FROM uid_manual_resolutions WHERE job_key=?',(key,)).fetchone():
            return {'status':'resolved_without_debit'}
        row = self.db.execute('SELECT * FROM uid_motion_captures WHERE key=?', (key,)).fetchone()
        if not row['history']: return {'status': 'pending'}
        history = json.loads(row['history'])
        if history['status'] in ('in_progress', 'error'): return {'status': 'pending'}
        stopped = history['status'] in STOPPED
        if stopped:
            job = self.adapter.service.accounting.job(key)
            if job['state'] in ('completed', 'cancelled'):
                return {'status': 'duplicate', 'totals_mg': {tool['channel']: tool['used_mg'] for tool in job['tools']}}
            if history['status'] != 'cancelled':
                return self._finish_last_motion(row, job)
            if job['state'] == 'resolved':
                return {'status': 'resolved_without_debit'}
            if job['state'] == 'review':
                reason = self.db.execute('SELECT reason FROM uid_motion_review WHERE job_key=? ORDER BY id DESC LIMIT 1',
                                         (key,)).fetchone()
                return {'status': 'review', 'reason': reason['reason'] if reason else 'Cancelled print needs manual review'}
            if not row['evidence']:
                now = time.monotonic()
                first = self.pending_cancellations.setdefault(key, now)
                if row['session'] == self.session and job['mapping_valid'] and now - first < 35:
                    return {'status': 'pending'}
                self.pending_cancellations.pop(key, None)
                return self._hold_cancelled_for_review(key, self._finish_last_motion(row, job))
        if not row['evidence']: return {'status': 'pending'}
        self.pending_cancellations.pop(key, None)
        evidence = json.loads(row['evidence'])
        if evidence.get('terminal_state') != history['status']:
            result = self.adapter._review(key, 'Motion/history terminal states differ')
        elif self.replacements.events(key):
            try:
                result = self.recovery.finish_segments(key,evidence,self.adapter.service.accounting,self.adapter.service.fleet.snapshot())
            except (ValueError,KeyError,TypeError,IndexError) as exc:
                result = self.adapter._review(key,'Replacement: '+str(exc))
        elif row['key'] == row['history_key']:
            if history['status'] != 'completed':
                result = self.adapter._review(key, 'Partial observation cannot account a partial print')
            else:
                result = {'status': 'pending_calculated_completion'}
        else:
            result = self.adapter.finish(row['printer_id'], history, evidence, bound_key=key)
        if stopped and result['status'] == 'review':
            result = self._finish_last_motion(row, job, result)
            if history['status'] == 'cancelled':
                return self._hold_cancelled_for_review(key, result)
        return result

    def _hold_cancelled_for_review(self, key, result):
        if result['status'] == 'review':
            with self.db:
                self.db.execute("UPDATE uid_jobs SET state='review',mapping_valid=0 WHERE job_key=? AND state='active'", (key,))
            self.pending_cancellations.pop(key, None)
        return result

    def _finish_last_motion(self, row, job, fallback=None):
        key = row['key']
        accounting = self.adapter.service.accounting
        totals = accounting.last_motion_totals(key)
        if totals is None:
            return fallback or self.adapter._review(key, 'No saved motion sample for stopped print')
        try:
            status = accounting.apply(key, job['last_sequence'] + 1, totals, state='cancelled',
                                      source=row['source'], basis='last_motion_estimate')
        except ValueError as exc:
            return self.adapter._review(key, str(exc))
        return {'status': status, 'totals_mg': totals}

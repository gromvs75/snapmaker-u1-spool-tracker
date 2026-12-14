"""Recovery proposals and validated atomic calculated completion receipts.

Persist the verified active-job plan through the SQLite owner, before a gap.
Completion/status is supplied by Moonraker, never inferred from the slicer.
"""
import hashlib
import json
import math
import time

STOPPED = {'cancelled', 'klippy_shutdown', 'klippy_disconnect', 'interrupted'}
TERMINAL = STOPPED | {'completed', 'error'}


def mass(length,parameter):
    diameter=parameter['diameter_mm'];density=parameter['density_g_cm3']
    if any(type(v) not in (float,int) or not math.isfinite(v) or v<=0 for v in (diameter,density)):
        raise ValueError('Material parameters unavailable')
    return round(length*math.pi*(diameter/2)**2*density) # mm³ × g/cm³ = mg


class Recovery:
    def __init__(self,db):
        self.db=db
        db.execute('''CREATE TABLE IF NOT EXISTS uid_recovery_profiles (
          history_key TEXT PRIMARY KEY, profile TEXT NOT NULL, quarantined INTEGER NOT NULL DEFAULT 0)''')
        db.execute('CREATE TABLE IF NOT EXISTS uid_recovery_receipts (job_key TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        db.commit()

    def remember(self,history_key,profile):
        digest=profile.get('file_sha256')
        if not isinstance(digest,str) or len(digest)!=64 or any(c not in '0123456789abcdef' for c in digest):
            raise ValueError('Verified G-code hash required')
        # A live start observation can arrive after this file plan was saved.
        # It is evidence for the history join, independent of the G-code plan.
        plan = {key: value for key, value in profile.items() if key != 'printer_start_clock'}
        payload=json.dumps(plan,sort_keys=True,allow_nan=False)
        old=self.db.execute('SELECT profile,quarantined FROM uid_recovery_profiles WHERE history_key=?',(history_key,)).fetchone()
        if old:
            if old[0]!=payload:
                with self.db:self.db.execute('UPDATE uid_recovery_profiles SET quarantined=1 WHERE history_key=?',(history_key,))
                raise ValueError('Saved G-code plan changed')
            return 'quarantined' if old[1] else 'duplicate'
        with self.db:self.db.execute('INSERT INTO uid_recovery_profiles VALUES(?,?,0)',(history_key,payload))
        return 'saved'

    def _observed_totals(self,row,plan,bindings):
        """Read-only proposal from a settled capture, also after app restart."""
        try:
            e=json.loads(row['evidence'])
            ctx=json.loads(self.db.execute('SELECT context FROM uid_motion_starts WHERE job_key=?',(row['key'],)).fetchone()[0])
            if (e.get('complete') is not True or e.get('continuous') is not True
                    or e.get('terminal_state')!=json.loads(row['history'])['status']
                    or json.dumps([e['epoch'],e['capture_id']])!=ctx['source']
                    or e['start']!=ctx['start']
                    or any(e['profile'].get(k)!=plan.get(k) for k in ('filename','started_at','file_sha256','mapping'))):
                return None
            heads=e['heads'];total=e['comparison']['printer_total_mm']
            if (len(heads)!=4 or any(h['head']!=i or type(h['net_mm']) not in (int,float)
                    or not math.isfinite(h['net_mm']) or h['net_mm']<0 for i,h in enumerate(heads))
                    or e['comparison'].get('matches') is not True
                    or type(total) not in (int,float) or not math.isfinite(total) or total<=0
                    or abs(math.fsum(h['net_mm'] for h in heads)-total)>.102):
                return None
            from motion_allocation import provisional_allocation
            allocations=provisional_allocation(heads,e['start'],e['start'],plan)
            if any(a['spool_id']!=bindings.get(str(a['head'])) or a['estimated_g'] is None for a in allocations):
                return None
            totals={str(a['head']):round(a['estimated_g']*1000) for a in allocations}
            # A captured zero on an original head is known, not missing data.
            for channel in bindings:
                if heads[int(channel)]['net_mm']==0:totals[channel]=0
            return totals or None
        except (ValueError,KeyError,TypeError,IndexError):
            return None

    def preview(self,key,layer=None,*,manual=False,for_review=False):
        row=self.db.execute('SELECT * FROM uid_motion_captures WHERE key=?',(key,)).fetchone()
        if row is None or not row['history']:raise ValueError('No bound history')
        history=json.loads(row['history'])
        if history['status'] not in TERMINAL:raise ValueError('Terminal job required')
        job=self.db.execute('SELECT * FROM uid_jobs WHERE job_key=?',(key,)).fetchone()
        # Displaying a saved total remains useful after a partial debit or a
        # close-without-deduction. This does not authorize another debit.
        if not for_review and (job['state']!='active' or job['last_sequence']>=0):
            raise ValueError('Already accounted or resolved')
        saved=self.db.execute('SELECT * FROM uid_recovery_profiles WHERE history_key=?',(row['history_key'],)).fetchone()
        if saved is None or saved['quarantined']:raise ValueError('No trusted saved plan')
        profile=json.loads(saved['profile'])
        if profile['filename']!=history['filename'] or profile['started_at']!=history['start_time']:
            raise ValueError('Plan/history identity changed')
        mapping=profile['mapping'];weights=profile['logical_weights']
        if (len(mapping)!=4 or any(type(h) is not int or not 0<=h<=3 for h in mapping) or profile['replenished']!=[0,1,2,3]
                or len(weights)!=4 or any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in weights)):
            raise ValueError('Unsupported mapping or plan')
        used=[i for i,w in enumerate(weights) if w>0]
        if not used:raise ValueError('Empty plan')
        # Unused logical materials may share a head (e.g. [0,3,2,3]).
        # Multiple used materials on one head still need a distribution review.
        if len({mapping[i] for i in used})!=len(used):raise ValueError('Used materials share a head; distribution review required')
        bindings={t['channel']:t['spool_id'] for t in self.db.execute('SELECT * FROM uid_job_tools WHERE job_key=?',(key,))}
        if any(str(mapping[i]) not in bindings for i in used):raise ValueError('Missing original spool binding')
        reasons=[r[0] for r in self.db.execute('SELECT reason FROM uid_motion_review WHERE job_key=?',(key,))]
        if any(any(x in r for x in ('Ambiguous history/start match','History identity changed','Terminal history changed','Conflicting history records')) for r in reasons):
            raise ValueError('Conflicting history identity; reconciliation unavailable')
        if not manual and any('automatic' in r.lower() or 'mapping' in r.lower() or 'identity' in r.lower() for r in reasons):
            raise ValueError('Automatic transition or ambiguous identity remains blocked')
        events=[json.loads(r[0]) for r in self.db.execute('SELECT payload FROM uid_replacement_events WHERE job_key=? ORDER BY ordinal',(key,))]
        observed=None if events else self._observed_totals(row,profile,bindings)
        counter=history.get('filament_used');totals={};ranges=None
        if observed:
            totals=observed;basis='observed_motion_estimate'
        elif type(counter) in (int,float) and math.isfinite(counter) and counter>0 and len(used)==1:
            i=used[0];totals[str(mapping[i])]=mass(counter,profile['parameters'][i]);basis='printer_history_estimate'
        elif history['status']=='completed':
            totals={str(mapping[i]):round(weights[i]*1000) for i in used};basis='completed_slicer_estimate'
        elif layer is not None:
            if type(layer) is not int or layer<0:raise ValueError('Invalid layer')
            data=profile.get('layers',{}).get(str(layer))
            if data is None:raise ValueError('Layer estimate unavailable')
            ranges={str(mapping[i]):[mass(data['low_mm'][i],profile['parameters'][i]),mass(data['high_mm'][i],profile['parameters'][i])] for i in used}
            basis='layer_range_estimate'
        elif for_review and history['status'] in STOPPED and not events:
            sample = self.db.execute('SELECT totals_mg FROM uid_motion_live_usage WHERE job_key=?', (key,)).fetchone()
            totals = json.loads(sample['totals_mg']) if sample else {}
            if not set(totals) <= set(bindings) or not any(totals.values()):
                raise ValueError('No usable history counter or saved motion sample')
            basis = 'last_motion_estimate'
        else:raise ValueError('No usable history counter; layer estimate requires an explicit layer')
        by_spool={}
        if events:
            # Unknown boundaries do not erase the known overall counter. Keep
            # its total for manual distribution, without inventing spool shares.
            if len(used)!=1 or basis!='printer_history_estimate':by_spool=None
            else:
                logical=used[0];channel=str(mapping[logical]);sid=bindings[channel];boundary=0
                for event in events:
                    if (not event['proven'] or event['channel']!=channel or event['old_spool_id']!=sid
                            or not boundary<=event['counter_mm']<=counter or not event['new_spool_id']):
                        by_spool=None;break
                    by_spool[sid]=by_spool.get(sid,0)+mass(event['counter_mm'],profile['parameters'][logical])-mass(boundary,profile['parameters'][logical])
                    boundary=event['counter_mm'];sid=event['new_spool_id']
                if by_spool is not None:by_spool[sid]=by_spool.get(sid,0)+mass(counter,profile['parameters'][logical])-mass(boundary,profile['parameters'][logical])
        else:
            for channel,amount in totals.items():by_spool[bindings[channel]]=by_spool.get(bindings[channel],0)+amount
        revision=hashlib.sha256(json.dumps([dict(row),dict(job),dict(saved),layer,totals],sort_keys=True).encode()).hexdigest()
        return dict(job_key=key,history_status=history['status'],basis=basis,totals_mg=totals,ranges_mg=ranges,
                    totals_by_spool_mg=by_spool,
                    original_spools=bindings,revision=revision,requires_confirmation=True,authorizes_debit=False,
                    warning='Estimated usage only. Spool continuity and unobserved automatic changes require review.')

    def calculate_cancelled(self, key, status, digest, accounting, fleet):
        """Book the settled history counter when it identifies one original RFID spool."""
        from tracker_uid_accounting import mg
        job = accounting.job(key)
        if (job['state'] != 'review' or job['last_sequence'] != -1
                or accounting.last_motion_totals(key) is not None
                or self.db.execute('SELECT 1 FROM uid_history_decisions WHERE job_key=?', (key,)).fetchone()
                or self.db.execute('SELECT 1 FROM uid_manual_resolutions WHERE job_key=?', (key,)).fetchone()):
            raise ValueError('Cancellation already accounted or reviewed')
        capture = self.db.execute('SELECT * FROM uid_motion_captures WHERE key=?', (key,)).fetchone()
        history = json.loads(capture['history'])
        context = json.loads(self.db.execute('SELECT context FROM uid_motion_starts WHERE job_key=?', (key,)).fetchone()[0])
        stats = status['print_stats']
        if (history['status'] != 'cancelled' or stats.get('state') != 'cancelled'
                or stats.get('filename') != history['filename']
                or context.get('motion_start_observed') is not True or context.get('source') != job['source']
                or status.get('webhooks', {}).get('state') != 'ready'):
            raise ValueError('Current cancellation or original binding unavailable')
        proposal = self.preview(key, for_review=True)
        if (proposal['basis'] != 'printer_history_estimate'
                or proposal['totals_by_spool_mg'] is None or len(proposal['totals_mg']) != 1):
            raise ValueError('Cancellation counter does not resolve to one spool')
        plan = json.loads(self.db.execute('SELECT profile FROM uid_recovery_profiles WHERE history_key=?',
                                          (capture['history_key'],)).fetchone()[0])
        task = status['print_task_config']
        if (digest != plan['file_sha256'] or task.get('extruder_map_table') != plan['mapping']
                or task.get('extruders_replenished') != [0, 1, 2, 3]
                or type(plan.get('auto_replenish')) is not bool
                or task.get('auto_replenish_filament') is not plan['auto_replenish']
                or self.db.execute('SELECT 1 FROM uid_replacement_events WHERE job_key=?', (key,)).fetchone()):
            raise ValueError('File, mapping or replacement changed before cancellation')
        replacement = self.db.execute('SELECT payload FROM uid_replacement_state WHERE job_key=?', (key,)).fetchone()
        recorded = json.loads(replacement[0]) if replacement else {}
        counter = history['filament_used']
        latest_counter = stats.get('filament_used')
        if (recorded.get('blocked') or recorded.get('runout') or counter < recorded.get('counter', 0)
                or (latest_counter and (type(latest_counter) not in (int, float)
                                        or not math.isclose(latest_counter, counter, abs_tol=.102)))):
            raise ValueError('Cancellation counter or placement is uncertain')
        channel, amount = next(iter(proposal['totals_mg'].items()))
        i = int(channel)
        feeder = 'filament_feed left' if i < 2 else 'filament_feed right'
        for observed in (plan.get('feed_start', {}), status):
            feed = observed.get(feeder, {}).get('extruder' + channel, {})
            if feed.get('module_exist') is not True or feed.get('filament_detected') is not True:
                raise ValueError('Feeder at the start or cancellation is unconfirmed')
        evidence = json.loads(capture['evidence']) if capture['evidence'] else None
        if evidence and (evidence.get('counter_reset') or not evidence.get('mapping_consistent')
                         or evidence['feed']['insertions'][i] or not evidence['tags']['unchanged'][i]):
            raise ValueError('Motion capture contradicts spool continuity')
        tool = next(t for t in job['tools'] if t['channel'] == channel)
        snapshot = fleet.get(job['printer_id'], {})
        obs = snapshot.get('channels', {}).get(channel, {})
        uid, sid = tool['uid'], tool['spool_id']
        ended = history.get('end_time')
        age = obs.get('age_seconds')
        if (amount <= 0 or snapshot.get('state') != 'ready' or obs.get('state') != 'present'
                or type(ended) not in (int, float) or not math.isfinite(ended)
                or type(age) not in (int, float) or not math.isfinite(age) or age < 0
                or not history['start_time'] < ended <= time.time() + 2
                or time.time() - age < ended - 2
                or not uid or obs.get('uid') != uid or accounting.catalog.archived(sid)
                or sum(other.get('uid') == uid and other.get('state') == 'present'
                       for printer in fleet.values() for other in printer.get('channels', {}).values()) != 1):
            raise ValueError('Original RFID spool is not uniquely confirmed after cancellation')
        if self.db.execute("""SELECT 1 FROM uid_job_tools t JOIN uid_jobs j USING(job_key)
            WHERE t.spool_id=? AND j.state='active' AND j.job_key<>?""", (sid, key)).fetchone():
            raise ValueError('Original spool is reserved by another print')
        remaining, current_uid = self.db.execute(
            'SELECT remaining_mg,uid FROM uid_spools WHERE spool_id=?', (sid,)).fetchone()
        if current_uid != uid or remaining < amount or remaining != mg(context['start']['spools'][sid]['remaining_g']):
            raise ValueError('Original spool or its balance changed since the start')
        totals = {t['channel']: amount if t['channel'] == channel else 0 for t in job['tools']}
        receipt = json.dumps(dict(totals_mg=totals, estimate_source='printer_history_estimate',
                                  file_sha256=digest, history_key=capture['history_key']), sort_keys=True)

        def validate(current, tools):
            if current['state'] != 'review' or current['last_sequence'] != -1 or current['source'] != job['source']:
                raise ValueError('Cancellation changed before posting')
            self.db.execute('INSERT INTO uid_recovery_receipts VALUES(?,?)', (key, receipt))

        result = accounting.apply(key, 1, totals, state='cancelled', source=job['source'],
                                  basis='cancelled_history_estimate', recovery_validator=validate)
        return {'status': result, 'totals_mg': totals, 'estimate_source': 'printer_history_estimate'}

    def calculate(self,key,status,digest,accounting,fleet):
        """Completed-job estimate; source identities/amounts come from the start.

        Caller obtains fresh terminal status and re-verifies the file. A single
        proven exhausted-source transition can use saved Tracker remainder.
        """
        from tracker_uid_accounting import mg
        from tool_mapping import validate_mapping
        job=accounting.job(key)
        if job is None:raise ValueError('No original job')
        if job['state']=='completed':return {'status':'duplicate'}
        if job['state']!='active' or job['last_sequence']>=0:raise ValueError('Job already resolved or partially debited')
        capture=self.db.execute('SELECT * FROM uid_motion_captures WHERE key=?',(key,)).fetchone()
        snapshot = fleet.get(job['printer_id'], {})
        manual_channels = {r[0] for r in self.db.execute(
            'SELECT channel FROM uid_job_manual WHERE job_key=?', (key,))}
        invalidated = accounting.invalidated_channels(key)
        if job['mapping_valid'] and not invalidated and not (manual_channels and capture['evidence']):
            return {'status':'pending_motion'}
        history=json.loads(capture['history'])
        saved=self.db.execute('SELECT * FROM uid_recovery_profiles WHERE history_key=?',(capture['history_key'],)).fetchone()
        if saved is None or saved['quarantined']:raise ValueError('Saved plan unavailable or restored/quarantined')
        plan=json.loads(saved['profile']);ctx=json.loads(self.db.execute('SELECT context FROM uid_motion_starts WHERE job_key=?',(key,)).fetchone()[0])
        if (history['status']!='completed' or status['print_stats']['state']!='complete'
                or history['filename']!=plan['filename'] or status['print_stats']['filename']!=plan['filename']
                or history['start_time']!=plan['started_at'] or digest!=plan['file_sha256']):
            raise ValueError('Completion, history or file identity mismatch')
        reasons=[r[0] for r in self.db.execute('SELECT reason FROM uid_motion_review WHERE job_key=?',(key,))]
        forbidden=('Ambiguous history/start match','History identity changed','Terminal history changed','Conflicting history records','Tool mapping changed during capture','Automatic replacement mode changed')
        if any(any(reason in r for reason in forbidden) for r in reasons):raise ValueError('Conflicting job or replacement evidence')
        start_mode=plan.get('auto_replenish');task=status['print_task_config'];end_mode=task.get('auto_replenish_filament')
        if type(start_mode) is not bool or type(end_mode) is not bool or start_mode!=end_mode:
            raise ValueError('Automatic replacement mode unknown or changed')
        events=[json.loads(r[0]) for r in self.db.execute('SELECT payload FROM uid_replacement_events WHERE job_key=? ORDER BY ordinal',(key,))]
        if events:return self.manual_segments(key,plan,history,ctx,status,accounting,fleet,events,digest)
        initial=validate_mapping(plan['mapping']);final=validate_mapping(task['extruder_map_table'])
        repl=validate_mapping(task['extruders_replenished'])
        if plan['replenished']!=[0,1,2,3]:raise ValueError('Transition predates saved plan')
        weights=plan['logical_weights']
        if len(weights)!=4 or any(type(w) not in (int,float) or not math.isfinite(w) or w<0 for w in weights):raise ValueError('Invalid planned weights')
        tools={t['channel']:t for t in job['tools']};totals={ch:0 for ch in tools}
        used=[i for i,w in enumerate(weights) if w>0]
        changed=[h for h in range(4) if repl[h]!=h]
        if not used:raise ValueError('Empty print plan')
        if changed:
            if not start_mode:raise ValueError('Replacement evidence contradicts disabled automatic mode; verify manual transition')
            if len(changed)!=1 or len(used)!=1:raise ValueError('Multiple transitions or tools need distribution review')
            source=changed[0];target=repl[source];logical=used[0]
            if initial[logical]!=source or final[logical]!=target or any(final[i]!=initial[i] for i in range(4) if i!=logical):raise ValueError('Transition mapping inconsistent')
            def feed(snapshot,h):return snapshot.get('filament_feed left' if h<2 else 'filament_feed right',{}).get('extruder'+str(h),{})
            before=feed(plan.get('feed_start',{}),source);after=feed(status,source)
            if (before.get('filament_detected') is not True or after.get('filament_detected') is not False
                    or before.get('module_exist') is not True or after.get('module_exist') is not True
                    or before.get('disable_auto') is not False or after.get('disable_auto') is not False
                    or feed(status,target).get('filament_detected') is not True):raise ValueError('Source exhaustion or target feed is unproven')
            if str(source) not in tools or str(target) not in tools:raise ValueError('Replacement spool not bound at start')
            sid=tools[str(source)]['spool_id'];remaining=mg(ctx['start']['spools'][sid]['remaining_g']);total=mg(weights[logical])
            if remaining<=0 or total<=remaining:raise ValueError('Planned total contradicts exhausted spool remainder')
            totals[str(source)]=remaining;totals[str(target)]=total-remaining
            source_label='slicer_and_exhausted_remainder'
        else:
            if final!=initial:raise ValueError('Mapping changed without automatic transition')
            # A known manual/runout event cannot be silently treated as ordinary completion.
            for i in used:
                h=initial[i];channel=status.get('filament_feed left' if h<2 else 'filament_feed right',{}).get('extruder'+str(h),{})
                if channel.get('filament_detected') is not True:raise ValueError('Used channel is empty or unknown')
                if str(h) not in totals:raise ValueError('Missing original tool binding')
                totals[str(h)]+=mg(weights[i])
            source_label='completed_slicer_estimate'
            counter=history.get('filament_used')
            # A post-resume counter is only the last segment after a rewind.
            # An unannounced rewind can instead appear as a stream mismatch.
            # The full-file estimate still has to pass the existing completed
            # job, unchanged file, mapping and manual continuity checks below.
            captured=json.loads(capture['evidence']) if capture['evidence'] else {}
            if (captured.get('counter_reset') is True or
                    manual_channels and captured.get('comparison',{}).get('matches') is False):
                counter=None
            if len(used)==1 and type(counter) in (float,int) and math.isfinite(counter) and counter>0:
                i=used[0];totals[str(initial[i])]=mass(counter,plan['parameters'][i]);source_label='printer_history_estimate'
        used_channels = {ch for ch, total in totals.items() if total > 0}
        manual_used = used_channels & manual_channels
        if manual_used:
            if changed or not job['mapping_valid'] or manual_used & invalidated:
                raise ValueError('Manual spool continuity lost')
            self.verify_manual_capture(key, capture, snapshot, accounting, tools, totals, plan, ctx, manual_used)
        elif job['mapping_valid'] and not used_channels & invalidated:
            return {'status': 'pending_motion'}
        for ch,t in tools.items():
            if not totals[ch]:continue
            if ch not in manual_used:
                if snapshot.get('state') != 'ready':
                    raise ValueError('Fresh spool observations unavailable')
                obs=snapshot.get('channels',{}).get(ch,{})
                if not t['uid'] or obs.get('state')!='present' or obs.get('uid')!=t['uid']:
                    raise ValueError('Original spool identity is not confirmed; manual review required')
                if sum(o.get('uid')==t['uid'] and o.get('state')=='present' for printer in fleet.values() for o in printer.get('channels',{}).values())!=1:
                    raise ValueError('Original UID conflicts across printers')
            if self.db.execute("SELECT 1 FROM uid_job_tools t JOIN uid_jobs j USING(job_key) WHERE t.spool_id=? AND j.state='active' AND j.job_key<>?",(t['spool_id'],key)).fetchone():
                raise ValueError('Spool reserved by another print')
            sid=t['spool_id'];original=mg(ctx['start']['spools'][sid]['remaining_g'])
            actual=self.db.execute('SELECT remaining_mg FROM uid_spools WHERE spool_id=?',(sid,)).fetchone()[0]
            if actual!=original:raise ValueError('Spool balance changed since start')
        if self.db.execute('SELECT 1 FROM uid_manual_resolutions WHERE job_key=?',(key,)).fetchone():raise ValueError('Job manually resolved')
        receipt=json.dumps(dict(totals_mg=totals,estimate_source=source_label,auto_replenish=start_mode,file_sha256=digest,history_key=capture['history_key']),sort_keys=True)
        def validate(current,current_tools):
            if current['state']!='active' or current['last_sequence']!=-1 or current['source']!=job['source']:raise ValueError('Job changed')
            if {t['channel']:t['spool_id'] for t in current_tools}!={ch:t['spool_id'] for ch,t in tools.items()}:raise ValueError('Bindings changed')
            self.db.execute('INSERT INTO uid_recovery_receipts VALUES(?,?)',(key,receipt))
        result=accounting.apply(key,1,totals,state='completed',source=job['source'],basis='calculated_history',recovery_validator=validate)
        return dict(status=result,totals_mg=totals,estimate_source=source_label,auto_replenish=start_mode)

    def verify_manual_capture(self, key, capture, snapshot, accounting, tools, totals, plan, context, manual_used):
        from tracker_printer_capabilities import manual_available
        from tag_evidence import known_on_head
        evidence = json.loads(capture['evidence'])
        token = self.db.execute('SELECT token FROM uid_job_connections WHERE job_key=?', (key,)).fetchone()
        late_attachment = key == capture['history_key']
        observed = evidence.get('observed_from_attachment' if late_attachment else 'complete') is True
        if (not manual_available(snapshot) or not token or token[0] != accounting.catalog.connection_token(snapshot)
                or not observed
                or evidence.get('continuous') is not True
                or evidence.get('mapping_consistent') is not True or evidence.get('terminal_state') != 'completed'):
            raise ValueError('Incomplete manual placement observations')
        profile = evidence['profile']
        if (evidence['start'] != context['start'] or profile['filename'] != plan['filename']
                or profile['started_at'] != plan['started_at'] or profile['file_sha256'] != plan['file_sha256']):
            raise ValueError('Terminal capture does not match the original print')
        feed = evidence['feed']
        if feed['valid'] is not True:
            raise ValueError('Invalid feeder observations')
        if any(head['net_mm'] > .1 and not totals.get(str(head['head'])) for head in evidence['heads']):
            raise ValueError('Motion on a head outside the saved print plan')
        for ch in manual_used:
            if snapshot.get('channels', {}).get(ch, {}).get('state') not in ('absent', 'unknown', 'unreadable'):
                raise ValueError('Conflicting spool observation')
            i = int(ch)
            tags = evidence['tags']
            if known_on_head(tags, i) and not tags['unchanged'][i]:
                raise ValueError('Spool tag changed during the print')
            if not feed['covered'][i] or feed['runouts'][i] or feed['insertions'][i]:
                raise ValueError('Filament placement changed or was unobserved')
            placement = self.db.execute(
                'SELECT a.* FROM manual_assignments a JOIN uid_job_manual j ON j.assignment_version=a.version '
                'AND j.channel=a.channel WHERE j.job_key=? AND a.printer_id=? AND a.channel=?',
                (key, capture['printer_id'], ch)).fetchone()
            if (not placement or not placement['confirmed'] or placement['spool_id'] != tools[ch]['spool_id']
                    or placement['token'] != accounting.catalog.SAVED_PLACEMENT):
                raise ValueError('Original manual placement is not confirmed')

    def manual_segments(self,key,plan,history,ctx,status,accounting,fleet,events,digest,*,observed_end=None):
        """Apply observed same-head spool segments atomically; never full plan on cancel."""
        from tracker_uid_accounting import mg
        from tracker_printer_capabilities import manual_available
        terminal=history['status']
        if terminal not in ('completed','cancelled'):raise ValueError('Terminal history required')
        if status['print_stats']['state'] != ('complete' if terminal=='completed' else 'cancelled'):
            raise ValueError('Terminal state mismatch')
        if (history['filename']!=plan['filename'] or status['print_stats']['filename']!=plan['filename']
                or history['start_time']!=plan['started_at'] or digest!=plan['file_sha256']):
            raise ValueError('Segment job identity mismatch')
        if any(not e['proven'] for e in events):raise ValueError('Replacement boundary needs manual review')
        used=[i for i,w in enumerate(plan['logical_weights']) if w>0]
        if len(used)!=1:raise ValueError('Multiple tools need manual distribution')
        logical=used[0];channel=str(plan['mapping'][logical]);parameter=plan['parameters'][logical]
        job=accounting.job(key);original=next(t for t in job['tools'] if t['channel']==channel)
        sid=original['spool_id'];uid=original['uid'] or None;counter=0.;totals={};expected={sid:mg(ctx['start']['spools'][sid]['remaining_g'])}
        for e in events:
            if e['channel']!=channel or e['old_spool_id']!=sid or e['old_uid']!=uid or e['counter_mm']<counter:
                raise ValueError('Replacement chain inconsistent')
            # Cumulative rounding makes segment sums stable to a milligram.
            amount=mass(e['counter_mm'],parameter)-mass(counter,parameter)
            totals[sid]=totals.get(sid,0)+amount
            sid=e['new_spool_id'];uid=e['new_uid'];counter=e['counter_mm']
            if not sid or sid in expected:raise ValueError('Repeated spool in replacement chain needs review')
            expected[sid]=e['new_remaining_mg']
        end=observed_end if observed_end is not None else history.get('filament_used')
        if type(end) in (int,float) and math.isfinite(end) and end>0:
            if end<counter:raise ValueError('Terminal counter reset')
            remainder=mass(end,parameter)-mass(counter,parameter)
            source=('observed_motion' if observed_end is not None else 'history_counter')+'_and_paused_uid_segments'
        elif terminal=='completed':
            remainder=mg(plan['logical_weights'][logical])-sum(totals.values());source='slicer_plan_and_paused_uid_segments'
        else:raise ValueError('Cancellation requires an actual terminal counter')
        if remainder<0:raise ValueError('Plan contradicts replacement counters')
        totals[sid]=totals.get(sid,0)+remainder
        obs=fleet.get(job['printer_id'],{})
        if all(e.get('identity_mode')=='manual' for e in events):
            current=self.db.execute('SELECT * FROM manual_assignments WHERE printer_id=? AND channel=?',(job['printer_id'],channel)).fetchone()
            journal=self.db.execute('SELECT payload FROM uid_replacement_state WHERE job_key=?',(key,)).fetchone()
            journal=json.loads(journal[0]) if journal else {}
            if (not manual_available(obs) or not current or not current['confirmed']
                    or current['spool_id']!=sid or current['version']!=events[-1]['new_assignment_version']
                    or journal.get('gap') or journal.get('blocked') or journal.get('runout')
                    or journal.get('spool_id')!=sid
                    or obs.get('channels',{}).get(channel,{}).get('state') in ('present','conflict')):
                raise ValueError('Final manual replacement continuity not confirmed')
            source=source.replace('_uid_segments','_manual_segments')
        else:
            if any(e.get('identity_mode')=='manual' for e in events):raise ValueError('Mixed identity modes require review')
            if obs.get('state')!='ready' or obs.get('channels',{}).get(channel,{}).get('state')!='present' or obs['channels'][channel].get('uid')!=uid:
                raise ValueError('Final replacement UID not confirmed')
            if sum(o.get('uid')==uid and o.get('state')=='present' for printer in fleet.values() for o in printer.get('channels',{}).values())!=1:raise ValueError('Replacement UID conflicts across printers')
        if type(plan.get('auto_replenish')) is not bool or status['print_task_config'].get('auto_replenish_filament')!=plan['auto_replenish']:
            raise ValueError('Automatic replacement mode changed')
        if status['print_task_config']['extruder_map_table']!=plan['mapping'] or status['print_task_config']['extruders_replenished']!=[0,1,2,3]:
            raise ValueError('Manual and automatic replacements cannot be combined')
        if self.db.execute('SELECT 1 FROM uid_manual_resolutions WHERE job_key=?',(key,)).fetchone():raise ValueError('Manually closed job')
        receipt=json.dumps(dict(estimate_source=source,totals_by_spool_mg=totals,segments=events,file_sha256=digest,auto_replenish=plan['auto_replenish']),sort_keys=True)
        with accounting.transaction():
            current=accounting.job(key)
            if current['state']!='active' or current['last_sequence']!=-1:raise ValueError('Job already accounted')
            for spool,amount in totals.items():
                if self.db.execute('SELECT remaining_mg FROM uid_spools WHERE spool_id=?',(spool,)).fetchone()[0]!=expected[spool]:raise ValueError('Segment spool balance changed')
                if self.db.execute("SELECT 1 FROM uid_job_tools t JOIN uid_jobs j USING(job_key) WHERE t.spool_id=? AND j.state='active' AND j.job_key<>?",(spool,key)).fetchone():raise ValueError('Spool reserved by another print')
                cur=self.db.execute('UPDATE uid_spools SET remaining_mg=remaining_mg-? WHERE spool_id=? AND remaining_mg>=?',(amount,spool,amount))
                if cur.rowcount!=1:raise ValueError('Insufficient segment spool balance')
                self.db.execute('INSERT INTO uid_debits VALUES(?,?,?,?)',(key,1,spool,amount))
                if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='uid_remote_links'").fetchone():
                    link=self.db.execute('SELECT * FROM uid_remote_links WHERE spool_id=?',(spool,)).fetchone()
                    if link and amount:self.db.execute("INSERT INTO uid_remote_outbox VALUES(?,?,?,?,?,?,'held')",(key,1,spool,link['url'],link['remote_id'],amount))
            self.db.execute('UPDATE uid_job_tools SET used_mg=? WHERE job_key=? AND channel=?',(sum(totals.values()),key,channel))
            self.db.execute('INSERT INTO uid_usage_events VALUES(?,?,?)',(key,1,receipt))
            self.db.execute('INSERT INTO uid_recovery_receipts VALUES(?,?)',(key,receipt))
            self.db.execute('UPDATE uid_jobs SET state=?,last_sequence=1 WHERE job_key=?',(terminal,key))
        return dict(status='applied',totals_by_spool_mg=totals,estimate_source=source)

    def finish_segments(self,key,evidence,accounting,fleet):
        """Observed cancellation/completion with deliberate feeder identity change."""
        job=accounting.job(key)
        if job['state'] in ('completed','cancelled'):return {'status':'duplicate'}
        capture=self.db.execute('SELECT * FROM uid_motion_captures WHERE key=?',(key,)).fetchone()
        saved=self.db.execute('SELECT * FROM uid_recovery_profiles WHERE history_key=?',(capture['history_key'],)).fetchone()
        if not saved or saved['quarantined']:raise ValueError('No trusted replacement plan')
        history=json.loads(capture['history']);plan=json.loads(saved['profile'])
        ctx=json.loads(self.db.execute('SELECT context FROM uid_motion_starts WHERE job_key=?',(key,)).fetchone()[0])
        if (evidence.get('continuous') is not True or evidence.get('complete') is not True
                or evidence.get('mapping_consistent') is not True or evidence.get('counter_reset') is True
                or json.dumps([evidence['epoch'],evidence['capture_id']])!=ctx['source']
                or evidence['start']!=ctx['start'] or evidence['profile']['started_at']!=plan['started_at']
                or evidence['profile']['filename']!=plan['filename']
                or evidence['profile'].get('file_sha256')!=plan['file_sha256']
                or evidence['profile'].get('mapping')!=plan['mapping']):
            raise ValueError('Continuous observed segment capture required')
        comparison=evidence['comparison'];end=comparison.get('printer_total_mm')
        if (comparison.get('matches') is not True or type(end) not in (float,int) or not math.isfinite(end)
                or end<=0):
            raise ValueError('Verified segment motion counter required')
        used=[i for i,w in enumerate(plan['logical_weights']) if w>0]
        if len(used)!=1:raise ValueError('Multiple tools need manual distribution')
        head=plan['mapping'][used[0]];heads=evidence['heads']
        if len(heads)!=4 or any(h['head']!=i or not math.isfinite(h['net_mm']) or h['net_mm']<0 or (i!=head and h['net_mm']>0) for i,h in enumerate(heads)) or abs(heads[head]['net_mm']-end)>.102:
            raise ValueError('Segment head motion mismatch')
        from tracker_uid_print_state import read_state
        status=read_state(self.db,key).get('status',{})
        events=[json.loads(r[0]) for r in self.db.execute('SELECT payload FROM uid_replacement_events WHERE job_key=? ORDER BY ordinal',(key,))]
        return self.manual_segments(key,plan,history,ctx,status,accounting,fleet,events,plan['file_sha256'],
                                    observed_end=heads[head]['net_mm'])

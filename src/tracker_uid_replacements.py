"""Durable UID replacement segments; only observed paused boundaries are usable.

No balance writes here. Unknown/gapped changes are retained for manual review.
"""
import json
import math
import time
import uuid
from tracker_printer_capabilities import manual_available


class Replacements:
    def __init__(self,db):
        self.db=db
        db.executescript('''
          CREATE TABLE IF NOT EXISTS uid_replacement_state(job_key TEXT PRIMARY KEY,payload TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS uid_replacement_events(job_key TEXT NOT NULL,ordinal INTEGER NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(job_key,ordinal));
        ''')

    def gap(self,printer_id):
        with self.db:
            for r in self.db.execute("SELECT s.* FROM uid_replacement_state s JOIN uid_jobs j USING(job_key) WHERE j.printer_id=? AND j.state='active'",(printer_id,)).fetchall():
                p=json.loads(r['payload']);p['gap']=True
                self.db.execute('UPDATE uid_replacement_state SET payload=? WHERE job_key=?',(json.dumps(p),r['job_key']))

    def observe(self,key,status,fleet):
        job=self.db.execute('SELECT * FROM uid_jobs WHERE job_key=?',(key,)).fetchone()
        if not job or job['state']!='active':return
        profile=self.db.execute('SELECT p.* FROM uid_recovery_profiles p JOIN uid_motion_captures c USING(history_key) WHERE c.key=?',(key,)).fetchone()
        if profile is None or profile['quarantined']:return
        plan=json.loads(profile['profile']);used=[i for i,w in enumerate(plan['logical_weights']) if w>0]
        if len(used)!=1:return
        channel=str(plan['mapping'][used[0]]);stats=status.get('print_stats',{});task=status.get('print_task_config',{})
        # This journal is for a physical spool change in the same head, not an
        # automatic head transition. Other mapping evidence is handled separately.
        if (task.get('extruders_replenished')!=[0,1,2,3] or task.get('extruder_map_table')!=plan['mapping']
                or task.get('auto_replenish_filament')!=plan.get('auto_replenish')):
            stored=self.db.execute('SELECT payload FROM uid_replacement_state WHERE job_key=?',(key,)).fetchone()
            if stored:
                p=json.loads(stored[0]);p['blocked']=True
                with self.db:self.db.execute('UPDATE uid_replacement_state SET payload=? WHERE job_key=?',(json.dumps(p),key))
            return
        if stats.get('filename')!=plan['filename']:return
        snap=fleet.get(job['printer_id'],{})
        if not manual_available(snap):return
        counter=stats.get('filament_used');phase=stats.get('state')
        if type(counter) not in (int,float) or not math.isfinite(counter) or counter<0:return
        original=self.db.execute('SELECT * FROM uid_job_tools WHERE job_key=? AND channel=?',(key,channel)).fetchone()
        if original is None:return
        if not original['uid']:
            return self.observe_manual(key,channel,original,plan,status,snap,counter,phase)
        stored=self.db.execute('SELECT payload FROM uid_replacement_state WHERE job_key=?',(key,)).fetchone()
        p=json.loads(stored[0]) if stored else dict(uid=original['uid'],spool_id=original['spool_id'],phase=None,counter=0,epoch=snap.get('epoch'),gap=False,blocked=False,next=0)
        obs=snap.get('channels',{}).get(channel,{})
        uid=obs.get('uid') if obs.get('state')=='present' else None
        if counter<p['counter']:p['blocked']=True
        event=None
        if uid and uid!=p['uid']:
            spool=self.db.execute('SELECT * FROM uid_spools WHERE uid=?',(uid,)).fetchone()
            proven=(not p['gap'] and not p['blocked'] and p['phase']=='paused' and phase=='paused'
                    and sum(o.get('uid')==uid and o.get('state')=='present' for printer in fleet.values() for o in printer.get('channels',{}).values())==1
                    and counter==p['counter'] and bool(p['epoch']) and snap.get('epoch')==p['epoch'] and spool is not None)
            event=dict(channel=channel,old_uid=p['uid'],old_spool_id=p['spool_id'],new_uid=uid,
                       new_spool_id=spool['spool_id'] if spool else None,counter_mm=counter,
                       new_remaining_mg=spool['remaining_mg'] if spool else None,
                       proven=proven,reason='Observed UID change at stable paused counter' if proven else 'Replacement boundary or identity unproven')
            p.update(uid=uid,spool_id=event['new_spool_id'],blocked=p['blocked'] or not proven,next=p['next']+1)
        # Missing tag during a paused removal is not a new spool. Keep the last
        # UID while still checking the counter. A gap remains until same UID seen.
        if uid==p['uid'] and not p['blocked']:p['gap']=False
        p.update(phase=phase,counter=counter,epoch=snap.get('epoch'))
        with self.db:
            if event is not None:
                self.db.execute('INSERT INTO uid_replacement_events VALUES(?,?,?)',(key,p['next']-1,json.dumps(event,sort_keys=True)))
                self.db.execute('UPDATE uid_jobs SET mapping_valid=0 WHERE job_key=?',(key,))
            self.db.execute('INSERT OR REPLACE INTO uid_replacement_state VALUES(?,?)',(key,json.dumps(p,sort_keys=True)))

    def events(self,key):
        return [json.loads(r[0]) for r in self.db.execute('SELECT payload FROM uid_replacement_events WHERE job_key=? ORDER BY ordinal',(key,))]

    def observe_manual(self,key,channel,original,plan,status,snap,counter,phase):
        row=self.db.execute('SELECT payload FROM uid_replacement_state WHERE job_key=?',(key,)).fetchone()
        current=self.db.execute('SELECT * FROM manual_assignments WHERE printer_id=? AND channel=?',
            (snap.get('printer_id') or self.db.execute('SELECT printer_id FROM uid_jobs WHERE job_key=?',(key,)).fetchone()[0],channel)).fetchone()
        if not current:return
        initial=self.db.execute('SELECT assignment_version FROM uid_job_manual WHERE job_key=? AND channel=?',(key,channel)).fetchone()
        if not initial:return
        p=json.loads(row[0]) if row else dict(spool_id=original['spool_id'],assignment_version=initial[0],counter=0,phase=None,gap=False,blocked=False,next=0,runout=False,detected=True,identity_mode='manual')
        if p.get('identity_mode')!='manual':return
        if current['spool_id']!=p['spool_id'] or current['version']!=p['assignment_version'] or counter<p['counter']:
            p['blocked']=True
        sensor=status.get('filament_feed left' if int(channel)<2 else 'filament_feed right',{}).get('extruder'+channel,{})
        detected=sensor.get('filament_detected')
        if p['detected'] is True and detected is False:
            p.update(runout=True,boundary_mm=None)
        if p.get('runout'):
            if phase=='paused' and p.get('boundary_mm') is None:p['boundary_mm']=counter
            elif p.get('boundary_mm') is not None and counter!=p['boundary_mm']:p['blocked']=True
        p.update(counter=counter,phase=phase,detected=detected,status=status,observed=time.time())
        with self.db:self.db.execute('INSERT OR REPLACE INTO uid_replacement_state VALUES(?,?)',(key,json.dumps(p,sort_keys=True)))

    def replace_manual(self,accounting,printer_id,channel,spool_id,fleet,expected_version):
        from tracker_uid_accounting import AccountingConflict
        rows=self.db.execute("SELECT j.* FROM uid_jobs j JOIN uid_job_tools t USING(job_key) WHERE j.state='active' AND j.printer_id=? AND t.channel=?",(printer_id,channel)).fetchall()
        if len(rows)!=1:raise AccountingConflict('Нет однозначного задания для замены катушки.')
        job=rows[0];key=job['job_key'];snap=fleet.get(printer_id,{})
        accounting._unlock_guard(printer_id,spool_id,starting=True)
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='uid_replacement_state'").fetchone():
            raise AccountingConflict('Нет наблюдения паузы для замены катушки.')
        row=self.db.execute('SELECT payload FROM uid_replacement_state WHERE job_key=?',(key,)).fetchone()
        p=json.loads(row[0]) if row else {}
        if (p.get('identity_mode')!='manual' or p.get('phase')!='paused' or not p.get('runout')
                or p.get('boundary_mm') is None
                or p.get('gap') or p.get('blocked') or not 0<=time.time()-p.get('observed',0)<=3
                or not manual_available(snap) or snap.get('print_state')!='paused'):
            raise AccountingConflict('Замена доступна на паузе после окончания филамента при непрерывном наблюдении.')
        current=self.db.execute('SELECT * FROM manual_assignments WHERE printer_id=? AND channel=?',(printer_id,channel)).fetchone()
        if not current or current['version']!=expected_version or current['version']!=p['assignment_version'] or current['spool_id']!=p['spool_id']:
            raise AccountingConflict('Назначение изменилось. Обновите экран.')
        target=self.db.execute('SELECT * FROM uid_spools WHERE spool_id=?',(spool_id,)).fetchone()
        if not target or target['uid'] or accounting.catalog.archived(spool_id):raise AccountingConflict('Выберите доступную катушку без UID.')
        if self.db.execute('SELECT 1 FROM uid_rfid_aliases WHERE spool_id=?',(spool_id,)).fetchone():raise AccountingConflict('Катушка связана с меткой.')
        if snap.get('channels',{}).get(channel,{}).get('state') in ('present','conflict'):raise AccountingConflict('На головке обнаружена метка.')
        if self.db.execute('SELECT 1 FROM manual_assignments WHERE spool_id=?',(spool_id,)).fetchone():raise AccountingConflict('Катушка уже назначена на головку.')
        if self.db.execute("SELECT 1 FROM uid_job_tools t JOIN uid_jobs j USING(job_key) WHERE j.state='active' AND t.spool_id=?",(spool_id,)).fetchone():raise AccountingConflict('Катушка занята заданием.')
        for r in self.db.execute("SELECT e.payload FROM uid_replacement_events e JOIN uid_jobs j USING(job_key) WHERE j.state='active'"):
            e=json.loads(r[0])
            if spool_id in (e['old_spool_id'],e['new_spool_id']):raise AccountingConflict('Катушка уже участвует в замене.')
        for location in accounting.catalog._reconcile(fleet):
            if (location.get('spool') or {}).get('spool_id')==spool_id:raise AccountingConflict('Катушка уже используется.')
        version=uuid.uuid4().hex
        event=dict(identity_mode='manual',channel=channel,old_uid=None,new_uid=None,
            old_spool_id=current['spool_id'],new_spool_id=spool_id,counter_mm=p['boundary_mm'],
            new_remaining_mg=target['remaining_mg'],old_assignment_version=current['version'],
            new_assignment_version=version,proven=True,reason='Confirmed manual spool replacement at observed runout pause')
        self.db.execute('UPDATE manual_assignments SET spool_id=?,version=?,token=?,confirmed=1 WHERE printer_id=? AND channel=?',
            (spool_id,version,accounting.catalog.SAVED_PLACEMENT,printer_id,channel))
        self.db.execute('INSERT INTO uid_replacement_events VALUES(?,?,?)',(key,p['next'],json.dumps(event,sort_keys=True)))
        p.update(spool_id=spool_id,assignment_version=version,next=p['next']+1,runout=False)
        self.db.execute('UPDATE uid_replacement_state SET payload=? WHERE job_key=?',(json.dumps(p,sort_keys=True),key))
        self.db.execute('UPDATE uid_jobs SET mapping_valid=0 WHERE job_key=?',(key,))
        accounting.record_placement_times()
        return dict(status='replaced',spool_id=spool_id,version=version,identity_mode='manual',boundary_mm=p['boundary_mm'])

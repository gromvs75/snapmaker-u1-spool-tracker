"""Explicit Spoolman linking for the current RFID spool; never merges by metadata."""
import json
from tracker_uid_accounting import AccountingConflict
from tracker_printer_capabilities import manual_edit_available


def attach_current(library, context, fleet, channel, url, remote_id):
    pid=context['printer_id'];db=library.db;a=library.accounting
    rows=[r for r in context['locations'] if r['printer_id']==pid and r['channel']==channel
          and r.get('identity_mode')!='manual']
    if not rows:return None
    if len(rows)!=1 or not rows[0].get('usable') or rows[0].get('state')!='recognized':
        raise AccountingConflict('RFID identity is not confirmed. Wait for a current tag and feeder reading.')
    row=rows[0];spool=row.get('spool') or {};sid=spool.get('spool_id')
    current=db.execute('SELECT uid FROM uid_spools WHERE spool_id=?',(sid,)).fetchone()
    if not current or not current[0] or current[0]!=row.get('uid'):
        raise AccountingConflict('RFID spool changed. Refresh before linking.')
    if not manual_edit_available(fleet.get(pid,{})):
        raise AccountingConflict('Connect the printer and finish printing before linking Spoolman.')
    a._unlock_guard(pid,sid,starting=True)
    if db.execute("SELECT 1 FROM uid_job_tools t JOIN uid_jobs j USING(job_key) WHERE j.state='active' AND t.spool_id=?",(sid,)).fetchone():
        raise AccountingConflict('Finish the active job before changing this spool link.')
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='uid_replacement_events'").fetchone():
        for record in db.execute("SELECT e.payload FROM uid_replacement_events e JOIN uid_jobs j USING(job_key) WHERE j.state='active'"):
            event=json.loads(record[0])
            if sid in (event.get('old_spool_id'),event.get('new_spool_id')):
                raise AccountingConflict('Resolve the active replacement before changing this spool link.')
    saved=db.execute('SELECT url,remote_id FROM uid_remote_links WHERE spool_id=?',(sid,)).fetchone()
    if saved:
        if tuple(saved)!=(url,remote_id):raise AccountingConflict('This UID is already linked. Detach its existing Spoolman link first.')
        return dict(status='linked',spool_id=sid)
    if db.execute('SELECT 1 FROM uid_remote_links WHERE url=? AND remote_id=?',(url,remote_id)).fetchone():
        raise AccountingConflict('This Spoolman entry belongs to another library record. Records were not merged.')
    if db.execute("SELECT 1 FROM uid_remote_outbox WHERE spool_id=? AND state NOT IN ('sent','resolved')",(sid,)).fetchone():
        raise AccountingConflict('Resolve this spool’s pending Spoolman operations first.')
    db.execute('INSERT INTO uid_remote_links VALUES(?,?,?)',(sid,url,remote_id))
    return dict(status='linked',spool_id=sid)

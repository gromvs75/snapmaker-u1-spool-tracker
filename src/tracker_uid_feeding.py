"""Read-only U1 feeder evidence and separate, durable RFID head bindings.

Enabled only in the isolated overlay. No device commands or weight writes.
Native object keys extruder0..3, rather than left/right positions, identify heads.
"""
import copy
from collections import Counter

FED = {'preload_feeding', 'preload_finish', 'load_prepare', 'load_homing',
       'load_picking', 'load_heating', 'load_feeding', 'load_extruding',
       'load_flushing', 'load_finish'}


def parse_feeders(status):
    found = {}
    for name, value in status.items():
        if not name.startswith('filament_feed ') or not isinstance(value, dict):
            continue
        for ch in map(str, range(4)):
            port = value.get('extruder'+ch)
            if not isinstance(port, dict):
                continue
            sensor = status.get('filament_motion_sensor e'+ch+'_filament', {})
            mode = 'unknown'
            if port.get('module_exist') is True and port.get('channel_error') == 'ok':
                if port.get('filament_detected') is True and port.get('channel_state') in FED:
                    mode = 'fed'
                elif (port.get('filament_detected') is False
                      and port.get('channel_state') == 'wait_insert'
                      and sensor.get('enabled') is True and sensor.get('filament_detected') is False):
                    mode = 'empty'
            # Duplicate head keys are ambiguous even when both objects agree.
            found[ch] = dict(state=mode if ch not in found else 'unknown',
                             native=copy.deepcopy(port))
    return found


def initialize(catalog):
    catalog.db.execute('''CREATE TABLE IF NOT EXISTS uid_head_bindings (
        printer_id TEXT NOT NULL, channel TEXT NOT NULL, uid TEXT NOT NULL,
        token TEXT NOT NULL, PRIMARY KEY(printer_id,channel))''')
    catalog.rfid_feeding_enabled = True


def reconcile(catalog, fleet, physical):
    """Runs inside catalog's transaction. Physical rows remain in uid_locations.

    A stale tag may preserve an already established binding only in the same live
    connection epoch. Offline/restart does not erase it or authorize a new one.
    Active captures prevent automatic reassignment; their frozen identity wins.
    """
    db = catalog.db
    physical_by_slot = {(r['printer_id'], r['channel']): r for r in physical}
    for pid, snapshot in fleet.items():
        if snapshot.get('state') != 'ready' or snapshot.get('printer_connected') is not True:
            continue
        busy = (snapshot.get('print_state') not in ('standby', 'complete', 'cancelled') or
                db.execute("SELECT 1 FROM uid_jobs WHERE printer_id=? AND state='active'", (pid,)).fetchone() or
                db.execute('SELECT 1 FROM uid_unlock_windows w JOIN uid_jobs j USING(job_key) '
                           'WHERE w.completed=0 AND j.printer_id=?', (pid,)).fetchone())
        if busy:
            continue
        token = catalog.connection_token(snapshot)
        for ch, feeder in snapshot.get('feeders', {}).items():
            if ch not in ('0', '1', '2', '3'):
                continue
            if feeder.get('state') == 'empty':
                db.execute('DELETE FROM uid_head_bindings WHERE printer_id=? AND channel=?', (pid, ch))
            elif feeder.get('state') == 'fed':
                row = physical_by_slot.get((pid, ch), {})
                if row.get('state') != 'recognized' or not row.get('usable'):
                    continue
                if db.execute('SELECT 1 FROM uid_unlock_windows w JOIN uid_job_tools t USING(job_key) '
                              'WHERE w.completed=0 AND t.spool_id=?', (row['spool']['spool_id'],)).fetchone():
                    continue
                # Another retained binding needs positive empty evidence first.
                other_bindings = db.execute('SELECT uid FROM uid_head_bindings WHERE NOT (printer_id=? AND channel=?)',
                                            (pid, ch)).fetchall()
                if any((catalog.spool(other['uid']) or {}).get('spool_id') == row['spool']['spool_id']
                       for other in other_bindings):
                    continue
                db.execute('INSERT INTO uid_head_bindings VALUES(?,?,?,?) '
                           'ON CONFLICT(printer_id,channel) DO UPDATE SET uid=excluded.uid,token=excluded.token',
                           (pid, ch, row['uid'], token))
                db.execute('DELETE FROM manual_assignments WHERE printer_id=? AND channel=?', (pid, ch))
                db.execute('DELETE FROM manual_assignment_candidates WHERE printer_id=? AND channel=?', (pid, ch))

    bindings = [dict(r) for r in db.execute('SELECT * FROM uid_head_bindings')]
    def identity(binding):
        return (catalog.spool(binding['uid']) or {}).get('spool_id', binding['uid'])
    counts = Counter(identity(r) for r in bindings)
    result = []
    for binding in bindings:
        pid, ch = binding['printer_id'], binding['channel']
        snapshot = fleet.get(pid, {})
        observed = physical_by_slot.get((pid, ch), {})
        current = snapshot.get('channels', {}).get(ch, {})
        fresh = observed.get('uid') == binding['uid'] and observed.get('state') == 'recognized'
        continuity = (binding['token'] == catalog.connection_token(snapshot)
                      and current.get('state') == 'stale')
        conflict = (counts[identity(binding)] > 1 or observed.get('state') == 'conflict'
                    or current.get('state') == 'present' and current.get('uid') != binding['uid'])
        spool = catalog.spool(binding['uid'])
        usable = bool(spool and not catalog.archived(spool['spool_id']) and not conflict
                      and snapshot.get('state') == 'ready' and snapshot.get('printer_connected') is True
                      and snapshot.get('feeders', {}).get(ch, {}).get('state') == 'fed'
                      and binding['token'] == catalog.connection_token(snapshot) and (fresh or continuity))
        result.append(dict(printer_id=pid, channel=ch, uid=binding['uid'], spool=spool,
                           confirmed=usable, usable=usable,
                           state='conflict' if conflict else 'recognized' if usable else 'uncertain'))
    return result

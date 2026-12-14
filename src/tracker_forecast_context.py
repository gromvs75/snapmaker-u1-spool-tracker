"""Read-only forecast context. Never changes bindings, captures or accounting."""
import json
import time
from tool_mapping import physical_weights, validate_mapping


def excluded_spools(lifecycle, printer_id, monitor, heads):
    """Prove non-use from the complete verified job, never the active nozzle alone."""
    observation = lifecycle.forecast_observations.get(printer_id)
    if not observation or not monitor.get('connected'):
        return set()
    history_key, checked_at, filename, status = observation
    if (monitor.get('state') not in ('printing', 'paused')
            or monitor.get('filename') != filename
            or not 0 <= time.time() - monitor.get('checked_at', 0) < 5
            or not 0 <= time.monotonic() - checked_at < 5):
        return set()
    job = lifecycle.db.execute('''SELECT j.job_key,j.state,p.profile,p.quarantined
        FROM uid_motion_captures c JOIN uid_jobs j ON j.job_key=c.key
        JOIN uid_recovery_profiles p USING(history_key)
        WHERE c.printer_id=? AND c.history_key=?''', (printer_id, history_key)).fetchone()
    if not job or job['state'] != 'active' or job['quarantined'] != 0:
        return set()
    if lifecycle.replacements.events(job['job_key']):
        return set()
    try:
        plan = json.loads(job['profile'])
        task = status['print_task_config']
        mapping = validate_mapping(task['extruder_map_table'])
        if (plan['filename'] != filename or status['print_stats']['filename'] != filename
                or plan['mapping'] != mapping or plan['auto_replenish'] is not False
                or task['auto_replenish_filament'] is not False
                or plan['replenished'] != [0, 1, 2, 3]
                or validate_mapping(task['extruders_replenished']) != [0, 1, 2, 3]):
            return set()
        weights = physical_weights(plan['logical_weights'], mapping)
        if len(weights) != 4 or not any(w > 0 for w in weights):
            return set()
    except (ValueError, KeyError, TypeError):
        return set()
    used = {str(i) for i, weight in enumerate(weights) if weight > 0}
    # A shared or moved spool must not escape the active job's uncertainty.
    reserved = {r['spool_id'] for r in lifecycle.db.execute(
        'SELECT spool_id FROM uid_job_tools WHERE job_key=?', (job['job_key'],))}
    reserved.update(h['spool']['spool_id'] for h in heads if h['spool'] and h['channel'] in used)
    return {h['spool']['spool_id'] for h in heads
            if h['spool'] and h['channel'] not in used and h['spool']['spool_id'] not in reserved}


def print_context(lifecycle, printer_id, monitor, heads):
    pending = lifecycle.pending_print_usage(printer_id, monitor, heads)
    excluded = excluded_spools(lifecycle, printer_id, monitor, heads) if pending is None else set()
    active = monitor.get('state') in ('printing', 'paused', 'error')
    spools = {h['spool']['spool_id']: h['spool'] for h in heads if h['spool']}
    readings = lifecycle.live_spool_usage(spools, {printer_id: monitor}, include_stale_rfid=True)
    current = []
    for head in heads:
        spool = head['spool']
        if not spool:
            continue
        sid = spool['spool_id']
        amount = pending.get(sid, 0) if pending is not None else 0 if sid in excluded else None
        head['active_print_mg'] = amount
        reading = readings.get(sid)
        if reading and reading.get('tool') != 'T' + head['channel']:
            reading = None
        if active and (amount != 0 or reading):
            current.append(dict(channel=head['channel'], spool_id=sid,
                after=None if amount is None or not head.get('forecast_usable') else (spool['remaining_mg'] - amount)/1000,
                live_remaining=reading.get('remaining_g') if reading else None,
                live_used=reading.get('used_g') if reading else None,
                live_state=reading.get('state') if reading else None))
    return dict(active=active, filename=monitor.get('filename', ''), rows=current)

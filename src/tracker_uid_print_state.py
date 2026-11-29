"""Persist user-decision boundaries independently from terminal accounting."""
import json
import time


class PrintState:
    def __init__(self, db):
        self.db = db
        db.execute('CREATE TABLE IF NOT EXISTS uid_print_state (job_key TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        db.commit()

    def get(self, key):
        row = self.db.execute('SELECT payload FROM uid_print_state WHERE job_key=?', (key,)).fetchone()
        return json.loads(row[0]) if row else {}

    def observe(self, key, status):
        stats = status.get('print_stats', {})
        phase = stats.get('state')
        if phase not in ('printing','paused','error','cancelled','complete','standby'): return
        old = self.get(key)
        # Late idle packets belong to cleanup, not to the saved terminal record.
        if old.get('phase') in ('cancelled','complete') and phase!=old['phase']: return
        p = dict(old)
        row=self.db.execute('SELECT p.profile FROM uid_recovery_profiles p JOIN uid_motion_captures c USING(history_key) WHERE c.key=?',(key,)).fetchone()
        plan=json.loads(row[0]) if row else {}
        used={plan['mapping'][i] for i,w in enumerate(plan.get('logical_weights',[])) if w>0}
        empty = any(status.get('filament_feed left' if i<2 else 'filament_feed right',{}).get('extruder'+str(i),{}).get('filament_detected') is False for i in used)
        message = str(stats.get('message') or '').strip().lower()
        fault = phase == 'error' or bool(message and message not in ('paused','print paused','pause','пауза'))
        if phase == 'printing':
            p.update(awaiting=None, review_on_cancel=False)
        elif phase in ('paused','error'):
            cause = 'runout' if empty or old.get('awaiting')=='runout' else 'error' if fault else old.get('awaiting') or 'pause'
            p['awaiting'] = cause
        elif phase == 'cancelled':
            # Some firmware errors expose only "paused", without a reason.
            # A cancellation from that unresolved pause needs confirmation too.
            p['review_on_cancel'] = bool(old.get('review_on_cancel') or old.get('awaiting') in ('error','pause'))
        p.update(phase=phase, observed=time.time(), status=status)
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO uid_print_state VALUES(?,?)', (key,json.dumps(p,sort_keys=True)))


def read_state(db, key):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='uid_print_state'").fetchone(): return {}
    row=db.execute('SELECT payload FROM uid_print_state WHERE job_key=?',(key,)).fetchone()
    return json.loads(row[0]) if row else {}

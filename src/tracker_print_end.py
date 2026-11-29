"""Once-per-print reminder; no accounting writes and no printer commands."""
import json
import logging
import threading
import time


def observed_prints(db):
    result = []
    for row in db.execute("""SELECT key,history_key,observed,filename,history
        FROM uid_motion_captures WHERE history_key IS NOT NULL
        AND session NOT IN ('legacy','manual_history')"""):
        history = json.loads(row['history']) if row['history'] else {}
        result.append(dict(key=row['history_key'], job_key=row['key'],
                           observed=row['observed'], filename=row['filename'],
                           state=history.get('status')))
    return result


class PrintEndReminders:
    def __init__(self, read, notify, *, clock=time.time):
        self.read, self.notify = read, notify
        self.started = clock()
        self.seen, self.active = set(), set()
        self.stopped = threading.Event()
        self.thread = None
        # Seed before workers connect. Old terminal history is not a new event,
        # including after a restart, reconnect or backup restore.
        for row in self.read():
            if row['state'] in ('completed', 'cancelled'):
                self.seen.add(row['key'])
            elif row['state'] in ('in_progress', 'error'):
                self.active.add(row['key'])

    def poll(self):
        for row in self.read():
            key, state = row['key'], row['state']
            if state in ('in_progress', 'error'):
                self.active.add(key)
            elif state in ('completed', 'cancelled') and key not in self.seen:
                if key in self.active or row['observed'] >= self.started:
                    self.notify(row)
                self.seen.add(key)
                self.active.discard(key)

    def start(self):
        def run():
            while not self.stopped.is_set():
                try:
                    self.poll()
                except Exception:
                    logging.getLogger('tracker20').exception('Print-end reminder failed')
                self.stopped.wait(1)
        self.thread = threading.Thread(target=run, name='tracker20-print-end')
        self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread:
            self.thread.join()

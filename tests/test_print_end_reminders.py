import copy
from types import SimpleNamespace
from threading import Event

import pytest
from tracker_print_end import PrintEndReminders
from tracker_uid_window import UidWindow


def row(key='one', state='in_progress', observed=101):
    return dict(key=key, job_key=key, state=state, observed=observed, filename='same.gcode')


@pytest.mark.parametrize('terminal', ['completed','cancelled'])
def test_finish_opens_once_pause_error_reconnect_and_restart_do_not(terminal):
    rows=[row('old',terminal,1)]; calls=[]
    read=lambda:copy.deepcopy(rows)
    watcher=PrintEndReminders(read,calls.append,clock=lambda:100)
    watcher.poll();assert not calls
    rows.append(row());watcher.poll()
    rows[-1]['state']='error';watcher.poll();watcher.poll();assert not calls
    rows[-1]['state']='in_progress';watcher.poll();assert not calls
    rows[-1]['state']=terminal
    for _ in range(3):watcher.poll()
    assert [c['key'] for c in calls]==['one']
    # Reconnect/replayed history cannot reopen the reminder.
    rows[-1]['state']='in_progress';watcher.poll()
    rows[-1]['state']=terminal;watcher.poll()
    PrintEndReminders(read,calls.append,clock=lambda:200).poll()
    assert len(calls)==1
    # Reprinting the same filename has a different identity and reminds again.
    rows.append(row('two',terminal,201));watcher.poll()
    assert [c['key'] for c in calls]==['one','two']


def test_old_import_and_critical_error_do_not_open_window():
    rows=[];calls=[];watcher=PrintEndReminders(lambda:rows,calls.append,clock=lambda:100)
    rows.extend([row('import','completed',1),row('critical','klippy_shutdown')]);watcher.poll()
    assert not calls


def test_existing_running_print_can_end_after_tracker_starts():
    rows=[row(observed=1)];calls=[]
    watcher=PrintEndReminders(lambda:rows,calls.append,clock=lambda:100)
    rows[0]['state']='completed';watcher.poll()
    assert len(calls)==1


def test_native_callback_shows_existing_history_without_accounting(monkeypatch):
    calls=[];done=Event()
    shell=object.__new__(UidWindow)
    shell._ready=True;shell._quitting=False;shell._tray_stop=Event()
    shell.show=lambda:calls.append('show')
    def evaluate(script):calls.append(script);done.set()
    shell._window=SimpleNamespace(evaluate_js=evaluate)
    shell.show_print_history()
    assert done.wait(2)
    assert calls==['show',"document.getElementById('nav-history')?.click()"]

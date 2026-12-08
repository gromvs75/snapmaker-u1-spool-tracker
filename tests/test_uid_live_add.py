import pytest

from test_accounting import setup_plan
from test_uid_motion_adapter import evidence, history
from test_uid_settings_backup import Fleet
from tracker_uid_session import Session


def endpoint(index):
    return dict(id=f'p{index}', name=f'Printer {index}', url=f'http://127.0.0.1:{22000+index}')


def test_add_during_prints_and_account_ten_printers_in_one_database(tmp_path):
    store, *_ = setup_plan(tmp_path)
    printers = [endpoint(i) for i in range(10)]
    workers = {}

    class Worker:
        def __init__(self, owner, printer, directory):
            self.printer_id = printer['id']
            self.starts = self.stops = 0
            workers[self.printer_id] = self

        def start(self):
            self.starts += 1

        def stop(self):
            self.stops += 1

    app = Session(tmp_path/'profile', fleet_factory=Fleet, worker_factory=Worker,
                  allowed_urls=[p['url'] for p in printers])
    try:
        def add(printer):
            app.call('add_printer', printer=printer, guard_mode='off',
                     expected_revision=app.call('settings')['revision'])

        add(printers[0])
        assert not app.connected
        app.call('connect_printers', confirmed=True)
        original_connection = app.fleet.fleet
        active = []
        for index, printer in enumerate(printers):
            if index:
                add(printer)
            pid = printer['id']
            sid = f'roll{index}'
            app.call('register_manual', sid, 500000 + index, spool_id=sid, details={'material':'PLA'})
            app.call('assign_manual', pid, '0', sid, confirmed=True)
            capture = evidence(store)
            capture['start'] = app.call('inventory_snapshot',pid)
            capture['terminal_state'] = 'completed'
            start = app.call('start', pid, filename='job.gcode', observed_at=1010.0,
                             capture_id=capture['capture_id'], epoch=capture['epoch'],
                             start=capture['start'], channels=['0'])
            assert start['status'] == 'started'
            app.call('history', pid, [history()])
            active.append((pid, sid, start['job_key'], capture))
            assert len(app.fleet.snapshot()) == index + 1
            assert all(worker.starts == 1 and worker.stops == 0 for worker in workers.values())

        assert app.connected and app.fleet.fleet is original_connection
        assert set(app.fleet.snapshot()) == {p['id'] for p in printers}
        assert sum(job['state']=='active' for job in app.call('inspect')['jobs']) == 10
        for pid, sid, key, capture in reversed(active):
            assert app.call('terminal', pid, capture)['status'] == 'pending'
            completed = history('completed')
            assert app.call('history', pid, [completed])[0]['status'] == 'applied'
            assert app.call('history', pid, [completed])[0]['status'] == 'duplicate'
            detail=app.call('history_detail', job_key=key)
            assert detail['review_block'] == 'already_accounted'
            assert [(d['spool_id'],d['delta_mg']) for d in detail['debits']] == [(sid,298)]
        state=app.call('inspect')
        assert {s['spool_id']:s['remaining_mg'] for s in state['spools']} == {
            f'roll{i}':500000+i-298 for i in range(10)}
        app.call('disconnect_printers', confirmed=True)
        assert not original_connection.started
        assert all(worker.starts == worker.stops == 1 for worker in workers.values())
        assert all(p['state']=='stopped' for p in app.fleet.snapshot().values())
    finally:
        app.close()


def test_failed_new_connection_keeps_existing_printer_and_settings(tmp_path):
    created = []

    class FailingFleet(Fleet):
        def __init__(self,endpoints):
            super().__init__(endpoints)
            created.append(self)

        def start(self):
            super().start()
            if self.endpoints[0].printer_id == 'p1':
                raise ValueError('failed start')

    app=Session(tmp_path, fleet_factory=FailingFleet, allowed_urls=[endpoint(i)['url'] for i in range(2)])
    try:
        def add(printer):
            app.call('add_printer', printer=printer, guard_mode='off',
                     expected_revision=app.call('settings')['revision'])
        add(endpoint(0))
        app.call('connect_printers',confirmed=True)
        before=app.call('settings')
        with pytest.raises(ValueError,match='failed start'):
            add(endpoint(1))
        with pytest.raises(ValueError,match='не разрешён'):
            add(endpoint(2))
        assert len(created)==2 and created[0].started and not created[1].started
        assert app.connected and app.call('settings')==before
        assert set(app.fleet.snapshot())=={'p0'}
    finally:
        app.close()

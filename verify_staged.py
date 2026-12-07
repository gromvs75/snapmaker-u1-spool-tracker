"""Offline migration/identity checks against this exact staged desktop tree."""
import copy
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def staged_files(root):
    files = ('LICENSE', 'README.md', 'requirements-build.txt', 'verify_staged.py')
    paths = [root / name for name in files]
    for folder in ('src', 'packaging', 'licenses'):
        for path in (root / folder).rglob('*'):
            if (path.is_file() and '__pycache__' not in path.relative_to(root).parts
                    and path.suffix not in ('.pyc', '.pyo') and path.name != '.DS_Store'):
                paths.append(path)
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(paths)
    }


def verify_manifest(root, manifest):
    actual = staged_files(root)
    expected = manifest['files']
    if actual != expected:
        differing = sorted(path for path in actual.keys() | expected.keys()
                           if actual.get(path) != expected.get(path))
        raise ValueError('Staged source differs from manifest: ' + ', '.join(differing))
    encoded = json.dumps(actual, sort_keys=True, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=HERE)
    parser.add_argument('--manifest', type=Path)
    args = parser.parse_args()
    source_root = args.root.resolve()
    manifest = json.loads((args.manifest or source_root/'SOURCE-MANIFEST.json').read_text())
    source_digest = verify_manifest(source_root, manifest)
    sys.path.insert(0, str(source_root/'src'))
    import tracker_app
    from tracker_uid_runtime import AccountingOwner
    from tracker_uid_backup import export, validate, restore, fingerprint
    from tracker_uid_session import Session
    import inspect
    assert 'rfid_auto_sync=True' in inspect.getsource(tracker_app.main)
    expected_profile = 'Snapmaker Tracker 2.1' if manifest.get('release') else manifest['profile_directory']
    assert repr(expected_profile) in inspect.getsource(tracker_app.data_directory)
    assert tracker_app.VERSION == manifest['version']

    uid = '04AABBCCDDEEFF'
    tag = dict(schema=1, format='opentag', uid=uid, identity='opentag:chip:'+uid,
        manufacturer='Test', material='PETG', name='PETG', material_id='opentag:PETG',
        variant_id='Basic', colors=['808080'], color='808080', alpha=255,
        diameter_mm=1.75, nominal_weight_g=1000, nozzle_min_c=240, nozzle_max_c=260, bed_c=70)
    class Fleet:
        rfid_auto_sync = True
        value = {}
        def snapshot(self): return copy.deepcopy(self.value)
    checks = []
    with tempfile.TemporaryDirectory(prefix='tracker-rfid-preview-') as name:
        root = Path(name)
        # Use the actual runtime to create all dependent schemas.
        fleet = Fleet()
        owner = AccountingOwner(root/'new.sqlite', fleet)
        try:
            fleet.value = {'p': dict(printer_id='p', name='Offline fixture', state='ready', printer_connected=True, print_state='standby',
                client_session='one', feeders={'0': {'state':'fed'}},
                channels={'0': dict(state='present', uid=uid, age_seconds=0, tag=tag)})}
            owner.call('refresh')
            state = owner.call('inspect')
            assert len(state['spools']) == 1 and state['spools'][0]['remaining_mg'] == 1000000
            backup = owner.call('backup_package')
            checks.append('runtime-auto-creates-one-tag-card')
        finally:
            owner.close()
        # All files are disposable. No user database or printer is accessed.
        source = sqlite3.connect(root/'new.sqlite')
        source.row_factory = sqlite3.Row
        assert source.execute('SELECT count(*) FROM uid_head_bindings').fetchone()[0] == 1
        with source:
            source.execute('UPDATE uid_spools SET remaining_mg=780000')
        backup = export(source)
        before = list(source.execute('SELECT spool_id,uid,remaining_mg FROM uid_spools').fetchone())
        restore(backup, source, fingerprint(source))
        assert list(source.execute('SELECT spool_id,uid,remaining_mg FROM uid_spools').fetchone()) == before
        assert source.execute('SELECT count(*) FROM uid_head_bindings').fetchone()[0] == 0
        checks.append('restore-preserves-known-balance-clears-physical-proof')
        # Simulate the predecessor schema by removing ONLY the two additive tables.
        older = sqlite3.connect(root/'older.sqlite')
        source.backup(older)
        with older:
            older.execute('DROP TABLE uid_head_bindings')
            older.execute('DROP TABLE uid_discovered_spools')
        old_backup = export(older)
        report = validate(old_backup, source)
        assert set(report['migrated_tables']) == {'uid_head_bindings', 'uid_discovered_spools'}
        restore(old_backup, source, report['current_revision'])
        assert list(source.execute('SELECT spool_id,uid,remaining_mg FROM uid_spools').fetchone()) == before
        checks.append('predecessor-schema-migration-retains-card-and-balance')
        with older:
            older.execute('CREATE TABLE unexpected_table(value TEXT)')
        try:
            validate(export(older), source)
        except ValueError:
            checks.append('foreign-schema-rejected')
        else:
            raise AssertionError('Unknown schema accepted')
        older.close(); source.close()
        fleet.value['p']['client_session'] = 'two'
        owner = AccountingOwner(root/'new.sqlite', fleet)
        try:
            owner.call('refresh')
            state = owner.call('inspect')
            assert len(state['spools']) == 1 and state['spools'][0]['remaining_mg'] == 780000
            checks.append('fresh-observation-after-restore-does-not-reset-mass')
        finally:
            owner.close()
        session = Session(root/'session', rfid_auto_sync=True)
        try:
            assert session.fleet.rfid_auto_sync is True
        finally:
            session.close()
        checks.append('session-enables-auto-sync')
    print(json.dumps(dict(passed=True, checks=checks, source_sha256=source_digest,
        hardware_test=False, windows_gui_test=False), indent=2))


if __name__ == '__main__':
    main()

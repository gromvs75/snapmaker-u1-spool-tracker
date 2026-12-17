"""Build the 2.2.0 preview from the pinned public base and offline stock files."""
import argparse
import ast
import json
from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from build import digest, replace, PREFIX
from build_trial import build, VERSION_U1
from profiles import PROFILES

TESTED = '585a44cd987127cf070232f9b4c2948869dc861babcec68bfbe18f7c76e44a82'
NAME = 'Tracker-RFID-U1-0.9.0-dev4-FW2.2.0'
TOOLS = """audit audit_remote backup backup_remote boot_diagnostics_remote deployment
finish_rollback firmware_audit_remote klippy_probe klippy_probe_remote linux_process
linux_smoke_remote network_audit_remote rollback_review_remote startup_audit_remote
verify_stock_recovery""".split()


def package(base, stock, out):
    out.mkdir(parents=True, exist_ok=False)
    module = out/'candidates'/VERSION_U1
    build(base, stock, module)
    manifest = (module/'manifest.json').read_bytes()
    if digest(manifest) != TESTED:
        raise ValueError('Different module from the physical test')
    files = {'module/manifest.json': manifest}
    for name, expected in json.loads(manifest)['files'].items():
        raw = (module/name).read_bytes()
        if digest(raw) != expected:
            raise ValueError(name)
        files['module/'+name] = raw
    with zipfile.ZipFile(base) as archive:
        for tool in TOOLS:
            key = tool+'.py'
            if key in ('deployment.py', 'klippy_probe.py', 'backup.py', 'backup_remote.py', 'linux_process.py'):
                data = files['module/'+key]
            else:
                data = archive.read(PREFIX.removesuffix('module/')+'tools/'+key)
            files['tools/'+key] = data
    # Keep the read-only stock checker tied to the same 16 firmware files.
    checker = 'tools/verify_stock_recovery.py'
    source = files[checker].decode()
    source = replace(source, next(line for line in source.splitlines() if 'audit_dir =' in line),
                     "    audit_dir = Path(__file__).resolve().parent")
    source = replace(source, next(line for line in source.splitlines() if "add_argument('--host'" in line),
                     "    parser.add_argument('--host', required=True)")
    source = replace(source, "type=Path, default=audit_dir)", "type=Path, required=True)")
    source = replace(source, "    assert baseline['firmware'] == '2.1.2.159_20261110113009'",
                     f"    if baseline != {dict(firmware=VERSION_U1, files={'/'+k:v for k,v in PROFILES[VERSION_U1].items()})!r}:\n"
                     "        parser.error('Wrong firmware baseline')")
    files[checker] = source.encode()
    baseline = dict(firmware=VERSION_U1, files={'/'+k:v for k,v in PROFILES[VERSION_U1].items()})
    files['tools/stock-hashes.json'] = (json.dumps(baseline, indent=2)+'\n').encode()
    repo = HERE.parents[2]
    files['LICENSE'] = (repo/'LICENSE').read_bytes()
    for lang in ('EN','RU'):
        key = f'RFID-U1-2.2.0-{lang}.md'
        files[key] = (repo/'docs/guides'/key).read_bytes()
    files['README.md'] = (repo/'docs/releases/rfid-v0.9.0-dev4.md').read_bytes()
    files['VERIFICATION.json'] = (repo/'docs/releases/rfid-v0.9.0-dev4.json').read_bytes()
    for key, raw in files.items():
        if key.endswith('.py'):
            ast.parse(raw, filename=key)
    files['SHA256SUMS.txt'] = ''.join(f'{digest(files[n])}  {n}\n' for n in sorted(files)).encode()
    path = out/(NAME+'.zip')
    with zipfile.ZipFile(path, 'x') as archive:
        for key in sorted(files):
            member = zipfile.ZipInfo(NAME+'/'+key, (2026,12,17,0,0,0))
            member.create_system = 3
            member.external_attr = 0o100644 << 16
            archive.writestr(member, files[key], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    (out/'VERIFICATION.json').write_bytes(files['VERIFICATION.json'])
    (out/'SHA256SUMS.txt').write_text(''.join(f'{digest(p.read_bytes())}  {p.name}\n'
                                                for p in (path, out/'VERIFICATION.json')))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('base','stock','out'):
        parser.add_argument(name, type=Path)
    opt = parser.parse_args()
    package(opt.base, opt.stock, opt.out)

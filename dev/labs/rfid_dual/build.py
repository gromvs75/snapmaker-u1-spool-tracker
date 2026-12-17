"""Compile an offline RFID package for a complete audited stock tree."""
import argparse
import ast
import hashlib
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from profiles import PROFILES, identify, installed_path

RELEASE = '1faf563db4922216d3c8eb043cdef0e7181ab8001a97e685b33489d6b4179d1d'
PREFIX = 'Tracker-RFID-U1-2.2.1/module/'
VERSION = '0.9.0-dev4-dual-lab'
MODE = 'prohibited-offline-only'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Unexpected release source: ' + old[:65])
    return text.replace(old, new)


def assignment(source, name):
    node, = [n for n in ast.parse(source).body if isinstance(n, ast.Assign)
             and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
    return ast.get_source_segment(source, node.value)


def read_base(archive):
    raw = Path(archive).read_bytes()
    if digest(raw) != RELEASE:
        raise ValueError('Unexpected RFID release archive')
    with zipfile.ZipFile(BytesIO(raw)) as z:
        manifest = json.loads(z.read(PREFIX+'manifest.json'))
        files = {name: z.read(PREFIX+name) for name in manifest['files']}
    if {name: digest(raw) for name, raw in files.items()} != manifest['files']:
        raise ValueError('Invalid base module')
    return manifest, files


def compile_profile(archive, version):
    manifest, files = read_base(archive)
    pins = PROFILES[version]
    profile = json.loads(files['compatibility.json'])
    hashes = {Path(path).name: sha for path, sha in pins.items()}
    profile.update(firmware=version, module_version=VERSION,
                   stock_sha256={k: hashes[k] for k in profile['stock_sha256']},
                   hardware_release_verified=False)
    # The activation journal binds all 16 dependencies, including the immutable
    # lower copies of the services whose upper copies are owned by the installer.
    protected = {installed_path(k): v for k, v in pins.items()}
    files['compatibility.json'] = (json.dumps(profile, indent=2)+'\n').encode()
    src = {k[:-3]: v.decode() for k, v in files.items() if k.endswith('.py')}
    reader = src['tracker_uid']
    for name, data in [('NATIVE_PROFILE', profile),
                       ('SUPPORTED_DRIVERS', {hashes['fm175xx_reader.py']: version.split('_')[0]})]:
        reader = replace(reader, assignment(reader, name), repr(data))
    src['tracker_uid'] = replace(reader, "module_version='0.9.0-dev3-refresh-lab'",
                                 'module_version='+repr(VERSION))

    probe = src['klippy_probe']
    start = probe.index('FIRMWARE = ')
    end = probe.index('KLIPPY = ', start)
    src['klippy_probe'] = (probe[:start] + f'FIRMWARE = {version!r}\n'
                           + 'FIRMWARES = frozenset((FIRMWARE,))\n' + probe[end:])
    service = src['linux_service']
    src['linux_service'] = replace(service, assignment(service, 'S60_HASH'), repr(hashes['S60klipper']))
    # The standalone controller carries its own imports. Rebuild them from
    # the same sources so the boot path checks exactly the selected build.
    runtime = src['boot_runtime']
    embedded = assignment(runtime, 'SOURCES')
    sources = ast.literal_eval(embedded)
    for name in sources.keys() - {'boot_controller'}:
        sources[name] = src[name]
    src['boot_runtime'] = replace(runtime, embedded, repr(sources))

    support = src['supervision']
    updated = replace(support, assignment(support, 'PINS'),
                      repr({k: protected[k] for k in ('usr/bin/gui', 'usr/bin/lmd', 'overlay/etc/init.d/S90lmd')}))
    start = updated.index("    if root == Path('/'):")
    end = updated.index("    if not root.is_dir():", start)
    updated = (updated[:start] + "    if root == Path('/') or (root/'proc').exists():\n"
               "        raise ValueError('Offline fixture required')\n" + updated[end:])
    src['supervision'] = updated
    # The rollback copy must remain independent of the package directory.
    core = replace(src['deployment'], repr(support), repr(updated))
    start = core.index("        if self.root == Path('/'):")
    end = core.index('    def path(self, name):', start)
    core = (core[:start] + "        if live or self.root == Path('/') or (self.root/'proc').exists():\n"
            "            raise ValueError('Offline fixture required')\n\n" + core[end:])
    core = replace(core, '        stock = {}',
                   f'        stock = {protected!r}\n'
                   "        for name, expected in stock.items():\n"
                   "            if sha(self.path(name).read_bytes()) != expected:\n"
                   "                raise ValueError('Unsupported firmware file: ' + name)")
    src['deployment'] = core
    src['installer'] = replace(src['installer'], '    if dep.live and core.sha(service)',
                               '    if core.sha(service)')
    src['manage'] = "raise SystemExit('Offline fixture only. Remote access disabled.')\n"
    check = replace(src['verify_package'], "'explicit-trial-only'", repr(MODE))
    check = replace(check, "'0.9.0-dev3-refresh-lab'", repr(VERSION))
    src['verify_package'] = replace(check, "    for name in sorted(FILES):",
        f"    if manifest.get('firmware') != {version!r}:\n"
        "        raise ValueError('Unexpected firmware profile')\n    for name in sorted(FILES):")
    for name, text in src.items():
        compile(text, name+'.py', 'exec')
        files[name+'.py'] = text.encode()
    for lang in ('EN', 'RU'):
        files['TRIAL_'+lang+'.md'] = (
            f'# U1 {version} · RFID {VERSION}\n\n'
            'Только для стенда. Установка на принтер отключена.\n'
            'Offline test fixtures only. Hardware installation is disabled.\n').encode()
    manifest.update(module_version=VERSION, firmware=version, physical_installation_enabled=MODE,
                    startup_candidate='dual-profile-offline', hardware_release_verified=False,
                    files={k: digest(v) for k, v in files.items()})
    files['manifest.json'] = (json.dumps(manifest, indent=2)+'\n').encode()
    return files


def build(archive, tree, destination):
    version = identify(tree)
    files = compile_profile(archive, version)
    target = Path(destination)/version
    target.mkdir(parents=True, exist_ok=False)
    for name, raw in files.items():
        (target/name).write_bytes(raw)
    subprocess.run([sys.executable, '-I', '-B', str(target/'verify_package.py')], check=True)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('trees', type=Path, nargs='+')
    args = parser.parse_args()
    for tree in args.trees:
        print(build(args.archive, tree, args.destination))

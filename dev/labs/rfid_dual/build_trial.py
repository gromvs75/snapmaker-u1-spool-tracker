"""Prepare a private 2.2.0 U1 trial using the released transactional installer.

This builder only writes to a new local directory. Printer operations remain
separate and require the installer's preflight, reviewed backup and plan.
"""
from pathlib import Path
import argparse
import json
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import VERSION, assignment, compile_profile, digest, read_base, replace
from profiles import identify, installed_path, PROFILES

VERSION_U1 = '2.2.0.262_20261207151246'
TESTED = 'ea76cac1703b30ca7556f4f73d4809979fc5e2c167af4acc4a137dd276781402'


def build(archive, tree, out):
    if identify(tree) != VERSION_U1:
        raise ValueError('This trial only targets the stable U1 2.2.0 image')
    manifest, release = read_base(archive)
    bench = compile_profile(archive, VERSION_U1)
    if digest(bench['manifest.json']) != TESTED:
        raise ValueError('Re-run the firmware bench before changing candidate inputs')
    if manifest['physical_installation_enabled'] != 'explicit-trial-only':
        raise ValueError('Unexpected trial controller')
    bundle = dict(release)
    for name in ('tracker_uid.py','compatibility.json','linux_service.py','klippy_probe.py',
                 'boot_runtime.py','installer.py'):
        bundle[name] = bench[name]
    pins = {installed_path(k):v for k,v in PROFILES[VERSION_U1].items()}
    old = release['supervision.py'].decode()
    support = replace(old, assignment(old, 'PINS'), assignment(bench['supervision.py'].decode(), 'PINS'))
    bundle['supervision.py'] = support.encode()
    # The independent recovery program embeds its own copy of the service
    # transaction. Keep the release's live-root and mount attestation checks.
    core = replace(release['deployment.py'].decode(), repr(old), repr(support))
    core = replace(core, '        stock = {}',
                   f'        stock = {pins!r}\n'
                   "        for name, expected in stock.items():\n"
                   "            if sha(self.path(name).read_bytes()) != expected:\n"
                   "                raise ValueError('Unsupported firmware file: ' + name)")
    bundle['deployment.py'] = core.encode()
    # Validate immutable pins also before archiving an old post-OTA journal.
    controller = bundle['installer.py'].decode()
    controller = replace(controller, '    core.attest_live_layout()\n    for path, digest in BOOT_PINS.items():',
        f'    core.attest_live_layout()\n    for path, digest in {pins!r}.items():')
    bundle['installer.py'] = controller.encode()
    verifier = replace(release['verify_package.py'].decode(),
                       repr(manifest['module_version']), repr(VERSION))
    verifier = replace(verifier, "    for name in sorted(FILES):",
        f"    if manifest.get('firmware') != {VERSION_U1!r}:\n"
        "        raise ValueError('Unexpected firmware profile')\n    for name in sorted(FILES):")
    bundle['verify_package.py'] = verifier.encode()
    for lang in ('RU','EN'):
        bundle['TRIAL_'+lang+'.md'] = (
            f'# U1 {VERSION_U1} · {VERSION}\n\n'
            'Частное испытание на одном U1. Требуются проверка простоя, резервная копия, '
            'проверенный план и независимый откат. USB-восстановление на 2.2.0 не проверено.\n\n'
            'Private trial only. Check idle status, backup and recovery before installing. '
            'USB recovery has not been validated on 2.2.0.\n').encode()
    manifest.update(module_version=VERSION, firmware=VERSION_U1, hardware_release_verified=False,
                    startup_candidate='u1-220-private-trial-1', live_update_enabled=False,
                    files={k:digest(data) for k,data in bundle.items()})
    bundle['manifest.json'] = (json.dumps(manifest, indent=2)+'\n').encode()
    out.mkdir(mode=0o700,parents=True,exist_ok=False)
    for name,data in bundle.items():
        (out/name).write_bytes(data)
    subprocess.run([sys.executable,'-I','-B',str(out/'verify_package.py')],check=True)
    print('Trial manifest', digest(bundle['manifest.json']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('archive','tree','out'):
        parser.add_argument(name, type=Path)
    opt = parser.parse_args()
    build(opt.archive,opt.tree,opt.out)

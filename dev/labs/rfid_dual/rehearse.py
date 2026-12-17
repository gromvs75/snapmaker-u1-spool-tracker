"""Run in a separate Python process per profile to isolate installer imports."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from profiles import identify, installed_path, PROFILES, SERVICES

if not __debug__:
    raise RuntimeError('Assertions required')
base, tree, alternate = [Path(p).resolve(strict=True) for p in sys.argv[1:4]]
version, other = identify(tree), identify(alternate)
assert version != other
package = base/version
sys.path.insert(0, str(package))
import installer
import persistent
import deployment as core
import supervision
import startup_gate
import klippy_probe
import linux_service
import tracker_uid as uid
import verify_package

if not hasattr(os, 'listxattr'):
    os.listxattr = lambda *a, **k: []
    os.getxattr = lambda *a, **k: b''

pins = PROFILES[version]
assert verify_package.verify(package)['hardware_release_verified'] is False
assert uid.NATIVE_PROFILE == json.loads((package/'compatibility.json').read_text())
assert klippy_probe.FIRMWARES == {version}
embedded = ast.literal_eval(ast.parse((package/'boot_runtime.py').read_bytes()).body[1].value)
for name in ('klippy_probe', 'linux_service'):
    assert embedded[name] == (package/(name+'.py')).read_text()
assert installer.BOOT_PINS | supervision.PINS | {
    (core.EXTRAS + '/' + name if name != 'klippy.py' else 'home/lava/klipper/klippy/klippy.py'): value
    for name, value in uid.NATIVE_PROFILE['stock_sha256'].items()
} == {installed_path(k): v for k, v in pins.items()}
calibration = b'[printer]\n# synthetic preserved calibration 1.25\n'


def place(root, source, retained=False):
    for name in pins:
        dest = root/installed_path(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source/name, dest)
        if name in SERVICES and not retained:
            shutil.copy2(dest, root/name)


def fixture(root):
    for name in (Path(core.MAIN).parent, core.UPPER, 'run'):
        (root/name).mkdir(parents=True, exist_ok=True)
    place(root, tree)
    (root/core.MAIN).write_bytes(calibration)
    return persistent.PersistentDeployment(root)


def inventory(root):
    return {str(p.relative_to(root)): core.sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}


def reject(call, message, error=ValueError):
    try:
        call()
    except error as exc:
        assert message in str(exc), exc
        return
    raise AssertionError('Expected rejection: '+message)


def stage(dep, fail=None):
    reviewed = installer.prepare(dep, package)
    assert len(reviewed['plan']['transaction']['stock']) == 16
    result = installer.apply(dep, reviewed['plan'], reviewed['backup'], package=package,
                             accept_overlay=True, fail_stage=fail)
    assert not result['service_started'] and not result['deployable']
    linux_service.LinuxStartupDriver(dep).assert_sources()
    assert dep.activate()['state'] == 'activated'
    assert dep.path(core.CONFIG).read_bytes() == core.ACTIVE
    assert installer.status(dep)['stock_sources_match']
    assert startup_gate.decision(dep.root, supervision.PINS,
        reviewed['plan']['companion']['files']['filter.so'], {})[1] == 'verified'
    # Execute only the package's controller logic. A fake warm restart must
    # reactivate the module and leave service startup to the stock system.
    controller = ModuleType('bench_controller')
    exec(compile(embedded['boot_controller'], 'embedded_controller', 'exec'), controller.__dict__)
    dep.path(core.CONFIG).unlink()
    claim = dep.path('run/tracker-rfid-211-start-fixture')
    driver = SimpleNamespace(capture_ancestry=lambda: [], probe=None)
    assert controller.dispatch(dep, claim, driver) == 0
    assert not claim.exists() and dep.path(core.CONFIG).read_bytes() == core.ACTIVE


def rollback(dep, expected):
    script = dep.path(core.RECOVERY+'/recover.py')
    result = subprocess.run([sys.executable, '-I', '-B', '-c',
        "import os,runpy,sys;os.listxattr=getattr(os,'listxattr',lambda *a,**k:[]);"
        "os.getxattr=getattr(os,'getxattr',lambda *a,**k:b'');"
        "sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')",
        str(script), 'rollback', '--root', str(dep.root), '--restore-boot-policy'],
        capture_output=True, text=True, timeout=12)
    assert result.returncode == 0, (result.stderr, result.stdout)
    assert json.loads(result.stdout)['state'] == 'rolled-back'
    assert all(not dep.path(n).exists() for n in (core.CONFIG, core.MODULE, persistent.DEBUG, persistent.ENABLED))
    assert dep.path(core.MAIN).read_bytes() == calibration
    assert identify(dep.root, installed=True) == identify(expected)
    for service in SERVICES:
        assert dep.path(service).read_bytes() == (expected/service).read_bytes()


def reinstall(dep, target_tree, previous_tree):
    subprocess.run([sys.executable, '-I', '-B', __file__, str(base), str(target_tree),
                    str(previous_tree), str(dep.root)], check=True, timeout=30)


def published_upgrade(root):
    """Begin with the released 2.2.1 package and simulate a firmware switch."""
    from build import read_base
    manifest, files = read_base(base.parent/'release.zip')
    original = root/'released'
    original.mkdir()
    for name, data in files.items():
        (original/name).write_bytes(data)
    (original/'manifest.json').write_text(json.dumps(manifest))
    dep = fixture(root/'transition')
    # Only the test fixture may be passed to the original package.
    code = """
import sys, os
from pathlib import Path
os.listxattr=getattr(os,'listxattr',lambda *a,**k:[])
os.getxattr=getattr(os,'getxattr',lambda *a,**k:b'')
sys.path.insert(0,sys.argv[1])
import installer,persistent
dep=persistent.PersistentDeployment(Path(sys.argv[2]))
assert not dep.live and dep.root.parent == Path(sys.argv[1]).parent
data=installer.prepare(dep)
result=installer.apply(dep,data['plan'],data['backup'],accept_overlay=True)
assert not result['service_started']
assert dep.activate()['state']=='activated'
"""
    subprocess.run([sys.executable, '-I', '-B', '-c', code, str(original), str(dep.root)],
                   check=True, timeout=20)
    place(dep.root, alternate, retained=True)
    dep.path(core.CONFIG).unlink()
    reject(dep.activate, 'Firmware startup changed')
    rollback(dep, alternate)
    reinstall(dep, alternate, tree)


def transaction_suite(root):
    dep = fixture(root/'normal')
    manifest = json.loads((package/'manifest.json').read_text())
    denial = {'prohibited-offline-only':'Offline fixture required',
              'explicit-trial-only':'Live access requires the actual stock U1 root'}
    reject(lambda: persistent.PersistentDeployment(dep.root, live=True),
           denial[manifest['physical_installation_enabled']])
    assert identify(dep.root, installed=True) == version
    before = inventory(dep.root)
    for name in pins:
        dest = dep.path(installed_path(name))
        data = dest.read_bytes()
        dest.write_bytes(data+b'!')
        reject(lambda: identify(dep.root, installed=True), 'Unknown or mixed')
        reject(lambda: installer.prepare(dep, package), 'Unsupported')
        dest.write_bytes(data)
    for name in pins:
        if pins[name] != PROFILES[other][name]:
            dest = dep.path(installed_path(name))
            shutil.copy2(alternate/name, dest)
            reject(lambda: identify(dep.root, installed=True), 'Unknown or mixed')
            reject(lambda: installer.prepare(dep, package), 'Unsupported')
            shutil.copy2(tree/name, dest)
    assert inventory(dep.root) == before
    reviewed = installer.prepare(dep, package)
    swapped = 'usr/bin/gui'
    shutil.copy2(alternate/swapped, dep.path(swapped))
    reject(lambda: installer.apply(dep, reviewed['plan'], reviewed['backup'], package=package,
                                   accept_overlay=True), 'Unsupported')
    shutil.copy2(tree/swapped, dep.path(swapped))
    stage(dep)
    dep.path(core.CONFIG).unlink()
    for name in pins:
        path = dep.path(installed_path(name))
        data = path.read_bytes()
        path.write_bytes(data+b'!')
        reject(dep.activate, 'RFID stays off')
        assert not dep.path(core.CONFIG).exists()
        path.write_bytes(data)
    assert dep.activate()['state'] == 'activated'
    rollback(dep, tree)
    dep = fixture(root/'transition')
    stage(dep)
    place(dep.root, alternate, retained=True)
    dep.path(core.CONFIG).unlink()
    assert installer.status(dep)['state'] == 'firmware-changed-reinstall-requires-review'
    reject(dep.activate, 'Firmware startup changed')
    assert not dep.path(core.CONFIG).exists()
    rollback(dep, alternate)
    # Load the new firmware's package in another process to avoid reusing
    # installer globals or imports from the previous firmware.
    reinstall(dep, alternate, tree)
    for point in ['module','boot','companion:service']:
        dep = fixture(root/point)
        reject(lambda: stage(dep, point), 'Interrupted after boot wrapper' if point == 'boot' else 'Injected', RuntimeError)
        assert not dep.path(core.CONFIG).exists() and not dep.path(core.MODULE).exists()
        assert dep.path(core.MAIN).read_bytes() == calibration
        for service in SERVICES:
            assert dep.path(service).read_bytes() == (tree/service).read_bytes()


def reader_suite():
    extras = tree/core.EXTRAS
    fm_path = extras/'fm175xx_reader.py'
    spec = importlib.util.spec_from_file_location('stock_reader', fm_path)
    fm = importlib.util.module_from_spec(spec)
    fake = {name: ModuleType(name) for name in ('spidev','gpiod')}
    fake[spec.name] = fm
    with patch.dict(sys.modules, fake):
        spec.loader.exec_module(fm)
        reader = object.__new__(fm.FM175XXReader)
        p = '_FM175XXReader__'
        setattr(reader, p+'card_info_deal_cb', None)
        events = {}
        reactor = SimpleNamespace(NOW=0, NEVER=999, register_timer=lambda *a: 'timer',
                                  register_async_callback=lambda cb: cb(0))
        registry = {'fm175xx_reader': reader, 'webhooks': SimpleNamespace(register_endpoint=lambda *a: None)}
        for name in ('filament_detect','filament_parameters','print_task_config'):
            module = ModuleType(name)
            module.__file__ = str(extras/(name+'.py'))
            sys.modules[name] = module
            registry[name] = type('Consumer', (), {'__module__':name,
                '_filament_info_update':lambda self, ch, info, clear=False: info})()
        printer = SimpleNamespace(lookup_object=registry.get, get_reactor=lambda: reactor,
                                  register_event_handler=events.__setitem__)
        config = SimpleNamespace(get_printer=lambda: printer,
            getboolean=lambda key, default: (key+': True').encode() in core.ACTIVE,
            getfloat=lambda key, default, **kw: 2.0 if key == 'metadata_read_timeout' else default)
        owner = uid.TrackerUid(config)
        events['klippy:connect']()
        assert owner.state == 'attached', owner.reason
        assert owner.native_adapter.enabled and owner.native_adapter.intact()
        assert owner.uid_refresh and owner.uid_refresh.active, owner.uid_refresh_error
        events['klippy:ready']()
        assert owner.get_status()['state'] == 'ready'
        assert owner.driver_version == version.split('_')[0]
        fm.time = SimpleNamespace(sleep=lambda *a: None)
        writes = {}
        for n in ('rf_1_pin','rf_2_pin'):
            setattr(reader,p+n,SimpleNamespace(set_value=lambda x: None))
        setattr(reader,p+'register_write',writes.__setitem__)
        setattr(reader,p+'register_modify',lambda *a: None)
        channels = ('extra_ch_1','extra_ch_2','soc_ch_2','soc_ch_1')
        powers = ('low','medium','high','max')
        for ch, key in enumerate(channels):
            setattr(reader,key,ch)
            setattr(reader,key+'_rf_power_level',powers[ch])
            setattr(reader,key+'_rf_rx_gain',ch+1)
            setattr(reader,key+'_rf_rx_min_level',ch+3)
        for ch in range(4):
            writes.clear()
            getattr(reader,p+'select_channel')(ch)
            assert owner.bridge.local.channel == ch
            getattr(reader,p+'reader_a_init')()
            if hasattr(fm, 'FM175XX_RF_POWER_LEVEL_MAP'):
                assert (writes[fm.FM175XX_GSN_ON_REG],writes[fm.FM175XX_CW_GSP_REG]) == fm.FM175XX_RF_POWER_LEVEL_MAP[powers[ch]]
                assert writes[fm.FM175XX_RF_CFG_REG] == (ch+1)<<4
                assert writes[fm.FM175XX_RX_THRESHOLD_REG] == ((ch+3)<<4)|4
            else:
                assert writes[fm.FM175XX_RF_CFG_REG] == 0x60
                assert writes[fm.FM175XX_RX_THRESHOLD_REG] == 0x84
        events['klippy:disconnect']()
        assert not owner.bridge.active and not owner.uid_refresh.active and not owner.native_adapter.enabled


if len(sys.argv) == 5:
    root = Path(sys.argv[4]).resolve(strict=True)
    assert root.parent.parent == base.parent and root.parent.name.startswith('fixture-')
    assert root.name == 'transition' and identify(root, installed=True) == version
    dep = persistent.PersistentDeployment(root)
    assert dep.path(core.MAIN).read_bytes() == calibration
    archived = installer.archive_recovery(dep)
    assert archived['state'] == 'combined-recovery-archived'
    assert all(dep.path(n).is_dir() for n in archived['paths'])
    stage(dep)
    rollback(dep, tree)
    assert all(dep.path(n).is_dir() for n in archived['paths'])
    raise SystemExit(0)

with tempfile.TemporaryDirectory(dir=base.parent, prefix='fixture-') as tmp:
    transaction_suite(Path(tmp))
    reader_suite()
published = version.startswith('2.1.2.')
if published:
    with tempfile.TemporaryDirectory(dir=base.parent, prefix='fixture-') as tmp:
        published_upgrade(Path(tmp))
print(json.dumps(dict(profile=version, other=other, install_activate_rollback=True,
    offline_only=True, channel_count=4, native=True, idle_refresh=True, disconnect=True,
    changed_files_rejected=16, mixed_files_rejected=6, activation_guards=16, stale_plan_rejected=True,
    injected_failures_recovered=3, retained_after_switch='blocked and rolled back',
    archive_reinstall_rollback=True, warm_restart=True, published_upgrade_tested=published,
    hardware_verified=False)))

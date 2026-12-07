"""Isolated preview, same staged sources for native Mac/Windows builders."""
from datetime import datetime, timezone
from pathlib import Path
import json
import runpy
import sys

ROOT = Path(SPECPATH).parent
manifest = json.loads((ROOT / 'SOURCE-MANIFEST.json').read_text())
verify_manifest = runpy.run_path(str(ROOT / 'verify_staged.py'))['verify_manifest']
source_digest = verify_manifest(ROOT, manifest)
release = manifest.get('release', False)
app_name = manifest['application_name']
version = manifest['version']
release_version = version.partition('-')[0]
metadata = Path(workpath) / 'tracker_build.json'
metadata.parent.mkdir(parents=True, exist_ok=True)
metadata.write_text(json.dumps(dict(
    version=manifest['version'],
    source_sha256=source_digest,
    based_on_release_commit=manifest['based_on_release_commit'],
    built_at=datetime.now(timezone.utc).isoformat(),
    preview=not release,
    based_on_verified_source_sha256=manifest.get('based_on_verified_source_sha256'),
)))
datas = [(str(ROOT/'src'/n), '.') for n in ('tracker_uid_gui.html', 'tracker_user_ui.css', 'tracker_user_ui.js')]
datas += [(str(metadata), '.')]
datas += [(str(p), 'tracker_desktop_133') for p in (ROOT/'src/tracker_desktop_133').iterdir()
          if p.suffix in ('.html', '.css', '.js')]
datas += [(str(p), 'tracker_spoolmandb_data') for p in (ROOT/'src/tracker_spoolmandb_data').iterdir() if p.is_file()]
a = Analysis([str(ROOT/'src/tracker_app.py')], pathex=[str(ROOT/'src')], datas=datas,
    hiddenimports=['websocket'] + (['pystray._darwin'] if sys.platform == 'darwin' else
        ['pystray._win32', 'webview.platforms.winforms', 'webview.platforms.edgechromium']),
    excludes=['pytest','PyQt5','PyQt6','PySide2','PySide6'] + ([] if sys.platform == 'win32' else ['tkinter']), noarchive=False)
pyz = PYZ(a.pure)
version_options = {}
if sys.platform == 'win32' and release:
    from PyInstaller.utils.win32.versioninfo import VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct
    win_version = (*map(int, release_version.split('.')), 0)
    version_options['version'] = VSVersionInfo(ffi=FixedFileInfo(filevers=win_version,prodvers=win_version,mask=0x3f,flags=0,OS=0x40004,fileType=1,subtype=0,date=(0,0)),
        kids=[StringFileInfo([StringTable('040904B0',[StringStruct('FileVersion',version),StringStruct('ProductVersion',version),StringStruct('ProductName','Snapmaker Tracker')])]),VarFileInfo([VarStruct('Translation',[1033,1200])])])
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=app_name,
          console=False, strip=False, upx=False, **version_options)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name=app_name)
if sys.platform == 'darwin':
    app = BUNDLE(coll, name=app_name+'.app',
        bundle_identifier='app.snapmaker.tracker.v21.candidate' if release else 'app.snapmaker.tracker.rfid.preview', icon=str(ROOT/'packaging/AppIcon.icns'),
        version=release_version, info_plist={'LSUIElement': True, 'CFBundleVersion': release_version if release else '2.2.102',
        'CFBundleShortVersionString': manifest['version'], 'CFBundleDisplayName': 'Snapmaker Tracker' if release else 'Tracker RFID Preview'})

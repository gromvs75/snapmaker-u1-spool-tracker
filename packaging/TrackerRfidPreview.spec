"""Isolated preview, same staged sources for native Mac/Windows builders."""
from pathlib import Path
import json
import sys

ROOT = Path(SPECPATH).parent
manifest_path = ROOT/'SOURCE-MANIFEST.json'
if not manifest_path.exists():
    manifest_path = ROOT/'dev/labs/rfid_delivery/SOURCE-MANIFEST.json'
manifest = json.loads(manifest_path.read_text())
metadata = Path(workpath)/'tracker_build.json'
metadata.parent.mkdir(parents=True, exist_ok=True)
metadata.write_text(json.dumps(dict(commit=manifest['base_commit'],
    version=manifest['version'], dirty=True, built_at=None, preview=True)))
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
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='Snapmaker-Tracker-RFID-Preview',
          console=False, strip=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='Snapmaker-Tracker-RFID-Preview')
if sys.platform == 'darwin':
    app = BUNDLE(coll, name='Snapmaker-Tracker-RFID-Preview.app',
        bundle_identifier='app.snapmaker.tracker.rfid.preview', icon=str(ROOT/'packaging/AppIcon.icns'),
        version='2.1.2', info_plist={'LSUIElement': True, 'CFBundleVersion': '2.1.202',
        'CFBundleShortVersionString': manifest['version'], 'CFBundleDisplayName': 'Tracker RFID Preview'})

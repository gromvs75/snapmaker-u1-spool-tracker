"""Package a locally built 2.1 desktop app with the current guides; never publish."""
import argparse
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--app', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--platform', choices=['macOS', 'Windows'], default='macOS')
    args = parser.parse_args()
    app = args.app.resolve(strict=True)
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    name = 'Snapmaker-Tracker-2.1.1-' + ('Mac-arm64' if args.platform == 'macOS' else 'Windows-x64')
    stage = out / 'package' / name
    stage.mkdir(parents=True, exist_ok=False)
    if args.platform == 'macOS':
        subprocess.run(['ditto', str(app), str(stage / app.name)], check=True)
    else:
        shutil.copytree(app, stage / app.name)
    shutil.copy2(ROOT / 'LICENSE', stage / 'LICENSE.txt')
    shutil.copytree(ROOT / 'docs/licenses', stage / 'licenses')
    guides = stage / 'guides'
    guides.mkdir()
    for filename in ('Tracker-2.1.1-Guide-RU.md', 'Tracker-2.1.1-Guide-EN.md',
                     'spoolman-preview-ru.md', 'spoolman-preview-en.md'):
        shutil.copy2(ROOT / 'docs/guides' / filename, guides / filename)
    notes = (ROOT / 'docs/releases/2.1.1.md').read_text()
    notes = notes.replace('../guides/', 'guides/').replace(
        '../development/beta12-printer-validation-2026-11-29.md', 'beta12-printer-validation.md')
    (stage / 'RELEASE-NOTES.md').write_text(notes)
    shutil.copy2(ROOT / 'docs/development/beta12-printer-validation-2026-11-29.md',
                 stage / 'beta12-printer-validation.md')
    (stage / 'START-HERE.txt').write_text(
        'Snapmaker U1 Spool Tracker 2.1.1\n'
        'Стабильная версия на основе beta.12.\n'
        'Экспортируйте резервную копию и завершите beta.12 через «Выход».\n'
        'Mac: Snapmaker-Tracker.app. Windows: Snapmaker-Tracker/Snapmaker-Tracker.exe.\n'
        'Данные прежней 2.1 сохраняются.\n'
        'Инструкция: guides/Tracker-2.1.1-Guide-RU.md\n\n'
        'Stable version based on beta.12.\n'
        'Export a backup and quit the old Tracker before opening this version.\n'
        'Existing 2.1 data is retained. Use one Tracker per printer.\n'
        'Guide: guides/Tracker-2.1.1-Guide-EN.md\n'
        'Error/resume: simulator only. Windows on a physical U1: unverified.\n'
        'Windows: extract the entire folder; keep _internal next to the EXE.\n'
        'Windows requires Microsoft Edge WebView2 Runtime.\n'
        'macOS: ad-hoc signed, not notarized.\n')
    archive = out / (name + '.zip')
    if archive.exists():
        raise FileExistsError(archive)
    if args.platform == 'macOS':
        subprocess.run(['ditto', '-c', '-k', '--keepParent', str(stage), str(archive)], check=True)
    else:
        shutil.make_archive(str(archive.with_suffix('')), 'zip', stage.parent, stage.name)
    print(archive)


if __name__ == '__main__':
    main()

# Tracker RFID Preview — isolated development build

Version `2.1.2-rfid-preview.2`, based on verified Tracker 2.1.1 sources. This is
not a released replacement for 2.1.1. It uses its own empty profile named
`Snapmaker Tracker RFID Preview`. It does not install an RFID module on U1.

Complete new tags enter the library automatically; feeder evidence assigns
their existing card to a head. Known balances survive repeated reads. Blank tags
still need material and mass. Color is descriptive; identity is the UID.

The preview accepts a portable stable-version backup. Export a backup from the
stable app and quit it before testing with the same printer. Import a COPY into
the preview; never point the preview at the stable application's data directory.
Restored head assignments require fresh observations. The preview's backups are
not promised to import into 2.1.1; retain the original stable backup for rollback.

No printer connection starts automatically. Do not install an old RFID package
to try this preview: the GUI companion was withdrawn after a startup failure.
The currently restored stock U1 has no active Tracker RFID module.

## Native build from this staged source directory

Use Python 3.11 in a virtual environment on the target operating system:

```text
python -m pip install -r requirements-build.txt
python -B verify_staged.py
python -m PyInstaller --clean --noconfirm packaging/TrackerRfidPreview.spec
```

Mac output: `dist/Snapmaker-Tracker-RFID-Preview.app`.
Windows output: the WHOLE `dist/Snapmaker-Tracker-RFID-Preview` directory,
including `_internal`; do not distribute its EXE alone. WebView2 is required.
Windows GUI and physical U1 use of this packaged preview are unverified.

## Русский

Это отдельная тестовая сборка, а не обновление установленной 2.1.1. Она использует
свою пустую папку данных. Для теста можно импортировать копию резервного архива
из стабильного Tracker; исходную копию сохранить для возврата к 2.1.1. Новые
резервные копии preview не предназначены для обратного импорта в 2.1.1.
Программа не устанавливает модуль на принтер. Старый GUI-кандидат не использовать.
Windows GUI и работа этой упакованной сборки с физическим U1 ещё не проверены.

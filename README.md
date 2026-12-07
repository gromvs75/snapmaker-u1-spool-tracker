# Tracker RFID Preview — isolated development build

Version `2.2.1-rfid-preview.7`, based on verified Tracker 2.1.1 sources. This is
not a released replacement for 2.1.1. It uses its own empty profile named
`Snapmaker Tracker RFID Preview`. It does not install an RFID module on U1.

Complete new tags enter the library automatically; feeder evidence assigns
their existing card to a head. Known balances survive repeated reads. Blank tags
still need material and mass. Color is descriptive; identity is the UID.
Live polling updates library, head assignments and RFID status. Unsaved form
edits and open dialogs defer form replacement; connection status stays live.

The preview accepts a portable stable-version backup. Export a backup from the
stable app and quit it before testing with the same printer. Import a COPY into
the preview; never point the preview at the stable application's data directory.
Restored head assignments require fresh observations. The preview's backups are
not promised to import into 2.1.1; retain the original stable backup for rollback.

No printer connection starts automatically. Do not install an old RFID package
to try this preview: the GUI companion was withdrawn after a startup failure.
Printer module installation and recovery are separate procedures.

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
Windows GUI of this exact build remains unverified until its native acceptance
report passes. Earlier preview builds do not validate this artifact. A simulator
check does not replace the Windows tester's verification with a physical U1.
RFID auto-assignment was checked on a physical U1 with Mac preview.7, including
native Snapmaker metadata. The Windows tester uses their own spools and available
holders; no particular tag, UID, material, mass or head is required. This package
contains no preconfigured printer or spool database.

## Русский

Это отдельная тестовая сборка, а не обновление установленной 2.1.1. Она использует
свою пустую папку данных. Для теста можно импортировать копию резервного архива
из стабильного Tracker; исходную копию сохранить для возврата к 2.1.1. Новые
резервные копии preview не предназначены для обратного импорта в 2.1.1.
Программа не устанавливает модуль на принтер. Старый GUI-кандидат не использовать.
Windows GUI именно этой сборки считается проверенным только после успешного
отчёта её автоматической проверки. Проверка на симуляторе не заменяет проверку
тестировщиком на физическом U1. В Mac preview.7 на U1 проверено автоматическое
назначение, включая данные оригинальной метки Snapmaker. Тестировщик Windows
использует свои катушки и доступные держатели; определённые UID, материал, масса
или головка не требуются. Пакет не содержит настроенного принтера или базы катушек.

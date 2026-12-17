# Tracker RFID for Snapmaker U1 · 2.2.0 preview

[Download the RFID ZIP for stable 2.2.0](<https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/rfid-v0.9.0-dev4/Tracker-RFID-U1-0.9.0-dev4-FW2.2.0.zip>) · [English guide](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/rfid-v0.9.0-dev4/docs/guides/RFID-U1-2.2.0-EN.md) · [Инструкция на русском](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/rfid-v0.9.0-dev4/docs/guides/RFID-U1-2.2.0-RU.md)

### Choose your firmware

- **2.2.0.262_20261207151246** — use the attached module ZIP. It includes the installer, recovery tools, checksums and both guides. The automatic GitHub source archives are for developers.
- **2.1.2.159_20261110113009** — keep the [existing 2.1.2 module](<https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/Tracker-RFID-U1-2.2.1.zip>). No change is required.
- The [Tracker 2.2.7 desktop downloads](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v2.2.7) are unchanged.

### Before installing

This **preview** changes Klipper and display service startup and enables persistence of the entire system overlay. Read the matching guide first. Back up the printer and review the plan. After OTA, check for inactive recovery directories before reinstalling. Never mix firmware profiles. **Full rollback on 2.2.0 has only been tested offline. USB recovery for 2.2.0 is unverified. Do not use the 2.1.2 USB kit on 2.2.0.**

### What we checked

One physical U1 running stock 2.2.0 booted with the module. The menu, Wi-Fi and existing colors were preserved. Tracker 2.2.7 read an eSUN OpenTag on position 1 and an original Snapmaker tag on position 4. Positions 2 and 3 had filament without tags. After the first automatic refresh both showed no tag. All 16 automatic checks across four rounds completed without errors.

Four simultaneous tags, printing, installation from Windows and the Windows GUI were not tested in this run. The tested module is included byte for byte. Its internal ID is `0.9.0-dev4-dual-lab`. The original trial labels, base installer field `2.2.1` and `hardware_release_verified=false` remain in the manifest.

### По-русски

Это предварительный выпуск модуля для стабильной прошивки U1 **2.2.0.262**. Для **2.1.2** остаётся прежний пакет. На одном U1 проверили установку, перезагрузку, меню, Wi-Fi, чтение своей и оригинальной меток. Все 16 автоматических опросов прошли без ошибок. Катушки без меток сохранили свои цвета.

**Перед установкой прочитайте русскую инструкцию.** Меняется запуск служб и сохраняется весь системный слой overlay. Полный откат проверен на стенде. USB-восстановление для 2.2.0 пока не проверено. Комплект USB для 2.1.2 на этой прошивке использовать нельзя.

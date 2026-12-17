# Snapmaker U1 Spool Tracker 2.2.7

**[Get release 2.2.7](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v2.2.7) · [Read the illustrated guide](docs/guides/Tracker-2.2.1-Guide-EN.md)**

Tracker 2.2.7 suggests a spare spool that matches your slice and leaves enough filament for your safety reserve. You can search by storage location, check balances with scales and distinguish same-name spools by color in History.

[![Snapmaker U1 Spool Tracker for macOS and Windows showing filament balances for four print heads. The RFID module is a separate download.](docs/releases/assets/spool-tracker-cover-en.png)](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/latest)

Track filament, spool balances and print history across multiple Snapmaker U1 printers in one shared library. Manual tracking works without a printer module; NFC/RFID adds automatic spool discovery and assignment when the U1 confirms filament feeding. Spoolman is optional.

## IMPORTANT: THE RFID MODULE IS A SEPARATE DOWNLOAD

> [!IMPORTANT]
> Choose the module for your **exact stock firmware**. Tracker 2.2.7 for Mac and Windows does not install anything on your printer.
>
> **Snapmaker U1 Stable Firmware 2.2.0.262**<br>
> Use the [RFID module preview](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/rfid-v0.9.0-dev4). Installation, one reboot and automatic reading were checked on one U1. Full rollback was tested offline. USB recovery for 2.2.0 remains unverified. Read the [installation and recovery guide](docs/guides/RFID-U1-2.2.0-EN.md) first.
>
> **Snapmaker U1 Stable Firmware 2.1.2.159**<br>
> Keep the existing RFID module and USB recovery kit. Do not use either on 2.2.0.

## Downloads

| Download | Contents |
| --- | --- |
| [Mac — Apple Silicon (arm64)](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.7/Snapmaker-Tracker-2.2.7-Mac-arm64.zip) | Tracker application |
| [Windows — x64](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.7/Snapmaker-Tracker-2.2.7-Windows-x64.zip) | Tracker application; extract the entire folder, including `_internal` |
| **[RFID Preview for Snapmaker U1 Stable Firmware 2.2.0.262](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/rfid-v0.9.0-dev4/Tracker-RFID-U1-0.9.0-dev4-FW2.2.0.zip)** | [Checksums and verification](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/rfid-v0.9.0-dev4) · [English guide](docs/guides/RFID-U1-2.2.0-EN.md) · [Инструкция на русском](docs/guides/RFID-U1-2.2.0-RU.md) |
| **[RFID for Snapmaker U1 Stable Firmware 2.1.2.159](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/Tracker-RFID-U1-2.2.1.zip)** | Module, installation tools, full rollback tools and manuals |
| [Illustrated documentation](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/Tracker-2.2.1-Documentation.zip) | User guide and 2.1.2 installation and recovery guides. Open `index.html` |
| **[USB recovery kit for 2.1.2.159 only](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/U1-Stock-Recovery-2.1.2.159.zip)** | Log export, disabled recovery request, firmware checker and instructions |
| [Tracker SHA-256 checksums](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.7/SHA256SUMS.txt) | Verify the Mac and Windows ZIPs |
| [2.1.2 module and recovery SHA-256 checksums](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/SHA256SUMS.txt) | Verify the separate U1 files |

[Release notes, source archive and verification reports](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v2.2.7)

English is the primary public documentation language. **Russian, German, Ukrainian and Spanish** illustrated translations are included as supplements in the downloadable manuals. HTML and images work offline.

## Start here

1. **Back up Tracker and close the previous version before updating.** Version 2.2.7 uses your existing `Snapmaker Tracker 2.1` profile. Test profiles stay separate.
2. Follow the [illustrated English user guide](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/main/docs/guides/Tracker-2.2.1-Guide-EN.md) to add printers, connect and manage your library. Without the module, assign spools manually. With RFID, new programmed tags populate the library; known UIDs retain their balance and history.
3. For 2.2.0, use the [preview guide](docs/guides/RFID-U1-2.2.0-EN.md). For 2.1.2 only, read [installation, disabling and full rollback](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/v2.2.1/docs/guides/RFID-U1-Install-Rollback-EN.md) and prepare [USB recovery when menu and SSH are unavailable](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/v2.2.1/docs/guides/U1-stock-USB-recovery-EN.md) **before modifying the printer**.

Fully roll back the module before updating firmware. After an automatic update, check startup and any remaining recovery directories before reinstalling.

## Snapmaker Orca: plate numbers

In the **printer preset**, open **Machine G-code → Machine start G-code** and add this comment once, above the existing code:

```gcode
; TRACKER_BED_V1 = {plate_number}
```

Keep the semicolon and braces, save the preset, **select it in the current project and slice again**. Do not put this line in the process preset's Post-processing scripts field. A 3MF may supply a different preset. See the [illustrated user guide](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/main/docs/guides/Tracker-2.2.1-Guide-EN.md) for the full check.

## Everyday use and verification

Keep the computer awake and Tracker running and connected during accounting, including prints started from Snapmaker Space. Check History after printing. You can add up to 32 printers to one Tracker profile. Active printers share the library; RFID identifies a physical spool by UID, not by material or color. Spoolman links and usage delivery are configured separately.

Tracker 2.2.7 passed 113 automated tests. We checked startup on macOS and verified that an existing test profile retained its settings, spool balances, assignments and history after the update. The Mac app and the application code from the Windows ZIP passed the virtual U1 tests. The spare-spool workflow was tested on a physical Snapmaker U1. Native Windows startup and UI testing for 2.2.7 are still pending. Full rollback and reinstallation were verified on hardware for 2.1.2 only. See the [2.2.0 preview test results](docs/releases/rfid-v0.9.0-dev4.md). **Windows with a physical U1 and module installation from Windows remain unverified.** The Mac build is arm64 and ad-hoc signed, not Apple-notarized. See [validation and limitations](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/v2.2.1/docs/releases/2.2.1-validation-en.md).

## Project

Use the [v2.2.7 source tag](https://github.com/gromvs75/snapmaker-u1-spool-tracker/tree/v2.2.7) for the released code. Source lives in `src/`, tests in `tests/`, guides in `docs/`, packaging in `packaging/`, and simulators in `dev/`.

[Release history](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases) · [Report a problem](https://github.com/gromvs75/snapmaker-u1-spool-tracker/issues) · [MIT license](LICENSE)

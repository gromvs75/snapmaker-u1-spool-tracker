# Snapmaker U1 Spool Tracker 2.2.7

**[Get release 2.2.7](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v2.2.7) · [Read the illustrated guide](docs/guides/Tracker-2.2.1-Guide-EN.md)**

Tracker 2.2.7 suggests a spare spool that matches your slice and leaves enough filament for your safety reserve. You can search by storage location, check balances with scales and distinguish same-name spools by color in History.

[![Snapmaker U1 Spool Tracker for macOS and Windows showing filament balances for four print heads. The RFID module is a separate download.](docs/releases/assets/spool-tracker-cover-en.png)](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/latest)

Track filament, spool balances and print history across multiple Snapmaker U1 printers in one shared library. Manual tracking works without a printer module; NFC/RFID adds automatic spool discovery and assignment when the U1 confirms filament feeding. Spoolman is optional.

## IMPORTANT: THE RFID MODULE IS A SEPARATE DOWNLOAD

> [!WARNING]
> **The Tracker RFID module is incompatible with Snapmaker U1 Firmware 2.2.0 Beta (build 2.2.0.262).** Do not install this module on the beta. The current module supports stable firmware `2.1.2.159_20261110113009`.
>
> I publish RFID module releases only for stable Snapmaker firmware versions after verifying compatibility.

**The Mac and Windows application ZIPs DO NOT include the printer module. Installing Tracker does NOT install the module on your U1.**

For NFC/RFID, download the **separate module** below and follow its installation guide. Prepare USB recovery before installing it.

## Downloads

| Download | Contents |
| --- | --- |
| [Mac — Apple Silicon (arm64)](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.7/Snapmaker-Tracker-2.2.7-Mac-arm64.zip) | Tracker application |
| [Windows — x64](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.7/Snapmaker-Tracker-2.2.7-Windows-x64.zip) | Tracker application; extract the entire folder, including `_internal` |
| **[RFID printer module — separate download](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/Tracker-RFID-U1-2.2.1.zip)** | Module, installation tools, full rollback tools and manuals |
| [Illustrated documentation](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/Tracker-2.2.1-Documentation.zip) | User, installation, rollback and recovery guides; extract and open `index.html` |
| **[USB recovery kit — separate download](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/U1-Stock-Recovery-2.1.2.159.zip)** | Log export, disabled recovery request, firmware checker and instructions |
| [Tracker SHA-256 checksums](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.7/SHA256SUMS.txt) | Verify the Mac and Windows ZIPs |
| [Module and recovery SHA-256 checksums](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/SHA256SUMS.txt) | Verify the separate U1 files |

[Release notes, source archive and verification reports](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v2.2.7)

English is the primary public documentation language. **Russian, German, Ukrainian and Spanish** illustrated translations are included as supplements in the downloadable manuals. HTML and images work offline.

## Start here

1. **Back up Tracker and close the previous version before updating.** Version 2.2.7 uses your existing `Snapmaker Tracker 2.1` profile. Test profiles stay separate.
2. Follow the [illustrated English user guide](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/main/docs/guides/Tracker-2.2.1-Guide-EN.md) to add printers, connect and manage your library. Without the module, assign spools manually. With RFID, new programmed tags populate the library; known UIDs retain their balance and history.
3. For the optional module, read [installation, disabling and full rollback](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/v2.2.1/docs/guides/RFID-U1-Install-Rollback-EN.md) and prepare [USB recovery when menu and SSH are unavailable](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/v2.2.1/docs/guides/U1-stock-USB-recovery-EN.md) **before modifying the printer**.

The module was tested on **original Snapmaker U1 firmware `2.1.2.159_20261110113009`**. Extended firmware is not required. The recovery kit does not contain firmware: its guide links directly to the official Snapmaker download and explains verification. Fully roll back before an official firmware update; compatibility and module persistence after OTA are not guaranteed.


## Snapmaker Orca: plate numbers

In the **printer preset**, open **Machine G-code → Machine start G-code** and add this comment once, above the existing code:

```gcode
; TRACKER_BED_V1 = {plate_number}
```

Keep the semicolon and braces, save the preset, **select it in the current project and slice again**. Do not put this line in the process preset's Post-processing scripts field. A 3MF may supply a different preset. See the [illustrated user guide](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/main/docs/guides/Tracker-2.2.1-Guide-EN.md) for the full check.

## Everyday use and verification

Keep the computer awake and Tracker running and connected during accounting, including prints started from Snapmaker Space. Check History after printing. You can add up to 32 printers to one Tracker profile. Active printers share the library; RFID identifies a physical spool by UID, not by material or color. Spoolman links and usage delivery are configured separately.

Tracker 2.2.7 passed 113 automated tests. We checked startup on macOS and verified that an existing test profile retained its settings, spool balances, assignments and history after the update. The Mac app and the application code from the Windows ZIP passed the virtual U1 tests. The spare-spool workflow was tested on a physical Snapmaker U1. Native Windows startup and UI testing for 2.2.7 are still pending. The module was checked on one physical U1, including full rollback and reinstallation. **Windows with a physical U1 and module installation from Windows remain unverified.** The Mac build is arm64 and ad-hoc signed, not Apple-notarized. See [validation and limitations](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/v2.2.1/docs/releases/2.2.1-validation-en.md).

## Project

Use the [v2.2.7 source tag](https://github.com/gromvs75/snapmaker-u1-spool-tracker/tree/v2.2.7) for the released code. Source lives in `src/`, tests in `tests/`, guides in `docs/`, packaging in `packaging/`, and simulators in `dev/`.

[Release history](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases) · [Report a problem](https://github.com/gromvs75/snapmaker-u1-spool-tracker/issues) · [MIT license](LICENSE)

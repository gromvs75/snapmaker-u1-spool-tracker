# Tracker 2.2.1: spools, RFID and multiple printers

[U1 2.2.0 RFID preview](RFID-U1-2.2.0-EN.md) · [Install and remove the module on 2.1.2](RFID-U1-Install-Rollback-EN.md) · [USB emergency recovery for 2.1.2](U1-stock-USB-recovery-EN.md)

**Documentation prepared for Tracker 2.2.1.** Desktop and printer firmware version numbers are independent. Screenshots show the release preparation on an isolated simulator; example names, UIDs, holders and balances are not values you must reproduce. Download availability is determined by the published release assets.

## 1. Understand the two components

Tracker runs on your computer and keeps a library of physical spools, balances and usage history. The RFID module is a separate printer add-on. It reports tag UIDs and supported metadata and passes supported material parameters to the U1's native system. Installing the desktop application does not install the printer module.

This module was tested on **original Snapmaker U1 firmware `2.1.2.159_20261110113009`**. Extended firmware is not required. A similar firmware version number is not proof of compatibility.

| Configuration | Spool records and toolhead assignments | Usage accounting |
|---|---|---|
| No module, local library | Add a library record and assign it manually | Tracker's local database |
| No module, Spoolman | Link the record to the correct Spoolman entry; assign positions manually | Local accounting; server delivery depends on the selected mode |
| Module, local library | A new UID creates a record; confirmed feeder insertion assigns it | Tracker's database, identified by UID |
| Module and Spoolman | RFID identifies the physical library record; configure its Spoolman link separately | Local accounting and, when enabled, delivery to the linked server |

Spoolman does not replace the reader, and the module does not install a Spoolman server. Reading a UID does not mean a new server record has automatically been created.

## 2. Install the desktop application

Download the application for your computer from the [project releases page](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases). Select **2.2.1** and keep its documentation and module package together. If those assets are not present, the release has not been published yet; do not substitute an older module.

1. In your existing Tracker, create a backup through **Settings → Backup**. Keep the original file for returning to the earlier version.
2. Close the previous Tracker completely, including its tray process. Two instances must not account for the same printer independently.
3. **Mac (Apple Silicon):** extract the Mac arm64 ZIP and open `Snapmaker-Tracker.app`. Keep the old application until verification is complete. Intel Mac has not been separately verified. Apple notarization is not claimed; do not disable Gatekeeper globally.
4. **Windows (x64):** extract the entire ZIP, open the application folder and run `Snapmaker-Tracker.exe`. Keep `_internal` next to it. Microsoft Edge WebView2 Runtime is required. Windows automated tests and physical-printer results are separate; Windows with a physical U1 remains unverified until user results are recorded.
5. The release uses the existing **Snapmaker Tracker 2.1** profile. A separate RFID Preview profile is not imported automatically. Check that the library and balances are correct before connecting.
6. On first use, an empty library is normal. Continue with the connection and spool steps below. The package does not contain a preset printer or test spools.


## 3. Connect your first printer

1. Find the U1's IP address in its network settings. Your computer must be able to reach that network.
2. Select **Add printer** in Tracker. Enter a recognizable name and address. Use the actual Moonraker/web-proxy port; the verified stock configuration uses **80**.
3. Save settings and select **Test connection**.
4. Select **Connect printers** and confirm the list. Saving an address does not start the connection. In this version, connections are stopped after restarting the app; start them explicitly.
5. Wait for **Connected** in Overview. With no module, an RFID “no module” status is compatible with manual accounting.

If a browser reaches the U1 but another application cannot, check that application's macOS Privacy & Security → Local Network permission, then fully quit and reopen it. Chrome's permission does not grant access to Tracker or Orca. Do not reset the printer solely because one application cannot connect.

## 4. Read the Overview

![Overview: data sources and assigned spools](assets/tracker-221/overview-en.png)

Data sources shows the connection, active toolhead, RFID and Spoolman. The cards below represent T0–T3. Material names and balances may come from saved library records, while sensors and RFID come from the printer.

- **LIVE:** received through the current connection. The time is the age of that observation. Periodic RFID readings can be older than the latest printer status.
- **CACHED:** a saved library record or last available observation. This does not mean its balance has been lost.
- **MANUAL:** information supplied by the user, such as a manual assignment or integration setting.
- **“—”** for time: the change time was not recorded; it does not mean zero seconds.

Hover over a badge for its source. The header's RFID count includes readable tags already registered in the library. An unknown active toolhead while idle is possible: a spool's presence and participation in the current print are different facts.

## 5. Add a spool without a tag

![Spool library](assets/tracker-221/library-en.png)

Open **Spools → Library → Add**. Enter a name, material, visual color and starting balance. For a partially used spool, enter the balance you want to use as the starting point. Weight means filament alone, excluding the empty spool.

Open **Toolheads T0–T3**, select the library record for its toolhead, and choose **Confirm positions**. **Add and assign** combines these steps for an untagged spool. A dropdown selection marked as unsaved is not yet an assignment. Confirmation requires the correct connected, idle printer.

| U1 holder / feeder | Tracker toolhead |
|---|---|
| #1 | T0 |
| #2 | T1 |
| #3 | T2 |
| #4 | T3 |

## 6. Use RFID

![Recognized spool assigned to T1](assets/tracker-221/heads-en.png)

The installed module must be available to Tracker. Place the tag at the reader for its holder, keeping loose unrelated tags away.

**New UID with complete metadata:** a library record appears automatically. Supported manufacturer, material, variant, color and starting mass come from the tag. A new tag containing 1000 g starts at 1000 g; edit the record if needed. Do not create another record through Add and assign.

**New UID with missing required metadata:** one **New spool** record is retained. Use **Review details** to enter material and starting balance once. **Later** keeps the record without inventing missing values. If several new spools arrive, they appear as separate library entries; review incomplete entries in turn.

**Known UID:** Tracker keeps the existing record, balance and history. Reading a nominal 1000 g again does not overwrite a saved 750 g balance.

**Automatic assignment:** a tag near the antenna is enough for discovery and library creation. Assignment occurs when the U1 confirms filament insertion by the corresponding feeder. Nozzle heating or extrusion is not required for assignment. Once the feeder is confirmed empty, the assignment is cleared while the record and balance remain.

UID identifies the spool. Material and color are not substitutes for identity. When moving a spool between holders, use fresh tag and feeder observations. If a conflict appears, check the physical arrangement rather than creating a duplicate.

## 7. Program a tag with a phone

Original Snapmaker tags do not need to be programmed using this procedure.
Tracker retrieves their decoded fields from the stock
U1 API and associates them with the current UID on the same holder. The card
uses the brand, material and variant; color and nominal mass are filled when
provided. Nominal mass is not assumed to be 1000 g. The actual manufacturer is
retained separately from the brand. Known UIDs keep their accounted balance.
Unavailable metadata does not prove that the tag itself is empty.

The tested configuration used an **OpenTag3D** record written with NFC Tools on Android. TagInfo can read the UID and contents; it is not the writing step. Compatibility depends on the tag type and writable capacity. The example record occupies 248 bytes; capacity must also accommodate NDEF overhead. A phone's ability to read a tag does not by itself prove U1 compatibility.

1. In NFC Tools, select Write → Add a record → 3D printing and choose **OpenTag3D**.
2. Enter the actual manufacturer, material and variant. PETG and Basic, for example, are separate fields.
3. Choose a visual color. A HEX value may be stored internally; matching that value is not how you identify or assign a spool.
4. Enter diameter, density and temperatures from the manufacturer for that exact filament. Do not leave PLA defaults for another material.
5. For a new full spool, enter its nominal filament mass. Tracker keeps subsequent balances for known UIDs.
6. Write, then read the tag again. Check UID, manufacturer, material, color and mass. Do not permanently lock a test tag.
7. Attach the tag to the matching spool at the reader position. Check its details in Tracker before normal U1 feeding.

The native U1 screen displays supported material and color. A manufacturer in the record does not imply a separate manufacturer field on the printer screen; Tracker shows the decoded brand and variant. The module runs on the printer and can recognize material during feeding while Tracker is closed. Usage accounting still requires Tracker to run.

The color control uses a small visual swatch and a picker. “Color not specified” is different from gray. Tracker does not write the remaining balance back to the NFC tag after printing: that balance belongs to the UID's database record. Rewriting the tag is not a way to reset tracked usage.

## 8. Multiple printers, one library

Use Add printer for additional printers and select one in the top selector. Names and addresses are separate; **all printers in the same Tracker profile share one spool library**. A physical spool retains its record, balance and history when moved to another printer. Do not create a second record merely because the U1 changed.

Unload normally before moving a spool. On the destination printer, wait for fresh data or confirm the assignment manually for an untagged spool. A shared local library does not automatically synchronize independent computers. Putting an active SQLite database in a cloud-synchronized folder is not a backup procedure.

## 9. Spoolman

Install Spoolman separately. In **Settings → Spoolman**, enter the server address and begin with catalog reading. Link the physical spool's record to the correct entry on that server. Check names and balances before enabling usage delivery.

Read-only mode does not send usage. When delivery is enabled, one Tracker should own delivery for each printer; independent senders can debit the same print independently. After the first print, refresh the catalog and compare history and server balance. Do not repeat a debit manually merely because a screen update is delayed.

For an RFID spool already assigned by feeder detection, select the matching Spoolman entry and that toolhead in **Settings → Spoolman**. The link is added to the existing UID card: its identity, name, local balance and history are retained. Catalog refreshes do not reset this UID card to the server's balance. Separate records are not merged by material or color; an entry already linked to another local record is rejected.

Usage delivery targets the supported Spoolman **0.27.1** API. Enable delivery, then review and confirm the queued usage operation. Read-only mode never writes. If the server may have applied the debit but the reply is lost, the operation becomes **uncertain** and is not automatically repeated. Check the server and resolve that operation before sending again; do not approve a second manual debit for the same print.

This path passed isolated tests with real HTTP requests, including a lost response and repeated confirmation, on Mac and Windows. The HTTP server in those tests is a protocol simulator, not a physical printer or a separate upstream Spoolman deployment. See the validation notes for the exact scope.

## Snapmaker Orca: add plate numbers for Tracker

Do this once in each **printer preset** used for local slicing forecasts, with or without the RFID module.

1. In Snapmaker Orca, open the edit button next to the selected **printer preset**.
2. Open **Machine G-code → Machine start G-code**. Add this line **at the very top**, above the existing start code:

```gcode
; TRACKER_BED_V1 = {plate_number}
```

3. Keep the leading semicolon and braces exactly as shown. Add the comment once; do not delete the existing start code. **This is not the process preset's Post-processing scripts field.** Orca substitutes the plate number during slicing.
4. Save the edited preset, for example as **Snapmaker U1 · Tracker**, and **select it in the current project**. A 3MF can carry its own settings, so check the selected preset after opening a project.
5. **Slice again.** Already generated G-code is not updated when you edit a preset. In **Tracker → Overview → Slice forecast**, compare the plate number and grams with Orca. Starting a print is not necessary for this check.

If the plate remains unknown, export the newly sliced G-code and look near its start for a substituted line such as `; TRACKER_BED_V1 = 02`, rather than the literal `{plate_number}`. Check the active preset and slice again. This comment identifies a plate; it does not identify a spool or replace RFID/UID assignment. A print started from Snapmaker Space does not require adding this comment to the downloaded file.

## 10. Printing, history and backups

Before printing, check the selected printer, connection, assignments and balances. Keep Tracker running for accounting. After printing, inspect History rather than relying only on the slicer's forecast: prediction and actual usage may differ. Resolve a print marked for review before manually changing balances to avoid double debit.

Plate numbers and Snapmaker Orca forecast setup are covered in the [slicing and accounting guide](Tracker-2.1-Beta-Guide-EN.md). That guide belongs to the preceding version: use its slicer-profile instructions, but select executable paths for the build you actually installed.

Use **Settings → Backup** before updating and after major library changes. Restoration preserves records and history, but does not prove that filament is physically loaded. Reconnect and verify assignments afterwards. To return to an earlier application, restore its original backup instead of opening a newer database with old software without validation.

## 11. Troubleshooting

| Symptom | Check |
|---|---|
| Library record exists, toolhead empty | Confirm feeder insertion, current connection and completed metadata; hanging a spool alone does not assign it |
| Unknown balance on a blank new tag | Enter the starting balance through Review details; do not duplicate a previously known UID |
| Printer connected, RFID unavailable | Verify a compatible module is installed and running; manual accounting works without it |
| Unsaved dropdown choice | Confirm manual positions for the correct connected printer |
| Color missing | Choose a visual color; unknown and gray are distinct |
| RFID unavailable after firmware update | Recheck compatibility before restoring old system files |
| Printer screen/network repeatedly restarts | Stop testing; use [SSH rollback](RFID-U1-Install-Rollback-EN.md) or [USB recovery](U1-stock-USB-recovery-EN.md) |

The [release validation notes](../releases/2.2.1-validation-en.md) list completed checks and remaining limitations. Successful installation on one U1 is not a guarantee for every firmware or configuration.

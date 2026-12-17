# Recovering a Snapmaker U1 by USB when the menu and SSH are unavailable

> This recovery kit is for 2.1.2 only. Do not use it on U1 2.2.0.

Translations are included in the downloadable documentation bundle.

This procedure reinstalls **original Snapmaker firmware** without opening the
printer or using a Linux computer. It is intended for a software failure where
the screen repeatedly restarts, the menu is unusable, and normal SSH rollback
cannot be reached. Do not run it on a healthy printer.

**Compatibility:** use this guide only for a Snapmaker U1 running official
**2.1.2.159_20261110113009**, the firmware version on which this method was tested.
This is a Tracker project guide, **not a Snapmaker-published emergency recovery
procedure**. Do not use these files with other firmware versions, Extended
firmware or other printer models without a separate compatibility check.
The menu and SSH are not required, but the printer's internal USB service must run.

Reinstallation updates system software and controllers. Settings may be reset
and calibration may be required. Save an available backup first. Never restore
another printer's settings or memory partitions onto yours.

![USB files and activation](assets/tracker-221/usb-files-en.svg)

## 1. Downloads and equipment

- [Official U1 2.1.2.159 firmware — direct Snapmaker download](https://public.resource.snapmaker.com/firmware/U1/U1_2.1.2.159_20261110113009_upgrade.bin).
- [Snapmaker release page](https://wiki.snapmaker.com/en/snapmaker_u1/firmware/release_notes/v212).
- Project kit `U1-Stock-Recovery-2.1.2.159.zip`: guides in five languages, ready-made request
  files and a firmware checker. The firmware itself is not included.
  **Document status: the kit is prepared locally, not yet published as a GitHub
  Release. Its download link will be added when published.**

Use a reliable **USB-A** flash drive and a Mac or Windows computer. The tested
configuration is a 32 GB drive formatted FAT32. A drive that fails to retain written files is
unsuitable. Formatting erases files: back up your files and identify the correct
drive first. See [Snapmaker's update-failure guidance](https://wiki.snapmaker.com/en/snapmaker_u1/troubleshooting/firmware-update-failed).

## 2. Verify the firmware download

Filename: `U1_2.1.2.159_20261110113009_upgrade.bin`.
Size: **217,567,786 bytes**. SHA-256:

```text
9c50d511014937a07c0e9778fccfe36fbd3ad8c33f07877fa23b3227d75ca566
```

This checksum was calculated by the Tracker project for the specified firmware
file. It is not a digital signature or a manufacturer-published checksum.

On Mac, open Terminal, type `shasum -a 256 ` with a trailing space, drag the
downloaded `.bin` into the window and press Enter. On Windows, open PowerShell
and substitute your file's actual path:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath 'C:\Users\YOUR_NAME\Downloads\U1_2.1.2.159_20261110113009_upgrade.bin'
```

Compare all 64 characters. Do not proceed if they differ; download again.
The optional `verify_firmware.py` needs Python 3 and only reads the specified file.

## 3. Check the USB service and save a log first

This step **does not flash firmware**. Extract the kit on your computer. Copy
the `.maintenance` folder inside `USB-LOGS` directly to the flash drive root.
Do not substitute copying the outer `USB-LOGS` folder.

Mac hides dot-prefixed folders: press **⌘⇧.** in Finder. On Windows, show hidden
items and filename extensions. The file must be `export_log.json`, not
`export_log.json.txt`.

```text
Flash drive/
└── .maintenance/
    └── export_log.json
```

1. Safely eject the drive from the computer; leave it out of U1 for now.
2. Turn U1 on. If already on in the failed state, another power cycle is not
   required for this step. After the screen with the Wi-Fi top bar appears,
   wait **two more minutes** without opening the menu.
3. Insert the drive into the rear USB-A port. Wait **five minutes** for log export.
   Do not use this waiting period as a deadline for firmware installation.
4. If the drive has a write indicator, wait for activity to finish. Return the
   drive to the computer and look for a new `LOGS_MAINTENANCE_*.tar.gz` archive.
5. Copy the archive to your computer. It can contain private information: do not
   post it in a public GitHub Issue. Keep the complete archive for support;
   you do not need to extract it to continue recovery.

If no archive appears, **do not proceed blindly to flashing**. Check folder
nesting, filenames and whether files survive unplugging/reconnecting the drive.
A missing archive does not prove the printer is irreparable, but does not
confirm that this route is working. Retain the symptoms for Snapmaker support.

## 4. Prepare the recovery drive

Remove only `.maintenance/export_log.json` from the drive; keep the saved log.
Copy these two files into `.maintenance`:

- the verified firmware `.bin` from Snapmaker;
- `firmware_upgrade.json.disabled` from the kit's `USB-RECOVERY/.maintenance`.

Verify the checksum of **the .bin copy on the drive** using the same command.
Safely eject, reconnect to the computer and check it again to verify persistence.

When ready to reinstall, rename `firmware_upgrade.json.disabled` to
**`firmware_upgrade.json`**. Its content is prepared; no editing is needed.

```text
Flash drive/
└── .maintenance/
    ├── firmware_upgrade.json
    └── U1_2.1.2.159_20261110113009_upgrade.bin
```

The JSON contains:

```json
{"action":"firmware_upgrade","params":{"filepath":"U1_2.1.2.159_20261110113009_upgrade.bin"}}
```

**The drive is now active:** insertion into a running USB service may start
flashing without an on-screen confirmation. Do not insert it into another printer.

## 5. Run recovery

1. Safely eject the prepared drive from the computer.
2. U1 must be on, not printing or heating. As for log export, wait for the screen
   with the top bar, then two more minutes. Do not open the menu.
3. Insert the drive into the rear USB-A port. Leave the controls alone.
4. **Do not remove the drive or interrupt power during the update.** Wait for
   the automatic reboot and a stable home screen. Then check that the menu
   responds to touch.

Flickering stopping alone does not prove completion. If the state is unclear,
the home screen does not stabilize or an error is shown, do not start another
flashing cycle or interrupt possible writes on an arbitrary timer. Record the
screen and contact Snapmaker with the firmware version and saved log.
This route does not recover a broken bootloader or a non-running USB service.

## 6. Disable the request after successful recovery

Once the update and automatic reboot have completed, the home screen is stable
and the menu works, remove the drive and connect it to the computer. Rename
`.maintenance/firmware_upgrade.json` back to **`firmware_upgrade.json.disabled`**.
Verify that the active filename no longer exists. Keep the `.bin` for storage.

Do not assume U1 deletes the request automatically. Do not leave an active
recovery drive inserted for normal use.

## 7. Check the result

1. **Check the screen and menu.** Open settings and return to the home screen.
   The menu should respond to touch, and the screen should stay stable without
   repeatedly showing the startup screen. Check for any startup error messages.
2. **Check the version.** Find the firmware version in printer information and
   compare it with the installed package: **2.1.2.159_20261110113009**.
3. **Check the network.** Open network settings. If the saved connection did not
   return, select your Wi-Fi network and reconnect. Make sure the connection
   stays active and note the current IP address; it may have changed.
4. **Check access from your computer.** If you use U1's web interface, open it
   at the current IP address. Check that the printer reports `ready` and no errors.
5. **Check settings before printing.** Make sure the settings you need are still
   present. If the printer requests calibration, complete its normal calibration
   procedure. Supervise a small first print after recovery.

If the screen keeps restarting, the network repeatedly disconnects or a startup
error remains, do not consider recovery complete. Record the error message and
firmware version, and contact Snapmaker support with the saved log. Do not
reinstall add-on modules until the cause is understood and their compatibility
with the installed firmware has been checked.

If you use SSH, it may report a changed printer host key after reinstallation.
First establish that the IP belongs to your U1; do not disable host-key checking
globally.

## If the menu works

For ordinary updates, use [Snapmaker's firmware update procedure](https://wiki.snapmaker.com/en/snapmaker_u1/firmware_update_procedure).
Emergency recovery is not a routine prerequisite for Tracker installation.

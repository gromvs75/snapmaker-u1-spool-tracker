# RFID on original U1 firmware: installation, disabling and full rollback

> This guide applies to U1 2.1.2 only. For stable 2.2.0, use the [separate preview and guide](RFID-U1-2.2.0-EN.md).

[User guide](Tracker-2.2.1-Guide-EN.md) · [Recovery without menu or SSH](U1-stock-USB-recovery-EN.md)

The module package accompanies **Tracker 2.2.1**. Download it from the matching release assets when available; the presence of this guide does not establish publication. Its unchanged module was physically tested on original U1 firmware **2.1.2.159_20261110113009**: installation, tag reading, assignment on feeding, full rollback and reinstallation. This does not establish compatibility with other firmware. Installation from Windows onto a physical U1 has not been separately verified.

![Installation and full rollback](assets/tracker-221/module-lifecycle-en.svg)

## 1. Prepare recovery before installation

You need an idle U1 with heating off, Root Access/SSH and your printer password, a computer with Python 3.11+ and OpenSSH, and a **working USB-A drive whose writes have been verified**. Close your normal Tracker. Enable Root Access using the stock procedure for your firmware. Do not use another printer's password or backup.

First obtain the recovery kit and original firmware using the [USB guide](U1-stock-USB-recovery-EN.md). Check the firmware hash and the copy on the drive after reconnecting it. Keep the firmware request **`.disabled`**, outside the printer. Normal installation does not require activating the emergency request.

The installer's backup covers configuration and system overlay changes; it is **not a full disk image**. It cannot replace USB recovery when both menu and SSH are unavailable. Backups can contain network settings; store them privately.

## 2. Open the extracted kit

The kit contains `module/`, `tools/`, `docs/`, `PACKAGE-SHA256.json` and `verify_bundle.py`. Do not edit `module/`. Internal `rfid-211` names and `0.9.0-dev3-refresh-lab` are retained for rollback compatibility; they are not the printer firmware version. Nested TRIAL documents are frozen trial records; current results are recorded outside the module in `HARDWARE-ACCEPTANCE.json`.

Open Terminal in the extracted folder and verify tools and contents:

```sh
python3 --version
ssh -V
python3 -I -B verify_bundle.py
python3 -I -B module/verify_package.py
```

On Windows, open PowerShell in that folder and substitute `py -3.11` for `python3`. Paths such as `module/manage.py` work there too. Run each command below as one line; do not copy terminal prompts. Install Python/OpenSSH using their normal installation methods if missing.

## 3. Verify the address and SSH

Replace `192.168.1.50` throughout with **the IP shown on your U1**:

```sh
ssh -o StrictHostKeyChecking=ask -o HostKeyAlgorithms=ssh-ed25519 root@192.168.1.50 true
```

On first connection, SSH displays the device key. Accept only after checking that the destination is your printer. Enter the password in Terminal; typed characters are not displayed. Do not place the password in command arguments or disable host-key checking.

If the key changes after reflashing, first confirm the IP and device. Back up your `known_hosts`, remove **only that IP's entry** with `ssh-keygen -R 192.168.1.50`, and reconnect to check the new key. Do not clear the entire trust file. An existing separate trusted file can be supplied with `--known-hosts PATH` to manage/audit/finish_rollback.

## 4. Prepare the plan and backup

```sh
python3 -I -B module/manage.py prepare --host 192.168.1.50 --output ./rfid-backups
```

Success returns `state: prepared`, paths for `plan` and `backup`, a verified file count and proposed changes. Keep the two files together without editing JSON. File counts depend on the printer; they need not match another user's example.

The module adds `tracker_uid.py`, enables it in `printer.cfg`, changes `S60klipper` and `S90lmd` startup, and adds `/oem/.debug`, independent recovery files and supervision support. It retains the whole system upper overlay across boots, not just the RFID file. It does not replace the `/usr/bin/gui` executable.

For `review-required`, incompatible files, a busy printer or unexpected changes, **do not edit the checks to bypass them**. Save the message and stop. If a previous recovery directory remains, complete and verify that installation's rollback first. `archive-recovery` is for an already verified removal, not bypassing an active installation.

## 5. Install the prepared plan

Substitute the exact `plan` path returned in step 4:

```sh
python3 -I -B module/manage.py install --host 192.168.1.50 --plan "./rfid-backups/rfid-plan-YYYYMMDD-HHMMSSZ-ID/plan.json" --accept-overlay-persistence
```

Windows example:

```powershell
py -3.11 module/manage.py install --host 192.168.1.50 --plan ".\rfid-backups\rfid-plan-YYYYMMDD-HHMMSSZ-ID\plan.json" --accept-overlay-persistence
```

Expect **`trial-staged-pending-reboot`**, `service_started: false`, `reboot_required: true`. Installation does not restart services, heat or move the printer. Save the returned `recovery_command` in a text file on your computer; it works without the original installer archive.

Only after successful staging, with the printer idle and cold, restart the U1 normally. Do not restart during writing or after an unexplained installation error.

## 6. Check the first boot

The menu should respond, Wi-Fi should connect and the boot screen should not cycle. Record the current IP if it changed.

```sh
python3 -I -B module/manage.py status --host 192.168.1.50
python3 -I -B tools/audit.py --boot-diagnostics --host 192.168.1.50 --output ./rfid-backups/after-install
```

`module_present` proves only a file on disk. `enabled-for-next-start` describes the next start, not current execution. Check `phase: ready`, `rfid: true`, matching current boot ID and Klippy process, and no fallback/errors. Then connect Tracker: the RFID channel should be ready, a UID should be read and observation ages should update. Tag presence alone does not establish filament feeding; see the user guide for assignment rules.

**Stop the test** if the menu slows, Wi-Fi repeatedly disconnects or Klipper reports a startup error. Use rollback below, or the USB guide if SSH is unavailable. Absence of bottom diagnostic text was verified for this module but does not independently prove all services are healthy.

## 7. Disable temporarily

With the printer idle:

```sh
python3 -I -B module/manage.py disable --host 192.168.1.50
```

This disables the module **for the next start**; it does not unload the running Klippy module. After success, restart the idle printer. Files, backups and overlay persistence remain. This is **not full rollback**.

## 8. Remove completely

Stop Tracker, finish printing and turn heating off. First remove the module-owned changes:

```sh
python3 -I -B module/manage.py rollback --host 192.168.1.50
```

Without the original kit, use the independent recovery command saved during installation. For this package:

```sh
ssh -t root@192.168.1.50 '/usr/bin/python3 -I -B /oem/printer_data/tracker-rfid-211-recovery/recover.py rollback --root / --live'
```

These are alternatives for the same step; do not run both consecutively. Expect **`rfid-removed-persistence-retained`**. RFID is removed from disk, but the running process has not been replaced and overlay persistence remains for inspection of unrelated changes. This is not yet a complete stock boot.

Save a fresh review and backup:

```sh
python3 -I -B tools/audit.py --rollback-review --host 192.168.1.50 --output ./rfid-backups/rollback
```

Verify zero read errors, restored stock startup files and removed RFID activation. `upper_changes` lists upper-layer changes. Restoring stock boot policy clears this layer on the next boot. It may contain network settings, logs and changes from other software. **If you cannot identify these changes, do not continue:** retain the report privately and review it before clearing the layer. Zero read errors means data collection succeeded, not permission to discard unrelated modifications.

After review, use the exact `rollback-review-…json` path:

```sh
python3 -I -B tools/finish_rollback.py --host 192.168.1.50 --review "./rfid-backups/rollback/rollback-review-YYYYMMDD-HHMMSSZ.json" --accept-network-reconnect
```

Expect **`stock-boot-policy-restored`**, `reboot_required: true`. The tool saves another verified backup before restoring policy. It does not delete the live overlay or restart services. If changes occurred after review, collect and inspect a new report; do not disable the guard.

Restart the idle printer. Wi-Fi may require entering its password again. Check menu, network and readiness. Verify stock files:

```sh
python3 -I -B tools/verify_stock_recovery.py --host 192.168.1.50 --stock-manifest tools/stock-hashes.json --output ./rfid-backups/stock-check
```

This audit uses a separate `known_hosts-recovered-u1` in its output directory and may ask you to trust the host key. Verify the device as in step 3. Complete results include **14/14** stock file matches, no read errors, no RFID module/activation or `/oem/.debug`, no module inclusion in config, and one stock Klippy without `tracker_uid` or unexpected preload. Inactive recovery archives may remain as a precaution; their existence does not mean the module is running. User settings need not match another printer byte for byte.

## 9. If menu and SSH are unavailable

A Terminal command cannot reach a printer without a working connection. Follow the separate [USB recovery guide](U1-stock-USB-recovery-EN.md): export logs, prepare verified official firmware, then deliberately activate the recovery request. It does not require a working menu or SSH, but does require the printer's USB service. Do not repeat flashing blindly if USB operation is unconfirmed.

## 10. Official firmware updates

Fully remove the module using section 8 and verify a stock boot before an official update. Follow [Snapmaker's update procedure](https://wiki.snapmaker.com/en/snapmaker_u1/firmware_update_procedure). Afterwards, check menu, Wi-Fi and printing without the module first.

An update may replace module files and startup behavior. Survival across OTA is **not guaranteed**. Installer compatibility checks reject unknown files; they prevent blind application but cannot guarantee boot recovery under every failure. Do not install an old module package on new firmware until compatibility is published. Once confirmed, create a fresh backup and plan; a plan from the old firmware is not reusable.

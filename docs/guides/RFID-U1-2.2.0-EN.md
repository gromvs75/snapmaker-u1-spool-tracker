# U1 RFID preview for stable firmware 2.2.0

Only for **2.2.0.262_20261207151246**. [Download the module](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/rfid-v0.9.0-dev4/Tracker-RFID-U1-0.9.0-dev4-FW2.2.0.zip). On 2.1.2.159 use the [previous package](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v2.2.1). Never mix files from different builds.

**Read through recovery before you start.** This changes printer.cfg and startup of Klipper and the display service. /oem/.debug keeps the entire system overlay across boots. One physical U1 passed installation and one reboot. Full removal was rehearsed offline. USB recovery for 2.2.0 remains unverified. The old 2.1.2 recovery kit is for 2.1.2 only. If you cannot recover the printer without the menu or SSH, defer installation. Contact Snapmaker support if both are unavailable.

## 1. Before installation

Close Tracker. Keep the printer idle and cold with an empty queue. Back up your settings. Use Python 3.11+, OpenSSH and stock Root Access on a trusted network. Extract the entire ZIP. Compare its SHA-256 with the release checksum. Run commands from the extracted folder. Replace 192.0.2.10 with your printer address throughout. On Windows use py -3.11 in place of python3. Installation from Windows remains unverified.

Verify the SSH fingerprint independently before accepting a new key. Stop on any mismatch. Enter the password only at the SSH prompt. Keep backups and reports private.

```sh
python3 -I -B module/verify_package.py
ssh -o HostKeyAlgorithms=ssh-ed25519 root@192.0.2.10 exit
python3 -I -B module/manage.py status --host 192.0.2.10
```

After an OTA update, check the firmware, both startup files and the live printer before proceeding. Only if stock startup is confirmed, no RFID module or activation remains, persistence is back to stock and inactive recovery directories remain, archive those directories with the optional command below. Skip it on a clean printer. Stop if anything is active or uncertain. Never bypass a refused check.

```sh
python3 -I -B module/manage.py archive-recovery --host 192.0.2.10
```

## 2. Back up and review

```sh
python3 -I -B module/manage.py prepare --host 192.0.2.10 --output ./rfid-backups
```

Expect prepared. Keep plan.json and the verified backup together. Review all proposed changes including S60klipper, S90lmd, persistence and recovery. Stop on review-required or unexpected changes. Use the actual path returned in the plan field. Only proceed if you accept persistence of the entire overlay.

```sh
python3 -I -B module/manage.py install --host 192.0.2.10 --plan "PATH/plan.json" --accept-overlay-persistence
```

Save recovery_command. Only after trial-staged-pending-reboot with service_started false and reboot_required true, reboot the idle U1 normally. Never repeat an interrupted installation blindly.

## 3. Check startup

```sh
python3 -I -B module/manage.py status --host 192.0.2.10
python3 -I -B tools/audit.py --boot-diagnostics --host 192.0.2.10 --output ./rfid-backups/boot
```

Check the menu, Wi-Fi and Klipper. Match the startup journal to the current boot ID and Klippy PID. Expect phase ready, rfid true and no fallback. If any check fails, stop and review recovery. Connect Tracker and allow about 70 seconds for all four positions to refresh while idle. An untagged position can initially report unreadable. A nearby tag alone does not confirm feeding.

## 4. Disable or remove

Close Tracker. Keep the printer idle with heating off. For temporary disabling only, run the following command and reboot after success. This leaves files and persistence in place.

```sh
python3 -I -B module/manage.py disable --host 192.0.2.10
```

For removal, including before updating firmware, start here. If the kit is unavailable, the saved recovery_command on the printer replaces the first command. Run only one removal method. Expect rfid-removed-persistence-retained before requesting the review.

```sh
python3 -I -B module/manage.py rollback --host 192.0.2.10
python3 -I -B tools/audit.py --rollback-review --host 192.0.2.10 --output ./rfid-backups/rollback
```

Review the backup, stock startup files, removed activation and every upper_changes entry. Restoring stock boot policy may discard unrelated changes, including network settings, on reboot. Stop on read errors or unknown changes. If you accept those losses, use the exact review path below.

```sh
python3 -I -B tools/finish_rollback.py --host 192.0.2.10 --review "PATH/rollback-review-TIMESTAMP.json" --accept-network-reconnect
```

After stock-boot-policy-restored, reboot normally while idle. Reconnect Wi-Fi if required. Verify the SSH key again for the separate audit file. Expect 16 matching files, zero errors, stock startup, no active RFID module, include or persistence flag. Keep the backups.

```sh
python3 -I -B tools/verify_stock_recovery.py --host 192.0.2.10 --stock-manifest tools/stock-hashes.json --output ./rfid-backups/stock
```

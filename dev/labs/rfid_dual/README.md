# RFID firmware profiles for U1

Use Python 3.11 and a fresh output directory. Take the unmodified [v2.2.1 RFID ZIP](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/download/v2.2.1/Tracker-RFID-U1-2.2.1.zip) as `release.zip`. Provide local trees extracted from the original 2.2.0 and 2.1.2 firmware, rooted at the directories containing `etc`, `home` and `usr`. Keep firmware, builds and personal backups outside Git. Only use trusted stock files. Rehearsal loads Python code from the supplied trees.

From the repository root, set BASE, STABLE and STOCK to the ZIP and the respective 2.2.0 and 2.1.2 trees. No command below contacts a printer.

```sh
set -eu
src=dev/labs/rfid_dual
out=output/rfid-preview
python3 -I -B "$src/package_trial.py" "$BASE" "$STABLE" "$out"
cp "$BASE" "$out/release.zip"
python3 -I -B "$src/build.py" "$BASE" "$out/candidates" "$STOCK"
python3 -I -B "$src/rehearse.py" "$out/candidates" "$STABLE" "$STOCK"
python3 -I -B "$src/rehearse.py" "$out/candidates" "$STOCK" "$STABLE"
```

The public ZIP contains the exact installable 2.2.0 module tested on one U1. The builder checks the base archive, 16 stock files and the tested module manifest. The 2.1.2 directory made by `build.py` is an offline fixture for the firmware transition tests. For physical 2.1.2 printers the existing v2.2.1 distribution remains available.

See the [preview guide](../../../docs/guides/RFID-U1-2.2.0-EN.md) for limitations and recovery. No proprietary firmware images, personal records or USB recovery package are included in the new download.

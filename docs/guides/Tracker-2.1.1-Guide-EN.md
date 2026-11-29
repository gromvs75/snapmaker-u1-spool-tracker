# Snapmaker U1 Spool Tracker 2.1.1 setup

**Mac: [detailed permission setup — Orca window access, local network and files](macos-permissions-2.1.1-en.md).** After updating, check access for the copy of the app you actually run.

Tracker keeps balances for the spools on T0–T3 and records usage in History. For a print started from Snapmaker Space on your phone, Tracker can read the job file from the U1, show estimates by toolhead while it prints, and record verified usage when the job finishes. **Connect Tracker to the U1 before starting the print. Keep the computer on and awake and leave Tracker running and connected until the print finishes.**

## 1. Install 2.1.1

1. From the [release page](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v2.1.1), download `Snapmaker-Tracker-2.1.1-Mac-arm64.zip` for Apple Silicon or `Snapmaker-Tracker-2.1.1-Windows-x64.zip` for Windows x64.
2. Export a backup from the installed Tracker and quit beta.12 from the menu bar. On Mac, extract the ZIP and place `Snapmaker-Tracker.app` in your chosen folder. On Windows, extract the entire ZIP and keep `_internal` beside `Snapmaker-Tracker.exe`. Run one Tracker per printer.
3. Open `Snapmaker-Tracker.app` on Mac or `Snapmaker-Tracker/Snapmaker-Tracker.exe` on Windows (Microsoft Edge WebView2 Runtime is required). Its title should show `2.1.1` without beta or candidate. It uses the existing `Snapmaker Tracker 2.1` data folder, preserving balances, history and settings. The 1.x profile remains separate.
4. Update an optional Orca post-processing command to the new path below. If macOS reports missing access, grant it to the current app. The application is ad-hoc signed, not Apple-notarized.

## 2. Connect the U1 and assign spools

1. Put the computer and U1 on the same local network. Find the U1's IP address in its network settings.
2. In Tracker, click **Add printer**. Enter a name and the U1's IP in **Moonraker address**. Use port `7125` unless you changed it. Save, then click **Connect printers**. Check the connection status in **Overview**. After restarting Tracker, connect again.
3. With the printer idle, go to **Spools → Library** and add your spools with their remaining filament in grams. Under **Overview → Assignments**, choose the spool physically installed on each used toolhead, then click **Confirm positions**. Manual assignments work on stock U1 firmware without RFID tags or a printer add-on.
4. When you move or replace spools, or Tracker asks you to check the assignments again, confirm the physical positions with the printer idle.

## 3. Try a print from Snapmaker Space

1. Note the spool balances in **Overview**. Keep Tracker running and connected. Start a short print on the same U1 from Snapmaker Space on your phone. You can leave Snapmaker Orca closed. This workflow requires no desktop slicing or post-processing script.
2. Once Tracker gets the G-code and verifies the toolhead mapping, the used cards show a **G-code estimate** and the expected balance after the job. Check **Details** on the current print if the estimate does not appear.
3. After the print finishes, check **History** and compare the accounted grams with the change in the spool balances. The recorded usage can differ slightly from the G-code estimate. An interrupted connection or missing evidence can send a job to manual review. If usage has already been recorded, avoid entering it again.

## 4. Add plate numbers to your Snapmaker Orca printer preset

Do this once in each printer preset you use for local slicing previews.

1. In Snapmaker Orca, click the edit icon next to the selected **printer preset**.
2. Open **Machine G-code → Machine start G-code**. Paste this line **at the very top**, above the existing code.

   ```gcode
   ; TRACKER_BED_V1 = {plate_number}
   ```

3. Keep the leading semicolon, braces and existing code. Add the comment once. Orca fills in the plate number when it slices. The process preset's **Post-processing scripts** field is separate.
4. Save a separate printer preset, for example **Snapmaker U1 · Tracker**. **Select that preset in the open project**, then slice the plates again. Check the selected preset whenever you open a 3MF, since the project may provide its own printer settings.
5. In Tracker, open **Overview → Slice forecast** and compare the plate number and grams with Orca. A finished slice is enough for this check. You can leave the print unstarted.

If the plate is unknown, verify the comment in the preset actually selected in the project and slice again. Existing G-code keeps its original metadata. For diagnosis, export the file and look for a line such as `; TRACKER_BED_V1 = 02` near the start of the G-code body.

### If you already use an export script

Normal slicing previews and phone-started accounting work without an export script. If you use Tracker's optional export check, go to **Process → Others → Post-processing scripts** and replace the existing Tracker command with one pointing to this app. Use the actual path and keep the trailing semicolon.

```text
"C:\Tools\Snapmaker-Tracker\Snapmaker-Tracker.exe";
```

```text
"/Applications/Snapmaker-Tracker.app/Contents/MacOS/Snapmaker-Tracker";
```

## 5. Check the forecast before printing

On Windows and macOS, open **Overview → Slice forecast** after slicing. Compare the plate and grams with Orca. Color and HEX are visual only: they never select a spool or affect the forecast. Immediately after slicing, Tracker previews the original tools: material 1 to T0, 2 to T1, 3 to T2, and 4 to T3, using the spools assigned to those heads. The source label is "From slice - original heads". Opening the send dialog is not required for this first preview. Changing heads in Print Preprocessing on Mac immediately overrides this mapping. Choose the actual toolheads in Orca's **Print Preprocessing** window. The forecast helps you check whether there is enough filament with the reserve. Check **History** for recorded usage after the print.

### Forecast from selected toolheads on Mac

The Mac version can read live **Print Preprocessing** assignments in Snapmaker Orca 2.4.1. On Windows, the slice forecast uses the original tools; reading overrides from the Orca window is available only on Mac. Once printing begins, Tracker uses the mapping verified by the printer for the current-print estimate and accounting.

1. On Mac, open **System Settings → Privacy & Security**. On macOS 27.2.1, choose **Device Control and Data Access**. If your version shows **Accessibility** in the list, open that panel.
2. Click **+**, choose the installed `Snapmaker-Tracker.app`, usually in **Applications**, and turn on access. Tracker uses this permission to read the selected toolheads in the Orca window. [Apple's accessibility permission guide](https://support.apple.com/guide/mac-help/allow-accessibility-apps-to-access-your-mac-mh43185/mac)
3. Check that the printer has the same name in Tracker and Orca. Slice a model and open **Print Preprocessing**. With Orca in front, change the toolhead for one of the materials. The Tracker menu opens with the Orca assignment forecast, and the estimated grams move to the selected toolhead card without comparing colors. For a mix, Tracker shows the usage of each component. For example, if the second component needs 21.44 g, choosing toolhead 4 moves that estimate to T3. You can check this before starting the print.

After the Orca window closes, Tracker keeps the read assignments for the same slice and printer in the current session. Reslicing or restarting Tracker restores the original-head preview; reopen print setup to read any send-time overrides. An incompletely read open dialog waits for assignments instead of silently using defaults. Undecomposed material 5 or higher is not assigned an invented physical head; a mix needs its base-component weights.

If access is missing, Slice forecast and the Tracker menu show a macOS permission reminder.

#### If the forecast still shows the previous toolhead after an update

Even when the switch is on, macOS may still associate the permission with the previous test build's signature. If Tracker reports that access is missing, check the permission for the current copy of the application.

1. In the same System Settings panel, select the old permission entry for `Snapmaker-Tracker` and click **−**.
2. Click **+**, add the exact copy of `Snapmaker-Tracker.app` you are running, and turn on its switch.
3. Return to **Print Preprocessing** and change the toolhead again. Check the forecast source and the grams on the selected toolhead. If the missing-access reminder remains, quit Tracker from the menu bar and reopen that same copy of the app after the current print ends.

## 6. Completion, cancellation and review

Tracker opens History after completion or cancellation for reconciliation. Each print should have one entry. With verified continuous observation, it automatically deducts the tracked feed for each head. The G-code forecast describes the full job and is not substituted as full consumption for a cancelled print.

Review separates planned, tracked and already-accounted grams. Color and T0–T3 labels distinguish identically named untagged spools. Editable fields propose only the outstanding grams. Missing estimates remain blank. Opening the dialog does not deduct anything; edits require confirmation.

Physical U1 checks on beta.12 cover normal completion, the forecast for an already sliced file, and cancellation at 8% with one automatic deduction, the window opening and one history entry. Error followed by resume is simulator-tested only. Windows with a physical U1 is unverified. Native-window and tray checks on a Windows runner are listed in the release verification report. Third-party NFC tags await a separate test; RFID remains experimental.

## If you use Spoolman

Spoolman runs separately. In **Settings → Spoolman**, enter your server address, start with catalog read mode and verify the linked physical spools. Enable usage delivery only if this instance is the sole sender for that printer. After a print, refresh the catalog and compare the balances in Overview with Spoolman. [Integration guide](https://github.com/gromvs75/snapmaker-u1-spool-tracker/blob/v2.1.1/docs/guides/spoolman-preview-en.md)

When reporting an issue, include your Tracker version, OS, U1 firmware, how you started the print, a screenshot of the cards during the job and the History entry after it finished. For slicer issues, include the Orca version and plate number. [Report an issue on GitHub](https://github.com/gromvs75/snapmaker-u1-spool-tracker/issues/new)

# macOS permissions for Tracker 2.1.1

Extract the app and move `Snapmaker-Tracker.app` to a permanent location, such as Applications, before granting access. Grant access to the copy you actually run. An older `Snapmaker-Tracker-2.1-Candidate` entry may belong to another build.

## Access to the Orca window

Tracker uses macOS accessibility access to read toolhead choices in **Print Preprocessing** in **Snapmaker Orca 2.4.1**. This updates the forecast for the selected physical T0–T3 heads, including the individual components of a mix.

1. Open **Apple menu → System Settings → Privacy & Security**.
2. Open the accessibility/control permission panel. In the Russian macOS 27.2.1 interface it is labelled **«Управление устройством и доступ к данным»**; other versions use **Accessibility**. The exact label varies by macOS version.
3. Click **+**, select the installed `Snapmaker-Tracker.app`, and enable access. If macOS offers access to selected apps, choose **Snapmaker Orca**. Verify the result below; the newer restricted-app permission mode has not been tested on every macOS version.
4. With the printer idle, slice in Orca and open **Print Preprocessing**. Use the same printer name in Orca and Tracker. Keep Orca in the foreground and change the head selected for a material.
5. Tracker should show the **Orca assignments** forecast source and move the required grams to the selected T0–T3 head. No print needs to be sent for this check.

This permission is for reading Orca's interface. Connecting to the U1, manual assignments and accounting for Space prints use printer data and do not require access to the Orca window. **App Management**, which permits changing other apps, is a different setting.

[Apple accessibility help](https://support.apple.com/guide/mac-help/mh43185/mac) · [App-specific permission choices in newer macOS versions](https://support.apple.com/en-us/149699)

## After updating: the switch is on, but Orca is not detected

A new locally signed build can require a fresh permission entry even when the old switch remains enabled.

1. Wait until printing finishes, then choose **Quit** in Tracker's menu bar menu. Closing its window leaves it running.
2. In the permission panel above, select the old Tracker entry and click **−**. This removes the permission entry, not your inventory.
3. Click **+**, add the current installed `Snapmaker-Tracker.app`, enable access, then launch that copy.
4. Reopen **Print Preprocessing**, change a toolhead, and check the forecast source and grams. If the missing-access reminder persists, check that you are not running another copy from Downloads or an old folder.

A new slice or a Tracker restart resets the previously read Orca assignments. Reopen Print Preprocessing in that case; this is separate from a permission failure.

## Local network and files

| Task | Permission to check |
| --- | --- |
| Connecting to the U1 or local Spoolman | **Privacy & Security → Local Network**: allow Tracker if prompted. Check that the computer and printer share the network and that the IP/port are correct; the default is 7125. |
| Importing/exporting a backup or accessing a selected G-code file | If access to the selected location is denied, check **Files & Folders** for the required Documents, Downloads or removable-drive permission, or choose another accessible folder. |
| Tracker's own data | The 2.1 profile stays in `~/Library/Application Support/Snapmaker Tracker 2.1`; do not delete it to update the app. |

Full Disk Access is not a required setup step. File/folder access and access to Orca's interface are separate permissions. [Apple privacy settings reference](https://support.apple.com/guide/mac-help/mchl211c911f/mac).

## Final check

Check version **2.1.1**, the U1 connection, spool assignments and forecast. Keep the Mac awake and Tracker connected throughout printing. History opens after completion or cancellation for reconciliation; do not enter already-accounted usage again.

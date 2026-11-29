# Head-only slice forecasts — 2026-11-27

Local candidate: `2.1.1-beta.3`, based on the complete beta.2 source snapshot.
Work directory: `output/forecast-heads-2026-11-27`.
Delivery directory: `output/delivery-2.1.1-beta.3`.

## Problem and behavior

The temperature-tower screenshot showed material 2, blue in Orca, using 9.31 g,
while the assigned T1 spool was gray eSUN PETG with 997.4 g remaining. The old
fallback compared colors and material families, and the live Orca mapping was
discarded when its preparation window closed. Neither behavior is appropriate:
color and optional HEX values are presentation data, not physical assignments.

`forecast_entry` now accepts physical channels only from an explicit Orca
selection. It takes balances from Tracker's spools assigned to those channels.
Color matching, material-family matching and speculative alternative spools
were removed. Without a selection the forecast still shows material grams and
swatches, but does not invent a head or predict a particular spool's balance.

The last fully read Orca selection survives window closure in memory. It is
scoped to the same source checksum, observation revision, latest slice, watch
directory and printer configuration. A changed/unresolved dialog clears it.
Permission loss, a changed file, printer removal/reconfiguration or app restart
requires a fresh selection. Cached mappings do not reopen the tray menu or
bring an already accounted file back into the forecast.

There are no changes to the accounting algorithm relative to beta.2. Its cancel
counter-boundary fix is included. The previous Assembly job was already
accounted manually through History by the user; do not debit it again.

## Verification

- 163 source checks passed: color/HEX invariance, exact head remapping including
  mix components, missing spool/balance, active-print reserve, cached selection
  invalidation, multilingual browser rendering, cancellation and app launch.
- Packaged Mac arm64 validation uses the extracted archive, temporary profiles,
  loopback printer/Spoolman simulators and browser assertions. Its results are
  recorded in the delivery directory under `verification/results.json`.
- No installed Tracker settings or real U1 state were changed. This candidate
  still needs the user's real Mac/Orca check. No beta.3 Windows build or Windows
  GUI validation was performed. No GitHub release was published.

## User check

Finish the current print/cancellation check before replacing the app. In the
new build, open Orca's Print Preprocessing for the sliced file and select the
intended physical head. Once Tracker shows the assignment, close that window:
the same forecast should remain. A 9.31 g plan assigned to T1 with 997.4 g
remaining should show about 988.09 g after the plan, independent of either
color. This is a preview, not a debit. After reslicing or restarting Tracker,
open Print Preprocessing again.

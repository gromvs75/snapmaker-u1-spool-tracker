# Immediate head forecasts — 2026-11-27

Local candidate `2.1.1-beta.4` completes the beta.3 color-removal change.
Source: `output/forecast-initial-heads-2026-11-27`.
Delivery: `output/delivery-2.1.1-beta.4`.

## Agreed behavior

Immediately after a completed slice, use the original logical tools:
material 1 → T0, 2 → T1, 3 → T2, 4 → T3. The preview uses the current spool
assigned to each head and is labeled “From slice · original heads”. It does
not require opening Orca's send dialog. This is the user-approved initial
forecast convention, not proof of the final physical routing or a debit.

On Mac, a readable Print Preprocessing selection overrides that mapping for
the matching slice and printer. Moving material 2 from toolhead 2 to toolhead 4
moves its forecast from T1 to T3 on the next observer poll, without reslicing.
The label becomes “From Orca head assignments”. After closing the dialog, its
last valid selection remains for the same slice and current app session.
New slicing or restarting the app restores the initial-head preview until
the next explicit selection is read. An unresolved bound dialog waits for
valid assignments rather than silently falling back to original tools.

Color/HEX and material names never select heads or spools. Swatches remain
visual. A positive undecomposed material 5+ cannot be assigned to a fifth
physical head; actual mix component weights in the first four positions work
with the same initial/override rules. Accounting is unchanged from beta.3.

## Validation

- 163 source checks passed, covering forecasts, balances, reserve, printer
  isolation, current-print usage, cancellation, browser rendering and launch.
- The 15 affected flow checks were rerun after strengthening the browser test
  to start with no Orca dialog, then remap, and the observer test to reslice
  after a saved override. All passed.
- Ready-to-install Mac arm64 archive is extracted and signature-checked, then
  exercised with temporary profiles and local U1/Spoolman simulators. Evidence:
  `verification/results.json` in the delivery directory.
- Source snapshot and hashes accompany the archive. No real printer commands,
  installed Tracker replacement or user setting edits were performed.
- Real Mac/Orca/U1 validation is still pending. No beta.4 Windows build or
  Windows GUI validation was performed. No release was published.

## User check

After updating while no print is being tracked, reslice the 9.31 g material-2
model: T1 should immediately show its projected balance without opening send.
Open Print Preprocessing and select toolhead 4: the 9.31 g preview should move
to T3, using T3's spool balance. Closing the window should retain that choice.
Reslicing should restore the initial T1 preview. Do not start a print merely
to test these forecasts. Colors may differ or be unset throughout.

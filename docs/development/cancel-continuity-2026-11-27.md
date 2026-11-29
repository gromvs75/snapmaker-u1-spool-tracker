# Stopped test print: continuity and usage proposal — beta.6

The new stopped test print at 12:52:34, job 0000C6, had no debit. This is
separate from 0000C5, which had already booked 774 mg. Saved motion for 0000C6
is complete/continuous and shows T1 = 436.808 mm; printer history reports
436.78333 mm. Manual placement versions are unchanged, but mapping_valid is
zero. The first review reason is `Spool continuity lost; review additional
consumption`, followed by `Terminal capture evidence changed` during retries.
The old observer does not persist which eligibility check first invalidated
mapping. A history timeout is logged, but that alone does not establish the
exact cause of invalidation of this particular record.

Reproduction on beta.5 confirms that an independent capability-poll outage
invalidates a stock manual placement even while the motion/feed stream is
uninterrupted. Both poll-gap and reconnect cases fail automatic cancellation
accounting. The new tests pass on beta.6.

## Scope of the fix

- At an observed start on a stock printer, record that manual identity is
  followed through the independent motion/feed stream. Saved manual placement
  IDs/versions remain authoritative during unrelated capability-poll gaps.
- Actual motion disconnection, owner restart, changed/released placement,
  archived spool, conflicting tag and invalid UID data still block accounting.
  Ordinary UID and manual accounting without an observed motion stream retain
  their original connection rules. No previously invalidated job is re-enabled.
- Retry the exact submitted terminal evidence instead of generating a changed
  record from subsequent idle/counter packets. Original review causes persist.
- Keep an already established printer-history identity when another print of
  the same file starts within 30 seconds. A bound history entry cannot compete
  for the new capture. Multiple still-unbound matches remain ambiguous.
- A new capture rejects the preceding cancelled print's profile by history
  identity, including a copied profile object. If the new verified profile
  arrives after the stop notification, the recorder waits for it. The packaged
  bench waits for each print's verified plan before emitting extrusion.
- For interrupted prints, never prefill the full plan. Reuse the read-only
  recovery estimate when its history, profile and mapping checks permit it;
  otherwise leave the amount empty. Existing partial/ambiguous records remain
  reviewable. No estimate authorizes a debit.

The saved 0000C6 copy proposes 1313 mg on T1 using diameter 1.75 mm and density
1.25 g/cm³. Browser verification on a separate copy shows 1.313 in the field
and confirms unchanged balances/debits. The live database was only read.

The packaged loopback bench adds a real capability WebSocket timeout with the
motion connection retained, followed by cancellation and a second new stopped
print of the same file. Both have independent receipts; restart cannot repeat
either debit. No real printer is used by the bench.

This build does not silently repair old invalidated jobs. The user's 12:52
record remains pending review with the 1.313 g proposal. Mac arm64 only;
Windows GUI remains unverified. No public release or installation is performed.

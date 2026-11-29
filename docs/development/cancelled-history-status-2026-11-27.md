# Accounted cancellation in History — beta.5

The beta.4 real-printer cancellation debited 774 mg automatically, but History
still marked the job as needing review and offered an additional adjustment.
The desktop model classified every cancelled job as pending; HistoryReview
only recognized completed jobs and recovery receipts as final accounting.

HistoryReview now recognizes the terminal usage event at the job's last
sequence when its cancelled state, source, supported executed-usage basis and
cumulative tool totals match the persisted job. This is the evidence written
atomically by Accounting.apply; a partial debit or cancelled state alone does
not qualify. Finalized cancellations block further history accounting and the
desktop model displays them as accounted, retaining the cancelled terminal
state. No migration, balance edit or accounting algorithm change is needed.

Tests cover final and zero-total events, duplicate manual debit rejection,
missing/progress/stale/malformed evidence, partial cancellation review, and
the desktop status. The packaged simulator additionally checks cancellation
status and details after restart and the History screen without a confirmation.

The existing user's 774 mg record was checked with SQLite mode=ro and
query_only, without constructing a writable session: already_accounted,
can_review=false, job state still cancelled, no manual decisions.

Mac arm64 is packaged locally. Windows GUI remains unverified; no Windows
package or public release is produced for this change.

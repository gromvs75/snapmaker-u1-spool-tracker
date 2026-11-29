# Local stable 2.1.1 preparation — 2026-11-29

Source directory: `output/stable-2.1.1-2026-11-29`, local branch `release/2.1.1` in an isolated repository. Delivery: `output/delivery-2.1.1`. No remote is configured, no tag or release is published, and nothing is installed.

The baseline is the exact 647-file beta.12 source archive, SHA256 `a9c9ad28977886fab52d3c4cb1e997fd1cd8866ae7ed43fda24668cc3cbdb7f7`, verified against its source manifest before editing. The original beta source was dirty on `3b02ec8ff36d95593a409809a299511c6f1a342b`; the archive, not that commit alone, defines the baseline. The isolated repository imports this frozen source so the final stable build can identify a clean local commit.

Only release labels, version checks, packaging and documentation change. No accounting, forecast, history, reader or database migration code changes. `tracker_app.py` changes only its release text/version; the presentation footer loses the candidate suffix. The bundle/executable name becomes `Snapmaker-Tracker`. The existing bundle identifier is retained for upgrade continuity. `CFBundleVersion` advances from 2.1.112 to 2.1.113; the user-facing version is 2.1.1. Windows version resources become 2.1.1 with the prerelease flag cleared, but no Windows binary is built here.

The native entry point is `run_tracker.py` / `src/tracker_app.py`; build using `packaging/TrackerUser.spec`. Legacy 1.x packaging scripts and workflows are retained as historical tools, not used for this delivery. Use `scripts/package_tracker_21.py` for the native stable archive.

All acceptance runs use `TRACKER_BENCH_HEADLESS=1`, disposable `TRACKER20_DATA_DIR` profiles and loopback simulators. They do not open native windows, connect to a real printer or change the installed profile. The finished ZIP is extracted and the extracted binary is used for acceptance. Evidence, source manifest, source archive and checksums are stored alongside the ZIP.

Physical U1 evidence is inherited from beta.12, explicitly identified as such. Error → resume remains simulator-only. Windows GUI is unverified. New NFC tags have arrived but are not tested or supported by a new claim in this release; tag validation is the next separate task.

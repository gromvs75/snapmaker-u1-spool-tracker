# Snapmaker U1 Spool Tracker 2.2.3

This is a desktop update for Apple Silicon Macs and Windows x64. The RFID
printer module is separate. An existing compatible module can stay installed.

## Update

1. Back up the current Tracker library and quit the previous Tracker.
2. On macOS, fully extract the ZIP and open Snapmaker-Tracker.app.
   This archive is ad-hoc signed and has not been notarized.
3. On Windows, fully extract the ZIP and run Snapmaker-Tracker.exe. Keep the
   adjacent _internal directory. Microsoft Edge WebView2 Runtime is required.
4. Tracker uses the existing Snapmaker Tracker 2.1 data directory. Test
   profiles are separate. Start connections from Settings when ready.

For a stock U1, use the Moonraker address on port 7125. The connection test
shows whether the usage stream is available. If you change a printer endpoint,
reconfirm manual spool assignments before printing.

See RELEASE-NOTES.md for changes and verification details.

# Snapmaker U1 Spool Tracker 2.2.1

Desktop applications for macOS and Windows, with NFC/RFID spool discovery and a shared spool library for multiple printers.

## Install or update

Back up the existing Tracker database and close the previous version before opening 2.2.1. The release uses the existing **Snapmaker Tracker 2.1** data directory; it does not use or import an RFID Preview profile automatically. Retain the original backup if you need to return to the previous version.

- macOS: extract the ZIP and open `Snapmaker-Tracker.app`.
- Windows: extract the entire ZIP and run `Snapmaker-Tracker.exe` inside its application folder. Keep the adjacent `_internal` directory. Microsoft Edge WebView2 Runtime is required.

The app does not connect to printers until you start connections. It does not install a module on a printer. Install the separately supplied module only after reading its installation and recovery instructions. The tested printer firmware is original Snapmaker U1 `2.1.2.159_20261110113009`.

## Guides and module

The release kit includes illustrated user guides in English, Russian, German, Ukrainian and Spanish, the printer module, installation and full rollback instructions, and USB recovery instructions/files for a U1 whose menu or SSH is unavailable. Download official firmware directly from the Snapmaker link in the recovery guide. Private printer backups, passwords and spool databases are not included.

The application starts with your own library or an empty profile on first use. There are no preconfigured printers or test spools. Windows testers and users can use their own spools and available holders; no particular UID, material, mass or head is required. Automated simulator results and physical-printer test results are reported separately.

English is the primary language of this release page. Translated manuals are supplied in the downloadable documentation bundle.

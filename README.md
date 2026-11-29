# Snapmaker U1 Spool Tracker

Track filament balances on T0–T3, preview G-code usage and record consumption after a print. Manual spool assignments work with stock U1 firmware. Spoolman is optional.

**2.1.1 stable is based on beta.12.** [Download macOS Apple Silicon or Windows x64](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases/tag/v2.1.1). [Release notes and limitations](docs/releases/2.1.1.md) · [English setup](docs/guides/Tracker-2.1.1-Guide-EN.md) · [Русская инструкция](docs/guides/Tracker-2.1.1-Guide-RU.md).

- Per-head forecasts, including jobs started from the printer or Snapmaker Space. Keep Tracker connected and the computer awake throughout the print.
- Tracked usage, automatic accounting when evidence is complete, and one history entry per job.
- History opens after completion or cancellation. Review separates the full plan, tracked usage and amounts already deducted.
- Visual color markers distinguish untagged spools with matching names; colors never identify or select spools automatically.
- Local inventory, backup and optional Spoolman usage delivery.

On a physical U1, beta.12 was checked for normal completion, an already sliced Orca-file forecast, and cancellation with one automatic deduction, the window opening and one history entry. **Error followed by resume is simulator-tested only. Windows on a physical U1 remains unverified; native-window and simulator coverage is recorded in the release verification report.** RFID is experimental; new third-party NFC tags await separate physical testing.

Existing beta.12 data is retained in the same 2.1 profile. Quit the installed Tracker before running another version. The stable app is `Snapmaker-Tracker.app`; update any optional Orca post-processing path. [Published release history](https://github.com/gromvs75/snapmaker-u1-spool-tracker/releases) includes the desktop packages and verification reports.

[Documentation index](docs/README.md) · [Source/build notes](docs/development/stable-2.1.1-preparation-2026-11-29.md) · [Report a problem](https://github.com/gromvs75/snapmaker-u1-spool-tracker/issues).

Source: `src/`. Tests: `tests/`. Simulators: `dev/`. Guides and release notes: `docs/`. Native build specs: `packaging/`. Build and packaging helpers: `scripts/`. [MIT license](LICENSE).

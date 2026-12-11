# JENNALZHub 0.1.0-alpha.4

## Focused fixes from alpha.3 feedback

- Quick Bar main, Feishin, and Bluetooth action rows use equal-width centered responsive grids; overlay geometry grows to requested content while maintaining display-safe gutters.
- Quick Bar header now exposes distinct EN and FR buttons. Home-screen AC/battery, DualSense, and language indicators share a common right alignment.
- Feishin JSON editor keeps Notepad maximized and foregrounded; controller OSK is bottom-centered and reserves its first row for ENTER (Save & Close) and ESCAPE (Discard & Close). D-pad/analog navigation and Cross activation remain in the existing controller polling path.
- Save still validates and atomically commits the isolated JSON draft; discard remains scoped to the draft's Notepad window and does not kill unrelated Notepad tabs/processes. If Windows blocks the native prompt, the draft and OSK remain available for retry.
- Startup creation removes obsolete `JENNALZHub.vbs` entries before creating a `.lnk` whose target and working directory are resolved from the current executable folder, repairing stale path error 80070003.

## Preserved

- Kodi and Playnite discovery/launch logic.
- Audio playback and Feishin/Subsonic integrations.
- Core controller polling, navigation, DS4 manual path, Aurora rendering, Bluetooth pairing, and PC/TV/Console mode behavior.
- Explorer remains the normal Windows shell; the app's existing supervisor remains responsible for unexpected-exit recovery.

## Validation

- Python compilation and module import.
- Contract tests for responsive rows, EN/FR controls, OSK action semantics, draft safety, and current-path startup repair.
- Windows-only UI sizing, Notepad UI Automation, DualSense navigation, and startup shortcut behavior still require physical testing on Windows 10/11 at the target display scaling.

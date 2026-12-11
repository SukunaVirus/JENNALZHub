# JENNALZHub 0.1.0-alpha.5

## Fixes
- Quick Bar header gutters and alignment refined.
- PC Mode overlay now uses `SPI_GETWORKAREA` to stay above the Windows taskbar.
- Integrated controller OSK gets a visibility recovery check after launch and remains non-activating so Notepad keeps text focus.
- Feishin panel height follows its requested content instead of a large fixed minimum.
- DualSense L1 selects French and R1 selects English while the Quick Bar is open.

## Startup behavior
The regular per-user Startup shortcut remains Explorer-safe. To start JENNALZHub before Explorer's desktop is created, use the existing **optional** per-user Shell Mode installer. This changes the current user's Winlogon Shell value and is therefore not enabled silently by this release. The paired restore script restores the backed-up shell value. Test shell mode only when you have a working Windows account recovery route.

## Preserved
Kodi/Playnite detection, Feishin/Subsonic playback, DualSense core navigation, DS4 manual selection, Bluetooth, Aurora and mode transitions were not intentionally changed.

## Validation limits
Source compilation and project contract tests can be run on the build host. Actual Windows work-area behavior, DualSense shoulder button mapping, Notepad OSK visibility and shell-mode sign-in must be verified on Windows 10/11 hardware.

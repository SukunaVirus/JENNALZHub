# JENNALZHub 0.1.0-alpha.6

## Changes

- Unified visible branding as `JENNALZHub` across app surfaces and project metadata.
- Added a complete Feishin JSON controller-keyboard symbols layer for JSON, URL and credential punctuation; improved keyboard title-bar padding.
- Added a dedicated `CLAVIER` action in the PC Mode Quick Bar to open Windows' native on-screen keyboard for the active Windows field.
- Corrected DualSense shoulder mapping: L1 selects EN (left), R1 selects FR (right).
- Refined home-screen header alignment.
- Reworked Bluetooth WinRT PowerShell handling and status polling to avoid the previous parser-based `UnexpectedToken` failure.
- Removed late `shell:startup` launches. The installer now offers reversible per-user Winlogon Shell Mode for pre-desktop launch and installs a Restore Windows Explorer recovery shortcut.

## Validation

- Python compilation passed.
- 30 project-contract tests passed.
- Windows-only Bluetooth radio control, Winlogon sign-in timing, native OSK focus behavior, DPI/layout and controller interactions still require physical testing on Windows 10/11 x64.

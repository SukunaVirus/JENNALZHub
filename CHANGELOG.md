## 0.1.0-alpha.6

- Unified visible product branding as JENNALZHub.
- Expanded Feishin JSON controller keyboard with a dedicated symbols layer and improved top-bar spacing.
- Added a PC Mode Quick Bar button for the native Windows on-screen keyboard.
- Corrected DualSense L1=EN / R1=FR mapping.
- Refined main-screen header alignment.
- Reworked Bluetooth WinRT PowerShell command to avoid the previous parser error.
- Replaced late Startup-folder launch with reversible Winlogon Shell Mode for pre-desktop startup; Explorer remains available through PC Mode and restore tooling.

## 0.1.0-alpha.5

- Align Quick Bar header and right-side controls with consistent gutters.
- Position the PC Mode Quick Bar within the Windows work area so the taskbar cannot cover its bottom row.
- Verify and restore the integrated DualSense OSK visibility after opening the Feishin JSON editor.
- Fit the Feishin panel to requested content height to remove excess bottom padding.
- Map DualSense L1/R1 edge presses to French/English selection while the Quick Bar is open.
- Retain the optional per-user JENNALZ shell mode for pre-Explorer startup; it remains opt-in with Explorer restoration available.

# JENNALZHub — Changelog

## 0.1.0-alpha.4

- Reworked Quick Bar, Feishin and Bluetooth button rows into centered, equal-width responsive grids; overlay geometry now grows to fit requested content while preserving safe screen gutters.
- Added explicit EN and FR selectors in the Quick Bar header; the selected language persists and refreshes the current menu. Home-screen battery, DualSense and language indicators share a common right alignment.
- Improved the Feishin JSON editor with uniquely named JENNALZ draft files, maximized/foreground Notepad placement, and a bottom-centered non-activating controller keyboard.
- Moved ENTER (Save & Close) and ESCAPE (Discard & Close) to the top OSK row. Save validates and atomically commits the draft; discard is scoped to the current draft and does not kill unrelated Notepad windows or tabs.
- Removed the obsolete Feishin app-window button and aligned the five remaining music actions in one row.
- Standardized Bluetooth and Feishin button sizing and updated controller-friendly labels for the bilingual interface.
- Repaired stale startup entries by removing the legacy path-bound `JENNALZHub.vbs` and recreating a per-user Startup shortcut from the current executable folder. Startup remains opt-out through the in-Hub control; Explorer remains the registered Windows shell.
- Updated source packaging, Windows build metadata, documentation and regression tests for alpha.4.

## 0.1.0-alpha.3

- Added the original JENNALZHub branding, portable package and Windows installer build definitions.
- Added first-launch Kodi and Playnite detection, while keeping DS4Windows path selection manual.
- Added the controller-driven DS4 browser and the initial Feishin JSON controller editor.
- Added English/French UI foundations and silent per-user startup registration while retaining Explorer as the normal shell.

## 0.1.0-alpha.2

- Rebranded the visible app title/header with the JENNALZHub logo while preserving internal compatibility paths and configuration names.
- Added first-launch Kodi and Playnite discovery; DS4Windows remains a manual user-selected executable.
- Added controller navigation to the DS4Windows file browser.
- Added a controller on-screen keyboard for editing the Feishin JSON in Notepad, including uppercase, save and save-and-close.
- Added an opt-in per-user sign-in startup prompt using the JENNALZHub supervisor; Windows Explorer remains the normal shell.
- Updated Windows packaging for Python 3.12 and 3.13 and included the branding assets in portable builds.
- Added an optional installer Startup task.

## 0.1.0-alpha.1

- Initial JENNALZHub packaging project based on the working JENNALZHub source.
- Added Windows x64 PyInstaller and Inno Setup build definitions.
- Added a GitHub Actions Windows release workflow and blank example configuration templates.

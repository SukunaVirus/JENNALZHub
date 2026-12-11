# JENNALZHub 0.1.0-alpha.2

Second source preview, following a Python 3.13.14 x64 build test on Windows 10.

## Branding and packaging

- Updated in-app heading and application icon to the original JENNALZHub four-pane/Z identity.
- Preserved internal WinHub configuration names and runtime folders for existing-install compatibility.
- Build script uses the active `python` command and supports Python 3.12/3.13 x64.
- Portable build can be created without Inno Setup using `-SkipInstaller`; Inno Setup 6/7 is needed only for the installer.
- Added resource copying for branding assets, shell supervisor and blank configuration templates.

## First-run experience

- Kodi and Playnite are detected automatically from known paths, AppData, Registry and Start Menu shortcuts.
- Kodi Store activation uses the Windows application activation API when no desktop executable is found.
- DS4Windows remains manual and is selected with a controller-navigable file browser.
- Added an opt-in per-user sign-in startup prompt that preserves Windows Explorer as the normal shell.

## Controller and configuration

- Added controller-driven Feishin JSON on-screen keyboard, including save and save-and-close controls.
- Improved Notepad foreground retries and Hub restoration after the controller's save-and-close command.

## Before public binary distribution

- Confirm audio asset redistribution rights and choose a project license.
- Build and test both installer and portable packages on clean Windows 10/11 x64 systems.
- Kodi, Playnite, DS4Windows and Feishin remain external applications and are not bundled.

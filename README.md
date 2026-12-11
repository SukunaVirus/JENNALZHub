<p align="center">
  <img src="JENNALZHub_banner.png" alt="JENNALZHub Banner" width="100%" />
</p>

<p align="center">
  <img src="JENNALZHub_logo.png" alt="JENNALZHub Logo" width="72" />
</p>

> ⚠️ Pre-release (`0.1.0-alpha.6`): Early public alpha build. Some bugs and compatibility issues may remain. Please report issues along with your Windows version, hardware, and logs.

JENNALZHub is a controller-first Windows shell and hub bringing together PC Mode, TV Mode, and Console Mode.

## Key Features
- Controller-first navigation with DualSense support and Quick Bar (L1 = EN, R1 = FR)
- Unified PC Mode, TV Mode, and Console Mode workflows
- Integration support for Kodi, Playnite, and Feishin / Subsonic
- Quick Wi-Fi and Bluetooth controls
- Animated Aurora backdrop and on-screen keyboard support

## Reversible Windows Shell Mode
JENNALZHub supports an optional per-user Windows Shell Mode designed to launch ahead of the standard Explorer desktop at sign-in:
- Launches JENNALZHub before the normal Explorer desktop
- PC Mode starts the Windows Explorer desktop on demand
- Includes a Restore Windows Explorer shortcut to revert to standard Explorer startup
- Preserves a recovery path if the Hub fails to start

## Downloads & Build
- Grab the latest pre-release assets (JENNALZ-HUB-Setup-x64.exe and JENNALZ-HUB-Portable-x64.zip) from the Releases section.
- To build from source on Windows x64 (with Python 3.13+ and Inno Setup 6/7):
  ```powershell
  Set-ExecutionPolicy -Scope Process Bypass
  .\tools\build_windows.ps1

# Public release checklist

## Before first public repository push

- [ ] Confirm the owner is happy with the JENNALZHub name and generated four-pane/Z icon.
- [ ] Confirm redistribution rights for all three included audio assets.
- [ ] Select and add a software license; see `LICENSE_PENDING.md`. Do not publish a LICENSE file until the owner confirms the choice.
- [ ] Inspect `git status` and verify no real `winhub_config.json`, `winhub_feishin.json`, passwords, local paths or logs are staged.
- [ ] Review third-party license obligations for pygame-ce, NumPy, Pillow, pycaw, comtypes, PyInstaller and Inno Setup.
- [ ] Decide whether the optional per-user Windows shell integration should remain in the public installer.

## Windows validation

- [ ] Build on Windows 10/11 x64 with Python 3.12 x64.
- [ ] Build on Windows 10/11 x64 with Python 3.13 x64 (including the tested Python 3.13.14 environment).
- [ ] Build portable package with `-SkipInstaller` on a machine without Inno Setup.
- [ ] Build the installer with Inno Setup 6 or 7.
- [ ] Install the installer package on a clean Windows account.
- [ ] Run the portable ZIP from a writable folder.
- [ ] Verify first-run config creation and no overwrite of existing user config on upgrade.
- [ ] Verify first-launch Kodi and Playnite detection; verify that DS4Windows remains manual.
- [ ] Verify the controller-driven DS4 file browser on multiple drives and protected directories.
- [ ] Verify Feishin JSON opens maximized Notepad in front; test controller OSK typing, save/close, and discard/close on Windows 10 and Windows 11 Notepad.
- [ ] Verify silent per-user sign-in shortcut creation, the in-Hub disable toggle, and normal Explorer recovery.
- [ ] Verify Aurora, logo, application icon and music/UI sounds load from both installer and portable builds.
- [ ] Verify controller discovery, PS/WinBar, keyboard isolation and overlay input blocking.
- [ ] Verify PC MODE, RETOUR HUB and Explorer recovery.
- [ ] Verify Kodi, Playnite, Feishin and DS4Windows integrations with separately installed apps.
- [ ] Verify Bluetooth and Wi-Fi state transitions on more than one Bluetooth adapter if possible.
- [ ] Verify brightness on laptop panel and external monitor where supported.
- [ ] Verify the Restore Windows Explorer shortcut from advanced shell mode.
- [ ] Confirm unsigned SmartScreen warnings are documented, or sign the release builds.

## GitHub release

- [ ] Push source to the `JENNALZ-HUB` repository.
- [ ] Check the `Build Windows release` workflow.
- [ ] Create and push tag `v0.1.0-alpha.6` only after Windows tests pass.
- [ ] Verify both `JENNALZ-HUB-Setup-x64.exe` and `JENNALZ-HUB-Portable-x64.zip` are attached to the GitHub Release.


## Alpha.4 regression checks

- [ ] Verify Quick Bar is centered and no left/right/bottom labels clip at 100%, 125%, 150%, and 200% Windows scaling.
- [ ] Verify each Quick Bar row has equal-width cells; check Feishin 6/6/5 rows and Bluetooth 4-button row.
- [ ] Select EN and FR separately inside Quick Bar; verify current page redraws and selection state is correct.
- [ ] Verify home-screen AC/battery, DualSense and language labels share right alignment.
- [ ] Open Feishin JSON: Notepad maximizes in foreground and controller OSK appears bottom-center without taking text focus.
- [ ] Verify D-pad/analog navigation, Cross typing, ENTER save/close, Circle/ESCAPE discard/close, and recovery when native Notepad prompt is blocked.
- [ ] Verify the installer removes old shell:startup shortcuts and enables the per-user Winlogon Shell Mode when selected.
- [ ] Sign out/in and verify JENNALZHub appears before the Explorer desktop; verify PC MODE starts Explorer.
- [ ] Verify the Restore Windows Explorer shortcut restores the previous per-user shell value and starts Explorer.
- [ ] Test JSON OSK symbol layer, native Windows OSK in PC Mode, L1=EN and R1=FR, Bluetooth ON/OFF and all existing Kodi/Playnite/Feishin flows.

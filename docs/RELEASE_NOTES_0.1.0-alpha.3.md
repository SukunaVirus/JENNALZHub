# JENNALZHub 0.1.0-alpha.3

This alpha improves the bilingual, controller-first setup experience while preserving the alpha.2 Kodi/Playnite discovery and core playback/navigation paths.

## Highlights

- French/English language switch persisted per user.
- Cleaner Feishin controls without a separate “Open Feishin window” action.
- JENNALZ-named temporary Feishin JSON draft, maximized Notepad placement and controller OSK save/discard flow.
- Consistent compact Bluetooth/Feishin button sizing and safer Quick Bar margins.
- Silent automatic per-user Windows sign-in shortcut for packaged builds; Explorer remains the normal Windows shell.
- Public package excludes local credentials, user config files, editor drafts and logs.

## Before public use

- Test both installer and portable builds on a clean Windows 10 and Windows 11 x64 PC.
- Verify Notepad save/discard behavior on both classic Windows 10 Notepad and current Windows 11 Notepad.
- Confirm rights to redistribute the bundled audio files and select the project license before broad public release.

## Validation

- 16 source-contract tests pass on the development environment (Python 3.13).
- Python compilation succeeds for the application, Aurora renderer, shell supervisor, build helper and test suite.
- The controller JSON editor preserves its draft and keeps the controller OSK visible if Notepad's native close/discard dialog cannot be dismissed safely; it never terminates a shared Notepad process containing unrelated tabs.
- Windows-only foreground, controller, Notepad UI Automation, installer and hardware behavior still require validation on clean Windows 10/11 x64 machines.

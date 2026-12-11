# Source integrity record — JENNALZHub 0.1.0-alpha.4

SHA-256 hashes for the alpha.4 source release candidate. These hashes identify the exact source and branding snapshot included in the repository archive.

| File | SHA-256 |
|---|---|
| `src/win_hub.py` | `08e640310d85c0ab7751f465685de3a840141e40f07ab00d98b55d5f5b0ab798` |
| `src/aurora.py` | `31354007fa490c7fd54ad2410c7cd2f761cb3f9d03d7f76f093310b5145ece7a` |
| `src/win_hub_shell.py` | `01cd389995b354e82c84711404a287d7b8d49c2b0857e8146d819a70c9113431` |
| `tools/jennalz_hub_shell.py` | `01cd389995b354e82c84711404a287d7b8d49c2b0857e8146d819a70c9113431` |
| `tools/build_windows.ps1` | `66f04264eade1b7e6eb4e56a4c8b7e2de43b10857470445724a92fbe186c3f8a` |
| `installer/JENNALZHub.iss` | `c813502815ade6bc60cb8a94d4373155577e3e99175474019969ee33493ae975` |
| `tests/test_project_contract.py` | `ba38f44c05c41c9233b23f2fbd93bf0d770a105dacf5507b8a4010be8812a80d` |
| `assets/brand/JENNALZHub_logo.png` | `3d164192b9ac002883bfc9c00a3f2af8490a5849e02e6da9a13404ac9b311d6e` |
| `assets/brand/JENNALZHub_banner.png` | `b511d9e75f13cce2259f39cc6a15bfb1ab276f4c7dbe28dec8e3f021d67ba6d0` |
| `assets/brand/JENNALZHub.ico` | `8491c6516e595dc044129e2615bbec5547efe1ae2d45d718b6d9cefb369a3f32` |

The public source archive excludes personal `winhub_config.json`, `winhub_feishin.json`, `jennalz_feishin.json`, passwords, runtime logs, editor drafts, local virtual environments, caches and build outputs. Only blank templates under `config_templates/` are included.

Validation performed for this snapshot: Python compilation and module import on Python 3.13; 20 project-contract tests passed. Windows-only layout/scaling, Notepad UI Automation, DualSense navigation, startup shortcut and packaged installer/portable runtime behavior still require physical testing on Windows 10/11 x64.

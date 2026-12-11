# Create the GitHub repository

Suggested repository name: `JENNALZ-HUB`

Suggested short description:

> A controller-first Windows hub for PC, TV and console-style experiences — with DualSense, Kodi, Playnite, Feishin and an animated Aurora background.

Suggested topics: `windows`, `python`, `pygame`, `tkinter`, `dualsense`, `kodi`, `playnite`, `launcher`, `controller`, `desktop-environment`.

To publish from a Windows or Git-enabled computer:

```powershell
git init
git add .
git status
```

Before the first commit, inspect `git status` carefully. The `.gitignore` must exclude real `winhub_config.json`, `winhub_feishin.json`, logs, local virtual environments and build outputs. Then create the empty GitHub repository named `JENNALZ-HUB`, add its URL as `origin`, and push the default branch.

After the first successful Windows build, create and push a version tag such as:

```powershell
git tag v0.1.0-alpha.4
git push origin v0.1.0-alpha.4
```

The GitHub Actions workflow builds Windows x64 installer and portable artifacts and attaches them to a GitHub Release for tags beginning with `v`.

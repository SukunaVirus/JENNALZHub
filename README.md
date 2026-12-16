<h1 align="left">
  <img src="assets/brand/JENNALZHub_logo.png" alt="JENNALZHub Logo" height="50" align="absmiddle">
  JENNALZHub
</h1>

<p align="center">
  <img src="assets/brand/JENNALZHub_banner.png" alt="JENNALZHub Banner" width="100%">
</p>

JENNALZHub is a controller-first Windows shell and hub bringing together **PC MODE**, **TV MODE**, and **CONSOLE MODE** in one fullscreen interface.

Designed around the PlayStation DualSense controller, JENNALZHub combines Windows desktop access, entertainment, gaming, music playback and essential system controls.

Compatible with Windows 10 and Windows 11.

## Support the Project

JENNALZHub is free and open-source software.

Enjoying JENNALZHub? Help support future development!

[![Donate via PayPal](https://img.shields.io/badge/Donate-PayPal-00457C?style=for-the-badge&logo=paypal&logoColor=white)](https://www.paypal.me/kajapriyankugan)

Donations are completely optional and help support future improvements.

---

## Screenshots

### Home Page — PC MODE, TV MODE & CONSOLE MODE

![JENNALZHub Home Page](JENNALZHub%20Home%20Page.jpg)

### Home Page with JENNALZBar

![JENNALZHub Home Page With JENNALZBar](JENNALZHub%20Home%20Page%20With%20JENNALZBar.jpg)

### PC MODE with JENNALZBar

![JENNALZHub PC Mode With JENNALZBar](JENNALZHub%20PC%20Mode%20With%20JENNALZBar.jpg)

---

## Main Features

### 1. Three operating modes

**PC MODE — Windows Desktop**

- Restore the normal Windows desktop and taskbar.
- Access your Windows applications.
- Keep JENNALZHub available in the background.
- Access JENNALZBar without restarting the Hub.
- Use the integrated controller keyboard for Windows text entry.

**TV MODE — Entertainment**

- Launch Kodi directly.
- Fullscreen media-centre experience.
- Controller-friendly navigation.
- Access JENNALZBar while using supported applications.

**CONSOLE MODE — Gaming**

- Launch Playnite Fullscreen.
- Automatically detect Playnite installations where possible.
- Controller-first gaming experience.
- Access system controls through JENNALZBar.

### 2. DualSense Controller Support

JENNALZHub is designed for controller-first navigation.

Features include:

- DualSense controller detection.
- Compatible DualShock 4 and gamepad input handling.
- D-pad navigation.
- Analog stick navigation.
- Controller-based selection.
- PS button detection.
- Controller reconnection and hot-plug detection.
- Windows HID and XInput input handling.

**Language shortcuts:**

| Controller button | Action |
|---|---|
| L1 | Switch to English |
| R1 | Switch to French |
| PS button (double-tap) | Toggle JENNALZBar |
| O (keyboard) | Toggle JENNALZBar |

### 3. JENNALZBar — Quick Control Overlay

JENNALZBar provides quick access to system and application controls without having to leave your current mode.

**Windows controls**

- Wi-Fi ON / OFF.
- Bluetooth ON / OFF.
- Native Windows Bluetooth device pairing.
- Windows master volume +5% / -5%.
- Screen brightness +5% / -5% in PC MODE.
- PC shutdown with confirmation.

**Application controls**

- Close Kodi.
- Close Playnite.
- Close GeForce NOW and return to Playnite.
- Open the integrated Feishin music interface.
- Hide the quick overlay.

**PC MODE tools**

- DS4Windows ON / OFF.
- DS4Windows executable configuration.
- Integrated controller keyboard.
- Return to JENNALZHub.

### 4. Built-in Controller Keyboard

Use your controller to enter text into Windows applications without needing a physical keyboard.

The integrated on-screen keyboard supports:

- Letters and numbers.
- Uppercase and lowercase.
- Symbols and special characters.
- Backspace.
- Space.
- Tab.
- Enter.
- Controller-based navigation.

**Controller controls**

| Button | Action |
|---|---|
| D-pad / Analog stick | Navigate |
| ✕ | Type / Select |
| □ | Backspace |
| △ | Space |
| START | Enter |
| ○ | Close |

The keyboard sends input to the currently focused Windows application rather than taking focus away from the target.

It is accessible through JENNALZBar in PC MODE.

### 5. Feishin / Subsonic Music Integration

JENNALZHub includes an integrated music interface connected to Feishin Remote and compatible Subsonic music servers.

**Playback**

- Previous track.
- Play / Pause.
- Next track.
- Shuffle.
- Repeat.
- Music volume +5% / -5%.
- Current playback information and progress.

**Music library**

- All tracks.
- Albums.
- Genres.
- Artists.
- Favourites.
- Recently added albums.

**Additional functionality**

- Play individual tracks.
- Play entire albums.
- Shuffle albums.
- Browse artist albums.
- Play favourite tracks.
- Play all tracks from a genre.
- Shuffle tracks from a genre.
- Load additional library entries.
- Reconnect to Feishin Remote.

For genre-based playback, JENNALZHub can create a temporary playlist on the compatible music server, send it to Feishin and attempt automatic cleanup afterwards.

### 6. Feishin JSON Configuration

JENNALZHub includes a dedicated JSON configuration workflow.

Supported settings:

- Feishin Remote URL.
- Remote username and password.
- Music server URL.
- Music server username and password.
- Feishin executable location.

Configuration changes can be reloaded automatically.

The integrated configuration workflow supports controller-driven editing, JSON validation and Save / Discard actions.

### 7. Animated Aurora Background

Enjoy the animated Aurora presentation throughout the JENNALZHub interface.

Features include:

- Animated Aurora curtains.
- Light surges.
- Stars and glints.
- Fixed lake and camera viewpoint.
- No continuous camera zoom, pan or forward movement.

### 8. Adaptive Display and DPI Scaling

Designed for different Windows display environments.

- Adaptive interface scaling.
- Monitor resolution detection.
- Windows DPI detection.
- Laptop, desktop and television display support.
- Fullscreen interface.
- Immersive cursor hiding outside PC MODE.
- Windows cursor restoration when leaving immersive presentation.

### 9. English and French Interface

JENNALZHub includes two interface languages:

- English.
- French.

Switch instantly using L1 and R1 on your controller.

Your selected language is saved in the application configuration.

---

## Windows Shell Mode

JENNALZHub includes an optional, reversible per-user Windows Shell Mode.

When enabled through the installer, JENNALZHub is designed to launch before the normal Explorer desktop at sign-in.

**How it works**

1. Windows starts JENNALZHub before the normal desktop.
2. JENNALZHub displays its fullscreen interface.
3. Selecting PC MODE restores the Windows desktop and taskbar.
4. You can return to JENNALZHub without restarting the application.

**Recovery**

The installer provides a `Restore Windows Explorer` shortcut.

Use this recovery option to return to the standard Windows Explorer startup configuration.

Shell Mode is optional. JENNALZHub can also be used normally without enabling it.

**Important:** Before enabling Shell Mode, make sure the recovery shortcut is available and that you understand how to restore the normal Windows desktop.

---

## Installation

JENNALZHub is available in two Windows x64 distributions.

### Option 1 — Standard Installer

Download:

`JENNALZ-HUB-Setup-x64.exe`

1. Download the installer from the [GitHub Releases](../../releases) page.
2. Run `JENNALZ-HUB-Setup-x64.exe`.
3. Follow the installation wizard.
4. Complete the installation.
5. Launch JENNALZHub from its installed shortcut.

### Option 2 — Portable Version

Download:

`JENNALZ-HUB-Portable-x64.zip`

1. Download the portable ZIP archive.
2. Extract the complete archive into a folder.
3. Open the extracted folder.
4. Run `JENNALZHub.exe`.

No conventional installation wizard is required.

**Important:** Keep the extracted portable files together. Do not run the executable directly inside the ZIP archive.

---

## External Applications

Some JENNALZHub features require separately installed applications.

| Application | Purpose |
|---|---|
| Kodi | TV MODE |
| Playnite | CONSOLE MODE |
| Feishin | Music playback and Remote |
| Navidrome / compatible Subsonic server | Music library |
| DS4Windows | Optional controller utility |

Kodi and Playnite can be automatically detected. Executable paths can also be configured when necessary.

DS4Windows is optional and its executable location must be selected manually.

These applications are not included in the JENNALZHub downloads.

---

## Music Setup — Feishin / Navidrome

To use the integrated music features:

**Step 1 — Configure Feishin Remote**

Open Feishin and navigate to:

`Settings > Window > Remote`

Enable Remote.

The default Remote address used by JENNALZHub is:

`ws://127.0.0.1:4333`

**Step 2 — Configure the music server**

Use a compatible Subsonic-compatible music server, such as Navidrome.

**Step 3 — Configure JENNALZHub**

Open the Feishin configuration through JENNALZBar and enter your connection details in:

`jennalz_feishin.json`

The configuration uses these fields:

```json
{
  "remote_url": "ws://127.0.0.1:4333",
  "remote_username": "",
  "remote_password": "",
  "server_url": "",
  "server_username": "",
  "server_password": "",
  "feishin_exe": ""
}
```

Save your configuration and reconnect Feishin Remote.

**Security:** Music-server and Remote credentials are stored in the local JSON configuration. Keep this file private and never publish real passwords in your GitHub repository.

---

## Configuration Files

JENNALZHub maintains separate application and music configurations.

**`winhub_config.json`**

Stores settings including:

- Kodi executable path.
- Playnite executable path.
- DS4Windows executable path.
- Interface language.
- DS4Windows startup preferences.

**`jennalz_feishin.json`**

Stores:

- Feishin Remote connection settings.
- Music server connection settings.
- Feishin executable path.

Do not upload personal configuration files containing credentials to GitHub.

---

## Troubleshooting

**Controller not detected**

- Check that Windows recognizes your controller.
- Reconnect the controller.
- Restart JENNALZHub if necessary.

**Kodi or Playnite not found**

- Make sure the application is installed.
- Check its executable location.
- Configure the executable path if automatic detection fails.

**Feishin Remote not connected**

- Make sure Feishin is running.
- Enable Remote in Feishin settings.
- Check the Remote address and credentials.

**Music library not loading**

- Check the Subsonic / Navidrome server URL.
- Verify your server credentials.
- Make sure the server is accessible from your PC.

**Bluetooth pairing problems**

- Check that the Windows Bluetooth adapter is available.
- Check the adapter and driver status.
- Try the native Windows Bluetooth Settings interface.

**Diagnostic log**

JENNALZHub creates an application log:

`win_hub.log`

Preferred location:

`%LOCALAPPDATA%\WinHub\win_hub.log`

Fallback locations may be used if the preferred directory is unavailable.

Remove private information before sharing diagnostic logs publicly.

---

## Downloads

Get the latest version from the **[GitHub Releases](../../releases)** page.

| Download | Description |
|---|---|
| `JENNALZ-HUB-Setup-x64.exe` | Standard Windows x64 installer |
| `JENNALZ-HUB-Portable-x64.zip` | Portable Windows x64 version |

---

## Build From Source

Requirements:

- Windows 10/11 x64.
- Python 3.12 or 3.13+.
- Inno Setup 6 or 7 for installer generation.

Install the core Python dependencies:

```powershell
python -m pip install numpy pillow pygame-ce
```

For Windows master-volume functionality:

```powershell
python -m pip install pycaw comtypes
```

Keep `aurora.py` alongside the Python source.

Run the Windows build script from the repository root:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\tools\build_windows.ps1
```

The build process is intended to produce the packaged Windows application and its distribution archives.

## License

MIT License

Copyright (c) 2026 sukuna_virus

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

---

## JENNALZHub v1.0.0

**Your PC. Your Console. Your Media.**

One hub. Three modes. Your entire Windows entertainment experience.

![JENNALZHub Banner](assets/brand/JENNALZHub_banner.png)

![JENNALZHub Logo](assets/brand/JENNALZHub_logo.png)

**JENNALZHub** is a controller-first Windows shell and hub bringing together **PC Mode**, **TV Mode**, and **Console Mode**.

## Screenshots

### Home Page (`PC MODE` • `TV MODE` • `CONSOLE MODE`)
![JENNALZHub Home Page](JENNALZHub%20Home%20Page.jpg)

### Home Page with JENNALZBar
![JENNALZHub Home Page With JENNALZBar](JENNALZHub%20Home%20Page%20With%20JENNALZBar.jpg)

### PC Mode with JENNALZBar
![JENNALZHub PC Mode With JENNALZBar](JENNALZHub%20PC%20Mode%20With%20JENNALZBar.jpg)

## Key Features
- Controller-first navigation with DualSense support and **JENNALZBar** Quick Bar (`L1` / `R1` instant `EN` / `FR` toggle)
- Unified **PC Mode**, **TV Mode**, and **Console Mode** workflows with responsive DPI scaling across laptops, monitors, and TVs
- Integration support for **Kodi**, **Playnite**, and **Feishin / Subsonic**
- Quick Wi-Fi and Bluetooth controls
- Animated **Aurora** backdrop, `O` shortcut support, and controller-driven on-screen keyboard (including in PC Mode)

## Reversible Windows Shell Mode
JENNALZHub supports an optional per-user Windows Shell Mode designed to launch ahead of the standard Explorer desktop at sign-in:
- Launches **JENNALZHub** before the normal Explorer desktop
- **PC Mode** starts the Windows Explorer desktop on demand
- Includes a **Restore Windows Explorer** shortcut to revert to standard Explorer startup
- Preserves a recovery path if the Hub fails to start

## Downloads & Build
- Grab the latest **v1.0.0** release assets (`JENNALZ-HUB-Setup-x64.exe` and `JENNALZ-HUB-Portable-x64.zip`) from the **Releases** section.
- To build from source on Windows x64 (with Python 3.12/3.13+ and Inno Setup 6/7):

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\tools\build_windows.ps1
```

## Support
JENNALZHub is free and open-source software. If you enjoy using it and want to support future updates, you can donate via PayPal:

[![Donate via PayPal](https://img.shields.io/badge/Donate-PayPal-00457C?style=for-the-badge&logo=paypal&logoColor=white)](https://www.paypal.me/kajapriyankugan)

## License
MIT License

Copyright (c) 2026 sukuna_virus

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

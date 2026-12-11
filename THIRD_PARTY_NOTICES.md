# Third-party components

JENNALZHub uses these Python packages at runtime:

- [pygame-ce](https://pypi.org/project/pygame-ce/) — controller, SDL and audio support.
- [NumPy](https://pypi.org/project/numpy/) — Aurora renderer calculations.
- [Pillow](https://pypi.org/project/Pillow/) — image/frame handling.
- [pycaw](https://pypi.org/project/pycaw/) — Windows master-volume control.
- [comtypes](https://pypi.org/project/comtypes/) — Windows COM automation support.

The build toolchain also uses [PyInstaller](https://pypi.org/project/pyinstaller/) and optionally [Inno Setup](https://jrsoftware.org/isinfo.php) 6/7 to create the Windows installer. Inno Setup is a separate build prerequisite and is not bundled with JENNALZHub.

Each package is distributed under its own license. Review package metadata and include the exact license texts in public binary releases before distribution. The build process does not bundle Kodi, Playnite, DS4Windows or Feishin; users install those applications separately under their own terms.

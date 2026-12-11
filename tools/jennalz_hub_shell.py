# -*- coding: utf-8 -*-
r"""JENNALZHub Windows-shell supervisor (packaged helper).

This wrapper is used only when the user explicitly enables the advanced
per-user shell integration. The normal application can be launched directly.
It preserves the legacy clean-shutdown marker under %LOCALAPPDATA%\WinHub.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import os
from pathlib import Path
import subprocess
import sys
import time

DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
MAX_UNEXPECTED_RESTARTS = 5


def _runtime_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "WinHub"


def _make_logger() -> logging.Logger:
    logger = logging.getLogger("JENNALZHubShell")
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if logger.handlers:
        return logger
    try:
        folder = _runtime_dir()
        folder.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(folder / "shell_bootstrap.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
        logger.addHandler(handler)
    except Exception:
        logger.addHandler(logging.NullHandler())
    return logger


log = _make_logger()


def _app_folder() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def _hub_exe() -> Path:
    return _app_folder() / "JENNALZHub.exe"


def explorer_shell_visible() -> bool:
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        return bool(user32.FindWindowW("Progman", None) or user32.FindWindowW("Shell_TrayWnd", None))
    except Exception:
        log.exception("Could not inspect Explorer shell windows")
        return False


def start_explorer() -> None:
    explorer = Path(os.environ.get("WINDIR", r"C:\Windows")) / "explorer.exe"
    command = [str(explorer)] if explorer.is_file() else ["explorer.exe"]
    subprocess.Popen(
        command,
        cwd=str(explorer.parent) if explorer.is_file() else None,
        close_fds=True,
        creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
    )
    log.info("Started Windows Explorer fallback: %s", command[0])


def _consume_clean_shutdown_marker() -> bool:
    marker = _runtime_dir() / "pc_mode_exit.flag"
    try:
        if not marker.is_file():
            return False
        value = marker.read_text(encoding="utf-8", errors="replace").strip()
        marker.unlink(missing_ok=True)
        log.info("Consumed JENNALZHub clean shutdown marker: %s", value)
        return True
    except Exception:
        log.exception("Could not consume clean shutdown marker")
        return False


def main() -> int:
    if os.name != "nt":
        return 1
    app = _hub_exe()
    if not app.is_file():
        log.error("JENNALZHub.exe not found: %s", app)
        start_explorer()
        return 1

    unexpected = 0
    while True:
        try:
            log.info("Starting JENNALZHub shell child: %s (attempt %s)", app, unexpected + 1)
            child = subprocess.Popen(
                [str(app)],
                cwd=str(app.parent),
                close_fds=True,
                creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
            )
            code = child.wait()
            log.warning("JENNALZHub child exited with code %s", code)
        except Exception:
            code = -1
            log.exception("Could not start or monitor JENNALZHub")

        if _consume_clean_shutdown_marker():
            log.info("Confirmed intentional shutdown; ensuring Explorer is visible")
            deadline = time.monotonic() + 8.0
            while not explorer_shell_visible() and time.monotonic() < deadline:
                time.sleep(0.25)
            if not explorer_shell_visible():
                try:
                    start_explorer()
                except Exception:
                    log.exception("Could not start Explorer after intentional shutdown")
            return 0

        unexpected += 1
        log.error("Unexpected app exit (%s/%s); restarting instead of leaving a blank shell", unexpected, MAX_UNEXPECTED_RESTARTS)
        if unexpected > MAX_UNEXPECTED_RESTARTS:
            log.critical("Restart limit reached; restoring Explorer as safety fallback")
            try:
                if not explorer_shell_visible():
                    start_explorer()
            except Exception:
                log.exception("Emergency Explorer restore failed")
            return code if isinstance(code, int) else 1
        time.sleep(min(2.0 + unexpected, 7.0))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        log.info("JENNALZHub shell supervisor interrupted")
        raise SystemExit(0)
    except Exception:
        log.exception("Fatal JENNALZHub shell supervisor error")
        try:
            if not explorer_shell_visible():
                start_explorer()
        except Exception:
            log.exception("Fatal Explorer fallback error")
        raise

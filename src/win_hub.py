# -*- coding: utf-8 -*-
"""JENNALZHub — Controller-first launcher for Windows 10/11.

Aurora edition: the aurora curtains, surges, stars and glints stay animated while
the lake/camera viewpoint remains locked (no forward glide, zoom or panning).
Keep aurora.py beside this file.
The menu, cards, controller navigation, overlays and launch behaviour remain.

Core dependencies (install once, only if missing):
    python -m pip install numpy pillow pygame-ce
Windows master-volume dependencies (install into this same Python):
    python -m pip install pycaw comtypes

Feishin integration: enable Feishin Settings > Window > Remote, then fill
jennalz_feishin.json beside this script with Remote and Subsonic credentials.
"""

from __future__ import annotations

import atexit
import base64
import csv
import ctypes
from ctypes import wintypes
from datetime import datetime
import hashlib
import json
import queue
import re
import secrets
import socket
import ssl
import struct
import urllib.error
import urllib.parse
import urllib.request
import uuid
import importlib.util
import logging
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox

# Must be set before pygame / SDL is initialized.
os.environ["SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS"] = "1"
# Keep DualSense / DualShock 4 in standard HID Report 0x01 mode (Windows DirectInput)
# instead of SDL2 HIDAPI switching Bluetooth controllers into extended 0x31 mode,
# which blinds Kodi's DirectInput peripheral driver while still reading PS/D-pad/buttons.
os.environ["SDL_JOYSTICK_HIDAPI_PS5"] = "0"
os.environ["SDL_JOYSTICK_HIDAPI_PS4"] = "0"
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

try:
    import pygame
    try:
        from pygame._sdl2 import controller as sdl_controller
    except Exception:
        sdl_controller = None
except Exception as exc:
    pygame = None
    sdl_controller = None
    _pygame_import_error = exc
else:
    _pygame_import_error = None

try:
    from PIL import Image, ImageTk
except Exception as exc:
    Image = None
    ImageTk = None
    _pillow_import_error = exc
else:
    _pillow_import_error = None


def _configure_winhub_logger() -> tuple[logging.Logger, Path | None]:
    """Create a dedicated JENNALZHub file logger, independent of root logging.

    logging.basicConfig() silently does nothing when another component has
    already configured the root logger. That made win_hub.log disappear in
    some launcher/pythonw setups. A dedicated handler avoids that condition
    and falls back to the script directory or the user's temp directory.
    """
    logger = logging.getLogger("WinHub")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    # Remove only handlers installed by this helper (safe if the module is
    # reloaded by a development runner). Do not disturb third-party handlers.
    for old_handler in list(logger.handlers):
        if getattr(old_handler, "_winhub_owned", False):
            logger.removeHandler(old_handler)
            try:
                old_handler.close()
            except Exception:
                pass

    candidates: list[Path] = []
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        candidates.append(Path(local_app_data) / "WinHub" / "win_hub.log")
    candidates.append(Path(__file__).resolve().with_name("win_hub.log"))
    candidates.append(Path(os.environ.get("TEMP", str(Path.home()))) / "WinHub" / "win_hub.log")

    unique_candidates: list[Path] = []
    seen_paths: set[str] = set()
    for candidate in candidates:
        key = os.path.normcase(os.path.abspath(str(candidate)))
        if key not in seen_paths:
            seen_paths.add(key)
            unique_candidates.append(candidate)

    failures: list[str] = []
    for log_path in unique_candidates:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            handler = logging.FileHandler(log_path, mode="a", encoding="utf-8", delay=False)
            handler._winhub_owned = True  # type: ignore[attr-defined]
            handler.setLevel(logging.INFO)
            handler.setFormatter(logging.Formatter(
                "%(asctime)s | %(levelname)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            ))
            logger.addHandler(handler)
            logger.info("=" * 64)
            logger.info("JENNALZHub file logging initialized")
            logger.info("Log file: %s", log_path)
            logger.info("Python executable: %s", sys.executable)
            logger.info("JENNALZHub script: %s", Path(__file__).resolve())
            logger.info("Working directory: %s", Path.cwd())
            return logger, log_path
        except Exception as exc:
            failures.append(f"{log_path}: {type(exc).__name__}: {exc}")

    # Keep the application usable even if all log locations are unavailable.
    logger.addHandler(logging.NullHandler())
    return logger, None


log, WINHUB_LOG_PATH = _configure_winhub_logger()
if WINHUB_LOG_PATH is None:
    # This is visible in an attached console; GUI/pythonw users will still get
    # the fallback path reported by the runtime diagnostics where possible.
    log.error("Could not create win_hub.log in LOCALAPPDATA, script folder, or TEMP")


def _get_log_path() -> Path:
    """Return the active log path, or the preferred path for diagnostics."""
    if WINHUB_LOG_PATH is not None:
        return WINHUB_LOG_PATH
    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    if local_app_data:
        return Path(local_app_data) / "WinHub" / "win_hub.log"
    return Path(__file__).resolve().with_name("win_hub.log")


EN_TRANSLATIONS = {
    "Choisir un mode": "Choose a mode",
    "Navigation manette & clavier": "Controller & keyboard navigation",
    "BUREAU": "DESKTOP",
    "Bureau Windows": "Windows desktop",
    "Fond d'écran, barre des tâches et applis": "Wallpaper, taskbar and apps",
    "OUVRIR BUREAU": "OPEN DESKTOP",
    "Films, séries et médias plein écran": "Fullscreen movies, shows and media",
    "LANCER KODI": "LAUNCH KODI",
    "JEUX": "GAMES",
    "Bibliothèque jeux et manette": "Game library and controller",
    "LANCER PLAYNITE": "LAUNCH PLAYNITE",
    "JENNALZBar": "JENNALZBar",
    "JENNALZHub  •  BARRE RAPIDE": "JENNALZBar",
    "PS / O : FERMER": "PS / O: CLOSE",
    "PS / SOURIS : FERMER": "PS / O: CLOSE",
    "← / → : DÉPLACER   •   ✕ : VALIDER": "← / →: MOVE   •   ✕: SELECT",
    "DUALSENSE : NAVIGUER   •   SOURIS : FERMER": "← / →: MOVE   •   ✕: SELECT",
    "Wi-Fi": "Wi-Fi", "ON / OFF": "ON / OFF", "Bluetooth": "Bluetooth",
    "ON/OFF & BT": "ON/OFF & BT", "Fermer GFN": "Close GFN",
    "Retour Playnite": "Back to Playnite", "Fermer Kodi": "Close Kodi",
    "Stopper Kodi": "Stop Kodi", "Fermer Playnite": "Close Playnite",
    "Stopper Playnite": "Stop Playnite", "Musique": "Music", "Feishin": "Feishin",
    "WIN −": "WIN −", "Volume −5%": "Volume −5%", "WIN +": "WIN +",
    "Volume +5%": "Volume +5%", "LUM −": "BRIGHT −", "LUM +": "BRIGHT +",
    "Verrouillé": "Locked", "Luminosité −5%": "Brightness −5%",
    "Luminosité +5%": "Brightness +5%", "Éteindre": "Power off",
    "Arrêter le PC": "Shut down PC", "Fermer": "Close", "Masquer barre": "Hide bar",
    "DS4 ON / OFF": "DS4 ON / OFF", "CONFIG DS4": "DS4 SETUP",
    "Choisir DS4Windows.exe": "Select DS4Windows.exe", "RETOUR HUB": "BACK TO HUB",
    "Afficher JENNALZHub": "Show JENNALZHub", "RETOUR": "BACK",
    "Menu barre": "Quick bar", "PRÉC.": "PREV.", "Précédent": "Previous",
    "Lecture / Pause": "Play / Pause", "SUIV.": "NEXT", "Suivant": "Next",
    "ALÉATOIRE": "SHUFFLE", "RÉPÉTER": "REPEAT", "Genres": "Genres",
    "Parcourir": "Browse", "Tous les titres": "All tracks", "Catalogue": "Library",
    "Albums": "Albums", "Artistes": "Artists", "Favoris": "Favorites",
    "Titres aimés": "Liked tracks", "Récents": "Recent", "Nouveautés": "New releases",
    "RECONNECTER": "RECONNECT", "Relancer lien": "Reconnect remote",
    "CONFIG": "SETTINGS", "Fichier JSON": "JSON file", "MUSIQUE −": "MUSIC −",
    "MUSIQUE +": "MUSIC +", "FERMER": "CLOSE", "Fermer Feishin": "Close Feishin",
    "AJOUTER": "ADD", "Ajouter un appareil": "Add a device",
    "FERMER L'AJOUT": "CLOSE PAIRING", "Revenir à JENNALZHub": "Back to JENNALZHub",
    "Menu JENNALZHub": "JENNALZHub menu", "État :": "State:",
    "BT ON / OFF": "BT ON / OFF", "Éteindre le PC ?": "Shut down PC?",
    "CONFIRMER L'ACTION ?": "CONFIRM ACTION?", "OUI": "YES", "NON": "NO",
    "Valider la sélection": "Confirm selection", "Annuler": "Cancel",
    "CHOISIR DS4WINDOWS.EXE": "SELECT DS4WINDOWS.EXE",
    "SÉLECTIONNER / OUVRIR": "SELECT / OPEN", "RETOUR": "BACK",
    "ANNULER": "CANCEL", "Filtre :": "Filter:",
    "JENNALZHub · CLAVIER MANETTE": "JENNALZHub · CONTROLLER KEYBOARD",
    "D-PAD : NAVIGUER   •   ✕ : TAPER   •   ○ : IGNORER + FERMER": "D-PAD: NAVIGATE   •   ✕: TYPE   •   ○: DISCARD + CLOSE",
    "SAVE+CLOSE": "SAVE+CLOSE", "DISCARD+CLOSE": "DISCARD+CLOSE",
    "ENTER  •  SAUVER + FERMER": "ENTER  •  SAVE + CLOSE",
    "ESCAPE  •  IGNORER + FERMER": "ESCAPE  •  DISCARD + CLOSE",
    "ENTER\nSAUVER + FERMER": "ENTER\nSAVE + CLOSE",
    "ESCAPE\nIGNORER + FERMER": "ESCAPE\nDISCARD + CLOSE",
    "ESPACE": "SPACE", "SAUVER + FERMER": "SAVE + CLOSE",
    "IGNORER + FERMER": "DISCARD + CLOSE", "Notepad garde le focus texte : les touches sont envoyées au document JSON.": "Notepad keeps text focus: controller keys are sent to the JSON document.",
    "LANGUE": "LANGUAGE", "FR / EN": "FR / EN", "FRANÇAIS": "FRENCH", "ANGLAIS": "ENGLISH",
    "FEISHIN REMOTE CONNECTÉ": "FEISHIN REMOTE CONNECTED",
    "FEISHIN NON CONNECTÉ": "FEISHIN REMOTE DISCONNECTED",
    "OUVRIR LE FICHIER JSON": "OPEN JSON FILE",
    "CHOISIR DS4WINDOWS.EXE": "SELECT DS4WINDOWS.EXE",
    "SÉLECTIONNER / OUVRIR": "SELECT / OPEN",
    "ANNULER": "CANCEL",
    "Filtre :": "Filter:",
    "Fichier JSON": "JSON file",
    "CONFIG Fichier JSON": "CONFIG JSON file",
    "FEISHIN REMOTE CONNECTÉ": "FEISHIN REMOTE CONNECTED",
    "FEISHIN NON CONNECTÉ": "FEISHIN NOT CONNECTED",
    "En attente de Feishin…": "Waiting for Feishin…",
    "Revenir à JENNALZHub": "Back to JENNALZHub",
    "BLUETOOTH": "BLUETOOTH",
    "CONTRÔLE À LA MANETTE": "CONTROLLER CONTROL",
    "BT ON / OFF : active ou coupe la radio Bluetooth directement.": "BT ON / OFF: switch the Windows Bluetooth radio.",
    "AJOUTER UN APPAREIL : ouvre directement le sélecteur Windows natif.": "ADD A DEVICE: open the native Windows pairing flow.",
    "FERMER L'AJOUT : ferme le dialogue et revient dans JENNALZHub.": "CLOSE PAIRING: close the pairing dialog and return to JENNALZHub.",
    "CONFIRMER L'ACTION ?": "CONFIRM ACTION?",
    "← / → ou Stick : choisir OUI / NON   •   ✕ : valider   •   ○ / Échap / PS / O : annuler": "← / → or stick: choose YES / NO   •   ✕: confirm   •   ○ / Esc / PS / O: cancel",
    "ÉTEINDRE LE PC ?": "SHUT DOWN THE PC?",
    "Toutes les applications ouvertes seront fermées avant l'arrêt.": "All open applications will be closed before shutdown.",
    "Arrêter le PC": "Shut down the PC",
    "Afficher JENNALZHub": "Show JENNALZHub",
    "LANGUE: FR": "LANGUAGE: EN",
    "LANGUE: EN": "LANGUAGE: EN",
    "SAUVEGARDÉ. FERMETURE…": "SAVED. CLOSING…",
    "Discarding draft…": "Discarding draft…",
    "Impossible de fermer Notepad sans risquer les autres onglets. Réessaie DISCARD+CLOSE.": "Could not safely close Notepad without risking other tabs. Retry DISCARD+CLOSE.",
    "Notepad ne s'est pas fermé. Ferme la boîte de dialogue puis réessaie FERMER.": "Notepad did not close. Dismiss its dialog, then retry CLOSE.",
    "Fichier JSON invalide — non enregistré": "Invalid JSON — not saved",
    "Notepad est introuvable ; impossible d'enregistrer.": "Notepad was not found; cannot save.",
    "Notepad n'est pas au premier plan ; saisie suspendue.": "Notepad is not foreground; input paused.",
    "ENREGISTREMENT DU JSON…": "SAVING JSON…",
    "IGNORER + FERMER": "DISCARD + CLOSE",
    "État :": "State:",
    "CHOISIR DS4WINDOWS.EXE": "SELECT DS4WINDOWS.EXE",
    "SÉLECTIONNER / OUVRIR": "SELECT / OPEN",
    "ANNULER": "CANCEL",
    "Toutes les applications ouvertes seront fermées avant l'arrêt.": "All open apps will close before shutdown.",
    "ÉTEINDRE LE PC ?": "SHUT DOWN THE PC?",
    "Impossible de fermer Notepad sans risquer les autres onglets. Réessaie DISCARD+CLOSE.": "Could not close Notepad safely without risking other tabs. Retry DISCARD+CLOSE.",
    "Lancement automatique activé": "AUTOSTART ENABLED",
    "Lancement automatique désactivé": "AUTOSTART DISABLED",
    "CLAVIER": "KEYBOARD",
    "Clavier manette / Windows": "Controller keyboard",
    "DS4 ON / OFF": "DS4 ON / OFF",
    "CONFIG DS4": "DS4 CONFIG",
    "RETOUR HUB": "BACK TO HUB",
    "BT ON / OFF": "BT ON / OFF",
    "ÉTEINDRE LE PC ?": "SHUT DOWN PC?",
    "100% FIXE": "100% FIXED",
    "LUM :": "BRI :",
    "LUM : ": "BRI : ",
    "DÉMARRAGE…": "STARTING…",
    "ARRÊT…": "STOPPING…",
    "RESET BT…": "BT RESET…",
    "NON CONFIGURÉ": "NOT CONFIGURED",
    "ERREUR": "ERROR",
    "ON · JENNALZHub": "ON · JENNALZHub",
    "ON · PC MODE": "ON · PC MODE",
    "ON · MANUEL": "ON · MANUAL",
    "Manette absente": "No controller",
    "PS : non mappé": "PS: unmapped",
    "Feishin : OK": "Feishin: OK",
    "Feishin : OFF": "Feishin: OFF",
    "Aucun morceau en lecture": "No track playing",
    "Titre inconnu": "Unknown title",
    "Artiste inconnu": "Unknown artist",
    "Album inconnu": "Unknown album",
    "non renseigné": "unavailable",
    "indisponible": "unavailable",
    "DÉCONNECTÉ": "DISCONNECTED",
    "Lecture": "Play",
    "Pause": "Pause",
    "Barre rapide": "Quick bar",
    "Saisie envoyée vers la fenêtre active ; le clavier ne prend pas le focus.": "Input is sent to the active window; the keyboard does not steal focus.",
    "Clique d'abord dans un champ texte de l'application à utiliser, puis ouvre Clavier manette.": "Click inside a text field first, then open Controller keyboard.",
    "Le Bloc-notes de configuration Feishin est ignoré. Clique dans le champ texte de ton application cible.": "The Feishin config Notepad is ignored. Click in your target app's text field.",
    "La fenêtre cible a perdu le focus. Ferme puis rouvre Clavier.": "Target window lost focus. Click back in the text field.",
    "Windows n'a pas accepté la saisie. Vérifie le champ actif.": "Windows did not accept input. Check the active field.",
    "Clavier Windows disponible uniquement sous Windows.": "Controller keyboard is only available on Windows.",
    "Ce PC — lecteurs et dossiers utilisateur": "This PC — drives and user folders",
    "[..] Dossier précédent": "[..] Parent folder",
    "[ACCÈS REFUSÉ]": "[ACCESS DENIED]",
    "↑ / ↓ : choisir   •   → : ouvrir   •   ← / ○ : dossier précédent   •   ✕ : sélectionner": "↑ / ↓: navigate   •   →: open   •   ← / ○: parent folder   •   ✕: select",
    "D-PAD / STICK : NAVIGUER   •   ✕ : TAPER   •   □ : EFFACER   •   △ : ESPACE   •   START : ENTRÉE   •   ○ : FERMER": "D-PAD / STICK: MOVE   •   ✕: TYPE   •   □: BACKSPACE   •   △: SPACE   •   START: ENTER   •   ○: CLOSE",
    "DS4WINDOWS NON CONFIGURÉ": "DS4WINDOWS NOT CONFIGURED",
    "IMPOSSIBLE DE DÉMARRER DS4WINDOWS": "CANNOT START DS4WINDOWS",
    "Config": "Settings",
    "JSON Feishin": "Feishin JSON",
    "Retour": "Back",
    "Aucun élément correspondant": "No matching items",
    "CHARGER PLUS": "LOAD MORE",
    "Suite": "More",
    "LIRE L'ALBUM": "PLAY ALBUM",
    "Mélange": "Shuffle",
    "TOUT LIRE": "PLAY ALL",
    "SERVEUR MUSICAL NON CONFIGURÉ": "MUSIC SERVER NOT CONFIGURED",
    "SERVEUR NON CONFIGURÉ": "SERVER NOT CONFIGURED",
    "AUCUN ID": "NO TRACK ID",
    "PRÉPARATION PLAYLIST": "PREPARING PLAYLIST",
    "ERREUR PLAYLIST": "PLAYLIST ERROR",
    "FEISHIN NON PRÊT": "FEISHIN NOT READY",
    "ENVOYÉ À FEISHIN": "SENT TO FEISHIN",
    "FEISHIN NON CONNECTÉ": "FEISHIN NOT CONNECTED",
    "DÉLAI DÉPASSÉ": "REQUEST TIMED OUT",
    "CHARGEMENT DES GENRES": "LOADING GENRES",
    "CHARGEMENT DU GENRE": "LOADING GENRE",
    "ERREUR GENRES": "GENRES ERROR",
    "AUCUN GENRE": "NO GENRES",
    "ERREUR MORCEAUX": "TRACKS ERROR",
    "GENRE VIDE": "EMPTY GENRE",
    "CHARGEMENT DES TITRES": "LOADING TRACKS",
    "CHARGEMENT DES ALBUMS": "LOADING ALBUMS",
    "CHARGEMENT DES ARTISTES": "LOADING ARTISTS",
    "ERREUR ARTISTES": "ARTISTS ERROR",
    "CHARGEMENT DE L'ARTISTE": "LOADING ARTIST",
    "ERREUR ALBUMS": "ALBUMS ERROR",
    "CHARGEMENT DES FAVORIS": "LOADING FAVORITES",
    "ERREUR FAVORIS": "FAVORITES ERROR",
    "AUCUN FAVORI": "NO FAVORITES",
    "CHARGEMENT DES RÉCENTS": "LOADING RECENT",
    "ERREUR RÉCENTS": "RECENT ERROR",
    "AJOUT D'APPAREIL NON CONFIRMÉ": "DEVICE PAIRING NOT CONFIRMED",
    "RÉESSAYER": "RETRY",
    "Ouvrir Ajouter un appareil": "Open Add a device",
    "Retour JENNALZHub": "Back to JENNALZHub",
    "TV MODE": "TV MODE",
    "CONSOLE MODE": "CONSOLE MODE",
    "PC MODE": "PC MODE",
    "STREAMING": "STREAMING",
    "Kodi": "Kodi",
    "Playnite Fullscreen": "Playnite Fullscreen",
    "Chargement en cours…": "Loading…",
    "EXTINCTION": "SHUTTING DOWN",
    "Arrêt en cours…": "Powering off…",
    "BUREAU WINDOWS": "WINDOWS DESKTOP",
    "Préparation du bureau et de la barre des tâches…": "Preparing desktop and taskbar…",
    "Éteindre le PC": "Power off PC",
    "Le démarrage avant le bureau est géré par Shell Mode dans l'installateur. Pour revenir au bureau Windows, utilise le raccourci Restore Windows Explorer.": "Pre-desktop launch is managed by Shell Mode in the installer. To return to the Windows desktop, use the Restore Windows Explorer shortcut.",
}

KODI_STORE_APP_ID = "XBMCFoundation.Kodi_4n2hpmxwrvr6p!Kodi"
WINHUB_CONFIG_PATH = Path(__file__).resolve().with_name("winhub_config.json")
WINHUB_RUNTIME_DIR = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "WinHub"
PC_MODE_EXIT_MARKER = WINHUB_RUNTIME_DIR / "pc_mode_exit.flag"


def _project_asset_path(*parts: str) -> Path | None:
    """Resolve bundled JENNALZ branding/resources in source and PyInstaller builds."""
    candidates: list[Path] = []
    try:
        here = Path(__file__).resolve().parent
        candidates.append(here.joinpath(*parts))
        candidates.append(here.parent.joinpath(*parts))
    except Exception:
        pass
    bundle_root = getattr(sys, "_MEIPASS", None)
    if bundle_root:
        candidates.append(Path(bundle_root).joinpath(*parts))
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _clear_pc_mode_exit_marker() -> None:
    """Remove a stale clean-exit marker when JENNALZHub starts."""
    try:
        PC_MODE_EXIT_MARKER.unlink(missing_ok=True)
    except Exception:
        log.debug("Could not clear PC MODE exit marker", exc_info=True)


def _write_pc_mode_exit_marker() -> None:
    """Tell win_hub_shell.py that Explorer should be shown after this clean exit."""
    try:
        WINHUB_RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        PC_MODE_EXIT_MARKER.write_text(datetime.now().isoformat(timespec="seconds"), encoding="utf-8")
        log.info("PC MODE clean-exit marker written: %s", PC_MODE_EXIT_MARKER)
    except Exception:
        log.exception("Could not write PC MODE clean-exit marker")



def _load_winhub_config() -> dict:
    """Charge la configuration générale de JENNALZHub, distincte de Feishin."""
    defaults = {
        "kodi_exe": "",
        "playnite_exe": "",
        "ds4windows_exe": "",
        "autostart_prompted": False,
        "autostart_enabled": False,
        "language": "fr",
        "ds4windows_auto_start_pc": False,  # DS4 démarre uniquement via le bouton ON de WinBar
        "ds4windows_stop_on_tv_console": True,  # Arrêt avant TV/CONSOLE MODE
    }
    try:
        if not WINHUB_CONFIG_PATH.exists():
            WINHUB_CONFIG_PATH.write_text(
                json.dumps(defaults, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            return defaults
        data = json.loads(WINHUB_CONFIG_PATH.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict):
            merged = {**defaults, **data}
            # DS4Windows is now strictly opt-in: it must only run after the
            # user presses DS4 ON in WinBar. Migrate the old automatic default
            # (including a value written by an earlier JENNALZHub build) to OFF.
            if merged.get("ds4windows_auto_start_pc") is not False:
                merged["ds4windows_auto_start_pc"] = False
                log.info("Migrated DS4Windows PC auto-start to OFF; explicit WinBar ON is required")
            # Add new defaults while preserving every unrelated user setting.
            if any(key not in data for key in defaults) or data.get("ds4windows_auto_start_pc") is not False:
                try:
                    WINHUB_CONFIG_PATH.write_text(
                        json.dumps(merged, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8",
                    )
                    log.info("JENNALZHub config defaults/migration saved without removing existing values")
                except OSError:
                    log.exception("Could not persist JENNALZHub config defaults")
            return merged
        log.warning("JENNALZHub config is not a JSON object; defaults used")
    except Exception:
        log.exception("Could not read JENNALZHub config: %s", WINHUB_CONFIG_PATH)
    return defaults


def _save_winhub_config_value(key: str, value) -> bool:
    """Save one JENNALZHub setting atomically without deleting unrelated JSON keys."""
    temp_path = WINHUB_CONFIG_PATH.with_suffix(WINHUB_CONFIG_PATH.suffix + ".tmp")
    try:
        if WINHUB_CONFIG_PATH.exists():
            raw = json.loads(WINHUB_CONFIG_PATH.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                raise ValueError("winhub_config.json doit contenir un objet JSON.")
            data = raw
        else:
            data = {}
        data[key] = value
        temp_path.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        os.replace(temp_path, WINHUB_CONFIG_PATH)
        log.info("JENNALZHub config updated safely: %s=%r", key, value)
        return True
    except Exception:
        log.exception("Could not save JENNALZHub config key %s", key)
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def _get_kodi_exe_override() -> str | None:
    value = _load_winhub_config().get("kodi_exe", "")
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = os.path.expandvars(os.path.expanduser(value.strip().strip('"')))
    if os.path.isdir(candidate):
        candidate = os.path.join(candidate, "kodi.exe")
    return os.path.abspath(candidate)


def _get_playnite_exe_override() -> str | None:
    value = _load_winhub_config().get("playnite_exe", "")
    if not isinstance(value, str) or not value.strip():
        return None
    candidate = os.path.expandvars(os.path.expanduser(value.strip().strip('"')))
    path = Path(candidate)
    if path.is_dir():
        for name in ("Playnite.FullscreenApp.exe", "Playnite.DesktopApp.exe", "Playnite.exe"):
            probe = path / name
            if probe.is_file():
                return str(probe.resolve())
    return str(path.resolve())


def _find_playnite_exe_deep() -> str | None:
    # Search config, known folders, App Paths, uninstall registry and Start Menu shortcuts.
    started = time.monotonic()
    log.info("Playnite discovery started")
    configured = _get_playnite_exe_override()
    if configured and os.path.isfile(configured) and Path(configured).name.casefold() in {
        "playnite.fullscreenapp.exe", "playnite.desktopapp.exe", "playnite.exe"
    }:
        log.info("Playnite found from playnite_exe config: %s", configured)
        return configured

    local = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
    roaming = Path(os.environ.get("APPDATA", str(Path.home())))
    program_files = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files"))
    program_files_x86 = Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"))
    program_data = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
    bases = [
        local / "Playnite", local / "Programs" / "Playnite",
        roaming / "Playnite", program_files / "Playnite",
        program_files_x86 / "Playnite", program_data / "Playnite",
        Path(r"C:\Playnite"), Path(r"C:\Apps\Playnite"),
        Path(r"C:\PortableApps\Playnite"),
    ]
    exe_names = ("Playnite.FullscreenApp.exe", "Playnite.DesktopApp.exe", "Playnite.exe")
    for base in bases:
        for name in exe_names:
            candidate = base / name
            try:
                if candidate.is_file():
                    result = str(candidate.resolve())
                    log.info("Playnite found in standard path: %s", result)
                    return result
            except OSError:
                continue

    if IS_WINDOWS:
        try:
            import winreg
            uninstall_roots = (
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            )
            for hive, base_key in uninstall_roots:
                for access in (getattr(winreg, "KEY_WOW64_64KEY", 0), getattr(winreg, "KEY_WOW64_32KEY", 0)):
                    try:
                        with winreg.OpenKey(hive, base_key, 0, winreg.KEY_READ | access) as parent:
                            count = winreg.QueryInfoKey(parent)[0]
                            for index in range(count):
                                try:
                                    sub_name = winreg.EnumKey(parent, index)
                                    with winreg.OpenKey(parent, sub_name) as item:
                                        display, _ = winreg.QueryValueEx(item, "DisplayName")
                                        if "playnite" not in str(display).casefold():
                                            continue
                                        values = {}
                                        for key_name in ("InstallLocation", "DisplayIcon"):
                                            try:
                                                values[key_name], _ = winreg.QueryValueEx(item, key_name)
                                            except OSError:
                                                pass
                                    candidates = []
                                    install = str(values.get("InstallLocation", "")).strip().strip('"')
                                    icon = str(values.get("DisplayIcon", "")).strip().strip('"')
                                    if icon:
                                        icon = icon.split(",", 1)[0].strip().strip('"')
                                        candidates.append(Path(icon))
                                    if install:
                                        candidates.extend(Path(install) / name for name in exe_names)
                                    for candidate in candidates:
                                        if candidate.is_file() and candidate.name.casefold() in {n.casefold() for n in exe_names}:
                                            result = str(candidate.resolve())
                                            log.info("Playnite found through uninstall registry: %s", result)
                                            return result
                                except OSError:
                                    continue
                    except OSError:
                        continue
            app_paths = (
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Playnite.FullscreenApp.exe",
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Playnite.DesktopApp.exe",
                r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Playnite.exe",
            )
            for key_path in app_paths:
                for hive, subkey in (
                    (winreg.HKEY_CURRENT_USER, key_path),
                    (winreg.HKEY_LOCAL_MACHINE, key_path),
                    (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node" + "\\" + key_path.split("SOFTWARE\\", 1)[-1]),
                ):
                    try:
                        with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as key:
                            value, _ = winreg.QueryValueEx(key, "")
                        candidate = Path(os.path.expandvars(str(value).strip().strip('"')))
                        if candidate.is_file():
                            log.info("Playnite found through App Paths: %s", candidate)
                            return str(candidate.resolve())
                    except OSError:
                        continue
        except Exception:
            log.debug("Playnite registry discovery failed", exc_info=True)

        # Resolve Start Menu .lnk shortcuts using the built-in Windows Script Host COM object.
        start_roots = [
            roaming / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            program_data / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        ]
        roots_literal = ", ".join("'" + str(item).replace("'", "''") + "'" for item in start_roots)
        ps = f'''
$ErrorActionPreference = 'SilentlyContinue'
$roots = @({roots_literal})
$wsh = New-Object -ComObject WScript.Shell
foreach ($root in $roots) {{
  if (Test-Path -LiteralPath $root) {{
    Get-ChildItem -LiteralPath $root -Filter '*Playnite*.lnk' -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 30 | ForEach-Object {{
      $shortcut = $wsh.CreateShortcut($_.FullName)
      if ($shortcut.TargetPath -and (Test-Path -LiteralPath $shortcut.TargetPath)) {{ $shortcut.TargetPath }}
    }}
  }}
}}
'''
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", ps],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, timeout=8, creationflags=NO_WINDOW_FLAGS, check=False,
            )
            for raw in result.stdout.splitlines():
                candidate = Path(raw.strip().strip('"'))
                if candidate.is_file() and candidate.name.casefold() in {n.casefold() for n in exe_names}:
                    log.info("Playnite found through Start Menu shortcut: %s", candidate)
                    return str(candidate.resolve())
        except Exception:
            log.debug("Playnite Start Menu shortcut discovery failed", exc_info=True)

    found = shutil.which("Playnite.FullscreenApp.exe") or shutil.which("Playnite.DesktopApp.exe") or shutil.which("Playnite.exe")
    if found and os.path.isfile(found):
        log.info("Playnite found on PATH: %s", found)
        return os.path.abspath(found)
    log.info("Playnite discovery finished: not found (elapsed=%.2fs)", time.monotonic() - started)
    return None


def _find_ds4windows_exe() -> str | None:
    """Use ONLY the DS4Windows path explicitly selected by the user; no autodetection."""
    config = _load_winhub_config()
    configured = config.get("ds4windows_exe", "")
    if not isinstance(configured, str) or not configured.strip():
        log.info("DS4Windows path is intentionally manual; no ds4windows_exe configured")
        return None
    candidate = os.path.expandvars(os.path.expanduser(configured.strip().strip('"')))
    if os.path.isdir(candidate):
        candidate = os.path.join(candidate, "DS4Windows.exe")
    if os.path.isfile(candidate) and Path(candidate).name.casefold() == "ds4windows.exe":
        resolved = os.path.abspath(candidate)
        log.info("DS4Windows path loaded from manual user configuration: %s", resolved)
        return resolved
    log.warning("Manually configured DS4Windows path does not exist or is invalid: %s", candidate)
    return None


def _configure_ds4windows_start_minimized(exe_path: str) -> bool:
    """Set classic DS4Windows to start minimized and prefer its notification-area tray.

    DS4Windows stores these app-window preferences in Profiles.xml. The helper
    touches only startMinimized/minimizeToTaskbar, creates a one-time backup,
    and leaves every other profile/controller setting unchanged. If a build
    stores settings elsewhere (or is first-run), JENNALZHub still supplies a
    minimized Windows startup state as a fallback.
    """
    exe = Path(exe_path).resolve()
    appdata = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    local = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    profile_candidates = [
        exe.parent / "Profiles.xml",  # portable DS4Windows layout
        appdata / "DS4Windows" / "Profiles.xml",
        local / "DS4Windows" / "Profiles.xml",
        Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents" / "DS4Windows" / "Profiles.xml",
    ]

    seen: set[str] = set()
    candidates: list[Path] = []
    for candidate in profile_candidates:
        key = os.path.normcase(os.path.abspath(str(candidate)))
        if key not in seen and candidate.is_file():
            seen.add(key)
            candidates.append(candidate)

    if not candidates:
        log.info(
            "No classic DS4Windows Profiles.xml found; will use Windows minimized-start fallback only"
        )
        return False

    # Prefer the file beside the selected executable (portable mode); otherwise
    # use the standard roaming/local app-data candidates in the order above.
    target = candidates[0]
    try:
        text = target.read_text(encoding="utf-8-sig")
        if not re.search(r"<\s*(?:Profile|DS4Windows)\b", text, flags=re.IGNORECASE):
            log.warning("DS4Windows Profiles.xml has an unrecognized root; not editing: %s", target)
            return False

        updated = text
        desired_values = {
            "startMinimized": "True",
            "minimizeToTaskbar": "False",
        }
        for tag, value in desired_values.items():
            pattern = re.compile(
                rf"(<\s*{re.escape(tag)}\b[^>]*>).*?(</\s*{re.escape(tag)}\s*>)",
                flags=re.IGNORECASE | re.DOTALL,
            )
            if pattern.search(updated):
                updated = pattern.sub(lambda match, v=value: match.group(1) + v + match.group(2), updated, count=1)
            else:
                root_close = re.search(r"</\s*(?:Profile|DS4Windows)\s*>", updated, flags=re.IGNORECASE)
                if not root_close:
                    log.warning("No DS4Windows XML root closing tag found in %s", target)
                    return False
                insertion = f"\n  <{tag}>{value}</{tag}>\n"
                updated = updated[:root_close.start()] + insertion + updated[root_close.start():]

        if updated != text:
            backup = target.with_suffix(target.suffix + ".winhub.bak")
            if not backup.exists():
                shutil.copy2(target, backup)
            temp = target.with_suffix(target.suffix + ".winhub.tmp")
            temp.write_text(updated, encoding="utf-8")
            os.replace(temp, target)
            log.info(
                "Configured DS4Windows start minimized/tray preference in %s (backup=%s)",
                target, backup,
            )
        else:
            log.info("DS4Windows already configured to start minimized/tray in %s", target)
        return True
    except Exception:
        log.exception("Could not configure DS4Windows start-minimized settings in %s", target)
        return False


IS_WINDOWS = os.name == "nt"
NO_WINDOW_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED_PROCESS_FLAGS = getattr(subprocess, "DETACHED_PROCESS", 0)
CREATE_NEW_PROCESS_GROUP_FLAGS = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
SW_HIDE = 0
SW_MINIMIZE = 6
SW_SHOWMINNOACTIVE = 7
SW_RESTORE = 9
SW_SHOW = 5
SW_MAXIMIZE = 3
HWND_TOP = wintypes.HWND(0)
HWND_TOPMOST = wintypes.HWND(-1)
HWND_NOTOPMOST = wintypes.HWND(-2)
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
GA_ROOT = 2
WM_CLOSE = 0x0010
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14
HC_ACTION = 0
LLKHF_INJECTED = 0x00000010
LLMHF_INJECTED = 0x00000001
JENNALZ_OSK_EXTRA_INFO = 0x4A4E4C5A
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

VK_LBUTTON = 0x01
VK_ESCAPE = 0x1B
VK_LEFT = 0x25
VK_UP = 0x26
VK_RIGHT = 0x27
VK_DOWN = 0x28
VK_RETURN = 0x0D
VK_BACK = 0x08
VK_SPACE = 0x20
VK_TAB = 0x09
VK_O = 0x4F
VK_SHIFT = 0x10
INPUT_KEYBOARD = 1
INPUT_MOUSE = 0
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.EnumChildWindows.argtypes = [wintypes.HWND, WNDENUMPROC, wintypes.LPARAM]
    user32.EnumChildWindows.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.FindWindowExW.argtypes = [
        wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR,
    ]
    user32.FindWindowExW.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.SetCursorPos.restype = wintypes.BOOL
    # System cursors are replaced with a transparent cursor outside PC MODE.
    user32.CreateCursor.argtypes = [wintypes.HINSTANCE, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
    user32.CreateCursor.restype = wintypes.HANDLE
    user32.SetSystemCursor.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    user32.SetSystemCursor.restype = wintypes.BOOL
    user32.DestroyCursor.argtypes = [wintypes.HANDLE]
    user32.DestroyCursor.restype = wintypes.BOOL
    user32.SystemParametersInfoW.argtypes = [wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
    user32.SystemParametersInfoW.restype = wintypes.BOOL
    user32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
    user32.InvalidateRect.restype = wintypes.BOOL
    user32.UpdateWindow.argtypes = [wintypes.HWND]
    user32.UpdateWindow.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.IsWindow.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.AttachThreadInput.restype = wintypes.BOOL
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.SetActiveWindow.argtypes = [wintypes.HWND]
    user32.SetActiveWindow.restype = wintypes.HWND
    user32.SetFocus.argtypes = [wintypes.HWND]
    user32.SetFocus.restype = wintypes.HWND
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    kernel32.GetCurrentThreadId.argtypes = []
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.GetCurrentProcess.argtypes = []
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel32.GetModuleFileNameW.restype = wintypes.DWORD
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.ReadFile.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
    ]
    kernel32.ReadFile.restype = wintypes.BOOL
    kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.SetEvent.argtypes = [wintypes.HANDLE]
    kernel32.SetEvent.restype = wintypes.BOOL
    kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
    kernel32.ResetEvent.restype = wintypes.BOOL
    kernel32.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    kernel32.CancelIoEx.restype = wintypes.BOOL
    kernel32.GetOverlappedResult.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
    ]
    kernel32.GetOverlappedResult.restype = wintypes.BOOL
    kernel32.WaitForMultipleObjects.argtypes = [
        wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD,
    ]
    kernel32.WaitForMultipleObjects.restype = wintypes.DWORD
    user32.GetRawInputDeviceList.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(wintypes.UINT), wintypes.UINT,
    ]
    user32.GetRawInputDeviceList.restype = wintypes.UINT
    user32.GetRawInputDeviceInfoW.argtypes = [
        wintypes.HANDLE, wintypes.UINT, ctypes.c_void_p, ctypes.POINTER(wintypes.UINT),
    ]
    user32.GetRawInputDeviceInfoW.restype = wintypes.UINT

    class RAWINPUTDEVICELIST(ctypes.Structure):
        _fields_ = [("hDevice", wintypes.HANDLE), ("dwType", wintypes.DWORD)]

    class _RID_DEVICE_INFO_MOUSE(ctypes.Structure):
        _fields_ = [
            ("dwId", wintypes.DWORD),
            ("dwNumberOfButtons", wintypes.DWORD),
            ("dwSampleRate", wintypes.DWORD),
            ("fHasHorizontalWheel", wintypes.BOOL),
        ]

    class _RID_DEVICE_INFO_KEYBOARD(ctypes.Structure):
        _fields_ = [
            ("dwType", wintypes.DWORD),
            ("dwSubType", wintypes.DWORD),
            ("dwKeyboardMode", wintypes.DWORD),
            ("dwNumberOfFunctionKeys", wintypes.DWORD),
            ("dwNumberOfIndicators", wintypes.DWORD),
            ("dwNumberOfKeysTotal", wintypes.DWORD),
        ]

    class _RID_DEVICE_INFO_HID(ctypes.Structure):
        _fields_ = [
            ("dwVendorId", wintypes.DWORD),
            ("dwProductId", wintypes.DWORD),
            ("dwVersionNumber", wintypes.DWORD),
            ("usUsagePage", ctypes.c_uint16),
            ("usUsage", ctypes.c_uint16),
        ]

    class _RID_DEVICE_INFO_UNION(ctypes.Union):
        _fields_ = [
            ("mouse", _RID_DEVICE_INFO_MOUSE),
            ("keyboard", _RID_DEVICE_INFO_KEYBOARD),
            ("hid", _RID_DEVICE_INFO_HID),
        ]

    class RID_DEVICE_INFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("dwType", wintypes.DWORD),
            ("u", _RID_DEVICE_INFO_UNION),
        ]

    class _OVERLAPPED(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_size_t),
            ("InternalHigh", ctypes.c_size_t),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD), ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class MSLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("pt", wintypes.POINT),
            ("mouseData", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    HOOKPROC = ctypes.WINFUNCTYPE(
        ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
    )
    user32.SetWindowsHookExW.argtypes = [
        ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD,
    ]
    user32.SetWindowsHookExW.restype = wintypes.HANDLE
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
    user32.UnhookWindowsHookEx.restype = wintypes.BOOL
    user32.CallNextHookEx.argtypes = [
        wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
    ]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t

    ULONG_PTR = ctypes.c_size_t

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG), ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD), ("dwExtraInfo", ULONG_PTR),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("union", _INPUTUNION)]

    INPUT = _INPUT
    KEYBDINPUT = _KEYBDINPUT
    MOUSEINPUT = _MOUSEINPUT
    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
else:
    INPUT = None
    KEYBDINPUT = None
    MOUSEINPUT = None
    KBDLLHOOKSTRUCT = None
    MSLLHOOKSTRUCT = None
    HOOKPROC = None


# ----------------------- Immersive display presentation -----------------------

_SYSTEM_CURSORS_HIDDEN = False
_SYSTEM_CURSOR_LAST_FAILURE_AT = 0.0
_SYSTEM_CURSOR_IDS = (
    32512,  # OCR_NORMAL
    32513,  # OCR_IBEAM
    32514,  # OCR_WAIT
    32515,  # OCR_CROSS
    32516,  # OCR_UP
    32642,  # OCR_SIZENWSE
    32643,  # OCR_SIZENESW
    32644,  # OCR_SIZEWE
    32645,  # OCR_SIZENS
    32646,  # OCR_SIZEALL
    32648,  # OCR_NO
    32649,  # OCR_HAND
    32650,  # OCR_APPSTARTING
)
SPI_SETCURSORS = 0x0057
SPIF_SENDCHANGE = 0x0002


def hide_system_cursors() -> bool:
    """Temporarily replace Windows system cursors with transparent cursors.

    This is system-wide, so it also covers Kodi/Playnite windows. PC MODE and
    process shutdown restore the user's currently selected Windows cursor scheme.
    """
    global _SYSTEM_CURSORS_HIDDEN, _SYSTEM_CURSOR_LAST_FAILURE_AT
    if not IS_WINDOWS:
        return False
    if _SYSTEM_CURSORS_HIDDEN:
        return True
    if time.monotonic() - _SYSTEM_CURSOR_LAST_FAILURE_AT < 3.0:
        return False
    try:
        # A monochrome cursor uses 1 bit per pixel. AND=all ones and XOR=all
        # zeroes makes every pixel transparent.
        row_bytes = ((32 + 15) // 16) * 2
        mask_size = row_bytes * 32
        and_plane = (ctypes.c_ubyte * mask_size)(*([0xFF] * mask_size))
        xor_plane = (ctypes.c_ubyte * mask_size)(*([0x00] * mask_size))
        instance = kernel32.GetModuleHandleW(None)
        changed = 0
        for cursor_id in _SYSTEM_CURSOR_IDS:
            cursor = user32.CreateCursor(
                instance, 0, 0, 32, 32,
                ctypes.cast(and_plane, ctypes.c_void_p),
                ctypes.cast(xor_plane, ctypes.c_void_p),
            )
            if not cursor:
                raise ctypes.WinError(ctypes.get_last_error())
            if not user32.SetSystemCursor(cursor, cursor_id):
                user32.DestroyCursor(cursor)
                raise ctypes.WinError(ctypes.get_last_error())
            changed += 1
        _SYSTEM_CURSORS_HIDDEN = True
        log.info("Windows system cursor scheme hidden with transparent cursors (%s types)", changed)
        return True
    except Exception:
        log.exception("Could not hide all Windows system cursors; restoring the current cursor scheme")
        try:
            user32.SystemParametersInfoW(SPI_SETCURSORS, 0, None, SPIF_SENDCHANGE)
        except Exception:
            log.exception("Could not restore Windows cursor scheme after partial hide")
        _SYSTEM_CURSORS_HIDDEN = False
        _SYSTEM_CURSOR_LAST_FAILURE_AT = time.monotonic()
        return False


def restore_system_cursors() -> bool:
    """Reload the user's selected Windows cursor scheme after immersive mode."""
    global _SYSTEM_CURSORS_HIDDEN
    if not IS_WINDOWS:
        return False
    if not _SYSTEM_CURSORS_HIDDEN:
        return True
    try:
        ok = bool(user32.SystemParametersInfoW(SPI_SETCURSORS, 0, None, SPIF_SENDCHANGE))
        if ok:
            _SYSTEM_CURSORS_HIDDEN = False
            log.info("Windows system cursor scheme restored")
        else:
            log.warning("SystemParametersInfo(SPI_SETCURSORS) failed; Win32 error=%s", ctypes.get_last_error())
        return ok
    except Exception:
        log.exception("Could not restore Windows system cursors")
        return False


# Always restore the normal cursor scheme on a clean process exit, including
# exceptions handled by the shell supervisor.
atexit.register(restore_system_cursors)

VIDEO_POWER_SUBGROUP = "7516b95f-f776-4464-8c53-06167f40cc99"
VIDEO_BRIGHTNESS_SETTING = "aded5e82-b909-4619-9949-f5d71dac0bcb"
ENERGY_SAVER_SUBGROUP = "de830923-a562-41af-a086-e3a2c6bad2da"
ENERGY_SAVER_BRIGHTNESS_SETTING = "13d09884-f74e-474a-a852-b6bde8ad03a8"


def _run_powercfg_brightness(percent: int) -> bool:
    """Set AC, DC and Energy Saver brightness policy without changing other power settings."""
    if not IS_WINDOWS:
        return False
    percent = max(0, min(100, int(percent)))
    commands = [
        ["powercfg.exe", "/setacvalueindex", "SCHEME_CURRENT", VIDEO_POWER_SUBGROUP, VIDEO_BRIGHTNESS_SETTING, str(percent)],
        ["powercfg.exe", "/setdcvalueindex", "SCHEME_CURRENT", VIDEO_POWER_SUBGROUP, VIDEO_BRIGHTNESS_SETTING, str(percent)],
        # ESBRIGHTNESS is Windows Battery Saver / Energy Saver's dimming factor.
        ["powercfg.exe", "/setacvalueindex", "SCHEME_CURRENT", ENERGY_SAVER_SUBGROUP, ENERGY_SAVER_BRIGHTNESS_SETTING, str(percent)],
        ["powercfg.exe", "/setdcvalueindex", "SCHEME_CURRENT", ENERGY_SAVER_SUBGROUP, ENERGY_SAVER_BRIGHTNESS_SETTING, str(percent)],
    ]
    failures = []
    for command in commands:
        try:
            result = subprocess.run(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, timeout=8,
                creationflags=NO_WINDOW_FLAGS,
            )
            if result.returncode != 0:
                failures.append((" ".join(command[1:]), (result.stderr or result.stdout or "").strip()))
        except Exception as exc:
            failures.append((" ".join(command[1:]), f"{type(exc).__name__}: {exc}"))
    try:
        active = subprocess.run(
            ["powercfg.exe", "/setactive", "SCHEME_CURRENT"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=8, creationflags=NO_WINDOW_FLAGS,
        )
        if active.returncode != 0:
            failures.append(("/setactive SCHEME_CURRENT", (active.stderr or active.stdout or "").strip()))
    except Exception as exc:
        failures.append(("/setactive SCHEME_CURRENT", f"{type(exc).__name__}: {exc}"))

    if failures:
        log.warning("Some Windows brightness power settings were unavailable at %s%%: %s", percent, failures)
        return False
    log.info("Windows AC/DC and Energy Saver brightness policies set to %s%%", percent)
    return True


def _set_wmi_monitor_brightness(percent: int) -> bool:
    """Set all active WMI-controlled internal displays to a brightness percentage."""
    if not IS_WINDOWS:
        return False
    percent = max(0, min(100, int(percent)))
    powershell = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    executable = str(powershell) if powershell.is_file() else "powershell.exe"
    script = (
        "$ErrorActionPreference='Stop'; "
        "$monitors=@(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | Where-Object { $_.Active }); "
        "if ($monitors.Count -eq 0) { throw 'No active WMI brightness-compatible monitor'; }; "
        f"foreach ($m in $monitors) {{ $r=Invoke-CimMethod -InputObject $m -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={percent}}}; "
        "if ([int]$r.ReturnValue -ne 0) { throw ('WmiSetBrightness failed: ' + $r.ReturnValue); } }; "
        "Write-Output ('OK:' + $monitors.Count)"
    )
    try:
        result = subprocess.run(
            [executable, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", script],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, timeout=14, creationflags=NO_WINDOW_FLAGS,
        )
        if result.returncode == 0 and "OK:" in (result.stdout or ""):
            log.debug("WMI monitor brightness applied: %s%% (%s)", percent, result.stdout.strip())
            return True
        detail = (result.stderr or result.stdout or f"PowerShell exit code {result.returncode}").strip()
        raise RuntimeError(detail[:900])
    except Exception:
        log.debug("WMI monitor brightness request failed (%s%%)", percent, exc_info=True)
        return False


# Dark palette and console
BG = "#080C16"
PANEL = "#121B2E"
TEXT = "#F5F7FF"
MUTED = "#94A3BD"
ACCENT = "#7AA2F7"
MINT = "#5CE1C6"
VIOLET = "#B48EAD"

PS_BUTTON_INDEX = 10
PS4_PYGAME2_PS_BUTTON_INDEX = 5
PS4_LEGACY_PS_BUTTON_INDEX = 12
CROSS_FALLBACK_BUTTONS = {0, 1}
DPAD_UP_BUTTON_INDEX = 11
DPAD_DOWN_BUTTON_INDEX = 12
DPAD_LEFT_BUTTON_INDEX = 13
DPAD_RIGHT_BUTTON_INDEX = 14
STICK_DEADZONE = 0.50


class SYSTEM_POWER_STATUS(ctypes.Structure):
    _fields_ = [
        ("ACLineStatus", ctypes.c_ubyte),
        ("BatteryFlag", ctypes.c_ubyte),
        ("BatteryLifePercent", ctypes.c_ubyte),
        ("SystemStatusFlag", ctypes.c_ubyte),
        ("BatteryLifeTime", ctypes.c_ulong),
        ("BatteryFullLifeTime", ctypes.c_ulong),
    ]


def get_battery_text() -> str:
    if not IS_WINDOWS:
        return "BAT N/A"
    try:
        status = SYSTEM_POWER_STATUS()
        if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status)):
            pct = f"{status.BatteryLifePercent}%" if status.BatteryLifePercent <= 100 else "N/A"
            mode = "AC" if status.ACLineStatus == 1 else "BAT"
            return f"{mode} {pct}"
    except Exception:
        log.exception("Battery check failed")
    return "BAT N/A"


def _hwnd_is_valid(hwnd: int | None) -> bool:
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        return bool(user32.IsWindow(wintypes.HWND(hwnd)))
    except Exception:
        return False


def _hwnd_is_visible(hwnd: int | None) -> bool:
    if not _hwnd_is_valid(hwnd):
        return False
    try:
        return bool(user32.IsWindowVisible(wintypes.HWND(hwnd)))
    except Exception:
        return False


def top_level_hwnd(hwnd: int | None) -> int | None:
    if not IS_WINDOWS or not hwnd:
        return hwnd
    try:
        root = user32.GetAncestor(wintypes.HWND(hwnd), GA_ROOT)
        return int(root) if root else int(hwnd)
    except Exception:
        return int(hwnd)


def get_foreground_window() -> int | None:
    if not IS_WINDOWS:
        return None
    try:
        hwnd = user32.GetForegroundWindow()
        return int(hwnd) if hwnd else None
    except Exception:
        return None


def get_window_title(hwnd: int | None) -> str:
    if not _hwnd_is_valid(hwnd):
        return ""
    try:
        length = user32.GetWindowTextLengthW(wintypes.HWND(hwnd))
        if length <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(wintypes.HWND(hwnd), buf, length + 1)
        return buf.value
    except Exception:
        return ""


def get_window_class(hwnd: int | None) -> str:
    if not _hwnd_is_valid(hwnd):
        return ""
    try:
        buf = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(wintypes.HWND(hwnd), buf, 256)
        return buf.value
    except Exception:
        return ""


def get_window_pid(hwnd: int | None) -> int:
    if not _hwnd_is_valid(hwnd):
        return 0
    try:
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return 0


def get_process_image_path(pid: int) -> str | None:
    """Retourne le chemin du processus Windows propriétaire d'une fenêtre."""
    if not IS_WINDOWS or not pid:
        return None
    handle = None
    try:
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            return None
        buffer = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buffer))
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return buffer.value
    except Exception:
        log.debug("Could not query process image path (PID=%s)", pid, exc_info=True)
    finally:
        if handle:
            try:
                kernel32.CloseHandle(handle)
            except Exception:
                pass
    return None


def bring_hwnd_to_front(hwnd: int | None) -> None:
    if not _hwnd_is_valid(hwnd):
        return
    target = top_level_hwnd(hwnd) or hwnd
    handle = wintypes.HWND(target)
    my_tid = int(kernel32.GetCurrentThreadId())
    fg = user32.GetForegroundWindow()
    fg_tid = int(user32.GetWindowThreadProcessId(fg, None)) if fg else 0
    target_tid = int(user32.GetWindowThreadProcessId(handle, None))
    attached: list[int] = []
    try:
        for tid in (fg_tid, target_tid):
            if tid and tid != my_tid and tid not in attached:
                if user32.AttachThreadInput(my_tid, tid, True):
                    attached.append(tid)
        # Never call SW_RESTORE on a non-minimized maximized/fullscreen window
        # (doing so un-maximizes Chrome, Kodi, or Notepad and shifts layout).
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, SW_RESTORE)
        elif not user32.IsWindowVisible(handle):
            user32.ShowWindow(handle, SW_SHOW)
        user32.BringWindowToTop(handle)
        user32.SetActiveWindow(handle)
        user32.SetForegroundWindow(handle)
    except Exception:
        log.exception("Could not bring window to front (HWND=%s)", target)
    finally:
        for tid in reversed(attached):
            try:
                user32.AttachThreadInput(my_tid, tid, False)
            except Exception:
                pass


def focus_hwnd_for_input(hwnd: int | None) -> bool:
    """Activate a mode app and explicitly assign keyboard focus to its window."""
    if not _hwnd_is_valid(hwnd):
        return False
    target = top_level_hwnd(hwnd) or hwnd
    handle = wintypes.HWND(target)
    current_fg = user32.GetForegroundWindow()
    if current_fg and top_level_hwnd(int(current_fg)) == target and not user32.IsIconic(handle):
        return True
    my_tid = int(kernel32.GetCurrentThreadId())
    foreground = current_fg
    fg_tid = int(user32.GetWindowThreadProcessId(foreground, None)) if foreground else 0
    target_tid = int(user32.GetWindowThreadProcessId(handle, None))
    target_pid = get_window_pid(target)
    attached: list[int] = []
    try:
        # Windows restricts SetForegroundWindow. When JENNALZHub is still the
        # foreground process during launch, explicitly grant Kodi/Playnite the
        # temporary right to activate its own window.
        if target_pid:
            try:
                allow_foreground = user32.AllowSetForegroundWindow
                allow_foreground.argtypes = [wintypes.DWORD]
                allow_foreground.restype = wintypes.BOOL
                granted = bool(allow_foreground(wintypes.DWORD(target_pid)))
                log.debug("AllowSetForegroundWindow(PID=%s) -> %s", target_pid, granted)
            except Exception:
                log.debug("AllowSetForegroundWindow unavailable for PID=%s", target_pid, exc_info=True)
        for tid in (fg_tid, target_tid):
            if tid and tid != my_tid and tid not in attached:
                if user32.AttachThreadInput(my_tid, tid, True):
                    attached.append(tid)
        if user32.IsIconic(handle):
            user32.ShowWindow(handle, SW_RESTORE)
        elif not user32.IsWindowVisible(handle):
            user32.ShowWindow(handle, SW_SHOW)
        user32.BringWindowToTop(handle)
        user32.SetForegroundWindow(handle)
        user32.SetActiveWindow(handle)
        user32.SetFocus(handle)
        current = user32.GetForegroundWindow()
        success = bool(current and top_level_hwnd(int(current)) == target)
        log.debug("Explicit mode input focus (HWND=%s, success=%s)", target, success)
        return success
    except Exception:
        log.exception("Could not assign input focus to mode app (HWND=%s)", target)
        return False
    finally:
        for tid in reversed(attached):
            try:
                user32.AttachThreadInput(my_tid, tid, False)
            except Exception:
                pass


def send_key_press(vk: int, extra_info: int = 0) -> bool:
    if not IS_WINDOWS or INPUT is None or KEYBDINPUT is None:
        return False
    try:
        seq = (INPUT * 2)()
        ext = KEYEVENTF_EXTENDEDKEY if vk in (VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN) else 0
        seq[0].type = INPUT_KEYBOARD
        seq[0].union.ki = KEYBDINPUT(vk, 0, ext, 0, extra_info)
        seq[1].type = INPUT_KEYBOARD
        seq[1].union.ki = KEYBDINPUT(vk, 0, ext | KEYEVENTF_KEYUP, 0, extra_info)
        return user32.SendInput(2, seq, ctypes.sizeof(INPUT)) == 2
    except Exception:
        log.exception("SendInput error")
        return False


def send_key_combo(vks: list[int] | tuple[int, ...], extra_info: int = 0) -> bool:
    """Send a short keyboard chord, such as Shift+Tab, to the foreground app."""
    if not IS_WINDOWS or INPUT is None or KEYBDINPUT is None or not vks:
        return False
    try:
        seq = (INPUT * (len(vks) * 2))()
        index = 0
        for vk in vks:
            ext = KEYEVENTF_EXTENDEDKEY if vk in (VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN) else 0
            seq[index].type = INPUT_KEYBOARD
            seq[index].union.ki = KEYBDINPUT(vk, 0, ext, 0, extra_info)
            index += 1
        for vk in reversed(vks):
            ext = KEYEVENTF_EXTENDEDKEY if vk in (VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN) else 0
            seq[index].type = INPUT_KEYBOARD
            seq[index].union.ki = KEYBDINPUT(vk, 0, ext | KEYEVENTF_KEYUP, 0, extra_info)
            index += 1
        return user32.SendInput(len(seq), seq, ctypes.sizeof(INPUT)) == len(seq)
    except Exception:
        log.exception("SendInput keyboard chord failed")
        return False


def send_unicode_text(text: str, extra_info: int = 0) -> bool:
    """Type Unicode text into the current foreground app using SendInput."""
    if not IS_WINDOWS or INPUT is None or KEYBDINPUT is None or not text:
        return False
    try:
        units: list[int] = []
        for char in text:
            code = ord(char)
            if code <= 0xFFFF:
                units.append(code)
            else:
                code -= 0x10000
                units.extend((0xD800 + (code >> 10), 0xDC00 + (code & 0x3FF)))
        seq = (INPUT * (len(units) * 2))()
        index = 0
        for unit in units:
            seq[index].type = INPUT_KEYBOARD
            seq[index].union.ki = KEYBDINPUT(0, unit, 0x0004, 0, extra_info)  # KEYEVENTF_UNICODE
            index += 1
            seq[index].type = INPUT_KEYBOARD
            seq[index].union.ki = KEYBDINPUT(0, unit, 0x0004 | KEYEVENTF_KEYUP, 0, extra_info)
            index += 1
        sent = user32.SendInput(len(seq), seq, ctypes.sizeof(INPUT))
        return sent == len(seq)
    except Exception:
        log.exception("SendInput Unicode text failed")
        return False


def click_screen_point(x: int, y: int) -> bool:
    if not IS_WINDOWS or INPUT is None or MOUSEINPUT is None:
        return False
    try:
        user32.SetCursorPos(int(x), int(y))
        time.sleep(0.04)
        seq = (INPUT * 2)()
        seq[0].type = INPUT_MOUSE
        seq[0].union.mi = MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTDOWN, 0, 0)
        seq[1].type = INPUT_MOUSE
        seq[1].union.mi = MOUSEINPUT(0, 0, 0, MOUSEEVENTF_LEFTUP, 0, 0)
        return user32.SendInput(2, seq, ctypes.sizeof(INPUT)) == 2
    except Exception:
        log.exception("Click at (%s, %s) failed", x, y)
        return False


def find_executable(names: list[str], fallback_paths: list[str]) -> str | None:
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for path in fallback_paths:
        expanded = os.path.expandvars(path)
        if os.path.isfile(expanded):
            return expanded
    for drive_letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        for rel in (
            r"Program Files\Kodi\kodi.exe",
            r"Program Files (x86)\Kodi\kodi.exe",
            r"Kodi\kodi.exe",
        ):
            candidate = f"{drive_letter}:\\{rel}"
            if os.path.isfile(candidate):
                return candidate
    return None


def find_store_app_id(app_name: str) -> str | None:
    """Retrieve a Microsoft Store app ID through Get-StartApps."""
    if not IS_WINDOWS:
        return None
    safe_name = app_name.replace("'", "''")
    script = (
        f"$app = Get-StartApps | Where-Object {{ $_.Name -like '*{safe_name}*' }} | Select-Object -First 1; "
        "if ($app) { Write-Output $app.AppID }"
    )
    try:
        res = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", script],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5,
            creationflags=NO_WINDOW_FLAGS,
        )
        app_id = res.stdout.strip()
        if app_id:
            log.info("Microsoft Store app registered: %s -> %s", app_name, app_id)
            return app_id
        log.info("No Microsoft Store app registered for %s", app_name)
        return None
    except Exception:
        log.exception("find_store_app_id failed for %s", app_name)
        return None


def _get_running_pids(image_name: str) -> list[int]:
    if not IS_WINDOWS:
        return []
    try:
        res = subprocess.run(
            ["tasklist.exe", "/FO", "CSV", "/NH", "/FI", f"IMAGENAME eq {image_name}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=4,
            creationflags=NO_WINDOW_FLAGS,
        )
        pids: list[int] = []
        for row in csv.reader(res.stdout.splitlines()):
            if len(row) >= 2 and Path(row[0]).name.casefold() == image_name.casefold():
                try:
                    pids.append(int(row[1]))
                except (TypeError, ValueError):
                    pass
        return sorted(set(pids))
    except Exception:
        log.debug("Process check failed for %s", image_name, exc_info=True)
        return []


def _is_process_running(image_name: str) -> bool:
    return bool(_get_running_pids(image_name))


def dismiss_explorer_error_dialogs() -> int:
    """Ferme uniquement les boîtes de dialogue d'erreur attribuables à Explorer."""
    if not IS_WINDOWS:
        return 0
    closed = 0
    targets: list[tuple[int, str, int]] = []
    error_markers = (
        "-2147219200", "0x80040900", "0x80073", "système de fichiers", "systeme de fichiers",
        "file system", "explorer.exe", "windows explorer", "erreur du système",
        "erreur du systeme", "application error",
    )

    def enum_cb(hwnd, _lparam):
        try:
            val = int(hwnd) if isinstance(hwnd, int) else int(getattr(hwnd, "value", 0) or 0)
            if not val or not _hwnd_is_visible(val) or get_window_class(val) != "#32770":
                return True
            title = get_window_title(val)
            child_text: list[str] = []

            def child_cb(child, _child_lparam):
                try:
                    text_value = get_window_title(int(child))
                    if text_value:
                        child_text.append(text_value)
                except Exception:
                    pass
                return True

            try:
                user32.EnumChildWindows(wintypes.HWND(val), WNDENUMPROC(child_cb), 0)
            except Exception:
                pass

            combined = (title + " " + " ".join(child_text)).casefold()
            pid = get_window_pid(val)
            image_path = get_process_image_path(pid) or ""
            image_name = Path(image_path).name.casefold()
            is_explorer_owner = image_name == "explorer.exe"
            has_error_signature = any(marker in combined for marker in error_markers)
            # Ne jamais fermer une boîte #32770 générique/innocente sans signature claire.
            if is_explorer_owner and (has_error_signature or not combined.strip()):
                targets.append((val, title, pid))
            elif has_error_signature and ("explorer" in combined or "-2147219200" in combined or "file system" in combined or "système de fichiers" in combined or "systeme de fichiers" in combined):
                targets.append((val, title, pid))
        except Exception:
            log.debug("Could not inspect a possible Explorer dialog", exc_info=True)
        return True

    try:
        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    except Exception:
        log.debug("EnumWindows failed during Explorer error cleanup", exc_info=True)

    for hwnd, title, pid in targets:
        try:
            if user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0):
                closed += 1
                log.warning(
                    "Closed Explorer/system error dialog (HWND=%s, PID=%s, title=%r)",
                    hwnd, pid, title,
                )
        except Exception:
            log.debug("Could not close Explorer error dialog HWND=%s", hwnd, exc_info=True)
    if not targets:
        log.debug("No Explorer error dialog detected")
    return closed


def ensure_explorer_shell_ready(restart_if_missing_surfaces: bool = True) -> bool:
    """Restaure le shell Explorer avec une vérification courte et sans attente tasklist."""
    if not IS_WINDOWS:
        return False

    dismissed = dismiss_explorer_error_dialogs()
    log.info("PC MODE: Explorer recovery check (dismissed_dialogs=%s)", dismissed)
    if set_windows_desktop_visible(True):
        log.info("PC MODE: Explorer desktop/taskbar already available")
        return True

    # Laisse à Explorer une très courte fenêtre pour réafficher ses surfaces.
    # Si elles sont toujours absentes, un redémarrage unique est plus rapide et
    # plus fiable qu'une succession de vérifications tasklist.exe bloquantes.
    for attempt in range(1, 4):
        time.sleep(0.08)
        dismiss_explorer_error_dialogs()
        if set_windows_desktop_visible(True):
            log.info("PC MODE: Explorer surfaces became ready without restart (attempt=%s)", attempt)
            return True

    if not restart_if_missing_surfaces:
        log.warning("PC MODE: Explorer desktop surfaces unavailable; restart disabled")
        return False

    log.warning("PC MODE: Explorer desktop/taskbar surfaces missing; restarting shell once")
    try:
        subprocess.run(
            ["taskkill.exe", "/F", "/IM", "explorer.exe"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=2.0,
            creationflags=NO_WINDOW_FLAGS,
            check=False,
        )
    except Exception:
        log.exception("PC MODE: failed stopping the unresponsive Explorer shell")
    time.sleep(0.10)

    try:
        subprocess.Popen(
            ["explorer.exe"],
            close_fds=True,
            creationflags=DETACHED_PROCESS_FLAGS | CREATE_NEW_PROCESS_GROUP_FLAGS,
        )
        log.info("PC MODE: launched explorer.exe")
    except Exception:
        log.exception("PC MODE: failed launching explorer.exe")
        return False

    for attempt in range(1, 19):
        time.sleep(0.08)
        dismiss_explorer_error_dialogs()
        if set_windows_desktop_visible(True):
            log.info("PC MODE: Explorer shell restored successfully (attempt=%s)", attempt)
            return True

    log.error("PC MODE: Explorer process did not expose desktop and taskbar after recovery")
    return False

def find_window_by_pids_or_keywords(pids: set[int] | list[int], keywords: list[str]) -> int | None:
    """Locate a visible top-level window matching target PIDs or fallback title keywords."""
    if not IS_WINDOWS:
        return None
    target_pids = {int(p) for p in pids if int(p) > 0}
    wanted = tuple(w.casefold() for w in keywords)
    pid_matches: list[tuple[int, str]] = []
    title_matches: list[tuple[int, str]] = []

    def enum_cb(hwnd: int, _lparam: int) -> bool:
        try:
            val = hwnd if isinstance(hwnd, int) else int(getattr(hwnd, "value", 0) or 0)
            if not val or not _hwnd_is_visible(val):
                return True
            owner_pid = get_window_pid(val)
            title = get_window_title(val)
            low_title = title.casefold()
            if target_pids and owner_pid in target_pids:
                pid_matches.append((val, title))
            elif wanted and any(k in low_title for k in wanted):
                title_matches.append((val, title))
        except Exception:
            pass
        return True

    try:
        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    except Exception:
        log.exception("EnumWindows failed during window lookup")

    if pid_matches:
        pid_matches.sort(key=lambda item: ("kodi" not in item[1].casefold(), not bool(item[1])))
        return pid_matches[0][0]
    if title_matches:
        title_matches.sort(key=lambda item: ("kodi" not in item[1].casefold(), not bool(item[1])))
        return title_matches[0][0]
    return None


def _find_kodi_exe_deep() -> str | None:
    """Recherche Kodi dans les chemins connus, le registre, les lecteurs et le Store."""
    started_at = time.monotonic()
    log.info("Kodi search started: kodi_exe override, known Program Files/AppData, registry, Start Menu, C:–Z: folders and Store activation")

    override = _get_kodi_exe_override()
    if override:
        log.info("Kodi search: configured kodi_exe path=%s", override)
        if os.path.isfile(override) and Path(override).name.casefold() == "kodi.exe":
            log.info("Kodi found through winhub_config.json: %s", override)
            return override
        log.warning("Configured kodi_exe does not point to an existing kodi.exe: %s", override)

    local = os.environ.get("LOCALAPPDATA", "")
    roaming = os.environ.get("APPDATA", "")
    program_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
    program_files_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
    fallbacks = [
        str(Path(program_files) / "Kodi" / "kodi.exe"),
        str(Path(program_files_x86) / "Kodi" / "kodi.exe"),
        r"C:\Program Files\Kodi\kodi.exe",
        r"C:\Program Files (x86)\Kodi\kodi.exe",
        r"C:\Kodi\kodi.exe",
        r"C:\Apps\Kodi\kodi.exe",
        r"C:\Applications\Kodi\kodi.exe",
        r"C:\PortableApps\Kodi\kodi.exe",
    ]
    if local:
        fallbacks.extend([
            str(Path(local) / "Programs" / "Kodi" / "kodi.exe"),
            str(Path(local) / "Kodi" / "kodi.exe"),
        ])
        packages_dir = Path(local) / "Packages"
        if packages_dir.is_dir():
            try:
                for pkg in packages_dir.glob("*Kodi*"):
                    for sub in ("AC", "LocalCache/Local/Kodi", "LocalState/Kodi", "LocalCache/Local/Microsoft/WindowsApps"):
                        fallbacks.append(str(pkg / sub / "kodi.exe"))
            except Exception:
                log.debug("Packages scan for kodi.exe failed", exc_info=True)
    if roaming:
        fallbacks.append(str(Path(roaming) / "Kodi" / "kodi.exe"))

    found = find_executable(["kodi.exe", "Kodi.exe", "kodi"], fallbacks)
    if found and os.path.isfile(found):
        log.info("Kodi found in a standard/known path: %s", found)
        return found

    # App Paths: HKCU/HKLM, avec prise en charge des vues 32 et 64 bits.
    try:
        import winreg
        registry_keys = (
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\kodi.exe"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\kodi.exe"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\kodi.exe"),
        )
        for hive, subkey in registry_keys:
            for access in (getattr(winreg, "KEY_WOW64_64KEY", 0), getattr(winreg, "KEY_WOW64_32KEY", 0)):
                try:
                    with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ | access) as key:
                        val, _ = winreg.QueryValueEx(key, "")
                    candidate = os.path.expandvars(str(val).strip().strip('"'))
                    if candidate and os.path.isfile(candidate):
                        log.info("Kodi found in registry App Paths: %s", candidate)
                        return candidate
                except OSError:
                    continue
    except Exception:
        log.debug("Registry lookup for kodi.exe failed", exc_info=True)

    # Uninstall registry entries cover installations that register an install
    # folder but omit the App Paths key.
    try:
        import winreg
        uninstall_roots = (
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        )
        for hive, base_key in uninstall_roots:
            for access in (getattr(winreg, "KEY_WOW64_64KEY", 0), getattr(winreg, "KEY_WOW64_32KEY", 0)):
                try:
                    with winreg.OpenKey(hive, base_key, 0, winreg.KEY_READ | access) as parent:
                        count = winreg.QueryInfoKey(parent)[0]
                        for index in range(count):
                            try:
                                sub_name = winreg.EnumKey(parent, index)
                                with winreg.OpenKey(parent, sub_name) as item:
                                    display, _ = winreg.QueryValueEx(item, "DisplayName")
                                    if "kodi" not in str(display).casefold():
                                        continue
                                    candidates = []
                                    for value_name in ("InstallLocation", "DisplayIcon"):
                                        try:
                                            value, _ = winreg.QueryValueEx(item, value_name)
                                            value = str(value).strip().strip('"')
                                            if value_name == "DisplayIcon":
                                                value = value.split(",", 1)[0].strip().strip('"')
                                            candidate = Path(os.path.expandvars(value))
                                            if candidate.is_dir():
                                                candidate = candidate / "kodi.exe"
                                            candidates.append(candidate)
                                        except OSError:
                                            pass
                                for candidate in candidates:
                                    if candidate.is_file() and candidate.name.casefold() == "kodi.exe":
                                        result = str(candidate.resolve())
                                        log.info("Kodi found through uninstall registry: %s", result)
                                        return result
                            except OSError:
                                continue
                except OSError:
                    continue
    except Exception:
        log.debug("Kodi uninstall registry discovery failed", exc_info=True)

    # Start Menu shortcuts: resolve .lnk targets so custom Kodi install folders
    # can be detected even when the installer did not register App Paths.
    if IS_WINDOWS:
        start_roots = [
            Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
            Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        ]
        roots_literal = ", ".join("'" + str(item).replace("'", "''") + "'" for item in start_roots)
        shortcut_script = f'''
$ErrorActionPreference = 'SilentlyContinue'
$roots = @({roots_literal})
$wsh = New-Object -ComObject WScript.Shell
foreach ($root in $roots) {{
  if (Test-Path -LiteralPath $root) {{
    Get-ChildItem -LiteralPath $root -Filter '*Kodi*.lnk' -File -Recurse -ErrorAction SilentlyContinue | Select-Object -First 30 | ForEach-Object {{
      $shortcut = $wsh.CreateShortcut($_.FullName)
      if ($shortcut.TargetPath -and (Test-Path -LiteralPath $shortcut.TargetPath)) {{ $shortcut.TargetPath }}
    }}
  }}
}}
'''
        try:
            shortcut_result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", shortcut_script],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, timeout=8, creationflags=NO_WINDOW_FLAGS, check=False,
            )
            for raw in shortcut_result.stdout.splitlines():
                candidate = Path(raw.strip().strip('"'))
                if candidate.is_file() and candidate.name.casefold() == "kodi.exe":
                    log.info("Kodi found through Start Menu shortcut: %s", candidate)
                    return str(candidate.resolve())
        except Exception:
            log.debug("Kodi Start Menu shortcut discovery failed", exc_info=True)

    # Recherche peu profonde sur C: à Z: : évite un os.walk intégral de disques volumineux.
    common_relative_paths = (
        "Kodi/kodi.exe", "Program Files/Kodi/kodi.exe", "Program Files (x86)/Kodi/kodi.exe",
        "Apps/Kodi/kodi.exe", "Applications/Kodi/kodi.exe", "Programs/Kodi/kodi.exe",
        "PortableApps/Kodi/kodi.exe", "Media/Kodi/kodi.exe", "Games/Kodi/kodi.exe",
        "Tools/Kodi/kodi.exe", "Software/Kodi/kodi.exe",
    )
    searched_drives = 0
    for drive in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        root = Path(f"{drive}:\\")
        try:
            if not root.is_dir():
                continue
            searched_drives += 1
            for rel in common_relative_paths:
                candidate = root / rel
                try:
                    if candidate.is_file():
                        log.info("Kodi found on drive %s: %s", drive, candidate)
                        return str(candidate)
                except OSError:
                    continue

            # Dossiers personnalisés du type E:\Apps\KodiPortable\kodi.exe.
            for parent_name in ("Apps", "Applications", "Programs", "PortableApps", "Games", "Media", "Tools", "Software"):
                parent = root / parent_name
                try:
                    if parent.is_dir():
                        for child in parent.iterdir():
                            if child.is_dir() and "kodi" in child.name.casefold():
                                for exe_name in ("kodi.exe", "Kodi.exe"):
                                    candidate = child / exe_name
                                    if candidate.is_file():
                                        log.info("Kodi found in custom folder on drive %s: %s", drive, candidate)
                                        return str(candidate)
                except (OSError, PermissionError):
                    continue

            users_dir = root / "Users"
            if users_dir.is_dir():
                try:
                    for user_dir in users_dir.iterdir():
                        if not user_dir.is_dir():
                            continue
                        user_candidates = (
                            user_dir / "AppData/Local/Programs/Kodi/kodi.exe",
                            user_dir / "AppData/Local/Kodi/kodi.exe",
                            user_dir / "Apps/Kodi/kodi.exe",
                            user_dir / "Downloads/Kodi/kodi.exe",
                            user_dir / "Desktop/Kodi/kodi.exe",
                        )
                        for candidate in user_candidates:
                            try:
                                if candidate.is_file():
                                    log.info("Kodi found in user folder on drive %s: %s", drive, candidate)
                                    return str(candidate)
                            except OSError:
                                pass
                except (OSError, PermissionError):
                    pass
        except (OSError, PermissionError):
            log.debug("Kodi search skipped inaccessible drive %s:", drive, exc_info=True)

    log.info(
        "Kodi executable search finished: not found (drives_checked=%s, elapsed=%.2fs)",
        searched_drives, time.monotonic() - started_at,
    )
    return None


def _activate_store_app(app_user_model_id: str) -> int:
    """Activate a Microsoft Store app through IApplicationActivationManager.

    This intentionally avoids launching Explorer with a shell:AppsFolder URI,
    which can trigger Explorer's "Unregistered Class" error on damaged registrations.
    API contract: Microsoft IApplicationActivationManager::ActivateApplication.
    """
    if not IS_WINDOWS:
        raise OSError("L'activation des applications Microsoft Store nécessite Windows.")
    if not app_user_model_id or "!" not in app_user_model_id:
        raise ValueError(f"AppUserModelID invalide pour Kodi : {app_user_model_id!r}")

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    def as_guid(value: str) -> GUID:
        return GUID.from_buffer_copy(uuid.UUID(value).bytes_le)

    # CLSID_ApplicationActivationManager and IID_IApplicationActivationManager.
    clsid = as_guid("45BA127D-10A8-46EA-8AB7-56EA9078943C")
    iid = as_guid("2E941141-7F97-4756-BA1D-9DECDE894A3D")
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    hresult = ctypes.c_long
    coinit = ole32.CoInitializeEx
    coinit.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    coinit.restype = hresult
    co_uninit = ole32.CoUninitialize
    co_uninit.argtypes = []
    co_uninit.restype = None

    # COINIT_APARTMENTTHREADED = 0x2. RPC_E_CHANGED_MODE means COM is already
    # initialized on this thread in a different apartment; it can still be used.
    hr_init = int(coinit(None, 0x2))
    initialized_here = hr_init in (0, 1)
    rpc_changed_mode = hr_init & 0xFFFFFFFF == 0x80010106
    if hr_init < 0 and not rpc_changed_mode:
        raise OSError(f"CoInitializeEx a échoué (HRESULT=0x{hr_init & 0xFFFFFFFF:08X}).")

    instance = ctypes.c_void_p()
    try:
        co_create = ole32.CoCreateInstance
        co_create.argtypes = [
            ctypes.POINTER(GUID), ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p),
        ]
        co_create.restype = hresult
        # WinHub is a long-lived desktop process, so prefer the in-process COM
        # server. Try the documented local-server context as a compatibility
        # fallback for Windows builds that register it out-of-process only.
        hr_create = int(co_create(ctypes.byref(clsid), None, 0x1, ctypes.byref(iid), ctypes.byref(instance)))
        if hr_create < 0 or not instance.value:
            log.debug(
                "Kodi activation manager in-proc creation failed (HRESULT=0x%08X); trying local server",
                hr_create & 0xFFFFFFFF,
            )
            instance = ctypes.c_void_p()
            hr_create = int(co_create(ctypes.byref(clsid), None, 0x4, ctypes.byref(iid), ctypes.byref(instance)))
        if hr_create < 0 or not instance.value:
            raise OSError(
                f"Création du gestionnaire d'activation Windows impossible "
                f"(HRESULT=0x{hr_create & 0xFFFFFFFF:08X})."
            )

        vtable = ctypes.cast(
            instance, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
        ).contents
        activate_fn = ctypes.WINFUNCTYPE(
            hresult, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.LPCWSTR,
            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        )(vtable[3])
        process_id = wintypes.DWORD(0)
        hr_activate = int(activate_fn(instance, app_user_model_id, None, 0, ctypes.byref(process_id)))
        if hr_activate < 0:
            raise OSError(
                f"Windows a refusé le lancement de Kodi via Microsoft Store "
                f"(HRESULT=0x{hr_activate & 0xFFFFFFFF:08X})."
            )
        log.info(
            "Kodi Store app activated through IApplicationActivationManager "
            "(AUMID=%s, PID=%s, HRESULT=0x%08X)",
            app_user_model_id, process_id.value, hr_activate & 0xFFFFFFFF,
        )
        return int(process_id.value)
    finally:
        if instance.value:
            try:
                # IUnknown::Release is vtable slot 2.
                vtable_ptr = ctypes.cast(
                    instance, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
                ).contents
                release_fn = ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(vtable_ptr[2])
                release_fn(instance)
            except Exception:
                log.debug("IApplicationActivationManager::Release failed", exc_info=True)
        if initialized_here:
            try:
                co_uninit()
            except Exception:
                log.debug("CoUninitialize failed", exc_info=True)


def launch_kodi_application() -> dict:
    """Lance Kodi (EXE classique ou application Microsoft Store)."""
    log.info("Kodi launch requested")
    existing_pids = set(_get_running_pids("Kodi.exe"))
    kodi_exe = _find_kodi_exe_deep()

    if kodi_exe and os.path.isfile(kodi_exe):
        cwd = str(Path(kodi_exe).parent)
        if not existing_pids:
            proc = subprocess.Popen(
                [kodi_exe],
                cwd=cwd,
                close_fds=True,
                creationflags=DETACHED_PROCESS_FLAGS | CREATE_NEW_PROCESS_GROUP_FLAGS,
            )
            log.info("Kodi launched as Win32 EXE: %s (cwd=%s, PID=%s)", kodi_exe, cwd, proc.pid)
            return {"method": "win32_exe", "target": kodi_exe, "cwd": cwd, "pids": {proc.pid}}

        hwnd = find_window_by_pids_or_keywords(existing_pids, ["kodi", "xbmc"])
        if hwnd:
            bring_hwnd_to_front(hwnd)
        log.info("Kodi Win32 already running (PIDs=%s, HWND=%s)", sorted(existing_pids), hwnd)
        return {"method": "win32_existing", "target": kodi_exe, "cwd": cwd, "pids": existing_pids}

    app_id = find_store_app_id("Kodi")
    candidates: list[str] = []
    if app_id:
        candidates.append(app_id)
    for fallback_id in (
        "XBMCFoundation.Kodi_4n2hpmxwrvr6p!Kodi",
        "XBMCFoundation.Kodi_4n2hpmxwrvr6p!App",
    ):
        if fallback_id not in candidates:
            candidates.append(fallback_id)

    activation_errors: list[str] = []
    for target_id in candidates:
        try:
            activated_pid = _activate_store_app(target_id)
            pids = {activated_pid} if activated_pid else set(existing_pids)
            log.info(
                "Kodi launch requested through Windows AppActivationManager "
                "(AUMID=%s, PID=%s)", target_id, activated_pid,
            )
            return {"method": "store_com", "target": target_id, "cwd": None, "pids": pids}
        except Exception as exc:
            detail = f"{target_id}: {exc}"
            activation_errors.append(detail)
            log.warning("Kodi Store activation failed: %s", detail, exc_info=True)

    if activation_errors:
        detail = "\n".join(activation_errors[-3:])
        log.error("Kodi Store activation failed for all candidates: %s", detail)
        raise OSError(
            "Kodi a été recherché, mais Windows n'a pas réussi à l'activer. "
            "Aucun lancement par explorer.exe ne sera tenté afin d'éviter l'erreur « Unregistered Class ».\n\n"
            + detail
        )

    log.error("Kodi not found: no Win32 executable and no launchable Store app ID")
    raise FileNotFoundError(
        "Kodi est introuvable sur ce PC. JENNALZHub est revenu au menu. Installe Kodi, ou renseigne son chemin complet dans winhub_config.json (clé kodi_exe), puis réessaie."
    )


def find_app_window(keywords: list[str]) -> int | None:
    if not IS_WINDOWS:
        return None
    wanted = tuple(w.casefold() for w in keywords)
    found: list[int] = []

    def enum_cb(hwnd: int, _lparam: int) -> bool:
        try:
            val = hwnd if isinstance(hwnd, int) else int(getattr(hwnd, "value", 0) or 0)
            if not val or not _hwnd_is_visible(val):
                return True
            length = user32.GetWindowTextLengthW(wintypes.HWND(val))
            if length <= 0:
                return True
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(wintypes.HWND(val), buf, length + 1)
            title = buf.value.casefold()
            if any(k in title for k in wanted):
                found.append(val)
                return False
        except Exception:
            pass
        return True

    try:
        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
    except Exception:
        log.exception("EnumWindows failed")
    return found[0] if found else None


def fit_window_to_screen(hwnd: int | None, width: int, height: int) -> None:
    if not _hwnd_is_valid(hwnd):
        return
    try:
        user32.SetWindowPos(
            wintypes.HWND(hwnd), None, 0, 0, int(width), int(height),
            SWP_NOZORDER | SWP_NOACTIVATE | SWP_SHOWWINDOW,
        )
    except Exception:
        log.exception("fit_window_to_screen failed")


def set_windows_desktop_visible(visible: bool) -> bool:
    """Show/hide desktop icons and taskbars; returns True when desktop surfaces are present."""
    if not IS_WINDOWS:
        return False

    found = {"Progman": False, "Shell_TrayWnd": False, "DesktopView": False}
    changed_count = 0
    target_command = SW_SHOW if visible else SW_HIDE

    def enum_cb(hwnd, _lparam):
        nonlocal changed_count
        try:
            class_name = ctypes.create_unicode_buffer(128)
            if not user32.GetClassNameW(hwnd, class_name, len(class_name)):
                return True

            name = class_name.value
            if name == "Progman":
                found["Progman"] = True
                if visible and not user32.IsWindowVisible(hwnd):
                    user32.ShowWindow(hwnd, SW_SHOW)
                    changed_count += 1
            elif name == "Shell_TrayWnd":
                found["Shell_TrayWnd"] = True
                currently_vis = bool(user32.IsWindowVisible(hwnd))
                if bool(visible) != currently_vis:
                    user32.ShowWindow(hwnd, target_command)
                    changed_count += 1
                if visible:
                    user32.InvalidateRect(hwnd, None, True)
                    user32.UpdateWindow(hwnd)
            elif name == "Shell_SecondaryTrayWnd":
                currently_vis = bool(user32.IsWindowVisible(hwnd))
                if bool(visible) != currently_vis:
                    user32.ShowWindow(hwnd, target_command)
                    changed_count += 1

            if name in ("Progman", "WorkerW"):
                view = user32.FindWindowExW(hwnd, None, "SHELLDLL_DefView", None)
                if view:
                    found["DesktopView"] = True
                    view_vis = bool(user32.IsWindowVisible(view))
                    if bool(visible) != view_vis:
                        user32.ShowWindow(view, target_command)
                        changed_count += 1
                    if visible:
                        user32.InvalidateRect(view, None, True)
                        user32.UpdateWindow(view)
        except Exception:
            log.debug("Could not change desktop/taskbar visibility", exc_info=True)
        return True

    try:
        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        if visible or changed_count > 0:
            log.info(
                "Windows desktop surfaces set to %s (progman=%s, tray=%s, desktop_view=%s, changed=%s)",
                "visible" if visible else "hidden",
                found["Progman"],
                found["Shell_TrayWnd"],
                found["DesktopView"],
                changed_count,
            )
    except Exception:
        log.exception("Could not change desktop/taskbar visibility")
    # The taskbar plus Progman are the stable Explorer readiness signals.
    # SHELLDLL_DefView is not always enumerated as a direct child on every
    # Windows 10/11 shell layout, so do not force an unnecessary Explorer
    # restart merely because that optional desktop-view child was not found.
    ready = bool(found["Shell_TrayWnd"] and found["Progman"])
    if ready and not found["DesktopView"]:
        log.warning(
            "Explorer taskbar and Progman are present, but SHELLDLL_DefView was not enumerated; accepting shell readiness"
        )
    return ready


def hide_windows_desktop() -> None:
    """Keep the Explorer desktop and taskbar out of TV/Console mode."""
    set_windows_desktop_visible(False)


def show_windows_desktop() -> bool:
    """Restore Explorer's desktop and taskbar when PC Mode is selected."""
    dismiss_explorer_error_dialogs()
    return set_windows_desktop_visible(True)


class _XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [
        ("wButtons", ctypes.c_uint16),
        ("bLeftTrigger", ctypes.c_uint8),
        ("bRightTrigger", ctypes.c_uint8),
        ("sThumbLX", ctypes.c_int16),
        ("sThumbLY", ctypes.c_int16),
        ("sThumbRX", ctypes.c_int16),
        ("sThumbRY", ctypes.c_int16),
    ]


class _XINPUT_STATE(ctypes.Structure):
    _fields_ = [
        ("dwPacketNumber", ctypes.c_uint32),
        ("Gamepad", _XINPUT_GAMEPAD),
    ]


_CACHED_XINPUT_GET_STATE = None
_CACHED_SDL_SET_HINT_PAIR = None


def _get_xinput_state_callable():
    global _CACHED_XINPUT_GET_STATE
    if _CACHED_XINPUT_GET_STATE is not None:
        return _CACHED_XINPUT_GET_STATE or None
    if not IS_WINDOWS:
        _CACHED_XINPUT_GET_STATE = False
        return None
    try:
        get_proc = kernel32.GetProcAddress
        get_proc.argtypes = [wintypes.HMODULE, ctypes.c_void_p]
        get_proc.restype = ctypes.c_void_p
    except Exception:
        get_proc = None

    for dll_name in ("xinput1_4.dll", "xinput1_3.dll", "xinput9_1_0.dll"):
        try:
            dll = ctypes.WinDLL(dll_name)
        except OSError:
            continue
        # Ordinal 100 is XInputGetStateEx (returns XINPUT_GAMEPAD_GUIDE 0x0400).
        if get_proc is not None:
            try:
                addr = get_proc(wintypes.HMODULE(dll._handle), ctypes.c_void_p(100))
                if addr:
                    fn = ctypes.WINFUNCTYPE(ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(_XINPUT_STATE))(addr)
                    _CACHED_XINPUT_GET_STATE = fn
                    return fn
            except Exception:
                pass
        try:
            fn = dll.XInputGetState
            fn.argtypes = [ctypes.c_uint32, ctypes.POINTER(_XINPUT_STATE)]
            fn.restype = ctypes.c_uint32
            _CACHED_XINPUT_GET_STATE = fn
            return fn
        except Exception:
            pass
    _CACHED_XINPUT_GET_STATE = False
    return None


def _read_xinput_gamepad_states() -> list[dict]:
    """Read connected Windows XInput slots (0..3), including the Xbox Guide/PS bit."""
    fn = _get_xinput_state_callable()
    if fn is None:
        return []
    states: list[dict] = []
    buf = _XINPUT_STATE()
    for user_idx in range(4):
        try:
            if int(fn(user_idx, ctypes.byref(buf))) != 0:
                continue
        except Exception:
            continue
        gp = buf.Gamepad
        w = int(gp.wButtons)
        states.append({
            "slot": user_idx,
            "dpad_u": bool(w & 0x0001),
            "dpad_d": bool(w & 0x0002),
            "dpad_l": bool(w & 0x0004),
            "dpad_r": bool(w & 0x0008),
            "start_down": bool(w & 0x0010),
            "l1_down": bool(w & 0x0100),
            "r1_down": bool(w & 0x0200),
            "ps_down": bool(w & 0x0400),
            "cross_down": bool(w & 0x1000),
            "back_down": bool(w & 0x2000),
            "square_down": bool(w & 0x4000),
            "triangle_down": bool(w & 0x8000),
            "axis_x": max(-1.0, min(1.0, float(gp.sThumbLX) / 32767.0)),
            "axis_y": max(-1.0, min(1.0, -float(gp.sThumbLY) / 32767.0)),
        })
    return states


def _find_sdl_set_hint_callables():
    global _CACHED_SDL_SET_HINT_PAIR
    if isinstance(_CACHED_SDL_SET_HINT_PAIR, tuple):
        return _CACHED_SDL_SET_HINT_PAIR
    if not IS_WINDOWS:
        return (None, None)

    candidate_handles: list[int] = []
    seen_handles: set[int] = set()

    def _add_handle(h: int | None) -> None:
        val = int(h or 0)
        if val and val not in seen_handles:
            seen_handles.add(val)
            candidate_handles.append(val)

    for mod_name in ("SDL2.dll", "SDL3.dll"):
        try:
            _add_handle(kernel32.GetModuleHandleW(mod_name))
        except Exception:
            pass

    if pygame is not None:
        try:
            pg_dir = Path(pygame.__file__).resolve().parent
            for dll_path in sorted(pg_dir.glob("*SDL*.dll")):
                try:
                    _add_handle(kernel32.GetModuleHandleW(str(dll_path)))
                    _add_handle(kernel32.GetModuleHandleW(dll_path.name))
                except Exception:
                    pass
        except Exception:
            pass

    try:
        enum_mods = getattr(kernel32, "K32EnumProcessModules", None)
        if enum_mods is None:
            enum_mods = ctypes.WinDLL("psapi.dll").EnumProcessModules
        enum_mods.argtypes = [
            wintypes.HANDLE, ctypes.POINTER(wintypes.HMODULE),
            wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        ]
        enum_mods.restype = wintypes.BOOL
        proc = kernel32.GetCurrentProcess()
        arr = (wintypes.HMODULE * 512)()
        needed = wintypes.DWORD(0)
        if enum_mods(proc, arr, ctypes.sizeof(arr), ctypes.byref(needed)):
            count = min(len(arr), int(needed.value) // ctypes.sizeof(wintypes.HMODULE))
            buf = ctypes.create_unicode_buffer(512)
            for idx in range(count):
                hmod = int(arr[idx] or 0)
                if not hmod:
                    continue
                if kernel32.GetModuleFileNameW(wintypes.HMODULE(hmod), buf, len(buf)):
                    fname = Path(buf.value).name.casefold()
                    if "sdl2" in fname or "sdl3" in fname:
                        _add_handle(hmod)
    except Exception:
        pass

    try:
        get_proc = kernel32.GetProcAddress
        get_proc.argtypes = [wintypes.HMODULE, ctypes.c_char_p]
        get_proc.restype = ctypes.c_void_p
    except Exception:
        return (None, None)

    for hmod in candidate_handles:
        try:
            addr_prio = get_proc(wintypes.HMODULE(hmod), b"SDL_SetHintWithPriority")
            addr_basic = get_proc(wintypes.HMODULE(hmod), b"SDL_SetHint")
            fn_prio = (
                ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int)(addr_prio)
                if addr_prio else None
            )
            fn_basic = (
                ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p)(addr_basic)
                if addr_basic else None
            )
            if fn_prio is not None or fn_basic is not None:
                _CACHED_SDL_SET_HINT_PAIR = (fn_prio, fn_basic)
                return _CACHED_SDL_SET_HINT_PAIR
        except Exception:
            pass

    return (None, None)


def _set_sdl_hidapi_ps_hints(enabled: bool) -> bool:
    """Keep SDL2/SDL3 PS5 & PS4 HIDAPI hint aligned with env (always 0)."""
    val_str = "1" if enabled else "0"
    val_bytes = b"1" if enabled else b"0"
    os.environ["SDL_JOYSTICK_HIDAPI_PS5"] = val_str
    os.environ["SDL_JOYSTICK_HIDAPI_PS4"] = val_str
    fn_prio, fn_basic = _find_sdl_set_hint_callables()
    applied = False
    for hint_name in (b"SDL_JOYSTICK_HIDAPI_PS5", b"SDL_JOYSTICK_HIDAPI_PS4"):
        try:
            if fn_prio is not None:
                if fn_prio(hint_name, val_bytes, 2):
                    applied = True
                    continue
            if fn_basic is not None:
                if fn_basic(hint_name, val_bytes):
                    applied = True
        except Exception:
            log.debug("SDL_SetHint(%s=%s) failed", hint_name, val_str, exc_info=True)
    return applied


_SONY_VID = 0x054C
_DUALSENSE_PIDS = (0x0CE6, 0x0DF2)
_DUALSHOCK4_PIDS = (0x05C4, 0x09CC)
_SONY_GAMEPAD_PIDS = _DUALSENSE_PIDS + _DUALSHOCK4_PIDS
_RAW_STICK_NOISE_FLOOR = 0.15


def _parse_sony_hid_report(payload: bytes, pid: int, is_bluetooth: bool = False) -> dict | None:
    """Decode read-only DualSense (0x01 / 0x31) or DualShock 4 (0x01 / 0x11) HID reports."""
    if not payload or pid not in _SONY_GAMEPAD_PIDS:
        return None
    n = len(payload)
    rid = payload[0]
    if pid in _DUALSENSE_PIDS:
        if rid == 0x31 and n >= 12:
            lx, ly, b0, b1, b2 = payload[2], payload[3], payload[9], payload[10], payload[11]
        elif rid == 0x01 and not is_bluetooth and n >= 11:
            lx, ly, b0, b1, b2 = payload[1], payload[2], payload[8], payload[9], payload[10]
        elif rid == 0x01 and is_bluetooth and n >= 8:
            lx, ly, b0, b1, b2 = payload[1], payload[2], payload[5], payload[6], payload[7]
        else:
            return None
    else:
        if rid == 0x11 and n >= 10:
            lx, ly, b0, b1, b2 = payload[3], payload[4], payload[7], payload[8], payload[9]
        elif rid == 0x01 and n >= 8:
            lx, ly, b0, b1, b2 = payload[1], payload[2], payload[5], payload[6], payload[7]
        else:
            return None

    ax = max(-1.0, min(1.0, (float(lx) - 128.0) / 127.0))
    ay = max(-1.0, min(1.0, (float(ly) - 128.0) / 127.0))
    if abs(ax) < _RAW_STICK_NOISE_FLOOR:
        ax = 0.0
    if abs(ay) < _RAW_STICK_NOISE_FLOOR:
        ay = 0.0

    hat = b0 & 0x0F
    return {
        "raw_buttons": set(),
        "hat_x": 0,
        "hat_y": 0,
        "axis_x": ax,
        "axis_y": ay,
        "dpad_u": hat in (0, 1, 7),
        "dpad_r": hat in (1, 2, 3),
        "dpad_d": hat in (3, 4, 5),
        "dpad_l": hat in (5, 6, 7),
        "square_down": bool(b0 & 0x10),
        "cross_down": bool(b0 & 0x20),
        "back_down": bool(b0 & 0x40),
        "triangle_down": bool(b0 & 0x80),
        "l1_down": bool(b1 & 0x01),
        "r1_down": bool(b1 & 0x02),
        "start_down": bool(b1 & 0x20),
        "ps_down": bool(b2 & 0x01),
    }


def _is_sony_bluetooth_hid_path(device_path: str) -> bool:
    low = (device_path or "").casefold()
    return "{00001124" in low or "vid&" in low or "bthenum" in low


def _query_hid_input_report_len(handle) -> int:
    """Query HID InputReportByteLength via hid.dll without writing to the device."""
    if not IS_WINDOWS or not handle:
        return 128
    try:
        hid_dll = ctypes.WinDLL("hid")
        get_pre = hid_dll.HidD_GetPreparsedData
        get_pre.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
        get_pre.restype = wintypes.BOOL
        free_pre = hid_dll.HidD_FreePreparsedData
        free_pre.argtypes = [ctypes.c_void_p]
        free_pre.restype = wintypes.BOOL
        get_caps = hid_dll.HidP_GetCaps
        get_caps.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        get_caps.restype = ctypes.c_int32

        preparsed = ctypes.c_void_p()
        if get_pre(handle, ctypes.byref(preparsed)) and preparsed.value:
            try:
                caps_buf = (ctypes.c_uint16 * 32)()
                if get_caps(preparsed, caps_buf) >= 0:
                    # HIDP_CAPS: Usage(0), UsagePage(1), InputReportByteLength(2)
                    in_len = int(caps_buf[2])
                    if in_len > 0:
                        return max(128, in_len)
            finally:
                free_pre(preparsed)
    except Exception:
        pass
    return 128


class _RawSonyHidReader:
    """Pure read-only Windows HID listener for DualSense / DualShock 4 (0x01 & 0x31)."""

    _INVALID_HANDLE = ctypes.c_void_p(-1).value
    _GENERIC_READ = 0x80000000
    _FILE_SHARE_RW = 0x03
    _OPEN_EXISTING = 3
    _FILE_FLAG_OVERLAPPED = 0x40000000
    _ERROR_IO_PENDING = 997
    _DISCONNECT_ERRORS = {2, 5, 6, 31, 995, 1167}

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._snapshots: dict[str, dict] = {}
        self._stop = threading.Event()
        self._rescan_requested = threading.Event()
        self._stop_win_event = None
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if not IS_WINDOWS or self._thread is not None:
            return
        self._stop.clear()
        self._stop_win_event = kernel32.CreateEventW(None, True, False, None)
        self._thread = threading.Thread(target=self._run, name="WinHub-RawSonyHID", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if IS_WINDOWS and self._stop_win_event:
            try:
                kernel32.SetEvent(self._stop_win_event)
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=0.8)
            self._thread = None
        if IS_WINDOWS and self._stop_win_event:
            try:
                kernel32.CloseHandle(self._stop_win_event)
            except Exception:
                pass
            self._stop_win_event = None
        with self._lock:
            self._snapshots.clear()

    def request_rescan(self) -> None:
        self._rescan_requested.set()

    def get_snapshots(self) -> list[dict]:
        with self._lock:
            return [dict(s) for s in self._snapshots.values()]

    @staticmethod
    def _discover_sony_devices() -> list[tuple[str, int, bool]]:
        count = wintypes.UINT(0)
        elem_sz = ctypes.sizeof(RAWINPUTDEVICELIST)
        if user32.GetRawInputDeviceList(None, ctypes.byref(count), elem_sz) == 0xFFFFFFFF:
            return []
        if not count.value:
            return []
        arr = (RAWINPUTDEVICELIST * count.value)()
        got = user32.GetRawInputDeviceList(arr, ctypes.byref(count), elem_sz)
        if got == 0xFFFFFFFF:
            return []

        found: list[tuple[str, int, bool]] = []
        seen_paths: set[str] = set()
        for idx in range(int(got)):
            entry = arr[idx]
            if entry.dwType != 2:  # RIM_TYPEHID
                continue
            info = RID_DEVICE_INFO()
            info.cbSize = ctypes.sizeof(RID_DEVICE_INFO)
            info_sz = wintypes.UINT(info.cbSize)
            res = user32.GetRawInputDeviceInfoW(entry.hDevice, 0x2000000B, ctypes.byref(info), ctypes.byref(info_sz))
            if res == 0xFFFFFFFF or res == 0:
                continue
            hid = info.u.hid
            if hid.dwVendorId != _SONY_VID or hid.dwProductId not in _SONY_GAMEPAD_PIDS:
                continue
            if hid.usUsagePage != 0x01 or hid.usUsage not in (0x04, 0x05):
                continue
            name_len = wintypes.UINT(0)
            user32.GetRawInputDeviceInfoW(entry.hDevice, 0x20000007, None, ctypes.byref(name_len))
            if not name_len.value:
                continue
            nbuf = ctypes.create_unicode_buffer(name_len.value + 2)
            if user32.GetRawInputDeviceInfoW(entry.hDevice, 0x20000007, nbuf, ctypes.byref(name_len)) == 0xFFFFFFFF:
                continue
            path = nbuf.value
            if not path or path in seen_paths:
                continue
            seen_paths.add(path)
            found.append((path, int(hid.dwProductId), _is_sony_bluetooth_hid_path(path)))
        return found

    def _close_entry(self, path: str, dev_entries: dict[str, dict]) -> None:
        entry = dev_entries.pop(path, None)
        with self._lock:
            self._snapshots.pop(path, None)
        if not entry:
            return
        h = entry.get("handle")
        ev = entry.get("event")
        if h:
            try:
                kernel32.CancelIoEx(h, None)
            except Exception:
                pass
            try:
                kernel32.CloseHandle(h)
            except Exception:
                pass
        if ev:
            try:
                kernel32.CloseHandle(ev)
            except Exception:
                pass

    def _handle_packet(self, path: str, entry: dict, nbytes: int) -> None:
        if nbytes <= 0:
            return
        raw = bytes(entry["buf"][:nbytes])
        snap = _parse_sony_hid_report(raw, entry["pid"], entry["is_bt"])
        if snap is not None:
            with self._lock:
                self._snapshots[path] = snap

    def _issue_reads(self, path: str, entry: dict) -> bool:
        """Queue overlapped ReadFile, draining buffered packets without blocking."""
        h = entry["handle"]
        ov = entry["ov"]
        buf = entry["buf"]
        buf_len = entry["buf_len"]
        for _ in range(16):
            if entry["pending"]:
                return True
            kernel32.ResetEvent(entry["event"])
            ctypes.memset(ctypes.byref(ov), 0, ctypes.sizeof(ov))
            ov.hEvent = entry["event"]
            read_bytes = wintypes.DWORD(0)
            ok = kernel32.ReadFile(h, buf, buf_len, ctypes.byref(read_bytes), ctypes.byref(ov))
            if ok:
                self._handle_packet(path, entry, int(read_bytes.value))
                continue
            err = ctypes.get_last_error()
            if err == self._ERROR_IO_PENDING:
                entry["pending"] = True
                return True
            return False
        return True

    def _run(self) -> None:
        dev_entries: dict[str, dict] = {}
        cooldowns: dict[str, float] = {}
        next_scan = 0.0
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if self._rescan_requested.is_set():
                    self._rescan_requested.clear()
                    next_scan = 0.0
                    cooldowns.clear()
                if now >= next_scan:
                    next_scan = now + (1.0 if not dev_entries else 2.2)
                    discovered = self._discover_sony_devices()
                    active_paths = {p for p, _, _ in discovered}
                    for stale_path in [p for p in dev_entries if p not in active_paths]:
                        self._close_entry(stale_path, dev_entries)
                    for path, pid, is_bt in discovered:
                        if path in dev_entries or len(dev_entries) >= 4:
                            continue
                        if now < cooldowns.get(path, 0.0):
                            continue
                        h = kernel32.CreateFileW(
                            path,
                            self._GENERIC_READ,
                            self._FILE_SHARE_RW,
                            None,
                            self._OPEN_EXISTING,
                            self._FILE_FLAG_OVERLAPPED,
                            None,
                        )
                        h_val = int(h or 0)
                        if not h_val or h_val == self._INVALID_HANDLE:
                            cooldowns[path] = now + 2.0
                            continue
                        ev = kernel32.CreateEventW(None, True, False, None)
                        if not ev:
                            kernel32.CloseHandle(h)
                            cooldowns[path] = now + 2.0
                            continue
                        buf_len = _query_hid_input_report_len(h)
                        dev_entries[path] = {
                            "handle": h,
                            "event": ev,
                            "pid": pid,
                            "is_bt": is_bt,
                            "buf_len": buf_len,
                            "buf": (ctypes.c_uint8 * buf_len)(),
                            "ov": _OVERLAPPED(),
                            "pending": False,
                        }

                for path in list(dev_entries):
                    entry = dev_entries.get(path)
                    if entry is not None and not entry["pending"]:
                        if not self._issue_reads(path, entry):
                            self._close_entry(path, dev_entries)
                            cooldowns[path] = time.monotonic() + 1.5

                if self._stop.is_set():
                    break

                wait_handles: list = []
                wait_paths: list[str | None] = []
                if self._stop_win_event:
                    wait_handles.append(self._stop_win_event)
                    wait_paths.append(None)
                for path, entry in list(dev_entries.items()):
                    if entry["pending"]:
                        wait_handles.append(entry["event"])
                        wait_paths.append(path)

                if not wait_handles:
                    self._stop.wait(0.15)
                    continue

                arr_t = wintypes.HANDLE * len(wait_handles)
                wait_arr = arr_t(*wait_handles)
                timeout_ms = 120 if dev_entries else 80
                res = int(kernel32.WaitForMultipleObjects(len(wait_handles), wait_arr, False, timeout_ms))
                if res == 0 and self._stop_win_event:
                    break
                if 0 <= res < len(wait_handles):
                    sig_path = wait_paths[res]
                    if sig_path and sig_path in dev_entries:
                        entry = dev_entries[sig_path]
                        nbytes = wintypes.DWORD(0)
                        ok = kernel32.GetOverlappedResult(entry["handle"], ctypes.byref(entry["ov"]), ctypes.byref(nbytes), False)
                        entry["pending"] = False
                        if ok:
                            self._handle_packet(sig_path, entry, int(nbytes.value))
                            if not self._issue_reads(sig_path, entry):
                                self._close_entry(sig_path, dev_entries)
                                cooldowns[sig_path] = time.monotonic() + 1.5
                        else:
                            self._close_entry(sig_path, dev_entries)
                            cooldowns[sig_path] = time.monotonic() + 1.5
        except Exception:
            log.debug("Raw Sony HID reader loop terminated", exc_info=True)
        finally:
            for path in list(dev_entries):
                self._close_entry(path, dev_entries)


class DualSenseReader:
    def __init__(self) -> None:
        self.joy = None
        self.gamepad = None
        self.devices: list[dict] = []
        self.device_name: str | None = None
        self.ps_btn_idx: int | None = None
        self._fallback_ps_idx: int | None = None
        self.prev_buttons: set[int] = set()
        self.prev_cross = False
        self.prev_ps = False
        self.prev_back = False
        self.prev_l1 = False
        self.prev_r1 = False
        self.prev_square = False
        self.prev_triangle = False
        self.prev_start = False
        self.square_pressed = False
        self.triangle_pressed = False
        self.start_pressed = False
        self.language_switch_delta = 0
        self.available = False
        self.controller_mapped = False
        self._hidapi_ps_enabled = False
        self._last_joy_scan = 0.0
        self.raw_hid = _RawSonyHidReader()
        self.raw_hid.start()

        if pygame is None:
            log.error("pygame import failed: %s", _pygame_import_error)
            return
        try:
            pygame.init()
            # Always keep SDL PS5/PS4 HIDAPI disabled so DualSense stays in
            # standard HID Report 0x01 mode for Kodi DirectInput; 0x31 packets
            # when DS4Windows runs are read via _RawSonyHidReader & XInput.
            _set_sdl_hidapi_ps_hints(False)
            pygame.joystick.init()
            if sdl_controller is not None:
                try:
                    sdl_controller.init()
                except Exception:
                    log.exception("sdl_controller init failed")
            self.available = True
            self.refresh_joystick()
            self.sync_neutral_baseline()
        except Exception:
            log.exception("pygame init failed")

    def _close_current(self) -> None:
        closed_objs: set[int] = set()
        for dev in list(getattr(self, "devices", []) or []):
            gp = dev.get("gamepad")
            joy = dev.get("joy")
            if gp is not None:
                closed_objs.add(id(gp))
                try:
                    gp.quit()
                except Exception:
                    pass
            if joy is not None:
                closed_objs.add(id(joy))
                try:
                    joy.quit()
                except Exception:
                    pass
        self.devices = []
        if self.gamepad is not None and id(self.gamepad) not in closed_objs:
            try:
                self.gamepad.quit()
            except Exception:
                pass
        self.gamepad = None
        if self.joy is not None and id(self.joy) not in closed_objs:
            try:
                self.joy.quit()
            except Exception:
                pass
        self.joy = None

    def set_hidapi_ps_enabled(self, enabled: bool) -> bool:
        """Track DS4Windows driver state and rescan non-destructively.

        Never tears down pygame.joystick/sdl_controller or toggles SDL HIDAPI
        hints to 1 (which would flip DualSense into 0x31 and blind Kodi).
        Raw Sony 0x31/0x01 and XInputGetStateEx keep all inputs alive live.
        """
        self._hidapi_ps_enabled = bool(enabled)
        _set_sdl_hidapi_ps_hints(False)
        if hasattr(self, "raw_hid") and self.raw_hid is not None:
            self.raw_hid.request_rescan()
        if pygame is not None and self.available:
            self.refresh_joystick()
        return True

    @staticmethod
    def _is_real_gamepad(joy, idx: int) -> bool:
        if sdl_controller is not None:
            try:
                if sdl_controller.is_controller(idx):
                    return True
            except Exception:
                pass
        try:
            name = (joy.get_name() or "").casefold()
            buttons = int(joy.get_numbuttons())
            axes = int(joy.get_numaxes())
            hats = int(joy.get_numhats())
        except Exception:
            return False
        if buttons < 8 and axes < 2 and hats == 0:
            return False
        if buttons < 10 and any(tok in name for tok in ("touchpad", "keyboard", "mouse", "consumer control", "vendor")):
            return False
        if buttons >= 8 and (axes >= 2 or hats >= 1):
            return True
        return any(
            tok in name
            for tok in ("dualsense", "dualshock", "wireless controller", "xbox", "xinput", "gamepad", "ps5", "ps4", "sony")
        )

    def _build_device_entry(self, joy, idx: int) -> dict:
        name = joy.get_name() or f"Controller {idx}"
        low_name = name.casefold()
        prio = 0 if "dualsense" in low_name else 1 if "wireless controller" in low_name else 2
        gp = None
        mapped = False
        if sdl_controller is not None:
            try:
                if sdl_controller.is_controller(idx):
                    candidate = sdl_controller.Controller.from_joystick(joy)
                    if candidate and candidate.get_init():
                        gp = candidate
                        mapped = True
            except Exception:
                gp = None
                mapped = False
        raw_count = joy.get_numbuttons()
        sony_named = any(
            token in low_name for token in ("sony interactive entertainment", "dualsense", "wireless controller", "ps5", "ps4")
        )
        raw_ps_idx = None
        if raw_count == 14 and sony_named:
            raw_ps_idx = PS4_LEGACY_PS_BUTTON_INDEX
        elif raw_count == 17 or raw_count == 16 or "ps4 controller" in low_name:
            raw_ps_idx = PS4_PYGAME2_PS_BUTTON_INDEX
        elif raw_count == 13 or sony_named:
            raw_ps_idx = PS_BUTTON_INDEX
        fallback_ps = raw_ps_idx if raw_ps_idx is not None and raw_count > raw_ps_idx else None
        ps_btn_idx = None if mapped else fallback_ps
        return {
            "prio": prio,
            "idx": idx,
            "joy": joy,
            "gamepad": gp,
            "mapped": mapped,
            "name": name,
            "raw_count": raw_count,
            "ps_btn_idx": ps_btn_idx,
            "fallback_ps_idx": fallback_ps,
        }

    def refresh_joystick(self) -> None:
        self._last_joy_scan = time.monotonic()
        if pygame is None or not self.available:
            return
        try:
            self._close_current()
            count = pygame.joystick.get_count()
            if count <= 0:
                self.device_name = None
                self.controller_mapped = False
                self.ps_btn_idx = None
                self._fallback_ps_idx = None
                return

            opened: list[dict] = []
            for idx in range(count):
                joy = None
                try:
                    joy = pygame.joystick.Joystick(idx)
                    joy.init()
                    if not self._is_real_gamepad(joy, idx):
                        joy.quit()
                        continue
                    opened.append(self._build_device_entry(joy, idx))
                except Exception:
                    if joy is not None:
                        try:
                            joy.quit()
                        except Exception:
                            pass

            if not opened:
                self.device_name = None
                self.controller_mapped = False
                self.ps_btn_idx = None
                self._fallback_ps_idx = None
                return

            opened.sort(key=lambda entry: (entry["prio"], entry["idx"]))
            self.devices = opened
            primary = opened[0]
            self.joy = primary["joy"]
            self.gamepad = primary["gamepad"]
            self.device_name = primary["name"]
            self.controller_mapped = bool(primary["mapped"])
            self.ps_btn_idx = primary["ps_btn_idx"]
            self._fallback_ps_idx = primary["fallback_ps_idx"]
            log.info(
                "DualSense ready: %s (mapped=%s, buttons=%s, PS button=%s, fallback_ps=%s, total_devices=%s)",
                primary["name"],
                primary["mapped"],
                primary["raw_count"],
                self.ps_btn_idx,
                self._fallback_ps_idx,
                len(opened),
            )
        except Exception:
            log.exception("refresh_joystick failed")
            self._close_current()
            self.device_name = None

    @staticmethod
    def _sdl_id(name: str, fallback: int) -> int:
        val = getattr(pygame, name, None)
        if val is None and sdl_controller is not None:
            val = getattr(sdl_controller, name, None)
        return int(fallback if val is None else val)

    def _read_pygame_device_live(self, dev: dict) -> dict | None:
        joy = dev.get("joy")
        if joy is None or not joy.get_init():
            return None
        gp = dev.get("gamepad")
        mapped = bool(dev.get("mapped")) and gp is not None
        raw_count = int(joy.get_numbuttons())
        raw_buttons = {i for i in range(raw_count) if joy.get_button(i)}
        name = str(dev.get("name") or "").casefold()

        hat_x = hat_y = 0
        for h_idx in range(joy.get_numhats()):
            hx, hy = joy.get_hat(h_idx)
            if hx or hy:
                hat_x, hat_y = int(hx), int(hy)
                break

        if mapped and gp is not None:
            lx_val = int(gp.get_axis(self._sdl_id("CONTROLLER_AXIS_LEFTX", 0)))
            ly_val = int(gp.get_axis(self._sdl_id("CONTROLLER_AXIS_LEFTY", 1)))
            axis_x = max(-1.0, min(1.0, lx_val / 32767.0))
            axis_y = max(-1.0, min(1.0, ly_val / 32767.0))
            dpad_u = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_DPAD_UP", 11)))
            dpad_d = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_DPAD_DOWN", 12)))
            dpad_l = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_DPAD_LEFT", 13)))
            dpad_r = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_DPAD_RIGHT", 14)))
            cross_down = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_A", 0)))
            back_down = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_B", 1)))
            square_down = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_X", 2)))
            triangle_down = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_Y", 3)))
            start_down = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_START", 6)))
            ps_down = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_GUIDE", 5)))
            fallback_ps = dev.get("fallback_ps_idx")
            if not ps_down and fallback_ps is not None and raw_count == 14:
                ps_down = fallback_ps in raw_buttons
            l1_down = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_LEFTSHOULDER", 9)))
            r1_down = bool(gp.get_button(self._sdl_id("CONTROLLER_BUTTON_RIGHTSHOULDER", 10)))
        else:
            axis_x = float(joy.get_axis(0)) if joy.get_numaxes() > 0 else 0.0
            axis_y = float(joy.get_axis(1)) if joy.get_numaxes() > 1 else 0.0
            dpad_u = DPAD_UP_BUTTON_INDEX in raw_buttons
            dpad_d = DPAD_DOWN_BUTTON_INDEX in raw_buttons
            dpad_l = DPAD_LEFT_BUTTON_INDEX in raw_buttons
            dpad_r = DPAD_RIGHT_BUTTON_INDEX in raw_buttons
            sony_directinput = raw_count in (13, 14) and any(
                token in name for token in ("dualsense", "wireless controller", "sony", "ps5", "ps4")
            )
            if sony_directinput:
                square_down = 0 in raw_buttons
                cross_down = 1 in raw_buttons
                back_down = 2 in raw_buttons
                triangle_down = 3 in raw_buttons
                l1_down = 4 in raw_buttons
                r1_down = 5 in raw_buttons
                start_down = 9 in raw_buttons
                ps_idx = (
                    PS4_LEGACY_PS_BUTTON_INDEX
                    if raw_count == 14
                    else (dev.get("ps_btn_idx") if dev.get("ps_btn_idx") is not None else PS_BUTTON_INDEX)
                )
                ps_down = ps_idx in raw_buttons
            else:
                cross_down = bool(raw_buttons & CROSS_FALLBACK_BUTTONS)
                back_down = 2 in raw_buttons
                square_down = False
                triangle_down = 3 in raw_buttons
                start_down = 6 in raw_buttons
                ps_btn = dev.get("ps_btn_idx")
                ps_down = ps_btn is not None and ps_btn in raw_buttons
                l1_down = 4 in raw_buttons
                r1_down = 5 in raw_buttons

        if abs(axis_x) < _RAW_STICK_NOISE_FLOOR:
            axis_x = 0.0
        if abs(axis_y) < _RAW_STICK_NOISE_FLOOR:
            axis_y = 0.0

        return {
            "raw_buttons": raw_buttons,
            "hat_x": hat_x,
            "hat_y": hat_y,
            "axis_x": axis_x,
            "axis_y": axis_y,
            "dpad_u": dpad_u,
            "dpad_d": dpad_d,
            "dpad_l": dpad_l,
            "dpad_r": dpad_r,
            "cross_down": cross_down,
            "back_down": back_down,
            "square_down": square_down,
            "triangle_down": triangle_down,
            "start_down": start_down,
            "ps_down": ps_down,
            "l1_down": l1_down,
            "r1_down": r1_down,
        }

    def _collect_live_inputs(self) -> dict | None:
        devs = list(getattr(self, "devices", []) or [])
        if not devs and self.joy is not None:
            devs = [{
                "joy": self.joy,
                "gamepad": self.gamepad,
                "mapped": bool(self.controller_mapped),
                "name": self.device_name or "",
                "ps_btn_idx": self.ps_btn_idx,
                "fallback_ps_idx": getattr(self, "_fallback_ps_idx", None),
            }]

        snapshots: list[dict] = []
        for dev in devs:
            snap = self._read_pygame_device_live(dev)
            if snap is not None:
                snapshots.append(snap)

        if hasattr(self, "raw_hid") and self.raw_hid is not None:
            for rsnap in self.raw_hid.get_snapshots():
                snapshots.append(rsnap)

        # Also query Windows XInput (including XInputGetStateEx Guide/PS button)
        # so ViGEm virtual Xbox 360 output from DS4Windows always works even when
        # HidHide hides the physical DualSense.
        for xstate in _read_xinput_gamepad_states():
            ax = 0.0 if abs(xstate["axis_x"]) < _RAW_STICK_NOISE_FLOOR else xstate["axis_x"]
            ay = 0.0 if abs(xstate["axis_y"]) < _RAW_STICK_NOISE_FLOOR else xstate["axis_y"]
            snapshots.append({
                "raw_buttons": set(),
                "hat_x": 0,
                "hat_y": 0,
                "axis_x": ax,
                "axis_y": ay,
                "dpad_u": xstate["dpad_u"],
                "dpad_d": xstate["dpad_d"],
                "dpad_l": xstate["dpad_l"],
                "dpad_r": xstate["dpad_r"],
                "cross_down": xstate["cross_down"],
                "back_down": xstate["back_down"],
                "square_down": xstate["square_down"],
                "triangle_down": xstate["triangle_down"],
                "start_down": xstate["start_down"],
                "ps_down": xstate["ps_down"],
                "l1_down": xstate["l1_down"],
                "r1_down": xstate["r1_down"],
            })

        if not snapshots:
            return None

        raw_buttons: set[int] = set()
        hat_x = hat_y = 0
        axis_x = axis_y = 0.0
        best_stick_mag = 0.0
        dpad_u = dpad_d = dpad_l = dpad_r = False
        cross_down = back_down = square_down = triangle_down = start_down = ps_down = l1_down = r1_down = False

        for snap in snapshots:
            raw_buttons.update(snap["raw_buttons"])
            if not hat_x and not hat_y and (snap["hat_x"] or snap["hat_y"]):
                hat_x, hat_y = snap["hat_x"], snap["hat_y"]
            mag = max(abs(snap["axis_x"]), abs(snap["axis_y"]))
            if mag > best_stick_mag:
                best_stick_mag = mag
                axis_x, axis_y = snap["axis_x"], snap["axis_y"]
            dpad_u = dpad_u or snap["dpad_u"]
            dpad_d = dpad_d or snap["dpad_d"]
            dpad_l = dpad_l or snap["dpad_l"]
            dpad_r = dpad_r or snap["dpad_r"]
            cross_down = cross_down or snap["cross_down"]
            back_down = back_down or snap["back_down"]
            square_down = square_down or snap["square_down"]
            triangle_down = triangle_down or snap["triangle_down"]
            start_down = start_down or snap["start_down"]
            ps_down = ps_down or snap["ps_down"]
            l1_down = l1_down or snap["l1_down"]
            r1_down = r1_down or snap["r1_down"]

        return {
            "raw_buttons": raw_buttons,
            "hat_x": hat_x,
            "hat_y": hat_y,
            "axis_x": axis_x,
            "axis_y": axis_y,
            "dpad_u": dpad_u,
            "dpad_d": dpad_d,
            "dpad_l": dpad_l,
            "dpad_r": dpad_r,
            "cross_down": cross_down,
            "back_down": back_down,
            "square_down": square_down,
            "triangle_down": triangle_down,
            "start_down": start_down,
            "ps_down": ps_down,
            "l1_down": l1_down,
            "r1_down": r1_down,
        }

    def read(self) -> tuple[int, bool, bool, bool] | None:
        """Read controller edges across active pads (pygame + RawHID + XInput)."""
        self.square_pressed = False
        self.triangle_pressed = False
        self.start_pressed = False
        self.language_switch_delta = 0
        try:
            if pygame is not None and self.available:
                events = pygame.event.get()
                hotplug = any(
                    ev.type in (
                        getattr(pygame, "JOYDEVICEADDED", -1001),
                        getattr(pygame, "JOYDEVICEREMOVED", -1002),
                        getattr(pygame, "CONTROLLERDEVICEADDED", -1003),
                        getattr(pygame, "CONTROLLERDEVICEREMOVED", -1004),
                    )
                    for ev in events
                )
                now_scan = time.monotonic()
                if hotplug or (self.joy is not None and not self.joy.get_init()) or (
                    not self.devices and now_scan - float(getattr(self, "_last_joy_scan", 0.0)) >= 1.5
                ):
                    self.refresh_joystick()

            live = self._collect_live_inputs()
            if live is None:
                self.prev_buttons.clear()
                self.prev_cross = False
                self.prev_ps = False
                self.prev_back = False
                self.prev_l1 = self.prev_r1 = False
                self.prev_square = self.prev_triangle = self.prev_start = False
                return None

            self.prev_buttons = set(live["raw_buttons"])
            hat_x = live["hat_x"]
            hat_y = live["hat_y"]
            axis_x = live["axis_x"]
            axis_y = live["axis_y"]
            dpad_u = live["dpad_u"]
            dpad_d = live["dpad_d"]
            dpad_l = live["dpad_l"]
            dpad_r = live["dpad_r"]
            cross_down = live["cross_down"]
            back_down = live["back_down"]
            square_down = live["square_down"]
            triangle_down = live["triangle_down"]
            start_down = live["start_down"]
            ps_down = live["ps_down"]
            l1_down = live["l1_down"]
            r1_down = live["r1_down"]

            l1_pressed = l1_down and not self.prev_l1
            r1_pressed = r1_down and not self.prev_r1
            self.prev_l1, self.prev_r1 = l1_down, r1_down
            # The physical buttons are placed left-to-right EN then FR.
            self.language_switch_delta = (1 if l1_pressed else -1 if r1_pressed else 0)

            self.square_pressed = square_down and not self.prev_square
            self.triangle_pressed = triangle_down and not self.prev_triangle
            self.start_pressed = start_down and not self.prev_start
            self.prev_square = square_down
            self.prev_triangle = triangle_down
            self.prev_start = start_down

            ps_pressed = ps_down and not self.prev_ps
            back_pressed = back_down and not self.prev_back
            self.prev_ps = ps_down
            self.prev_back = back_down

            if hat_x < 0:
                direction = -1
            elif hat_x > 0:
                direction = 1
            elif hat_y > 0:
                direction = -2
            elif hat_y < 0:
                direction = 2
            elif dpad_l != dpad_r:
                direction = -1 if dpad_l else 1
            elif dpad_u != dpad_d:
                direction = -2 if dpad_u else 2
            elif max(abs(axis_x), abs(axis_y)) >= STICK_DEADZONE:
                if abs(axis_x) >= abs(axis_y):
                    direction = -1 if axis_x < 0 else 1
                else:
                    direction = -2 if axis_y < 0 else 2
            else:
                direction = 0

            cross_pressed = cross_down and not self.prev_cross
            self.prev_cross = cross_down
            if ps_pressed:
                return (0, False, True, False)
            return (direction, cross_pressed, False, back_pressed)
        except Exception:
            log.exception("Controller read failed")
            if pygame is not None and self.available:
                self.refresh_joystick()
            return None

    def _current_button_flags(self) -> tuple[set[int], bool, bool, bool, bool, bool, bool, bool, bool, bool] | None:
        """Read current live controller state without consuming pygame events."""
        live = self._collect_live_inputs()
        if live is None:
            return None
        dir_active = (
            bool(live["hat_x"] or live["hat_y"])
            or live["dpad_u"] or live["dpad_d"] or live["dpad_l"] or live["dpad_r"]
            or max(abs(live["axis_x"]), abs(live["axis_y"])) >= STICK_DEADZONE
        )
        return (
            live["raw_buttons"],
            dir_active,
            live["cross_down"],
            live["back_down"],
            live["square_down"],
            live["triangle_down"],
            live["start_down"],
            live["ps_down"],
            live["l1_down"],
            live["r1_down"],
        )

    def are_inputs_neutral(self) -> bool:
        """Return True when no controller button, D-pad, or stick direction is actively held."""
        try:
            if pygame is not None and self.available:
                pygame.event.pump()
            state = self._current_button_flags()
            if state is None:
                return True
            (raw_buttons, dir_active, cross_down, back_down,
             square_down, triangle_down, start_down, ps_down, l1_down, r1_down) = state
            return not (
                bool(raw_buttons) or dir_active or cross_down or back_down
                or square_down or triangle_down or start_down or ps_down or l1_down or r1_down
            )
        except Exception:
            return True

    def sync_neutral_baseline(self) -> None:
        """Align previous button state with hardware state so held/released buttons never trigger synthetic edges."""
        self.square_pressed = False
        self.triangle_pressed = False
        self.start_pressed = False
        self.language_switch_delta = 0
        try:
            if pygame is not None and self.available:
                pygame.event.pump()
            state = self._current_button_flags()
            if state is None:
                return
            (raw_buttons, _dir_active, cross_down, back_down,
             square_down, triangle_down, start_down, ps_down, l1_down, r1_down) = state
            self.prev_buttons = set(raw_buttons)
            self.prev_cross = bool(cross_down)
            self.prev_back = bool(back_down)
            self.prev_square = bool(square_down)
            self.prev_triangle = bool(triangle_down)
            self.prev_start = bool(start_down)
            self.prev_ps = bool(ps_down)
            self.prev_l1 = bool(l1_down)
            self.prev_r1 = bool(r1_down)
        except Exception:
            log.debug("Could not sync DualSense neutral baseline", exc_info=True)

    def shutdown(self) -> None:
        try:
            if hasattr(self, "raw_hid") and self.raw_hid is not None:
                self.raw_hid.stop()
        except Exception:
            pass
        if pygame is None:
            return
        try:
            self._close_current()
            if sdl_controller is not None:
                try:
                    sdl_controller.quit()
                except Exception:
                    pass
            pygame.joystick.quit()
            pygame.quit()
        except Exception:
            pass


class AuroraBackground:
    """Low-resolution adaptive Aurora renderer on a worker thread."""

    def __init__(self, root: tk.Tk, source_path: str | Path | None = None) -> None:
        if Image is None or ImageTk is None:
            raise RuntimeError(f"Pillow is not installed: {_pillow_import_error}")
        if pygame is None:
            raise RuntimeError(f"pygame is not installed: {_pygame_import_error}")

        self.root = root
        self.source_path = Path(source_path) if source_path else Path(__file__).resolve().with_name("aurora.py")
        self.closed = False
        self.photo = None
        self.photo_size: tuple[int, int] | None = None
        self.last_photo_seq = -1
        self.frame_lock = threading.Lock()
        self.latest_frame: tuple[int, bytes, tuple[int, int]] | None = None
        self.frame_seq = 0
        self.stop_event = threading.Event()
        self.render_enabled = threading.Event()
        self.render_enabled.set()
        self.last_frame_ms = 0.0

        if not self.source_path.is_file():
            raise FileNotFoundError(
                f"Aurora source not found: {self.source_path}. "
                "Place aurora.py in the same folder as JENNALZHub."
            )

        if not pygame.get_init():
            pygame.init()
        if not pygame.font.get_init():
            pygame.font.init()

        self.screen_w = max(800, int(root.winfo_screenwidth()))
        self.screen_h = max(520, int(root.winfo_screenheight()))

        self.cols = 80
        self.rows = max(30, round((self.cols * 8) * self.screen_h / (self.screen_w * 12)))
        self.min_cols = 56
        self.max_cols = 96
        self.resize_filter = getattr(Image, "Resampling", Image).BILINEAR
        self.app = self._load_aurora_source()

        self._original_curtain_counts = [int(c["n"]) for c in self.app.CURTAINS]
        for c, base_n in zip(self.app.CURTAINS, self._original_curtain_counts):
            c["n"] = max(70, int(base_n * 0.40 * (self.cols / 80)))
        self.app.SKY_STARS = {k: v[:150] for k, v in self.app.SKY_STARS.items()}
        self.app.GLINTS = {k: v[:220] for k, v in self.app.GLINTS.items()}

        self.renderer = self._make_renderer(self.cols)
        self._perf_samples: list[float] = []
        self._frames_since_quality_change = 0
        self._frame_count = 0
        self._last_perf_log = time.perf_counter()
        self._thread = threading.Thread(
            target=self._render_loop,
            name="WinHub-Aurora-Renderer",
            daemon=True,
        )
        self._thread.start()

    def _load_aurora_source(self):
        source = self.source_path.read_text(encoding="utf-8-sig")
        old_ridge = "a = np.arange(-0.45, 0.45, 4.0 / f)"
        new_ridge = (
            "a = np.arange(-_AURORA_VIEW_HALF_ANGLE, "
            "_AURORA_VIEW_HALF_ANGLE, 4.0 / f)"
        )
        old_firs = "rng.uniform(-0.45 * f, 0.45 * f, 320)"
        new_firs = (
            "rng.uniform(-_AURORA_VIEW_HALF_ANGLE * f, "
            "_AURORA_VIEW_HALF_ANGLE * f, 320)"
        )
        if old_ridge not in source or old_firs not in source:
            raise RuntimeError(
                "The supplied aurora.py does not contain the expected shoreline settings. "
                "Use the original aurora.py file alongside JENNALZHub."
            )

        source = source.replace(old_ridge, new_ridge, 1)
        source = source.replace(old_firs, new_firs, 1)

        # Keep the original animated scene, but freeze only camera/ground travel.
        motion_replacements = (
            ("zw = z + DRIFT * t", "zw = z"),
            ("cz = DRIFT * t", "cz = 0.0"),
            (
                'f"letters {int((char > 0).sum()):,}      walked {DRIFT * t:4.1f} m"',
                'f"letters {int((char > 0).sum()):,}      fixed camera 1.0x"',
            ),
            # The original renderer animated the curtain height envelope with
            # storm intensity/noise. That makes the whole aurora look as if the
            # background is breathing/zooming. Keep its geometry fixed; colour,
            # brightness, folds, surges and the stars remain animated.
            (
                'tall = c["tall"] * self.h / Q * (0.40 + 0.75 * coarse) * (0.62 + 0.70 * fine) * (0.40 + 0.60 * act) * (1 + 0.3 * s_all)',
                'tall = np.full(u.shape, c["tall"] * self.h / Q, dtype=np.float32)',
            ),
        )
        replaced_motion = 0
        for moving_code, fixed_code in motion_replacements:
            if moving_code in source:
                source = source.replace(moving_code, fixed_code, 1)
                replaced_motion += 1
        # Match the exact source line generated above.  The old check used
        # single quotes around the dictionary key, while the replacement emits
        # double quotes; that mismatch rejected every otherwise-valid Aurora
        # source and silently left JENNALZHub with its plain fallback background.
        fixed_tall_source = 'tall = np.full(u.shape, c["tall"] * self.h / Q, dtype=np.float32)'
        if ("zw = z" not in source or "cz = 0.0" not in source
                or fixed_tall_source not in source):
            raise RuntimeError(
                "The supplied aurora.py does not contain the expected camera-motion markers. "
                "The fixed-view Aurora renderer cannot be enabled safely."
            )

        module_name = "_winhub_embedded_aurora"
        spec = importlib.util.spec_from_file_location(module_name, self.source_path)
        if spec is None:
            raise RuntimeError(f"Could not load Aurora source: {self.source_path}")
        module = importlib.util.module_from_spec(spec)

        # Calculate the angular coverage from the actual output aspect ratio.
        # The additional margin keeps the aurora and distant shoreline beyond
        # both screen edges so no empty side gaps appear on ultrawide/16:9 screens.
        approx_h = max(240, round(self.cols * 8 * self.screen_h / self.screen_w))
        focal = 1.05 * approx_h
        visible_half_angle = math.atan((self.cols * 8 / 2) / focal)
        coverage_half_angle = max(0.70, visible_half_angle + 0.24)
        module.__dict__["_AURORA_VIEW_HALF_ANGLE"] = coverage_half_angle

        sys.modules[module_name] = module
        exec(compile(source, str(self.source_path), "exec"), module.__dict__)

        for curtain in module.CURTAINS:
            curtain["a0"] = -coverage_half_angle
            curtain["span"] = 2.0 * coverage_half_angle
            # Restore the original curtain geometry, then scale only its
            # vertical reach so the aurora fills the usable screen height.
            curtain["tall"] = min(0.90, float(curtain["tall"]) * 1.85)

        module.CREDIT = " "
        log.info(
            "Aurora restored: full-frame coverage ±%.3f rad, fixed 1.0x camera, "
            "fixed geometry patches=%s/4, full-height curtains x1.85",
            coverage_half_angle, replaced_motion,
        )
        return module
    def _make_renderer(self, cols: int):
        rows = max(30, round((cols * 8) * self.screen_h / (self.screen_w * 12)))
        scale = cols / 80.0
        for c, base_n in zip(self.app.CURTAINS, self._original_curtain_counts):
            c["n"] = max(60, int(base_n * 0.40 * scale))
        renderer = self.app.Renderer(cols=cols, rows=rows)
        renderer.label = lambda *args, **kwargs: None
        self.rows = rows
        return renderer

    def _adapt_quality(self, render_seconds: float) -> None:
        """Keep the Aurora projection and render dimensions fixed between frames.

        Adaptive resolution used to rebuild the scene at changing column counts.
        Although the output was resized back to the canvas, changing the internal
        projection sampling could make the wallpaper appear to pulse. We now keep
        one stable renderer/camera geometry for the full session.
        """
        self._perf_samples.append(render_seconds)
        if len(self._perf_samples) > 30:
            self._perf_samples.pop(0)
        self._frames_since_quality_change += 1
        # No renderer recreation or scale changes are performed here.

    def _render_loop(self) -> None:
        last_time = time.perf_counter()
        target_frame_seconds = 1.0 / 30.0
        while not self.stop_event.is_set():
            if not self.render_enabled.is_set():
                self.stop_event.wait(0.12)
                last_time = time.perf_counter()
                continue

            started = time.perf_counter()
            dt = min(max(started - last_time, 0.0), 0.25)
            last_time = started
            try:
                self.app_time = (getattr(self, "app_time", 0.0) + dt) % self.app.LOOP
                surface = self.renderer.draw(self.app_time)
                raw = pygame.image.tostring(surface, "RGB")
                size = surface.get_size()
                with self.frame_lock:
                    self.frame_seq += 1
                    self.latest_frame = (self.frame_seq, raw, size)
                elapsed = time.perf_counter() - started
                self.last_frame_ms = elapsed * 1000.0
                self._frame_count += 1
                self._adapt_quality(elapsed)

                now = time.perf_counter()
                if now - self._last_perf_log >= 10.0:
                    log.info("Aurora renderer: %.1f ms/frame, %s x %s internal, %s frames",
                             self.last_frame_ms, self.cols * 8, self.rows * 12, self._frame_count)
                    self._last_perf_log = now
                remaining = target_frame_seconds - (time.perf_counter() - started)
                if remaining > 0:
                    self.stop_event.wait(remaining)
            except Exception:
                log.exception("Aurora worker render failed")
                self.stop_event.wait(0.25)

    def update(self, width: int | None = None, height: int | None = None):
        """Transfer the newest worker frame to Tk; called only on Tk's thread."""
        if self.closed:
            return self.photo
        target_w = max(1, int(width or self.screen_w))
        target_h = max(1, int(height or self.screen_h))
        with self.frame_lock:
            packet = self.latest_frame
        if packet is None:
            return self.photo
        seq, raw, frame_size = packet
        if seq == self.last_photo_seq:
            return self.photo

        frame = Image.frombytes("RGB", frame_size, raw)
        # Directly fit the fixed-camera frame to the canvas bounds. This is a
        # single uniform viewport mapping (not a time-varying zoom/pan/crop).
        # The renderer aspect ratio is created from the display aspect ratio in
        # __init__, so this preserves the same framing on every animation frame.
        if frame.size != (target_w, target_h):
            frame = frame.resize((target_w, target_h), self.resize_filter)

        if self.photo is None or self.photo_size != (target_w, target_h):
            self.photo = ImageTk.PhotoImage(frame, master=self.root)
            self.photo_size = (target_w, target_h)
        else:
            self.photo.paste(frame)
        self.last_photo_seq = seq
        return self.photo

    def close(self) -> None:
        self.closed = True
        self.stop_event.set()
        self.render_enabled.set()
        try:
            if self._thread.is_alive():
                self._thread.join(timeout=1.5)
        except Exception:
            pass
        self.renderer = None
        self.app = None
        self.photo = None


# -------------------- Feishin / OpenSubsonic integration --------------------

class FeishinRemoteClient:
    """Small standard-library WebSocket client for Feishin's remote-control API."""

    WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

    def __init__(self, url: str, username: str = "", password: str = "") -> None:
        self.url = (url or "").strip()
        self.username = username or ""
        self.password = password or ""
        self.events: queue.Queue[dict] = queue.Queue()
        self.commands: queue.Queue[dict] = queue.Queue()
        self.stop_event = threading.Event()
        self.connected = threading.Event()
        self.ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._socket: socket.socket | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="FeishinRemote", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        sock = self._socket
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass
        self.connected.clear()
        self.ready.clear()

    def send_event(self, event: str, **fields) -> bool:
        if self.stop_event.is_set() or not self.ready.is_set():
            return False
        payload = {"event": event}
        payload.update(fields)
        self.commands.put(payload)
        return True

    @staticmethod
    def _masked_frame(payload: bytes, opcode: int = 1) -> bytes:
        mask = os.urandom(4)
        length = len(payload)
        first = bytes((0x80 | (opcode & 0x0F),))
        if length < 126:
            header = first + bytes((0x80 | length,))
        elif length < 65536:
            header = first + bytes((0x80 | 126,)) + struct.pack("!H", length)
        else:
            header = first + bytes((0x80 | 127,)) + struct.pack("!Q", length)
        masked = bytes(value ^ mask[index & 3] for index, value in enumerate(payload))
        return header + mask + masked

    def _send_frame(self, sock: socket.socket, payload: bytes, opcode: int = 1) -> None:
        sock.sendall(self._masked_frame(payload, opcode))

    @staticmethod
    def _decode_frames(buffer: bytearray) -> list[tuple[bool, int, bytes]]:
        frames: list[tuple[bool, int, bytes]] = []
        while len(buffer) >= 2:
            first, second = buffer[0], buffer[1]
            fin = bool(first & 0x80)
            opcode = first & 0x0F
            masked = bool(second & 0x80)
            length = second & 0x7F
            offset = 2
            if length == 126:
                if len(buffer) < offset + 2:
                    break
                length = struct.unpack("!H", buffer[offset:offset + 2])[0]
                offset += 2
            elif length == 127:
                if len(buffer) < offset + 8:
                    break
                length = struct.unpack("!Q", buffer[offset:offset + 8])[0]
                offset += 8
            if length > 16 * 1024 * 1024:
                raise ValueError("Feishin WebSocket frame is unexpectedly large")
            mask_key = b""
            if masked:
                if len(buffer) < offset + 4:
                    break
                mask_key = bytes(buffer[offset:offset + 4])
                offset += 4
            if len(buffer) < offset + length:
                break
            payload = bytes(buffer[offset:offset + length])
            del buffer[:offset + length]
            if masked:
                payload = bytes(value ^ mask_key[index & 3] for index, value in enumerate(payload))
            frames.append((fin, opcode, payload))
        return frames

    def _connect(self) -> socket.socket:
        parsed = urllib.parse.urlsplit(self.url)
        scheme = parsed.scheme.lower()
        if scheme not in ("ws", "wss", "http", "https"):
            raise ValueError("Remote URL must start with ws:// or wss://")
        secure = scheme in ("wss", "https")
        host = parsed.hostname
        if not host:
            raise ValueError("Feishin Remote URL has no hostname")
        port = parsed.port or (443 if secure else 80)
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        raw = socket.create_connection((host, port), timeout=5)
        if secure:
            raw = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
        self._socket = raw
        raw.settimeout(5)

        client_key = base64.b64encode(os.urandom(16)).decode("ascii")
        host_header = f"{host}:{port}"
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {client_key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "User-Agent: WIN-HUB-Feishin-Remote/1.0\r\n\r\n"
        )
        raw.sendall(request.encode("ascii"))
        handshake = bytearray()
        while b"\r\n\r\n" not in handshake:
            chunk = raw.recv(4096)
            if not chunk:
                raise ConnectionError("Feishin closed the remote connection during handshake")
            handshake.extend(chunk)
            if len(handshake) > 65536:
                raise ConnectionError("Feishin WebSocket handshake response is too large")
        header_bytes, extra = bytes(handshake).split(b"\r\n\r\n", 1)
        header_text = header_bytes.decode("iso-8859-1", errors="replace")
        lines = header_text.split("\r\n")
        if not lines or " 101 " not in f" {lines[0]} ":
            raise ConnectionError(f"Feishin Remote did not accept WebSocket upgrade: {lines[0] if lines else 'no response'}")
        headers = {}
        for line in lines[1:]:
            if ":" in line:
                key, value = line.split(":", 1)
                headers[key.strip().lower()] = value.strip()
        expected = base64.b64encode(hashlib.sha1((client_key + self.WS_GUID).encode("ascii")).digest()).decode("ascii")
        if headers.get("sec-websocket-accept") != expected:
            raise ConnectionError("Feishin WebSocket handshake validation failed")
        raw.settimeout(0.15)

        if self.username or self.password:
            raw.sendall(self._masked_frame(json.dumps({
                "event": "authenticate",
                "header": "Basic " + base64.b64encode(f"{self.username}:{self.password}".encode("utf-8")).decode("ascii"),
            }).encode("utf-8")))
        self.connected.set()
        self.events.put({"event": "connection", "data": {"connected": True}})
        self._initial_bytes = extra if extra else b""
        return raw

    def _run(self) -> None:
        retry_seconds = 2
        while not self.stop_event.is_set():
            sock = None
            try:
                sock = self._connect()
                buffer = bytearray(getattr(self, "_initial_bytes", b""))
                fragment = bytearray()
                fragment_opcode = 0
                while not self.stop_event.is_set():
                    if self.ready.is_set():
                        try:
                            while True:
                                command = self.commands.get_nowait()
                                self._send_frame(sock, json.dumps(command, ensure_ascii=False).encode("utf-8"))
                        except queue.Empty:
                            pass

                    try:
                        chunk = sock.recv(8192)
                        if chunk:
                            buffer.extend(chunk)
                        elif chunk == b"":
                            raise ConnectionError("Feishin Remote disconnected")
                    except socket.timeout:
                        pass

                    for fin, opcode, payload in self._decode_frames(buffer):
                        if opcode == 8:
                            close_code = None
                            close_reason = ""
                            if len(payload) >= 2:
                                close_code = struct.unpack("!H", payload[:2])[0]
                                close_reason = payload[2:].decode("utf-8", errors="replace").strip()
                            if close_code == 4004:
                                detail = close_reason or "Remote authentication failed or timed out"
                                raise ConnectionError(f"Feishin Remote authentication failed (4004): {detail}")
                            if close_code is not None:
                                detail = f" ({close_code})" + (f": {close_reason}" if close_reason else "")
                                raise ConnectionError("Feishin Remote closed the WebSocket" + detail)
                            raise ConnectionError("Feishin Remote closed the WebSocket")
                        if opcode == 9:
                            self._send_frame(sock, payload, opcode=10)
                            continue
                        if opcode == 10:
                            continue
                        if opcode == 1:
                            fragment = bytearray(payload)
                            fragment_opcode = 1
                            if not fin:
                                continue
                        elif opcode == 0 and fragment_opcode == 1:
                            fragment.extend(payload)
                            if len(fragment) > 8 * 1024 * 1024:
                                raise ValueError("Feishin fragmented message is too large")
                            if not fin:
                                continue
                        elif opcode == 2:
                            fragment.clear()
                            fragment_opcode = 0
                            continue
                        else:
                            continue

                        try:
                            data = json.loads(fragment.decode("utf-8"))
                            if isinstance(data, dict):
                                self.events.put(data)
                                if data.get("event") == "state":
                                    self.ready.set()
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            log.warning("Ignored an unreadable Feishin remote message")
                        fragment.clear()
                        fragment_opcode = 0
            except Exception as exc:
                if not self.stop_event.is_set():
                    self.events.put({"event": "connection", "data": {"connected": False, "error": str(exc)}})
                    log.info("Feishin remote disconnected: %s", exc)
            finally:
                self.connected.clear()
                self.ready.clear()
                while True:
                    try:
                        self.commands.get_nowait()
                    except queue.Empty:
                        break
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
                self._socket = None
            if self.stop_event.wait(retry_seconds):
                break
            retry_seconds = min(30, retry_seconds * 2)
        self.connected.clear()


class SubsonicClient:
    """Subsonic/OpenSubsonic + Navidrome native REST client used for library browsing."""

    def __init__(self, base_url: str, username: str, password: str, timeout: int = 18) -> None:
        raw_url = (base_url or "").strip().split("#", 1)[0].rstrip("/")
        if raw_url and "://" not in raw_url:
            raw_url = "http://" + raw_url
        self.base_url = raw_url
        self.username = (username or "").strip()
        self.password = password or ""
        self.timeout = timeout
        self.client_name = "JENNALZHub"
        self.api_version = "1.16.1"
        self._working_auth: tuple | None = None

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.username and self.password)

    def _base_path(self) -> str:
        parsed = urllib.parse.urlsplit(self.base_url)
        path = parsed.path.rstrip("/")
        if path.lower().endswith("/rest"):
            path = path[:-5].rstrip("/")
        elif path.lower().endswith("/app"):
            path = path[:-4].rstrip("/")
        return path

    def _endpoint_url(self, endpoint: str) -> str:
        parsed = urllib.parse.urlsplit(self.base_url)
        rest_path = self._base_path() + "/rest"
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, rest_path + "/" + endpoint + ".view", "", ""))

    def _navidrome_url(self, route: str) -> str:
        parsed = urllib.parse.urlsplit(self.base_url)
        route_path = self._base_path() + "/" + route.lstrip("/")
        return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, route_path, "", ""))

    def _navidrome_login_url(self) -> str:
        return self._navidrome_url("auth/login")

    def _auth_candidates(self) -> list[tuple[str, str, str]]:
        candidates: list[tuple[str, str, str]] = []
        usernames: list[str] = [self.username]
        if self.username.lower() != self.username:
            usernames.append(self.username.lower())
        passwords: list[str] = [self.password]
        stripped_pw = self.password.strip()
        if stripped_pw and stripped_pw != self.password:
            passwords.append(stripped_pw)
        for u in usernames:
            for pw in passwords:
                for mode in ("token", "enc", "plain", "basic", "post_plain", "feishin_token"):
                    cand = (mode, u, pw)
                    if cand not in candidates:
                        candidates.append(cand)
        return candidates

    def _build_auth_pairs(self, mode: str, username: str, password: str, *, fixed_salt: str = "") -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = [("u", username)]
        client_name = "Feishin" if mode == "feishin_token" else self.client_name
        api_ver = "1.13.0" if mode == "feishin_token" else self.api_version
        if mode == "navidrome_token":
            pairs.extend((("t", password), ("s", fixed_salt)))
        elif mode in ("token", "feishin_token"):
            salt = secrets.token_hex(8)
            token = hashlib.md5((password + salt).encode("utf-8")).hexdigest()
            pairs.extend((("t", token), ("s", salt)))
        elif mode == "enc":
            pairs.append(("p", "enc:" + password.encode("utf-8").hex()))
        else:
            pairs.append(("p", password))
        pairs.extend((("v", api_ver), ("c", client_name), ("f", "json")))
        return pairs

    def _send_once(
        self,
        endpoint: str,
        params: dict | None,
        mode: str,
        username: str,
        password: str,
        *,
        fixed_salt: str = "",
    ) -> dict:
        auth_pairs = self._build_auth_pairs(mode, username, password, fixed_salt=fixed_salt)
        extra_pairs: list[tuple[str, str]] = []
        for key, value in (params or {}).items():
            if isinstance(value, (list, tuple)):
                extra_pairs.extend((key, str(item)) for item in value)
            elif value is not None:
                extra_pairs.append((key, str(value)))
        base_endpoint = self._endpoint_url(endpoint)
        all_pairs = auth_pairs + extra_pairs
        query = urllib.parse.urlencode(all_pairs)
        headers = {"User-Agent": "WIN-HUB-Feishin/1.0"}
        if mode == "basic":
            creds = base64.b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
            headers["Authorization"] = f"Basic {creds}"
        if mode == "post_plain":
            req = urllib.request.Request(
                base_endpoint,
                data=query.encode("utf-8"),
                headers={**headers, "Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
        elif len(base_endpoint) + 1 + len(query) <= 1600:
            req = urllib.request.Request(f"{base_endpoint}?{query}", headers=headers, method="GET")
        else:
            auth_query = urllib.parse.urlencode(auth_pairs)
            body = urllib.parse.urlencode(extra_pairs).encode("utf-8")
            req = urllib.request.Request(
                f"{base_endpoint}?{auth_query}",
                data=body,
                headers={**headers, "Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                payload = response.read(12 * 1024 * 1024)
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                raise RuntimeError(f"Music server auth HTTP error {exc.code}") from exc
            raise RuntimeError(f"Music server HTTP error {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Cannot reach music server: {exc.reason}") from exc
        try:
            data = json.loads(payload.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RuntimeError("Music server returned an invalid JSON response") from exc
        response = data.get("subsonic-response", {})
        if response.get("status") != "ok":
            error = response.get("error") or {}
            message = error.get("message", "Unknown Subsonic API error")
            code = error.get("code", "?")
            raise RuntimeError(f"Music server API error {code}: {message}")
        return response

    def _try_navidrome_login(self, username: str, password: str) -> dict | None:
        """Attempt Navidrome /auth/login returning Subsonic token/salt and/or JWT."""
        login_url = self._navidrome_login_url()
        body = json.dumps({"username": username, "password": password}).encode("utf-8")
        req = urllib.request.Request(
            login_url,
            data=body,
            headers={
                "User-Agent": "WIN-HUB-Feishin/1.0",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=min(self.timeout, 8)) as resp:
                data = json.loads(resp.read(1024 * 1024).decode("utf-8-sig"))
            if isinstance(data, dict) and (data.get("token") or (data.get("subsonicToken") and data.get("subsonicSalt"))):
                return data
        except Exception:
            return None
        return None

    def _navidrome_api_request(
        self,
        route: str,
        *,
        params: dict | None = None,
        method: str = "GET",
        json_body: dict | list | None = None,
    ):
        cached = self._working_auth
        if not cached or cached[0] != "navidrome_jwt":
            raise RuntimeError("Navidrome JWT session is not active")
        jwt_token = str(cached[3])
        client_id = str(cached[4] or "")
        url = self._navidrome_url(route)
        if params:
            url = f"{url}?{urllib.parse.urlencode(params)}"
        headers = {
            "User-Agent": "WIN-HUB-Feishin/1.0",
            "x-nd-authorization": f"Bearer {jwt_token}",
        }
        if client_id:
            headers["x-nd-client-unique-id"] = client_id
        data_bytes = None
        if json_body is not None:
            data_bytes = json.dumps(json_body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read(12 * 1024 * 1024)
            return json.loads(raw.decode("utf-8-sig")) if raw else {}
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                self._working_auth = None
                raise RuntimeError(f"Music server auth HTTP error {exc.code}") from exc
            raise RuntimeError(f"Music server HTTP error {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Cannot reach music server: {exc.reason}") from exc

    def _ensure_navidrome_jwt_or_raise(self, last_auth_exc: RuntimeError | None) -> None:
        tried_pairs: list[tuple[str, str]] = []
        for u in (self.username, self.username.lower()):
            for pw in (self.password, self.password.strip()):
                if pw and (u, pw) not in tried_pairs:
                    tried_pairs.append((u, pw))
        for u, pw in tried_pairs:
            data = self._try_navidrome_login(u, pw)
            if isinstance(data, dict) and data.get("token"):
                resolved_user = str(data.get("username") or u).strip() or u
                self._working_auth = (
                    "navidrome_jwt",
                    resolved_user,
                    pw,
                    str(data["token"]),
                    str(data.get("id") or ""),
                )
                log.info("Authenticated with Navidrome /api JWT fallback (user=%r)", resolved_user)
                return
        err = last_auth_exc or RuntimeError("Music server API error 40: Wrong username or password")
        raise RuntimeError(
            f"{err} (URL: {self.base_url} | server_username: {self.username!r} — "
            "All tracks & Albums use Feishin Remote; Genres/Artists/Favorites/Recent require matching "
            "server_url, server_username & server_password in jennalz_feishin.json)"
        )

    def _using_navidrome_jwt(self) -> bool:
        return bool(self._working_auth and self._working_auth[0] == "navidrome_jwt")

    def request(self, endpoint: str, params: dict | None = None) -> dict:
        if not self.configured:
            raise RuntimeError("Configure server_url, server_username and server_password in jennalz_feishin.json first")

        if self._working_auth is not None:
            cached = self._working_auth
            try:
                if cached[0] == "navidrome_token" and len(cached) == 4:
                    return self._send_once(endpoint, params, "navidrome_token", cached[1], cached[2], fixed_salt=cached[3])
                if cached[0] != "navidrome_jwt" and len(cached) == 3:
                    return self._send_once(endpoint, params, cached[0], cached[1], cached[2])
            except RuntimeError as exc:
                msg = str(exc)
                if not any(t in msg for t in ("API error 40:", "API error 41:", "auth HTTP error 401", "auth HTTP error 403")):
                    raise
                self._working_auth = None

        last_auth_exc: RuntimeError | None = None
        for mode, username, password in self._auth_candidates():
            try:
                response = self._send_once(endpoint, params, mode, username, password)
                self._working_auth = (mode, username, password)
                log.info("Subsonic authentication succeeded using mode=%s (user=%r)", mode, username)
                return response
            except RuntimeError as exc:
                msg = str(exc)
                is_auth_retryable = (
                    "API error 40:" in msg
                    or "API error 41:" in msg
                    or "auth HTTP error 401" in msg
                    or "auth HTTP error 403" in msg
                )
                if is_auth_retryable:
                    last_auth_exc = exc
                    continue
                raise

        tried_pairs: list[tuple[str, str]] = []
        for u in (self.username, self.username.lower()):
            for pw in (self.password, self.password.strip()):
                if pw and (u, pw) not in tried_pairs:
                    tried_pairs.append((u, pw))
        for u, pw in tried_pairs:
            data = self._try_navidrome_login(u, pw)
            if not isinstance(data, dict):
                continue
            resolved_user = str(data.get("username") or u).strip() or u
            if data.get("subsonicToken") and data.get("subsonicSalt"):
                try:
                    response = self._send_once(
                        endpoint, params, "navidrome_token",
                        resolved_user, str(data["subsonicToken"]), fixed_salt=str(data["subsonicSalt"]),
                    )
                    self._working_auth = ("navidrome_token", resolved_user, str(data["subsonicToken"]), str(data["subsonicSalt"]))
                    log.info("Subsonic authentication succeeded via Navidrome /auth/login token (user=%r)", resolved_user)
                    return response
                except RuntimeError as exc:
                    last_auth_exc = exc
            if data.get("token"):
                self._working_auth = ("navidrome_jwt", resolved_user, pw, str(data["token"]), str(data.get("id") or ""))
                log.info("Navidrome /auth/login JWT obtained; switching library call to Navidrome /api (user=%r)", resolved_user)
                return {"__navidrome_jwt__": True}

        self._ensure_navidrome_jwt_or_raise(last_auth_exc)
        return {"__navidrome_jwt__": True}

    @staticmethod
    def _as_list(value) -> list:
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    def get_genres(self) -> list[dict]:
        if not self._using_navidrome_jwt():
            response = self.request("getGenres")
            if not response.get("__navidrome_jwt__"):
                genres = response.get("genres", {}).get("genre", [])
                return sorted(self._as_list(genres), key=lambda item: str(item.get("value") or item.get("name") or "").casefold())
        items = self._as_list(self._navidrome_api_request("api/genre", params={"_start": 0, "_end": 1000, "_sort": "name", "_order": "ASC"}))
        normalized = [
            {
                "id": str(item.get("id") or ""),
                "value": str(item.get("name") or item.get("value") or ""),
                "name": str(item.get("name") or item.get("value") or ""),
                "songCount": item.get("songCount", item.get("totalSongs", "?")),
            }
            for item in items if isinstance(item, dict) and (item.get("name") or item.get("value"))
        ]
        return sorted(normalized, key=lambda item: str(item.get("value") or "").casefold())

    def get_songs_by_genre(self, genre: str) -> list[dict]:
        if not self._using_navidrome_jwt():
            output: list[dict] = []
            seen_ids: set[str] = set()
            offset = 0
            page_size = 200
            while offset < 50000:
                response = self.request("getSongsByGenre", {"genre": genre, "count": page_size, "offset": offset})
                if response.get("__navidrome_jwt__"):
                    break
                songs = self._as_list(response.get("songsByGenre", {}).get("song", []))
                if not songs:
                    return output
                new_count = 0
                for song in songs:
                    song_id = str(song.get("id") or "")
                    if song_id and song_id not in seen_ids:
                        seen_ids.add(song_id)
                        output.append(song)
                        new_count += 1
                offset += len(songs)
                if new_count == 0:
                    log.warning("Server repeated a getSongsByGenre page for %s; stopping safely", genre)
                    return output
            if not self._using_navidrome_jwt():
                return output
        genre_id = ""
        for g in self.get_genres():
            if str(g.get("value") or g.get("name") or "").casefold() == genre.casefold():
                genre_id = str(g.get("id") or "")
                break
        params = {"_start": 0, "_end": 500, "_sort": "title", "_order": "ASC"}
        if genre_id:
            params["genre_id"] = genre_id
        else:
            params["genre"] = genre
        return self._as_list(self._navidrome_api_request("api/song", params=params))

    def get_favorites(self) -> list[dict]:
        if not self._using_navidrome_jwt():
            response = self.request("getStarred2")
            if not response.get("__navidrome_jwt__"):
                return self._as_list(response.get("starred2", {}).get("song", []))
        return self._as_list(self._navidrome_api_request("api/song", params={"starred": "true", "_start": 0, "_end": 500}))

    def get_artists(self) -> list[dict]:
        if not self._using_navidrome_jwt():
            response = self.request("getArtists")
            if not response.get("__navidrome_jwt__"):
                indexes = self._as_list(response.get("artists", {}).get("index", []))
                artists: list[dict] = []
                for index in indexes:
                    artists.extend(self._as_list(index.get("artist", [])))
                return sorted(artists, key=lambda item: str(item.get("name", "")).casefold())
        items = self._as_list(self._navidrome_api_request("api/artist", params={"_start": 0, "_end": 5000, "_sort": "name", "_order": "ASC"}))
        return sorted([item for item in items if isinstance(item, dict)], key=lambda item: str(item.get("name", "")).casefold())

    def get_artist(self, artist_id: str) -> list[dict]:
        if not self._using_navidrome_jwt():
            response = self.request("getArtist", {"id": artist_id})
            if not response.get("__navidrome_jwt__"):
                return self._as_list(response.get("artist", {}).get("album", []))
        items = self._as_list(self._navidrome_api_request("api/album", params={"artist_id": artist_id, "_start": 0, "_end": 500}))
        return [
            {
                **item,
                "albumArtistName": item.get("albumArtistName") or item.get("albumArtist") or item.get("artist") or "",
            }
            for item in items if isinstance(item, dict)
        ]

    def get_album(self, album_id: str) -> list[dict]:
        if not self._using_navidrome_jwt():
            response = self.request("getAlbum", {"id": album_id})
            if not response.get("__navidrome_jwt__"):
                return self._as_list(response.get("album", {}).get("song", []))
        return self._as_list(self._navidrome_api_request("api/song", params={"album_id": album_id, "_start": 0, "_end": 500}))

    def get_song(self, song_id: str) -> dict:
        if not self._using_navidrome_jwt():
            response = self.request("getSong", {"id": song_id})
            if not response.get("__navidrome_jwt__"):
                song = response.get("song") or {}
                return song if isinstance(song, dict) else {}
        song = self._navidrome_api_request(f"api/song/{urllib.parse.quote(str(song_id))}")
        return song if isinstance(song, dict) else {}

    def get_recent_albums(self) -> list[dict]:
        if not self._using_navidrome_jwt():
            response = self.request("getAlbumList2", {"type": "recent", "size": 50, "offset": 0})
            if not response.get("__navidrome_jwt__"):
                return self._as_list(response.get("albumList2", {}).get("album", []))
        items = self._as_list(self._navidrome_api_request("api/album", params={"_start": 0, "_end": 50, "_sort": "recently_added", "_order": "DESC"}))
        return [
            {
                **item,
                "artist": item.get("artist") or item.get("albumArtist") or "",
                "artistName": item.get("artistName") or item.get("albumArtist") or item.get("artist") or "",
            }
            for item in items if isinstance(item, dict)
        ]

    def create_temporary_playlist(self, name: str, song_ids: list[str]) -> str:
        if not song_ids:
            raise RuntimeError("There are no tracks to play")
        if self._using_navidrome_jwt():
            created = self._navidrome_api_request("api/playlist", method="POST", json_body={"name": name, "public": False})
            playlist_id = str((created or {}).get("id") or "")
            if not playlist_id:
                raise RuntimeError("The server created the temporary playlist but did not return its ID")
            for start in range(0, len(song_ids), 100):
                self._navidrome_api_request(
                    f"api/playlist/{urllib.parse.quote(playlist_id)}/tracks",
                    method="POST",
                    json_body={"ids": song_ids[start:start + 100]},
                )
            return playlist_id
        batch_size = 50
        first_batch = song_ids[:batch_size]
        response = self.request("createPlaylist", {"name": name, "songId": first_batch})
        if response.get("__navidrome_jwt__"):
            return self.create_temporary_playlist(name, song_ids)
        playlist_data = response.get("playlist") or {}
        playlist_id = playlist_data.get("id")
        if not playlist_id:
            listed = self.request("getPlaylists").get("playlists", {}).get("playlist", [])
            for item in self._as_list(listed):
                if item.get("name") == name:
                    playlist_id = item.get("id")
                    break
        if not playlist_id:
            raise RuntimeError("The server created the temporary playlist but did not return its ID")
        for start in range(batch_size, len(song_ids), batch_size):
            self.request("updatePlaylist", {
                "playlistId": playlist_id,
                "songIdToAdd": song_ids[start:start + batch_size],
            })
        return str(playlist_id)

    def delete_playlist(self, playlist_id: str) -> None:
        if self._using_navidrome_jwt():
            self._navidrome_api_request(f"api/playlist/{urllib.parse.quote(str(playlist_id))}", method="DELETE")
            return
        self.request("deletePlaylist", {"id": playlist_id})


# -------------------------- Windows master volume --------------------------

_WINDOWS_VOLUME_LAST_ERROR = ""
_WINDOWS_VOLUME_DEVICE_NAME = ""


def _resolve_endpoint_volume_interface(device):
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume

    endpoint = getattr(device, "EndpointVolume", None)
    if endpoint is not None:
        return endpoint

    activate = getattr(device, "Activate", None)
    if callable(activate):
        interface = activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        try:
            return interface.QueryInterface(IAudioEndpointVolume)
        except Exception:
            return cast(interface, POINTER(IAudioEndpointVolume))

    imm_device = getattr(device, "_dev", None) or getattr(device, "device", None)
    if imm_device is not None and callable(getattr(imm_device, "Activate", None)):
        interface = imm_device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        try:
            return interface.QueryInterface(IAudioEndpointVolume)
        except Exception:
            return cast(interface, POINTER(IAudioEndpointVolume))

    raise RuntimeError("pycaw returned an audio device without EndpointVolume or Activate().")


def _windows_volume_endpoint_operation(operation: str, value: int | None = None):
    global _WINDOWS_VOLUME_LAST_ERROR, _WINDOWS_VOLUME_DEVICE_NAME
    if not IS_WINDOWS:
        _WINDOWS_VOLUME_LAST_ERROR = "Windows Core Audio is only available on Windows."
        return None

    comtypes_module = None
    com_initialized = False
    try:
        import comtypes as comtypes_module
        try:
            comtypes_module.CoInitialize()
            com_initialized = True
        except Exception as exc:
            hresult = getattr(exc, "hresult", None) or getattr(exc, "winerror", None)
            if hresult is None and getattr(exc, "args", None):
                hresult = exc.args[0] if isinstance(exc.args[0], int) else None
            if hresult is None or (int(hresult) & 0xFFFFFFFF) != 0x80010106:
                raise

        from pycaw.pycaw import AudioUtilities

        device = AudioUtilities.GetSpeakers()
        if device is None:
            raise RuntimeError("Windows has no default playback device. Select an output in Settings > System > Sound.")

        _WINDOWS_VOLUME_DEVICE_NAME = str(getattr(device, "FriendlyName", None) or "Default playback device")
        endpoint = _resolve_endpoint_volume_interface(device)

        if operation == "get":
            result = round(float(endpoint.GetMasterVolumeLevelScalar()) * 100)
            _WINDOWS_VOLUME_LAST_ERROR = ""
            return max(0, min(100, result))

        if operation == "set":
            if value is None:
                raise ValueError("A volume percentage is required for a set operation.")
            target = max(0, min(100, int(value))) / 100.0
            endpoint.SetMasterVolumeLevelScalar(target, None)
            _WINDOWS_VOLUME_LAST_ERROR = ""
            return True

        raise ValueError(f"Unknown Windows volume operation: {operation}")
    except Exception as exc:
        _WINDOWS_VOLUME_LAST_ERROR = f"{type(exc).__name__}: {exc}"
        log.exception("Windows master-volume %s failed", operation)
        return None
    finally:
        if com_initialized and comtypes_module is not None:
            try:
                comtypes_module.CoUninitialize()
            except Exception:
                log.debug("COM uninitialization failed", exc_info=True)


def get_windows_master_volume() -> int | None:
    result = _windows_volume_endpoint_operation("get")
    return result if isinstance(result, int) else None


def set_windows_master_volume(value: int) -> bool:
    return _windows_volume_endpoint_operation("set", value) is True


def get_windows_master_volume_error() -> str:
    return _WINDOWS_VOLUME_LAST_ERROR


def get_windows_master_volume_device() -> str:
    return _WINDOWS_VOLUME_DEVICE_NAME


# ----------------------- Native Windows Wi-Fi radio -----------------------

if IS_WINDOWS:
    class _WLAN_GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class _WLAN_INTERFACE_INFO(ctypes.Structure):
        _fields_ = [
            ("InterfaceGuid", _WLAN_GUID),
            ("strInterfaceDescription", wintypes.WCHAR * 256),
            ("isState", wintypes.DWORD),
        ]

    class _WLAN_INTERFACE_INFO_LIST(ctypes.Structure):
        _fields_ = [
            ("dwNumberOfItems", wintypes.DWORD),
            ("dwIndex", wintypes.DWORD),
            ("InterfaceInfo", _WLAN_INTERFACE_INFO * 1),
        ]

    class _WLAN_PHY_RADIO_STATE(ctypes.Structure):
        _fields_ = [
            ("dwPhyIndex", wintypes.DWORD),
            ("dot11SoftwareRadioState", wintypes.DWORD),
            ("dot11HardwareRadioState", wintypes.DWORD),
        ]

    class _WLAN_RADIO_STATE(ctypes.Structure):
        _fields_ = [
            ("dwNumberOfPhys", wintypes.DWORD),
            ("PhyRadioState", _WLAN_PHY_RADIO_STATE * 64),
        ]


def _get_windows_wifi_radios() -> list[tuple[str, _WLAN_GUID, list[tuple[int, int, int]]]]:
    """Return Wi-Fi interface radio states as (name, GUID, [(phy, sw, hw)])."""
    if not IS_WINDOWS:
        raise OSError("Native Wi-Fi control is available only on Windows.")

    wlan = ctypes.WinDLL("wlanapi.dll")
    wlan.WlanOpenHandle.argtypes = [wintypes.DWORD, ctypes.c_void_p,
                                    ctypes.POINTER(wintypes.DWORD),
                                    ctypes.POINTER(wintypes.HANDLE)]
    wlan.WlanOpenHandle.restype = wintypes.DWORD
    wlan.WlanEnumInterfaces.argtypes = [wintypes.HANDLE, ctypes.c_void_p,
                                        ctypes.POINTER(ctypes.c_void_p)]
    wlan.WlanEnumInterfaces.restype = wintypes.DWORD
    wlan.WlanQueryInterface.argtypes = [wintypes.HANDLE, ctypes.POINTER(_WLAN_GUID),
                                        wintypes.DWORD, ctypes.c_void_p,
                                        ctypes.POINTER(wintypes.DWORD),
                                        ctypes.POINTER(ctypes.c_void_p),
                                        ctypes.POINTER(wintypes.DWORD)]
    wlan.WlanQueryInterface.restype = wintypes.DWORD
    wlan.WlanSetInterface.argtypes = [wintypes.HANDLE, ctypes.POINTER(_WLAN_GUID),
                                      wintypes.DWORD, wintypes.DWORD,
                                      ctypes.c_void_p, ctypes.c_void_p]
    wlan.WlanSetInterface.restype = wintypes.DWORD
    wlan.WlanFreeMemory.argtypes = [ctypes.c_void_p]
    wlan.WlanFreeMemory.restype = None
    wlan.WlanCloseHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    wlan.WlanCloseHandle.restype = wintypes.DWORD

    handle = wintypes.HANDLE()
    negotiated = wintypes.DWORD()
    rc = wlan.WlanOpenHandle(2, None, ctypes.byref(negotiated), ctypes.byref(handle))
    if rc != 0:
        raise OSError(int(rc), f"WlanOpenHandle failed (Windows error {rc}).")

    interfaces_ptr = ctypes.c_void_p()
    results: list[tuple[str, _WLAN_GUID, list[tuple[int, int, int]]]] = []
    try:
        rc = wlan.WlanEnumInterfaces(handle, None, ctypes.byref(interfaces_ptr))
        if rc != 0:
            raise OSError(int(rc), f"WlanEnumInterfaces failed (Windows error {rc}).")
        if not interfaces_ptr.value:
            raise RuntimeError("Windows did not return any Wi-Fi interfaces.")

        header = ctypes.cast(interfaces_ptr, ctypes.POINTER(_WLAN_INTERFACE_INFO_LIST)).contents
        count = int(header.dwNumberOfItems)
        base = int(interfaces_ptr.value) + 2 * ctypes.sizeof(wintypes.DWORD)
        for index in range(count):
            address = base + index * ctypes.sizeof(_WLAN_INTERFACE_INFO)
            info = ctypes.cast(address, ctypes.POINTER(_WLAN_INTERFACE_INFO)).contents
            name = str(info.strInterfaceDescription or "Wi-Fi")
            guid = _WLAN_GUID.from_buffer_copy(bytes(info.InterfaceGuid))

            data_size = wintypes.DWORD()
            data_ptr = ctypes.c_void_p()
            opcode_type = wintypes.DWORD()
            rc = wlan.WlanQueryInterface(
                handle, ctypes.byref(guid), 4, None,
                ctypes.byref(data_size), ctypes.byref(data_ptr),
                ctypes.byref(opcode_type),
            )
            if rc != 0:
                raise OSError(int(rc), f"Cannot read Wi-Fi radio state for {name} (Windows error {rc}).")
            try:
                if not data_ptr.value:
                    continue
                state = ctypes.cast(data_ptr, ctypes.POINTER(_WLAN_RADIO_STATE)).contents
                phys: list[tuple[int, int, int]] = []
                for phy_index in range(min(int(state.dwNumberOfPhys), 64)):
                    p = state.PhyRadioState[phy_index]
                    phys.append((int(p.dwPhyIndex),
                                 int(p.dot11SoftwareRadioState),
                                 int(p.dot11HardwareRadioState)))
                if phys:
                    results.append((name, guid, phys))
            finally:
                if data_ptr.value:
                    wlan.WlanFreeMemory(data_ptr)

        if not results:
            raise RuntimeError("No controllable Wi-Fi radio was found. Check that the Wi-Fi adapter and WLAN service are enabled.")
        return results
    finally:
        if interfaces_ptr.value:
            wlan.WlanFreeMemory(interfaces_ptr)
        wlan.WlanCloseHandle(handle, None)


def _windows_wifi_radio_is_on() -> bool:
    radios = _get_windows_wifi_radios()
    return all(sw_state == 1 and hw_state != 2
               for _name, _guid, phys in radios
               for _phy, sw_state, hw_state in phys)


def _log_wifi_radio_state(context: str) -> None:
    """Read and log Wi-Fi state without ever changing the radio."""
    try:
        state = "ON" if _windows_wifi_radio_is_on() else "OFF"
        log.info("Wi-Fi diagnostic at %s: %s (read-only; no radio change requested)", context, state)
    except Exception:
        log.warning("Wi-Fi diagnostic unavailable at %s", context, exc_info=True)


def _toggle_windows_wifi_radio() -> bool:
    """Toggle Wi-Fi software radio and return the resulting ON/OFF state."""
    if not IS_WINDOWS:
        raise OSError("Wi-Fi radio control is available only on Windows.")
    radios = _get_windows_wifi_radios()
    currently_on = all(sw_state == 1 and hw_state != 2
                       for _name, _guid, phys in radios
                       for _phy, sw_state, hw_state in phys)
    turn_on = not currently_on

    wlan = ctypes.WinDLL("wlanapi.dll")
    wlan.WlanOpenHandle.argtypes = [wintypes.DWORD, ctypes.c_void_p,
                                    ctypes.POINTER(wintypes.DWORD),
                                    ctypes.POINTER(wintypes.HANDLE)]
    wlan.WlanOpenHandle.restype = wintypes.DWORD
    wlan.WlanSetInterface.argtypes = [wintypes.HANDLE, ctypes.POINTER(_WLAN_GUID),
                                      wintypes.DWORD, wintypes.DWORD,
                                      ctypes.c_void_p, ctypes.c_void_p]
    wlan.WlanSetInterface.restype = wintypes.DWORD
    wlan.WlanCloseHandle.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
    wlan.WlanCloseHandle.restype = wintypes.DWORD

    handle = wintypes.HANDLE()
    negotiated = wintypes.DWORD()
    rc = wlan.WlanOpenHandle(2, None, ctypes.byref(negotiated), ctypes.byref(handle))
    if rc != 0:
        raise OSError(int(rc), f"WlanOpenHandle failed (Windows error {rc}).")

    target_state = 1 if turn_on else 2
    try:
        for name, guid, phys in radios:
            for phy_index, _old_sw, hardware_state in phys:
                if turn_on and hardware_state == 2:
                    raise RuntimeError(f"{name} reports a hardware-disabled Wi-Fi radio; Windows cannot turn that on through software.")
                phy = _WLAN_PHY_RADIO_STATE(phy_index, target_state, hardware_state)
                rc = wlan.WlanSetInterface(
                    handle, ctypes.byref(guid), 4,
                    ctypes.sizeof(_WLAN_PHY_RADIO_STATE),
                    ctypes.byref(phy), None,
                )
                if rc != 0:
                    raise OSError(int(rc), f"Could not change Wi-Fi radio for {name} (Windows error {rc}).")
    finally:
        wlan.WlanCloseHandle(handle, None)

    return turn_on


def _get_startup_folder() -> Path:
    appdata = Path(os.environ.get("APPDATA", str(Path.home())))
    return appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _autostart_vbs_path() -> Path:
    return _get_startup_folder() / "JENNALZHub.vbs"


def _autostart_shortcut_path() -> Path:
    return _get_startup_folder() / "JENNALZHub.lnk"


def _autostart_is_enabled() -> bool:
    return _autostart_shortcut_path().is_file() or _autostart_vbs_path().is_file()


def _set_jennalz_autostart(enabled: bool) -> bool:
    """Remove late Startup-folder entries; early boot is managed by Winlogon Shell Mode."""
    if not IS_WINDOWS:
        return False
    try:
        removed = False
        for path in (_autostart_vbs_path(), _autostart_shortcut_path()):
            if path.exists():
                path.unlink(missing_ok=True)
                removed = True
        _save_winhub_config_value("autostart_enabled", False)
        if enabled:
            log.warning("Late shell:startup autostart is intentionally disabled; use the reversible Winlogon Shell Mode installer option")
            return False
        log.info("Late shell:startup entries cleaned (removed=%s)", removed)
        return True
    except Exception:
        log.exception("Could not clean JENNALZHub shell:startup entries")
        return False


def _build_bluetooth_winrt_script(action: str, desired_state: str | None = None) -> str:
    """Create a typed PowerShell WinRT script with device/service diagnostics.

    The generic TResult types are taken from the declared Radio API method
    signatures. Do not infer IAsyncOperation<T> from the runtime COM proxy:
    some WinRT projections expose no generic interfaces through GetInterfaces().
    """
    common = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Devices.Radios.Radio, Windows.System.Devices, ContentType=WindowsRuntime]
$radioType = [Windows.Devices.Radios.Radio]

# Cache TResult types from the public Windows API signatures. These remain
# explicit even when the returned WinRT object is a COM projection.
$accessMethod = $radioType.GetMethod('RequestAccessAsync', [type[]]@())
$radiosMethod = $radioType.GetMethod('GetRadiosAsync', [type[]]@())
$setStateMethod = $radioType.GetMethod('SetStateAsync', [type[]]@([Windows.Devices.Radios.RadioState]))
if ($null -eq $accessMethod -or $null -eq $radiosMethod -or $null -eq $setStateMethod) {
    throw 'Windows.Devices.Radios method metadata could not be resolved.'
}
$accessResultType = $accessMethod.ReturnType.GetGenericArguments()[0]
$radiosResultType = $radiosMethod.ReturnType.GetGenericArguments()[0]
$setStateResultType = $setStateMethod.ReturnType.GetGenericArguments()[0]
if ($null -eq $accessResultType -or $null -eq $radiosResultType -or $null -eq $setStateResultType) {
    throw 'Windows.Devices.Radios declared WinRT result types are unavailable.'
}

$asTaskGeneric = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    if ($_.Name -ne 'AsTask' -or -not $_.IsGenericMethodDefinition -or $_.GetGenericArguments().Count -ne 1) {
        return $false
    }
    $parameters = $_.GetParameters()
    if ($parameters.Count -ne 1 -or -not $parameters[0].ParameterType.IsGenericType) { return $false }
    try {
        return $parameters[0].ParameterType.GetGenericTypeDefinition().FullName -eq 'Windows.Foundation.IAsyncOperation`1'
    } catch { return $false }
} | Select-Object -First 1
if ($null -eq $asTaskGeneric) {
    throw 'Typed WindowsRuntimeSystemExtensions.AsTask<TResult>(IAsyncOperation<TResult>) was not found.'
}

function Wait-WinRtOperation {
    param(
        [AllowNull()][object]$Operation,
        [Parameter(Mandatory = $true)][type]$ResultType,
        [Parameter(Mandatory = $true)][string]$OperationName
    )
    if ($null -eq $Operation) {
        throw ($OperationName + ' returned a null Windows Runtime operation.')
    }
    if ($null -eq $ResultType) {
        throw ($OperationName + ' has no declared generic result type.')
    }
    try {
        $closedMethod = $asTaskGeneric.MakeGenericMethod([type[]]@($ResultType))
        $invokeArgs = [object[]]::new(1)
        $invokeArgs[0] = $Operation
        $task = $closedMethod.Invoke($null, $invokeArgs)
    } catch {
        throw ($OperationName + ' AsTask<TResult> conversion failed: ' + $_.Exception.GetBaseException().Message)
    }
    if ($null -eq $task) {
        throw ($OperationName + ' AsTask<TResult> returned a null Task.')
    }
    try {
        if (-not $task.Wait(12000)) { throw ($OperationName + ' timed out after 12 seconds.') }
        return $task.GetAwaiter().GetResult()
    } catch {
        throw ($OperationName + ' failed: ' + $_.Exception.GetBaseException().Message)
    }
}

function Get-BluetoothRadios {
    $operation = [Windows.Devices.Radios.Radio]::GetRadiosAsync()
    if ($null -eq $operation) { throw 'Radio.GetRadiosAsync() returned null.' }
    $allRadios = Wait-WinRtOperation -Operation $operation -ResultType $script:radiosResultType -OperationName 'Radio.GetRadiosAsync'
    if ($null -eq $allRadios) { throw 'Windows returned a null radio collection.' }
    $bluetooth = @($allRadios | Where-Object { [string]$_.Kind -eq 'Bluetooth' })
    if ($bluetooth.Count -eq 0) { throw 'No Bluetooth radio was reported by Windows.' }
    return ,$bluetooth
}

function Write-BluetoothFallbackDiagnostics {
    $serviceState = 'ABSENT'
    $serviceStartType = 'UNKNOWN'
    try {
        $service = Get-Service -Name 'bthserv' -ErrorAction Stop
        $serviceState = [string]$service.Status
        $serviceStartType = [string]$service.StartType
    } catch { }
    $devices = @()
    try {
        if (Get-Command Get-PnpDevice -ErrorAction SilentlyContinue) {
            $devices = @(Get-PnpDevice -Class Bluetooth -ErrorAction Stop)
        }
    } catch { }
    $healthy = @($devices | Where-Object { [string]$_.Status -eq 'OK' }).Count
    Write-Output ('BT_FALLBACK_SERVICE=' + $serviceState)
    Write-Output ('BT_FALLBACK_SERVICE_START=' + $serviceStartType)
    Write-Output ('BT_FALLBACK_DEVICES=' + $devices.Count)
    Write-Output ('BT_FALLBACK_DEVICES_OK=' + $healthy)
}
"""
    if action == 'status':
        tail = r"""
try {
    $radios = Get-BluetoothRadios
    $states = @($radios | ForEach-Object { [string]$_.State })
    if ($states.Count -eq 0) { throw 'Bluetooth radio state collection is empty.' }
    if (@($states | Where-Object { $_ -ne 'On' }).Count -eq 0) {
        Write-Output 'BT=ON'
    } elseif (@($states | Where-Object { $_ -ne 'Off' }).Count -eq 0) {
        Write-Output 'BT=OFF'
    } else {
        throw ('Mixed Bluetooth radio states: ' + ($states -join ','))
    }
} catch {
    $detail = $_.Exception.GetBaseException().Message -replace '[\r\n]+', ' '
    Write-BluetoothFallbackDiagnostics
    Write-Output 'BT=INDISPONIBLE'
    Write-Output ('BT_ERROR=' + $detail)
    exit 4
}
"""
        return common + tail
    if action != 'set' or desired_state not in ('ON', 'OFF'):
        raise ValueError(f'Unsupported Bluetooth WinRT action: {action!r}/{desired_state!r}')
    winrt_state = 'On' if desired_state == 'ON' else 'Off'
    tail = r"""
try {
    $accessOperation = [Windows.Devices.Radios.Radio]::RequestAccessAsync()
    if ($null -eq $accessOperation) { throw 'Radio.RequestAccessAsync() returned null.' }
    $access = Wait-WinRtOperation -Operation $accessOperation -ResultType $script:accessResultType -OperationName 'Radio.RequestAccessAsync'
    Write-Output ('BT_ACCESS=' + [string]$access)
    if ([string]$access -ne 'Allowed') {
        throw ('Windows radio control permission is ' + [string]$access + '.')
    }
    $radios = Get-BluetoothRadios
    $desired = [Windows.Devices.Radios.RadioState]::__DESIRED__
    foreach ($radio in $radios) {
        if ($null -eq $radio) { continue }
        if ([string]$radio.State -eq 'Disabled') {
            throw ('Bluetooth radio is Disabled by hardware or system policy: ' + [string]$radio.Name)
        }
        if ([string]$radio.State -ne '__DESIRED__') {
            $setOperation = $radio.SetStateAsync($desired)
            if ($null -eq $setOperation) { throw 'Radio.SetStateAsync() returned null.' }
            $setStatus = Wait-WinRtOperation -Operation $setOperation -ResultType $script:setStateResultType -OperationName 'Radio.SetStateAsync'
            if ([string]$setStatus -ne 'Allowed') {
                throw ('Windows denied Bluetooth state change: ' + [string]$setStatus)
            }
        }
    }
    $confirmed = $false
    for ($attempt = 0; $attempt -lt 16; $attempt++) {
        Start-Sleep -Milliseconds 500
        $current = Get-BluetoothRadios
        $states = @($current | ForEach-Object { [string]$_.State })
        if ($states.Count -gt 0 -and @($states | Where-Object { $_ -ne '__DESIRED__' }).Count -eq 0) {
            $confirmed = $true
            break
        }
    }
    if (-not $confirmed) { throw 'Windows did not confirm the requested Bluetooth state within 8 seconds.' }
    Write-Output 'OK=__OUTPUT__'
} catch {
    $detail = $_.Exception.GetBaseException().Message -replace '[\r\n]+', ' '
    Write-BluetoothFallbackDiagnostics
    Write-Output 'BT_SETTINGS_REQUIRED=1'
    Write-Output ('BT_ERROR=' + $detail)
    exit 4
}
"""
    return common + tail.replace('__DESIRED__', winrt_state).replace('__OUTPUT__', desired_state)


class WinHub:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        # Tk normally sends callback failures to a hidden stderr stream because
        # JENNALZHub runs with pythonw.exe. Persist them in win_hub.log instead.
        self.root.report_callback_exception = self._report_tk_callback_exception
        self.root.title("JENNALZHub")
        try:
            app_icon = _project_asset_path("assets", "brand", "JENNALZHub.ico")
            if app_icon is not None:
                self.root.iconbitmap(default=str(app_icon))
        except Exception:
            log.debug("Could not apply JENNALZHub window icon; keeping the Windows default", exc_info=True)
        self.root.configure(bg=BG, cursor="none")
        self.ui_scale, self.screen_width, self.screen_height, self.monitor_dpi = _calculate_ui_scale(self.root)
        try:
            # Anchor Tk's internal point-to-pixel factor cleanly at 96/72 so
            # _f(pt) and _s(px) scale together predictably on every Windows DPI.
            self.root.tk.call("tk", "scaling", 96.0 / 72.0)
        except Exception:
            log.debug("Could not set base Tk scaling", exc_info=True)
        self.language = str(_load_winhub_config().get("language", "fr") or "fr").lower()
        if self.language not in ("fr", "en"):
            self.language = "fr"
        self.language_hitbox: tuple[float, float, float, float] | None = None
        self.overlay_title_label: tk.Label | None = None
        self.overlay_close_label: tk.Label | None = None
        self.overlay_navigation_label: tk.Label | None = None
        self.overlay_language_button: tk.Button | None = None
        self.overlay_language_buttons: dict[str, tk.Button] = {}
        self.overlay_fixed_labels: list[tuple[tk.Widget, object]] = []
        self._modal_dialog_open = False
        self._tk_entry_focused = False
        hide_system_cursors()
        self.root.minsize(800, 520)
        self.root.protocol("WM_DELETE_WINDOW", self.exit_to_desktop)

        self.is_fullscreen = True
        self.launching_text: str | None = None
        self.launching_subtext: str = "Chargement en cours…"
        self._active_mode = "hub"
        self._desktop_hide_check_at = 0.0
        self._launch_started_at = 0.0
        self._launch_target_pids: set[int] = set()
        self._mode_keywords: list[str] = []
        self._mode_seen = False
        # Invalidates delayed focus callbacks when the user changes mode or
        # returns to the Hub. This prevents a late Kodi/Playnite activation.
        self._mode_focus_generation = 0
        self.overlay_win: tk.Toplevel | None = None
        self.overlay_items: list[dict] = []
        self.overlay_selected = 0
        self.overlay_status_label: tk.Label | None = None
        self.overlay_prev_fg: int | None = None
        self._overlay_focus_guard_after_id = None
        self._overlay_focus_generation = 0
        self.selected = 0
        self.cards: list[tuple[float, float, float, float]] = []
        self.last_wifi = "..."
        self.last_bt = "..."
        self._bt_manual_override_until = 0.0
        self.gfn_was_open = False
        self._dir_hold = 0
        self._dir_repeat_at = 0.0
        self._poll_after_id = None
        self._aurora_after_id = None
        self._clock_after_id = None
        self._mode_after_id = None
        self._closed = False
        self._exiting_to_desktop = False
        self._presentation_after_id = None
        self._last_presentation_mode: str | None = None
        self.brightness_percent = 100
        self._brightness_guard_stop = threading.Event()
        self._brightness_guard_wake = threading.Event()
        self._brightness_guard_thread: threading.Thread | None = None
        self._brightness_transition_thread: threading.Thread | None = None
        self._brightness_restore_lock = threading.Lock()
        self._brightness_wmi_available: bool | None = None
        self._brightness_wmi_retry_at = 0.0
        self.pad = DualSenseReader()

        app_config_dir = Path(__file__).resolve().parent
        self.feishin_legacy_config_path = app_config_dir / "winhub_feishin.json"
        self.feishin_config_path = app_config_dir / "jennalz_feishin.json"
        # Preserve existing alpha.1/alpha.2 user credentials while moving the
        # visible/config filename to the public JENNALZHub identity.
        if not self.feishin_config_path.exists() and self.feishin_legacy_config_path.is_file():
            try:
                # Prefer parsed JSON migration over a raw filename copy so the
                # canonical public config is always named jennalz_feishin.json.
                legacy_data = json.loads(self.feishin_legacy_config_path.read_text(encoding="utf-8-sig"))
                if not isinstance(legacy_data, dict):
                    raise ValueError("Legacy Feishin config must contain a JSON object")
                temp_migration = self.feishin_config_path.with_suffix(".json.migrate.tmp")
                temp_migration.write_text(json.dumps(legacy_data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
                os.replace(temp_migration, self.feishin_config_path)
                log.info("Migrated legacy Feishin config to canonical JENNALZ path: %s", self.feishin_config_path)
            except Exception:
                log.exception("Could not migrate legacy Feishin config; retaining legacy path as a read fallback")
                self.feishin_config_path = self.feishin_legacy_config_path
        self.feishin_config = self._load_feishin_config()
        self.feishin_process: subprocess.Popen | None = None
        self.feishin_started_by_winhub = False
        self.feishin_launching = False
        self.feishin_closing = False
        self.feishin_launch_error = ""
        self.feishin_open_window_after_start = False
        self.feishin_background_config_path: Path | None = None
        self.feishin_remote = FeishinRemoteClient(
            self.feishin_config.get("remote_url", "ws://127.0.0.1:4333"),
            self.feishin_config.get("remote_username", ""),
            self.feishin_config.get("remote_password", ""),
        )
        self.feishin_remote.start()
        self.subsonic = SubsonicClient(
            self.feishin_config.get("server_url", ""),
            self.feishin_config.get("server_username", ""),
            self.feishin_config.get("server_password", ""),
        )
        self.feishin_connected = False
        self.feishin_ready = False
        self.feishin_connection_error = "Connecting to Feishin Remote at 127.0.0.1:4333…"
        self.feishin_error = ""
        self.feishin_state: dict = {"song": None, "status": "stopped", "position": 0, "volume": None, "shuffle": False, "repeat": "none"}
        self.feishin_position_at = time.monotonic()
        self.feishin_pending_requests: dict[str, tuple[str, int]] = {}
        self.feishin_browser_tracks: list[dict] = []
        self.feishin_browser_albums: list[dict] = []
        self.feishin_temp_playlists: set[str] = set()
        self.overlay_page = "main"
        self.overlay_body: tk.Frame | None = None
        self.overlay_track_label: tk.Label | None = None
        self.overlay_track_details_label: tk.Label | None = None
        self.overlay_connection_label: tk.Label | None = None
        self.overlay_progress: tk.Canvas | None = None
        self.overlay_progress_fill = None
        self.overlay_volume_labels: dict[str, tk.Label] = {}
        self.overlay_main_volume_label: tk.Label | None = None
        self.overlay_brightness_label: tk.Label | None = None
        self._genre_lookup_track_id: str | None = None
        self._genre_lookup_cache: dict[str, list[str]] = {}
        self._win_volume_cache: int | None = None
        self._win_volume_cache_at = 0.0
        self.overlay_browser_canvas: tk.Canvas | None = None
        self.overlay_browser_full_items: list = []
        self.overlay_browser_action = None
        self.overlay_browser_filter = ""
        self._feishin_poll_after_id = None
        self.bluetooth_settings_active = False
        self.bluetooth_settings_hwnd: int | None = None
        self.bluetooth_settings_pid = 0
        self._bt_direct_wizard_pid = 0
        self._bluetooth_cycle_in_progress = False
        self._pending_mode_launch_index: int | None = None
        # La fenêtre « Ajouter un appareil » est suivie séparément de la page
        # Paramètres Bluetooth qui sert uniquement à ouvrir ce dialogue.
        self.bluetooth_add_dialog_hwnd: int | None = None
        self.bluetooth_settings_hidden = False
        self.bluetooth_settings_hide_method = ""
        self._bt_backstage_attempted = False
        self._bt_add_dialog_seen = False
        self._bt_process_name_cache: dict[int, str] = {}
        self._bt_focus_after_id = None
        self._bt_missing_checks = 0
        self._bt_add_trigger_in_progress = False
        self._bt_add_trigger_done = False
        self._bt_uia_invoke_succeeded = False
        self._bt_add_trigger_attempts = 0
        self._bt_flow_generation = 0
        self._bt_launch_pending = False
        self._keyboard_hook = None
        self._keyboard_hook_proc = None
        self._mouse_hook = None
        self._mouse_hook_proc = None
        self._input_firewall_active = False
        self._mouse_lock_active = True
        self._closing_focus_shield_active = False
        self._focus_shield_win: tk.Toplevel | None = None
        self._focus_shield_generation = 0
        self._global_o_key_down = False
        self._global_o_key_down_at = 0.0
        self._last_ps_toggle_at = 0.0
        self._ps_first_tap_at = 0.0
        self._ps_double_tap_window = 0.40
        self._last_o_toggle_at = 0.0
        self._bt_confirm_choice: int = 0  # 0 = OUI, 1 = NON
        self._pc_restore_generation = 0
        self._pc_restore_thread: threading.Thread | None = None
        # Worker threads never call Tk methods. They publish their result here;
        # the Tk main thread consumes it through _poll_pc_restore_result().
        self._pc_restore_results: queue.Queue = queue.Queue()
        self._pc_restore_poll_after_id = None
        self._pc_restore_started_at = 0.0
        # PC MODE is a hidden-but-running Hub state: the reader, global hotkey,
        # WinBar and Feishin connection remain alive while Explorer is visible.
        self._pc_mode_transitioning = False
        self._pc_mode_ready = False
        self.ds4windows_process: subprocess.Popen | None = None
        self.ds4windows_pid: int | None = None
        self.ds4windows_exe_path: str | None = None
        self.ds4windows_started_by_winhub = False
        self.ds4windows_managed_for_pc = False
        self.ds4windows_last_error = ""
        self.ds4windows_config_missing = False
        self._ds4windows_starting = False
        self._ds4windows_stopping = False
        self._ds4_user_disabled = False
        self._ds4_enforce_off_until = 0.0
        self._ds4_toggle_lock_until = 0.0
        self._ds4_off_watchdog_gen = 0
        self._ds4_paused_by_universal_osk = False
        self._ds4_paused_by_universal_osk_exe: str | None = None
        # A non-Tk worker hides every DS4Windows top-level window as soon as it
        # appears. This avoids waiting for the Tk timer (which caused a visible flash).
        self._ds4windows_visibility_stop = threading.Event()
        self._ds4windows_visibility_thread: threading.Thread | None = None
        self.ds4_picker_win: tk.Toplevel | None = None
        self.ds4_picker_list: tk.Listbox | None = None
        self.ds4_picker_path: Path | None = None
        self.ds4_picker_path_label: tk.Label | None = None
        self.ds4_picker_hint_label: tk.Label | None = None
        self.ds4_picker_items: list[dict] = []
        self.ds4_picker_selected = 0
        self.json_osk_win: tk.Toplevel | None = None
        self._json_osk_guard_after_id = None
        self._pending_universal_osk_target = 0
        self._pending_universal_osk_after_id = None
        self._pending_universal_osk_generation = 0
        self._feishin_config_mtime_ns: int | None = None
        self.json_osk_canvas: tk.Canvas | None = None
        self.json_osk_rows: list[list[str]] = []
        self.json_osk_row = 0
        self.json_osk_col = 0
        self.json_osk_shift = False
        self.json_osk_symbols = False
        self.json_osk_mode = "feishin"
        self.json_osk_target_hwnd: int | None = None
        self.json_osk_alpha_rows: list[list[str]] = []
        self.json_osk_symbol_rows: list[list[str]] = []
        self.feishin_notepad_pid = 0
        self.feishin_notepad_path: Path | None = None
        self.feishin_editor_draft_path: Path | None = None
        self.feishin_editor_return_context: dict = {}
        self.json_osk_status = ""
        self._autostart_prompt_scheduled = False
        self._app_detection_thread: threading.Thread | None = None
        self.brand_logo_photo = None
        self.kodi_error_win: tk.Toplevel | None = None

        self.music_path = Path(__file__).resolve().with_name("WIN_HUB_THEME.ogg")
        self.music_available = False
        self.music_muted = False
        self.music_paused_for_mode = False
        self.music_volume = 0.30
        self._start_background_music()
        self.ui_sounds: dict[str, object] = {}
        self._start_ui_sounds()

        self.canvas = tk.Canvas(root, bg=BG, highlightthickness=0, takefocus=True)
        self.canvas.pack(fill="both", expand=True)
        self._load_jennalz_brand_logo()

        self.aurora_bg: AuroraBackground | None = None
        try:
            self.aurora_bg = AuroraBackground(root)
            log.info("Aurora background loaded from %s", self.aurora_bg.source_path)
        except Exception:
            log.exception("Aurora background unavailable; using the standard JENNALZHub background")

        self.canvas.bind("<Configure>", self.draw)

        self.bind_keys()
        self._install_global_o_hotkey()
        self._mode_after_id = self.root.after(50, self.apply_fullscreen)
        self._poll_after_id = self.root.after(100, self.poll_controller)
        self._clock_after_id = self.root.after(1000, self._update_clock)
        self.draw()
        try:
            self.canvas.focus_set()
        except tk.TclError:
            pass
        if self.aurora_bg is not None:
            self._aurora_after_id = self.root.after(1, self._animate_aurora)
        self._feishin_poll_after_id = self.root.after(150, self._poll_feishin_events)
        self._brightness_guard_thread = threading.Thread(
            target=self._brightness_guard_loop, name="WinHub-Brightness-Guard", daemon=True,
        )
        self._brightness_guard_thread.start()
        self._presentation_after_id = self.root.after(50, self._sync_mode_presentation)
        self._app_detection_thread = threading.Thread(
            target=self._autodetect_optional_apps, name="JENNALZ-AppDiscovery", daemon=True,
        )
        self._app_detection_thread.start()
        # Clean old shell:startup entries, but never create a late desktop launch.
        self.root.after(1800, self._ensure_autostart_first_run)
        log.info("JENNALZHub initialized (mode=%s, log=%s)", self._active_mode, _get_log_path())

    def _s(self, px: float, minimum: int = 1) -> int:
        scale = float(getattr(self, "ui_scale", 1.0) or 1.0)
        return max(minimum, int(round(px * scale)))

    def _f(self, pt: float, minimum: int = 8) -> int:
        scale = float(getattr(self, "ui_scale", 1.0) or 1.0)
        return max(minimum, int(round(pt * scale)))

    def _refresh_ui_scale(self, widget: tk.Misc | None = None) -> float:
        target = widget
        if target is None:
            if self._overlay_exists() and self.overlay_win is not None:
                target = self.overlay_win
            else:
                target = self.root
        scale, mon_w, mon_h, dpi = _calculate_ui_scale(target)
        self.ui_scale = scale
        self.screen_width = mon_w
        self.screen_height = mon_h
        self.monitor_dpi = dpi
        return scale

    def _own_window_hwnds(self) -> set[int]:
        hwnds: set[int] = set()
        for win in (
            getattr(self, "root", None),
            getattr(self, "overlay_win", None),
            getattr(self, "json_osk_win", None),
            getattr(self, "ds4_picker_win", None),
            getattr(self, "kodi_error_win", None),
            getattr(self, "_focus_shield_win", None),
        ):
            if win is None:
                continue
            try:
                if win.winfo_exists():
                    wid = int(win.winfo_id())
                    hwnds.add(wid)
                    top = top_level_hwnd(wid)
                    if top:
                        hwnds.add(int(top))
            except Exception:
                pass
        return hwnds

    def _kodi_error_is_open(self) -> bool:
        try:
            return self.kodi_error_win is not None and bool(self.kodi_error_win.winfo_exists())
        except tk.TclError:
            return False

    def _show_messagebox(self, kind: str, title: str, message: str, *, parent=None):
        """Show a native dialog without the JENNALZBar focus guard stealing focus."""
        fn = getattr(messagebox, f"show{kind}", messagebox.showinfo)
        self._modal_dialog_open = True
        had_overlay = self._overlay_exists() and self.overlay_win is not None
        try:
            if had_overlay:
                try:
                    self.overlay_win.attributes("-topmost", False)
                except tk.TclError:
                    pass
            return fn(title, message, parent=parent or (self.overlay_win if had_overlay else self.root))
        finally:
            self._modal_dialog_open = False
            if (
                not self._closed and not self._exiting_to_desktop
                and self._overlay_exists() and self.overlay_win is not None
                and not self._ds4_picker_is_open() and not self._json_osk_is_open()
            ):
                try:
                    self._raise_overlay(self.overlay_win, activate=True)
                except Exception:
                    pass

    def _register_overlay_label(self, widget: tk.Widget, text_provider) -> tk.Widget:
        self.overlay_fixed_labels.append((widget, text_provider))
        return widget

    def _t(self, value: str) -> str:
        """Translate canonical French UI strings for the selected interface language."""
        if getattr(self, "language", "fr") == "en":
            return EN_TRANSLATIONS.get(value, value)
        return value

    def _toggle_language(self) -> None:
        """Compatibility toggle used by the home-screen language hitbox."""
        self._set_language("en" if getattr(self, "language", "fr") == "fr" else "fr")

    def _refresh_overlay_language_in_place(self) -> None:
        """Update only visible text on JENNALZBar without destroying, moving, or resizing widgets."""
        if not self._overlay_exists():
            return
        if self.overlay_title_label is not None and self.overlay_title_label.winfo_exists():
            self.overlay_title_label.configure(text=self._t("JENNALZBar"))
        if self.overlay_close_label is not None and self.overlay_close_label.winfo_exists():
            hint = "PS / O : FERMER"
            self.overlay_close_label.configure(text=self._t(hint))
        if self.overlay_navigation_label is not None and self.overlay_navigation_label.winfo_exists():
            hint = "← / → : DÉPLACER   •   ✕ : VALIDER"
            self.overlay_navigation_label.configure(text=self._t(hint))
        self._refresh_overlay_language_controls()
        for widget, provider in list(self.overlay_fixed_labels):
            try:
                if widget.winfo_exists():
                    new_text = provider() if callable(provider) else self._t(str(provider))
                    widget.configure(text=new_text)
            except tk.TclError:
                pass
        for item in self.overlay_items:
            sub_fn = item.get("sub_fn")
            if callable(sub_fn):
                try:
                    item["sub"] = str(sub_fn())
                except Exception:
                    pass
        try:
            if self.overlay_brightness_label is not None and self.overlay_brightness_label.winfo_exists():
                locked = not self._is_pc_mode_desktop()
                self.overlay_brightness_label.configure(
                    text=self._t("100% FIXE") if locked else f"{self._t('LUM :')} {self.brightness_percent}%"
                )
        except tk.TclError:
            pass
        self._highlight_overlay_btn()
        self._refresh_feishin_overlay()

    def _set_language(self, language: str) -> None:
        """Select French or English explicitly without moving or resizing any controls."""
        language = str(language).lower().strip()
        if language not in ("fr", "en"):
            return
        if language == getattr(self, "language", "fr"):
            self._refresh_overlay_language_controls()
            return
        self.language = language
        _save_winhub_config_value("language", self.language)
        log.info("Interface language explicitly selected: %s", self.language)
        try:
            self.draw()
        except Exception:
            log.debug("Could not redraw Hub after language switch", exc_info=True)
        if self._overlay_exists():
            self._refresh_overlay_language_in_place()

    def _refresh_overlay_language_controls(self) -> None:
        """Keep the explicit EN and FR header buttons visually synchronized."""
        buttons = getattr(self, "overlay_language_buttons", {}) or {}
        for code, button in buttons.items():
            try:
                if button.winfo_exists():
                    selected = code == getattr(self, "language", "fr")
                    button.configure(
                        bg="#365B8D" if selected else "#1E3352",
                        activebackground="#456FA5" if selected else "#2D4C7A",
                        fg="#FFFFFF" if selected else TEXT,
                        relief="flat",
                    )
            except tk.TclError:
                pass
        self.overlay_language_button = buttons.get(getattr(self, "language", "fr"))

    def _report_tk_callback_exception(self, exc, value, tb) -> None:
        log.error(
            "Unhandled Tk callback exception (JENNALZHub remains supervised): %s",
            value,
            exc_info=(exc, value, tb),
        )

    def _schedule_mode_timer(self, delay_ms: int, callback) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        try:
            if self._mode_after_id is not None:
                self.root.after_cancel(self._mode_after_id)
        except tk.TclError:
            pass
        try:
            self._mode_after_id = self.root.after(delay_ms, callback)
        except tk.TclError:
            self._mode_after_id = None

    def _load_jennalz_brand_logo(self) -> None:
        path = _project_asset_path("assets", "brand", "JENNALZHub_logo.png")
        if not path or Image is None or ImageTk is None:
            log.warning("JENNALZHub brand logo asset unavailable; using text fallback")
            self.brand_logo_photo = None
            return
        try:
            with Image.open(path) as image:
                image = image.convert("RGBA")
                scale = getattr(self, "ui_scale", 1.0)
                image.thumbnail((max(36, int(62 * scale)), max(36, int(62 * scale))), Image.Resampling.LANCZOS)
                self.brand_logo_photo = ImageTk.PhotoImage(image)
            log.info("JENNALZHub logo loaded: %s", path)
        except Exception:
            self.brand_logo_photo = None
            log.exception("Could not load JENNALZHub logo asset")

    def _autodetect_optional_apps(self) -> None:
        """Discover Kodi and Playnite on first launch; DS4Windows remains manual."""
        try:
            config = _load_winhub_config()
            kodi_value = str(config.get("kodi_exe", "") or "").strip()
            if not kodi_value or not Path(os.path.expandvars(kodi_value.strip('"'))).is_file():
                kodi = _find_kodi_exe_deep()
                if kodi:
                    _save_winhub_config_value("kodi_exe", kodi)
                    log.info("First-launch Kodi auto-detection saved: %s", kodi)
            playnite_value = str(config.get("playnite_exe", "") or "").strip()
            if not playnite_value or not Path(os.path.expandvars(playnite_value.strip('"'))).is_file():
                playnite = _find_playnite_exe_deep()
                if playnite:
                    _save_winhub_config_value("playnite_exe", playnite)
                    log.info("First-launch Playnite auto-detection saved: %s", playnite)
            log.info("App discovery finished. DS4Windows path remains user-selected only.")
        except Exception:
            log.exception("First-launch Kodi/Playnite auto-detection failed")

    def _ensure_autostart_first_run(self) -> None:
        """Remove obsolete late-start entries; Winlogon Shell Mode handles early boot."""
        if self._closed or self._exiting_to_desktop or not getattr(sys, "frozen", False):
            return
        self._autostart_prompt_scheduled = True
        # Repair stale paths from older VBS/portable installations on every
        # packaged launch. The target is resolved from the current EXE folder.
        try:
            for stale in (_autostart_vbs_path(), _autostart_shortcut_path(),
                          _get_startup_folder() / "JENNALZ HUB.vbs",
                          _get_startup_folder() / "JENNALZ HUB.lnk"):
                stale.unlink(missing_ok=True)
        except OSError:
            log.warning("Could not remove legacy JENNALZHub startup entry", exc_info=True)
        # Remove stale late-start shortcuts from earlier releases. The installer
        # offers Winlogon Shell Mode for pre-desktop launch instead.
        _set_jennalz_autostart(False)
        log.info("Late shell:startup launch disabled; use the reversible Winlogon Shell Mode option for early boot")

    def _manage_autostart(self) -> None:
        """Explain that pre-desktop launch is controlled by the reversible installer shell option."""
        try:
            self._show_messagebox(
                "info",
                "JENNALZHub — Démarrage",
                self._t("Le démarrage avant le bureau est géré par Shell Mode dans l'installateur. Pour revenir au bureau Windows, utilise le raccourci Restore Windows Explorer."),
                parent=self.root,
            )
        except Exception:
            log.exception("Could not show Shell Mode startup guidance")


    def bind_keys(self) -> None:
        """Bind keyboard controls even when a child Tk widget owns focus."""
        def hub_only(callback):
            def dispatch(event=None):
                if self._active_mode != "hub" or self._pc_mode_transitioning:
                    return None
                return callback(event)
            return dispatch

        self.root.bind("<Escape>", hub_only(self._on_escape))
        self.root.bind("<Alt-F4>", hub_only(self._on_escape))
        self.root.bind("<F11>", hub_only(lambda _e: self.toggle_fullscreen()))
        self.root.bind("<b>", hub_only(lambda _e: self.open_bluetooth_settings()))
        self.root.bind("<B>", hub_only(lambda _e: self.open_bluetooth_settings()))
        def hub_o_key(event=None):
            widget = getattr(event, "widget", None)
            if isinstance(widget, (tk.Entry, tk.Text)):
                return None
            if self._active_mode != "hub" or self._pc_mode_transitioning:
                return None
            self._on_global_o_hotkey()
            return "break"

        self.root.bind("<o>", hub_o_key)
        self.root.bind("<O>", hub_o_key)
        self.root.bind("<p>", hub_only(lambda _e: self.bring_playnite_to_front()))
        self.root.bind("<P>", hub_only(lambda _e: self.bring_playnite_to_front()))
        self.root.bind("<a>", hub_only(lambda _e: self._manage_autostart()))
        self.root.bind("<A>", hub_only(lambda _e: self._manage_autostart()))
        self.root.bind("<l>", hub_only(lambda _e: self._toggle_language()))
        self.root.bind("<L>", hub_only(lambda _e: self._toggle_language()))
        self.root.bind("<Left>", hub_only(lambda _e: self._on_move(-1)))
        self.root.bind("<Right>", hub_only(lambda _e: self._on_move(1)))
        self.root.bind("<Up>", hub_only(lambda _e: self._on_move(-1)))
        self.root.bind("<Down>", hub_only(lambda _e: self._on_move(1)))
        self.root.bind("<Return>", self._dispatch_home_enter)
        self.root.bind("<KP_Enter>", self._dispatch_home_enter)
        self.root.bind("1", hub_only(lambda _e: self._on_quick(0)))
        self.root.bind("2", hub_only(lambda _e: self._on_quick(1)))
        self.root.bind("3", hub_only(lambda _e: self._on_quick(2)))
        try:
            self.canvas.bind("<Return>", self._dispatch_home_enter)
            self.canvas.bind("<KP_Enter>", self._dispatch_home_enter)
            self.canvas.bind("<space>", hub_only(self._on_enter))
            self.canvas.bind("<KeyPress>", lambda _e: self.canvas.focus_set())
        except Exception:
            log.debug("Could not bind Enter/keypad Enter on the home canvas", exc_info=True)
        # bind_all catches Return even if focus is temporarily on a non-editable
        # child widget. The dispatcher explicitly ignores PC mode, overlays,
        # the Feishin editor and native Bluetooth/system dialogs.
        try:
            self.root.bind_all("<Return>", self._dispatch_home_enter, add="+")
            self.root.bind_all("<KP_Enter>", self._dispatch_home_enter, add="+")
            self.root.bind_all("<FocusIn>", lambda e: setattr(self, "_tk_entry_focused", isinstance(getattr(e, "widget", None), (tk.Entry, tk.Text))), add="+")
            self.root.bind_all("<FocusOut>", lambda _e: setattr(self, "_tk_entry_focused", False), add="+")
        except Exception:
            log.exception("Could not install application-wide Return/KP_Enter bindings")

    def _dispatch_home_enter(self, event=None):
        """Make Return/KP_Enter perform exactly the same home-card action as Cross."""
        if self._closed or self._active_mode != "hub" or self._pc_mode_transitioning or self.launching_text:
            return None
        if self._overlay_exists() or self._json_osk_is_open() or self._ds4_picker_is_open():
            return None
        if self.bluetooth_settings_active or self._external_system_dialog_foreground():
            return None
        try:
            self.canvas.focus_set()
        except tk.TclError:
            pass
        log.info("Keyboard Return/KP_Enter validated selected home card (index=%s)", self.selected)
        self._on_enter()
        return "break"

    def _start_background_music(self) -> None:
        if pygame is None:
            return
        if not self.music_path.is_file():
            log.warning("Background music file not found: %s", self.music_path)
            return
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=48000, size=-16, channels=2, buffer=1024)
            pygame.mixer.music.load(str(self.music_path))
            pygame.mixer.music.set_volume(self.music_volume)
            pygame.mixer.music.play(loops=-1, fade_ms=1400)
            self.music_available = True
            log.info("JENNALZHub background music started: %s", self.music_path.name)
        except Exception:
            self.music_available = False
            log.exception("Could not start JENNALZHub background music")

    def _start_ui_sounds(self) -> None:
        if pygame is None:
            return
        files = {
            "click": ("WIN_HUB_CLICK.wav", 0.62),
            "swipe": ("WIN_HUB_SWIPE.wav", 0.58),
        }
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=48000, size=-16, channels=2, buffer=512)
            pygame.mixer.set_num_channels(max(16, pygame.mixer.get_num_channels()))
            folder = Path(__file__).resolve().parent
            for name, (filename, volume) in files.items():
                asset = folder / filename
                if not asset.is_file():
                    log.warning("JENNALZHub %s sound not found: %s", name, asset)
                    continue
                sound = pygame.mixer.Sound(str(asset))
                sound.set_volume(volume)
                self.ui_sounds[name] = sound
            log.info("JENNALZHub UI sounds loaded: %s", ", ".join(self.ui_sounds) or "none")
        except Exception:
            self.ui_sounds.clear()
            log.exception("Could not load JENNALZHub UI sounds")

    def _play_ui_sound(self, name: str) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        sound = self.ui_sounds.get(name)
        if sound is None:
            return
        try:
            sound.play()
        except Exception:
            log.exception("Could not play JENNALZHub %s sound", name)

    def toggle_background_music(self) -> str:
        if not self.music_available or self._closed or self._exiting_to_desktop:
            return "break"
        try:
            self.music_muted = not self.music_muted
            pygame.mixer.music.set_volume(0.0 if self.music_muted else self.music_volume)
            log.info("JENNALZHub music %s", "muted" if self.music_muted else "unmuted")
        except Exception:
            log.exception("Could not toggle JENNALZHub background music")
        return "break"

    def _pause_background_music(self) -> None:
        if not self.music_available or self.music_paused_for_mode or self._closed or self._exiting_to_desktop:
            return
        try:
            pygame.mixer.music.pause()
            self.music_paused_for_mode = True
        except Exception:
            log.exception("Could not pause JENNALZHub background music")

    def _resume_background_music(self) -> None:
        if not self.music_available or not self.music_paused_for_mode or self._closed or self._exiting_to_desktop:
            return
        try:
            pygame.mixer.music.unpause()
            self.music_paused_for_mode = False
        except Exception:
            log.exception("Could not resume JENNALZHub background music")

    def _stop_background_music(self) -> None:
        if not self.music_available:
            return
        try:
            pygame.mixer.music.stop()
        except Exception:
            log.exception("Could not stop JENNALZHub background music")
        self.music_available = False

    def _animate_aurora(self) -> None:
        if self._closed or self._exiting_to_desktop or self.aurora_bg is None:
            return
        try:
            if not self.root.winfo_exists():
                return
            if self.root.state() == "withdrawn":
                self.aurora_bg.render_enabled.clear()
                self._aurora_after_id = self.root.after(150, self._animate_aurora)
                return
            self.aurora_bg.render_enabled.set()
            width = max(1, self.canvas.winfo_width())
            height = max(1, self.canvas.winfo_height())
            photo = self.aurora_bg.update(width, height)
            if photo is not None:
                self.canvas.itemconfigure("aurora_background", image=photo)
        except tk.TclError:
            return
        except Exception:
            log.exception("Aurora display update failed")

        if not self._closed and not self._exiting_to_desktop:
            try:
                self._aurora_after_id = self.root.after(33, self._animate_aurora)
            except tk.TclError:
                pass

    def _on_escape(self, _event=None):
        if self._overlay_exists():
            if self.overlay_page == "shutdown-confirm":
                self._show_overlay_main()
                return "break"
            if self.overlay_page == "bt-confirm":
                self._bt_confirm_no()
                return "break"
            self.toggle_console_overlay()
            return "break"
        return "break"

    def _on_move(self, delta: int):
        if self._overlay_exists():
            self.move_overlay(delta)
        elif not self.launching_text:
            self.move(delta)
        return "break"

    def _on_enter(self):
        """Same action as DualSense Cross on the current Hub/Quick Bar selection."""
        if self._overlay_exists():
            self.activate_overlay()
        elif not self.launching_text and self._active_mode == "hub":
            self.activate()
        return "break"

    def _on_quick(self, idx: int):
        if not self.launching_text:
            self.launch_mode(idx)
        return "break"

    def _playnite_is_foreground(self) -> bool:
        title = get_window_title(top_level_hwnd(get_foreground_window())).casefold()
        return "playnite" in title

    def _mode_app_is_foreground(self) -> bool:
        """True when Kodi/Playnite owns focus and must receive native pad input.

        JENNALZHub deliberately does not synthesize arrows/Enter for these apps:
        both applications already consume the DualSense directly. Sending extra
        keyboard events here caused double navigation and unpredictable focus.
        """
        if self._active_mode not in ("tv", "console"):
            return False
        foreground = top_level_hwnd(get_foreground_window())
        if not foreground:
            return False

        try:
            foreground_pid = get_window_pid(foreground)
            if foreground_pid and foreground_pid in self._launch_target_pids:
                return True

            title = get_window_title(foreground).casefold()
            if self._active_mode == "tv" and any(token in title for token in ("kodi", "xbmc")):
                return True
            if self._active_mode == "console" and "playnite" in title:
                return True

            # Some Store/Fullscreen launchers create a new top-level process or
            # change their title after launch. Compare the current foreground
            # window against the app window discovered for this active mode.
            keywords = self._mode_keywords or (["kodi", "xbmc"] if self._active_mode == "tv" else ["playnite"])
            target = find_window_by_pids_or_keywords(self._launch_target_pids, keywords)
            if not target and self._active_mode == "console":
                target = find_app_window(["playnite"])
            return bool(target and top_level_hwnd(target) == foreground)
        except Exception:
            log.debug("Could not determine whether the mode application owns focus", exc_info=True)
            return False

    def _hub_is_foreground(self) -> bool:
        try:
            if not self.root.winfo_exists():
                return False
            root_hwnd = top_level_hwnd(int(self.root.winfo_id()))
            fg_root = top_level_hwnd(get_foreground_window())
            return bool(root_hwnd and fg_root == root_hwnd)
        except tk.TclError:
            return False

    def _hub_should_accept_input(self) -> bool:
        if self._active_mode != "hub":
            return False
        if (
            self.launching_text
            or self.bluetooth_settings_active
            or self._kodi_error_is_open()
            or getattr(self, "_modal_dialog_open", False)
            or getattr(self, "_pc_mode_transitioning", False)
            or self._external_system_dialog_foreground()
        ):
            return False
        try:
            return bool(self.root.winfo_exists() and self.root.winfo_viewable())
        except tk.TclError:
            return False

    def _sync_input_firewall_state(self) -> bool:
        active = bool(
            self._overlay_exists()
            or self._json_osk_is_open()
            or self._ds4_picker_is_open()
            or self._kodi_error_is_open()
            or getattr(self, "_closing_focus_shield_active", False)
        )
        self._input_firewall_active = active
        self._mouse_lock_active = bool(
            not getattr(self, "_closed", False)
            and not getattr(self, "_exiting_to_desktop", False)
            and not getattr(self, "bluetooth_settings_active", False)
            and (
                getattr(self, "_active_mode", "hub") in ("hub", "tv", "console")
                or bool(getattr(self, "_pc_mode_transitioning", False))
                or active
            )
        )
        return active

    def _cancel_focus_shield(self) -> None:
        self._focus_shield_generation = int(getattr(self, "_focus_shield_generation", 0)) + 1
        self._closing_focus_shield_active = False
        shield = getattr(self, "_focus_shield_win", None)
        self._focus_shield_win = None
        if shield is not None:
            try:
                if shield.winfo_exists():
                    shield.destroy()
            except tk.TclError:
                pass
        self._sync_input_firewall_state()

    def _engage_closing_focus_shield(self) -> int:
        """Create an invisible off-screen focus shield so background apps never get focus mid-press."""
        self._cancel_focus_shield()
        self._focus_shield_generation = int(getattr(self, "_focus_shield_generation", 0)) + 1
        generation = self._focus_shield_generation
        self._closing_focus_shield_active = True
        self._sync_input_firewall_state()
        try:
            shield = tk.Toplevel(self.root)
            self._focus_shield_win = shield
            shield.overrideredirect(True)
            try:
                shield.attributes("-alpha", 0.0)
            except tk.TclError:
                pass
            shield.attributes("-topmost", True)
            shield.geometry("1x1+-32000+-32000")
            shield.update_idletasks()
            if IS_WINDOWS:
                hwnd = top_level_hwnd(int(shield.winfo_id())) or int(shield.winfo_id())
                if hwnd:
                    user32.SetForegroundWindow(wintypes.HWND(hwnd))
                    user32.SetFocus(wintypes.HWND(hwnd))
            shield.focus_force()
        except Exception:
            self._focus_shield_win = None
            log.debug("Could not activate invisible closing focus shield", exc_info=True)
        return generation

    @staticmethod
    def _closing_keys_pressed() -> bool:
        if not IS_WINDOWS:
            return False
        try:
            for vk in (VK_RETURN, VK_SPACE, VK_ESCAPE, VK_O, VK_LBUTTON):
                if user32.GetAsyncKeyState(vk) & 0x8000:
                    return True
        except Exception:
            pass
        return False

    def _restore_target_after_input_release(
        self,
        target_hwnd: int | None,
        *,
        use_focus_input: bool = False,
        fallback_callback=None,
        after_callback=None,
        shield_gen: int | None = None,
        min_hold_sec: float = 0.16,
        max_wait_sec: float = 0.72,
    ) -> None:
        """Keep the focus shield active until buttons/keys are released, then restore target focus cleanly."""
        if shield_gen is None:
            shield_gen = self._engage_closing_focus_shield()
        started_at = time.monotonic()

        def step() -> None:
            if self._closed or self._exiting_to_desktop:
                self._cancel_focus_shield()
                return
            if shield_gen != self._focus_shield_generation:
                return
            elapsed = time.monotonic() - started_at
            pad_neutral = self.pad.are_inputs_neutral()
            keys_down = self._closing_keys_pressed()
            if (elapsed >= min_hold_sec and pad_neutral and not keys_down) or elapsed >= max_wait_sec:
                self.pad.sync_neutral_baseline()
                self._dir_hold = 0
                self._dir_repeat_at = 0.0
                if target_hwnd and _hwnd_is_valid(target_hwnd):
                    resolved = int(top_level_hwnd(target_hwnd) or target_hwnd)
                    if use_focus_input:
                        focus_hwnd_for_input(resolved)
                    else:
                        bring_hwnd_to_front(resolved)
                elif callable(fallback_callback):
                    try:
                        fallback_callback()
                    except Exception:
                        log.debug("Focus-shield fallback callback failed", exc_info=True)
                self._cancel_focus_shield()
                if callable(after_callback):
                    try:
                        after_callback()
                    except Exception:
                        log.debug("Focus-shield after_callback failed", exc_info=True)
                return
            try:
                self.root.after(25, step)
            except tk.TclError:
                self._cancel_focus_shield()

        try:
            self.root.after(25, step)
        except tk.TclError:
            self._cancel_focus_shield()
            if callable(after_callback):
                try:
                    after_callback()
                except Exception:
                    log.debug("Focus-shield after_callback failed", exc_info=True)

    def _install_global_o_hotkey(self) -> None:
        """Rend O accessible et isole les injections externes quand JENNALZBar / OSK est ouvert."""
        if not IS_WINDOWS:
            return
        if HOOKPROC is None or KBDLLHOOKSTRUCT is None:
            return

        if not self._keyboard_hook:
            def hook_callback(code, w_param, l_param):
                try:
                    if code == HC_ACTION:
                        event = ctypes.cast(
                            l_param, ctypes.POINTER(KBDLLHOOKSTRUCT),
                        ).contents
                        injected = bool(event.flags & LLKHF_INJECTED)
                        from_jennalz_osk = bool(injected and int(event.dwExtraInfo) == JENNALZ_OSK_EXTRA_INFO)
                        firewall_on = bool(
                            getattr(self, "_input_firewall_active", False)
                            or getattr(self, "_closing_focus_shield_active", False)
                        )
                        if firewall_on and injected and not from_jennalz_osk:
                            # Block synthetic keyboard injections (e.g. DS4Windows / Steam Desktop)
                            # while JENNALZBar, Controller OSK, or the closing shield is active.
                            return 1
                        if getattr(self, "_closing_focus_shield_active", False) and not from_jennalz_osk:
                            if event.vkCode in (
                                VK_RETURN, VK_SPACE, VK_ESCAPE, VK_BACK, VK_TAB,
                                VK_LEFT, VK_UP, VK_RIGHT, VK_DOWN, VK_O,
                            ):
                                return 1
                        if event.vkCode == VK_O and not injected:
                            if w_param in (WM_KEYDOWN, WM_SYSKEYDOWN):
                                now_hook = time.monotonic()
                                if self._global_o_key_down:
                                    stale = (now_hook - float(getattr(self, "_global_o_key_down_at", 0.0) or 0.0)) > 1.2
                                    if stale:
                                        self._global_o_key_down = False
                                first_press = not self._global_o_key_down
                                self._global_o_key_down = True
                                self._global_o_key_down_at = now_hook
                                # O toggles JENNALZBar everywhere unless typing into an
                                # internal Entry (e.g. Music filter) or the controller OSK.
                                osk_open = self._json_osk_is_open()
                                capture_o = (
                                    not osk_open
                                    and not self._tk_entry_focused
                                    and not self._ds4_picker_is_open()
                                    and (
                                        self._overlay_exists()
                                        or self._active_mode in ("hub", "pc", "tv", "console")
                                    )
                                )
                                if (
                                    first_press and capture_o
                                    and not self._closed
                                    and not self._exiting_to_desktop
                                    and not self._pc_mode_transitioning
                                ):
                                    try:
                                        self.root.after(0, self._on_global_o_hotkey)
                                    except tk.TclError:
                                        pass
                                if capture_o:
                                    return 1
                            elif w_param in (WM_KEYUP, WM_SYSKEYUP):
                                self._global_o_key_down = False
                                self._global_o_key_down_at = 0.0
                except Exception:
                    log.debug("Global O hotkey / input firewall callback failed", exc_info=True)
                return user32.CallNextHookEx(self._keyboard_hook, code, w_param, l_param)

            try:
                self._keyboard_hook_proc = HOOKPROC(hook_callback)
                module = kernel32.GetModuleHandleW(None)
                self._keyboard_hook = user32.SetWindowsHookExW(
                    WH_KEYBOARD_LL, self._keyboard_hook_proc, module, 0,
                )
                if self._keyboard_hook:
                    log.info("Global O hotkey + keyboard input firewall installed")
                else:
                    log.warning("Could not install global keyboard hook (error=%s)", ctypes.get_last_error())
                    self._keyboard_hook_proc = None
            except Exception:
                self._keyboard_hook = None
                self._keyboard_hook_proc = None
                log.exception("Could not install global keyboard hook")

        if not self._mouse_hook and MSLLHOOKSTRUCT is not None:
            def mouse_hook_callback(code, w_param, l_param):
                try:
                    if code == HC_ACTION:
                        if getattr(self, "_closed", False) or getattr(self, "_exiting_to_desktop", False):
                            return user32.CallNextHookEx(self._mouse_hook, code, w_param, l_param)
                        if getattr(self, "_mouse_lock_active", False):
                            # Zero mouse movement, hover, scroll or clicks in Hub, JENNALZBar,
                            # TV Mode (Kodi), Console Mode (Playnite), Controller OSK & DS4 Picker.
                            return 1
                        firewall_on = bool(
                            getattr(self, "_input_firewall_active", False)
                            or getattr(self, "_closing_focus_shield_active", False)
                        )
                        if firewall_on:
                            event = ctypes.cast(
                                l_param, ctypes.POINTER(MSLLHOOKSTRUCT),
                            ).contents
                            if event.flags & LLMHF_INJECTED:
                                return 1
                except Exception:
                    log.debug("Mouse input firewall callback failed", exc_info=True)
                return user32.CallNextHookEx(self._mouse_hook, code, w_param, l_param)

            try:
                self._mouse_hook_proc = HOOKPROC(mouse_hook_callback)
                module = kernel32.GetModuleHandleW(None)
                self._mouse_hook = user32.SetWindowsHookExW(
                    WH_MOUSE_LL, self._mouse_hook_proc, module, 0,
                )
                if self._mouse_hook:
                    log.info("Low-level injected-mouse input firewall installed")
                else:
                    log.warning("Could not install mouse input firewall (error=%s)", ctypes.get_last_error())
                    self._mouse_hook_proc = None
            except Exception:
                self._mouse_hook = None
                self._mouse_hook_proc = None
                log.exception("Could not install mouse input firewall")

    def _uninstall_global_o_hotkey(self) -> None:
        if IS_WINDOWS and self._keyboard_hook:
            try:
                user32.UnhookWindowsHookEx(self._keyboard_hook)
                log.info("Global O hotkey removed")
            except Exception:
                log.exception("Could not remove Bluetooth global O hotkey")
        if IS_WINDOWS and getattr(self, "_mouse_hook", None):
            try:
                user32.UnhookWindowsHookEx(self._mouse_hook)
                log.info("Mouse input firewall removed")
            except Exception:
                log.exception("Could not remove mouse input firewall")
        self._keyboard_hook = None
        self._keyboard_hook_proc = None
        self._mouse_hook = None
        self._mouse_hook_proc = None
        self._global_o_key_down = False

    def _external_system_dialog_foreground(self) -> bool:
        """Vrai seulement pour une boîte de dialogue système, pas pour une app normale."""
        foreground = top_level_hwnd(get_foreground_window())
        if not foreground:
            return False
        class_name = get_window_class(foreground).casefold()
        title = get_window_title(foreground).casefold()
        if class_name == "#32770":
            return True
        return any(
            marker in title for marker in (
                "ajouter un appareil", "add a device", "bluetooth", "system error",
                "erreur système", "erreur systeme", "explorer.exe", "file system",
                "système de fichiers", "systeme de fichiers", "windows security",
            )
        )


    def _on_global_o_hotkey(self) -> None:
        if self._closed or self._exiting_to_desktop or self._pc_mode_transitioning:
            return
        if self._json_osk_is_open() or self._ds4_picker_is_open() or self._tk_entry_focused:
            return
        now = time.monotonic()
        if now - self._last_o_toggle_at < 0.22:
            return
        self._last_o_toggle_at = now
        log.info("Global O shortcut toggled JENNALZBar (mode=%s, bluetooth=%s, overlay=%s)",
                 self._active_mode, self.bluetooth_settings_active, self._overlay_exists())
        try:
            self._play_ui_sound("click")
            # O is an explicit Quick Bar toggle in every app mode. Closing from
            # a confirmation page cancels that page and restores the previous
            # foreground window; it never confirms an action.
            self.toggle_console_overlay(play_sound=False)
        except Exception:
            log.exception("Global O could not toggle JENNALZBar")


    def _on_ps_button(self) -> None:
        """Open/close JENNALZBar only after the PS double-tap recognizer accepts it."""
        if self._closed or self._exiting_to_desktop or self._pc_mode_transitioning:
            return
        now = time.monotonic()
        if now - self._last_ps_toggle_at < 0.03:
            log.debug("DualSense PS double-tap toggle ignored by short debounce")
            return
        self._last_ps_toggle_at = now
        log.info("DualSense PS double-tap: JENNALZBar toggle (mode=%s, overlay=%s)",
                 self._active_mode, self._overlay_exists())
        try:
            self._play_ui_sound("click")
            if self._json_osk_is_open():
                if getattr(self, "json_osk_mode", "feishin") == "universal":
                    self._close_json_osk()
                else:
                    self._discard_feishin_json_and_close()
                return
            if self._ds4_picker_is_open():
                self._close_ds4_picker()
                return
            # A double PS always closes JENNALZBar. Closing an OUI/NON page
            # cancels it; it never confirms the pending Bluetooth action.
            self.toggle_console_overlay(play_sound=False)
        except Exception:
            log.exception("DualSense PS double-tap could not toggle JENNALZBar")

    def _find_bluetooth_dialog_hwnd(self) -> int | None:
        """Repère uniquement le vrai dialogue « Ajouter un appareil ».

        Le titre générique « Bluetooth » appartient aussi à la page Paramètres :
        il ne doit jamais être utilisé pour identifier le dialogue d'appairage.
        """
        if not IS_WINDOWS:
            return None
        found: list[tuple[int, int]] = []
        title_markers = (
            "ajouter un appareil", "ajouter un périphérique", "add a device",
            "add device", "bluetooth pairing", "device pairing", "appairage",
        )

        settings_root = top_level_hwnd(self.bluetooth_settings_hwnd) if self.bluetooth_settings_hwnd else None

        def enum_cb(hwnd, _lparam):
            try:
                value = int(hwnd) if isinstance(hwnd, int) else int(getattr(hwnd, "value", 0) or 0)
                if not value or not _hwnd_is_visible(value):
                    return True
                title = get_window_title(value).casefold()
                if not any(marker in title for marker in title_markers):
                    return True
                root = top_level_hwnd(value) or value
                # Le HWND Settings est exclu même si son titre contient « appairage ».
                if settings_root and root == settings_root:
                    return True
                foreground = top_level_hwnd(get_foreground_window())
                priority = 0 if foreground == root else 1
                found.append((priority, root))
            except Exception:
                log.debug("Bluetooth dialog enumeration failed for a window", exc_info=True)
            return True

        try:
            user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        except Exception:
            log.debug("Could not enumerate Bluetooth pairing dialog windows", exc_info=True)

        if found:
            found.sort(key=lambda item: item[0])
            return found[0][1]

        remembered = self.bluetooth_add_dialog_hwnd
        if remembered and _hwnd_is_valid(remembered) and _hwnd_is_visible(remembered):
            remembered_root = top_level_hwnd(remembered) or remembered
            if settings_root and remembered_root == settings_root:
                return None
            pid = get_window_pid(remembered_root)
            process_path = get_process_image_path(pid) or ""
            process_name = Path(process_path).name.casefold()
            if process_name in (
                "devicesflow.exe", "devicepairingwizard.exe", "applicationframehost.exe",
                "systemsettings.exe",
            ):
                return remembered_root
        return None

    def _hide_bluetooth_settings_backstage(self, dialog_hwnd: int) -> bool:
        """Masque les Paramètres Bluetooth derrière « Ajouter un appareil ».

        La fenêtre d'ajout est un dialogue système séparé sur les versions
        Windows prises en charge. On masque uniquement la fenêtre Settings
        parente ; si Windows lie les deux fenêtres et masque aussi le dialogue,
        on restaure immédiatement la page parente plutôt que de perdre le picker.
        """
        if not IS_WINDOWS or not _hwnd_is_valid(dialog_hwnd):
            return False
        settings = self.bluetooth_settings_hwnd
        if not settings or not _hwnd_is_valid(settings):
            return False
        dialog_root = top_level_hwnd(dialog_hwnd) or dialog_hwnd
        settings_root = top_level_hwnd(settings) or settings
        if dialog_root == settings_root:
            self.bluetooth_settings_hide_method = "SAME_WINDOW"
            self._bt_backstage_attempted = True
            log.info(
                "Bluetooth Ajouter un appareil: même fenêtre hôte que Paramètres (HWND=%s) ; Windows affiche le flux d'ajout dans cette fenêtre, sans seconde page derrière",
                settings_root,
            )
            return False
        if self._bt_backstage_attempted:
            return bool(self.bluetooth_settings_hidden)
        self._bt_backstage_attempted = True
        if self.bluetooth_settings_hidden and not _hwnd_is_visible(settings_root):
            return True

        # Essai prioritaire : masquer la fenêtre Settings sans fermer son processus.
        try:
            user32.ShowWindow(wintypes.HWND(settings_root), SW_HIDE)
            time.sleep(0.06)
            if _hwnd_is_visible(dialog_root):
                self.bluetooth_settings_hidden = True
                self.bluetooth_settings_hide_method = "SW_HIDE"
                log.info(
                    "Bluetooth backstage hidden: Settings HWND=%s; Add-device HWND=%s",
                    settings_root, dialog_root,
                )
                if not self._overlay_exists():
                    bring_hwnd_to_front(dialog_root)
                return True

            # Certaines versions de Windows masquent aussi un dialogue possédé
            # lorsque son propriétaire est caché. On restaure alors le parent
            # et tente le cloaking DWM, qui retire uniquement sa surface visuelle.
            user32.ShowWindow(wintypes.HWND(settings_root), SW_SHOW)
            try:
                dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
                dwmapi.DwmSetWindowAttribute.argtypes = [
                    wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                ]
                dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
                DWMWA_CLOAK = 13
                cloak_value = ctypes.c_int(1)
                hr = dwmapi.DwmSetWindowAttribute(
                    wintypes.HWND(settings_root), DWMWA_CLOAK,
                    ctypes.byref(cloak_value), ctypes.sizeof(cloak_value),
                )
                time.sleep(0.06)
                if hr == 0 and _hwnd_is_visible(dialog_root):
                    self.bluetooth_settings_hidden = True
                    self.bluetooth_settings_hide_method = "DWM_CLOAK"
                    log.info(
                        "Bluetooth backstage cloaked: Settings HWND=%s; Add-device HWND=%s",
                        settings_root, dialog_root,
                    )
                    if not self._overlay_exists():
                        bring_hwnd_to_front(dialog_root)
                    return True
                if hr != 0:
                    log.debug("DWM cloak failed for Bluetooth Settings HWND=%s (HRESULT=0x%08X)", settings_root, hr & 0xFFFFFFFF)
            except Exception:
                log.debug("DWM cloak fallback unavailable for Bluetooth Settings", exc_info=True)

            # Ne jamais laisser le dialogue d'ajout masqué : si le masquage du
            # parent n'est pas compatible avec cette version de Windows, la
            # page est simplement envoyée derrière le dialogue actif.
            if not _hwnd_is_visible(settings_root):
                user32.ShowWindow(wintypes.HWND(settings_root), SW_SHOW)
            user32.SetWindowPos(
                wintypes.HWND(settings_root), wintypes.HWND(1), 0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
            self.bluetooth_settings_hidden = False
            self.bluetooth_settings_hide_method = "BACKGROUND"
            log.warning(
                "Bluetooth Settings could not be hidden independently; kept behind Add-device dialog (Settings HWND=%s, Add-device HWND=%s)",
                settings_root, dialog_root,
            )
            if not self._overlay_exists():
                bring_hwnd_to_front(dialog_root)
            return False
        except Exception:
            log.exception("Could not hide Bluetooth Settings backstage")
            try:
                user32.ShowWindow(wintypes.HWND(settings_root), SW_SHOW)
                if not self._overlay_exists():
                    bring_hwnd_to_front(dialog_root)
            except Exception:
                pass
            return False

    def _activate_bluetooth_add_dialog(self, dialog_hwnd: int, *, focus: bool = True) -> None:
        """Mémorise le dialogue ; ne vole jamais le focus à la WinBar."""
        if not _hwnd_is_valid(dialog_hwnd) or not _hwnd_is_visible(dialog_hwnd):
            return
        self.bluetooth_add_dialog_hwnd = top_level_hwnd(dialog_hwnd) or dialog_hwnd
        self._bt_add_dialog_seen = True
        if self.bluetooth_settings_hwnd:
            self._hide_bluetooth_settings_backstage(self.bluetooth_add_dialog_hwnd)
        if focus and not self._overlay_exists():
            bring_hwnd_to_front(self.bluetooth_add_dialog_hwnd)
        log.info(
            "Bluetooth Ajouter un appareil actif (HWND=%s, backstage=%s, focus=%s)",
            self.bluetooth_add_dialog_hwnd, self.bluetooth_settings_hide_method or "visible", focus,
        )

    def _wait_for_bluetooth_add_dialog(self, attempt: int = 0) -> None:
        """Attend le dialogue natif ; certains Windows l'hébergent dans Settings lui-même."""
        if self._closed or self._exiting_to_desktop or not self.bluetooth_settings_active:
            return
        dialog = self._find_bluetooth_dialog_hwnd()
        if dialog:
            self._bt_missing_checks = 0
            self._activate_bluetooth_add_dialog(dialog)
            self._schedule_bluetooth_focus_monitor(400)
            return

        if attempt < 10:
            try:
                self.root.after(250, lambda n=attempt + 1: self._wait_for_bluetooth_add_dialog(n))
            except tk.TclError:
                pass
            return

        settings = self.bluetooth_settings_hwnd
        if self._bt_uia_invoke_succeeded and settings and _hwnd_is_valid(settings) and _hwnd_is_visible(settings):
            # Le sélecteur peut être une boîte modale intégrée au même HWND.
            # Ne surtout pas fermer Settings sous prétexte qu'aucune seconde fenêtre n'existe.
            self.bluetooth_add_dialog_hwnd = top_level_hwnd(settings) or settings
            self.bluetooth_settings_hide_method = "SAME_WINDOW"
            self.bluetooth_settings_hidden = False
            self._bt_backstage_attempted = True
            self._bt_add_dialog_seen = True
            self._bt_missing_checks = 0
            if not self._overlay_exists():
                bring_hwnd_to_front(self.bluetooth_add_dialog_hwnd)
            log.info(
                "Bluetooth Add-device picker confirmed by UI Automation and hosted in the Settings window (HWND=%s)",
                self.bluetooth_add_dialog_hwnd,
            )
            self._schedule_bluetooth_focus_monitor(650)
            return

        log.error(
            "Bluetooth Ajouter un appareil: aucun dialogue distinct détecté après %s vérifications (uia_success=%s)",
            attempt + 1, self._bt_uia_invoke_succeeded,
        )
        # Garde la page Bluetooth ouverte pour permettre une nouvelle tentative ;
        # on ne ferme plus Settings automatiquement après un faux négatif HWND.
        self._show_bluetooth_retry_notice(
            "Windows n'a pas confirmé l'ouverture du sélecteur. La page Bluetooth reste ouverte ; réessaie sans relancer une deuxième fenêtre."
        )
        self._schedule_bluetooth_focus_monitor(650)

    def _is_bluetooth_window(self, hwnd: int | None) -> bool:
        if not _hwnd_is_valid(hwnd):
            return False
        top = top_level_hwnd(hwnd) or hwnd
        if self.bluetooth_add_dialog_hwnd and top == top_level_hwnd(self.bluetooth_add_dialog_hwnd):
            return True
        if self.bluetooth_settings_hwnd and top == top_level_hwnd(self.bluetooth_settings_hwnd):
            return True
        pid = get_window_pid(top)
        if self.bluetooth_settings_pid and pid == self.bluetooth_settings_pid:
            return True
        title = get_window_title(top).casefold()
        title_match = any(
            word in title for word in (
                "bluetooth", "ajouter un appareil", "add a device", "paramètres", "settings", "pair",
            )
        )
        if title_match:
            return True
        process_name = self._bt_process_name_cache.get(pid)
        if process_name is None:
            process_path = get_process_image_path(pid) or ""
            process_name = Path(process_path).name.casefold()
            self._bt_process_name_cache[pid] = process_name
        return process_name in (
            "systemsettings.exe", "applicationframehost.exe", "devicesflow.exe",
            "devicepairingwizard.exe", "rundll32.exe",
        )

    def _bluetooth_settings_is_foreground(self) -> bool:
        if not self.bluetooth_settings_active:
            return False
        foreground = top_level_hwnd(get_foreground_window())
        return self._is_bluetooth_window(foreground)

    def _schedule_bluetooth_focus_monitor(self, delay_ms: int = 500) -> None:
        if self._closed or self._exiting_to_desktop or not self.bluetooth_settings_active:
            return
        try:
            if self._bt_focus_after_id is not None:
                self.root.after_cancel(self._bt_focus_after_id)
        except tk.TclError:
            pass
        try:
            self._bt_focus_after_id = self.root.after(delay_ms, self._monitor_bluetooth_focus)
        except tk.TclError:
            self._bt_focus_after_id = None

    def _monitor_bluetooth_focus(self) -> None:
        self._bt_focus_after_id = None
        if self._closed or self._exiting_to_desktop or not self.bluetooth_settings_active:
            return

        dialog_hwnd = self._find_bluetooth_dialog_hwnd()
        # La WinBar est prioritaire pendant tout le flux, même avant que le
        # sélecteur natif ait son propre HWND. Ne jamais ramener Settings par-dessus.
        if self._overlay_exists():
            if dialog_hwnd:
                self._activate_bluetooth_add_dialog(dialog_hwnd, focus=False)
            # Keep the quick bar visually above the native pairing dialog, but
            # do not activate it from the timer (controller focus stays stable).
            try:
                if self.overlay_win is not None and self.overlay_win.winfo_exists():
                    self._raise_overlay(self.overlay_win, activate=True)
            except tk.TclError:
                log.debug("WinBar disappeared during Bluetooth focus monitoring", exc_info=True)
            self._schedule_bluetooth_focus_monitor(500)
            return

        if dialog_hwnd:
            self._bt_missing_checks = 0
            self._activate_bluetooth_add_dialog(dialog_hwnd, focus=True)
            foreground = top_level_hwnd(get_foreground_window())
            if foreground != top_level_hwnd(dialog_hwnd):
                log.debug(
                    "Bluetooth focus monitor: restoring Add-device dialog (HWND=%s, foreground=%s)",
                    dialog_hwnd, foreground,
                )
                bring_hwnd_to_front(dialog_hwnd)
            self._schedule_bluetooth_focus_monitor(650)
            return

        # Quand le sélecteur est intégré à la fenêtre Settings, son HWND et son
        # titre restent ceux de la page Bluetooth : c'est normal, ne pas la fermer.
        if self.bluetooth_settings_hide_method == "SAME_WINDOW" and self._bt_add_dialog_seen:
            settings = self.bluetooth_settings_hwnd
            if settings and _hwnd_is_valid(settings) and _hwnd_is_visible(settings):
                if not self._overlay_exists():
                    foreground = top_level_hwnd(get_foreground_window())
                    settings_root = top_level_hwnd(settings) or settings
                    if foreground != settings_root and not self._overlay_exists():
                        bring_hwnd_to_front(settings_root)
                self._bt_missing_checks = 0
                self._schedule_bluetooth_focus_monitor(650)
                return
            log.info("Bluetooth same-window Settings host was closed; returning to JENNALZHub")
            self.close_bluetooth_settings()
            return

        if self.bluetooth_settings_hidden or self._bt_add_dialog_seen:
            if self._overlay_exists():
                self._bt_missing_checks = 0
                self._schedule_bluetooth_focus_monitor(650)
                return
            self._bt_missing_checks += 1
            if self._bt_missing_checks >= 3:
                log.info("Bluetooth Add-device dialog closed; closing Settings backstage and returning to JENNALZHub")
                self.close_bluetooth_settings()
                return
            self._schedule_bluetooth_focus_monitor(350)
            return

        foreground = top_level_hwnd(get_foreground_window())
        if self._is_bluetooth_window(foreground):
            self._bt_missing_checks = 0
        else:
            target = self.bluetooth_settings_hwnd
            if target and _hwnd_is_valid(target):
                self._bt_missing_checks = 0
                log.debug("Bluetooth flow: restoring Settings while the add-device dialog is not available (HWND=%s)", target)
                bring_hwnd_to_front(target)
            else:
                replacement = self._find_bluetooth_settings_window()
                if replacement:
                    self.bluetooth_settings_hwnd = top_level_hwnd(replacement) or replacement
                    self.bluetooth_settings_pid = get_window_pid(self.bluetooth_settings_hwnd)
                    self._bt_missing_checks = 0
                    bring_hwnd_to_front(self.bluetooth_settings_hwnd)
                else:
                    self._bt_missing_checks += 1
                    if self._bt_missing_checks >= 6:
                        log.info("Bluetooth Settings window was closed outside JENNALZHub; Bluetooth monitor stopped")
                        self._reset_bluetooth_flow_state()
                        self.show_hub()
                        return
        self._schedule_bluetooth_focus_monitor(650)

    def _show_bt_confirm_prompt(self) -> None:
        """Ouvre OUI / NON au-dessus de « Ajouter un appareil » sans fermer Windows."""
        self._bt_confirm_choice = 0
        if not self._overlay_exists():
            self.toggle_console_overlay(play_sound=False, open_bt_confirm=True)
            return
        self.overlay_page = "bt-confirm"
        self._clear_overlay_body()
        if not self._overlay_exists() or self.overlay_body is None:
            return

        self._register_overlay_label(
            tk.Label(
                self.overlay_body,
                text=self._t("CONFIRMER L'ACTION ?"),
                bg="#0D1424",
                fg=MINT,
                font=("Segoe UI", self._f(13, 10), "bold"),
            ),
            "CONFIRMER L'ACTION ?",
        ).pack(pady=(self._s(8), self._s(2)))

        self._register_overlay_label(
            tk.Label(
                self.overlay_body,
                text=self._t("← / → ou Stick : choisir OUI / NON   •   ✕ : valider   •   ○ / Échap / PS / O : annuler"),
                bg="#0D1424",
                fg=MUTED,
                font=("Segoe UI", self._f(10, 8)),
            ),
            "← / → ou Stick : choisir OUI / NON   •   ✕ : valider   •   ○ / Échap / PS / O : annuler",
        ).pack(pady=(0, self._s(10)))

        row = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(row, 2, pady=(2, 8))

        self._add_overlay_button(
            row, "OUI", "Valider la sélection", self._bt_confirm_yes,
            width=17, compact=True, normal_bg="#18373D", active_bg="#255761",
        )
        self._add_overlay_button(
            row, "NON", "Annuler", self._bt_confirm_no,
            width=17, compact=True, normal_bg="#4A1B2A", active_bg="#7A2943",
        )

        self.overlay_selected = 0  # OUI sélectionné par défaut ; gauche/droite ou stick pour choisir.
        self._set_overlay_geometry(980, 290)
        self._highlight_overlay_btn()
        if self.overlay_win is not None:
            self._raise_overlay(self.overlay_win, activate=True)

    def _bt_confirm_yes(self) -> None:
        previous = self.overlay_prev_fg
        self._close_overlay_without_focus_restore()
        target_hwnd = None
        if previous and self._is_bluetooth_window(previous):
            target_hwnd = previous
        if not target_hwnd:
            target_hwnd = self._find_bluetooth_dialog_hwnd() or self.bluetooth_add_dialog_hwnd
        if not target_hwnd and not self.bluetooth_settings_hidden:
            target_hwnd = self.bluetooth_settings_hwnd
        if target_hwnd and _hwnd_is_valid(target_hwnd):
            bring_hwnd_to_front(target_hwnd)
            time.sleep(0.08)
        sent = send_key_press(VK_RETURN)
        log.info("Bluetooth confirmation: OUI selected; Enter forwarded (sent=%s, target=%s)", sent, target_hwnd)
        self._schedule_bluetooth_focus_monitor(350)

    def _bt_confirm_no(self) -> None:
        previous = self.overlay_prev_fg
        self._close_overlay_without_focus_restore()
        target_hwnd = None
        if previous and self._is_bluetooth_window(previous):
            target_hwnd = previous
        if not target_hwnd:
            target_hwnd = self._find_bluetooth_dialog_hwnd() or self.bluetooth_add_dialog_hwnd
        if not target_hwnd and not self.bluetooth_settings_hidden:
            target_hwnd = self.bluetooth_settings_hwnd
        if target_hwnd and _hwnd_is_valid(target_hwnd):
            bring_hwnd_to_front(target_hwnd)
        log.info("Bluetooth confirmation: NON / cancel selected (target=%s)", target_hwnd)
        self._schedule_bluetooth_focus_monitor(350)


    def _handle_direction(self, direction: int) -> None:
        """Route controller direction exclusively to the currently visible Hub surface."""
        if direction == 0:
            return
        if self._json_osk_is_open():
            self._move_json_osk(direction)
            return
        if self._ds4_picker_is_open():
            if direction in (-2, 2):
                self._move_ds4_picker(-1 if direction == -2 else 1)
            elif direction == -1:
                self._ds4_picker_parent()
            elif direction == 1:
                self._ds4_picker_open_selected()
            return
        if self._overlay_exists():
            # Critical invariant: once JENNALZBar exists, no direction is ever
            # forwarded to Kodi, Playnite, GeForce NOW, Explorer or Settings.
            self.move_overlay(-1 if direction in (-1, -2) else 1)
            return
        if self.launching_text:
            return
        if self.bluetooth_settings_active and (
            self._bluetooth_settings_is_foreground()
            or self.bluetooth_add_dialog_hwnd is not None
            or self.bluetooth_settings_hwnd is not None
        ):
            keymap = {-1: VK_LEFT, 1: VK_RIGHT, -2: VK_UP, 2: VK_DOWN}
            sent = send_key_press(keymap[direction])
            log.debug("Bluetooth DualSense navigation: direction=%s, VK=0x%02X, sent=%s, dialog=%s",
                      direction, keymap[direction], sent, self.bluetooth_add_dialog_hwnd)
            return
        if self._mode_app_is_foreground():
            # Kodi/Playnite consume the physical controller natively. Never
            # synthesize a second key event while the app owns the foreground.
            return
        if self._hub_is_foreground():
            self.move(-1 if direction in (-1, -2) else 1)
        elif self._hub_should_accept_input():
            self._bring_hub_to_front_now()
            self.move(-1 if direction in (-1, -2) else 1)


    def _handle_confirm(self) -> None:
        """Cross validates only the topmost JENNALZHub surface."""
        if self._json_osk_is_open():
            self._activate_json_osk_key()
            return
        if self._ds4_picker_is_open():
            self._ds4_picker_open_selected()
            return
        if self._overlay_exists():
            self.activate_overlay()
            return
        if self.launching_text:
            return
        if self.bluetooth_settings_active and (
            self._bluetooth_settings_is_foreground() or self.bluetooth_settings_hwnd is not None
        ):
            log.info("Bluetooth controller CROSS: opening JENNALZHub OUI/NON confirmation")
            self._show_bt_confirm_prompt()
            return
        if self._mode_app_is_foreground():
            return
        if self._hub_is_foreground():
            self.activate()
        elif self._hub_should_accept_input():
            self._bring_hub_to_front_now()
            self.activate()


    def _handle_back(self) -> None:
        """Circle is a local Back action; it never sends Escape behind JENNALZBar."""
        if self._json_osk_is_open():
            if getattr(self, "json_osk_mode", "feishin") == "universal":
                self._close_json_osk()
            else:
                self._discard_feishin_json_and_close()
            return
        if self._ds4_picker_is_open():
            self._ds4_picker_parent()
            return
        if self._overlay_exists():
            # Circle is the explicit close trigger for JENNALZBar in every
            # mode. Closing a nested OUI/NON or shutdown prompt cancels it.
            self.toggle_console_overlay(play_sound=False)
            return
        if self.bluetooth_settings_active and (
            self._bluetooth_settings_is_foreground() or self.bluetooth_add_dialog_hwnd is not None
            or self.bluetooth_settings_hwnd is not None
        ):
            sent = send_key_press(0x1B)
            log.info("Bluetooth controller CIRCLE: Escape forwarded to active pairing flow (sent=%s)", sent)
            if self.bluetooth_settings_hide_method == "SAME_WINDOW":
                try:
                    self.root.after(300, self.close_bluetooth_settings)
                except tk.TclError:
                    pass
            return
        # Kodi / Playnite own Circle natively when JENNALZBar is closed.


    def _accept_ps_double_tap(self, now: float) -> bool:
        """Accept only two distinct PS press edges within 400 ms.

        A long hold creates one edge only and is deliberately ignored, allowing
        the user to hold PS to power off the DualSense without opening JENNALZBar.
        """
        first = float(getattr(self, "_ps_first_tap_at", 0.0) or 0.0)
        window = float(getattr(self, "_ps_double_tap_window", 0.40) or 0.40)
        if first and 0.0 <= now - first < 0.045:
            return False
        if first and 0.045 <= now - first < window:
            self._ps_first_tap_at = 0.0
            log.info("DualSense PS double-tap accepted (interval=%.3fs)", now - first)
            self._on_ps_button()
            return True
        self._ps_first_tap_at = now
        log.debug("DualSense PS single tap ignored; waiting %.2fs for second press", window)
        return False

    def _osk_hardware_action(self, action: str) -> None:
        """Map DualSense Square/Triangle/Start to Backspace/Space/Enter."""
        if not self._json_osk_is_open():
            return
        mode = getattr(self, "json_osk_mode", "feishin")
        virtual_keys = {"square": VK_BACK, "triangle": VK_SPACE, "start": VK_RETURN}
        key_code = virtual_keys.get(action)
        if key_code is None:
            return
        if mode == "universal":
            self._send_universal_osk_key(virtual_key=key_code, action_name=action)
            if action == "start":
                log.info("Universal controller OSK submitted & closed by hardware START")
                self._close_json_osk()
            return
        if not self._focus_feishin_notepad_for_input():
            self.json_osk_status = self._t("Notepad n'est pas au premier plan ; saisie suspendue.")
            self._draw_json_osk()
            return
        send_key_press(key_code, extra_info=JENNALZ_OSK_EXTRA_INFO)
        log.info("Feishin controller OSK hardware action: %s -> VK 0x%02X", action, key_code)

    def poll_controller(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        try:
            if not self.root.winfo_exists():
                return
            state = self.pad.read()
            now = time.monotonic()
            shoulder_delta = int(getattr(self.pad, "language_switch_delta", 0) or 0)
            if shoulder_delta and not self._ds4_picker_is_open() and not self._json_osk_is_open():
                if self._overlay_exists() or (
                    self._active_mode == "hub" and not self.launching_text and not self.bluetooth_settings_active
                ):
                    target_language = "en" if shoulder_delta > 0 else "fr"
                    log.info("DualSense language shoulder: %s -> %s", "L1" if shoulder_delta > 0 else "R1", target_language.upper())
                    self._set_language(target_language)

            if state is None:
                self._dir_hold = 0
                self._dir_repeat_at = 0.0
                if self._ps_first_tap_at and now - self._ps_first_tap_at > self._ps_double_tap_window:
                    self._ps_first_tap_at = 0.0
            else:
                dir_x, confirm_pressed, ps_pressed, back_pressed = state
                square_pressed = bool(getattr(self.pad, "square_pressed", False))
                triangle_pressed = bool(getattr(self.pad, "triangle_pressed", False))
                start_pressed = bool(getattr(self.pad, "start_pressed", False))

                # PS is edge-triggered and only toggles on a second press < 400 ms.
                if ps_pressed:
                    self._accept_ps_double_tap(now)
                    self._dir_hold = 0
                    self._dir_repeat_at = now + 0.20
                    return
                if self._ps_first_tap_at and now - self._ps_first_tap_at > self._ps_double_tap_window:
                    self._ps_first_tap_at = 0.0

                # The integrated keyboard is its own controller surface. Do not
                # continue processing any same-frame event after it closes.
                if self._json_osk_is_open():
                    if back_pressed:
                        self._handle_back()
                        return
                    if dir_x:
                        if dir_x != self._dir_hold:
                            self._dir_hold = dir_x
                            self._dir_repeat_at = now + 0.32
                            self._handle_direction(dir_x)
                        elif now >= self._dir_repeat_at:
                            self._dir_repeat_at = now + 0.16
                            self._handle_direction(dir_x)
                    else:
                        self._dir_hold = 0
                        self._dir_repeat_at = 0.0
                    if square_pressed:
                        self._osk_hardware_action("square")
                    elif triangle_pressed:
                        self._osk_hardware_action("triangle")
                    elif start_pressed:
                        self._osk_hardware_action("start")
                    elif confirm_pressed:
                        self._handle_confirm()
                    return

                if self._ds4_picker_is_open():
                    if back_pressed:
                        self._handle_back()
                        return
                    if dir_x == 0:
                        self._dir_hold = 0
                        self._dir_repeat_at = 0.0
                    elif dir_x != self._dir_hold:
                        self._dir_hold = dir_x
                        self._dir_repeat_at = now + 0.32
                        self._handle_direction(dir_x)
                    elif now >= self._dir_repeat_at:
                        self._dir_repeat_at = now + 0.16
                        self._handle_direction(dir_x)
                    if confirm_pressed:
                        self._handle_confirm()
                    return

                # Exclusive input gate: once JENNALZBar is mapped, route this
                # frame only to the bar and return. Closing it cannot leak the
                # remaining same-frame Cross/arrow event into the app behind it.
                if self._overlay_exists():
                    if back_pressed:
                        self._handle_back()
                        return
                    if dir_x == 0:
                        self._dir_hold = 0
                        self._dir_repeat_at = 0.0
                    elif dir_x != self._dir_hold:
                        self._dir_hold = dir_x
                        self._dir_repeat_at = now + 0.32
                        self._handle_direction(dir_x)
                    elif now >= self._dir_repeat_at:
                        self._dir_repeat_at = now + 0.16
                        self._handle_direction(dir_x)
                    if confirm_pressed:
                        self._handle_confirm()
                    return

                if back_pressed:
                    self._handle_back()
                    return
                if dir_x == 0:
                    self._dir_hold = 0
                    self._dir_repeat_at = 0.0
                elif dir_x != self._dir_hold:
                    self._dir_hold = dir_x
                    self._dir_repeat_at = now + 0.32
                    self._handle_direction(dir_x)
                elif now >= self._dir_repeat_at:
                    self._dir_repeat_at = now + 0.16
                    self._handle_direction(dir_x)
                if confirm_pressed:
                    self._handle_confirm()
        except tk.TclError:
            return
        except Exception:
            log.exception("poll_controller error")
        finally:
            if not self._closed and not self._exiting_to_desktop:
                try:
                    self._poll_after_id = self.root.after(30, self.poll_controller)
                except tk.TclError:
                    pass

    def _overlay_exists(self) -> bool:
        try:
            return self.overlay_win is not None and bool(self.overlay_win.winfo_exists())
        except tk.TclError:
            return False


    def _raise_overlay(self, win: tk.Toplevel, activate: bool = True) -> None:
        """Put JENNALZBar topmost and attach its Tk thread to the foreground thread.

        While the Quick Bar is visible it owns keyboard focus in every mode,
        including PC MODE. The previous foreground HWND is stored separately
        and restored only after the bar closes.
        """
        if not win.winfo_exists():
            return
        try:
            win.attributes("-topmost", True)
            win.lift()
            if not IS_WINDOWS:
                win.focus_force()
                return
            hwnd_value = top_level_hwnd(int(win.winfo_id())) or int(win.winfo_id())
            hwnd = wintypes.HWND(hwnd_value)
            foreground = int(get_foreground_window() or 0)
            current_thread = int(kernel32.GetCurrentThreadId())
            foreground_thread = 0
            if foreground and _hwnd_is_valid(foreground):
                process_id = wintypes.DWORD()
                foreground_thread = int(user32.GetWindowThreadProcessId(wintypes.HWND(foreground), ctypes.byref(process_id)))
            attached = False
            try:
                if foreground_thread and foreground_thread != current_thread:
                    attached = bool(user32.AttachThreadInput(current_thread, foreground_thread, True))
                user32.ShowWindow(hwnd, SW_SHOW)
                user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0,
                                    SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW)
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                user32.SetActiveWindow(hwnd)
                user32.SetFocus(hwnd)
                win.focus_force()
            finally:
                if attached:
                    user32.AttachThreadInput(current_thread, foreground_thread, False)
            foreground_after = top_level_hwnd(get_foreground_window())
            if foreground_after == hwnd_value:
                log.debug("JENNALZBar owns Windows foreground input (HWND=%s, mode=%s)", hwnd_value, self._active_mode)
            else:
                log.warning("JENNALZBar visible but foreground lock not confirmed (wanted=%s, current=%s)",
                            hwnd_value, foreground_after)
        except Exception:
            log.exception("Could not force JENNALZBar foreground focus")

    def _cancel_overlay_focus_guard(self) -> None:
        self._overlay_focus_generation = int(getattr(self, "_overlay_focus_generation", 0)) + 1
        after_id = getattr(self, "_overlay_focus_guard_after_id", None)
        self._overlay_focus_guard_after_id = None
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except tk.TclError:
                pass

    def _schedule_overlay_focus_guard(self, win: tk.Toplevel | None = None, delay_ms: int = 260) -> None:
        if not self._overlay_exists() or self._closed or self._exiting_to_desktop:
            return
        self._overlay_focus_generation = int(getattr(self, "_overlay_focus_generation", 0)) + 1
        generation = self._overlay_focus_generation
        target = win or self.overlay_win
        try:
            self._overlay_focus_guard_after_id = self.root.after(
                max(100, int(delay_ms)), lambda w=target, g=generation: self._enforce_overlay_focus(w, g)
            )
        except tk.TclError:
            self._overlay_focus_guard_after_id = None

    def _enforce_overlay_focus(self, win: tk.Toplevel | None, generation: int) -> None:
        self._overlay_focus_guard_after_id = None
        if (generation != self._overlay_focus_generation or not self._overlay_exists()
                or win is None or win is not self.overlay_win or self._closed or self._exiting_to_desktop):
            return
        if (
            self._ds4_picker_is_open()
            or self._json_osk_is_open()
            or self._kodi_error_is_open()
            or getattr(self, "_modal_dialog_open", False)
            or self.bluetooth_settings_active
            or self._external_system_dialog_foreground()
        ):
            self._schedule_overlay_focus_guard(win, 120)
            return
        try:
            if not win.winfo_exists():
                return
            overlay_hwnd = top_level_hwnd(int(win.winfo_id())) or int(win.winfo_id())
            foreground = top_level_hwnd(get_foreground_window())
            if foreground != overlay_hwnd:
                log.info("JENNALZBar focus guard reclaiming foreground (from=%s to=%s)", foreground, overlay_hwnd)
                self._raise_overlay(win, activate=True)
            else:
                user32.SetWindowPos(wintypes.HWND(overlay_hwnd), HWND_TOPMOST, 0, 0, 0, 0,
                                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW)
        except Exception:
            log.debug("JENNALZBar focus guard failed; it will retry", exc_info=True)
        self._schedule_overlay_focus_guard(win, 120)

    def _ds4windows_running_pids(self) -> list[int]:
        return _get_running_pids("DS4Windows.exe")

    def _ds4windows_is_running(self) -> bool:
        return bool(self._ds4windows_running_pids())

    def _cycle_bluetooth_radio_after_ds4_stop(self, reason: str) -> None:
        """Power-cycle the Windows Bluetooth radio after DS4Windows releases its virtual pad.

        This is the explicit handoff requested for the DualSense: stop DS4Windows
        first, switch Bluetooth OFF briefly, then switch it ON again so Windows
        rediscovers the physical controller. The operation is asynchronous and
        does not perform Pygame/SDL subsystem reinitialization.
        """
        if not IS_WINDOWS or self._closed or self._exiting_to_desktop:
            log.warning("Bluetooth handoff skipped (Windows=%s, closed=%s, exiting=%s)",
                        IS_WINDOWS, self._closed, self._exiting_to_desktop)
            return
        if getattr(self, "_bluetooth_cycle_in_progress", False):
            log.info("Bluetooth OFF/ON handoff already running; not starting a duplicate (reason=%s)", reason)
            return

        self._bluetooth_cycle_in_progress = True
        self.last_bt = "RESET…"
        self._bt_manual_override_until = time.monotonic() + 30.0
        # Return SDL to standard DirectInput Report 0x01 mode before Bluetooth reconnects
        # so TV Mode (Kodi) receives standard DualSense inputs after DS4Windows stops.
        try:
            self.pad.set_hidapi_ps_enabled(False)
        except Exception:
            log.debug("Could not reset SDL HIDAPI PS hints before Bluetooth handoff", exc_info=True)
        log.info("Starting requested Bluetooth adapter OFF/ON handoff after DS4Windows stop (reason=%s)", reason)
        if self.overlay_status_label is not None:
            try:
                if self.overlay_status_label.winfo_exists():
                    self.overlay_status_label.configure(text=self._format_status_line())
            except tk.TclError:
                pass
        if self.overlay_page == "bluetooth":
            self._show_overlay_bluetooth()

        script = r"""$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $asTaskGeneric = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        if ($_.Name -ne 'AsTask' -or -not $_.IsGenericMethodDefinition -or $_.GetGenericArguments().Count -ne 1) {
            return $false
        }
        $parameters = $_.GetParameters()
        if ($parameters.Count -ne 1 -or -not $parameters[0].ParameterType.IsGenericType) { return $false }
        try {
            return $parameters[0].ParameterType.GetGenericTypeDefinition().FullName -eq 'Windows.Foundation.IAsyncOperation`1'
        } catch { return $false }
    } | Select-Object -First 1
    if ($null -eq $asTaskGeneric) { throw 'Typed WinRT AsTask<T>(IAsyncOperation<T>) converter unavailable.' }

    function Await-WinRT($Operation, $ResultType, $Label) {
        if ($null -eq $Operation) { throw ($Label + ' returned a null WinRT operation.') }
        $method = $asTaskGeneric
        if ($null -eq $method) { throw 'WinRT AsTask converter unavailable.' }
        try {
            $closedMethod = $method.MakeGenericMethod([type[]]@($ResultType))
            $task = $closedMethod.Invoke($null, [object[]]@($Operation))
        } catch {
            throw ($Label + ' AsTask conversion failed: ' + $_.Exception.GetBaseException().Message)
        }
        if ($null -eq $task) { throw ($Label + ' AsTask returned a null Task.') }
        if (-not $task.Wait(15000)) { throw ($Label + ' timed out after 15 seconds.') }
        try {
            return $task.GetAwaiter().GetResult()
        } catch {
            throw ($Label + ' failed: ' + $_.Exception.GetBaseException().Message)
        }
    }

    [void][Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime]
    $access = Await-WinRT ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) 'RequestAccessAsync'
    Write-Output ('BT_ACCESS=' + $access)
    if ([string]$access -ne 'Allowed') {
        throw ('Windows radio control permission is ' + $access + '. Windows did not authorize Bluetooth state changes.')
    }

    $initialRadios = Await-WinRT ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]) 'GetRadiosAsync(initial)'
    $initialBt = @($initialRadios | Where-Object { $_.Kind -eq 'Bluetooth' })
    if ($initialBt.Count -eq 0) { throw 'Windows reports no Bluetooth radio.' }
    $initialState = @($initialBt | ForEach-Object { [string]$_.State }) -join ','
    Write-Output ('BT_INITIAL_STATES=' + $initialState)

    $offAccepted = 0
    $offErrors = @()
    foreach ($radio in $initialBt) {
        try {
            if ([string]$radio.State -ne 'Off') {
                $status = Await-WinRT ($radio.SetStateAsync([Windows.Devices.Radios.RadioState]::Off)) ([Windows.Devices.Radios.RadioAccessStatus]) 'SetStateAsync(Off)'
                if ([string]$status -ne 'Allowed') { throw ('OFF request status: ' + $status) }
            }
            $offAccepted++
        } catch {
            $offErrors += $_.Exception.Message
        }
    }
    Write-Output ('BT_OFF_REQUEST_ACCEPTED=' + $offAccepted)

    $offConfirmed = $false
    for ($poll = 1; $poll -le 16 -and -not $offConfirmed; $poll++) {
        Start-Sleep -Milliseconds 250
        $checkRadios = Await-WinRT ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]) 'GetRadiosAsync(verify Off)'
        $checkBt = @($checkRadios | Where-Object { $_.Kind -eq 'Bluetooth' })
        $offConfirmed = ($checkBt.Count -gt 0) -and (@($checkBt | Where-Object { [string]$_.State -ne 'Off' }).Count -eq 0)
    }
    Write-Output ('BT_OFF_CONFIRMED=' + [int]$offConfirmed)

    # Keep the requested brief OFF interval, then ALWAYS proceed to ON,
    # even if Windows did not confirm the intermediate OFF state.
    Start-Sleep -Milliseconds 1000
    $onConfirmed = $false
    $onErrors = @()
    for ($attempt = 1; $attempt -le 3 -and -not $onConfirmed; $attempt++) {
        Write-Output ('BT_ON_ATTEMPT=' + $attempt)
        try {
            $freshRadios = Await-WinRT ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]) 'GetRadiosAsync(before On)'
            $freshBt = @($freshRadios | Where-Object { $_.Kind -eq 'Bluetooth' })
            if ($freshBt.Count -eq 0) {
                # Some Bluetooth drivers temporarily remove the Radio object from
                # GetRadiosAsync while the adapter is powered down. Keep the original
                # Radio COM objects alive and use them to issue the ON request.
                Write-Output 'BT_RADIO_REENUMERATION_EMPTY=1'
                $freshBt = @($initialBt)
            }
            if ($freshBt.Count -eq 0) { throw 'No Bluetooth Radio object is available for the ON request.' }

            foreach ($radio in $freshBt) {
                try {
                    if ([string]$radio.State -eq 'Disabled') {
                        throw ('Radio is Disabled by hardware or system policy: ' + $radio.Name)
                    }
                    if ([string]$radio.State -ne 'On') {
                        $status = Await-WinRT ($radio.SetStateAsync([Windows.Devices.Radios.RadioState]::On)) ([Windows.Devices.Radios.RadioAccessStatus]) 'SetStateAsync(On)'
                        if ([string]$status -ne 'Allowed') { throw ('ON request status: ' + $status) }
                    }
                } catch {
                    $onErrors += $_.Exception.Message
                }
            }

            for ($verify = 1; $verify -le 16 -and -not $onConfirmed; $verify++) {
                Start-Sleep -Milliseconds 500
                $verifyRadios = Await-WinRT ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]) 'GetRadiosAsync(verify On)'
                $verifyBt = @($verifyRadios | Where-Object { $_.Kind -eq 'Bluetooth' })
                if ($verifyBt.Count -eq 0) {
                    $verifyBt = @($initialBt)
                    Write-Output 'BT_VERIFY_USING_ORIGINAL_RADIO=1'
                }
                $onConfirmed = ($verifyBt.Count -gt 0) -and (@($verifyBt | Where-Object { [string]$_.State -ne 'On' }).Count -eq 0)
            }
        } catch {
            $onErrors += $_.Exception.Message
        }
        if (-not $onConfirmed -and $attempt -lt 3) { Start-Sleep -Milliseconds 750 }
    }

    $finalRadios = Await-WinRT ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]) 'GetRadiosAsync(final)'
    $finalBt = @($finalRadios | Where-Object { $_.Kind -eq 'Bluetooth' })
    if ($finalBt.Count -eq 0) {
        $finalBt = @($initialBt)
        Write-Output 'BT_FINAL_VERIFY_USING_ORIGINAL_RADIO=1'
    }
    $finalStates = @($finalBt | ForEach-Object { [string]$_.State }) -join ','
    Write-Output ('BT_FINAL_STATES=' + $finalStates)
    if ($finalBt.Count -gt 0 -and @($finalBt | Where-Object { [string]$_.State -ne 'On' }).Count -eq 0) {
        Write-Output 'BT_FINAL=ON'
        if ($offConfirmed) { Write-Output 'BT_CYCLE=OK' } else { Write-Output 'BT_CYCLE=ON_CONFIRMED_OFF_UNCONFIRMED' }
        if ($offErrors.Count -gt 0) { Write-Output ('BT_OFF_WARNINGS=' + ($offErrors -join ' | ')) }
        if ($onErrors.Count -gt 0) { Write-Output ('BT_ON_RETRY_WARNINGS=' + ($onErrors -join ' | ')) }
        exit 0
    }
    Write-Output 'BT_FINAL=OFF_UNCONFIRMED'
    throw ('Windows did not confirm Bluetooth ON. Final states=' + $finalStates + '; OFF errors=' + ($offErrors -join ' | ') + '; ON errors=' + ($onErrors -join ' | '))
}
catch {
    Write-Output ('BT_ERROR=' + $_.Exception.Message)
    exit 2
}
"""

        def done(code: int, out: str) -> None:
            self._bluetooth_cycle_in_progress = False
            lines = [line.strip() for line in (out or '').splitlines() if line.strip()]
            final_on = any(line == 'BT_FINAL=ON' for line in lines)
            cycle_ok = any(line == 'BT_CYCLE=OK' for line in lines)
            off_confirmed = any(line == 'BT_OFF_CONFIRMED=1' for line in lines)
            if final_on:
                self.last_bt = 'ON'
                self.feishin_error = ''
                if cycle_ok and code == 0:
                    log.info("Bluetooth OFF -> 1s wait -> ON handoff completed and verified (reason=%s)", reason)
                else:
                    log.warning(
                        "Bluetooth final ON state is confirmed; intermediate OFF confirmation or helper status was incomplete (reason=%s, off_confirmed=%s, exit=%s, output=%s)",
                        reason, off_confirmed, code, (out or '')[-1800:],
                    )
            else:
                self.last_bt = 'ERROR'
                detail = (out or f'PowerShell exit code {code}').strip()
                self.feishin_error = 'Bluetooth non réactivé : ' + (next((line.split('=', 1)[1] for line in lines if line.startswith('BT_ERROR=')), detail[-500:]))
                log.error("Bluetooth OFF/ON handoff failed (reason=%s, exit=%s, output=%s)", reason, code, detail[-1800:])

            self._bt_manual_override_until = time.monotonic() + 2.5
            try:
                if self.overlay_status_label is not None and self.overlay_status_label.winfo_exists():
                    self.overlay_status_label.configure(text=self._format_status_line())
                if self.overlay_page == 'bluetooth':
                    self._show_overlay_bluetooth()
                self._refresh_ds4windows_overlay_status()
                self._refresh_feishin_overlay()
            except tk.TclError:
                pass

            if getattr(self, "_ds4_user_disabled", False):
                self._ds4_enforce_off_until = time.monotonic() + 15.0
                if self._ds4windows_is_running():
                    self._stop_ds4windows(only_if_managed=False, reason="post-bt anti-autostart cleanup")
                self._enforce_ds4_stays_off_after_disable(int(getattr(self, "_ds4_off_watchdog_gen", 0)), 0)

            pending = getattr(self, '_pending_mode_launch_index', None)
            if pending is not None:
                self._pending_mode_launch_index = None
                log.info("Bluetooth handoff finished; waiting for DualSense HID reconnect before mode launch (index=%s)", pending)
                deadline = time.monotonic() + 4.5

                def _wait_pad_and_launch(idx=pending, wait_deadline=deadline) -> None:
                    if self._closed or self._exiting_to_desktop:
                        return
                    try:
                        self.pad.read()
                    except Exception:
                        pass
                    pad_ready = bool(self.pad.joy is not None and self.pad.joy.get_init())
                    if pad_ready or time.monotonic() >= wait_deadline:
                        log.info(
                            "Proceeding with mode launch (index=%s, pad_ready=%s, device=%s)",
                            idx, pad_ready, self.pad.device_name or "none",
                        )
                        try:
                            self.root.after(280, lambda mode_idx=idx: self._launch_mode_application(mode_idx)
                                            if not self._closed and not self._exiting_to_desktop else None)
                        except tk.TclError:
                            log.debug("Could not schedule pending mode launch after Bluetooth handoff", exc_info=True)
                        return
                    try:
                        self.root.after(250, lambda mode_idx=idx, d=wait_deadline: _wait_pad_and_launch(mode_idx, d))
                    except tk.TclError:
                        pass

                try:
                    self.root.after(300, lambda: _wait_pad_and_launch(pending, deadline))
                except tk.TclError:
                    log.debug("Could not schedule pad-reconnect wait after Bluetooth handoff", exc_info=True)

        self._refresh_ds4windows_overlay_status()
        self._run_ps_async(script, done)

    def _start_ds4windows(self, *, automatic: bool = False) -> bool:
        """Start DS4Windows only after an explicit WinBar ON request."""
        if automatic:
            log.warning("Ignoring automatic DS4Windows start; explicit WinBar ON is required")
            return False
        if self._closed or self._exiting_to_desktop:
            return False
        if self._ds4windows_starting:
            log.info("DS4Windows start already in progress")
            return True

        running = self._ds4windows_running_pids()
        if running:
            if automatic and self._active_mode == "pc":
                self.ds4windows_managed_for_pc = True
                self.ds4windows_pid = running[0]
                running_image = get_process_image_path(running[0])
                configured_or_found = _find_ds4windows_exe()
                self.ds4windows_exe_path = running_image or configured_or_found
                log.info(
                    "DS4Windows already active at PC MODE entry; adopted for this PC session (PIDs=%s, path=%s)",
                    running, self.ds4windows_exe_path,
                )
            elif self.ds4windows_started_by_winhub or self.ds4windows_managed_for_pc:
                log.info("DS4Windows is already running and remains managed by JENNALZHub (PIDs=%s)", running)
            else:
                log.info("DS4Windows is already running outside JENNALZHub (PIDs=%s); no automatic ownership change", running)
            self.ds4windows_last_error = ""
            self.ds4windows_config_missing = False
            # Even an already-running instance should not leave its main window
            # covering the desktop when the user explicitly opens the DS4 row.
            self._minimize_ds4windows_window(running)
            try:
                self.pad.set_hidapi_ps_enabled(True)
            except Exception:
                log.debug("Could not enable SDL HIDAPI PS mode for running DS4Windows", exc_info=True)
            self._refresh_ds4windows_overlay_status()
            return True

        exe = _find_ds4windows_exe()
        if not exe:
            self.ds4windows_config_missing = True
            self.ds4windows_last_error = "DS4Windows.exe n'est pas encore configuré."
            log.info("DS4Windows not configured; no automatic launch attempted (automatic=%s)", automatic)
            self._refresh_ds4windows_overlay_status()
            return False

        try:
            self._ds4windows_starting = True
            self.ds4windows_exe_path = exe
            self.ds4windows_config_missing = False
            try:
                self.pad.set_hidapi_ps_enabled(True)
            except Exception:
                log.debug("Could not enable SDL HIDAPI PS mode before DS4Windows launch", exc_info=True)
            tray_configured = _configure_ds4windows_start_minimized(exe)
            startupinfo = None
            if IS_WINDOWS and hasattr(subprocess, "STARTUPINFO"):
                try:
                    startupinfo = subprocess.STARTUPINFO()
                    startupinfo.dwFlags |= 0x00000001  # STARTF_USESHOWWINDOW
                    # Ask Windows not to show the first GUI window at all.
                    # DS4Windows may ignore this flag, so the HWND watcher below
                    # also hides any late-created top-level window.
                    startupinfo.wShowWindow = SW_HIDE
                except Exception:
                    startupinfo = None
                    log.debug("Could not build minimized DS4Windows STARTUPINFO", exc_info=True)
            self.ds4windows_process = subprocess.Popen(
                [exe],
                cwd=str(Path(exe).parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                startupinfo=startupinfo,
                creationflags=DETACHED_PROCESS_FLAGS | CREATE_NEW_PROCESS_GROUP_FLAGS,
            )
            self.ds4windows_pid = int(self.ds4windows_process.pid)
            self.ds4windows_started_by_winhub = True
            self.ds4windows_managed_for_pc = self._active_mode == "pc"
            self.ds4windows_last_error = ""
            log.info(
                "DS4Windows started by JENNALZHub (PID=%s, path=%s, automatic=%s, tray_configured=%s)",
                self.ds4windows_pid, exe, automatic, tray_configured,
            )
            self._refresh_ds4windows_overlay_status()
            # Start the visibility guard immediately. It runs outside Tk so the
            # 20 ms hide loop is not delayed by WinBar redraws or other callbacks.
            self._start_ds4windows_visibility_guard([self.ds4windows_pid])
            try:
                self.root.after(1200, self._finish_ds4windows_start_check)
                self.root.after(2500, self._refresh_controller_after_ds4_start)
            except tk.TclError:
                self._ds4windows_starting = False
            return True
        except Exception as exc:
            self._ds4windows_starting = False
            self.ds4windows_started_by_winhub = False
            self.ds4windows_managed_for_pc = False
            self.ds4windows_config_missing = False
            self.ds4windows_last_error = str(exc)
            log.exception("Could not start DS4Windows: %s", exe)
            self._refresh_ds4windows_overlay_status()
            return False

    def _start_ds4windows_visibility_guard(self, pids: list[int]) -> None:
        """Hide DS4Windows windows continuously while the target process lives.

        The worker uses only Win32 window/process APIs and never calls Tk. It
        checks roughly every 20 ms, so late-created WPF/WinForms windows are
        hidden immediately rather than waiting for a delayed Tk callback.
        Profiles.xml still requests Start Minimized so classic builds can create
        their tray icon as part of normal startup.
        """
        if not IS_WINDOWS or not pids:
            return

        try:
            self._ds4windows_visibility_stop.set()
        except Exception:
            pass
        stop_event = threading.Event()
        self._ds4windows_visibility_stop = stop_event
        pid_set = {int(pid) for pid in pids if pid}
        if not pid_set:
            return

        def worker() -> None:
            process_handles: dict[int, object] = {}
            try:
                # SYNCHRONIZE is sufficient to detect process exit without
                # repeatedly spawning tasklist.exe or polling through Tk.
                for pid in pid_set:
                    try:
                        handle = kernel32.OpenProcess(0x00100000, False, int(pid))
                        if handle:
                            process_handles[pid] = handle
                    except Exception:
                        log.debug("Could not open DS4Windows process handle PID=%s", pid, exc_info=True)

                if not process_handles:
                    log.warning("DS4Windows visibility guard could not open process handles (PIDs=%s)", sorted(pid_set))
                    return

                hidden_hwnds: set[int] = set()
                scans = 0
                while not stop_event.is_set():
                    alive_pids: set[int] = set()
                    for pid, handle in list(process_handles.items()):
                        try:
                            wait_result = int(kernel32.WaitForSingleObject(handle, 0))
                            if wait_result == 0x00000102:  # WAIT_TIMEOUT: process still alive
                                alive_pids.add(pid)
                            elif wait_result == 0x00000000:  # WAIT_OBJECT_0: process exited
                                pass
                            else:
                                # On an unexpected wait result, keep guarding
                                # instead of accidentally exposing a window.
                                alive_pids.add(pid)
                        except Exception:
                            alive_pids.add(pid)

                    if not alive_pids:
                        break

                    newly_hidden = 0

                    def enum_cb(hwnd, _lparam):
                        nonlocal newly_hidden
                        try:
                            owner_pid = get_window_pid(int(hwnd))
                            if owner_pid not in alive_pids or not user32.IsWindowVisible(hwnd):
                                return True
                            # SW_HIDE directly: do not animate/minimize to the
                            # taskbar, which was the visible flash users saw.
                            user32.ShowWindow(wintypes.HWND(hwnd), SW_HIDE)
                            if not user32.IsWindowVisible(hwnd):
                                newly_hidden += 1
                                hidden_hwnds.add(int(hwnd))
                        except Exception:
                            log.debug("Could not hide DS4Windows window during guard scan", exc_info=True)
                        return True

                    try:
                        user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
                    except Exception:
                        log.debug("DS4Windows visibility guard EnumWindows failed", exc_info=True)

                    scans += 1
                    if newly_hidden:
                        log.info(
                            "DS4Windows visibility guard hid %s visible window(s) (PIDs=%s, scan=%s)",
                            newly_hidden, sorted(alive_pids), scans,
                        )
                    stop_event.wait(0.02)

                log.info(
                    "DS4Windows visibility guard stopped (PIDs=%s, scans=%s, hidden_windows=%s)",
                    sorted(pid_set), scans if 'scans' in locals() else 0, len(hidden_hwnds),
                )
            except Exception:
                log.exception("DS4Windows visibility guard crashed (PIDs=%s)", sorted(pid_set))
            finally:
                for handle in process_handles.values():
                    try:
                        kernel32.CloseHandle(handle)
                    except Exception:
                        pass

        thread = threading.Thread(
            target=worker,
            name="WinHub-DS4-WindowGuard",
            daemon=True,
        )
        self._ds4windows_visibility_thread = thread
        thread.start()
        log.info("DS4Windows background visibility guard started (PIDs=%s)", sorted(pid_set))

    def _minimize_ds4windows_window(self, pids: list[int], attempt: int = 0) -> None:
        """Compatibility wrapper: install the background visibility guard once."""
        if attempt == 0:
            self._start_ds4windows_visibility_guard(pids)

    def _refresh_controller_after_ds4_start(self) -> None:
        if self._closed or self._exiting_to_desktop or not self._ds4windows_is_running():
            return
        try:
            if not getattr(self.pad, "_hidapi_ps_enabled", False):
                self.pad.set_hidapi_ps_enabled(True)
            else:
                self.pad.refresh_joystick()
                self.pad.sync_neutral_baseline()
        except Exception:
            log.debug("Delayed controller refresh after DS4Windows start failed", exc_info=True)

    def _finish_ds4windows_start_check(self) -> None:
        self._ds4windows_starting = False
        pids = self._ds4windows_running_pids()
        if pids:
            self.ds4windows_config_missing = False
            log.info("DS4Windows startup confirmed (PIDs=%s, managed=%s)", pids, self.ds4windows_started_by_winhub)
            # The early repeated HWND watcher was started immediately after
            # Popen; do not start a second overlapping watcher here.
            try:
                if not getattr(self.pad, "_hidapi_ps_enabled", False):
                    self.pad.set_hidapi_ps_enabled(True)
                else:
                    self.pad.refresh_joystick()
                    self.pad.sync_neutral_baseline()
                log.info(
                    "Controller visibility after DS4Windows start: device=%s, mapped=%s, PS=%s, devices=%s",
                    self.pad.device_name or "none",
                    self.pad.controller_mapped,
                    self.pad.ps_btn_idx,
                    len(getattr(self.pad, "devices", [])),
                )
            except Exception:
                log.debug("Could not inspect controller after DS4Windows startup", exc_info=True)
            self.ds4windows_last_error = ""
        else:
            process_code = None
            try:
                if self.ds4windows_process is not None:
                    process_code = self.ds4windows_process.poll()
            except Exception:
                pass
            self.ds4windows_last_error = (
                f"DS4Windows ne semble pas démarré (code={process_code}). Vérifie son installation."
            )
            self.ds4windows_config_missing = False
            self.ds4windows_started_by_winhub = False
            log.error("DS4Windows startup could not be confirmed: %s", self.ds4windows_last_error)
        self._refresh_ds4windows_overlay_status()

    def _stop_ds4windows(self, *, only_if_managed: bool = True, reason: str = "manual") -> bool:
        """Gracefully stop the JENNALZHub-managed DS4Windows instance, then force only its PID tree if needed."""
        pids = self._ds4windows_running_pids()
        tracked_pid = self.ds4windows_pid
        tracked_alive = False
        try:
            tracked_alive = bool(
                self.ds4windows_process is not None
                and self.ds4windows_process.poll() is None
                and tracked_pid
            )
        except Exception:
            log.debug("Could not poll tracked DS4Windows process", exc_info=True)
        if tracked_alive and tracked_pid not in pids:
            pids.append(int(tracked_pid))

        if not pids:
            self.ds4windows_started_by_winhub = False
            self.ds4windows_managed_for_pc = False
            self._ds4windows_starting = False
            self.ds4windows_pid = None
            self.ds4windows_process = None
            self.ds4windows_last_error = ""
            try:
                self._ds4windows_visibility_stop.set()
            except Exception:
                pass
            self._refresh_ds4windows_overlay_status()
            log.info("DS4Windows process tree is already stopped (reason=%s)", reason)
            # Preserve the exact user-requested OFF sequence even if DS4Windows
            # exited between the tile's running check and this stop request.
            if "toggle off" in reason.casefold():
                self._cycle_bluetooth_radio_after_ds4_stop(reason)
            return True

        if only_if_managed and not (self.ds4windows_started_by_winhub or self.ds4windows_managed_for_pc):
            log.info(
                "DS4Windows is externally managed; automatic mode switch will not close it (PIDs=%s, reason=%s)",
                pids, reason,
            )
            return False

        target_pids: list[int] = []
        if not only_if_managed:
            # This path is reached only after the user explicitly selects OFF in WinBar.
            target_pids = list(pids)
        else:
            expected = os.path.normcase(os.path.abspath(self.ds4windows_exe_path)) if self.ds4windows_exe_path else None
            for pid in pids:
                image_path = get_process_image_path(pid)
                if expected and image_path and os.path.normcase(os.path.abspath(image_path)) == expected:
                    target_pids.append(pid)
                elif self.ds4windows_pid == pid:
                    target_pids.append(pid)
            if not target_pids and self.ds4windows_pid:
                tracked_path = get_process_image_path(self.ds4windows_pid)
                if self.ds4windows_pid in pids and (
                    not expected or not tracked_path or os.path.normcase(os.path.abspath(tracked_path)) == expected
                ):
                    target_pids.append(self.ds4windows_pid)

        if not target_pids:
            log.warning("No DS4Windows PID matched the requested stop; refusing broad process termination (PIDs=%s)", pids)
            self.ds4windows_last_error = "Impossible d'identifier le processus DS4Windows à fermer."
            self._refresh_ds4windows_overlay_status()
            return False

        # Request graceful exit via WM_CLOSE to DS4Windows windows (without ever
        # spawning a fresh DS4Windows.exe -command shutdown process, which could
        # linger or start a duplicate instance if the target closed its IPC pipe).
        self._ds4windows_stopping = True
        self._refresh_ds4windows_overlay_status()
        stopped = False
        try:
            posted_close = 0
            if IS_WINDOWS and target_pids:
                target_pid_set = {int(pid) for pid in target_pids}
                ds4_hwnds: list[int] = []

                def enum_ds4_win(hwnd, _lparam):
                    try:
                        if get_window_pid(int(hwnd)) in target_pid_set:
                            ds4_hwnds.append(int(hwnd))
                    except Exception:
                        pass
                    return True

                try:
                    user32.EnumWindows(WNDENUMPROC(enum_ds4_win), 0)
                    for hwnd_val in ds4_hwnds:
                        if user32.PostMessageW(wintypes.HWND(hwnd_val), WM_CLOSE, 0, 0):
                            posted_close += 1
                    if posted_close:
                        log.info("Posted WM_CLOSE to %s DS4Windows window(s) (reason=%s)", posted_close, reason)
                except Exception:
                    log.debug("Could not enumerate DS4Windows windows for WM_CLOSE", exc_info=True)

            if posted_close:
                deadline = time.monotonic() + 0.7
                while time.monotonic() < deadline:
                    current = set(self._ds4windows_running_pids())
                    tracked_still_alive = False
                    try:
                        tracked_still_alive = bool(
                            self.ds4windows_process is not None
                            and self.ds4windows_pid in target_pids
                            and self.ds4windows_process.poll() is None
                        )
                    except Exception:
                        pass
                    if not (set(target_pids) & current) and not tracked_still_alive:
                        break
                    time.sleep(0.10)

            taskkill = find_executable(
                ["taskkill.exe", "taskkill"],
                [str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "taskkill.exe")],
            ) or "taskkill.exe"
            for kill_pass in range(1, 4):
                current_ds4_pids = set(self._ds4windows_running_pids())
                if not current_ds4_pids:
                    break
                if only_if_managed:
                    current_targets = sorted(current_ds4_pids.intersection(target_pids))
                else:
                    current_targets = sorted(current_ds4_pids)
                if not current_targets:
                    break
                for pid in current_targets:
                    try:
                        result = subprocess.run(
                            [taskkill, "/PID", str(pid), "/T", "/F"],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=6, creationflags=NO_WINDOW_FLAGS, check=False,
                        )
                        log.info(
                            "Forced DS4Windows process-tree close (PID=%s, pass=%s, exit=%s, reason=%s)",
                            pid, kill_pass, result.returncode, reason,
                        )
                        if result.returncode not in (0, 128):
                            log.warning("taskkill returned %s for DS4Windows PID=%s", result.returncode, pid)
                    except Exception:
                        log.exception("Could not stop DS4Windows PID=%s", pid)
                        if self.ds4windows_process is not None and self.ds4windows_pid == pid:
                            try:
                                self.ds4windows_process.terminate()
                                self.ds4windows_process.wait(timeout=3)
                            except Exception:
                                log.debug("Direct DS4Windows process terminate fallback failed", exc_info=True)
                time.sleep(0.20)

            if not only_if_managed and self._ds4windows_is_running():
                try:
                    subprocess.run(
                        [taskkill, "/IM", "DS4Windows.exe", "/T", "/F"],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        timeout=6, creationflags=NO_WINDOW_FLAGS, check=False,
                    )
                    time.sleep(0.20)
                except Exception:
                    log.debug("Image-name DS4Windows taskkill fallback failed", exc_info=True)

            self._ds4windows_starting = False
            self.ds4windows_process = None
            still_running = self._ds4windows_is_running()
            if still_running and not only_if_managed:
                log.warning(
                    "DS4Windows process(es) still detected after tree-termination passes: %s; Bluetooth reset will NOT start before DS4 is gone",
                    self._ds4windows_running_pids(),
                )
            if not still_running:
                try:
                    self._ds4windows_visibility_stop.set()
                except Exception:
                    pass
                self.ds4windows_started_by_winhub = False
                self.ds4windows_managed_for_pc = False
                self.ds4windows_pid = None
                self.ds4windows_last_error = ""
                log.info("DS4Windows stopped successfully (reason=%s)", reason)
                stopped = True
            else:
                self.ds4windows_last_error = "DS4Windows est toujours actif après la demande de fermeture."
                log.warning("DS4Windows remains running after stop request (reason=%s)", reason)
                stopped = False
        finally:
            self._ds4windows_stopping = False
            self._ds4_toggle_lock_until = max(float(getattr(self, "_ds4_toggle_lock_until", 0.0) or 0.0), time.monotonic() + 1.5)
        self._refresh_ds4windows_overlay_status()
        if stopped and any(token in reason.casefold() for token in ("toggle off", "tv/console mode", "retour hub")):
            # User-requested handoff: Bluetooth OFF briefly, then ON. Do not
            # attempt SDL subsystem quit/re-init; normal JOYDEVICEADDED events
            # will let DualSenseReader discover the physical pad again.
            self._cycle_bluetooth_radio_after_ds4_stop(reason)
        return stopped

    def _enforce_ds4_stays_off_after_disable(self, generation: int, check_index: int = 0) -> None:
        """Prevent stray DS4Windows autostart/relaunch right after user turned DS4Windows OFF."""
        if (
            self._closed or self._exiting_to_desktop
            or not getattr(self, "_ds4_user_disabled", False)
            or self._ds4windows_starting
            or generation != getattr(self, "_ds4_off_watchdog_gen", 0)
            or time.monotonic() >= float(getattr(self, "_ds4_enforce_off_until", 0.0) or 0.0)
        ):
            return
        if self._ds4windows_is_running() and not getattr(self, "_ds4windows_stopping", False):
            log.warning("Detected stray DS4Windows relaunch while disabled by user; terminating silently (check=%s)", check_index)
            self._stop_ds4windows(only_if_managed=False, reason="post-bt anti-autostart cleanup")
        delays = (900, 2000, 3500, 5500)
        if check_index < len(delays):
            try:
                self.root.after(
                    delays[check_index],
                    lambda g=generation, idx=check_index + 1: self._enforce_ds4_stays_off_after_disable(g, idx),
                )
            except tk.TclError:
                pass

    def _ds4windows_status_text(self) -> str:
        if getattr(self, "_ds4windows_stopping", False):
            return "ARRÊT…"
        if getattr(self, "_bluetooth_cycle_in_progress", False):
            return "RESET BT…"
        if self._ds4windows_starting:
            return "DÉMARRAGE…"
        if self._ds4windows_is_running():
            if self.ds4windows_started_by_winhub:
                return "ON · JENNALZHub"
            if self.ds4windows_managed_for_pc:
                return "ON · PC MODE"
            return "ON · MANUEL"
        if self.ds4windows_config_missing:
            return "NON CONFIGURÉ"
        if self.ds4windows_last_error:
            return "ERREUR"
        return "OFF"

    def _refresh_ds4windows_overlay_status(self) -> None:
        if not self._overlay_exists() or self.overlay_page != "main":
            return
        try:
            status = self._ds4windows_status_text()
            for index, item in enumerate(self.overlay_items):
                if item.get("title") != "DS4 ON / OFF":
                    continue
                item["sub"] = status
                is_on = status.startswith("ON")
                item["normal_bg"] = "#203B36" if is_on else "#26344D"
                item["active_bg"] = "#2E6657" if is_on else "#405D88"
                if item["btn"].winfo_exists():
                    prefix = "▶ " if index == self.overlay_selected else ""
                    suffix = " ◀" if index == self.overlay_selected else ""
                    item["btn"].configure(
                        text=f"{prefix}DS4 ON / OFF{suffix}\n{status}",
                        bg=item["active_bg"] if index == self.overlay_selected else item["normal_bg"],
                    )
                break
            if self.overlay_status_label is not None and self.overlay_status_label.winfo_exists():
                self.overlay_status_label.configure(text=self._format_status_line())
        except Exception:
            log.debug("Could not refresh DS4Windows quick-bar status", exc_info=True)

    def _toggle_ds4windows_from_overlay(self) -> None:
        now = time.monotonic()
        if (
            getattr(self, "_ds4windows_stopping", False)
            or self._ds4windows_starting
            or getattr(self, "_bluetooth_cycle_in_progress", False)
        ):
            log.info("DS4 WinBar toggle ignored while transition is already in progress")
            self._refresh_ds4windows_overlay_status()
            return
        if now < float(getattr(self, "_ds4_toggle_lock_until", 0.0) or 0.0):
            log.info("DS4 WinBar toggle ignored by cooldown lock")
            return
        log.info(
            "DS4 WinBar toggle requested (mode=%s, running=%s, configured_exe=%s, pid=%s)",
            self._active_mode, self._ds4windows_is_running(),
            self.ds4windows_exe_path or _find_ds4windows_exe(), self.ds4windows_pid,
        )
        if self._ds4windows_is_running():
            self._ds4_user_disabled = True
            self._ds4_off_watchdog_gen = int(getattr(self, "_ds4_off_watchdog_gen", 0)) + 1
            self._ds4_enforce_off_until = now + 22.0
            self._ds4_toggle_lock_until = now + 3.0
            self._stop_ds4windows(only_if_managed=False, reason="WinBar toggle OFF")
            if not getattr(self, "_bluetooth_cycle_in_progress", False) and self._ds4_user_disabled:
                self._enforce_ds4_stays_off_after_disable(self._ds4_off_watchdog_gen, 0)
            return

        exe = _find_ds4windows_exe()
        if not exe:
            self.ds4windows_config_missing = True
            self.ds4windows_last_error = "DS4Windows.exe n'est pas encore configuré."
            self._refresh_ds4windows_overlay_status()
            self._show_ds4windows_notice(
                "DS4WINDOWS NON CONFIGURÉ",
                "JENNALZHub ne trouve pas DS4Windows.exe.\n\nSélectionne le fichier DS4Windows.exe avec CONFIG DS4. JENNALZHub enregistrera automatiquement son chemin dans winhub_config.json.\n\nTu peux aussi laisser DS4Windows désactivé : cela ne bloque pas JENNALZHub.",
            )
            return

        self._ds4_user_disabled = False
        self._ds4_enforce_off_until = 0.0
        self._ds4_off_watchdog_gen = int(getattr(self, "_ds4_off_watchdog_gen", 0)) + 1
        self._ds4_toggle_lock_until = now + 1.5
        started = self._start_ds4windows(automatic=False)
        if not started and self.ds4windows_last_error:
            self._show_ds4windows_notice(
                "IMPOSSIBLE DE DÉMARRER DS4WINDOWS",
                self.ds4windows_last_error + "\n\nVérifie le fichier sélectionné ou choisis un autre DS4Windows.exe.",
            )

    def _show_ds4windows_notice(self, title: str, text: str) -> None:
        """Dedicated, spacious DS4 dialog with a real DS4 picker and a return button."""
        self.overlay_page = "ds4-notice"
        self._clear_overlay_body()
        if not self._overlay_exists() or self.overlay_body is None:
            return

        self._refresh_ui_scale(self.overlay_win)
        _, _, _, _, work_w, _ = _get_monitor_metrics(self.overlay_win)
        wrap = max(self._s(320), min(self._s(820), work_w - self._s(100)))
        self._register_overlay_label(
            tk.Label(
                self.overlay_body, text=self._t(title), bg="#0D1424", fg=TEXT,
                font=("Segoe UI", self._f(13, 10), "bold"), justify="center", wraplength=wrap,
            ),
            title,
        ).pack(fill="x", padx=self._s(24), pady=(self._s(14), self._s(6)))
        self._register_overlay_label(
            tk.Label(
                self.overlay_body, text=self._t(text), bg="#0D1424", fg=MUTED,
                font=("Segoe UI", self._f(10.5, 9)), justify="center", wraplength=wrap,
            ),
            text,
        ).pack(fill="x", padx=self._s(28), pady=(0, self._s(14)))

        buttons = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(buttons, 2, pady=(4, 14))
        self._add_overlay_button(
            buttons, "CONFIG DS4", "Choisir DS4Windows.exe", self._open_winhub_config,
            width=24, compact=False,
            normal_bg="#203B36", active_bg="#2E6657",
        )
        self._add_overlay_button(
            buttons, "RETOUR", "Barre rapide", self._show_overlay_main,
            width=24, compact=False,
            normal_bg="#232E42", active_bg="#384A69",
        )

        self._set_overlay_geometry(980, 390)
        self._highlight_overlay_btn()

    def _ds4_picker_is_open(self) -> bool:
        try:
            return self.ds4_picker_win is not None and bool(self.ds4_picker_win.winfo_exists())
        except tk.TclError:
            return False

    def _ds4_picker_refresh(self) -> None:
        if not self._ds4_picker_is_open() or self.ds4_picker_list is None:
            return
        listing = self.ds4_picker_list
        listing.delete(0, tk.END)
        self.ds4_picker_items = []
        current = self.ds4_picker_path
        if current is None:
            for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
                drive = Path(f"{letter}:\\")
                try:
                    if drive.is_dir():
                        self.ds4_picker_items.append({"label": f"[LECTEUR] {drive}", "path": drive, "kind": "dir"})
                except OSError:
                    continue
            home = Path.home()
            self.ds4_picker_items.insert(0, {"label": f"[UTILISATEUR] {home}", "path": home, "kind": "dir"})
            self.ds4_picker_path_label.configure(text=self._t("Ce PC — lecteurs et dossiers utilisateur"))
        else:
            self.ds4_picker_path_label.configure(text=str(current))
            parent = current.parent
            if parent != current:
                self.ds4_picker_items.append({"label": self._t("[..] Dossier précédent"), "path": parent, "kind": "parent"})
            try:
                entries = list(current.iterdir())
                folders = sorted((p for p in entries if p.is_dir()), key=lambda p: p.name.casefold())
                files = sorted((p for p in entries if p.is_file() and p.name.casefold().endswith(".exe")), key=lambda p: p.name.casefold())
                for item in folders:
                    self.ds4_picker_items.append({"label": f"[DOSSIER] {item.name}", "path": item, "kind": "dir"})
                for item in files:
                    self.ds4_picker_items.append({"label": f"[APPLICATION] {item.name}", "path": item, "kind": "file"})
            except (OSError, PermissionError) as exc:
                log.debug("DS4 file browser cannot list %s: %s", current, exc)
                self.ds4_picker_items.append({"label": self._t("[ACCÈS REFUSÉ]"), "path": current, "kind": "disabled"})
        for item in self.ds4_picker_items:
            listing.insert(tk.END, item["label"])
        if self.ds4_picker_items:
            self.ds4_picker_selected = min(max(self.ds4_picker_selected, 0), len(self.ds4_picker_items) - 1)
            listing.selection_clear(0, tk.END)
            listing.selection_set(self.ds4_picker_selected)
            listing.activate(self.ds4_picker_selected)
            listing.see(self.ds4_picker_selected)

    def _ds4_picker_mouse_select(self, _event=None) -> None:
        if self.ds4_picker_list is None:
            return
        selection = self.ds4_picker_list.curselection()
        if selection:
            self.ds4_picker_selected = int(selection[0])

    def _move_ds4_picker(self, delta: int) -> None:
        if not self.ds4_picker_items or self.ds4_picker_list is None:
            return
        self.ds4_picker_selected = (self.ds4_picker_selected + delta) % len(self.ds4_picker_items)
        self.ds4_picker_list.selection_clear(0, tk.END)
        self.ds4_picker_list.selection_set(self.ds4_picker_selected)
        self.ds4_picker_list.activate(self.ds4_picker_selected)
        self.ds4_picker_list.see(self.ds4_picker_selected)

    def _ds4_picker_parent(self) -> None:
        if not self._ds4_picker_is_open():
            return
        current = self.ds4_picker_path
        if current is None:
            self._close_ds4_picker()
            return
        parent = current.parent
        if parent == current:
            self.ds4_picker_path = None
        else:
            self.ds4_picker_path = parent
        self.ds4_picker_selected = 0
        self._ds4_picker_refresh()

    def _ds4_picker_open_selected(self) -> None:
        if not self._ds4_picker_is_open() or not self.ds4_picker_items:
            return
        try:
            item = self.ds4_picker_items[self.ds4_picker_selected]
            path = Path(item["path"])
            kind = item["kind"]
            if kind in ("dir", "parent"):
                self.ds4_picker_path = path
                self.ds4_picker_selected = 0
                self._ds4_picker_refresh()
                return
            if kind != "file":
                return
            if path.name.casefold() != "ds4windows.exe":
                self._show_messagebox(
                    "warning",
                    "JENNALZHub — Fichier DS4 incorrect",
                    "Sélectionne le fichier nommé exactement DS4Windows.exe.",
                    parent=self.ds4_picker_win,
                )
                return
            resolved = str(path.resolve())
            if not _save_winhub_config_value("ds4windows_exe", resolved):
                raise OSError("Impossible d'enregistrer ds4windows_exe dans winhub_config.json.")
            self.ds4windows_exe_path = resolved
            self.ds4windows_config_missing = False
            self.ds4windows_last_error = ""
            log.info("DS4Windows executable manually selected through controller browser: %s", resolved)
            self._close_ds4_picker()
            self._refresh_ds4windows_overlay_status()
        except Exception as exc:
            log.exception("DS4 controller file browser selection failed")
            self._show_messagebox("error", "JENNALZHub — Configuration DS4", str(exc), parent=self.ds4_picker_win or self.root)

    def _close_ds4_picker(self) -> None:
        win = self.ds4_picker_win
        shield_gen = self._engage_closing_focus_shield() if self._ds4_picker_is_open() else None
        self.ds4_picker_win = None
        self.ds4_picker_list = None
        self.ds4_picker_path_label = None
        self.ds4_picker_hint_label = None
        self.ds4_picker_items = []
        self.ds4_picker_path = None
        if win is not None:
            try:
                if win.winfo_exists():
                    win.destroy()
            except tk.TclError:
                pass
        self._sync_input_firewall_state()
        if (
            not self._closed and not self._exiting_to_desktop
            and self._overlay_exists() and self.overlay_win is not None
        ):
            def _restore_bar() -> None:
                if self._overlay_exists() and self.overlay_win is not None:
                    try:
                        self._raise_overlay(self.overlay_win, activate=True)
                        self._schedule_overlay_focus_guard(self.overlay_win, 120)
                    except Exception:
                        pass
            self._restore_target_after_input_release(None, fallback_callback=_restore_bar, shield_gen=shield_gen)
        elif shield_gen is not None:
            self._restore_target_after_input_release(None, shield_gen=shield_gen)

    def _open_winhub_config(self) -> None:
        """Open the controller-navigable DS4Windows executable picker."""
        if self._ds4_picker_is_open():
            try:
                self.ds4_picker_win.attributes("-topmost", True)
                self.ds4_picker_win.lift()
                if IS_WINDOWS:
                    bring_hwnd_to_front(top_level_hwnd(int(self.ds4_picker_win.winfo_id())))
                self.ds4_picker_win.focus_force()
                if self.ds4_picker_list is not None and self.ds4_picker_list.winfo_exists():
                    self.ds4_picker_list.focus_set()
            except tk.TclError:
                pass
            return
        self._build_ds4_picker_dialog()

    def _build_ds4_picker_dialog(self) -> None:
        """Build the actual browser window with clean z-order and 1-step navigation."""
        if self._ds4_picker_is_open():
            return
        config = _load_winhub_config()
        configured = config.get("ds4windows_exe", "")
        initial = None
        if isinstance(configured, str) and configured.strip():
            path = Path(os.path.expandvars(os.path.expanduser(configured.strip().strip('"'))))
            initial = path.parent if path.is_file() else (path if path.is_dir() else None)
        if initial is None:
            for candidate in (Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")), Path.home() / "Downloads", Path.home()):
                if candidate.is_dir():
                    initial = candidate
                    break
        self.ds4_picker_path = initial
        self.ds4_picker_selected = 0
        self._dir_hold = 0
        self._dir_repeat_at = 0.0

        # Ensure JENNALZBar yields z-order and focus cleanly while DS4 picker is active.
        if self._overlay_exists() and self.overlay_win is not None:
            try:
                self.overlay_win.attributes("-topmost", False)
            except tk.TclError:
                pass

        anchor = self.overlay_win if self._overlay_exists() else self.root
        self._refresh_ui_scale(anchor)
        _, _, work_left, work_top, work_w, work_h = _get_monitor_metrics(anchor)

        win = tk.Toplevel(self.root)
        self.ds4_picker_win = win
        win.withdraw()
        try:
            win.transient("")
        except tk.TclError:
            pass
        win.title(self._t("CHOISIR DS4WINDOWS.EXE"))
        win.configure(bg="#0D1424", cursor="none")
        win.attributes("-topmost", True)
        dlg_w = min(max(self._s(640), work_w - self._s(60)), self._s(920))
        dlg_h = min(max(self._s(460), work_h - self._s(60)), self._s(660))
        win.minsize(min(self._s(600), work_w - 40), min(self._s(420), work_h - 40))
        win.protocol("WM_DELETE_WINDOW", self._close_ds4_picker)

        header = tk.Frame(win, bg="#0D1424")
        header.pack(fill="x", padx=self._s(18), pady=(self._s(16), self._s(8)))
        tk.Label(
            header, text=self._t("CHOISIR DS4WINDOWS.EXE"),
            bg="#0D1424", fg=TEXT, font=("Segoe UI", self._f(16, 12), "bold"),
        ).pack(anchor="w")
        self.ds4_picker_path_label = tk.Label(
            header, text="", bg="#0D1424", fg=ACCENT,
            font=("Segoe UI", self._f(9.5, 8)), anchor="w",
        )
        self.ds4_picker_path_label.pack(fill="x", pady=(self._s(6), 0))
        body = tk.Frame(win, bg="#101B2D", highlightbackground="#344762", highlightthickness=1)
        body.pack(fill="both", expand=True, padx=self._s(18), pady=self._s(8))
        listing = tk.Listbox(
            body, bg="#101B2D", fg=TEXT, selectbackground="#294E76",
            selectforeground="#FFFFFF", activestyle="none", highlightthickness=0,
            borderwidth=0, font=("Segoe UI", self._f(12, 10)), cursor="none",
            selectmode=tk.SINGLE, exportselection=False,
        )
        listing.pack(fill="both", expand=True, padx=self._s(8), pady=self._s(8))
        self.ds4_picker_list = listing

        def _picker_up(_e=None):
            self._move_ds4_picker(-1)
            return "break"

        def _picker_down(_e=None):
            self._move_ds4_picker(1)
            return "break"

        def _picker_parent(_e=None):
            self._ds4_picker_parent()
            return "break"

        def _picker_open(_e=None):
            self._ds4_picker_open_selected()
            return "break"

        for target_widget in (win, listing):
            target_widget.bind("<Up>", _picker_up)
            target_widget.bind("<Down>", _picker_down)
            target_widget.bind("<Left>", _picker_parent)
            target_widget.bind("<Right>", _picker_open)
            target_widget.bind("<Return>", _picker_open)
            target_widget.bind("<KP_Enter>", _picker_open)
            target_widget.bind("<Escape>", _picker_parent)
            target_widget.bind("<BackSpace>", _picker_parent)

        footer = tk.Frame(win, bg="#0D1424")
        footer.pack(fill="x", padx=self._s(18), pady=(self._s(6), self._s(16)))
        picker_hint = self._t("↑ / ↓ : choisir   •   → : ouvrir   •   ← / ○ : dossier précédent   •   ✕ : sélectionner")
        self.ds4_picker_hint_label = tk.Label(
            footer, text=picker_hint, bg="#0D1424", fg=MUTED,
            font=("Segoe UI", self._f(9.5, 8), "bold"),
        )
        self.ds4_picker_hint_label.pack(anchor="w", pady=(0, self._s(9)))
        actions = tk.Frame(footer, bg="#0D1424")
        actions.pack(fill="x")
        btn_font = ("Segoe UI", self._f(9.5, 8), "bold")
        tk.Button(
            actions, text=self._t("SÉLECTIONNER / OUVRIR"), command=self._ds4_picker_open_selected,
            bg="#183D55", fg=TEXT, activebackground="#245A78", relief="flat",
            padx=self._s(18), pady=self._s(10), font=btn_font, takefocus=False,
        ).pack(side="left", padx=(0, self._s(8)))
        tk.Button(
            actions, text=self._t("RETOUR"), command=self._ds4_picker_parent,
            bg="#263348", fg=TEXT, activebackground="#3B506C", relief="flat",
            padx=self._s(18), pady=self._s(10), font=btn_font, takefocus=False,
        ).pack(side="left")
        tk.Button(
            actions, text=self._t("ANNULER"), command=self._close_ds4_picker,
            bg="#472B3C", fg=TEXT, activebackground="#684158", relief="flat",
            padx=self._s(18), pady=self._s(10), font=btn_font, takefocus=False,
        ).pack(side="right")

        self._ds4_picker_refresh()
        win.update_idletasks()
        x = work_left + max(0, (work_w - dlg_w) // 2)
        y = work_top + max(0, (work_h - dlg_h) // 2)
        win.geometry(f"{dlg_w}x{dlg_h}+{x}+{y}")
        win.deiconify()
        win.update_idletasks()
        win.attributes("-topmost", True)
        win.lift()
        if IS_WINDOWS:
            try:
                hwnd = top_level_hwnd(int(win.winfo_id())) or int(win.winfo_id())
                user32.SetWindowPos(
                    wintypes.HWND(hwnd), HWND_TOPMOST, 0, 0, 0, 0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
                )
                bring_hwnd_to_front(hwnd)
            except Exception:
                log.debug("Could not raise DS4 picker HWND", exc_info=True)
        win.focus_force()
        listing.focus_set()
        self._sync_input_firewall_state()
        log.info("Controller-friendly DS4 file browser opened at %s", self.ds4_picker_path)

    def _return_to_hub_from_pc(self) -> None:
        log.info(
            "RETOUR HUB requested (mode=%s, DS4 running=%s, DS4 owned=%s, pid=%s)",
            getattr(self, "_active_mode", "unknown"),
            self._ds4windows_is_running(),
            getattr(self, "ds4windows_started_by_winhub", False) or getattr(self, "ds4windows_managed_for_pc", False),
            getattr(self, "ds4windows_pid", None),
        )
        if self._closed or self._exiting_to_desktop or self._pc_mode_transitioning:
            return
        if self._active_mode != "pc":
            return
        self._cancel_focus_shield()
        self._ds4_user_disabled = True
        self._ds4_off_watchdog_gen = int(getattr(self, "_ds4_off_watchdog_gen", 0)) + 1
        self._ds4_enforce_off_until = time.monotonic() + 20.0
        # Guard against a duplicate/stale Tk Return event delivered while the
        # RETOUR HUB button is closing the overlay. This prevents a second native
        # activation from accidentally invoking the Wi-Fi tile.
        self._return_to_hub_guard_until = time.monotonic() + 2.0
        self._last_overlay_action_title = "RETOUR HUB"
        # Switch the mode state first. In the previous order the brightness
        # worker started while _pc_mode_ready was still True, allowing the guard
        # to keep treating the display as PC MODE during DS4 cleanup.
        self._pc_mode_ready = False
        self._active_mode = "hub"
        self._brightness_guard_wake.set()
        self._force_immersive_brightness_now("RETOUR HUB pressed — immersive mode already active")
        log.info("Returning from PC MODE desktop to JENNALZHub; Wi-Fi radio is intentionally untouched")
        # IMPORTANT: this transition must never call _toggle_wifi(),
        # _perform_wifi_toggle(), or WlanSetInterface. Only the dedicated Wi-Fi
        # tile is permitted to change the radio state.
        # User requirement: RETOUR HUB is a hard boundary for DS4Windows.
        # Close all DS4Windows.exe instances, even one that was already running
        # before JENNALZHub adopted it. No automatic start is permitted afterwards.
        try:
            stopped = self._stop_ds4windows(
                only_if_managed=False,
                reason="RETOUR HUB — force OFF before returning to JENNALZHub",
            )
            if not stopped or self._ds4windows_is_running():
                log.error("RETOUR HUB: DS4Windows remains active after the first shutdown pass; retrying exact image-name cleanup")
                for retry in range(3):
                    remaining = self._ds4windows_running_pids()
                    if not remaining:
                        break
                    taskkill = find_executable(
                        ["taskkill.exe", "taskkill"],
                        [str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "taskkill.exe")],
                    ) or "taskkill.exe"
                    for pid in remaining:
                        subprocess.run(
                            [taskkill, "/PID", str(pid), "/T", "/F"],
                            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            timeout=6, creationflags=NO_WINDOW_FLAGS, check=False,
                        )
                    time.sleep(0.2)
                if self._ds4windows_is_running():
                    log.error("RETOUR HUB: DS4Windows is still running after retries; PIDs=%s", self._ds4windows_running_pids())
                else:
                    log.info("RETOUR HUB: verified all DS4Windows processes exited")
        except Exception:
            log.exception("Could not completely stop DS4Windows while leaving PC MODE")
        finally:
            try:
                self._ds4windows_visibility_stop.set()
            except Exception:
                pass
            self.ds4windows_started_by_winhub = False
            self.ds4windows_managed_for_pc = False
            self.ds4windows_pid = None
            self.ds4windows_process = None
            self._ds4windows_starting = False
            self._refresh_ds4windows_overlay_status()
        self._cancel_pending_universal_osk()
        self._ds4_paused_by_universal_osk = False
        self._ds4_paused_by_universal_osk_exe = None
        if self._json_osk_is_open() and getattr(self, "json_osk_mode", "") == "universal":
            self._close_json_osk()
        self._close_overlay_without_focus_restore()
        hide_system_cursors()
        self._brightness_guard_wake.set()
        self._mode_focus_generation += 1
        self._launch_target_pids = set()
        self.launching_text = None
        self.launching_subtext = "Chargement en cours…"
        self._dir_hold = 0
        self._dir_repeat_at = 0.0
        try:
            hide_windows_desktop()
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            self.is_fullscreen = True
            self.root.geometry(f"{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}+0+0")
            self.root.attributes("-fullscreen", True)
            self.draw()
            self.root.update_idletasks()
            self._resume_background_music()
            # Reapply after the Hub surface is visible as well. This second
            # queued restore is serialized by _brightness_restore_lock and does
            # not require opening the Quick Bar or pressing PS.
            self._force_immersive_brightness_now("JENNALZHub surface visible after RETOUR HUB")
            self._brightness_guard_wake.set()
            if self.aurora_bg is not None and self._aurora_after_id is None:
                self._aurora_after_id = self.root.after(1, self._animate_aurora)
            self.root.after(120, self._bring_hub_to_front_now)
            self.root.after(1800, self._clear_hub_topmost)
        except tk.TclError:
            log.exception("Could not return from PC MODE to JENNALZHub")

    def _load_feishin_config(self) -> dict:
        defaults = {
            "remote_url": "ws://127.0.0.1:4333",
            "remote_username": "",
            "remote_password": "",
            "server_url": "",
            "server_username": "",
            "server_password": "",
            "feishin_exe": "",
        }
        try:
            if not self.feishin_config_path.exists():
                self.feishin_config_path.write_text(
                    json.dumps(defaults, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                return defaults
            loaded = json.loads(self.feishin_config_path.read_text(encoding="utf-8-sig"))
            if not isinstance(loaded, dict):
                raise ValueError("Config must contain a JSON object")
            try:
                self._feishin_config_mtime_ns = self.feishin_config_path.stat().st_mtime_ns
            except OSError:
                pass
            return {**defaults, **loaded}
        except Exception:
            log.exception("Could not load Feishin config")
            try:
                self.feishin_config_path.write_text(
                    json.dumps(defaults, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )
                self._feishin_config_mtime_ns = self.feishin_config_path.stat().st_mtime_ns
            except OSError:
                pass
            return defaults

    def _sync_feishin_config_from_disk(self) -> None:
        """Reload jennalz_feishin.json automatically if edited externally on disk."""
        try:
            if not self.feishin_config_path.is_file():
                return
            mtime_ns = self.feishin_config_path.stat().st_mtime_ns
        except OSError:
            return
        if mtime_ns == getattr(self, "_feishin_config_mtime_ns", None):
            return
        try:
            loaded = json.loads(self.feishin_config_path.read_text(encoding="utf-8-sig"))
            if not isinstance(loaded, dict):
                return
            defaults = {
                "remote_url": "ws://127.0.0.1:4333",
                "remote_username": "",
                "remote_password": "",
                "server_url": "",
                "server_username": "",
                "server_password": "",
                "feishin_exe": "",
            }
            new_cfg = {**defaults, **loaded}
            old_cfg = getattr(self, "feishin_config", {}) or {}
            self._feishin_config_mtime_ns = mtime_ns
            if new_cfg == old_cfg:
                return
            self.feishin_config = new_cfg
            self.subsonic = SubsonicClient(
                new_cfg.get("server_url", ""),
                new_cfg.get("server_username", ""),
                new_cfg.get("server_password", ""),
            )
            remote_changed = any(
                str(old_cfg.get(k, "") or "") != str(new_cfg.get(k, "") or "")
                for k in ("remote_url", "remote_username", "remote_password")
            )
            if remote_changed and hasattr(self, "feishin_remote") and self.feishin_remote is not None:
                self.feishin_remote.stop()
                self.feishin_ready = False
                self.feishin_connected = False
                self.feishin_remote = FeishinRemoteClient(
                    new_cfg.get("remote_url", "ws://127.0.0.1:4333"),
                    new_cfg.get("remote_username", ""),
                    new_cfg.get("remote_password", ""),
                )
                self.feishin_remote.start()
            log.info("Auto-reloaded updated jennalz_feishin.json from disk")
        except Exception:
            log.debug("Could not auto-reload jennalz_feishin.json", exc_info=True)

    @staticmethod
    def _get_running_feishin_pids() -> list[int]:
        return _get_running_pids("Feishin.exe")

    def _find_feishin_executable(self) -> str | None:
        configured = str(self.feishin_config.get("feishin_exe") or "").strip().strip('"')
        if configured:
            candidate = Path(os.path.expandvars(os.path.expanduser(configured)))
            if candidate.is_file():
                return str(candidate)
            log.warning("Configured Feishin executable does not exist: %s", candidate)

        local = os.environ.get("LOCALAPPDATA", "")
        program_files = os.environ.get("PROGRAMFILES", r"C:\Program Files")
        program_files_x86 = os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")
        fallbacks = [
            str(Path(local) / "Programs" / "Feishin" / "Feishin.exe") if local else "",
            str(Path(local) / "Feishin" / "Feishin.exe") if local else "",
            str(Path(program_files) / "Feishin" / "Feishin.exe"),
            str(Path(program_files_x86) / "Feishin" / "Feishin.exe"),
            r"C:\Program Files\Feishin\Feishin.exe",
            r"C:\Program Files (x86)\Feishin\Feishin.exe",
        ]
        found = find_executable(["Feishin.exe", "feishin.exe"], [p for p in fallbacks if p])
        if found:
            return found

        try:
            import winreg
            registry_paths = (
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Feishin.exe"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\Feishin.exe"),
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\App Paths\Feishin.exe"),
            )
            for hive, key_path in registry_paths:
                try:
                    with winreg.OpenKey(hive, key_path) as key:
                        value, _kind = winreg.QueryValueEx(key, "")
                    candidate = os.path.expandvars(str(value).strip().strip('"'))
                    if Path(candidate).is_file():
                        return candidate
                except OSError:
                    continue
        except Exception:
            log.debug("Feishin App Paths registry lookup unavailable", exc_info=True)
        return None

    def _configure_feishin_background_mode(self) -> Path:
        roaming = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
        candidates = [roaming / "Feishin" / "config.json", roaming / "feishin" / "config.json"]
        config_path = next((candidate for candidate in candidates if candidate.is_file()), candidates[0])
        config_path.parent.mkdir(parents=True, exist_ok=True)
        if config_path.is_file():
            data = json.loads(config_path.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError(f"Feishin settings file is not a JSON object: {config_path}")
        else:
            data = {}

        desired = {
            "window_enable_tray": True,
            "window_start_minimized": True,
            "window_minimize_to_tray": True,
        }
        changed = any(data.get(key) is not value for key, value in desired.items())
        if changed:
            if config_path.is_file():
                backup = config_path.with_suffix(config_path.suffix + ".winhub-backup")
                if not backup.exists():
                    backup.write_bytes(config_path.read_bytes())
            data.update(desired)
            temporary = config_path.with_suffix(config_path.suffix + ".winhub-tmp")
            temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(temporary, config_path)
            log.info("Enabled Feishin background/tray settings in %s", config_path)
        self.feishin_background_config_path = config_path
        return config_path

    def _ensure_feishin_background(self) -> None:
        if self.feishin_launching or self.feishin_closing or self._closed or self._exiting_to_desktop:
            return
        self.feishin_launching = True
        self.feishin_launch_error = ""
        self.feishin_connection_error = "Starting Feishin in the background…"
        self._refresh_feishin_overlay()

        def worker() -> None:
            process = None
            already_running = False
            try:
                running_pids = self._get_running_feishin_pids()
                if running_pids:
                    already_running = True
                    log.info("Feishin is already running (PIDs: %s)", running_pids)
                else:
                    executable = self._find_feishin_executable()
                    if not executable:
                        raise FileNotFoundError(
                            "Feishin.exe was not found. Set the full path in the 'feishin_exe' "
                            "field of jennalz_feishin.json, then select RECONNECT."
                        )
                    config_path = self._configure_feishin_background_mode()
                    process = subprocess.Popen(
                        [executable], cwd=str(Path(executable).parent),
                        close_fds=True, creationflags=NO_WINDOW_FLAGS,
                    )
                    log.info("Started Feishin minimized in tray: %s (PID %s; settings %s)",
                             executable, process.pid, config_path)
                result = {"ok": True, "process": process, "already_running": already_running}
            except Exception as exc:
                log.exception("Could not start Feishin in the background")
                result = {"ok": False, "error": str(exc)}
            try:
                if not self._closed and not self._exiting_to_desktop:
                    self.root.after(0, lambda data=result: self._feishin_background_started(data))
            except tk.TclError:
                pass

        threading.Thread(target=worker, name="WinHubStartFeishin", daemon=True).start()

    def _show_feishin_main_window(self) -> None:
        if not IS_WINDOWS:
            self.feishin_connection_error = "Opening the Feishin window is supported on Windows only."
            self._refresh_feishin_overlay()
            return

        pids = set(self._get_running_feishin_pids())
        if not pids:
            self.feishin_open_window_after_start = True
            self._ensure_feishin_background()
            return

        candidates: list[tuple[int, str]] = []

        def enum_feishin_windows(hwnd, _lparam):
            try:
                owner_pid = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner_pid))
                if int(owner_pid.value) not in pids:
                    return True
                hwnd_value = int(hwnd) if isinstance(hwnd, int) else int(getattr(hwnd, "value", 0) or 0)
                if hwnd_value and user32.IsWindow(wintypes.HWND(hwnd_value)):
                    title = get_window_title(hwnd_value)
                    candidates.append((hwnd_value, title))
            except Exception:
                log.debug("Could not inspect a Feishin window", exc_info=True)
            return True

        try:
            callback = WNDENUMPROC(enum_feishin_windows)
            user32.EnumWindows(callback, 0)
        except Exception:
            log.exception("Could not enumerate Feishin windows")

        if not candidates:
            self.feishin_connection_error = (
                "Feishin is running in the tray, but its main window was not found. "
                "Open Feishin from its notification-area icon once to enable Remote."
            )
            self._refresh_feishin_overlay()
            return

        candidates.sort(key=lambda item: ("feishin" not in item[1].casefold(), not bool(item[1])))
        hwnd_value, _title = candidates[0]
        bring_hwnd_to_front(hwnd_value)
        self.feishin_connection_error = (
            "Feishin window opened. One-time setup: Settings > Window > Remote > Enable. "
            "After saving, JENNALZHub can launch Feishin hidden in the tray."
        )
        self._refresh_feishin_overlay()

    def _open_feishin_window_or_launch(self) -> None:
        self.feishin_open_window_after_start = True
        self._ensure_feishin_background()

    def _feishin_background_started(self, result: dict) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        self.feishin_launching = False
        if not result.get("ok"):
            self.feishin_launch_error = str(result.get("error") or "Could not start Feishin")
            self.feishin_connection_error = self.feishin_launch_error
            log.error("Feishin startup: %s", self.feishin_launch_error)
            self._refresh_feishin_overlay()
            return

        process = result.get("process")
        if process is not None:
            self.feishin_process = process
            self.feishin_started_by_winhub = True
        elif not (self.feishin_process and self.feishin_process.poll() is None):
            self.feishin_started_by_winhub = False

        if result.get("already_running"):
            self.feishin_connection_error = "Feishin is already running; waiting for its Remote server…"
        else:
            self.feishin_connection_error = "Feishin started minimized to the system tray; connecting…"
        self._refresh_feishin_overlay()
        if self.feishin_open_window_after_start:
            self.feishin_open_window_after_start = False
            self.root.after(1400, self._show_feishin_main_window)

        if not self.feishin_ready:
            self.root.after(700, self._reconnect_feishin)

    def _close_feishin_from_music_bar(self) -> None:
        if self._overlay_exists():
            self.toggle_console_overlay(play_sound=False)
        self.feishin_closing = True
        self.feishin_ready = False
        self.feishin_connected = False
        self.feishin_connection_error = "Feishin is closing…"
        self.feishin_state = {
            "song": None, "status": "stopped", "position": 0,
            "volume": None, "shuffle": False, "repeat": "none",
        }

        def worker() -> None:
            error = ""
            try:
                pids = self._get_running_feishin_pids()
                if pids:
                    hwnds: list[int] = []
                    if IS_WINDOWS:
                        pid_set = set(pids)
                        def enum_feishin_windows(hwnd, _lparam):
                            try:
                                owner_pid = wintypes.DWORD()
                                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner_pid))
                                if int(owner_pid.value) in pid_set:
                                    hwnd_value = int(hwnd) if isinstance(hwnd, int) else int(getattr(hwnd, "value", 0) or 0)
                                    if hwnd_value:
                                        hwnds.append(hwnd_value)
                            except Exception:
                                pass
                            return True
                        callback = WNDENUMPROC(enum_feishin_windows)
                        user32.EnumWindows(callback, 0)
                        for hwnd_value in hwnds:
                            try:
                                user32.PostMessageW(wintypes.HWND(hwnd_value), WM_CLOSE, 0, 0)
                            except Exception:
                                log.debug("Could not post WM_CLOSE to Feishin window", exc_info=True)

                    deadline = time.monotonic() + 2.5
                    while time.monotonic() < deadline:
                        if not self._get_running_feishin_pids():
                            break
                        time.sleep(0.20)

                    remaining = self._get_running_feishin_pids()
                    if remaining:
                        for pid in remaining:
                            completed = subprocess.run(
                                ["taskkill.exe", "/PID", str(pid), "/T", "/F"],
                                capture_output=True, text=True, encoding="utf-8", errors="replace",
                                timeout=8, creationflags=NO_WINDOW_FLAGS,
                            )
                            if completed.returncode not in (0, 128):
                                log.warning("taskkill Feishin PID %s: %s", pid, (completed.stdout + completed.stderr).strip())
                elif self.feishin_process is not None and self.feishin_process.poll() is None:
                    self.feishin_process.terminate()
                    try:
                        self.feishin_process.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        self.feishin_process.kill()
                log.info("Feishin closed from the JENNALZHub music Quick Bar")
            except Exception as exc:
                error = str(exc)
                log.exception("Could not close Feishin from the Quick Bar")
            try:
                if not self._closed and not self._exiting_to_desktop:
                    self.root.after(0, lambda message=error: self._feishin_close_completed(message))
            except tk.TclError:
                pass

        threading.Thread(target=worker, name="WinHubCloseFeishin", daemon=True).start()

    def _feishin_close_completed(self, error: str = "") -> None:
        if self._closed or self._exiting_to_desktop:
            return
        self.feishin_closing = False
        self.feishin_process = None
        self.feishin_started_by_winhub = False
        if error:
            self.feishin_connection_error = f"Feishin close error: {error}"
            log.error(self.feishin_connection_error)
        else:
            self.feishin_connection_error = "Feishin was closed from JENNALZHub. It starts again when you open Musique."
        self._refresh_feishin_overlay()

    def _poll_feishin_events(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        try:
            while True:
                message = self.feishin_remote.events.get_nowait()
                self._handle_feishin_event(message)
        except queue.Empty:
            pass
        except Exception:
            log.exception("Feishin event polling failed")
        try:
            if not self._closed and not self._exiting_to_desktop:
                if self._overlay_exists():
                    self._refresh_feishin_overlay()
                self._feishin_poll_after_id = self.root.after(150, self._poll_feishin_events)
        except tk.TclError:
            pass

    def _handle_feishin_event(self, message: dict) -> None:
        event = message.get("event")
        data = message.get("data")
        if event == "connection":
            self.feishin_connected = bool((data or {}).get("connected"))
            if not self.feishin_connected:
                self.feishin_ready = False
                raw_error = self.feishin_launch_error or str(
                    (data or {}).get("error") or "Feishin Remote is not reachable"
                )
                raw_lower = raw_error.casefold()
                if any(token in raw_lower for token in ("10061", "connection refused", "actively refused")):
                    self.feishin_connection_error = (
                        "Feishin Remote is not listening. Open Feishin once, go to "
                        "Settings > Window > Remote, enable Remote, then return to JENNALZHub. "
                        "Next launches can stay hidden in the tray."
                    )
                elif "4004" in raw_lower or "authentication failed" in raw_lower or "invalid credentials" in raw_lower:
                    self.feishin_connection_error = (
                        "Feishin Remote authentication failed. Check remote_username and "
                        "remote_password in jennalz_feishin.json."
                    )
                else:
                    self.feishin_connection_error = raw_error
            else:
                self.feishin_connection_error = "WebSocket connected; waiting for Feishin authentication/player state…"
            return
        if event == "state" and isinstance(data, dict):
            self.feishin_state.update(data)
            self.feishin_connected = True
            self.feishin_ready = True
            self.feishin_connection_error = ""
            self.feishin_error = ""
            self._maybe_fetch_current_track_genre(self.feishin_state.get("song"))
        elif event == "song":
            self.feishin_state["song"] = data
            self._maybe_fetch_current_track_genre(data)
        elif event == "playback":
            self.feishin_state["status"] = data
        elif event == "position":
            try:
                self.feishin_state["position"] = float(data or 0)
                self.feishin_position_at = time.monotonic()
            except (TypeError, ValueError):
                pass
        elif event in ("volume", "shuffle", "repeat"):
            self.feishin_state[event] = data
        elif event == "error":
            self.feishin_error = str(data or "Feishin remote error")
            log.warning("Feishin remote error: %s", self.feishin_error)
        elif event == "operation-ack":
            ack = data or {}
            if ack.get("error"):
                self.feishin_error = str(ack["error"])
            else:
                self.feishin_error = "Feishin command accepted"
        elif event == "tracks-response":
            self._handle_feishin_list_response("tracks", data or {})
        elif event == "albums-response":
            self._handle_feishin_list_response("albums", data or {})
        elif event == "playlists-response":
            self._handle_feishin_list_response("playlists", data or {})

    @staticmethod
    def _normalise_genres(value) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            text = value.strip()
            return [text] if text else []
        if isinstance(value, dict):
            for key in ("name", "value", "title", "label"):
                candidate = value.get(key)
                if isinstance(candidate, str) and candidate.strip():
                    return [candidate.strip()]
            return []
        if isinstance(value, (list, tuple, set)):
            result: list[str] = []
            for entry in value:
                result.extend(WinHub._normalise_genres(entry))
            seen: set[str] = set()
            unique: list[str] = []
            for item in result:
                key = item.casefold()
                if key not in seen:
                    seen.add(key)
                    unique.append(item)
            return unique
        return []

    def _song_genres(self, song: dict) -> list[str]:
        for key in ("genres", "genre", "genreName", "genre_name"):
            values = self._normalise_genres(song.get(key))
            if values:
                return values
        song_id = str(song.get("id") or "")
        if song_id:
            return self._genre_lookup_cache.get(song_id, [])
        return []

    def _maybe_fetch_current_track_genre(self, song) -> None:
        if not isinstance(song, dict):
            return
        song_id = str(song.get("id") or "").strip()
        if not song_id or self._song_genres(song) or not self.subsonic.configured:
            return
        if self._genre_lookup_track_id == song_id:
            return
        self._genre_lookup_track_id = song_id
        self._run_subsonic_async(
            lambda sid=song_id: self.subsonic.get_song(sid),
            lambda metadata, error, sid=song_id: self._current_track_genre_loaded(sid, metadata, error),
        )

    def _current_track_genre_loaded(self, song_id: str, metadata, error) -> None:
        if error:
            log.info("Could not retrieve genre metadata for current track %s: %s", song_id, error)
            return
        if not isinstance(metadata, dict):
            return
        genres = self._normalise_genres(metadata.get("genres")) or self._normalise_genres(metadata.get("genre"))
        if not genres:
            return
        self._genre_lookup_cache[song_id] = genres
        current = self.feishin_state.get("song")
        if isinstance(current, dict) and str(current.get("id") or "") == song_id:
            if not self._normalise_genres(current.get("genres")) and not self._normalise_genres(current.get("genre")):
                current["genres"] = genres
            self._refresh_feishin_overlay()

    def _handle_feishin_list_response(self, kind: str, data: dict) -> None:
        request_id = str(data.get("requestId", ""))
        pending = self.feishin_pending_requests.pop(request_id, None)
        if pending is None:
            return
        pending_kind, start_index = pending
        if pending_kind != kind:
            return
        items = data.get("items") or []
        if kind == "tracks":
            if start_index == 0:
                self.feishin_browser_tracks = list(items)
            else:
                self.feishin_browser_tracks.extend(items)
            self._show_browser_list(
                f"ALL SONGS  •  {len(self.feishin_browser_tracks)} loaded",
                self.feishin_browser_tracks,
                self._play_browser_track,
                add_load_more=bool(data.get("hasMore")),
                load_more_command=lambda: self._request_feishin_tracks(len(self.feishin_browser_tracks)),
                item_label=self._track_label,
            )
        elif kind == "albums":
            if start_index == 0:
                self.feishin_browser_albums = list(items)
            else:
                self.feishin_browser_albums.extend(items)
            self._show_browser_list(
                f"ALBUMS  •  {len(self.feishin_browser_albums)} loaded",
                self.feishin_browser_albums,
                self._open_remote_album_actions,
                add_load_more=bool(data.get("hasMore")),
                load_more_command=lambda: self._request_feishin_albums(len(self.feishin_browser_albums)),
                item_label=lambda item: f"{item.get('name', 'Unknown album')}  —  {item.get('albumArtistName', '')}",
            )

    def _feishin_send(self, event: str, **fields) -> bool:
        if not self.feishin_ready:
            self.feishin_error = self.feishin_error or "Feishin Remote is not connected / authenticated"
            self._refresh_feishin_overlay()
            return False
        sent = self.feishin_remote.send_event(event, **fields)
        if not sent:
            self.feishin_ready = False
            self.feishin_error = "Feishin Remote is disconnected or not authenticated yet"
            self._refresh_feishin_overlay()
        return sent

    def _run_subsonic_async(self, work, callback) -> None:
        def worker() -> None:
            try:
                result = work()
                error = None
            except Exception as exc:
                result = None
                error = str(exc)
                log.warning("Subsonic operation failed: %s", error)
            try:
                if not self._closed and not self._exiting_to_desktop:
                    self.root.after(0, lambda r=result, e=error: callback(r, e))
            except tk.TclError:
                pass
        threading.Thread(target=worker, name="WinHubLibraryRequest", daemon=True).start()

    def _open_feishin_config(self) -> None:
        """Open a throwaway JENNALZ-named JSON draft in maximized Notepad."""
        try:
            if not self.feishin_config_path.exists():
                self._load_feishin_config()
            self.feishin_editor_return_context = {
                "mode": self._active_mode,
                "overlay": self._overlay_exists(),
                "page": self.overlay_page if self._overlay_exists() else "main",
            }
            if self._overlay_exists():
                self._close_overlay_without_focus_restore()

            draft_dir = WINHUB_RUNTIME_DIR / "editor-drafts"
            draft_dir.mkdir(parents=True, exist_ok=True)
            draft = draft_dir / f"JENNALZHub_Feishin_Config_EDIT_{uuid.uuid4().hex[:8]}.json"
            shutil.copy2(self.feishin_config_path, draft)
            self.feishin_editor_draft_path = draft
            self.feishin_notepad_path = draft
            self.json_osk_status = ""

            if self._active_mode != "pc":
                hide_windows_desktop()
            try:
                if self.root.winfo_exists():
                    self.root.attributes("-topmost", False)
                    if IS_WINDOWS:
                        root_hwnd = top_level_hwnd(int(self.root.winfo_id()))
                        if root_hwnd:
                            user32.SetWindowPos(
                                wintypes.HWND(root_hwnd), HWND_NOTOPMOST, 0, 0, 0, 0,
                                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                            )
            except tk.TclError:
                pass
            notepad = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "notepad.exe"
            if not notepad.is_file():
                notepad = Path(shutil.which("notepad.exe") or "notepad.exe")
            notepad_startupinfo = None
            if IS_WINDOWS:
                try:
                    notepad_startupinfo = subprocess.STARTUPINFO()
                    notepad_startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    notepad_startupinfo.wShowWindow = 3  # SW_MAXIMIZE
                except Exception:
                    notepad_startupinfo = None
            proc = subprocess.Popen(
                [str(notepad), str(draft)], cwd=str(draft_dir),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                close_fds=True, startupinfo=notepad_startupinfo,
                creationflags=DETACHED_PROCESS_FLAGS | CREATE_NEW_PROCESS_GROUP_FLAGS,
            )
            self.feishin_notepad_pid = int(proc.pid)
            log.info("Opened maximized JENNALZ Feishin JSON draft in Notepad (PID=%s, file=%s)", proc.pid, draft)
            self.root.after(220, self._focus_feishin_notepad)
            self.root.after(650, self._focus_feishin_notepad)
            self.root.after(900, self._show_json_osk)
        except Exception as exc:
            log.exception("Could not open Feishin JSON editor")
            self._show_messagebox("error", "JENNALZHub · FEISHIN", f"Impossible d'ouvrir le fichier JSON :\n{exc}", parent=self.root)

    def _find_feishin_notepad_hwnd(self) -> int | None:
        if not IS_WINDOWS or not self.feishin_notepad_path:
            return None
        target = self.feishin_notepad_path.name.casefold()
        target_stem = self.feishin_notepad_path.stem.casefold()
        found: list[int] = []
        fallback_notepad: list[int] = []

        def enum_cb(hwnd, _lparam):
            try:
                value = int(hwnd) if isinstance(hwnd, int) else int(getattr(hwnd, "value", 0) or 0)
                if not value or not _hwnd_is_visible(value):
                    return True
                title = get_window_title(value).casefold()
                if target in title or (target_stem and target_stem in title):
                    found.append(value)
                    return False
                if self.feishin_notepad_pid and get_window_pid(value) == self.feishin_notepad_pid:
                    found.append(value)
                    return False
                cls_name = get_window_class(value).casefold()
                if cls_name == "notepad":
                    if "jennalzhub_feishin_config_edit" in title:
                        found.append(value)
                        return False
                    fallback_notepad.append(value)
            except Exception:
                pass
            return True
        try:
            user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        except Exception:
            log.debug("Notepad window enumeration failed", exc_info=True)
        if found:
            return found[0]
        return fallback_notepad[0] if fallback_notepad else None

    def _focus_feishin_notepad(self, attempt: int = 0) -> None:
        """Place the unique JENNALZ JSON draft on its monitor and maximize it in front."""
        hwnd = self._find_feishin_notepad_hwnd()
        if hwnd:
            if IS_WINDOWS:
                try:
                    target_pid = get_window_pid(hwnd)
                    if target_pid:
                        try:
                            user32.AllowSetForegroundWindow(wintypes.DWORD(target_pid))
                        except Exception:
                            pass
                    # Use the monitor containing this exact draft window. This fixes
                    # Notepad reopening partly outside the visible work area after a
                    # previous multi-monitor/off-screen placement.
                    class MONITORINFO(ctypes.Structure):
                        _fields_ = [
                            ("cbSize", wintypes.DWORD),
                            ("rcMonitor", wintypes.RECT),
                            ("rcWork", wintypes.RECT),
                            ("dwFlags", wintypes.DWORD),
                        ]
                    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
                    user32.MonitorFromWindow.restype = ctypes.c_void_p
                    user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
                    user32.GetMonitorInfoW.restype = wintypes.BOOL
                    monitor = user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)  # MONITOR_DEFAULTTONEAREST
                    info = MONITORINFO()
                    info.cbSize = ctypes.sizeof(MONITORINFO)
                    if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                        rect = info.rcWork
                        user32.SetWindowPos(
                            wintypes.HWND(hwnd), HWND_TOP,
                            rect.left, rect.top,
                            max(640, rect.right - rect.left),
                            max(480, rect.bottom - rect.top),
                            SWP_SHOWWINDOW,
                        )
                    user32.ShowWindow(wintypes.HWND(hwnd), SW_MAXIMIZE)
                    user32.BringWindowToTop(wintypes.HWND(hwnd))
                except Exception:
                    log.debug("Could not maximize/raise Notepad; continuing with foreground activation", exc_info=True)
            bring_hwnd_to_front(hwnd)
            foreground = top_level_hwnd(get_foreground_window())
            if foreground == top_level_hwnd(hwnd):
                log.info("JENNALZ Feishin JSON Notepad is maximized/foreground (HWND=%s, attempt=%s)", hwnd, attempt + 1)
                return
            log.debug("Notepad found but not foreground yet (HWND=%s, attempt=%s)", hwnd, attempt + 1)
        else:
            log.debug("JENNALZ Feishin JSON Notepad window not found yet (attempt=%s)", attempt + 1)
        if attempt < 12 and not self._closed and not self._exiting_to_desktop:
            try:
                self.root.after(220, lambda next_attempt=attempt + 1: self._focus_feishin_notepad(next_attempt))
            except tk.TclError:
                pass

    def _json_osk_is_open(self) -> bool:
        try:
            return self.json_osk_win is not None and bool(self.json_osk_win.winfo_exists())
        except tk.TclError:
            return False


    def _cancel_json_osk_guard(self) -> None:
        after_id = getattr(self, "_json_osk_guard_after_id", None)
        self._json_osk_guard_after_id = None
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except tk.TclError:
                pass

    def _schedule_json_osk_guard(self, delay_ms: int = 450) -> None:
        self._cancel_json_osk_guard()
        if not self._json_osk_is_open() or self._closed or self._exiting_to_desktop:
            return
        try:
            self._json_osk_guard_after_id = self.root.after(max(150, int(delay_ms)), self._keep_json_osk_topmost)
        except tk.TclError:
            self._json_osk_guard_after_id = None

    def _apply_osk_noactivate_styles(self, win: tk.Toplevel) -> int:
        """Apply WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW to the real top-level OSK HWND."""
        hwnd = top_level_hwnd(int(win.winfo_id())) or int(win.winfo_id())
        if not hwnd:
            return 0
        try:
            get_long = getattr(user32, "GetWindowLongPtrW", None) or user32.GetWindowLongW
            set_long = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
            get_long.argtypes = [wintypes.HWND, ctypes.c_int]
            get_long.restype = ctypes.c_ssize_t
            set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
            set_long.restype = ctypes.c_ssize_t
            style = int(get_long(wintypes.HWND(hwnd), -20))
            set_long(wintypes.HWND(hwnd), -20, style | 0x08000000 | 0x00000080)
        except Exception:
            log.debug("Could not update extended styles on controller OSK HWND=%s", hwnd, exc_info=True)
        return hwnd

    def _keep_json_osk_topmost(self) -> None:
        self._json_osk_guard_after_id = None
        if not self._json_osk_is_open() or self._closed or self._exiting_to_desktop:
            return
        win = self.json_osk_win
        try:
            if win is not None and win.winfo_exists():
                if not win.winfo_viewable():
                    win.deiconify()
                    win.update_idletasks()
                win.attributes("-topmost", True)
                if IS_WINDOWS:
                    hwnd = self._apply_osk_noactivate_styles(win)
                    if hwnd:
                        user32.ShowWindow(wintypes.HWND(hwnd), 4)
                        user32.SetWindowPos(
                            wintypes.HWND(hwnd), HWND_TOPMOST, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
                        )
        except Exception:
            log.debug("Controller OSK topmost keep-alive failed", exc_info=True)
        self._schedule_json_osk_guard(450)

    def _show_json_osk(self, mode: str = "feishin", target_hwnd: int | None = None) -> None:
        """Show the integrated controller keyboard cleanly in foreground without stealing focus."""
        if self._json_osk_is_open():
            log.warning("Controller OSK request ignored because another OSK window is already open (mode=%s)", getattr(self, "json_osk_mode", "unknown"))
            return
        mode = "universal" if mode == "universal" else "feishin"
        self.json_osk_mode = mode
        self.json_osk_target_hwnd = int(target_hwnd) if target_hwnd else None
        if mode == "feishin":
            self._focus_feishin_notepad()
        elif self.json_osk_target_hwnd and _hwnd_is_valid(self.json_osk_target_hwnd):
            target = int(top_level_hwnd(self.json_osk_target_hwnd) or self.json_osk_target_hwnd)
            foreground = int(top_level_hwnd(get_foreground_window()) or get_foreground_window() or 0)
            if foreground != target:
                bring_hwnd_to_front(target)

        self.json_osk_shift = False
        self.json_osk_status = ""
        self.json_osk_symbols = False
        if mode == "universal":
            self.json_osk_alpha_rows = [
                ["ENTER", "CLOSE"], list("1234567890"), list("qwertyuiop"),
                list("asdfghjkl"), list("zxcvbnm"),
                ["SHIFT", "SYM", "_", "-", ".", "/", ":", "@", "SPACE"],
                ["BACK", "TAB", "←", "→", "↑", "↓"],
            ]
            self.json_osk_symbol_rows = [
                ["ENTER", "CLOSE"], list("!?#$%&*+="),
                ["|", "\\", ";", "<", ">", ",", "^", "`", "~"],
                ["{", "}", "[", "]", '"', "'", "(", ")"],
                ["SYM", "SPACE", "BACK", "TAB", "ENTER", "←", "→", "↑", "↓"],
            ]
        else:
            self.json_osk_alpha_rows = [
                ["ENTER_SAVE", "ESCAPE_DISCARD"], list("1234567890"), list("qwertyuiop"),
                list("asdfghjkl"), list("zxcvbnm"),
                ["SHIFT", "SYM", "_", "-", ".", "/", ":", "@", "SPACE"],
                ["BACK", "TAB", "←", "→", "↑", "↓"],
            ]
            self.json_osk_symbol_rows = [
                ["ENTER_SAVE", "ESCAPE_DISCARD"], list("!?#$%&*+="),
                ["|", "\\", ";", "<", ">", ",", "^", "`", "~"],
                ["{", "}", "[", "]", '"', "'", "(", ")"],
                ["SYM", "SPACE", "BACK", "TAB", "ENTER", "←", "→", "↑", "↓"],
            ]
        self.json_osk_rows = self.json_osk_alpha_rows
        self.json_osk_row = 2
        self.json_osk_col = 0

        self._refresh_ui_scale(self.root)
        _, _, work_left, work_top, work_w, work_h = _get_monitor_metrics(self.root)
        win = tk.Toplevel(self.root)
        self.json_osk_win = win
        win.withdraw()
        try:
            win.transient("")
        except tk.TclError:
            pass
        win.overrideredirect(True)
        win.configure(bg="#0C1424", cursor="none")
        win.attributes("-topmost", True)
        width = min(self._s(1240), max(self._s(740), work_w - self._s(36)))
        height = min(self._s(395), max(self._s(300), int(work_h * 0.36)))
        x = work_left + max(0, (work_w - width) // 2)
        y = work_top + max(0, work_h - height - self._s(12))
        win.geometry(f"{width}x{height}+{x}+{y}")
        canvas = tk.Canvas(win, bg="#0C1424", highlightthickness=0, bd=0, takefocus=False, cursor="none")
        canvas.pack(fill="both", expand=True)
        self.json_osk_canvas = canvas
        canvas.bind("<Configure>", lambda _event: self._draw_json_osk())
        win.protocol("WM_DELETE_WINDOW", self._close_json_osk if mode == "universal" else self._discard_feishin_json_and_close)
        win.update_idletasks()

        if IS_WINDOWS:
            try:
                self._apply_osk_noactivate_styles(win)
                win.deiconify()
                win.update_idletasks()
                hwnd = self._apply_osk_noactivate_styles(win)
                if hwnd:
                    user32.ShowWindow(wintypes.HWND(hwnd), 4)  # SW_SHOWNOACTIVATE
                    user32.SetWindowPos(
                        wintypes.HWND(hwnd), HWND_TOPMOST, x, y, width, height,
                        SWP_NOACTIVATE | SWP_SHOWWINDOW,
                    )
            except Exception:
                log.exception("Could not apply WS_EX_NOACTIVATE to controller OSK; falling back to deiconify")
                win.deiconify()
        else:
            win.deiconify()

        self._draw_json_osk()
        try:
            win.update()
        except tk.TclError:
            pass
        if mode == "feishin":
            self._focus_feishin_notepad()
            self.root.after(140, self._focus_feishin_notepad)
        else:
            self._verify_universal_osk_target()
            self.root.after(140, self._verify_universal_osk_target)
        self.root.after(260, self._ensure_json_osk_visible)
        self._schedule_json_osk_guard(450)
        self._sync_input_firewall_state()
        log.info("Controller OSK opened: mode=%s, target_hwnd=%s, bounds=%sx%s+%s+%s",
                 mode, self.json_osk_target_hwnd, width, height, x, y)

    def _verify_universal_osk_target(self) -> None:
        if not self._json_osk_is_open() or getattr(self, "json_osk_mode", "") != "universal":
            return
        foreground = top_level_hwnd(get_foreground_window())
        own = self._own_window_hwnds()
        if (not foreground or foreground in own) and self.json_osk_target_hwnd and _hwnd_is_valid(self.json_osk_target_hwnd):
            bring_hwnd_to_front(top_level_hwnd(self.json_osk_target_hwnd) or self.json_osk_target_hwnd)
        self._draw_json_osk()

    def _ensure_json_osk_visible(self) -> None:
        """Recover the integrated keyboard HWND without activating it or stealing text focus."""
        win = self.json_osk_win
        if win is None:
            return
        try:
            if not win.winfo_exists():
                return
            if not win.winfo_viewable():
                win.deiconify()
            win.update_idletasks()
            mode = getattr(self, "json_osk_mode", "feishin")
            win.attributes("-topmost", True)
            if IS_WINDOWS:
                hwnd = self._apply_osk_noactivate_styles(win)
                if hwnd:
                    user32.ShowWindow(wintypes.HWND(hwnd), 4)
                    user32.SetWindowPos(
                        wintypes.HWND(hwnd), HWND_TOPMOST, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
                    )
            if mode == "feishin":
                self._focus_feishin_notepad()
            else:
                self._verify_universal_osk_target()
            self._draw_json_osk()
            log.info("Controller OSK visibility verified (visible=%s, mode=%s)",
                     bool(win.winfo_viewable()), mode)
        except Exception:
            log.exception("Could not restore controller OSK visibility")

    def _json_osk_layout(self, width: int, height: int) -> tuple[float, float, float, float, float]:
        row_count = max(1, len(self.json_osk_rows))
        top = float(self._s(58))
        footer_reserve = float(self._s(34))
        gap_y = float(max(3, self._s(5)))
        gap_x = float(max(3, self._s(6)))
        usable_h = max(float(self._s(140)), float(height) - top - footer_reserve)
        row_h = min(float(self._s(52)), max(float(self._s(26)), (usable_h - (row_count - 1) * gap_y) / row_count))
        margin_x = float(self._s(44))
        return top, row_h, gap_x, gap_y, margin_x

    def _draw_json_osk(self) -> None:
        if not self._json_osk_is_open() or self.json_osk_canvas is None:
            return
        canvas = self.json_osk_canvas
        canvas.delete("all")
        width = max(self._s(740), canvas.winfo_width())
        height = max(self._s(300), canvas.winfo_height())
        mode = getattr(self, "json_osk_mode", "feishin")
        title = "JENNALZHub · CLAVIER MANETTE"
        hint = (
            "D-PAD / STICK : NAVIGUER   •   ✕ : TAPER   •   □ : EFFACER   •   △ : ESPACE   •   START : ENTRÉE   •   ○ : FERMER"
            if mode == "universal" else
            "D-PAD : NAVIGUER   •   ✕ : TAPER   •   ○ : IGNORER + FERMER"
        )
        canvas.create_rectangle(self._s(12), self._s(8), width - self._s(12), self._s(50),
                                fill="#111E33", outline="#263B5B", width=1)
        canvas.create_text(self._s(28), self._s(29), anchor="w", text=self._t(title),
                           fill=TEXT, font=("Segoe UI", self._f(13, 10), "bold"))
        canvas.create_text(width - self._s(28), self._s(29), anchor="e", text=self._t(hint),
                           fill=ACCENT, font=("Segoe UI", self._f(8.5 if mode == "universal" else 9.0, 7), "bold"))

        top, row_h, gap_x, gap_y, margin_x = self._json_osk_layout(width, height)
        for row_idx, keys in enumerate(self.json_osk_rows):
            count = len(keys)
            key_w = (width - margin_x - max(0, count - 1) * gap_x) / count
            used_w = count * key_w + max(0, count - 1) * gap_x
            row_x = (width - used_w) / 2
            y1 = top + row_idx * (row_h + gap_y)
            for col_idx, key in enumerate(keys):
                x1 = row_x + col_idx * (key_w + gap_x)
                x2 = x1 + key_w
                y2 = y1 + row_h
                selected = row_idx == self.json_osk_row and col_idx == self.json_osk_col
                if mode == "universal":
                    is_action_key = key in ("ENTER", "CLOSE")
                    base_fill = "#245A52" if key == "ENTER" else "#653149"
                else:
                    is_action_key = key in ("ENTER_SAVE", "ESCAPE_DISCARD")
                    base_fill = "#245A52" if key == "ENTER_SAVE" else "#653149"
                fill = base_fill if is_action_key else ("#284F76" if selected else "#17263C")
                if selected:
                    fill = ("#347A70" if key in ("ENTER_SAVE", "ENTER") else
                            "#85415D" if key in ("ESCAPE_DISCARD", "CLOSE") else "#284F76")
                outline = "#9DD9FF" if selected else "#344967"
                canvas.create_rectangle(x1, y1, x2, y2, fill=fill, outline=outline, width=2 if selected else 1)
                display_key = key.upper() if self.json_osk_shift and len(key) == 1 and key.isalpha() else key
                labels = {
                    "SPACE": self._t("ESPACE"), "BACK": "⌫", "CLOSE": self._t("FERMER"),
                    "ENTER": "ENTER", "ENTER_SAVE": self._t("ENTER\nSAUVER + FERMER"),
                    "ESCAPE_DISCARD": self._t("ESCAPE\nIGNORER + FERMER"),
                    "SHIFT": "SHIFT ↑" if self.json_osk_shift else "SHIFT",
                    "SYM": "ABC" if self.json_osk_symbols else "SYM",
                }
                label = labels.get(key, display_key)
                base_pt = 8.0 if len(label) > 13 else (9.0 if len(label) > 8 else 11.0)
                canvas.create_text(
                    (x1 + x2) / 2, (y1 + y2) / 2, text=label,
                    width=max(self._s(40), key_w - self._s(10)), justify="center",
                    fill=TEXT, font=("Segoe UI", self._f(base_pt, 8), "bold"),
                )
        footer = self.json_osk_status or (
            self._t("Saisie envoyée vers la fenêtre active ; le clavier ne prend pas le focus.")
            if mode == "universal" else
            self._t("Notepad garde le focus texte : les touches sont envoyées au document JSON.")
        )
        canvas.create_text(self._s(22), height - self._s(10), anchor="sw", text=footer,
                           fill="#F0B7A8" if self.json_osk_status else MUTED,
                           font=("Segoe UI", self._f(9.0, 8)))

    def _json_osk_mouse_click(self, event) -> None:
        if not self._json_osk_is_open() or self.json_osk_canvas is None:
            return
        canvas = self.json_osk_canvas
        width = max(self._s(740), canvas.winfo_width())
        height = max(self._s(300), canvas.winfo_height())
        top, row_h, gap_x, gap_y, margin_x = self._json_osk_layout(width, height)
        for row_idx, keys in enumerate(self.json_osk_rows):
            count = len(keys)
            key_w = (width - margin_x - max(0, count - 1) * gap_x) / count
            used_w = count * key_w + max(0, count - 1) * gap_x
            row_x = (width - used_w) / 2
            y1 = top + row_idx * (row_h + gap_y)
            if not (y1 <= event.y <= y1 + row_h):
                continue
            col = int((event.x - row_x) // (key_w + gap_x))
            if 0 <= col < count:
                self.json_osk_row, self.json_osk_col = row_idx, col
                self._draw_json_osk()
                self._activate_json_osk_key()
            return

    def _move_json_osk(self, direction: int) -> None:
        if not self.json_osk_rows:
            return
        if direction in (-1, 1):
            row = self.json_osk_rows[self.json_osk_row]
            self.json_osk_col = (self.json_osk_col + (-1 if direction == -1 else 1)) % len(row)
        elif direction in (-2, 2):
            self.json_osk_row = (self.json_osk_row + (-1 if direction == -2 else 1)) % len(self.json_osk_rows)
            self.json_osk_col = min(self.json_osk_col, len(self.json_osk_rows[self.json_osk_row]) - 1)
        self._draw_json_osk()


    def _activate_json_osk_key(self) -> None:
        if not self._json_osk_is_open() or not self.json_osk_rows:
            return
        key = self.json_osk_rows[self.json_osk_row][self.json_osk_col]
        if key == "SHIFT":
            self.json_osk_shift = not self.json_osk_shift
            self._draw_json_osk()
            return
        if key == "SYM":
            self.json_osk_symbols = not self.json_osk_symbols
            self.json_osk_rows = self.json_osk_symbol_rows if self.json_osk_symbols else self.json_osk_alpha_rows
            self.json_osk_row = min(self.json_osk_row, len(self.json_osk_rows) - 1)
            self.json_osk_col = min(self.json_osk_col, len(self.json_osk_rows[self.json_osk_row]) - 1)
            self._draw_json_osk()
            return

        mode = getattr(self, "json_osk_mode", "feishin")
        if mode == "universal":
            if key == "CLOSE":
                log.info("Universal controller OSK closed by on-screen CLOSE")
                self._close_json_osk()
                return
            special_vk = {"BACK": VK_BACK, "TAB": VK_TAB, "ENTER": VK_RETURN,
                          "SPACE": VK_SPACE, "←": VK_LEFT, "→": VK_RIGHT,
                          "↑": VK_UP, "↓": VK_DOWN}
            if key in special_vk:
                self._send_universal_osk_key(virtual_key=special_vk[key], action_name=key)
                if key == "ENTER":
                    log.info("Universal controller OSK submitted & closed by ENTER")
                    self._close_json_osk()
                return
            shifted_symbols = {
                "1": "!", "2": "@", "3": "#", "4": "$", "5": "%",
                "6": "^", "7": "&", "8": "*", "9": "(", "0": ")",
                "-": "_", "=": "+", "[": "{", "]": "}", "\\": "|",
                ";": ":", "'": '"', ",": "<", ".": ">", "/": "?", "`": "~",
            }
            value = key
            if self.json_osk_shift and len(key) == 1 and key.isalpha():
                value = key.upper()
                self.json_osk_shift = False
                self._draw_json_osk()
            elif self.json_osk_shift and len(key) == 1 and not self.json_osk_symbols:
                value = shifted_symbols.get(key, key)
                self.json_osk_shift = False
                self._draw_json_osk()
            self._send_universal_osk_key(text=value, action_name="character")
            return

        if key == "ENTER_SAVE":
            self._save_feishin_json_and_close()
            return
        if key == "ESCAPE_DISCARD":
            self._discard_feishin_json_and_close()
            return
        if not self._focus_feishin_notepad_for_input():
            self.json_osk_status = self._t("Notepad n'est pas au premier plan ; saisie suspendue.")
            self._draw_json_osk()
            log.warning("Feishin OSK input blocked because Notepad is not foreground")
            return
        special_vk = {"BACK": VK_BACK, "TAB": VK_TAB, "ENTER": VK_RETURN,
                      "←": VK_LEFT, "→": VK_RIGHT, "↑": VK_UP, "↓": VK_DOWN}
        if key == "SPACE":
            send_key_press(VK_SPACE, extra_info=JENNALZ_OSK_EXTRA_INFO)
        elif key in special_vk:
            send_key_press(special_vk[key], extra_info=JENNALZ_OSK_EXTRA_INFO)
        else:
            shifted_symbols = {
                "1": "!", "2": "@", "3": "#", "4": "$", "5": "%",
                "6": "^", "7": "&", "8": "*", "9": "(", "0": ")",
                "-": "_", "=": "+", "[": "{", "]": "}", "\\": "|",
                ";": ":", "'": '"', ",": "<", ".": ">", "/": "?", "`": "~",
            }
            if self.json_osk_shift and len(key) == 1 and key.isalpha():
                value = key.upper()
                self.json_osk_shift = False
                self._draw_json_osk()
            elif self.json_osk_shift and len(key) == 1 and not self.json_osk_symbols:
                value = shifted_symbols.get(key, key)
                self.json_osk_shift = False
                self._draw_json_osk()
            else:
                value = key
            send_unicode_text(value, extra_info=JENNALZ_OSK_EXTRA_INFO)
            log.debug("Feishin controller OSK typed %r", value)

    def _focus_feishin_notepad_for_input(self) -> bool:
        hwnd = self._find_feishin_notepad_hwnd()
        if not hwnd:
            return False
        try:
            user32.ShowWindow(wintypes.HWND(hwnd), 3)
        except Exception:
            pass
        foreground = top_level_hwnd(get_foreground_window())
        if foreground != hwnd:
            bring_hwnd_to_front(hwnd)
            time.sleep(0.04)
        return top_level_hwnd(get_foreground_window()) == hwnd

    def _save_feishin_json_and_close(self) -> None:
        if not self._focus_feishin_notepad_for_input():
            self.json_osk_status = self._t("Notepad est introuvable ; impossible d'enregistrer.")
            self._draw_json_osk()
            return
        sent = send_key_combo((0x11, ord("S")), extra_info=JENNALZ_OSK_EXTRA_INFO)
        log.info("Save requested for JENNALZ Feishin JSON draft (sent=%s)", sent)
        self.json_osk_status = self._t("ENREGISTREMENT DU JSON…")
        self._draw_json_osk()
        self.root.after(500, self._commit_feishin_json_draft)

    def _commit_feishin_json_draft(self) -> None:
        draft = self.feishin_editor_draft_path
        if not draft or not draft.is_file():
            self.json_osk_status = "Draft file not found; original config was not changed."
            self._draw_json_osk()
            return
        try:
            data = json.loads(draft.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict):
                raise ValueError("The JSON root must be an object.")
            temp = self.feishin_config_path.with_suffix(self.feishin_config_path.suffix + ".tmp")
            temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            os.replace(temp, self.feishin_config_path)
            self.feishin_config = data
            self.json_osk_status = self._t("SAUVEGARDÉ. FERMETURE…")
            log.info("JENNALZ Feishin configuration committed atomically from draft %s", draft)
            self._reconnect_feishin()
            self._close_notepad_after_saved_draft()
        except Exception as exc:
            self.json_osk_status = f"{self._t('Fichier JSON invalide — non enregistré')}: {str(exc)[:100]}"
            self._draw_json_osk()
            log.exception("Could not validate/commit Feishin JSON draft")

    def _close_notepad_after_saved_draft(self) -> None:
        if self._focus_feishin_notepad_for_input():
            # On Windows 11 tabbed Notepad, Ctrl+W closes only the draft tab;
            # on classic Notepad (still open after 150ms), fall back to Alt+F4.
            send_key_combo((0x11, ord("W")), extra_info=JENNALZ_OSK_EXTRA_INFO)
            def _fallback_alt_f4() -> None:
                if self._find_feishin_notepad_hwnd() and self._focus_feishin_notepad_for_input():
                    send_key_combo((0x12, 0x73), extra_info=JENNALZ_OSK_EXTRA_INFO)
            self.root.after(150, _fallback_alt_f4)
        self.root.after(340, self._finish_json_osk_close, 0)

    def _discard_feishin_json_and_close(self) -> None:
        """Discard edits in the temporary draft, dismissing Notepad's native prompt safely."""
        if not self._json_osk_is_open() and not self.feishin_editor_draft_path:
            return
        if self._focus_feishin_notepad_for_input():
            send_key_combo((0x11, ord("W")), extra_info=JENNALZ_OSK_EXTRA_INFO)
            def _fallback_alt_f4_discard() -> None:
                if self._find_feishin_notepad_hwnd() and self._focus_feishin_notepad_for_input():
                    send_key_combo((0x12, 0x73), extra_info=JENNALZ_OSK_EXTRA_INFO)
            self.root.after(140, _fallback_alt_f4_discard)
        self.json_osk_status = "Discarding draft…"
        self._draw_json_osk()
        self.root.after(280, self._click_notepad_discard_prompt, 0)

    def _click_notepad_discard_prompt(self, attempt: int = 0) -> None:
        """Click the localized Notepad 'Don't Save' button without affecting other dialogs."""
        if not IS_WINDOWS:
            self._finish_json_osk_close()
            return
        clicked = False
        notepad_pid = 0
        main_hwnd = self._find_feishin_notepad_hwnd()
        if main_hwnd:
            notepad_pid = get_window_pid(main_hwnd)
        targets = {int(self.feishin_notepad_pid or 0), int(notepad_pid or 0)} - {0}

        def enum_child(hwnd, _lparam):
            nonlocal clicked
            if clicked:
                return False
            try:
                owner = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if targets and int(owner.value) not in targets:
                    return True
                buf = ctypes.create_unicode_buffer(256)
                user32.GetWindowTextW(hwnd, buf, len(buf))
                label = buf.value.casefold().replace("&", "").strip()
                if any(token in label for token in ("ne pas enregistrer", "ne pas sauvegarder", "don't save", "discard", "ne pas conserver")):
                    user32.SendMessageW(hwnd, 0x00F5, 0, 0)  # BM_CLICK
                    clicked = True
                    log.info("Clicked localized Notepad discard button: %s", buf.value)
                    return False
            except Exception:
                pass
            return True

        def enum_window(hwnd, _lparam):
            if clicked:
                return False
            try:
                owner = wintypes.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if targets and int(owner.value) not in targets:
                    return True
                class_buf = ctypes.create_unicode_buffer(128)
                user32.GetClassNameW(hwnd, class_buf, len(class_buf))
                title = get_window_title(int(hwnd)).casefold()
                if class_buf.value == "#32770" or any(token in title for token in ("notepad", "bloc-notes", "bloc notes")):
                    user32.EnumChildWindows(hwnd, WNDENUMPROC(enum_child), 0)
            except Exception:
                pass
            return not clicked

        try:
            user32.EnumWindows(WNDENUMPROC(enum_window), 0)
        except Exception:
            log.debug("Notepad discard dialog enumeration failed", exc_info=True)
        if clicked:
            self.root.after(250, self._finish_json_osk_close, 0)
            return

        # Newer Notepad builds can expose the save prompt through UI Automation
        # instead of classic Win32 child buttons. Invoke only a discard button
        # belonging to the Notepad PID that opened this unique draft.
        target_pid = notepad_pid or int(self.feishin_notepad_pid or 0)
        if attempt == 3 and target_pid and self._invoke_notepad_discard_uia(target_pid):
            self.root.after(250, self._finish_json_osk_close, 0)
            return

        if self._find_feishin_notepad_hwnd() is None:
            self._finish_json_osk_close()
            return
        if attempt < 8:
            self.root.after(180, self._click_notepad_discard_prompt, attempt + 1)
            return
        # Do not terminate a shared Windows 11 Notepad process: it may contain
        # unrelated user tabs. Keep the temporary draft isolated and leave the
        # controller OSK visible with a clear retry state instead of risking data loss.
        self.json_osk_status = self._t("Impossible de fermer Notepad sans risquer les autres onglets. Réessaie DISCARD+CLOSE.")
        self._draw_json_osk()
        log.error("Notepad discard prompt was not accessible through Win32/UIA; refusing to kill a potentially shared Notepad process")

    def _invoke_notepad_discard_uia(self, process_id: int) -> bool:
        """Invoke the localized Notepad discard button for one PID via UI Automation."""
        if not IS_WINDOWS or not process_id:
            return False
        script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$targetPid = [int]$env:JENNALZ_NOTEPAD_PID
$draftName = [string]$env:JENNALZ_DRAFT_NAME
$root = [System.Windows.Automation.AutomationElement]::RootElement
$windows = $root.FindAll([System.Windows.Automation.TreeScope]::Children,
    [System.Windows.Automation.Condition]::TrueCondition)
$labels = @('ne pas enregistrer','ne pas sauvegarder','ne pas conserver',"don't save",'discard')
foreach ($window in $windows) {
    try {
        $elements = $window.FindAll([System.Windows.Automation.TreeScope]::Descendants,
            [System.Windows.Automation.Condition]::TrueCondition)
        $names = @()
        foreach ($element in $elements) {
            try { $names += ([string]$element.Current.Name).ToLowerInvariant() } catch { }
        }
        $windowName = ''
        try { $windowName = ([string]$window.Current.Name).ToLowerInvariant() } catch { }
        $sameProcess = $false
        try { $sameProcess = ([int]$window.Current.ProcessId -eq $targetPid) } catch { }
        $mentionsDraft = -not [string]::IsNullOrWhiteSpace($draftName) -and
            (($windowName -like "*$($draftName.ToLowerInvariant())*") -or
             (($names -join ' ') -like "*$($draftName.ToLowerInvariant())*"))
        if (-not ($sameProcess -or $mentionsDraft)) { continue }
        foreach ($element in $elements) {
            try {
                $name = ([string]$element.Current.Name).Trim().ToLowerInvariant().Replace('&','')
                $isDiscard = $false
                foreach ($label in $labels) { if ($name.Contains($label)) { $isDiscard = $true; break } }
                if (-not $isDiscard) { continue }
                try {
                    $pattern = $element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
                    $pattern.Invoke()
                } catch {
                    $legacy = $element.GetCurrentPattern([System.Windows.Automation.LegacyIAccessiblePattern]::Pattern)
                    $legacy.DoDefaultAction()
                }
                Write-Output 'JENNALZ_DISCARD_INVOKED'
                exit 0
            } catch { }
        }
    } catch { }
}
exit 2
"""
        try:
            result = subprocess.run(
                ["powershell.exe", "-STA", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden",
                 "-ExecutionPolicy", "Bypass", "-Command", script],
                env={**os.environ,
                     "JENNALZ_NOTEPAD_PID": str(int(process_id)),
                     "JENNALZ_DRAFT_NAME": self.feishin_editor_draft_path.name if self.feishin_editor_draft_path else ""},
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=3.0, creationflags=NO_WINDOW_FLAGS, check=False,
            )
            success = result.returncode == 0 and "JENNALZ_DISCARD_INVOKED" in result.stdout
            if success:
                log.info("Notepad discard prompt invoked through UI Automation (PID=%s)", process_id)
            else:
                log.debug("Notepad UIA discard did not match a dialog button (PID=%s, code=%s)", process_id, result.returncode)
            return success
        except Exception:
            log.debug("Notepad UIA discard helper failed (PID=%s)", process_id, exc_info=True)
            return False

    def _json_osk_close_notepad(self) -> None:
        """Compatibility alias: SAVE+CLOSE commits the validated JSON draft."""
        self._save_feishin_json_and_close()

    def _finish_json_osk_close(self, attempt: int = 0) -> None:
        """Wait for Notepad to close; never discard the draft while its window remains."""
        notepad_hwnd = self._find_feishin_notepad_hwnd()
        if notepad_hwnd and attempt < 15:
            self.root.after(200, self._finish_json_osk_close, attempt + 1)
            return
        if notepad_hwnd:
            # Keep the OSK and its unique draft alive. A native Notepad prompt may
            # still be waiting for user input; cleaning up here would strand the
            # dialog and make the next attempt harder. Never kill a shared modern
            # Notepad process because it may own unrelated user tabs.
            self.json_osk_status = self._t("Notepad ne s'est pas fermé. Ferme la boîte de dialogue puis réessaie FERMER.")
            self._draw_json_osk()
            log.error(
                "Notepad window remains after close polling (HWND=%s); preserving draft and controller OSK",
                notepad_hwnd,
            )
            return
        draft = self.feishin_editor_draft_path
        if draft:
            try:
                draft.unlink(missing_ok=True)
            except OSError:
                log.debug("Could not remove Feishin JSON editor draft %s", draft, exc_info=True)
        self.feishin_editor_draft_path = None
        self.feishin_notepad_path = None
        self.feishin_notepad_pid = 0
        self._close_json_osk()
        context = self.feishin_editor_return_context or {}
        self.feishin_editor_return_context = {}
        try:
            if self._closed or self._exiting_to_desktop:
                return
            if context.get("overlay"):
                if not self._overlay_exists():
                    self.toggle_console_overlay(play_sound=False)
                if context.get("page") == "music" and self._overlay_exists():
                    self._show_overlay_music()
                elif context.get("page") == "bluetooth" and self._overlay_exists():
                    self._show_overlay_bluetooth()
                elif context.get("page") == "main" and self._overlay_exists():
                    self._show_overlay_main()
            elif context.get("mode") == "hub":
                self.root.deiconify()
                self.root.attributes("-topmost", True)
                self.root.after(100, self._bring_hub_to_front_now)
                self.root.after(1800, self._clear_hub_topmost)
        except tk.TclError:
            log.debug("Could not restore the editor calling context", exc_info=True)


    def _resume_ds4_after_universal_osk(self, exe_override: str | None = None, attempt: int = 0) -> None:
        """Re-enable DS4Windows after closing the PC Mode controller keyboard if OSK paused it."""
        if self._closed or self._exiting_to_desktop or self._active_mode != "pc":
            return
        if getattr(self, "_bluetooth_cycle_in_progress", False) or getattr(self, "_ds4windows_stopping", False):
            if attempt < 28:
                try:
                    self.root.after(250, lambda ex=exe_override, idx=attempt + 1: self._resume_ds4_after_universal_osk(ex, idx))
                except tk.TclError:
                    pass
            return
        self._ds4_user_disabled = False
        self._ds4_enforce_off_until = 0.0
        self._ds4_off_watchdog_gen = int(getattr(self, "_ds4_off_watchdog_gen", 0)) + 1
        self._ds4_toggle_lock_until = 0.0
        if exe_override and not self.ds4windows_exe_path:
            self.ds4windows_exe_path = exe_override
        log.info("Resuming DS4Windows after closing PC Mode controller keyboard (exe=%s)", self.ds4windows_exe_path)
        self._start_ds4windows(automatic=False)

    def _close_json_osk(self) -> None:
        """Close integrated OSK; universal mode returns focus to its captured application."""
        self._cancel_json_osk_guard()
        win = self.json_osk_win
        mode = getattr(self, "json_osk_mode", "feishin")
        target = getattr(self, "json_osk_target_hwnd", None)
        rearm_ds4 = (mode == "universal" and bool(getattr(self, "_ds4_paused_by_universal_osk", False)))
        paused_ds4_exe = getattr(self, "_ds4_paused_by_universal_osk_exe", None)
        if mode == "universal":
            self._ds4_paused_by_universal_osk = False
            self._ds4_paused_by_universal_osk_exe = None
        shield_gen = None
        if mode == "universal" and not self._closed and not self._exiting_to_desktop:
            shield_gen = self._engage_closing_focus_shield()
        self.json_osk_win = None
        self.json_osk_canvas = None
        self.json_osk_rows = []
        self.json_osk_alpha_rows = []
        self.json_osk_symbol_rows = []
        self.json_osk_row = 0
        self.json_osk_col = 0
        self.json_osk_shift = False
        self.json_osk_symbols = False
        self.json_osk_mode = "feishin"
        self.json_osk_target_hwnd = None
        if win is not None:
            try:
                if win.winfo_exists():
                    win.destroy()
            except tk.TclError:
                pass
        self._sync_input_firewall_state()
        if shield_gen is not None:
            valid_target = int(top_level_hwnd(target) or target) if (target and _hwnd_is_valid(target)) else None
            self._restore_target_after_input_release(
                valid_target,
                use_focus_input=False,
                after_callback=(
                    (lambda ex=paused_ds4_exe: self._resume_ds4_after_universal_osk(ex, 0))
                    if rearm_ds4 else None
                ),
                shield_gen=shield_gen,
            )
        elif rearm_ds4 and not self._closed and not self._exiting_to_desktop:
            self._resume_ds4_after_universal_osk(paused_ds4_exe, 0)
        log.info("Controller on-screen keyboard closed (previous mode=%s, target_hwnd=%s, rearm_ds4=%s)",
                 mode, target, rearm_ds4)

    def _reconnect_feishin(self) -> None:
        try:
            if not self.feishin_config_path.exists():
                self._load_feishin_config()
            loaded = json.loads(self.feishin_config_path.read_text(encoding="utf-8-sig"))
            if not isinstance(loaded, dict):
                raise ValueError("jennalz_feishin.json must contain a JSON object")
            try:
                self._feishin_config_mtime_ns = self.feishin_config_path.stat().st_mtime_ns
            except OSError:
                pass
            defaults = {
                "remote_url": "ws://127.0.0.1:4333",
                "remote_username": "",
                "remote_password": "",
                "server_url": "",
                "server_username": "",
                "server_password": "",
                "feishin_exe": "",
            }
            self.feishin_config = {**defaults, **loaded}
            old_remote = getattr(self, "feishin_remote", None)
            if old_remote is not None:
                old_remote.stop()
            self.feishin_ready = False
            self.feishin_connected = False
            self.feishin_connection_error = f"Reconnecting to {self.feishin_config.get('remote_url', '')}…"
            self.feishin_error = ""
            self.feishin_remote = FeishinRemoteClient(
                self.feishin_config.get("remote_url", "ws://127.0.0.1:4333"),
                self.feishin_config.get("remote_username", ""),
                self.feishin_config.get("remote_password", ""),
            )
            self.subsonic = SubsonicClient(
                self.feishin_config.get("server_url", ""),
                self.feishin_config.get("server_username", ""),
                self.feishin_config.get("server_password", ""),
            )
            self.feishin_remote.start()
            log.info("Reloaded Feishin config and restarted Remote connection (%s)", self.feishin_config.get("remote_url"))
        except Exception as exc:
            self.feishin_ready = False
            self.feishin_connected = False
            self.feishin_connection_error = f"Config error: {exc}"
            log.exception("Could not reload Feishin configuration")
        self._refresh_feishin_overlay()


    def _set_overlay_geometry(self, width: int, height: int) -> None:
        """Fit JENNALZBar to the active monitor work area with DPI/resolution-aware sizing."""
        if not self._overlay_exists() or self.overlay_win is None:
            return
        try:
            win = self.overlay_win
            self._refresh_ui_scale(win)
            _, _, work_left, work_top, work_w, work_h = _get_monitor_metrics(win)
            win.update_idletasks()
            requested_width = max(self._s(420), self._s(width))
            requested_height = max(self._s(230), self._s(height))
            max_w = max(self._s(420), work_w - self._s(24))
            max_h = max(self._s(230), work_h - self._s(20))
            final_w = max(self._s(420), min(requested_width, max_w))
            requested_content_h = max(0, int(win.winfo_reqheight()))
            final_h = max(requested_height, requested_content_h + self._s(10))
            final_h = max(self._s(230), min(final_h, max_h))
            x = work_left + max(0, (work_w - final_w) // 2)
            y = work_top + max(0, work_h - final_h - self._s(8))
            win.geometry(f"{final_w}x{final_h}+{x}+{y}")
            win.update_idletasks()
            log.debug("JENNALZBar work-area geometry=%sx%s+%s+%s, scale=%.3f, work=%sx%s",
                      final_w, final_h, x, y, getattr(self, "ui_scale", 1.0), work_w, work_h)
        except tk.TclError:
            log.debug("Could not apply work-area geometry to JENNALZBar", exc_info=True)

    def _prepare_overlay_button_row(self, parent, columns: int, *, pady=(3, 5)) -> None:
        """Create a centered, fixed-width responsive grid row so FR/EN text swaps never shift widgets."""
        columns = max(1, int(columns))
        _, _, _, _, work_w, _ = _get_monitor_metrics(self.overlay_win if self._overlay_exists() else parent)
        gap = max(4, self._s(8))
        available = max(self._s(600), min(self._s(1320), work_w - self._s(52)))
        cell_w = min(self._s(204), max(self._s(110), (available - gap * (columns - 1)) // columns))
        row_w = cell_w * columns + gap * (columns - 1)
        row_h = max(self._s(76), int(round(self._f(10.0, 9) * 5.2)))
        parent.configure(width=row_w, height=row_h)
        parent.pack(anchor="center", pady=tuple(self._s(v, minimum=0) for v in pady))
        parent.pack_propagate(False)
        parent.grid_propagate(False)
        parent.grid_rowconfigure(0, weight=1)
        for col in range(columns):
            parent.grid_columnconfigure(col, weight=1, uniform=f"jennalz-row-{id(parent)}")
        parent._jennalz_grid_columns = columns
        parent._jennalz_grid_next = 0
        parent._jennalz_grid_cell_width = cell_w

    def _clear_overlay_body(self) -> None:
        if self.overlay_body is not None:
            for child in self.overlay_body.winfo_children():
                try:
                    child.destroy()
                except tk.TclError:
                    pass
        self.overlay_items = []
        self.overlay_selected = 0
        self.overlay_fixed_labels = []
        self.overlay_browser_canvas = None
        self.overlay_track_label = None
        self.overlay_track_details_label = None
        self.overlay_connection_label = None
        self.overlay_progress = None
        self.overlay_volume_labels = {}
        self.overlay_main_volume_label = None
        self.overlay_brightness_label = None

    def _add_overlay_stat_tile(self, parent, text: str, *, fg: str = MINT, bg: str = "#131E33") -> tk.Label:
        grid_columns = getattr(parent, "_jennalz_grid_columns", None)
        if grid_columns:
            column = int(getattr(parent, "_jennalz_grid_next", 0))
            if column >= int(grid_columns):
                raise RuntimeError("JENNALZ overlay row received more tiles than configured columns")
            parent._jennalz_grid_next = column + 1
            holder = tk.Frame(parent, bg="#0D1424", padx=2, pady=2)
            holder.grid(row=0, column=column, padx=max(2, self._s(4)), pady=2, sticky="nsew")
            holder.grid_propagate(False)
            wraplength = max(self._s(96), int(getattr(parent, "_jennalz_grid_cell_width", 160)) - self._s(16))
        else:
            holder = tk.Frame(parent, bg="#0D1424", padx=2, pady=2)
            holder.pack(side="left", padx=max(2, self._s(3)), pady=2)
            wraplength = 0
        lbl = tk.Label(
            holder, text=text, bg=bg, fg=fg,
            font=("Segoe UI", self._f(10.5, 9), "bold"),
            padx=self._s(6), pady=self._s(6), wraplength=wraplength,
            anchor="center", justify="center",
        )
        lbl.pack(fill="both", expand=True)
        return lbl

    def _add_overlay_button(self, parent, title: str, sub: str, action, *, width: int = 16,
                            normal_bg: str = "#1E3352", active_bg: str = "#2D4C7A",
                            anchor: str = "center", compact: bool = False,
                            button_pady: int | None = None, disabled: bool = False,
                            sub_fn=None) -> tk.Button:
        grid_columns = getattr(parent, "_jennalz_grid_columns", None)
        if grid_columns:
            column = int(getattr(parent, "_jennalz_grid_next", 0))
            if column >= int(grid_columns):
                raise RuntimeError("JENNALZ overlay row received more buttons than configured columns")
            parent._jennalz_grid_next = column + 1
            holder_pad = 2
            holder = tk.Frame(parent, bg="#0D1424", padx=holder_pad, pady=holder_pad)
            holder.grid(row=0, column=column, padx=max(2, self._s(4)), pady=2, sticky="nsew")
            holder.grid_propagate(False)
            inner_pady = self._s(6 if compact else 8) if button_pady is None else self._s(button_pady)
            wraplength = max(self._s(96), int(getattr(parent, "_jennalz_grid_cell_width", 160)) - self._s(18))
            btn_kwargs = {"width": 1}
        else:
            holder_pad = 2 if compact else 3
            holder = tk.Frame(parent, bg="#0D1424", padx=holder_pad, pady=holder_pad)
            holder.pack(side="left", padx=self._s(4 if compact else 5), pady=2)
            inner_pady = self._s(10 if compact else 12) if button_pady is None else self._s(button_pady)
            wraplength = 0
            btn_kwargs = {"width": width, "height": 3}
        effective_sub = str(sub_fn()) if callable(sub_fn) else sub
        visible_title = self._t(title)
        visible_sub = self._t(effective_sub)
        btn = tk.Button(
            holder, text=f"{visible_title}\n{visible_sub}" if visible_sub else visible_title,
            command=lambda cb=action: self._run_overlay_action(cb),
            bg=normal_bg, fg=TEXT, activebackground=active_bg,
            activeforeground="#FFFFFF", relief="flat", bd=0,
            highlightthickness=0, highlightbackground=normal_bg, highlightcolor=normal_bg,
            padx=self._s(6 if compact else 12), pady=inner_pady,
            wraplength=wraplength,
            font=("Segoe UI", self._f(9.5 if compact else 10.5, 8), "bold"), takefocus=False, cursor="none",
            state=tk.DISABLED if disabled else tk.NORMAL, disabledforeground="#7A879D",
            anchor=anchor, justify=anchor, **btn_kwargs,
        )
        btn.pack(fill="both", expand=True)
        entry = {
            "holder": holder, "btn": btn, "title": title, "sub": effective_sub,
            "normal_bg": normal_bg, "active_bg": active_bg, "disabled": bool(disabled),
        }
        if callable(sub_fn):
            entry["sub_fn"] = sub_fn
        self.overlay_items.append(entry)
        return btn


    def _cancel_pending_universal_osk(self) -> None:
        self._pending_universal_osk_generation = int(getattr(self, "_pending_universal_osk_generation", 0)) + 1
        self._pending_universal_osk_target = 0
        after_id = getattr(self, "_pending_universal_osk_after_id", None)
        self._pending_universal_osk_after_id = None
        if after_id is not None:
            try:
                self.root.after_cancel(after_id)
            except tk.TclError:
                pass

    def _open_windows_osk(self) -> None:
        """Open the integrated controller virtual keyboard in foreground over the desktop/app.

        If DS4Windows is currently ON, pause it for easy controller navigation in PC Mode
        and automatically turn it back ON when closing the controller keyboard.
        """
        if not IS_WINDOWS:
            self.feishin_error = self._t("Clavier Windows disponible uniquement sous Windows.")
            self._refresh_feishin_overlay()
            return
        if self._closed or self._exiting_to_desktop or not self._overlay_exists():
            return
        if getattr(self, "_bluetooth_cycle_in_progress", False) or getattr(self, "_ds4windows_stopping", False):
            log.info("Controller keyboard open ignored while DS4/Bluetooth transition is in progress")
            return

        own_hwnds = self._own_window_hwnds()
        target = int(self.overlay_prev_fg or 0)
        target = int(top_level_hwnd(target) or target) if target else 0
        if not target or not _hwnd_is_valid(target) or target in own_hwnds:
            fg = int(get_foreground_window() or 0)
            cand = int(top_level_hwnd(fg) or fg) if fg else 0
            target = cand if (cand and _hwnd_is_valid(cand) and cand not in own_hwnds) else 0

        # Ignore only an actively open Feishin JSON draft window (never block user Notepad in PC Mode).
        if target and self.feishin_editor_draft_path is not None:
            feishin_hwnd = self._find_feishin_notepad_hwnd()
            if feishin_hwnd and top_level_hwnd(feishin_hwnd) == target:
                target = 0

        ds4_pids = self._ds4windows_running_pids()
        ds4_was_on = bool(ds4_pids or self._ds4windows_starting)
        paused_exe = None
        if ds4_was_on:
            running_img = get_process_image_path(ds4_pids[0]) if ds4_pids else None
            paused_exe = running_img or self.ds4windows_exe_path or _find_ds4windows_exe()
            if paused_exe and not self.ds4windows_exe_path:
                self.ds4windows_exe_path = paused_exe
            self._ds4_paused_by_universal_osk = True
            self._ds4_paused_by_universal_osk_exe = paused_exe
        else:
            self._ds4_paused_by_universal_osk = False
            self._ds4_paused_by_universal_osk_exe = None

        log.info(
            "Opening controller virtual keyboard from Quick Bar: mode=%s target_hwnd=%s ds4_was_on=%s",
            self._active_mode, target, ds4_was_on,
        )
        self._cancel_pending_universal_osk()
        shield_gen = self._engage_closing_focus_shield()
        self._close_overlay_without_focus_restore()
        valid_target = int(top_level_hwnd(target) or target) if (target and _hwnd_is_valid(target)) else None
        self._pending_universal_osk_target = valid_target or 0
        generation = self._pending_universal_osk_generation

        if ds4_was_on:
            now = time.monotonic()
            self._ds4_user_disabled = True
            self._ds4_off_watchdog_gen = int(getattr(self, "_ds4_off_watchdog_gen", 0)) + 1
            self._ds4_enforce_off_until = now + 22.0
            self._ds4_toggle_lock_until = now + 3.0
            # Only stop DS4Windows directly; NEVER reset Bluetooth when opening Controller Keyboard.
            self._stop_ds4windows(only_if_managed=False, reason="controller keyboard pause")

        self._restore_target_after_input_release(
            valid_target,
            use_focus_input=False,
            after_callback=lambda gen=generation: self._show_universal_controller_keyboard(gen),
            shield_gen=shield_gen,
        )

    def _show_universal_controller_keyboard(self, generation: int | None = None) -> None:
        self._pending_universal_osk_after_id = None
        if generation is not None and generation != self._pending_universal_osk_generation:
            return
        target = int(getattr(self, "_pending_universal_osk_target", 0) or 0)
        self._pending_universal_osk_target = 0
        if self._closed or self._exiting_to_desktop:
            return
        if target and _hwnd_is_valid(target):
            wanted = int(top_level_hwnd(target) or target)
            current = int(top_level_hwnd(get_foreground_window()) or get_foreground_window() or 0)
            if current != wanted:
                bring_hwnd_to_front(wanted)
        else:
            wanted = 0
        self._show_json_osk(mode="universal", target_hwnd=wanted or None)

    def _universal_osk_target_is_foreground(self) -> bool:
        foreground = top_level_hwnd(get_foreground_window())
        own = self._own_window_hwnds()
        if foreground and foreground not in own:
            return True
        target = getattr(self, "json_osk_target_hwnd", None)
        return bool(target and _hwnd_is_valid(target))

    def _send_universal_osk_key(self, *, text: str | None = None, virtual_key: int | None = None,
                                action_name: str = "character") -> bool:
        """Send one key to whichever external window has foreground focus."""
        if getattr(self, "json_osk_mode", "") != "universal":
            return False
        own = self._own_window_hwnds()
        foreground = top_level_hwnd(get_foreground_window())
        if not foreground or foreground in own:
            target = getattr(self, "json_osk_target_hwnd", None)
            if target and _hwnd_is_valid(target):
                bring_hwnd_to_front(top_level_hwnd(target) or target)
                time.sleep(0.04)
                foreground = top_level_hwnd(get_foreground_window())
        if not foreground or foreground in own:
            self.json_osk_status = self._t("La fenêtre cible a perdu le focus. Ferme puis rouvre Clavier.")
            self._draw_json_osk()
            return False
        sent = (
            send_key_press(int(virtual_key), extra_info=JENNALZ_OSK_EXTRA_INFO)
            if virtual_key is not None
            else send_unicode_text(str(text or ""), extra_info=JENNALZ_OSK_EXTRA_INFO)
        )
        log.debug("Universal controller OSK action=%s, key=%r, VK=%s, sent=%s",
                  action_name, text, virtual_key, sent)
        if not sent:
            self.json_osk_status = self._t("Windows n'a pas accepté la saisie. Vérifie le champ actif.")
            self._draw_json_osk()
        else:
            self.json_osk_status = ""
            self._draw_json_osk()
        return bool(sent)

    def _show_overlay_main(self) -> None:
        """Build the compact 3-row Quick Bar (6 primary, 6 system, 6 PC actions)."""
        self.overlay_page = "main"
        self._clear_overlay_body()
        if not self._overlay_exists() or self.overlay_body is None:
            return

        # ROW 1 — six primary actions.
        primary_row = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(primary_row, 6, pady=(4, 5))
        primary_specs = [
            ("Wi-Fi", "ON / OFF", self._toggle_wifi, "#1E3352", "#2D4C7A", 14),
            ("Bluetooth", "ON/OFF & BT", self._show_overlay_bluetooth, "#18373D", "#255761", 15),
            ("Fermer GFN", "Retour Playnite", self._close_gfn_and_return_playnite, "#422235", "#693453", 15),
            ("Fermer Kodi", "Stopper Kodi", lambda: self._force_close_mode_app("kodi"), "#3C283A", "#68405E", 14),
            ("Fermer Playnite", "Stopper Playnite", lambda: self._force_close_mode_app("playnite"), "#3C283A", "#68405E", 16),
            ("Musique", "Feishin", self._show_overlay_music, "#24334E", "#405D88", 14),
        ]
        for title, sub, action, normal, active, width in primary_specs:
            self._add_overlay_button(
                primary_row, title, sub, action, normal_bg=normal,
                active_bg=active, width=width, compact=True, button_pady=8,
            )

        # ROW 2 — aligned 6-column system row (controls + readouts).
        system_row = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(system_row, 6, pady=(3, 5))
        self._add_overlay_button(
            system_row, "WIN −", "Volume −5%", lambda: self._change_windows_volume(-5),
            width=13, compact=True, button_pady=8,
        )
        self.overlay_main_volume_label = self._add_overlay_stat_tile(system_row, self._windows_volume_text())
        self._add_overlay_button(
            system_row, "WIN +", "Volume +5%", lambda: self._change_windows_volume(5),
            width=13, compact=True, button_pady=8,
        )

        brightness_locked = not self._is_pc_mode_desktop()
        self._add_overlay_button(
            system_row, "LUM −", "Verrouillé" if brightness_locked else "Luminosité −5%",
            lambda: self._change_screen_brightness(-5), width=13, compact=True,
            button_pady=8, disabled=brightness_locked,
        )
        self.overlay_brightness_label = self._add_overlay_stat_tile(
            system_row,
            self._t("100% FIXE") if brightness_locked else f"{self._t('LUM :')} {self.brightness_percent}%",
        )
        self._add_overlay_button(
            system_row, "LUM +", "Verrouillé" if brightness_locked else "Luminosité +5%",
            lambda: self._change_screen_brightness(5), width=13, compact=True,
            button_pady=8, disabled=brightness_locked,
        )

        # ROW 3 — power/close plus four PC tools, all on one aligned grid row.
        action_row = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(action_row, 6 if self._active_mode == "pc" else 2, pady=(3, 5))
        self._add_overlay_button(
            action_row, "Éteindre", "Arrêter le PC", self.prompt_shutdown_pc,
            normal_bg="#4A1B2A", active_bg="#7A2943", width=13,
            compact=True, button_pady=8,
        )
        self._add_overlay_button(
            action_row, "Fermer", "Masquer barre",
            lambda: self.toggle_console_overlay(play_sound=False),
            normal_bg="#232E42", active_bg="#384A69", width=12,
            compact=True, button_pady=8,
        )

        if self._active_mode == "pc":
            ds4_status = self._ds4windows_status_text()
            self._add_overlay_button(
                action_row, "DS4 ON / OFF", ds4_status, self._toggle_ds4windows_from_overlay,
                normal_bg="#203B36" if ds4_status.startswith("ON") else "#26344D",
                active_bg="#2E6657" if ds4_status.startswith("ON") else "#405D88",
                width=17, compact=True, button_pady=8,
                sub_fn=self._ds4windows_status_text,
            )
            self._add_overlay_button(
                action_row, "CONFIG DS4", "Choisir DS4Windows.exe",
                self._open_winhub_config, normal_bg="#26344D", active_bg="#405D88",
                width=18, compact=True, button_pady=8,
            )
            self._add_overlay_button(
                action_row, "RETOUR HUB", "Afficher JENNALZHub",
                self._return_to_hub_from_pc, normal_bg="#26344D", active_bg="#405D88",
                width=17, compact=True, button_pady=8,
            )
            self._add_overlay_button(
                action_row, "CLAVIER", "Clavier manette / Windows", self._open_windows_osk,
                normal_bg="#243B4E", active_bg="#35627A", width=16,
                compact=True, button_pady=8,
            )

        self._set_overlay_geometry(1380, 460 if self._active_mode == "pc" else 470)
        self._highlight_overlay_btn()

    def _show_overlay_shutdown_confirm(self) -> None:
        self.overlay_page = "shutdown-confirm"
        self._clear_overlay_body()
        if not self._overlay_exists() or self.overlay_body is None:
            return

        self._register_overlay_label(
            tk.Label(
                self.overlay_body,
                text=self._t("ÉTEINDRE LE PC ?"),
                bg="#0D1424",
                fg="#FF9EB0",
                font=("Segoe UI", self._f(13.5, 10), "bold"),
            ),
            "ÉTEINDRE LE PC ?",
        ).pack(pady=(self._s(8), self._s(2)))

        self._register_overlay_label(
            tk.Label(
                self.overlay_body,
                text=self._t("Toutes les applications ouvertes seront fermées avant l'arrêt."),
                bg="#0D1424",
                fg=MUTED,
                font=("Segoe UI", self._f(10, 8)),
            ),
            "Toutes les applications ouvertes seront fermées avant l'arrêt.",
        ).pack(pady=(0, self._s(10)))

        row = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(row, 2, pady=(2, 8))

        self._add_overlay_button(
            row, "NON", "Annuler", self._show_overlay_main,
            width=17, compact=True, normal_bg="#232E42", active_bg="#384A69",
        )
        self._add_overlay_button(
            row, "OUI", "Éteindre le PC", self.execute_shutdown_pc,
            width=17, compact=True, normal_bg="#5E1D31", active_bg="#8F2A48",
        )

        self.overlay_selected = 0
        self._set_overlay_geometry(960, 290)
        self._highlight_overlay_btn()
        if self.overlay_win is not None:
            self._raise_overlay(self.overlay_win, activate=True)

    def prompt_shutdown_pc(self) -> None:
        if self._exiting_to_desktop or self._closed:
            return
        if not self._overlay_exists():
            self.toggle_console_overlay(play_sound=True, open_shutdown_confirm=True)
            return
        self._show_overlay_shutdown_confirm()

    def execute_shutdown_pc(self) -> None:
        if self._exiting_to_desktop or self._closed:
            return
        if self._overlay_exists():
            self.toggle_console_overlay(play_sound=False)

        log.info("Shutdown requested from JENNALZHub")
        self._stop_ds4windows(only_if_managed=True, reason="Windows shutdown")
        _write_pc_mode_exit_marker()
        self._exiting_to_desktop = True
        self.launching_text = "EXTINCTION"
        self.launching_subtext = "Arrêt en cours…"
        self.draw()
        self.root.update_idletasks()
        show_windows_desktop()

        if IS_WINDOWS:
            try:
                subprocess.Popen(
                    ["shutdown.exe", "/s", "/t", "3", "/f"],
                    creationflags=NO_WINDOW_FLAGS,
                )
            except Exception:
                log.exception("Shutdown command failed")

        try:
            self.root.after(200, self._shutdown_controller)
            self.root.after(260, self.root.destroy)
        except tk.TclError:
            self._shutdown_controller()

    def _current_track_text(self) -> str:
        song = self.feishin_state.get("song") or {}
        if not isinstance(song, dict) or not song:
            return self._t("Aucun morceau en lecture")
        title = song.get("name") or song.get("title") or self._t("Titre inconnu")
        status = str(self.feishin_state.get("status") or "stopped").upper()
        if not self.feishin_ready:
            status = self._t("DÉCONNECTÉ")
        return f"{title}    ·    {status}"

    def _current_track_details(self) -> str:
        song = self.feishin_state.get("song") or {}
        if not isinstance(song, dict) or not song:
            return f"{self._t('Artiste inconnu')}  ·  {self._t('Album inconnu')}  ·  Genre : {self._t('indisponible')}"
        artist = song.get("artistName") or song.get("artist") or self._t("Artiste inconnu")
        album = song.get("album") or song.get("albumName") or self._t("Album inconnu")
        genres = self._song_genres(song)
        genre_text = ", ".join(genres) if genres else self._t("non renseigné")
        return f"{artist}   •   {album}   •   Genre : {genre_text}"

    def _estimated_feishin_position(self) -> float:
        try:
            position = float(self.feishin_state.get("position") or 0)
        except (TypeError, ValueError):
            position = 0.0
        if self.feishin_state.get("status") == "playing":
            position += max(0.0, time.monotonic() - self.feishin_position_at)
        return max(0.0, position)

    def _show_overlay_music(self) -> None:
        self._sync_feishin_config_from_disk()
        self.overlay_page = "music"
        self._clear_overlay_body()
        self._ensure_feishin_background()
        if not self._overlay_exists() or self.overlay_body is None:
            return

        _, _, _, _, music_work_w, _ = _get_monitor_metrics(self.overlay_win)
        track_panel = tk.Frame(self.overlay_body, bg="#111C30", padx=self._s(16), pady=self._s(6))
        track_panel.pack(fill="x", padx=self._s(12), pady=(0, self._s(3)))
        track = tk.Label(
            track_panel, text=self._current_track_text(), bg="#111C30", fg=TEXT,
            font=("Segoe UI", self._f(11, 9), "bold"), anchor="w", justify="left",
        )
        track.pack(fill="x")
        self.overlay_track_label = track
        details = tk.Label(
            track_panel, text=self._current_track_details(), bg="#111C30", fg="#B7C7DF",
            font=("Segoe UI", self._f(9, 8)), anchor="w", justify="left",
        )
        details.pack(fill="x", pady=(1, 0))
        self.overlay_track_details_label = details

        connection_text = (
            ("FEISHIN REMOTE CONNECTED" if self.language == "en" else "FEISHIN REMOTE CONNECTÉ")
            if self.feishin_ready
            else (("FEISHIN NOT CONNECTED  •  " if self.language == "en" else "FEISHIN NON CONNECTÉ  •  ")
                  + (self.feishin_connection_error or ("Waiting for Feishin…" if self.language == "en" else "En attente de Feishin…")))
        )
        connection_label = tk.Label(
            self.overlay_body, text=connection_text, bg="#0D1424",
            fg=MINT if self.feishin_ready else "#F0B7A8",
            font=("Segoe UI", self._f(9, 8), "bold"), anchor="w", padx=self._s(14),
            wraplength=max(self._s(420), min(self._s(1240), music_work_w - self._s(80))), justify="left",
        )
        connection_label.pack(fill="x", pady=(0, self._s(2)))
        self.overlay_connection_label = connection_label

        progress = tk.Canvas(self.overlay_body, height=4, bg="#17243A", highlightthickness=0)
        progress.pack(fill="x", padx=18, pady=(0, 3))
        progress.create_rectangle(0, 0, 1, 4, fill=MINT, outline="", tags="fill")
        self.overlay_progress = progress

        controls = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(controls, 6, pady=(1, 3))
        self._add_overlay_button(controls, "RETOUR", "Menu barre", self._show_overlay_main,
                                 width=14, compact=True, button_pady=8, normal_bg="#232E42", active_bg="#384A69")
        self._add_overlay_button(controls, "PRÉC.", "Précédent", lambda: self._feishin_send("previous"),
                                 width=13, compact=True, button_pady=8)
        self._add_overlay_button(controls, "▶ / ❚❚", "Lecture / Pause", self._toggle_feishin_playback,
                                 width=15, compact=True, button_pady=8)
        self._add_overlay_button(controls, "SUIV.", "Suivant", lambda: self._feishin_send("next"),
                                 width=13, compact=True, button_pady=8)
        self._add_overlay_button(controls, "ALÉATOIRE", self._shuffle_label(),
                                 lambda: self._feishin_send("shuffle"), width=14, compact=True, button_pady=8,
                                 normal_bg="#18373D" if self.feishin_state.get("shuffle") else "#1E3352",
                                 active_bg="#255761" if self.feishin_state.get("shuffle") else "#2D4C7A")
        self._add_overlay_button(controls, "RÉPÉTER", self._repeat_label(),
                                 lambda: self._feishin_send("repeat"), width=14, compact=True, button_pady=8,
                                 normal_bg="#18373D" if self.feishin_state.get("repeat") not in (None, "none") else "#1E3352",
                                 active_bg="#255761" if self.feishin_state.get("repeat") not in (None, "none") else "#2D4C7A")

        browse = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(browse, 6, pady=(1, 3))
        options = [
            ("Genres", "Parcourir", self._open_genres),
            ("Tous les titres", "Catalogue", self._open_all_songs),
            ("Albums", "Parcourir", self._open_albums),
            ("Artistes", "Parcourir", self._open_artists),
            ("Favoris", "Titres aimés", self._open_favorites),
            ("Récents", "Nouveautés", self._open_recent),
        ]
        for title, sub, action in options:
            self._add_overlay_button(
                browse, title, sub, action, width=16, compact=True, button_pady=8,
                normal_bg="#24334E", active_bg="#405D88",
            )

        # One aligned five-action row: identical button widths/heights in both
        # Hub and PC MODE. Feishin's current volume is shown in the +/- captions.
        tools_row = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(tools_row, 5, pady=(1, 4))
        volume_value = self.feishin_state.get("volume")
        volume_caption = f"{int(volume_value)}% · −5%" if isinstance(volume_value, (int, float)) else "Volume −5%"
        volume_plus_caption = f"{int(volume_value)}% · +5%" if isinstance(volume_value, (int, float)) else "Volume +5%"
        common_button = {"width": 17, "compact": True, "button_pady": 9}
        self._add_overlay_button(tools_row, "RECONNECTER", "Relancer lien", self._ensure_feishin_background,
                                 normal_bg="#18373D", active_bg="#255761", **common_button)
        self._add_overlay_button(tools_row, "CONFIG", "Fichier JSON", self._open_feishin_config,
                                 normal_bg="#24334E", active_bg="#405D88", **common_button)
        self._add_overlay_button(tools_row, "MUSIQUE −", volume_caption, lambda: self._change_feishin_volume(-5),
                                 normal_bg="#18373D", active_bg="#255761", **common_button)
        self._add_overlay_button(tools_row, "MUSIQUE +", volume_plus_caption, lambda: self._change_feishin_volume(5),
                                 normal_bg="#18373D", active_bg="#255761", **common_button)
        self._add_overlay_button(tools_row, "FERMER", "Fermer Feishin", self._close_feishin_from_music_bar,
                                 normal_bg="#422235", active_bg="#693453", **common_button)

        # Use base dimensions so _set_overlay_geometry scales once without double-multiplying.
        self._set_overlay_geometry(1380, 470)
        self._highlight_overlay_btn()
        self._refresh_feishin_overlay()

    def _shuffle_label(self) -> str:
        return "ON" if bool(self.feishin_state.get("shuffle")) else "OFF"

    def _repeat_label(self) -> str:
        return str(self.feishin_state.get("repeat") or "none").upper()

    def _toggle_feishin_playback(self) -> None:
        status = self.feishin_state.get("status")
        self._feishin_send("pause" if status == "playing" else "play")

    def _feishin_volume_text(self) -> str:
        value = self.feishin_state.get("volume")
        return f"Feishin {int(value)}%" if isinstance(value, (int, float)) else "Feishin --%"

    def _get_windows_volume_cached(self, force: bool = False) -> int | None:
        now = time.monotonic()
        if force or now - self._win_volume_cache_at >= 0.9:
            self._win_volume_cache = get_windows_master_volume()
            self._win_volume_cache_at = now
        return self._win_volume_cache

    def _windows_volume_text(self) -> str:
        value = self._get_windows_volume_cached()
        return f"Windows {value}%" if value is not None else "Windows --%"

    def _change_feishin_volume(self, delta: int) -> None:
        value = self.feishin_state.get("volume")
        if not isinstance(value, (int, float)):
            if not self.feishin_ready:
                self.feishin_error = "Feishin Remote is not ready. Check the connection status below."
            else:
                self.feishin_error = "Feishin is connected, but its initial state has no volume value yet. Adjust the player volume once in Feishin."
            self._refresh_feishin_overlay()
            return
        self._feishin_send("volume", volume=max(0, min(100, int(value) + delta)))

    def _change_windows_volume(self, delta: int) -> None:
        value = self._get_windows_volume_cached(force=True)
        if value is None:
            detail = get_windows_master_volume_error() or "No detail was returned by Windows Core Audio."
            if "No module named 'pycaw'" in detail or 'No module named "pycaw"' in detail:
                detail += f" | Install into this Python: {sys.executable} -m pip install pycaw"
            elif "comtypes" in detail.casefold() and "no module named" in detail.casefold():
                detail += f" | Install into this Python: {sys.executable} -m pip install pycaw comtypes"
            self.feishin_error = f"Windows volume unavailable: {detail}"
            log.error("Windows master-volume read failed: %s", detail)
            self._refresh_feishin_overlay()
            return

        target = max(0, min(100, value + delta))
        if not set_windows_master_volume(target):
            detail = get_windows_master_volume_error() or "Windows did not accept the volume change."
            self.feishin_error = f"Windows volume change failed: {detail}"
            log.error("Windows master-volume set failed: %s", detail)
        else:
            actual = self._get_windows_volume_cached(force=True)
            if actual is None:
                self.feishin_error = f"Volume command sent, but read-back failed: {get_windows_master_volume_error()}"
            else:
                self._win_volume_cache = actual
                self._win_volume_cache_at = time.monotonic()
                self.feishin_error = ""
        self._refresh_feishin_overlay()

    def _refresh_feishin_overlay(self) -> None:
        if not self._overlay_exists():
            return
        if self.overlay_status_label is not None:
            try:
                base = self._format_status_line()
                if self.feishin_error:
                    base += f"   •   {self.feishin_error[:85]}"
                self.overlay_status_label.configure(text=base)
            except tk.TclError:
                pass
        if self.overlay_page == "main":
            try:
                if self.overlay_main_volume_label is not None and self.overlay_main_volume_label.winfo_exists():
                    self.overlay_main_volume_label.configure(text=self._windows_volume_text())
            except tk.TclError:
                pass
        if self.overlay_page == "music":
            try:
                if getattr(self, "overlay_connection_label", None) is not None and self.overlay_connection_label.winfo_exists():
                    if self.feishin_ready:
                        connection_text = "FEISHIN REMOTE CONNECTED" if self.language == "en" else "FEISHIN REMOTE CONNECTÉ"
                    else:
                        prefix = "FEISHIN NOT CONNECTED  •  " if self.language == "en" else "FEISHIN NON CONNECTÉ  •  "
                        waiting = "Waiting for Feishin…" if self.language == "en" else "En attente de Feishin…"
                        connection_text = prefix + (self.feishin_connection_error or waiting)
                    self.overlay_connection_label.configure(
                        text=connection_text, fg=MINT if self.feishin_ready else "#F0B7A8"
                    )
                if self.overlay_track_label is not None and self.overlay_track_label.winfo_exists():
                    self.overlay_track_label.configure(text=self._current_track_text())
                if self.overlay_track_details_label is not None and self.overlay_track_details_label.winfo_exists():
                    self.overlay_track_details_label.configure(text=self._current_track_details())
                if self.overlay_progress is not None and self.overlay_progress.winfo_exists():
                    song = self.feishin_state.get("song") or {}
                    try:
                        duration = float(song.get("duration") or 0)
                    except (TypeError, ValueError):
                        duration = 0
                    position = self._estimated_feishin_position()
                    width = max(1, self.overlay_progress.winfo_width())
                    fraction = max(0.0, min(1.0, position / duration)) if duration > 0 else 0.0
                    self.overlay_progress.coords("fill", 0, 0, int(width * fraction), 4)
                for key, label in self.overlay_volume_labels.items():
                    if key == "feishin" and label.winfo_exists():
                        label.configure(text=self._feishin_volume_text())
                changed = False
                for item in self.overlay_items:
                    title = item.get("title", "")
                    if title == "▶ / ❚❚":
                        new_sub = "Pause" if self.feishin_state.get("status") == "playing" else "Lecture"
                        if item.get("sub") != new_sub:
                            item["sub"] = new_sub
                            changed = True
                    elif title == "ALÉATOIRE":
                        enabled = bool(self.feishin_state.get("shuffle"))
                        new_sub = "ON" if enabled else "OFF"
                        if item.get("sub") != new_sub:
                            item["sub"] = new_sub
                            item["normal_bg"] = "#18373D" if enabled else "#1E3352"
                            item["active_bg"] = "#255761" if enabled else "#2D4C7A"
                            changed = True
                    elif title in ("MUSIQUE −", "MUSIQUE +"):
                        value = self.feishin_state.get("volume")
                        new_sub = (f"{int(value)}% · " if isinstance(value, (int, float)) else "") + ("−5%" if title == "MUSIQUE −" else "+5%")
                        if item.get("sub") != new_sub:
                            item["sub"] = new_sub
                            changed = True
                    elif title == "RÉPÉTER":
                        mode = str(self.feishin_state.get("repeat") or "none").casefold()
                        new_sub = mode.upper()
                        if item.get("sub") != new_sub:
                            item["sub"] = new_sub
                            enabled = mode != "none"
                            item["normal_bg"] = "#18373D" if enabled else "#1E3352"
                            item["active_bg"] = "#255761" if enabled else "#2D4C7A"
                            changed = True
                if changed:
                    self._highlight_overlay_btn()
            except tk.TclError:
                pass

    def _show_overlay_notice(self, title: str, text: str, back_action=None) -> None:
        self.overlay_page = "notice"
        self._clear_overlay_body()
        if not self._overlay_exists() or self.overlay_body is None:
            return
        _, _, _, _, work_w, _ = _get_monitor_metrics(self.overlay_win)
        wrap = max(self._s(320), min(self._s(880), work_w - self._s(96)))
        self._register_overlay_label(
            tk.Label(self.overlay_body, text=self._t(title), bg="#0D1424", fg=TEXT,
                     font=("Segoe UI", self._f(12, 9), "bold"), wraplength=wrap),
            title,
        ).pack(pady=(self._s(8), self._s(4)))
        self._register_overlay_label(
            tk.Label(self.overlay_body, text=self._t(text), bg="#0D1424", fg=MUTED,
                     font=("Segoe UI", self._f(10, 8)), justify="center", wraplength=wrap),
            text,
        ).pack(pady=(0, self._s(12)))
        row = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(row, 2, pady=(2, 8))
        self._add_overlay_button(row, "Config", "JSON Feishin", self._open_feishin_config,
                                 width=20)
        self._add_overlay_button(row, "Retour", "Musique", back_action or self._show_overlay_music,
                                 width=20, normal_bg="#232E42", active_bg="#384A69")
        self._set_overlay_geometry(980, 300)
        self._highlight_overlay_btn()

    def _require_server_config(self) -> bool:
        self._sync_feishin_config_from_disk()
        if self.subsonic.configured:
            return True
        self._show_overlay_notice(
            "SERVEUR MUSICAL NON CONFIGURÉ",
            "Modifie jennalz_feishin.json à côté de JENNALZHub avec server_url, server_username et server_password (même compte Navidrome / Subsonic que Feishin).",
        )
        return False

    def _show_browser_list(self, title: str, items: list, action, *, add_load_more: bool = False,
                            load_more_command=None, item_label=None) -> None:
        self.overlay_page = "browser"
        self._clear_overlay_body()
        if not self._overlay_exists() or self.overlay_body is None:
            return

        header_row = tk.Frame(self.overlay_body, bg="#0D1424")
        header_row.pack(fill="x", padx=self._s(16), pady=(self._s(2), self._s(6)))
        tk.Label(header_row, text=title, bg="#0D1424", fg=TEXT,
                 font=("Segoe UI", self._f(11, 9), "bold"), anchor="w").pack(side="left")

        search_var = tk.StringVar(value=self.overlay_browser_filter)
        self._register_overlay_label(
            tk.Label(header_row, text=self._t("Filtre :"), bg="#0D1424", fg=MUTED,
                     font=("Segoe UI", self._f(10, 8), "bold")),
            "Filtre :",
        ).pack(side="left", padx=(self._s(24), self._s(6)))
        search_entry = tk.Entry(header_row, textvariable=search_var, bg="#17243A", fg=TEXT,
                                insertbackground=TEXT, relief="flat",
                                font=("Segoe UI", self._f(10, 8)), width=28)
        search_entry.pack(side="left")

        list_outer = tk.Frame(self.overlay_body, bg="#101A2E", padx=4, pady=4)
        list_outer.pack(fill="both", expand=True, padx=self._s(16), pady=(0, self._s(4)))
        canvas = tk.Canvas(list_outer, bg="#0D1424", highlightthickness=0, height=self._s(220))
        scrollbar = tk.Scrollbar(list_outer, orient="vertical", command=canvas.yview,
                                 bg="#24334E", troughcolor="#0D1424", activebackground=ACCENT)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        inner = tk.Frame(canvas, bg="#0D1424")
        canvas_window = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(canvas_window, width=e.width))
        self.overlay_browser_canvas = canvas

        self.overlay_browser_full_items = list(items)
        self.overlay_browser_action = action
        footer_items: list[dict] = []

        def render_filtered(*_args) -> None:
            if not self._overlay_exists() or not inner.winfo_exists() or not canvas.winfo_exists():
                return
            self.overlay_browser_filter = search_var.get()
            for child in inner.winfo_children():
                child.destroy()
            self.overlay_items = []
            self.overlay_selected = 0
            needle = search_var.get().strip().casefold()
            visible = []
            for item in self.overlay_browser_full_items:
                label = item_label(item) if item_label else str(item)
                if not needle or needle in label.casefold():
                    visible.append((item, label))
            for item, label in visible:
                holder = tk.Frame(inner, bg="#0D1424", padx=2, pady=2)
                holder.pack(fill="x")
                btn = tk.Button(
                    holder, text=label, anchor="w", justify="left",
                    command=lambda value=item: self._run_overlay_action(lambda: action(value)),
                    bg="#1E3352", fg=TEXT, activebackground="#2D4C7A", activeforeground="#FFFFFF",
                    relief="flat", bd=0, padx=self._s(12), pady=self._s(6),
                    font=("Segoe UI", self._f(10, 8), "bold"), takefocus=True,
                )
                btn.pack(fill="x")
                self.overlay_items.append({"holder": holder, "btn": btn, "title": label, "sub": "",
                                           "normal_bg": "#1E3352", "active_bg": "#2D4C7A"})
            if not visible:
                tk.Label(inner, text=self._t("Aucun élément correspondant"), bg="#0D1424", fg=MUTED,
                         font=("Segoe UI", self._f(10, 8))).pack(pady=self._s(14))
            canvas.yview_moveto(0)
            self.overlay_items.extend(
                item for item in footer_items
                if item["holder"].winfo_exists() and item["btn"].winfo_exists()
            )
            self.overlay_selected = min(self.overlay_selected, max(0, len(self.overlay_items) - 1))
            self._highlight_overlay_btn()

        search_var.trace_add("write", render_filtered)

        footer = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(footer, 2 if (add_load_more and load_more_command) else 1, pady=(4, 6))
        if add_load_more and load_more_command:
            self._add_overlay_button(footer, "CHARGER PLUS", "Suite", load_more_command,
                                     width=18, compact=True)
        self._add_overlay_button(footer, "RETOUR", "Musique", self._show_overlay_music,
                                 width=18, compact=True, normal_bg="#232E42", active_bg="#384A69")
        footer_items.extend(self.overlay_items)

        render_filtered()
        self._set_overlay_geometry(1180, 480)
        self._highlight_overlay_btn()

    def _open_genres(self) -> None:
        if not self._require_server_config():
            return
        self._show_overlay_notice("CHARGEMENT DES GENRES", "Récupération des genres depuis le serveur musical…", back_action=self._show_overlay_music)
        self._run_subsonic_async(self.subsonic.get_genres, self._genres_loaded)

    def _genres_loaded(self, genres, error) -> None:
        if error:
            self._show_overlay_notice("ERREUR GENRES", error, back_action=self._show_overlay_music)
            return
        genres = genres or []
        if not genres:
            self._show_overlay_notice("AUCUN GENRE", "Le serveur musical a retourné une liste de genres vide.")
            return
        self._show_browser_list(
            f"GENRES  •  {len(genres)} DISPONIBLES",
            genres,
            self._open_genre,
            item_label=lambda item: f"{item.get('value') or item.get('name') or 'Genre sans nom'}   ({item.get('songCount', '?')} titres)",
        )

    def _open_genre(self, genre_item: dict) -> None:
        genre = str(genre_item.get("value") or genre_item.get("name") or "").strip()
        if not genre:
            return
        self._show_overlay_notice("CHARGEMENT DU GENRE", f"Récupération des morceaux du genre {genre}…", back_action=self._open_genres)
        self._run_subsonic_async(lambda: self.subsonic.get_songs_by_genre(genre),
                                 lambda songs, error: self._genre_tracks_loaded(genre, songs, error))

    def _genre_tracks_loaded(self, genre: str, songs, error) -> None:
        if error:
            self._show_overlay_notice("ERREUR MORCEAUX", error, back_action=self._open_genres)
            return
        songs = songs or []
        if not songs:
            self._show_overlay_notice("GENRE VIDE", f"Aucun morceau trouvé pour {genre}.", back_action=self._open_genres)
            return
        if not self._overlay_exists() or self.overlay_body is None:
            return
        self.overlay_page = "genre-actions"
        self._clear_overlay_body()
        tk.Label(self.overlay_body, text=f"{genre.upper()}  •  {len(songs)} TITRES",
                 bg="#0D1424", fg=TEXT, font=("Segoe UI", 11, "bold")).pack(pady=(12, 6))
        tk.Label(self.overlay_body, text="Lire tous les titres via Feishin dans l'ordre ou en aléatoire.",
                 bg="#0D1424", fg=MUTED, font=("Segoe UI", 9)).pack(pady=(0, 10))
        row = tk.Frame(self.overlay_body, bg="#0D1424")
        row.pack(pady=(4, 10))
        self._add_overlay_button(row, "RETOUR", "Genres", self._open_genres,
                                 width=18, normal_bg="#232E42", active_bg="#384A69",
                                 button_pady=13)
        self._add_overlay_button(row, "TOUT LIRE", f"{len(songs)} titres",
                                 lambda: self._play_tracks_via_temp_playlist(f"Genre {genre}", songs, False),
                                 width=22, normal_bg="#18373D", active_bg="#255761",
                                 button_pady=13)
        self._add_overlay_button(row, "ALÉATOIRE", f"{len(songs)} titres",
                                 lambda: self._play_tracks_via_temp_playlist(f"Genre {genre}", songs, True),
                                 width=22, normal_bg="#18373D", active_bg="#255761",
                                 button_pady=13)
        self._set_overlay_geometry(1040, 295)
        self._highlight_overlay_btn()

    def _play_tracks_via_temp_playlist(self, label: str, songs: list[dict], shuffle: bool) -> None:
        if not self.feishin_ready:
            self._show_overlay_notice("FEISHIN NON CONNECTÉ", "Ouvre Feishin, active Remote et vérifie jennalz_feishin.json.")
            return
        if not self.subsonic.configured:
            self._show_overlay_notice("SERVEUR NON CONFIGURÉ", "Renseigne le serveur Navidrome / Subsonic dans jennalz_feishin.json.")
            return
        song_ids = [str(song.get("id")) for song in songs if song.get("id")]
        if not song_ids:
            self._show_overlay_notice("AUCUN ID", "Aucun identifiant de piste exploitable.")
            return
        self._show_overlay_notice("PRÉPARATION PLAYLIST", f"Préparation de {len(song_ids)} titres pour Feishin…", back_action=self._show_overlay_music)
        playlist_name = f"_WINHUB_TEMP_{uuid.uuid4().hex[:12]}_{label[:24]}"

        def create() -> str:
            return self.subsonic.create_temporary_playlist(playlist_name, song_ids)

        def done(playlist_id, error) -> None:
            if error:
                self._show_overlay_notice("ERREUR PLAYLIST", error, back_action=self._show_overlay_music)
                return
            if not self._feishin_send("play-playlist", id=playlist_id,
                                      playType="shuffle" if shuffle else "now",
                                      requestId=uuid.uuid4().hex):
                self._show_overlay_notice("FEISHIN NON PRÊT", "La playlist temporaire a été créée mais Feishin n'est pas authentifié.")
            else:
                mode = "aléatoire" if shuffle else "lecture"
                self._show_overlay_notice("ENVOYÉ À FEISHIN", f"{label} : {len(song_ids)} titres en mode {mode}.")
            self._schedule_temp_playlist_cleanup(playlist_id)

        self._run_subsonic_async(create, done)

    def _schedule_temp_playlist_cleanup(self, playlist_id: str) -> None:
        self.feishin_temp_playlists.add(str(playlist_id))
        def cleanup() -> None:
            time.sleep(45)
            try:
                self.subsonic.delete_playlist(str(playlist_id))
                log.info("Removed temporary Feishin playlist %s", playlist_id)
            except Exception as exc:
                log.warning("Temporary Feishin playlist cleanup failed: %s", exc)
            self.feishin_temp_playlists.discard(str(playlist_id))
        threading.Thread(target=cleanup, name="WinHubPlaylistCleanup", daemon=True).start()

    def _request_feishin_tracks(self, start_index: int = 0) -> None:
        if not self.feishin_ready:
            self._show_overlay_notice("FEISHIN NON CONNECTÉ", "La navigation bibliothèque Feishin nécessite Remote connecté.")
            return
        request_id = uuid.uuid4().hex
        self.feishin_pending_requests[request_id] = ("tracks", start_index)
        self._feishin_send("tracks-request", limit=60, startIndex=start_index, requestId=request_id)
        self._show_overlay_notice("CHARGEMENT DES TITRES", "Demande des morceaux à Feishin…", back_action=self._show_overlay_music)
        self.root.after(16000, lambda rid=request_id: self._expire_feishin_request(rid))

    def _request_feishin_albums(self, start_index: int = 0) -> None:
        if not self.feishin_ready:
            self._show_overlay_notice("FEISHIN NON CONNECTÉ", "La navigation bibliothèque Feishin nécessite Remote connecté.")
            return
        request_id = uuid.uuid4().hex
        self.feishin_pending_requests[request_id] = ("albums", start_index)
        self._feishin_send("albums-request", limit=60, startIndex=start_index, requestId=request_id)
        self._show_overlay_notice("CHARGEMENT DES ALBUMS", "Demande des albums à Feishin…", back_action=self._show_overlay_music)
        self.root.after(16000, lambda rid=request_id: self._expire_feishin_request(rid))

    def _expire_feishin_request(self, request_id: str) -> None:
        if not self._closed and request_id in self.feishin_pending_requests:
            self.feishin_pending_requests.pop(request_id, None)
            self._show_overlay_notice("DÉLAI DÉPASSÉ", "Feishin n'a pas répondu à la demande de bibliothèque.")

    def _open_all_songs(self) -> None:
        self.feishin_browser_tracks = []
        self._request_feishin_tracks(0)

    def _track_label(self, item: dict) -> str:
        return f"{item.get('name') or item.get('title') or 'Titre inconnu'}  —  {item.get('artistName') or item.get('artist') or 'Artiste inconnu'}"

    def _play_browser_track(self, item: dict) -> None:
        track_id = item.get("id")
        if track_id:
            self._feishin_send("play-track", id=str(track_id), playType="now", requestId=uuid.uuid4().hex)

    def _open_albums(self) -> None:
        self.feishin_browser_albums = []
        self._request_feishin_albums(0)

    def _open_remote_album_actions(self, album: dict) -> None:
        if not self._overlay_exists() or self.overlay_body is None:
            return
        self.overlay_page = "album-actions"
        self._clear_overlay_body()
        album_name = str(album.get("name") or "Album")
        artist = str(album.get("albumArtistName") or "")
        tk.Label(self.overlay_body, text=f"{album_name.upper()}  •  {artist}", bg="#0D1424", fg=TEXT,
                 font=("Segoe UI", 10, "bold"), wraplength=780).pack(pady=(14, 12))
        row = tk.Frame(self.overlay_body, bg="#0D1424")
        row.pack()
        album_id = str(album.get("id") or "")
        self._add_overlay_button(row, "LIRE L'ALBUM", "Lecture",
                                 lambda: self._feishin_send("play-album", id=album_id, playType="now", requestId=uuid.uuid4().hex),
                                 width=20, button_pady=13)
        self._add_overlay_button(row, "ALÉATOIRE", "Mélange",
                                 lambda: self._feishin_send("play-album", id=album_id, playType="shuffle", requestId=uuid.uuid4().hex),
                                 width=20, button_pady=13, normal_bg="#18373D", active_bg="#255761")
        self._add_overlay_button(row, "RETOUR", "Albums", self._open_albums,
                                 width=18, button_pady=13, normal_bg="#232E42", active_bg="#384A69")
        self._set_overlay_geometry(960, 260)
        self._highlight_overlay_btn()

    def _open_artists(self) -> None:
        if not self._require_server_config():
            return
        self._show_overlay_notice("CHARGEMENT DES ARTISTES", "Récupération des artistes depuis le serveur…", back_action=self._show_overlay_music)
        self._run_subsonic_async(self.subsonic.get_artists, self._artists_loaded)

    def _artists_loaded(self, artists, error) -> None:
        if error:
            self._show_overlay_notice("ERREUR ARTISTES", error, back_action=self._show_overlay_music)
            return
        self._show_browser_list("ARTISTES", artists or [], self._open_artist_albums,
                                item_label=lambda item: str(item.get("name") or "Artiste inconnu"))

    def _open_artist_albums(self, artist: dict) -> None:
        artist_id = str(artist.get("id") or "")
        name = str(artist.get("name") or "Artiste")
        if not artist_id:
            return
        self._show_overlay_notice("CHARGEMENT DE L'ARTISTE", f"Récupération des albums de {name}…", back_action=self._open_artists)
        self._run_subsonic_async(lambda: self.subsonic.get_artist(artist_id),
                                 lambda albums, error: self._artist_albums_loaded(name, albums, error))

    def _artist_albums_loaded(self, artist_name: str, albums, error) -> None:
        if error:
            self._show_overlay_notice("ERREUR ALBUMS", error, back_action=self._open_artists)
            return
        self._show_browser_list(f"ALBUMS DE {artist_name.upper()}", albums or [], self._open_remote_album_actions,
                                item_label=lambda item: f"{item.get('name', 'Album inconnu')}  •  {item.get('songCount', '?')} titres")

    def _open_favorites(self) -> None:
        if not self._require_server_config():
            return
        self._show_overlay_notice("CHARGEMENT DES FAVORIS", "Récupération des titres favoris…", back_action=self._show_overlay_music)
        self._run_subsonic_async(self.subsonic.get_favorites, self._favorites_loaded)

    def _favorites_loaded(self, songs, error) -> None:
        if error:
            self._show_overlay_notice("ERREUR FAVORIS", error, back_action=self._show_overlay_music)
            return
        songs = songs or []
        if not songs:
            self._show_overlay_notice("AUCUN FAVORI", "Aucun titre favori trouvé sur le serveur.", back_action=self._show_overlay_music)
            return
        self._show_browser_list(f"FAVORIS  •  {len(songs)} TITRES", songs, self._play_browser_track,
                                item_label=self._track_label)

    def _open_recent(self) -> None:
        if not self._require_server_config():
            return
        self._show_overlay_notice("CHARGEMENT DES RÉCENTS", "Récupération des albums récents…", back_action=self._show_overlay_music)
        self._run_subsonic_async(self.subsonic.get_recent_albums, self._recent_loaded)

    def _recent_loaded(self, albums, error) -> None:
        if error:
            self._show_overlay_notice("ERREUR RÉCENTS", error, back_action=self._show_overlay_music)
            return
        self._show_browser_list("ALBUMS RÉCENTS", albums or [], self._open_remote_album_actions,
                                item_label=lambda item: f"{item.get('name', 'Album inconnu')}  —  {item.get('artist', item.get('artistName', ''))}")

    def _run_overlay_action(self, action) -> None:
        self._play_ui_sound("click")
        selected_title = "unknown"
        try:
            if self.overlay_items:
                selected_title = str(self.overlay_items[self.overlay_selected % len(self.overlay_items)].get("title", "unknown"))
        except Exception:
            pass
        self._last_overlay_action_title = selected_title
        log.info("WinBar action invoked: selected=%s callback=%s mode=%s",
                 selected_title, getattr(action, "__name__", type(action).__name__), self._active_mode)
        try:
            action()
        except Exception:
            log.exception("Quick bar action failed (selected=%s)", selected_title)
            self.feishin_error = "The selected action failed; see win_hub.log"
            self._refresh_feishin_overlay()

    def toggle_console_overlay(
        self,
        play_sound: bool = True,
        open_shutdown_confirm: bool = False,
        open_bt_confirm: bool = False,
    ) -> None:
        if self._closed or self._exiting_to_desktop or self._pc_mode_transitioning:
            return
        if play_sound:
            self._play_ui_sound("click")
        if self._overlay_exists():
            self._cancel_overlay_focus_guard()
            win = self.overlay_win
            prev = self.overlay_prev_fg
            shield_gen = self._engage_closing_focus_shield() if (not self._closed and not self._exiting_to_desktop) else None
            self.overlay_win = None
            self.overlay_prev_fg = None
            self.overlay_items.clear()
            self.overlay_status_label = None
            self.overlay_body = None
            self.overlay_track_label = None
            self.overlay_track_details_label = None
            self.overlay_connection_label = None
            self.overlay_main_volume_label = None
            self.overlay_brightness_label = None
            self.overlay_progress = None
            self.overlay_title_label = None
            self.overlay_close_label = None
            self.overlay_navigation_label = None
            self.overlay_language_button = None
            self.overlay_language_buttons = {}
            self.overlay_fixed_labels = []
            try:
                if win is not None:
                    win.destroy()
            except tk.TclError:
                pass
            self._sync_input_firewall_state()
            if not self._closed and not self._exiting_to_desktop:
                target_to_restore = None
                use_focus_input = False
                fallback_cb = None
                if self._active_mode == "pc":
                    # Return to the exact desktop/app window that was foreground
                    # before WinBar opened; never show the hidden main Hub here.
                    if prev and _hwnd_is_valid(prev):
                        target_to_restore = prev
                    else:
                        def _desktop_fallback() -> None:
                            try:
                                desktop_hwnd = user32.FindWindowW("Progman", None) or user32.FindWindowW("Shell_TrayWnd", None)
                                if desktop_hwnd:
                                    bring_hwnd_to_front(int(desktop_hwnd))
                            except Exception:
                                log.debug("Could not restore Windows desktop focus after WinBar", exc_info=True)
                        fallback_cb = _desktop_fallback
                elif self.bluetooth_settings_active:
                    target = self._find_bluetooth_dialog_hwnd() or self.bluetooth_add_dialog_hwnd
                    if not target and prev and self._is_bluetooth_window(prev):
                        target = prev
                    if not target and not self.bluetooth_settings_hidden and not self._bt_add_dialog_seen:
                        target = self.bluetooth_settings_hwnd
                    if target and _hwnd_is_valid(target):
                        target_to_restore = target
                    elif self.bluetooth_settings_hidden or self._bt_add_dialog_seen:
                        log.warning("WinBar closed but Add-device dialog HWND is unavailable; hidden Settings will not be restored")
                elif prev and _hwnd_is_valid(prev):
                    target_to_restore = prev
                    use_focus_input = (self._active_mode == "tv")
                else:
                    if self._active_mode == "tv":
                        kodi_hwnd = (
                            find_window_by_pids_or_keywords(self._launch_target_pids, ["kodi", "xbmc"])
                            or find_app_window(["kodi", "xbmc"])
                        )
                        if kodi_hwnd:
                            target_to_restore = kodi_hwnd
                            use_focus_input = True
                        else:
                            fallback_cb = self.show_hub
                    else:
                        pn = find_app_window(["playnite"])
                        if pn:
                            target_to_restore = pn
                        else:
                            fallback_cb = self.show_hub
                self._restore_target_after_input_release(
                    target_to_restore,
                    use_focus_input=use_focus_input,
                    fallback_callback=fallback_cb,
                    shield_gen=shield_gen,
                )
            elif shield_gen is not None:
                self._cancel_focus_shield()
            return

        self.pad.sync_neutral_baseline()
        self._dir_hold = 0
        self._dir_repeat_at = time.monotonic() + 0.25
        self.overlay_prev_fg = top_level_hwnd(get_foreground_window())
        try:
            # Only normalize root when on the main Hub; in TV/Console/PC modes keep
            # Kodi/Playnite/Explorer untouched behind the detached JENNALZBar.
            if self._active_mode == "hub":
                if self.root.state() == "withdrawn":
                    self.root.deiconify()
                if self.root.state() == "iconic":
                    self.root.state("normal")
                self.root.attributes("-topmost", False)
        except tk.TclError:
            log.debug("Could not normalize JENNALZHub host before opening WinBar", exc_info=True)

        win = tk.Toplevel(self.root)
        self.overlay_win = win
        self._sync_input_firewall_state()
        # Keep hidden until widgets + geometry are fully constructed (prevents blank/grey rectangle).
        win.withdraw()
        self.overlay_items = []
        self.overlay_selected = 0
        self.overlay_fixed_labels = []
        try:
            win.transient("")
        except tk.TclError:
            log.debug("Could not detach WinBar from Tk transient ownership", exc_info=True)
        win.overrideredirect(True)
        win.configure(bg="#0D1424", cursor="none")
        win.attributes("-topmost", True)

        self._refresh_ui_scale(win)
        _, _, _, _, work_w, _ = _get_monitor_metrics(win)

        def _entry_typing(event=None) -> bool:
            return isinstance(getattr(event, "widget", None), (tk.Entry, tk.Text))

        def _overlay_dir(delta: int):
            def handler(event=None):
                if delta in (-1, 1) and _entry_typing(event):
                    return None
                self._handle_direction(delta)
                return "break"
            return handler

        def _overlay_confirm(event=None):
            if _entry_typing(event) and getattr(event, "keysym", "") == "space":
                return None
            self._handle_confirm()
            return "break"

        def _overlay_back(event=None):
            self._handle_back()
            return "break"

        def _overlay_o_key(event=None):
            if _entry_typing(event):
                return None
            self._on_global_o_hotkey()
            return "break"

        for key, cb in (
            ("<Left>", _overlay_dir(-1)),
            ("<Right>", _overlay_dir(1)),
            ("<Up>", _overlay_dir(-2)),
            ("<Down>", _overlay_dir(2)),
            ("<Return>", _overlay_confirm),
            ("<KP_Enter>", _overlay_confirm),
            ("<space>", _overlay_confirm),
            ("<Escape>", _overlay_back),
            ("<o>", _overlay_o_key),
            ("<O>", _overlay_o_key),
        ):
            win.bind(key, cb)

        top_bar = tk.Frame(win, bg="#0D1424")
        top_bar.pack(fill="x", padx=self._s(16), pady=(self._s(10), self._s(4)))
        top_bar.grid_columnconfigure(0, weight=1, minsize=0)
        top_bar.grid_columnconfigure(1, weight=0)
        top_bar.grid_columnconfigure(2, weight=0)
        self.overlay_title_label = tk.Label(
            top_bar, text=self._t("JENNALZBar"), fg=TEXT, bg="#0D1424",
            font=("Segoe UI", self._f(10.5, 9), "bold"), anchor="w", padx=0,
        )
        self.overlay_title_label.grid(row=0, column=0, sticky="ew", padx=(0, self._s(8)))
        language_group = tk.Frame(top_bar, bg="#0D1424")
        language_group.grid(row=0, column=1, padx=(self._s(4), self._s(10)), sticky="e")
        self.overlay_language_buttons = {}
        for language_code, label in (("en", "EN"), ("fr", "FR")):
            button = tk.Button(
                language_group, text=label,
                command=lambda code=language_code: self._set_language(code),
                bg="#1E3352", fg=TEXT, activebackground="#2D4C7A", activeforeground="#FFFFFF",
                relief="flat", bd=0, padx=self._s(10), pady=self._s(4),
                font=("Segoe UI", self._f(9, 8), "bold"), takefocus=False,
                highlightthickness=0, cursor="none", width=3,
            )
            button.pack(side="left", padx=2)
            self.overlay_language_buttons[language_code] = button
        self._refresh_overlay_language_controls()
        close_hint = "PS / O : FERMER"
        self.overlay_close_label = tk.Label(
            top_bar, text=self._t(close_hint),
            fg=ACCENT, bg="#0D1424", font=("Segoe UI", self._f(9, 8), "bold"), anchor="e", padx=0,
        )
        self.overlay_close_label.grid(row=0, column=2, sticky="e")
        navigation_hint = "← / → : DÉPLACER   •   ✕ : VALIDER"
        self.overlay_navigation_label = tk.Label(
            win, text=self._t(navigation_hint),
            fg=ACCENT, bg="#0D1424", font=("Segoe UI", self._f(9.5, 8), "bold"),
        )
        self.overlay_navigation_label.pack(fill="x", padx=self._s(16), pady=(0, self._s(4)))

        status_wrap = max(self._s(320), min(self._s(1280), work_w - self._s(80)))
        self.overlay_status_label = tk.Label(
            win, text=self._format_status_line(), fg=MUTED, bg="#0D1424",
            font=("Segoe UI", self._f(9.5, 8), "bold"), anchor="w", justify="left", wraplength=status_wrap,
        )
        self.overlay_status_label.pack(fill="x", padx=self._s(20), pady=(0, self._s(6)))
        self.overlay_body = tk.Frame(win, bg="#0D1424")
        self.overlay_body.pack(fill="both", expand=True, padx=self._s(10), pady=(0, self._s(8)))

        if open_shutdown_confirm:
            self._show_overlay_shutdown_confirm()
        elif open_bt_confirm:
            self._show_bt_confirm_prompt()
        else:
            self._show_overlay_main()

        win.update_idletasks()
        win.deiconify()
        win.update_idletasks()
        log.info(
            "WinBar input shield: mode=%s, activate=True, previous_foreground=%s",
            self._active_mode, self.overlay_prev_fg,
        )
        self._raise_overlay(win, activate=True)
        try:
            win.update()
        except tk.TclError:
            pass
        win.after(90, lambda w=win: self._raise_overlay(w, activate=True) if w.winfo_exists() else None)
        self._schedule_overlay_focus_guard(win, 120)
        self._fetch_statuses_async()

    def move_overlay(self, delta: int) -> None:
        if not self.overlay_items:
            return
        new_selected = (self.overlay_selected + delta) % len(self.overlay_items)
        if new_selected != self.overlay_selected:
            self.overlay_selected = new_selected
            self._play_ui_sound("swipe")
        self._highlight_overlay_btn()
        self._ensure_overlay_selection_visible()
        if self._overlay_exists() and self.overlay_win is not None:
            try:
                self.overlay_win.update_idletasks()
            except tk.TclError:
                pass

    def _ensure_overlay_selection_visible(self) -> None:
        if self.overlay_browser_canvas is None or not self.overlay_items:
            return
        try:
            item = self.overlay_items[self.overlay_selected]
            holder = item["holder"]
            canvas = self.overlay_browser_canvas
            if not holder.winfo_exists() or not canvas.winfo_exists():
                return
            top = holder.winfo_y()
            bottom = top + max(holder.winfo_height(), 28)
            view_top = canvas.canvasy(0)
            view_bottom = view_top + canvas.winfo_height()
            region = canvas.bbox("all")
            region_height = region[3] if region else 1
            if top < view_top:
                canvas.yview_moveto(max(0.0, top / max(1, region_height)))
            elif bottom > view_bottom:
                target = max(0, bottom - canvas.winfo_height())
                canvas.yview_moveto(min(1.0, target / max(1, region_height)))
        except (tk.TclError, IndexError, KeyError):
            pass

    def _highlight_overlay_btn(self) -> None:
        for idx, item in enumerate(self.overlay_items):
            holder, btn = item["holder"], item["btn"]
            if not holder.winfo_exists() or not btn.winfo_exists():
                continue
            selected = idx == self.overlay_selected
            disabled = bool(item.get("disabled"))
            if selected:
                holder.configure(bg=MINT, padx=2, pady=2)
                visible_title = self._t(item["title"])
                visible_sub = self._t(item["sub"])
                text = f"▶ {visible_title} ◀\n{visible_sub}" if visible_sub else visible_title
                btn.configure(
                    text=text,
                    bg="#263244" if disabled else item["active_bg"],
                    fg="#7A879D" if disabled else "#FFFFFF",
                    state=tk.DISABLED if disabled else tk.NORMAL,
                )
            else:
                holder.configure(bg="#0D1424", padx=3, pady=3)
                visible_title = self._t(item["title"])
                visible_sub = self._t(item["sub"])
                text = f"{visible_title}\n{visible_sub}" if visible_sub else visible_title
                btn.configure(
                    text=text, bg="#182235" if disabled else item["normal_bg"],
                    fg="#68768D" if disabled else TEXT,
                    state=tk.DISABLED if disabled else tk.NORMAL,
                )

    def activate_overlay(self) -> None:
        if not self.overlay_items:
            return
        btn = self.overlay_items[self.overlay_selected % len(self.overlay_items)]["btn"]
        if btn.winfo_exists():
            btn.invoke()

    def _format_status_line(self) -> str:
        bat = get_battery_text()
        pad = self.pad.device_name or self._t("Manette absente")
        if self.pad.controller_mapped:
            ps = "PS : SDL GUIDE"
        elif self.pad.ps_btn_idx is not None:
            ps = f"PS #{self.pad.ps_btn_idx}"
        else:
            ps = self._t("PS : non mappé")
        music = self._t("Feishin : OK" if self.feishin_ready else "Feishin : OFF")
        ds4 = f"   •   DS4Windows : {self._t(self._ds4windows_status_text())}" if self._active_mode == "pc" else ""
        return f"{bat}   •   Wi-Fi : {self.last_wifi}   •   BT : {self.last_bt}   •   {pad}   •   {ps}   •   {music}{ds4}"

    def _run_ps_async(self, script: str, callback=None) -> None:
        if not IS_WINDOWS or self._closed or self._exiting_to_desktop:
            if callback:
                callback(1, "Windows only")
            return
        try:
            proc = subprocess.Popen(
                ["powershell.exe", "-STA", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-Command", script],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=NO_WINDOW_FLAGS,
            )
        except Exception as exc:
            if callback:
                callback(1, str(exc))
            return

        def watch() -> None:
            if self._closed or self._exiting_to_desktop:
                try:
                    proc.kill()
                except Exception:
                    pass
                return
            try:
                code = proc.poll()
                if code is None:
                    self.root.after(90, watch)
                    return
                out = proc.stdout.read() if proc.stdout else ""
                if proc.stdout:
                    try:
                        proc.stdout.close()
                    except Exception:
                        pass
                if callback and not self._closed and not self._exiting_to_desktop:
                    callback(code, out.strip())
            except Exception:
                pass
        self.root.after(90, watch)


    def _fetch_statuses_async(self) -> None:
        try:
            self.last_wifi = "ON" if _windows_wifi_radio_is_on() else "OFF"
        except Exception:
            self.last_wifi = "N/A"
            log.exception("Could not read Wi-Fi radio state")
        if getattr(self, "_bt_manual_override_until", 0.0) > time.monotonic():
            if self.overlay_status_label is not None:
                try:
                    if self.overlay_status_label.winfo_exists():
                        self.overlay_status_label.configure(text=self._format_status_line())
                except tk.TclError:
                    pass
            if self.overlay_page == "bluetooth":
                self._show_overlay_bluetooth()
            return
        script = _build_bluetooth_winrt_script("status")

        def done(code: int, out: str) -> None:
            if self._closed or self._exiting_to_desktop:
                return
            if getattr(self, "_bt_manual_override_until", 0.0) <= time.monotonic():
                lines = [line.strip() for line in (out or "").splitlines() if line.strip()]
                state_value = next((line.split("=", 1)[1].strip() for line in reversed(lines) if line.startswith("BT=")), None)
                error_detail = next((line.split("=", 1)[1].strip() for line in reversed(lines) if line.startswith("BT_ERROR=")), "")
                service_state = next((line.split("=", 1)[1].strip() for line in lines if line.startswith("BT_FALLBACK_SERVICE=")), "inconnu")
                device_count = next((line.split("=", 1)[1].strip() for line in lines if line.startswith("BT_FALLBACK_DEVICES=")), "?")
                if code == 0 and state_value in ("ON", "OFF"):
                    self.last_bt = state_value
                    if not self.feishin_error.startswith("Bluetooth non modifié"):
                        self.feishin_error = ""
                    log.debug("Bluetooth radio status refreshed: %s", state_value)
                else:
                    self.last_bt = "INDISPONIBLE"
                    self.feishin_error = (
                        f"Bluetooth non détecté par WinRT : {error_detail[:120]} "
                        f"(bthserv={service_state}, périphériques={device_count})"
                    )
                    log.warning("Bluetooth status unavailable (code=%s): %s; bthserv=%s; devices=%s",
                                code, error_detail or out, service_state, device_count)
            if self.overlay_status_label is not None:
                try:
                    if self.overlay_status_label.winfo_exists():
                        self.overlay_status_label.configure(text=self._format_status_line())
                except tk.TclError:
                    pass
            if self.overlay_page == "bluetooth":
                self._show_overlay_bluetooth()
        self._run_ps_async(script, done)


    def _toggle_bluetooth_radio(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        if getattr(self, "_bluetooth_cycle_in_progress", False):
            log.info("Manual Bluetooth toggle ignored while DS4 handoff OFF/ON cycle is running")
            return
        turn_on = self.last_bt != "ON"
        target_state = "ON" if turn_on else "OFF"
        self.feishin_error = f"Changement Bluetooth ({target_state})…"
        self._refresh_feishin_overlay()
        log.info("Bluetooth radio toggle requested: target=%s, current=%s, mode=%s",
                 target_state, self.last_bt, self._active_mode)
        script = _build_bluetooth_winrt_script("set", target_state)

        def done(code: int, out: str) -> None:
            if self._closed or self._exiting_to_desktop:
                return
            lines = [line.strip() for line in (out or "").splitlines() if line.strip()]
            ok_state = next((line.split("=", 1)[1].strip() for line in reversed(lines) if line.startswith("OK=")), None)
            error_detail = next((line.split("=", 1)[1].strip() for line in reversed(lines) if line.startswith("BT_ERROR=")), "")
            settings_required = any(line == "BT_SETTINGS_REQUIRED=1" for line in lines)
            service_state = next((line.split("=", 1)[1].strip() for line in lines if line.startswith("BT_FALLBACK_SERVICE=")), "inconnu")
            device_count = next((line.split("=", 1)[1].strip() for line in lines if line.startswith("BT_FALLBACK_DEVICES=")), "?")
            if code == 0 and ok_state in ("ON", "OFF"):
                self.last_bt = ok_state
                self._bt_manual_override_until = time.monotonic() + 2.5
                self.feishin_error = ""
                log.info("Bluetooth radio confirmed by Windows: %s", ok_state)
            else:
                self.last_bt = self.last_bt if self.last_bt in ("ON", "OFF") else "INDISPONIBLE"
                detail = error_detail or (lines[-1] if lines else f"PowerShell exit code {code}")
                if settings_required:
                    self.feishin_error = (
                        f"Bluetooth non modifié automatiquement : {detail[:120]}. "
                        f"Service bthserv : {service_state} ; périphériques : {device_count}. "
                        "Ouverture des paramètres Windows…"
                    )
                    log.error("Bluetooth WinRT toggle failed; fallback diagnostics service=%s devices=%s detail=%s",
                              service_state, device_count, detail)
                    self._bt_manual_override_until = time.monotonic() + 8.0
                    self.root.after(120, self._open_windows_bluetooth_settings_fallback)
                else:
                    self.feishin_error = f"Bluetooth non modifié : {detail[:220]}"
                    log.error("Bluetooth radio toggle failed (target=%s, code=%s): %s", target_state, code, detail)
                    self._bt_manual_override_until = time.monotonic() + 2.5
            if self.overlay_status_label is not None and self.overlay_status_label.winfo_exists():
                try:
                    self.overlay_status_label.configure(text=self._format_status_line())
                except tk.TclError:
                    pass
            if self.overlay_page == "bluetooth":
                self._show_overlay_bluetooth()
            self._refresh_feishin_overlay()

        self._run_ps_async(script, done)

    def _open_windows_bluetooth_settings_fallback(self) -> None:
        """Release JENNALZBar focus and open Windows Bluetooth Settings as an honest fallback."""
        if self._closed or self._exiting_to_desktop:
            return
        try:
            if self._overlay_exists():
                self._close_overlay_without_focus_restore()
            try:
                os.startfile("ms-settings:bluetooth")
            except Exception:
                subprocess.Popen(
                    ["explorer.exe", "ms-settings:bluetooth"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=DETACHED_PROCESS_FLAGS | CREATE_NEW_PROCESS_GROUP_FLAGS | NO_WINDOW_FLAGS,
                )
            log.info("Opened Windows Bluetooth Settings fallback after an unconfirmed radio operation")
        except Exception:
            log.exception("Could not open Windows Bluetooth Settings fallback")
            try:
                self._show_messagebox(
                    "warning",
                    "JENNALZHub — Bluetooth",
                    "Windows n'a pas confirmé le changement Bluetooth. Ouvre Paramètres > Bluetooth et appareils pour vérifier la radio.",
                    parent=self.root,
                )
            except Exception:
                log.exception("Could not show Bluetooth Settings fallback message")

    def _toggle_wifi(self) -> None:
        """Toggle Wi-Fi only when the dedicated Wi-Fi tile was deliberately activated."""
        if self._closed or self._exiting_to_desktop:
            return
        guard_until = float(getattr(self, "_return_to_hub_guard_until", 0.0) or 0.0)
        if time.monotonic() < guard_until:
            log.warning(
                "Blocked stale Wi-Fi activation during RETOUR HUB guard (last WinBar action=%s)",
                getattr(self, "_last_overlay_action_title", "unknown"),
            )
            return
        log.info(
            "Direct one-press Wi-Fi toggle requested (current reported state=%s, last WinBar action=%s, mode=%s)",
            self.last_wifi, getattr(self, "_last_overlay_action_title", "unknown"), self._active_mode,
        )
        self._perform_wifi_toggle()

    def _perform_wifi_toggle(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        guard_until = float(getattr(self, "_return_to_hub_guard_until", 0.0) or 0.0)
        if time.monotonic() < guard_until:
            log.warning("Blocked Wi-Fi radio operation while RETOUR HUB guard is active")
            return
        try:
            before = _windows_wifi_radio_is_on()
            enabled = _toggle_windows_wifi_radio()
            self.last_wifi = "ON" if enabled else "OFF"
            log.info(
                "JENNALZHub Wi-Fi radio toggled directly (before=%s, after=%s)",
                "ON" if before else "OFF", self.last_wifi,
            )
            self.root.after(900, self._fetch_statuses_async)
        except Exception as exc:
            self.last_wifi = "ERROR"
            log.exception("JENNALZHub direct Wi-Fi radio toggle failed")
            if self.overlay_status_label is not None:
                try:
                    if self.overlay_status_label.winfo_exists():
                        self.overlay_status_label.configure(
                            text=self._format_status_line() + f"   •   Wi-Fi: {exc}"
                        )
                except tk.TclError:
                    pass
            try:
                self._show_messagebox(
                    "warning",
                    "JENNALZHub — Wi-Fi",
                    f"Windows n'a pas pu changer l'état du Wi-Fi.\n\n{exc}",
                    parent=self.overlay_win if self._overlay_exists() else self.root,
                )
            except Exception:
                pass

    def _show_overlay_bluetooth(self) -> None:
        """Show controller-first Bluetooth ON/OFF, pairing and close controls."""
        prev_selected = self.overlay_selected if self.overlay_page == "bluetooth" else 0
        self.overlay_page = "bluetooth"
        self._clear_overlay_body()
        if not self._overlay_exists() or self.overlay_body is None:
            return

        bt_state = self.last_bt if self.last_bt in ("ON", "OFF", "INDISPONIBLE") else "..."
        _, _, _, _, work_w, _ = _get_monitor_metrics(self.overlay_win)
        self._register_overlay_label(
            tk.Label(
                self.overlay_body,
                text=(f"BLUETOOTH ({bt_state}) — CONTROLLER" if self.language == "en"
                      else f"BLUETOOTH ({bt_state}) — CONTRÔLE À LA MANETTE"),
                bg="#0D1424", fg=MINT if bt_state == "ON" else "#F0B7A8",
                font=("Segoe UI", self._f(12, 9), "bold"),
            ),
            lambda s=bt_state: (
                f"BLUETOOTH ({s}) — CONTROLLER" if self.language == "en"
                else f"BLUETOOTH ({s}) — CONTRÔLE À LA MANETTE"
            ),
        ).pack(pady=(self._s(6), self._s(4)))
        self._register_overlay_label(
            tk.Label(
                self.overlay_body,
                text=(
                    ("BT ON / OFF: switch the Windows Bluetooth radio.\n"
                     "ADD A DEVICE: open the native Windows pairing flow.\n"
                     "CLOSE PAIRING: close the pairing dialog and return to JENNALZHub.")
                    if self.language == "en" else
                    ("BT ON / OFF : active ou coupe la radio Bluetooth directement.\n"
                     "AJOUTER UN APPAREIL : ouvre directement le sélecteur Windows natif.\n"
                     "FERMER L'AJOUT : ferme le dialogue et revient dans JENNALZHub.")
                ),
                bg="#0D1424", fg=MUTED,
                font=("Segoe UI", self._f(10, 8)), justify="center",
                wraplength=max(self._s(420), min(self._s(1080), work_w - self._s(120))),
            ),
            lambda: (
                ("BT ON / OFF: switch the Windows Bluetooth radio.\n"
                 "ADD A DEVICE: open the native Windows pairing flow.\n"
                 "CLOSE PAIRING: close the pairing dialog and return to JENNALZHub.")
                if self.language == "en" else
                ("BT ON / OFF : active ou coupe la radio Bluetooth directement.\n"
                 "AJOUTER UN APPAREIL : ouvre directement le sélecteur Windows natif.\n"
                 "FERMER L'AJOUT : ferme le dialogue et revient dans JENNALZHub.")
            ),
        ).pack(padx=self._s(24), pady=(0, self._s(12)))

        row = tk.Frame(self.overlay_body, bg="#0D1424")
        self._prepare_overlay_button_row(row, 4, pady=(2, 8))
        self._add_overlay_button(
            row, "BT ON / OFF", f"{self._t('État :')} {bt_state}",
            self._toggle_bluetooth_radio, width=17, compact=True,
            normal_bg="#18373D" if bt_state == "ON" else "#3C283A",
            active_bg="#255761" if bt_state == "ON" else "#68405E",
            sub_fn=lambda s=bt_state: f"{self._t('État :')} {s}",
        )
        self._add_overlay_button(
            row, "AJOUTER", "Ajouter un appareil",
            self.open_bluetooth_settings, width=17, compact=True,
        )
        self._add_overlay_button(
            row, "FERMER L'AJOUT", "Revenir à JENNALZHub",
            self.close_bluetooth_settings, width=17, compact=True,
            normal_bg="#422235", active_bg="#693453",
        )
        self._add_overlay_button(
            row, "RETOUR", "Menu JENNALZHub",
            self._show_overlay_main, width=17, compact=True,
            normal_bg="#232E42", active_bg="#384A69",
        )
        self.overlay_selected = min(prev_selected, max(0, len(self.overlay_items) - 1))
        self._set_overlay_geometry(1240, 440)
        self._highlight_overlay_btn()

    def _close_overlay_without_focus_restore(self) -> None:
        if not self._overlay_exists():
            return
        self._cancel_overlay_focus_guard()
        win = self.overlay_win
        self.overlay_win = None
        self.overlay_prev_fg = None
        self.overlay_items.clear()
        self.overlay_status_label = None
        self.overlay_body = None
        self.overlay_track_label = None
        self.overlay_track_details_label = None
        self.overlay_connection_label = None
        self.overlay_main_volume_label = None
        self.overlay_brightness_label = None
        self.overlay_progress = None
        self.overlay_title_label = None
        self.overlay_close_label = None
        self.overlay_navigation_label = None
        self.overlay_language_button = None
        self.overlay_language_buttons = {}
        self.overlay_fixed_labels = []
        try:
            if win is not None:
                win.destroy()
        except tk.TclError:
            pass
        self._sync_input_firewall_state()

    def _find_bluetooth_settings_window(self) -> int | None:
        """Trouve la fenêtre Paramètres Bluetooth sans prendre une autre fenêtre Settings."""
        if not IS_WINDOWS:
            return None
        candidates: list[tuple[int, int]] = []

        def enum_cb(hwnd, _lparam):
            try:
                value = int(hwnd) if isinstance(hwnd, int) else int(getattr(hwnd, "value", 0) or 0)
                if not value or not _hwnd_is_visible(value):
                    return True
                title = get_window_title(value).casefold()
                if not title:
                    return True
                explicit = any(x in title for x in (
                    "bluetooth", "bluetooth et appareils", "bluetooth & devices",
                    "bluetooth et autres appareils",
                ))
                generic = any(x in title for x in ("paramètres", "settings"))
                if not explicit and not generic:
                    return True
                pid = get_window_pid(value)
                image = Path(get_process_image_path(pid) or "").name.casefold()
                if explicit:
                    score = 0
                elif generic and image in ("systemsettings.exe", "applicationframehost.exe"):
                    score = 1
                else:
                    return True
                candidates.append((score, top_level_hwnd(value) or value))
            except Exception:
                log.debug("Bluetooth Settings window inspection failed", exc_info=True)
            return True

        try:
            user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
        except Exception:
            log.debug("Could not enumerate Bluetooth Settings windows", exc_info=True)
        if not candidates:
            return None
        candidates.sort(key=lambda item: item[0])
        return candidates[0][1]

    def _reset_bluetooth_flow_state(self) -> None:
        """Invalidate tous les callbacks Bluetooth et nettoie l'état de la session."""
        self._bt_flow_generation += 1
        self.bluetooth_settings_active = False
        self.bluetooth_settings_hwnd = None
        self.bluetooth_settings_pid = 0
        self._bt_direct_wizard_pid = 0
        self.bluetooth_add_dialog_hwnd = None
        self.bluetooth_settings_hidden = False
        self.bluetooth_settings_hide_method = ""
        self._bt_backstage_attempted = False
        self._bt_add_dialog_seen = False
        self._bt_missing_checks = 0
        self._bt_add_trigger_in_progress = False
        self._bt_add_trigger_done = False
        self._bt_uia_invoke_succeeded = False
        self._bt_add_trigger_attempts = 0
        self._bt_launch_pending = False
        self._bt_process_name_cache.clear()
        try:
            if self._bt_focus_after_id is not None:
                self.root.after_cancel(self._bt_focus_after_id)
        except tk.TclError:
            pass
        self._bt_focus_after_id = None
        self._sync_input_firewall_state()

    def _show_bluetooth_retry_notice(self, detail: str) -> None:
        if not self._overlay_exists():
            self.toggle_console_overlay(play_sound=False)
        if not self._overlay_exists() or self.overlay_body is None:
            return
        self.overlay_page = "bt-retry"
        self._clear_overlay_body()
        tk.Label(
            self.overlay_body, text="AJOUT D'APPAREIL NON CONFIRMÉ",
            bg="#0D1424", fg="#F0B7A8", font=("Segoe UI", 11, "bold"),
        ).pack(pady=(8, 4))
        tk.Label(
            self.overlay_body, text=detail, bg="#0D1424", fg=MUTED,
            font=("Segoe UI", 9), justify="center", wraplength=900,
        ).pack(padx=22, pady=(0, 12))
        row = tk.Frame(self.overlay_body, bg="#0D1424")
        row.pack()
        self._add_overlay_button(
            row, "RÉESSAYER", "Ouvrir Ajouter un appareil",
            self._retry_bluetooth_add_device, width=24, button_pady=13,
        )
        self._add_overlay_button(
            row, "FERMER", "Retour JENNALZHub",
            self.close_bluetooth_settings, width=20, button_pady=13,
            normal_bg="#422235", active_bg="#693453",
        )
        self.overlay_selected = 0
        self._set_overlay_geometry(1050, 285)
        self._highlight_overlay_btn()
        if self.overlay_win is not None:
            self._raise_overlay(self.overlay_win, activate=True)

    def _retry_bluetooth_add_device(self) -> None:
        if not self.bluetooth_settings_active:
            self.open_bluetooth_settings()
            return
        self._close_overlay_without_focus_restore()
        dialog = self._find_bluetooth_dialog_hwnd()
        if dialog:
            self._activate_bluetooth_add_dialog(dialog)
            return
        self._bt_add_trigger_done = False
        self._bt_uia_invoke_succeeded = False
        self._bt_add_trigger_attempts = 0
        settings = self.bluetooth_settings_hwnd
        if settings and _hwnd_is_valid(settings):
            self._trigger_add_device_modal(settings)
        else:
            self._focus_bluetooth_settings()

    def _trigger_add_device_modal(self, hwnd: int) -> None:
        """Clique le bouton natif Ajouter un appareil via UI Automation, en arrière-plan."""
        if not IS_WINDOWS or not _hwnd_is_valid(hwnd) or self._closed or self._exiting_to_desktop:
            return
        if not self.bluetooth_settings_active:
            return
        existing_dialog = self._find_bluetooth_dialog_hwnd()
        if existing_dialog:
            self._bt_add_trigger_done = True
            self._bt_add_dialog_seen = True
            log.info("Bluetooth add-device dialog already visible (HWND=%s)", existing_dialog)
            self._activate_bluetooth_add_dialog(existing_dialog)
            return
        if self._bt_add_trigger_in_progress:
            log.info("Bluetooth Ajouter un appareil: duplicate trigger ignored (already running)")
            return
        if self._bt_add_trigger_done and self._bt_uia_invoke_succeeded:
            log.info("Bluetooth Ajouter un appareil: duplicate request ignored (already invoked)")
            return

        self._bt_add_trigger_in_progress = True
        self._bt_add_trigger_attempts += 1
        generation = self._bt_flow_generation
        env = os.environ.copy()
        env["WINHUB_BT_HWND"] = str(int(hwnd))
        ps_script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
Add-Type -AssemblyName System.Windows.Forms
$h = [IntPtr]::new([Int64]$env:WINHUB_BT_HWND)
$root = [System.Windows.Automation.AutomationElement]::FromHandle($h)
if ($null -eq $root) { throw 'Fenêtre Paramètres inaccessible à UI Automation.' }
$seen = New-Object System.Collections.Generic.List[string]
$pattern = '(?i)(ajouter|add|pair|associer).{0,70}(appareil|périphérique|device|bluetooth)|(bluetooth).{0,50}(ajouter|add|pair)'
$trueCondition = [System.Windows.Automation.Condition]::TrueCondition
for ($pass = 0; $pass -lt 12; $pass++) {
    try {
        $elements = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $trueCondition)
        foreach ($element in $elements) {
            try {
                $name = [string]$element.Current.Name
                if ([string]::IsNullOrWhiteSpace($name)) { continue }
                $controlType = [string]$element.Current.ControlType.ProgrammaticName
                if ($seen.Count -lt 50) {
                    $entry = $controlType + ':' + $name
                    if (-not $seen.Contains($entry)) { [void]$seen.Add($entry) }
                }
                if ($name -notmatch $pattern) { continue }
                if (-not $element.Current.IsEnabled) { continue }

                $invoked = $false
                try {
                    $invoke = $element.GetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern)
                    $invoke.Invoke()
                    $invoked = $true
                } catch { }
                if (-not $invoked) {
                    try {
                        $legacy = $element.GetCurrentPattern([System.Windows.Automation.LegacyIAccessiblePattern]::Pattern)
                        $legacy.DoDefaultAction()
                        $invoked = $true
                    } catch { }
                }
                if (-not $invoked) {
                    try {
                        $selection = $element.GetCurrentPattern([System.Windows.Automation.SelectionItemPattern]::Pattern)
                        $selection.Select()
                        $invoked = $true
                    } catch { }
                }
                if (-not $invoked) {
                    try {
                        $element.SetFocus()
                        [System.Windows.Forms.SendKeys]::SendWait('{ENTER}')
                        $invoked = $true
                    } catch { }
                }
                if ($invoked) {
                    Write-Output ('WINHUB_INVOKED:' + $controlType + ':' + $name)
                    exit 0
                }
            } catch { }
        }
    } catch { }
    Start-Sleep -Milliseconds 180
}
Write-Output ('WINHUB_ELEMENTS:' + ($seen -join ' || '))
exit 3
"""

        def run_ui_automation() -> None:
            success = False
            result_text = ""
            try:
                result = subprocess.run(
                    [
                        "powershell.exe", "-STA", "-NoProfile", "-NonInteractive",
                        "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass",
                        "-Command", ps_script,
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=9,
                    creationflags=NO_WINDOW_FLAGS,
                    check=False,
                )
                result_text = (result.stdout + " " + result.stderr).strip()
                success = result.returncode == 0 and "WINHUB_INVOKED:" in result.stdout
                if success:
                    log.info("Bluetooth UI Automation clicked Ajouter un appareil: %s", result.stdout.strip()[-180:])
                else:
                    log.warning(
                        "Bluetooth UI Automation did not invoke Ajouter un appareil (returncode=%s, details=%s)",
                        result.returncode, result_text[:600],
                    )
            except Exception as exc:
                result_text = str(exc)
                log.exception("Bluetooth UI Automation worker failed")

            try:
                self.root.after(
                    0,
                    lambda h=hwnd, ok=success, detail=result_text, gen=generation:
                        self._finish_add_device_modal_trigger(h, ok, detail, gen),
                )
            except Exception:
                log.debug("Could not schedule Bluetooth UI Automation callback", exc_info=True)

        threading.Thread(
            target=run_ui_automation,
            name="WinHubBluetoothUIAutomation",
            daemon=True,
        ).start()
        log.info(
            "Bluetooth Ajouter un appareil: UI Automation attempt %s started (HWND=%s, generation=%s)",
            self._bt_add_trigger_attempts, hwnd, generation,
        )

    def _finish_add_device_modal_trigger(
        self, hwnd: int, ui_automation_success: bool, detail: str = "", generation: int | None = None,
    ) -> None:
        if generation is not None and generation != self._bt_flow_generation:
            log.debug("Ignoring stale Bluetooth UI Automation callback (generation=%s)", generation)
            return
        if self._closed or self._exiting_to_desktop or not self.bluetooth_settings_active:
            return
        self._bt_add_trigger_in_progress = False
        if ui_automation_success:
            self._bt_add_trigger_done = True
            self._bt_uia_invoke_succeeded = True
            log.info("Bluetooth UI Automation successfully invoked the native Add-device control (Settings HWND=%s)", hwnd)
            self._wait_for_bluetooth_add_dialog(0)
            return

        existing_dialog = self._find_bluetooth_dialog_hwnd()
        if existing_dialog:
            self._bt_add_trigger_done = True
            self._bt_add_dialog_seen = True
            log.info("Bluetooth add-device dialog appeared despite UIA exit status (HWND=%s)", existing_dialog)
            self._activate_bluetooth_add_dialog(existing_dialog)
            self._schedule_bluetooth_focus_monitor(350)
            return

        if detail:
            log.debug("Bluetooth UI Automation diagnostic: %s", detail[:600])
        if self._bt_add_trigger_attempts < 2 and hwnd and _hwnd_is_valid(hwnd):
            log.info("Bluetooth Ajouter un appareil: scheduling one safe UIA retry")
            try:
                self.root.after(650, lambda h=hwnd: self._trigger_add_device_modal(h))
            except tk.TclError:
                pass
            return

        self._bt_add_trigger_done = False
        self._bt_uia_invoke_succeeded = False
        log.error("Bluetooth UI Automation could not open Add a device after safe retry; closing the Settings fallback instead of leaving it on screen")
        # Ne laisse pas l'utilisateur bloqué sur la page Paramètres si Windows
        # refuse d'ouvrir le véritable sélecteur. Revenir au Hub puis proposer
        # une nouvelle tentative évite de laisser un écran Bluetooth parasite.
        self.close_bluetooth_settings()
        self._show_bluetooth_retry_notice(
            "Windows n'a pas confirmé l'ouverture du sélecteur Ajouter un appareil. JENNALZHub a fermé la page Paramètres pour te ramener au Hub. Tu peux réessayer sans fenêtre Bluetooth laissée derrière."
        )

    def _focus_bluetooth_settings(self, attempts: int = 0, triggered_add_device: bool = False) -> None:
        if self._closed or self._exiting_to_desktop or not self.bluetooth_settings_active:
            return
        dialog_hwnd = self._find_bluetooth_dialog_hwnd()
        if dialog_hwnd:
            self._bt_add_trigger_done = True
            self._bt_add_dialog_seen = True
            log.info("Bluetooth Add-device dialog found before Settings focus (HWND=%s)", dialog_hwnd)
            self._activate_bluetooth_add_dialog(dialog_hwnd)
            self._schedule_bluetooth_focus_monitor(500)
            return

        hwnd = self.bluetooth_settings_hwnd
        if not hwnd or not _hwnd_is_valid(hwnd):
            hwnd = self._find_bluetooth_settings_window()
        if hwnd:
            root_hwnd = top_level_hwnd(hwnd) or hwnd
            self.bluetooth_settings_hwnd = root_hwnd
            self.bluetooth_settings_pid = get_window_pid(root_hwnd)
            self._bt_launch_pending = False
            bring_hwnd_to_front(root_hwnd)
            log.info(
                "Bluetooth Settings window found (HWND=%s, PID=%s, attempt=%s)",
                root_hwnd, self.bluetooth_settings_pid, attempts,
            )
            if not self._bt_add_trigger_done and not self._bt_add_trigger_in_progress:
                if not triggered_add_device:
                    try:
                        self.root.after(550, lambda h=root_hwnd: self._trigger_add_device_modal(h))
                    except tk.TclError:
                        pass
            self._schedule_bluetooth_focus_monitor(650)
            return

        if attempts < 40:
            try:
                self.root.after(
                    200,
                    lambda n=attempts + 1, done_add=triggered_add_device:
                        self._focus_bluetooth_settings(n, done_add),
                )
            except tk.TclError:
                pass
        else:
            self._bt_launch_pending = False
            log.error("Bluetooth Settings window not found after %s checks", attempts + 1)
            self._show_bluetooth_retry_notice(
                "Windows n'a pas affiché la page Bluetooth. Ferme cet avis puis réessaie depuis le Hub."
            )

    def _launch_bluetooth_settings_fallback(self, generation: int) -> None:
        """Fallback UIA route for Windows builds without the standalone wizard."""
        if generation != self._bt_flow_generation or not self.bluetooth_settings_active:
            return
        self._bt_launch_pending = True
        self._bt_direct_wizard_pid = 0
        self.bluetooth_settings_pid = 0
        log.warning("Bluetooth direct pairing wizard unavailable; using ms-settings:bluetooth fallback")
        try:
            os.startfile("ms-settings:bluetooth")  # type: ignore[attr-defined]
            log.info("Bluetooth Settings launched using ms-settings:bluetooth fallback")
        except Exception:
            try:
                subprocess.Popen(
                    ["explorer.exe", "ms-settings:bluetooth"],
                    creationflags=NO_WINDOW_FLAGS,
                )
                log.info("Bluetooth Settings launched through Explorer URI fallback")
            except Exception:
                log.exception("Could not open Bluetooth Settings fallback")
                self._bt_launch_pending = False
                self._show_bluetooth_retry_notice(
                    "Windows n'a pas pu ouvrir le sélecteur. Ferme cet avis et réessaie depuis JENNALZHub."
                )
                return
        try:
            self.root.after(200, lambda gen=generation: self._focus_bluetooth_settings(0, False)
                            if gen == self._bt_flow_generation else None)
        except tk.TclError:
            pass

    def _poll_direct_bluetooth_wizard(self, attempt: int = 0, generation: int | None = None) -> None:
        """Wait for the native Add a device window launched without Settings."""
        if generation is not None and generation != self._bt_flow_generation:
            return
        if self._closed or self._exiting_to_desktop or not self.bluetooth_settings_active:
            return
        dialog = self._find_bluetooth_dialog_hwnd()
        if dialog:
            self.bluetooth_add_dialog_hwnd = top_level_hwnd(dialog) or dialog
            self.bluetooth_settings_pid = get_window_pid(self.bluetooth_add_dialog_hwnd)
            self._bt_direct_wizard_pid = self.bluetooth_settings_pid
            self._bt_launch_pending = False
            self._bt_add_trigger_done = True
            self._bt_add_dialog_seen = True
            self._bt_missing_checks = 0
            log.info(
                "Bluetooth standalone DevicePairingWizard opened Add-device window (HWND=%s, PID=%s, checks=%s)",
                self.bluetooth_add_dialog_hwnd, self.bluetooth_settings_pid, attempt + 1,
            )
            self._activate_bluetooth_add_dialog(self.bluetooth_add_dialog_hwnd)
            self._schedule_bluetooth_focus_monitor(400)
            return

        if attempt < 19:
            try:
                self.root.after(
                    180,
                    lambda n=attempt + 1, gen=generation: self._poll_direct_bluetooth_wizard(n, gen),
                )
            except tk.TclError:
                pass
            return

        log.warning(
            "Standalone DevicePairingWizard did not expose an Add-device window after %s checks; falling back to Settings UI Automation",
            attempt + 1,
        )
        self._launch_bluetooth_settings_fallback(self._bt_flow_generation)

    def _launch_standalone_pairing_wizard(self, generation: int) -> bool:
        """Launch Windows' native Add a device wizard directly, avoiding Settings."""
        if not IS_WINDOWS:
            return False
        windows_dir = Path(os.environ.get("WINDIR", r"C:\Windows"))
        candidates = [
            windows_dir / "System32" / "DevicePairingWizard.exe",
            windows_dir / "Sysnative" / "DevicePairingWizard.exe",
            windows_dir / "SysWOW64" / "DevicePairingWizard.exe",
        ]
        exe = next((candidate for candidate in candidates if candidate.is_file()), None)
        if exe is None:
            log.info("Standalone DevicePairingWizard.exe not present; using Settings UI Automation")
            return False
        try:
            proc = subprocess.Popen(
                [str(exe)],
                cwd=str(exe.parent),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                close_fds=True,
                creationflags=DETACHED_PROCESS_FLAGS | CREATE_NEW_PROCESS_GROUP_FLAGS,
            )
            self._bt_direct_wizard_pid = int(proc.pid)
            self.bluetooth_settings_pid = int(proc.pid)
            self._bt_launch_pending = True
            log.info(
                "Bluetooth standalone pairing wizard started directly (path=%s, PID=%s)",
                exe, proc.pid,
            )
            try:
                self.root.after(180, lambda gen=generation: self._poll_direct_bluetooth_wizard(0, gen))
            except tk.TclError:
                pass
            return True
        except Exception:
            log.exception("Could not start standalone DevicePairingWizard.exe at %s", exe)
            self._bt_direct_wizard_pid = 0
            self.bluetooth_settings_pid = 0
            return False

    def open_bluetooth_settings(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        log.info("Bluetooth AJOUTER requested from mode=%s", self._active_mode)

        # Réutiliser la session ouverte : aucun second processus ni seconde fenêtre.
        if self.bluetooth_settings_active:
            log.info("Bluetooth AJOUTER: repeated request received; reusing the existing pairing session")
            dialog = self._find_bluetooth_dialog_hwnd()
            if dialog:
                self._activate_bluetooth_add_dialog(dialog)
                return
            if self._bt_launch_pending or self._bt_add_trigger_in_progress:
                log.info("Bluetooth AJOUTER: launch/trigger still running; duplicate click ignored")
                return
            settings = self.bluetooth_settings_hwnd
            if settings and _hwnd_is_valid(settings):
                if self._overlay_exists():
                    self._close_overlay_without_focus_restore()
                if not self._bt_add_trigger_done:
                    self._trigger_add_device_modal(settings)
                else:
                    bring_hwnd_to_front(settings)
                return
            # Session still active but no valid window: recover the current flow,
            # without creating a concurrent second Settings or pairing process.
            if self._bt_direct_wizard_pid:
                log.info("Bluetooth direct pairing session still tracked; waiting for its native window")
                return
            self._focus_bluetooth_settings(0, False)
            return

        log.info("Bluetooth flow started: opening native Add a device dialog")
        self._bt_flow_generation += 1
        generation = self._bt_flow_generation
        self.bluetooth_settings_active = True
        self._sync_input_firewall_state()
        self.bluetooth_settings_hwnd = None
        self.bluetooth_settings_pid = 0
        self._bt_direct_wizard_pid = 0
        self.bluetooth_add_dialog_hwnd = None
        self.bluetooth_settings_hidden = False
        self.bluetooth_settings_hide_method = ""
        self._bt_backstage_attempted = False
        self._bt_add_dialog_seen = False
        self._bt_missing_checks = 0
        self._bt_add_trigger_in_progress = False
        self._bt_add_trigger_done = False
        self._bt_uia_invoke_succeeded = False
        self._bt_add_trigger_attempts = 0
        self._bt_launch_pending = False
        self._bt_process_name_cache.clear()
        self._install_global_o_hotkey()

        self._close_overlay_without_focus_restore()
        try:
            self.root.attributes("-topmost", False)
            if IS_WINDOWS and self.root.winfo_exists():
                hwnd = top_level_hwnd(int(self.root.winfo_id()))
                if hwnd:
                    user32.SetWindowPos(
                        wintypes.HWND(hwnd), HWND_NOTOPMOST, 0, 0, 0, 0,
                        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                    )
        except tk.TclError:
            pass

        # DevicePairingWizard opens the native Add a device UI directly. This
        # is the preferred path because it never opens Bluetooth Settings behind.
        if self._launch_standalone_pairing_wizard(generation):
            return

        # Settings + UI Automation is retained only for builds without the
        # standalone Windows pairing executable.
        self._launch_bluetooth_settings_fallback(generation)

    def close_bluetooth_settings(self) -> None:
        """Ferme uniquement les fenêtres de cette session Bluetooth et revient au Hub."""
        if self._closed or self._exiting_to_desktop:
            return
        if self._overlay_exists():
            self._close_overlay_without_focus_restore()

        settings_hwnd = self.bluetooth_settings_hwnd
        dialog_hwnd = self.bluetooth_add_dialog_hwnd
        targets: list[int] = []
        for hwnd in (dialog_hwnd, settings_hwnd):
            if hwnd and _hwnd_is_valid(hwnd):
                root_hwnd = top_level_hwnd(hwnd) or hwnd
                if root_hwnd not in targets:
                    targets.append(root_hwnd)

        # Récupère les fenêtres Add-device séparées appartenant à la session suivie.
        if IS_WINDOWS:
            def enum_cb(hwnd, _lparam):
                try:
                    value = int(hwnd) if isinstance(hwnd, int) else int(getattr(hwnd, "value", 0) or 0)
                    if not value or not _hwnd_is_visible(value):
                        return True
                    title = get_window_title(value).casefold()
                    is_add_dialog = any(marker in title for marker in (
                        "ajouter un appareil", "ajouter un périphérique", "add a device", "add device",
                    ))
                    pid = get_window_pid(value)
                    is_our_settings_process = bool(self.bluetooth_settings_pid and pid == self.bluetooth_settings_pid)
                    if is_add_dialog or is_our_settings_process:
                        root_hwnd = top_level_hwnd(value) or value
                        if root_hwnd not in targets:
                            targets.append(root_hwnd)
                except Exception:
                    log.debug("Could not inspect a Bluetooth window while closing the flow", exc_info=True)
                return True

            try:
                user32.EnumWindows(WNDENUMPROC(enum_cb), 0)
            except Exception:
                log.debug("EnumWindows failed while closing Bluetooth flow", exc_info=True)

        closed_any = False
        for hwnd in targets:
            if not _hwnd_is_valid(hwnd):
                continue
            try:
                if self.bluetooth_settings_hide_method == "DWM_CLOAK" and settings_hwnd:
                    settings_root = top_level_hwnd(settings_hwnd) or settings_hwnd
                    if hwnd == settings_root:
                        user32.ShowWindow(wintypes.HWND(hwnd), SW_HIDE)
                        try:
                            dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
                            cloak_value = ctypes.c_int(0)
                            dwmapi.DwmSetWindowAttribute(
                                wintypes.HWND(hwnd), 13, ctypes.byref(cloak_value), ctypes.sizeof(cloak_value),
                            )
                        except Exception:
                            log.debug("Could not remove DWM cloak while closing Bluetooth Settings", exc_info=True)
                if user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0):
                    closed_any = True
                    log.info("Bluetooth window close requested (HWND=%s, title=%r)", hwnd, get_window_title(hwnd))
            except Exception:
                log.debug("PostMessage WM_CLOSE failed for Bluetooth HWND=%s", hwnd, exc_info=True)

        log.info("Bluetooth flow closed (closed_any=%s, target_count=%s)", closed_any, len(targets))
        self._reset_bluetooth_flow_state()
        if self._active_mode == "hub":
            self.show_hub()
        else:
            pn = find_app_window(["playnite"])
            if pn:
                bring_hwnd_to_front(pn)

    def _close_gfn_and_return_playnite(self) -> None:
        if self._overlay_exists():
            self._close_overlay_without_focus_restore()
        script = (
            "Get-Process -ErrorAction SilentlyContinue | "
            "Where-Object { $_.ProcessName -match 'GeForceNOW|GeForce Now' } | "
            "Stop-Process -Force -ErrorAction SilentlyContinue"
        )
        self._run_ps_async(script, lambda _c, _o: self._schedule_mode_timer(400, self.bring_playnite_to_front))

    def _force_close_mode_app(self, app: str) -> None:
        process_images = {
            "kodi": ("Kodi.exe",),
            "playnite": (
                "Playnite.FullscreenApp.exe",
                "Playnite.DesktopApp.exe",
                "Playnite.exe",
            ),
        }.get(app.casefold())
        if not process_images:
            log.warning("Unknown mode app requested for force-close: %s", app)
            return

        if self._overlay_exists():
            self._close_overlay_without_focus_restore()

        label = "Kodi" if app.casefold() == "kodi" else "Playnite"
        log.info("Force-close requested for %s", label)

        def worker() -> None:
            taskkill = find_executable(
                ["taskkill.exe", "taskkill"],
                [str(Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "taskkill.exe")],
            ) or "taskkill.exe"
            for image_name in process_images:
                try:
                    result = subprocess.run(
                        [taskkill, "/F", "/T", "/IM", image_name],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=10,
                        creationflags=NO_WINDOW_FLAGS,
                        check=False,
                    )
                    log.info("taskkill %s returned %s", image_name, result.returncode)
                except Exception:
                    log.exception("Could not force-close %s", image_name)

            try:
                if not self._closed and not self._exiting_to_desktop:
                    self.root.after(0, self.show_hub)
            except tk.TclError:
                pass

        threading.Thread(target=worker, name=f"WinHubKill{label}", daemon=True).start()

    def bring_playnite_to_front(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        hwnd = find_app_window(["playnite"])
        if hwnd:
            bring_hwnd_to_front(hwnd)
            return
        exe = _find_playnite_exe_deep()
        if exe:
            try:
                subprocess.Popen(
                    [exe, "--startfullscreen"],
                    cwd=os.path.dirname(exe),
                    creationflags=NO_WINDOW_FLAGS,
                )
            except OSError:
                log.exception("Failed launching Playnite")

    def _bring_hub_to_front_now(self) -> None:
        if self._closed or self._exiting_to_desktop or not self.root.winfo_exists():
            return
        if self._json_osk_is_open() or self._ds4_picker_is_open() or self.feishin_editor_draft_path is not None:
            return
        try:
            hwnd = top_level_hwnd(int(self.root.winfo_id()))
            if IS_WINDOWS and hwnd:
                h = wintypes.HWND(hwnd)
                user32.SetWindowPos(
                    h, HWND_TOPMOST, 0, 0, 0, 0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW,
                )
            self.root.lift()
            self.root.focus_force()
            self.canvas.focus_set()
            if IS_WINDOWS and hwnd:
                bring_hwnd_to_front(hwnd)
        except tk.TclError:
            pass

    def apply_fullscreen(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        try:
            w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            self.root.geometry(f"{w}x{h}+0+0")
            self.root.attributes("-fullscreen", self.is_fullscreen)
            self._bring_hub_to_front_now()
        except tk.TclError:
            pass

    def show_hub(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        try:
            prev_mode = self._active_mode
            self._mode_focus_generation += 1
            self._active_mode = "hub"
            self._pc_mode_ready = False
            self._sync_input_firewall_state()
            self.brightness_percent = 100
            hide_system_cursors()
            self._brightness_guard_wake.set()
            # Mode guard treats Hub/TV/Console as the same immersive class, so
            # a simple wake may not count as a mode change. Explicitly request
            # 100% whenever returning from any app mode.
            self._force_immersive_brightness_now(f"show_hub transition from {prev_mode}")
            self._launch_target_pids = set()
            self.launching_text = None
            self.launching_subtext = "Chargement en cours…"
            self.is_fullscreen = True
            self._dir_hold = 0
            self._dir_repeat_at = 0.0
            if self.pad.joy is None:
                self.pad.refresh_joystick()
            hide_windows_desktop()
            self.root.deiconify()
            self._resume_background_music()
            self.root.attributes("-topmost", True)
            self.apply_fullscreen()
            self.draw()
            self.root.update_idletasks()
            # Reapply after the Hub surface is mapped; this second request is
            # intentional because some laptop panels restore their backlight
            # only after the fullscreen window is visible again.
            self._force_immersive_brightness_now(f"Hub visible after {prev_mode} mode")
            self._brightness_guard_wake.set()
            log.info("Mode transition: %s -> hub (HWND=%s)", prev_mode, top_level_hwnd(int(self.root.winfo_id())))
            self._schedule_mode_timer(150, self._bring_hub_to_front_now)
            self.root.after(1200, self._bring_hub_to_front_now)
            self.root.after(2500, self._clear_hub_topmost)
        except tk.TclError:
            pass

    def _clear_hub_topmost(self) -> None:
        if self._closed or self._exiting_to_desktop or not self.root.winfo_exists():
            return
        try:
            self.root.attributes("-topmost", False)
            hwnd = top_level_hwnd(int(self.root.winfo_id()))
            if IS_WINDOWS and hwnd:
                user32.SetWindowPos(
                    wintypes.HWND(hwnd), HWND_NOTOPMOST, 0, 0, 0, 0,
                    SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
                )
        except tk.TclError:
            pass

    def wait_for_open(self, keywords: list[str], fit_screen: bool, attempts: int = 0) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        is_kodi = "kodi" in (word.casefold() for word in keywords)
        kodi_pids = set(_get_running_pids("Kodi.exe")) if is_kodi else set()
        if is_kodi and kodi_pids:
            self._launch_target_pids.update(kodi_pids)

        hwnd = find_window_by_pids_or_keywords(self._launch_target_pids, keywords) if is_kodi else find_app_window(keywords)
        process_alive = bool(kodi_pids) if is_kodi else False
        max_attempts = 175 if is_kodi else 450  # ~35s for Kodi, ~90s for Playnite

        if hwnd and _hwnd_is_visible(hwnd):
            pid = get_window_pid(hwnd)
            title = get_window_title(hwnd)
            log.info(
                "%s window ready: HWND=%s, PID=%s, title=%r, attempt=%s",
                "Kodi" if is_kodi else "Playnite", hwnd, pid, title, attempts,
            )
            self._pause_background_music()
            self._mode_keywords = keywords
            self._mode_seen = True
            if fit_screen:
                w, h = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
                self._schedule_mode_timer(250, lambda hwnd=hwnd, w=w, h=h: fit_window_to_screen(hwnd, w, h))
            self._schedule_mode_timer(260, self._hide_and_watch_mode)
        elif attempts < max_attempts:
            if attempts > 0 and attempts % 25 == 0:
                log.info(
                    "Waiting for %s window (attempt=%s/%s, process_alive=%s, pids=%s, hwnd=%s)",
                    "Kodi" if is_kodi else "Playnite",
                    attempts,
                    max_attempts,
                    process_alive,
                    sorted(self._launch_target_pids),
                    hwnd,
                )
            self._schedule_mode_timer(200, lambda: self.wait_for_open(keywords, fit_screen, attempts + 1))
        else:
            app_name = "Kodi" if is_kodi else "Playnite"
            log.error(
                "No visible %s window detected after %s attempts (process_alive=%s, pids=%s, elapsed=%.1fs)",
                app_name,
                attempts,
                process_alive,
                sorted(self._launch_target_pids),
                max(0.0, time.monotonic() - self._launch_started_at),
            )
            self._active_mode = "hub"
            self.show_hub()
            try:
                self._show_messagebox(
                    "error",
                    "JENNALZHub — Démarrage impossible",
                    f"{app_name} n'a pas affiché de fenêtre. Vérifie que l'application est installée et qu'elle démarre correctement.",
                    parent=self.root,
                )
            except Exception:
                log.exception("Could not display app launch error")

    def _schedule_mode_app_focus_retry(self, generation: int, attempt: int) -> None:
        """Retry app activation briefly while startup is still settling.

        Kodi's first window can appear before it is ready to accept focus. A
        later PS/WinBar round-trip used to activate it by accident; these guarded
        retries perform that activation directly, without stealing focus after
        the user has switched to another application.
        """
        delays = (250, 500, 900, 1500, 2300, 3400, 4800, 6200)
        if attempt >= len(delays):
            return
        try:
            self.root.after(
                delays[attempt],
                lambda gen=generation, idx=attempt + 1: self._focus_mode_app_if_hub_still_owns_focus(gen, idx),
            )
        except tk.TclError:
            pass

    def _focus_mode_app_if_hub_still_owns_focus(self, generation: int, attempt: int) -> None:
        if (
            self._closed or self._exiting_to_desktop
            or generation != self._mode_focus_generation
            or self._active_mode not in ("tv", "console")
            or self._overlay_exists()
        ):
            return
        try:
            keywords = self._mode_keywords or (["kodi", "xbmc"] if self._active_mode == "tv" else ["playnite"])
            target = find_window_by_pids_or_keywords(self._launch_target_pids, keywords)
            if not target and self._active_mode == "console":
                target = find_app_window(["playnite"])
            if not target or not _hwnd_is_visible(target):
                self._schedule_mode_app_focus_retry(generation, attempt)
                return

            foreground = top_level_hwnd(get_foreground_window())
            target_root = top_level_hwnd(target)
            foreground_title = get_window_title(foreground).casefold() if foreground else ""
            foreground_pid = get_window_pid(foreground) if foreground else 0
            target_owns_foreground = (
                foreground == target_root
                or (foreground_pid and foreground_pid in self._launch_target_pids)
                or (self._active_mode == "tv" and any(token in foreground_title for token in ("kodi", "xbmc")))
                or (self._active_mode == "console" and "playnite" in foreground_title)
            )
            if target_owns_foreground:
                # Do NOT repeatedly call focus_hwnd_for_input while Kodi/Playnite
                # already owns the foreground: churning AttachThreadInput/SetFocus
                # during startup disrupts DirectInput/SDL controller acquisition.
                # Still re-check silently during the first ~2.3s in case Kodi's
                # splash window swaps to its real fullscreen render window.
                if attempt <= 4:
                    self._schedule_mode_app_focus_retry(generation, attempt)
                else:
                    log.info(
                        "Mode app owns foreground; native controller input active (mode=%s, HWND=%s, PID=%s, attempt=%s)",
                        self._active_mode, target_root, foreground_pid, attempt,
                    )
                return

            hub_root = top_level_hwnd(int(self.root.winfo_id())) if self.root.winfo_exists() else None
            foreground_class = get_window_class(foreground).casefold() if foreground else ""
            foreground_is_hub = bool(hub_root and foreground == hub_root) or "win hub" in foreground_title or "jennalzhub" in foreground_title
            foreground_is_shell = foreground_class in (
                "progman", "workerw", "shell_traywnd", "shell_secondarytraywnd", "applicationframewindow"
            )

            # During startup Windows sometimes briefly returns focus to the
            # desktop/Hub between Kodi's splash and its real render window.
            # Retry only in that case; never steal focus from an app the user
            # deliberately activated after Kodi/Playnite appeared.
            if foreground_is_hub or foreground_is_shell or not foreground:
                focus_hwnd_for_input(target_root)
                log.info(
                    "Mode app foreground recovery with explicit input focus (mode=%s, HWND=%s, attempt=%s, foreground=%s)",
                    self._active_mode, target_root, attempt, foreground,
                )
            else:
                log.info(
                    "Mode app focus retry stopped; user focus belongs to another window (HWND=%s, title=%r)",
                    foreground, get_window_title(foreground),
                )
                return
            self._schedule_mode_app_focus_retry(generation, attempt)
        except Exception:
            log.exception("Mode app focus retry failed")
            self._schedule_mode_app_focus_retry(generation, attempt)

    def _hide_and_watch_mode(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        hide_windows_desktop()
        try:
            app_hwnd = find_window_by_pids_or_keywords(self._launch_target_pids, self._mode_keywords)
            if app_hwnd:
                # Hand foreground + keyboard/DirectInput focus directly to Kodi/Playnite
                # BEFORE withdrawing the fullscreen JENNALZHub host window.
                focus_hwnd_for_input(top_level_hwnd(app_hwnd))
                log.info(
                    "Native controller passthrough enabled with explicit input focus: mode=%s, HWND=%s; JENNALZHub reserves only PS for WinBar",
                    self._active_mode, top_level_hwnd(app_hwnd),
                )
            self.launching_text = None
            self.launching_subtext = "Chargement en cours…"
            try:
                self.canvas.delete("all")
            except tk.TclError:
                pass
            self.root.attributes("-topmost", False)
            self.root.withdraw()
            self.root.update_idletasks()
            if IS_WINDOWS:
                hub_hwnd = top_level_hwnd(int(self.root.winfo_id())) or int(self.root.winfo_id())
                if hub_hwnd:
                    user32.ShowWindow(wintypes.HWND(hub_hwnd), SW_HIDE)
            if app_hwnd:
                focus_hwnd_for_input(top_level_hwnd(app_hwnd))
            self._schedule_mode_app_focus_retry(self._mode_focus_generation, 0)
        except tk.TclError:
            pass
        self._schedule_mode_timer(100, lambda: self.watch_until_closed(self._mode_keywords, seen=self._mode_seen))

    def watch_until_closed(self, keywords: list[str], seen: bool) -> None:
        if self._closed or self._exiting_to_desktop:
            return

        now = time.monotonic()
        if self._active_mode in ("hub", "tv", "console") and now - self._desktop_hide_check_at >= 1.0:
            hide_windows_desktop()
            self._desktop_hide_check_at = now

        is_kodi = "kodi" in (word.casefold() for word in keywords)
        if is_kodi:
            live_pids = set(_get_running_pids("Kodi.exe"))
            if live_pids:
                self._launch_target_pids.update(live_pids)
            open_now = bool(live_pids) or (find_window_by_pids_or_keywords(self._launch_target_pids, keywords) is not None)
        else:
            open_now = find_app_window(keywords) is not None

        gfn_open = find_app_window(["geforce now", "geforcenow"]) is not None

        if gfn_open:
            self.gfn_was_open = True
        elif self.gfn_was_open and not gfn_open:
            self.gfn_was_open = False
            self.bring_playnite_to_front()

        if open_now:
            self._schedule_mode_timer(180, lambda: self.watch_until_closed(keywords, seen=True))
        elif seen:
            log.info("Mode app closed (%s); returning to JENNALZHub", keywords)
            self.show_hub()
        else:
            self._schedule_mode_timer(180, lambda: self.watch_until_closed(keywords, seen=False))

    def _close_kodi_error_prompt(self) -> None:
        win = self.kodi_error_win
        self.kodi_error_win = None
        try:
            if win is not None and win.winfo_exists():
                win.destroy()
        except tk.TclError:
            pass
        self._sync_input_firewall_state()

    def _open_kodi_config_file(self) -> None:
        self._close_kodi_error_prompt()
        try:
            _load_winhub_config()
            if not WINHUB_CONFIG_PATH.exists():
                WINHUB_CONFIG_PATH.write_text('{\n  "kodi_exe": ""\n}\n', encoding="utf-8")
            os.startfile(str(WINHUB_CONFIG_PATH))  # type: ignore[attr-defined]
            log.info("Opened JENNALZHub Kodi config: %s", WINHUB_CONFIG_PATH)
        except Exception as exc:
            log.exception("Could not open JENNALZHub Kodi config")
            self._show_messagebox(
                "warning",
                "JENNALZHub — Configuration Kodi",
                f"Impossible d'ouvrir le fichier de configuration :\n{exc}\n\nChemin : {WINHUB_CONFIG_PATH}",
                parent=self.root,
            )

    def _show_kodi_not_found_prompt(self, detail: str = "") -> None:
        """Affiche une aide non bloquante et laisse le Hub utilisable."""
        self._close_kodi_error_prompt()
        try:
            win = tk.Toplevel(self.root)
            self.kodi_error_win = win
            self._sync_input_firewall_state()
            self._refresh_ui_scale(self.root)
            _, _, work_left, work_top, work_w, work_h = _get_monitor_metrics(self.root)
            win.title("JENNALZHub — Kodi introuvable")
            win.configure(bg="#0D1424")
            win.resizable(False, False)
            win.transient(self.root)
            win.attributes("-topmost", True)
            win.protocol("WM_DELETE_WINDOW", self._close_kodi_error_prompt)
            tk.Label(
                win, text="KODI INTROUVABLE", bg="#0D1424", fg="#F0B7A8",
                font=("Segoe UI", self._f(16, 12), "bold"),
            ).pack(padx=self._s(28), pady=(self._s(22), self._s(8)))
            tk.Label(
                win,
                text=(
                    "JENNALZHub est revenu au menu. Kodi n'a pas été détecté dans les dossiers,\n"
                    "le registre Windows ou les applications Microsoft Store.\n\n"
                    "Tu peux renseigner le chemin complet de kodi.exe dans winhub_config.json\n"
                    "avec la clé kodi_exe, puis relancer la recherche."
                ),
                bg="#0D1424", fg=TEXT, justify="center", wraplength=min(self._s(600), work_w - 60),
                font=("Segoe UI", self._f(10.5, 9)),
            ).pack(padx=self._s(24), pady=(0, self._s(8)))
            if detail:
                tk.Label(
                    win, text=detail[:260], bg="#0D1424", fg=MUTED,
                    justify="center", wraplength=min(self._s(580), work_w - 60),
                    font=("Segoe UI", self._f(9, 8)),
                ).pack(padx=self._s(24), pady=(0, self._s(10)))
            row = tk.Frame(win, bg="#0D1424")
            row.pack(pady=(self._s(4), self._s(20)))
            btn_font = ("Segoe UI", self._f(9.5, 8), "bold")
            tk.Button(
                row, text="RÉESSAYER KODI", command=lambda: self._retry_kodi_launch(),
                bg="#18373D", fg=TEXT, activebackground="#255761", relief="flat",
                padx=self._s(16), pady=self._s(10), font=btn_font, takefocus=True,
            ).pack(side="left", padx=self._s(5))
            tk.Button(
                row, text="OUVRIR LA CONFIG", command=self._open_kodi_config_file,
                bg="#1E3352", fg=TEXT, activebackground="#2D4C7A", relief="flat",
                padx=self._s(16), pady=self._s(10), font=btn_font, takefocus=True,
            ).pack(side="left", padx=self._s(5))
            tk.Button(
                row, text="FERMER", command=self._close_kodi_error_prompt,
                bg="#3B283C", fg=TEXT, activebackground="#654066", relief="flat",
                padx=self._s(16), pady=self._s(10), font=btn_font, takefocus=True,
            ).pack(side="left", padx=self._s(5))
            win.bind("<Escape>", lambda _event: self._close_kodi_error_prompt())
            win.update_idletasks()
            width = min(work_w - 24, max(self._s(620), win.winfo_reqwidth()))
            height = min(work_h - 24, win.winfo_reqheight())
            x = work_left + max(0, (work_w - width) // 2)
            y = work_top + max(0, (work_h - height) // 2)
            win.geometry(f"{width}x{height}+{x}+{y}")
            win.lift()
            win.focus_force()
            first = row.winfo_children()[0]
            first.focus_set()
            log.warning("Kodi not found; non-blocking retry/config prompt displayed")
        except tk.TclError:
            self.kodi_error_win = None
            self._sync_input_firewall_state()
            log.exception("Could not display Kodi missing prompt")

    def _retry_kodi_launch(self) -> None:
        self._close_kodi_error_prompt()
        if self._closed or self._exiting_to_desktop:
            return
        self.root.after(80, lambda: self.launch_mode(1))

    def launch_mode(self, index: int) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        if index == 0:
            self.open_desktop()
            return

        self._play_ui_sound("click")
        if index in (1, 2):
            if getattr(self, "_bluetooth_cycle_in_progress", False):
                self._pending_mode_launch_index = int(index)
                self.launching_text = "BLUETOOTH"
                self.launching_subtext = "Réinitialisation Bluetooth — reconnexion de la DualSense…"
                self.draw()
                self.root.update_idletasks()
                log.info("Mode launch queued until Bluetooth OFF/ON handoff completes (index=%s)", index)
                return
            config = _load_winhub_config()
            if config.get("ds4windows_stop_on_tv_console", True):
                if self._ds4windows_is_running():
                    self._stop_ds4windows(only_if_managed=True, reason="entering TV/CONSOLE MODE")
                    if getattr(self, "_bluetooth_cycle_in_progress", False):
                        self._pending_mode_launch_index = int(index)
                        self.launching_text = "BLUETOOTH"
                        self.launching_subtext = "Réinitialisation Bluetooth — reconnexion de la DualSense…"
                        self.draw()
                        self.root.update_idletasks()
                        log.info("Mode launch queued after DS4Windows stop; waiting for Bluetooth ON (index=%s)", index)
                        return
        self._launch_mode_application(index)

    def _launch_mode_application(self, index: int) -> None:
        if self._closed or self._exiting_to_desktop or index not in (1, 2):
            return
        if not self._ds4windows_is_running() and getattr(self.pad, "_hidapi_ps_enabled", False):
            try:
                self.pad.set_hidapi_ps_enabled(False)
            except Exception:
                log.debug("Could not reset SDL HIDAPI PS mode before mode launch", exc_info=True)
        self._mode_focus_generation += 1
        is_kodi = index == 1
        self._active_mode = "tv" if is_kodi else "console"
        self._sync_input_firewall_state()
        hide_system_cursors()
        self._brightness_guard_wake.set()
        self._launch_started_at = time.monotonic()
        self._launch_target_pids = set()
        if is_kodi:
            app_name = "Kodi"
            keywords = ["kodi", "xbmc"]
            fit_screen = False
            args = None
            cwd = None
        else:
            exe = _find_playnite_exe_deep()
            app_name = "Playnite Fullscreen"
            args = [exe, "--startfullscreen"] if exe else []
            cwd = os.path.dirname(exe) if exe else None
            keywords = ["playnite"]
            fit_screen = False
            if not exe:
                self._active_mode = "hub"
                self._show_messagebox("error", "JENNALZHub", f"{app_name} est introuvable.", parent=self.root)
                return

        self.launching_text = app_name.upper()
        self.launching_subtext = "Chargement en cours…"
        self.draw()
        self.root.update_idletasks()
        try:
            if is_kodi:
                info = launch_kodi_application()
                self._launch_target_pids = set(info.get("pids") or set())
            else:
                proc = subprocess.Popen(args, cwd=cwd, creationflags=NO_WINDOW_FLAGS)
                self._launch_target_pids = {proc.pid}
                log.info("Started Playnite: %s (cwd=%s, PID=%s)", exe, cwd, proc.pid)
            self._schedule_mode_timer(350, lambda: self.wait_for_open(keywords, fit_screen))
        except Exception as exc:
            log.exception("Failed to launch %s", app_name)
            self._active_mode = "hub"
            self.launching_text = None
            self.launching_subtext = "Chargement en cours…"
            self.show_hub()
            if is_kodi and isinstance(exc, FileNotFoundError):
                self._show_kodi_not_found_prompt(str(exc))
            else:
                self._show_messagebox("error", "JENNALZHub", str(exc), parent=self.root)

    def _restore_hub_after_desktop_failure(self) -> None:
        """Keep the already-running Hub and timers alive if Explorer restore fails."""
        log.error("PC MODE failed to restore the Explorer desktop; returning to JENNALZHub")
        self._exiting_to_desktop = False
        self._pc_mode_transitioning = False
        self._pc_mode_ready = False
        self._active_mode = "hub"
        self._sync_input_firewall_state()
        hide_system_cursors()
        self._brightness_guard_wake.set()
        self.launching_text = None
        self.launching_subtext = "Restauration du bureau impossible — réessaie PC MODE"
        try:
            hide_windows_desktop()
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            self.is_fullscreen = True
            self.root.geometry(f"{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}+0+0")
            self.root.attributes("-fullscreen", True)
            self.draw()
            self.root.update_idletasks()
            # Controller/clock/Feishin timers and the O hook were never stopped;
            # do not register duplicate polling loops here.
            self._install_global_o_hotkey()
            self.root.after(180, self._bring_hub_to_front_now)
            self.root.after(1800, self._clear_hub_topmost)
        except tk.TclError:
            log.exception("Could not restore JENNALZHub after PC MODE failure")
        try:
            self._show_messagebox(
                "warning",
                "JENNALZHub — Bureau Windows indisponible",
                "Windows n'a pas pu restaurer correctement le bureau et la barre des tâches.\n\n"
                "JENNALZHub reste ouvert. Vérifie Explorer, puis sélectionne PC MODE pour réessayer.",
                parent=self.root,
            )
        except Exception:
            log.exception("Could not display Explorer recovery warning")

    def _schedule_pc_restore_poll(self, delay_ms: int = 80) -> None:
        """Schedule the Explorer worker-result poll on the Tk/UI thread only."""
        if self._closed or not self._pc_mode_transitioning:
            return
        if self._pc_restore_poll_after_id is not None:
            return
        try:
            self._pc_restore_poll_after_id = self.root.after(
                max(30, int(delay_ms)), self._poll_pc_restore_result
            )
        except tk.TclError:
            self._pc_restore_poll_after_id = None
            log.exception("Could not schedule PC MODE result polling")

    def _poll_pc_restore_result(self) -> None:
        """Consume Explorer-worker results safely from Tk's main event loop."""
        self._pc_restore_poll_after_id = None
        if self._closed:
            return

        selected_result = None
        try:
            while True:
                result = self._pc_restore_results.get_nowait()
                if len(result) == 3 and result[2] == self._pc_restore_generation:
                    selected_result = result
                else:
                    log.debug("Discarding stale PC MODE worker result: %r", result)
        except queue.Empty:
            pass
        except Exception:
            log.exception("Could not read PC MODE worker result queue")

        if selected_result is not None:
            ready, dismissed, generation = selected_result
            self._finish_open_desktop(ready, dismissed, generation)
            return

        if self._pc_mode_transitioning:
            elapsed = time.monotonic() - self._pc_restore_started_at
            worker = self._pc_restore_thread
            if elapsed >= 12.0:
                log.error(
                    "PC MODE Explorer worker timed out after %.1f seconds; restoring JENNALZHub",
                    elapsed,
                )
                self._finish_open_desktop(False, 0, self._pc_restore_generation)
                return
            if worker is not None and not worker.is_alive() and elapsed >= 1.5:
                log.error(
                    "PC MODE Explorer worker exited without publishing a result after %.1f seconds",
                    elapsed,
                )
                self._finish_open_desktop(False, 0, self._pc_restore_generation)
                return
            self._schedule_pc_restore_poll(100)

    def _finish_open_desktop(self, ready: bool, dismissed: int = 0, generation: int | None = None) -> None:
        """Finish Explorer restore and remove the temporary PC MODE loading surface."""
        if generation is not None and generation != self._pc_restore_generation:
            log.debug("Ignoring stale PC MODE restore callback (generation=%s)", generation)
            return
        if self._closed:
            return
        log.info(
            "PC MODE asynchronous restore result: desktop_ready=%s, dismissed_dialogs=%s",
            ready, dismissed,
        )
        self._pc_mode_transitioning = False
        if self._pc_restore_poll_after_id is not None:
            try:
                self.root.after_cancel(self._pc_restore_poll_after_id)
            except tk.TclError:
                pass
            self._pc_restore_poll_after_id = None
        if not ready:
            self._restore_hub_after_desktop_failure()
            return

        # Clear the visible preparation card before hiding the host. The host
        # remains alive for JENNALZBar/controller polling, but must not cover
        # Explorer after the worker has confirmed the desktop is ready.
        self.launching_text = None
        self.launching_subtext = ""
        self._pc_mode_ready = True
        self._active_mode = "pc"
        self._sync_input_firewall_state()
        restore_system_cursors()
        self._brightness_guard_wake.set()
        try:
            self.canvas.delete("all")
            self.root.attributes("-topmost", False)
            self.root.withdraw()
            self.root.update_idletasks()
            if IS_WINDOWS:
                hwnd = top_level_hwnd(int(self.root.winfo_id())) or int(self.root.winfo_id())
                if hwnd:
                    user32.ShowWindow(wintypes.HWND(hwnd), SW_HIDE)
            log.info("PC MODE loading card cleared; JENNALZHub host withdrawn after Explorer-ready confirmation")
        except tk.TclError:
            log.exception("Could not hide the JENNALZHub host after restoring Explorer")

        # A few short verification passes catch Tk/Win32 visibility races on
        # fullscreen desktops. They never destroy the root or stop controller hooks.
        for delay in (120, 420, 900):
            try:
                self.root.after(delay, lambda g=self._pc_restore_generation: self._enforce_pc_mode_host_hidden(g))
            except tk.TclError:
                break

        self._pause_background_music()
        if self.aurora_bg is not None:
            try:
                self.aurora_bg.render_enabled.clear()
            except Exception:
                log.debug("Could not pause Aurora renderer in PC MODE", exc_info=True)
        if self._aurora_after_id is not None:
            try:
                self.root.after_cancel(self._aurora_after_id)
            except tk.TclError:
                pass
            self._aurora_after_id = None

        self._install_global_o_hotkey()
        try:
            _load_winhub_config()
            log.info("DS4Windows remains OFF on PC MODE entry; user must explicitly press DS4 ON in JENNALZBar")
        except Exception:
            log.exception("Could not verify DS4Windows explicit-start-only preference")
        log.info(
            "PC MODE ready: Explorer visible; JENNALZHub host hidden; controller polling=%s; DS4Windows=%s",
            not self._closed, self._ds4windows_status_text(),
        )

    def _enforce_pc_mode_host_hidden(self, generation: int) -> None:
        """Short safety pass that keeps the temporary loading card off the desktop."""
        if (self._closed or generation != self._pc_restore_generation or
                self._active_mode != "pc" or not self._pc_mode_ready):
            return
        try:
            self.launching_text = None
            self.launching_subtext = ""
            try:
                self.canvas.delete("all")
            except tk.TclError:
                pass
            self.root.attributes("-topmost", False)
            if self.root.state() != "withdrawn" or self.root.winfo_viewable():
                self.root.withdraw()
            if IS_WINDOWS:
                hwnd = top_level_hwnd(int(self.root.winfo_id())) or int(self.root.winfo_id())
                if hwnd:
                    user32.ShowWindow(wintypes.HWND(hwnd), SW_HIDE)
            log.debug("PC MODE host visibility safety pass: state=%s viewable=%s",
                      self.root.state(), self.root.winfo_viewable())
        except tk.TclError:
            log.debug("PC MODE host safety pass could not inspect Tk window", exc_info=True)

    def open_desktop(self) -> None:
        """Restore Explorer, then hide (not destroy) JENNALZHub so WinBar stays available."""
        if self._exiting_to_desktop or self._closed or self._pc_mode_transitioning:
            return
        log.info("PC MODE requested: asynchronous Explorer restore started")
        _log_wifi_radio_state("PC MODE entry (before Explorer restore)")
        self._active_mode = "pc"
        self._pc_mode_ready = False
        self._pc_mode_transitioning = True
        self._pc_restore_generation += 1
        generation = self._pc_restore_generation
        self._dir_hold = 0
        self._dir_repeat_at = 0.0

        if self.bluetooth_settings_active:
            self._reset_bluetooth_flow_state()
        try:
            if self._bt_focus_after_id is not None:
                self.root.after_cancel(self._bt_focus_after_id)
        except tk.TclError:
            pass
        self._bt_focus_after_id = None

        self._cancel_pending_universal_osk()
        if self._json_osk_is_open() and getattr(self, "json_osk_mode", "") == "universal":
            self._close_json_osk()
        if self._overlay_exists():
            self._close_overlay_without_focus_restore()
        self._cancel_focus_shield()

        self.launching_text = "BUREAU WINDOWS"
        self.launching_subtext = "Préparation du bureau et de la barre des tâches…"
        try:
            self.root.deiconify()
            self.root.attributes("-topmost", True)
            self.root.geometry(f"{self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}+0+0")
            self.root.attributes("-fullscreen", True)
            self.root.update_idletasks()
            self.draw()
            self.root.update_idletasks()
            self.root.update()
        except tk.TclError:
            log.exception("Could not display PC MODE transition screen")

        def restore_worker() -> None:
            dismissed = 0
            ready = False
            try:
                dismissed = dismiss_explorer_error_dialogs()
                ready = set_windows_desktop_visible(True)
                log.info(
                    "PC MODE worker initial surface check: ready=%s, dismissed_dialogs=%s",
                    ready, dismissed,
                )
                if not ready:
                    ready = ensure_explorer_shell_ready(restart_if_missing_surfaces=True)
                if ready:
                    set_windows_desktop_visible(True)
                _log_wifi_radio_state("PC MODE entry (after Explorer restore; read-only)")
            except Exception:
                log.exception("PC MODE background Explorer recovery failed")
                ready = False
            # IMPORTANT: do not call root.after() from this worker thread.
            # Tkinter cross-thread scheduling can fail or wait indefinitely
            # while the shell window is changing visibility. The main Tk loop
            # polls this queue and performs all UI work itself.
            try:
                self._pc_restore_results.put((bool(ready), int(dismissed), generation))
                log.info(
                    "PC MODE worker published result to Tk queue (ready=%s, dismissed=%s, generation=%s)",
                    ready, dismissed, generation,
                )
            except Exception:
                log.exception("Could not publish PC MODE worker result")

        self._pc_restore_started_at = time.monotonic()
        self._schedule_pc_restore_poll(60)
        self._pc_restore_thread = threading.Thread(
            target=restore_worker,
            name="WinHubExplorerRestore",
            daemon=True,
        )
        try:
            self._pc_restore_thread.start()
            log.info("PC MODE recovery worker started (generation=%s)", generation)
        except Exception:
            log.exception("Could not start PC MODE Explorer recovery worker")
            self._pc_restore_results.put((False, 0, generation))

    def exit_to_desktop(self, _event=None):
        if self._overlay_exists():
            self.toggle_console_overlay()
        elif self._active_mode != "pc":
            self.open_desktop()
        return "break"

    def toggle_fullscreen(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        self.is_fullscreen = not self.is_fullscreen
        try:
            self.root.attributes("-fullscreen", self.is_fullscreen)
            if not self.is_fullscreen:
                self.root.geometry("1100x720+80+60")
            else:
                self.apply_fullscreen()
        except tk.TclError:
            pass

    def _cancel_all_timers(self) -> None:
        for after_id in (
            self._poll_after_id,
            self._aurora_after_id,
            self._clock_after_id,
            self._mode_after_id,
            self._feishin_poll_after_id,
            self._pc_restore_poll_after_id,
            self._presentation_after_id,
        ):
            if after_id is not None:
                try:
                    self.root.after_cancel(after_id)
                except tk.TclError:
                    pass
        self._poll_after_id = None
        self._aurora_after_id = None
        self._clock_after_id = None
        self._mode_after_id = None
        self._feishin_poll_after_id = None
        self._pc_restore_poll_after_id = None
        self._presentation_after_id = None

    def _shutdown_controller(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._exiting_to_desktop = True
        self._pc_mode_transitioning = False
        self._cancel_all_timers()
        self._brightness_guard_stop.set()
        self._brightness_guard_wake.set()
        try:
            if self._brightness_guard_thread is not None and self._brightness_guard_thread.is_alive():
                self._brightness_guard_thread.join(timeout=1.5)
        except Exception:
            log.debug("Brightness guard join failed during shutdown", exc_info=True)
        self._cancel_focus_shield()
        restore_system_cursors()
        self._uninstall_global_o_hotkey()
        try:
            self._stop_ds4windows(only_if_managed=True, reason="JENNALZHub shutdown")
        except Exception:
            log.exception("Could not stop managed DS4Windows instance during JENNALZHub shutdown")
        try:
            self.feishin_remote.stop()
        except Exception:
            log.exception("Feishin remote shutdown failed")
        if self.aurora_bg is not None:
            try:
                self.aurora_bg.close()
            except Exception:
                log.exception("Aurora shutdown failed")
        self._stop_background_music()
        self.pad.shutdown()
        log.info("WinHub controller shutdown complete (mode=%s)", self._active_mode)

    def rounded(self, x1, y1, x2, y2, radius, fill, outline="", width=1):
        r = max(4, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
        pts = [
            x1 + r, y1, x2 - r, y1, x2, y1 + r, x2, y2 - r,
            x2 - r, y2, x1 + r, y2, x1, y2 - r, x1, y1 + r,
        ]
        return self.canvas.create_polygon(pts, smooth=True, splinesteps=16, fill=fill, outline=outline, width=width)

    def draw(self, _event=None) -> None:
        if self._closed or (self._exiting_to_desktop and not self.launching_text):
            return
        c = self.canvas
        if not c.winfo_exists():
            return
        c.delete("all")
        w = max(c.winfo_width(), 800)
        h = max(c.winfo_height(), 520)

        if self.aurora_bg is not None and self.aurora_bg.photo is not None:
            c.create_image(
                0, 0,
                anchor="nw",
                image=self.aurora_bg.photo,
                tags="aurora_background",
            )

        canvas_scale = max(0.75, min(2.20, min(w / 1920.0, h / 1080.0)))
        ui = max(canvas_scale, min(float(getattr(self, "ui_scale", 1.0) or 1.0), canvas_scale * 1.25))

        if self.launching_text:
            box_half_w = min(w * 0.42, 320 * ui)
            self.rounded(w / 2 - box_half_w, h * 0.39, w / 2 + box_half_w, h * 0.59, 22, PANEL, "#2E4061", 2)
            c.create_text(w / 2, h * 0.465, text=self._t(self.launching_text), fill=TEXT,
                          font=("Segoe UI", max(18, int(26 * ui)), "bold"))
            c.create_text(w / 2, h * 0.535, text=self._t(self.launching_subtext or "Chargement en cours…"), fill=MINT,
                          font=("Segoe UI", max(10, int(12 * ui)), "bold"), width=max(240, int(box_half_w * 1.85)))
            return

        if self.brand_logo_photo is not None:
            c.create_image(77 * ui, 59 * ui, image=self.brand_logo_photo)
        else:
            self.rounded(52 * ui, 34 * ui, 102 * ui, 84 * ui, 14 * ui, "#192640", "#2F4369")
            c.create_text(77 * ui, 59 * ui, text="Z", fill=ACCENT, font=("Segoe UI", max(14, int(20 * ui)), "bold"))
        c.create_text(118 * ui, 49 * ui, anchor="w", text="JENNALZHub", fill=TEXT, font=("Segoe UI", max(14, int(19 * ui)), "bold"))
        c.create_text(119 * ui, 75 * ui, anchor="w", text="PC  •  TV  •  CONSOLE", fill=MUTED, font=("Segoe UI", max(8, int(9 * ui)), "bold"))

        status_right = w - 52 * ui
        c.create_text(status_right, 44 * ui, anchor="e", text=get_battery_text(), fill=MINT, font=("Segoe UI", max(9, int(11 * ui)), "bold"))
        c.create_text(status_right, 67 * ui, anchor="e", text="DUALSENSE OK" if self.pad.device_name else "MANETTE OFF", fill=MUTED, font=("Segoe UI", max(8, int(9 * ui)), "bold"))
        self.language_hitbox = (w - 260 * ui, 76 * ui, w - 24 * ui, 112 * ui)
        c.create_text(status_right, 90 * ui, anchor="e", text=("LANGUAGE: EN" if self.language == "en" else "LANGUE: FR"),
                      fill=ACCENT, font=("Segoe UI", max(8, int(9.5 * ui)), "bold"))

        title_y = h * 0.235
        c.create_text(w / 2 + 1, title_y + 2, text=self._t("Choisir un mode"), fill="#07111F",
                      font=("Segoe UI", max(20, int(29 * ui)), "bold"))
        c.create_text(w / 2, title_y, text=self._t("Choisir un mode"), fill=TEXT,
                      font=("Segoe UI", max(20, int(29 * ui)), "bold"))
        c.create_text(w / 2 + 1, title_y + 44 * ui, text=self._t("Navigation manette & clavier"), fill="#07111F",
                      font=("Segoe UI", max(10, int(12 * ui))))
        c.create_text(w / 2, title_y + 42 * ui, text=self._t("Navigation manette & clavier"), fill=MUTED,
                      font=("Segoe UI", max(10, int(12 * ui))))

        gap = 22 * ui
        card_w = min(375 * ui, (w - 96 * ui - 2 * gap) / 3)
        card_h = min(355 * ui, h * 0.455)
        total = 3 * card_w + 2 * gap
        x0 = (w - total) / 2
        y0 = h * 0.385

        modes = [
            {
                "title": "PC MODE", "tag": "BUREAU", "symbol": "▣",
                "sub": "Bureau Windows", "desc": "Fond d'écran, barre des tâches et applis",
                "tint": "#15273D", "col": MINT, "act": "OUVRIR BUREAU",
            },
            {
                "title": "TV MODE", "tag": "STREAMING", "symbol": "▶",
                "sub": "Kodi", "desc": "Films, séries et médias plein écran",
                "tint": "#142F36", "col": ACCENT, "act": "LANCER KODI",
            },
            {
                "title": "CONSOLE MODE", "tag": "JEUX", "symbol": "⌘",
                "sub": "Playnite Fullscreen", "desc": "Bibliothèque jeux et manette",
                "tint": "#26203D", "col": VIOLET, "act": "LANCER PLAYNITE",
            },
        ]

        self.cards = []
        for i, m in enumerate(modes):
            x1 = x0 + i * (card_w + gap)
            x2 = x1 + card_w
            y2 = y0 + card_h
            self.cards.append((x1, y0, x2, y2))
            active = i == self.selected
            fill = m["tint"] if active else PANEL
            outline = m["col"] if active else "#223047"
            self.rounded(x1, y0, x2, y2, 22, fill, outline, 2 if active else 1)

            c.create_text(x1 + 26 * ui, y0 + 32 * ui, anchor="w", text=self._t(m["tag"]),
                          fill=m["col"] if active else MUTED, font=("Segoe UI", max(8, int(9 * ui)), "bold"))
            c.create_text(x2 - 24 * ui, y0 + 32 * ui, anchor="e", text=f"0{i + 1}",
                          fill="#7F8FA8", font=("Segoe UI", max(8, int(9.5 * ui)), "bold"))

            cy = y0 + card_h * 0.38
            c.create_oval((x1 + x2) / 2 - 44 * ui, cy - 44 * ui, (x1 + x2) / 2 + 44 * ui, cy + 44 * ui,
                          fill="#0C1424", outline=m["col"] if active else "#27354D", width=max(1, int(ui)))
            c.create_text((x1 + x2) / 2, cy, text=m["symbol"], fill=TEXT, font=("Segoe UI Symbol", max(20, int(38 * ui)), "bold"))

            c.create_text((x1 + x2) / 2, y0 + card_h * 0.65, text=self._t(m["title"]), fill=TEXT, font=("Segoe UI", max(12, int(16.5 * ui)), "bold"))
            c.create_text((x1 + x2) / 2, y0 + card_h * 0.65 + 27 * ui, text=self._t(m["sub"]), fill="#D8E1F0",
                          font=("Segoe UI", max(9, int(10.5 * ui)), "bold"), width=max(120, int(card_w - 28 * ui)))
            c.create_text((x1 + x2) / 2, y0 + card_h * 0.65 + 50 * ui, text=self._t(m["desc"]), fill=MUTED,
                          font=("Segoe UI", max(8, int(9 * ui))), width=max(120, int(card_w - 28 * ui)), justify="center")

            if active:
                self.rounded(x1 + 32 * ui, y2 - 46 * ui, x2 - 32 * ui, y2 - 16 * ui, 11 * ui, "#0C1424", m["col"], 1)
                c.create_text((x1 + x2) / 2, y2 - 31 * ui, text=f"✕  {self._t(m['act'])}", fill=m["col"], font=("Segoe UI", max(8, int(9.5 * ui)), "bold"))

        c.create_text(
            w / 2, h - 34 * ui,
            text=("← / → / ↑ / ↓ or Stick / D-Pad: Navigate   •   ✕ / Enter: Select   •   O: Quick Bar (PC / TV / CONSOLE)   •   PC MODE: Windows desktop"
                  if self.language == "en" else
                  "← / → / ↑ / ↓ ou Stick / Croix directionnelle : Naviguer   •   ✕ / Entrée : Valider   •   O : JENNALZBar (PC / TV / CONSOLE)   •   PC MODE : Bureau Windows"),
            fill="#70809C", font=("Segoe UI", max(8, int(9 * ui)), "bold"), width=max(320, int(w - 80 * ui)), justify="center",
        )

    def _is_pc_mode_desktop(self) -> bool:
        return self._active_mode == "pc" and bool(self._pc_mode_ready)

    def _force_immersive_brightness_now(self, reason: str) -> None:
        """Reapply 100% hardware/power brightness immediately on immersive return."""
        if not IS_WINDOWS or self._closed or self._exiting_to_desktop:
            return
        self._brightness_guard_wake.set()

        # Do not wait for the periodic guard: it may be finishing a slow PowerCfg
        # or WMI call from PC MODE. A dedicated worker raises the physical display
        # first, refreshes AC/DC/Energy Saver policy, then reapplies hardware level.
        def apply_brightness() -> None:
            try:
                log.info("Immediate immersive brightness restore requested: %s", reason)
                # Apply the hardware level before waiting for a previous
                # PowerCfg worker's serialization lock. This is the part the
                # user sees; it must not wait behind policy refresh commands.
                first_ok = _set_wmi_monitor_brightness(100)
                with self._brightness_restore_lock:
                    policy_ok = _run_powercfg_brightness(100)
                    second_ok = _set_wmi_monitor_brightness(100)
                    log.info(
                        "Immediate immersive brightness restore complete (%s): WMI-first=%s, power-policy=%s, WMI-final=%s",
                        reason, first_ok, policy_ok, second_ok,
                    )
                    if first_ok or second_ok:
                        self._brightness_wmi_available = True
                        self._brightness_wmi_error_logged = False
                    else:
                        self._brightness_wmi_available = False
                        self._brightness_wmi_retry_at = time.monotonic() + 10.0
            except Exception:
                log.exception("Immediate immersive brightness restore failed (%s)", reason)
            finally:
                self._brightness_guard_wake.set()

        try:
            worker = threading.Thread(
                target=apply_brightness,
                name="WinHub-Immediate-Brightness-100",
                daemon=True,
            )
            self._brightness_transition_thread = worker
            worker.start()
        except Exception:
            log.exception("Could not start immediate brightness restore worker")

    def _change_screen_brightness(self, delta: int) -> None:
        if not self._is_pc_mode_desktop():
            log.info("Brightness adjustment ignored outside PC MODE; brightness remains locked at 100%%")
            self.brightness_percent = 100
            if self.overlay_brightness_label is not None and self.overlay_brightness_label.winfo_exists():
                self.overlay_brightness_label.configure(text="100% FIXE")
            return
        self.brightness_percent = max(5, min(100, int(self.brightness_percent) + int(delta)))
        if self.overlay_brightness_label is not None:
            try:
                if self.overlay_brightness_label.winfo_exists():
                    self.overlay_brightness_label.configure(text=f"LUM : {self.brightness_percent}%")
            except tk.TclError:
                pass
        log.info("PC MODE brightness target changed by user: %s%%", self.brightness_percent)
        self._brightness_guard_wake.set()

    def _sync_mode_presentation(self) -> None:
        """Apply cursor visibility, mouse-lock sync, and wake brightness guard after mode changes."""
        if self._closed or self._exiting_to_desktop:
            return
        self._sync_input_firewall_state()
        mouse_locked = bool(getattr(self, "_mouse_lock_active", False))
        mode_key = "immersive" if (mouse_locked or not self._is_pc_mode_desktop()) else "pc"
        cursor_name = "none" if mode_key == "immersive" else "arrow"
        try:
            self.root.configure(cursor="none" if self._active_mode != "pc" else cursor_name)
            if self._overlay_exists() and self.overlay_win is not None:
                self.overlay_win.configure(cursor="none")
        except tk.TclError:
            pass

        if mode_key != self._last_presentation_mode:
            previous = self._last_presentation_mode
            self._last_presentation_mode = mode_key
            if mode_key == "pc":
                restore_system_cursors()
            else:
                hide_system_cursors()
            self._brightness_guard_wake.set()
            log.info("Display presentation mode changed: %s -> %s", previous, mode_key)
        elif mode_key == "immersive" and not _SYSTEM_CURSORS_HIDDEN:
            # Recover from another component reloading Windows' cursor scheme.
            hide_system_cursors()

        try:
            self._presentation_after_id = self.root.after(250, self._sync_mode_presentation)
        except tk.TclError:
            self._presentation_after_id = None

    def _brightness_guard_loop(self) -> None:
        """Keep Hub/TV/Console at 100%, including the Energy Saver policy value."""
        last_mode = None
        last_target = None
        last_enforce_at = 0.0
        last_powercfg_at = 0.0
        while not self._brightness_guard_stop.is_set():
            # Clear before sampling mode/target. Any wake arriving during the
            # work below remains set and makes the following wait return at once.
            self._brightness_guard_wake.clear()
            mode = "pc" if (self._active_mode == "pc" and self._pc_mode_ready) else "immersive"
            locked = mode == "immersive"
            target = 100 if locked else max(5, min(100, int(self.brightness_percent)))
            now = time.monotonic()
            changed = mode != last_mode or target != last_target
            enforce_due = locked and (now - last_enforce_at >= 5.0)

            if changed or enforce_due:
                # WMI reasserts the hardware level every five seconds in immersive
                # modes; PowerCfg is refreshed on transitions / target changes and
                # once per minute, avoiding a burst of child processes.
                if changed or (locked and now - last_powercfg_at >= 60.0):
                    _run_powercfg_brightness(target)
                    last_powercfg_at = now
                should_apply_wmi = (
                    self._brightness_wmi_available is not False
                    or now >= self._brightness_wmi_retry_at
                    or changed
                )
                if should_apply_wmi:
                    ok = _set_wmi_monitor_brightness(target)
                    if ok:
                        if self._brightness_wmi_available is False:
                            log.info("WMI monitor brightness control recovered")
                        self._brightness_wmi_available = True
                    else:
                        self._brightness_wmi_available = False
                        self._brightness_wmi_retry_at = now + 60.0
                        if not getattr(self, "_brightness_wmi_error_logged", False):
                            log.warning(
                                "WMI brightness is unavailable on this display; PowerCfg AC/DC and Energy Saver values remain configured"
                            )
                            self._brightness_wmi_error_logged = True
                if changed:
                    log.info("Brightness guard mode=%s target=%s%%", mode, target)
                last_mode = mode
                last_target = target
                last_enforce_at = now

            wait_for = 5.0 if locked else 0.75
            self._brightness_guard_wake.wait(wait_for)

    def _update_clock(self) -> None:
        if self._closed or self._exiting_to_desktop:
            return
        try:
            if self.root.winfo_exists():
                self.root.title(f"JENNALZHub  •  {datetime.now().strftime('%H:%M')}")
                self._clock_after_id = self.root.after(1000, self._update_clock)
        except tk.TclError:
            pass

    def move(self, delta: int) -> None:
        if self.launching_text or self._closed or self._exiting_to_desktop:
            return
        new_selected = (self.selected + delta) % 3
        if new_selected != self.selected:
            self.selected = new_selected
            self._play_ui_sound("swipe")
            self.draw()

    def activate(self) -> None:
        if not self.launching_text and not self._closed and not self._exiting_to_desktop:
            self.launch_mode(self.selected)

    def click(self, event) -> None:
        if self.launching_text or self._closed or self._exiting_to_desktop:
            return
        if self.language_hitbox:
            x1, y1, x2, y2 = self.language_hitbox
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                self._toggle_language()
                return
        for i, (x1, y1, x2, y2) in enumerate(self.cards):
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                self.selected = i
                self.draw()
                self.launch_mode(i)
                return

    def hover(self, event) -> None:
        if self.launching_text or self._closed or self._exiting_to_desktop:
            return
        for i, (x1, y1, x2, y2) in enumerate(self.cards):
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                if self.selected != i:
                    self.selected = i
                    self._play_ui_sound("swipe")
                    self.draw()
                return


def _get_monitor_metrics(widget: tk.Misc | None = None) -> tuple[int, int, int, int, int, int]:
    """Return (mon_w, mon_h, work_left, work_top, work_w, work_h) for widget's active monitor."""
    sw, sh = 1920, 1080
    if widget is not None:
        try:
            sw = max(640, int(widget.winfo_screenwidth()))
            sh = max(480, int(widget.winfo_screenheight()))
        except Exception:
            sw, sh = 1920, 1080
    mon_w, mon_h = sw, sh
    work_left, work_top, work_right, work_bottom = 0, 0, sw, sh

    if IS_WINDOWS:
        obtained = False
        try:
            class _MON_RECT(ctypes.Structure):
                _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                            ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

            class _MON_INFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD),
                            ("rcMonitor", _MON_RECT),
                            ("rcWork", _MON_RECT),
                            ("dwFlags", wintypes.DWORD)]

            hwnd = int(widget.winfo_id()) if widget is not None else 0
            if not hwnd:
                hwnd = int(get_foreground_window() or 0)
            monitor = None
            if hwnd:
                user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
                user32.MonitorFromWindow.restype = ctypes.c_void_p
                monitor = user32.MonitorFromWindow(wintypes.HWND(hwnd), 2)
            if monitor:
                user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MON_INFO)]
                user32.GetMonitorInfoW.restype = wintypes.BOOL
                info = _MON_INFO()
                info.cbSize = ctypes.sizeof(_MON_INFO)
                if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                    mon_w = max(640, int(info.rcMonitor.right - info.rcMonitor.left))
                    mon_h = max(480, int(info.rcMonitor.bottom - info.rcMonitor.top))
                    work_left = int(info.rcWork.left)
                    work_top = int(info.rcWork.top)
                    work_right = int(info.rcWork.right)
                    work_bottom = int(info.rcWork.bottom)
                    obtained = True
        except Exception:
            log.debug("MonitorFromWindow/GetMonitorInfoW unavailable; falling back", exc_info=True)

        if not obtained:
            try:
                class _WORK_RECT(ctypes.Structure):
                    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]
                rect = _WORK_RECT()
                if user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
                    work_left = int(rect.left)
                    work_top = int(rect.top)
                    work_right = int(rect.right)
                    work_bottom = int(rect.bottom)
            except Exception:
                pass

    work_w = max(480, work_right - work_left)
    work_h = max(360, work_bottom - work_top)
    return mon_w, mon_h, work_left, work_top, work_w, work_h


def _compute_ui_scale_for_metrics(
    mon_w: int, mon_h: int, work_w: int, work_h: int, dpi: int = 96,
) -> float:
    """Compute balanced MEDIUM UI scale across laptops, desktops, and TVs on Windows."""
    mon_w = max(640, int(mon_w))
    mon_h = max(480, int(mon_h))
    work_w = max(480, int(work_w))
    work_h = max(360, int(work_h))
    dpi = max(96, int(dpi or 96))

    # Per-Monitor DPI awareness gives real pixel dimensions, so base scaling on
    # physical monitor size to keep the Quick Bar (~69% width, ~41% height) medium
    # and consistent across 768p/1080p/1600p laptops (100-150% DPI) and 1440p/4K TVs.
    res_factor = min(mon_w / 1920.0, mon_h / 1080.0)
    desired = res_factor * 0.96
    if mon_w < 1920 and dpi > 96:
        desired = max(desired, min(res_factor * 1.08, 0.92))

    max_fit_w = max(0.72, (work_w * 0.84) / 1380.0)
    max_fit_h = max(0.72, (work_h * 0.62) / 480.0)
    scale = min(desired, max_fit_w, max_fit_h)
    return round(max(0.74, min(2.20, scale)), 4)


def _calculate_ui_scale(root: tk.Misc | None = None) -> tuple[float, int, int, int]:
    """Read monitor metrics & Windows DPI and compute an adaptive, fit-safe UI scale."""
    mon_w, mon_h, _wl, _wt, work_w, work_h = _get_monitor_metrics(root)
    dpi = 96
    if IS_WINDOWS and root is not None:
        try:
            hwnd = int(root.winfo_id())
            get_dpi_for_window = getattr(user32, "GetDpiForWindow", None)
            if get_dpi_for_window and hwnd:
                get_dpi_for_window.argtypes = [wintypes.HWND]
                get_dpi_for_window.restype = wintypes.UINT
                dpi = int(get_dpi_for_window(wintypes.HWND(hwnd))) or 96
        except Exception:
            log.debug("Could not read monitor DPI for UI scaling", exc_info=True)
        if dpi == 96:
            try:
                hwnd = int(root.winfo_id())
                monitor = user32.MonitorFromWindow(wintypes.HWND(hwnd), 2) if hwnd else None
                if monitor:
                    dpi_x = wintypes.UINT(96)
                    dpi_y = wintypes.UINT(96)
                    if ctypes.windll.shcore.GetDpiForMonitor(monitor, 0, ctypes.byref(dpi_x), ctypes.byref(dpi_y)) == 0:
                        dpi = int(dpi_x.value) or 96
            except Exception:
                pass
    scale = _compute_ui_scale_for_metrics(mon_w, mon_h, work_w, work_h, dpi)
    log.info("UI scaling detected: monitor=%sx%s, work=%sx%s, dpi=%s, scale=%.3f",
             mon_w, mon_h, work_w, work_h, dpi, scale)
    return scale, mon_w, mon_h, dpi


def set_dpi_awareness() -> None:
    if not IS_WINDOWS:
        return
    try:
        try:
            user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            return
        except Exception:
            pass
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            user32.SetProcessDPIAware()
    except Exception:
        log.exception("DPI setup failed")


def main() -> int:
    if not IS_WINDOWS:
        return 1
    if pygame is None:
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror("JENNALZHub", "pygame n'est pas installé (py -3 -m pip install pygame-ce).", parent=r)
            r.destroy()
        except Exception:
            pass
        return 1

    _clear_pc_mode_exit_marker()
    set_dpi_awareness()
    log.info("JENNALZHub runtime: script=%s | Python executable=%s", Path(__file__).resolve(), sys.executable)
    app = None
    try:
        # Hide Explorer's desktop/taskbar before doing any slower initialization.
        # Create a fullscreen dark host immediately so the wallpaper/desktop is
        # not exposed during the Hub's startup work. Explorer remains the shell.
        hide_windows_desktop()
        root = tk.Tk()
        root.configure(bg=BG)
        width = root.winfo_screenwidth()
        height = root.winfo_screenheight()
        root.geometry(f"{width}x{height}+0+0")
        root.overrideredirect(False)
        root.attributes("-fullscreen", True)
        root.attributes("-topmost", True)
        root.deiconify()
        root.update_idletasks()
        app = WinHub(root)
        app.draw()
        root.after(100, app._bring_hub_to_front_now)
        root.after(800, hide_windows_desktop)
        root.after(1000, app._bring_hub_to_front_now)
        root.after(2200, app._bring_hub_to_front_now)

        root.mainloop()
    except Exception:
        log.exception("JENNALZHub startup/runtime failure")
        restore_system_cursors()
        show_windows_desktop()
        raise
    finally:
        if app is not None and not app._closed:
            app._shutdown_controller()
        if app is not None and app._exiting_to_desktop and app._active_mode == "pc" and PC_MODE_EXIT_MARKER.is_file():
            show_windows_desktop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

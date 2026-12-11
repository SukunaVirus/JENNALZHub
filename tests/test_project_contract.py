from __future__ import annotations

import ast
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "win_hub.py"


def class_method_source(source: str, class_name: str, method_name: str) -> str:
    tree = ast.parse(source)
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == class_name)
    method = next(node for node in cls.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == method_name)
    return ast.get_source_segment(source, method) or ""


class ProjectContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = APP.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source)

    def test_release_version_is_alpha6(self):
        self.assertEqual((ROOT / "VERSION").read_text(encoding="utf-8").strip(), "0.1.0-alpha.6")

    def test_kodi_and_playnite_auto_discovery_are_present(self):
        top_level = {node.name for node in self.tree.body if isinstance(node, ast.FunctionDef)}
        self.assertIn("_find_kodi_exe_deep", top_level)
        self.assertIn("_find_playnite_exe_deep", top_level)
        self.assertIn("_activate_store_app", top_level)
        winhub = next(node for node in self.tree.body if isinstance(node, ast.ClassDef) and node.name == "WinHub")
        autodetect = next(node for node in winhub.body if isinstance(node, ast.FunctionDef) and node.name == "_autodetect_optional_apps")
        autodetect_text = ast.get_source_segment(self.source, autodetect) or ""
        self.assertIn("_find_kodi_exe_deep", autodetect_text)
        self.assertIn("_find_playnite_exe_deep", autodetect_text)

    def test_ds4windows_stays_manual(self):
        function = next(node for node in self.tree.body if isinstance(node, ast.FunctionDef) and node.name == "_find_ds4windows_exe")
        text = ast.get_source_segment(self.source, function) or ""
        self.assertIn("ds4windows_exe", text)
        self.assertIn("ONLY the DS4Windows path explicitly selected by the user", text)
        self.assertNotIn("shutil.which", text)

    def test_controller_file_browser_and_json_osk_exist(self):
        winhub = next(node for node in self.tree.body if isinstance(node, ast.ClassDef) and node.name == "WinHub")
        methods = {node.name for node in winhub.body if isinstance(node, ast.FunctionDef)}
        for name in (
            "_open_winhub_config", "_ds4_picker_refresh", "_move_ds4_picker",
            "_ds4_picker_open_selected", "_show_json_osk", "_activate_json_osk_key",
            "_json_osk_close_notepad", "_save_feishin_json_and_close",
            "_discard_feishin_json_and_close", "_invoke_notepad_discard_uia",
        ):
            self.assertIn(name, methods)

    def test_example_configs_are_valid_and_have_no_credentials(self):
        config = json.loads((ROOT / "config_templates" / "winhub_config.example.json").read_text(encoding="utf-8"))
        feishin_path = ROOT / "config_templates" / "jennalz_feishin.example.json"
        self.assertTrue(feishin_path.is_file())
        feishin = json.loads(feishin_path.read_text(encoding="utf-8"))
        self.assertEqual(config.get("ds4windows_exe"), "")
        for key in ("remote_password", "server_password"):
            self.assertEqual(feishin.get(key), "")

    def test_windows_build_supports_312_and_313_without_launcher(self):
        build = (ROOT / "tools" / "build_windows.ps1").read_text(encoding="utf-8")
        self.assertIn(r"^3\.(12|13)\|64$", build)
        self.assertIn("Get-Command python", build)
        self.assertIn("[switch]$SkipInstaller", build)
        self.assertIn("PIL.ImageTk", build)
        self.assertIn("BUILD_DEPENDENCIES.txt", build)

    def test_release_workflow_validates_both_supported_pythons(self):
        workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        self.assertIn("'3.12'", workflow)
        self.assertIn("'3.13'", workflow)

    def test_jennalz_branding_is_used_for_app_window_and_header(self):
        self.assertIn('self.root.title("JENNALZHub")', self.source)
        self.assertIn('self.root.iconbitmap(default=str(app_icon))', self.source)
        self.assertIn('_project_asset_path("assets", "brand", "JENNALZHub_logo.png")', self.source)
        self.assertIn('text="JENNALZHub"', self.source)

    def test_autostart_is_silent_and_uses_shell_mode_for_early_boot(self):
        ensure = class_method_source(self.source, "WinHub", "_ensure_autostart_first_run")
        toggle = class_method_source(self.source, "WinHub", "_manage_autostart")
        self.assertIn("_set_jennalz_autostart(False)", ensure)
        self.assertNotIn("messagebox.askyesno", ensure)
        self.assertIn("Shell Mode", toggle)
        self.assertIn("JENNALZHubShell.exe", (ROOT / "scripts" / "Install-ShellMode.ps1").read_text(encoding="utf-8"))
        self.assertIn("Winlogon Shell Mode", (ROOT / "README.md").read_text(encoding="utf-8"))
        installer = (ROOT / "installer" / "JENNALZHub.iss").read_text(encoding="utf-8")
        self.assertIn('Name: "shellmode"', installer)
        self.assertNotIn('Name: "{userstartup}\\JENNALZHubShell.exe"', installer)

    def test_feishin_notepad_controller_keyboard_saves_and_discards(self):
        self.assertIn('notepad.exe', self.source)
        self.assertIn('def _focus_feishin_notepad(', self.source)
        self.assertIn('"ENTER_SAVE"', self.source)
        self.assertIn('"ESCAPE_DISCARD"', self.source)
        self.assertIn('"ENTER\\nSAUVER + FERMER"', self.source)
        self.assertIn('"ESCAPE\\nIGNORER + FERMER"', self.source)
        self.assertIn('send_key_combo((0x11, ord("S")))', self.source)
        self.assertIn('def _json_osk_close_notepad(', self.source)
        self.assertIn('LegacyIAccessiblePattern', self.source)
        self.assertIn('MonitorFromWindow', self.source)
        finish = class_method_source(self.source, "WinHub", "_finish_json_osk_close")
        self.assertIn("preserving draft and controller OSK", self.source)
        self.assertIn("return", finish)
        self.assertIn("if notepad_hwnd", finish)

    def test_feishin_menu_has_one_five_action_row_and_no_open_window_button(self):
        music = class_method_source(self.source, "WinHub", "_show_overlay_music")
        for label in ('"RECONNECTER"', '"CONFIG"', '"MUSIQUE −"', '"MUSIQUE +"', '"FERMER"'):
            self.assertIn(label, music)
        self.assertIn('common_button = {"width": 17, "compact": True, "button_pady": 9}', music)
        self.assertNotIn('"OUVRIR FEISHIN"', self.source)
        self.assertNotIn('"OPEN FEISHIN"', self.source)

    def test_bluetooth_and_feishin_buttons_use_consistent_dimensions(self):
        music = class_method_source(self.source, "WinHub", "_show_overlay_music")
        bluetooth = class_method_source(self.source, "WinHub", "_show_overlay_bluetooth")
        self.assertIn('"width": 17', music)
        self.assertIn('width=17, compact=True, button_pady=9', bluetooth)
        self.assertIn("work_w - 40", class_method_source(self.source, "WinHub", "_set_overlay_geometry"))
        self.assertIn("work_h - 20", class_method_source(self.source, "WinHub", "_set_overlay_geometry"))

    def test_bilingual_switch_is_persisted_and_redraws_pages(self):
        self.assertIn('"LANGUAGE: EN"', self.source)
        self.assertIn('"LANGUE: FR"', self.source)
        toggle = class_method_source(self.source, "WinHub", "_toggle_language")
        self.assertIn('self._set_language("en" if getattr(self, "language", "fr") == "fr" else "fr")', toggle)
        setter = class_method_source(self.source, "WinHub", "_set_language")
        self.assertIn('_save_winhub_config_value("language", self.language)', setter)
        self.assertIn('self._set_language(code)', self.source)
        self.assertIn('self._show_overlay_music()', setter)
        self.assertIn('self._show_overlay_bluetooth()', setter)

    def test_main_hides_desktop_until_explicit_pc_mode(self):
        main = next(node for node in self.tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        main_text = ast.get_source_segment(self.source, main) or ""
        self.assertIn("hide_windows_desktop()", main_text)
        self.assertIn('root.attributes("-fullscreen", True)', main_text)
        self.assertIn("show_windows_desktop()", main_text)  # safe fallback on app failure / explicit desktop return

    def test_quick_bar_rows_use_equal_responsive_grids(self):
        row_helper = class_method_source(self.source, "WinHub", "_prepare_overlay_button_row")
        add_button = class_method_source(self.source, "WinHub", "_add_overlay_button")
        main = class_method_source(self.source, "WinHub", "_show_overlay_main")
        music = class_method_source(self.source, "WinHub", "_show_overlay_music")
        bluetooth = class_method_source(self.source, "WinHub", "_show_overlay_bluetooth")
        self.assertIn("_jennalz_grid_columns", row_helper)
        self.assertIn("holder.grid", add_button)
        self.assertIn("_prepare_overlay_button_row(primary_row, 6", main)
        self.assertIn("_prepare_overlay_button_row(action_row, 6", main)
        self.assertIn("_prepare_overlay_button_row(controls, 6", music)
        self.assertIn("_prepare_overlay_button_row(browse, 6", music)
        self.assertIn("_prepare_overlay_button_row(tools_row, 5", music)
        self.assertIn("_prepare_overlay_button_row(row, 4", bluetooth)
        self.assertIn("requested_h = max(0, int(win.winfo_reqheight()))", self.source)

    def test_language_buttons_select_en_and_fr_explicitly_in_quick_bar(self):
        toggle = class_method_source(self.source, "WinHub", "_toggle_language")
        setter = class_method_source(self.source, "WinHub", "_set_language")
        overlay = class_method_source(self.source, "WinHub", "toggle_console_overlay")
        self.assertIn('self._set_language("en" if getattr(self, "language", "fr") == "fr" else "fr")', toggle)
        self.assertIn('if language not in ("fr", "en")', setter)
        self.assertIn('command=lambda code=language_code: self._set_language(code)', overlay)
        self.assertIn('("en", "EN"), ("fr", "FR")', overlay)

    def test_osk_actions_are_top_row_and_bottom_centered(self):
        show = class_method_source(self.source, "WinHub", "_show_json_osk")
        draw = class_method_source(self.source, "WinHub", "_draw_json_osk")
        activate = class_method_source(self.source, "WinHub", "_activate_json_osk_key")
        self.assertIn('["ENTER_SAVE", "ESCAPE_DISCARD"]', show)
        self.assertIn('screen_h - height - 14', show)
        self.assertIn('if key == "ENTER_SAVE"', activate)
        self.assertIn('if key == "ESCAPE_DISCARD"', activate)
        self.assertIn('win.attributes("-topmost", True)', show)
        self.assertIn('SWP_NOACTIVATE | SWP_SHOWWINDOW', show)
        self.assertIn('width=max(48, key_w - 12)', draw)

    def test_startup_repairs_stale_vbs_with_current_executable_path(self):
        setter = next(node for node in self.tree.body if isinstance(node, ast.FunctionDef) and node.name == "_set_jennalz_autostart")
        setter_text = ast.get_source_segment(self.source, setter) or ""
        ensure = class_method_source(self.source, "WinHub", "_ensure_autostart_first_run")
        self.assertIn('path.unlink(missing_ok=True)', setter_text)
        self.assertNotIn('CreateShortcut', setter_text)
        self.assertIn('_set_jennalz_autostart(False)', ensure)
        self.assertIn('JENNALZ HUB.lnk', ensure)
        self.assertIn('_save_winhub_config_value("autostart_enabled", False)', setter_text)

    def test_packaging_includes_brand_assets_shell_and_config_templates(self):
        build = (ROOT / "tools" / "build_windows.ps1").read_text(encoding="utf-8")
        self.assertIn("--name','JENNALZHubShell", build)
        self.assertIn("Copy-Item -LiteralPath (Join-Path $Root 'assets')", build)
        self.assertIn("Copy-Item -LiteralPath (Join-Path $Root 'config_templates')", build)
        self.assertIn("JENNALZHubShell.exe", build)

    def test_public_package_excludes_personal_config_and_runtime_files(self):
        ignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        for entry in ("winhub_config.json", "winhub_feishin.json", "jennalz_feishin.json", "*.log", "editor-drafts/"):
            self.assertIn(entry, ignore)
        for forbidden in ("winhub_config.json", "winhub_feishin.json", "jennalz_feishin.json", "win_hub.log"):
            self.assertFalse(any(path.name == forbidden for path in ROOT.rglob(forbidden)))


if __name__ == "__main__":
    unittest.main()


class Alpha5RegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = APP.read_text(encoding="utf-8")

    def test_pc_quickbar_uses_windows_work_area(self):
        geometry = class_method_source(self.source, "WinHub", "_set_overlay_geometry")
        self.assertIn("SystemParametersInfoW(0x0030", geometry)
        self.assertIn("work_bottom", geometry)

    def test_dualsense_shoulders_switch_language_only_with_overlay(self):
        reader = class_method_source(self.source, "DualSenseReader", "read")
        poll = class_method_source(self.source, "WinHub", "poll_controller")
        self.assertIn("CONTROLLER_BUTTON_LEFTSHOULDER", reader)
        self.assertIn("CONTROLLER_BUTTON_RIGHTSHOULDER", reader)
        self.assertIn("self._overlay_exists()", poll)
        self.assertIn('self._set_language("en" if shoulder_delta > 0 else "fr")', poll)

    def test_osk_visibility_recovery_is_scheduled(self):
        show = class_method_source(self.source, "WinHub", "_show_json_osk")
        ensure = class_method_source(self.source, "WinHub", "_ensure_json_osk_visible")
        self.assertIn("_ensure_json_osk_visible", show)
        self.assertIn("winfo_viewable", ensure)

    def test_feishin_height_no_longer_has_560_pixel_floor(self):
        music = class_method_source(self.source, "WinHub", "_show_overlay_music")
        self.assertIn("music_requested_h", music)
        self.assertNotIn("max(560", music)

class Alpha6RegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = APP.read_text(encoding="utf-8")

    def test_branding_is_canonical(self):
        self.assertIn('self.root.title("JENNALZHub")', self.source)
        self.assertIn('text="JENNALZHub"', self.source)
        self.assertNotIn('text="JENNALZ HUB"', self.source)
        self.assertNotIn('text="WIN HUB"', self.source)

    def test_json_osk_has_complete_symbol_layer(self):
        show = class_method_source(self.source, "WinHub", "_show_json_osk")
        activate = class_method_source(self.source, "WinHub", "_activate_json_osk_key")
        for token in ('list("!?#$%&*+=")', '["|", "\\\\", ";", "<", ">", ",", "^", "`", "~"]', '"_", "-", ".", "/", ":", "@"'):
            self.assertIn(token, show)
        self.assertIn('"{", "}", "[", "]"', show)
        self.assertIn("self.json_osk_symbol_rows", show)
        self.assertIn('if key == "SYM"', activate)

    def test_pc_mode_has_native_keyboard_button(self):
        method = class_method_source(self.source, "WinHub", "_show_overlay_main")
        self.assertIn('"CLAVIER", "Clavier manette / Windows"', method)
        self.assertIn('self._open_windows_osk', method)
        self.assertIn('"osk.exe"', class_method_source(self.source, "WinHub", "_open_windows_osk"))

    def test_l1_selects_en_and_r1_selects_fr(self):
        reader = class_method_source(self.source, "DualSenseReader", "read")
        self.assertIn('self.language_switch_delta = (1 if l1_pressed else -1 if r1_pressed else 0)', reader)

    def test_bluetooth_uses_reworked_winrt_waiter(self):
        method = class_method_source(self.source, "WinHub", "_toggle_bluetooth_radio")
        self.assertIn('function Wait-WinRtOperation', method)
        self.assertIn('$task.GetAwaiter().GetResult()', method)
        self.assertNotIn('function Await(', method)

    def test_shell_mode_replaces_late_startup_shortcut(self):
        installer = (ROOT / "installer" / "JENNALZHub.iss").read_text(encoding="utf-8")
        self.assertIn('Name: "shellmode"', installer)
        self.assertIn('Flags: checked', installer)
        self.assertNotIn('Name: "{userstartup}\\JENNALZHubShell.exe"', installer)
        ensure = class_method_source(self.source, "WinHub", "_ensure_autostart_first_run")
        self.assertIn('_set_jennalz_autostart(False)', ensure)

"""Unit and GUI integration tests for the 10-theme Dark/Light theme pack."""

from __future__ import annotations

import json
import os
import re
from dataclasses import fields
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from video_src_extractor.gui import DARK_GREEN_STYLESHEET, MainWindow
from video_src_extractor.themes import (
    DEFAULT_THEME_ID,
    DEFAULT_THEME_MODE,
    THEME_PACK,
    ThemePalette,
    build_fullscreen_fallback_stylesheet,
    build_stylesheet,
    get_theme_palette,
    list_themes,
    normalize_theme_selection,
    set_active_palette,
    status_pill_styles,
)

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_METADATA_FIELDS = frozenset({"theme_id", "name", "mode"})


@pytest.fixture(scope="session")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _relative_luminance(hex_color: str) -> float:
    r = int(hex_color[1:3], 16) / 255.0
    g = int(hex_color[3:5], 16) / 255.0
    b = int(hex_color[5:7], 16) / 255.0

    def _linearize(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _linearize(r) + 0.7152 * _linearize(g) + 0.0722 * _linearize(b)


def _contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = _relative_luminance(fg_hex)
    l2 = _relative_luminance(bg_hex)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


def test_theme_pack_contains_ten_themes_with_dark_and_light_modes():
    themes = list_themes()
    assert len(themes) == 10
    assert len(THEME_PACK) == 10
    assert DEFAULT_THEME_ID == "emerald"
    assert DEFAULT_THEME_MODE == "dark"

    theme_ids = [t.theme_id for t in themes]
    theme_names = [t.name for t in themes]
    assert len(set(theme_ids)) == 10
    assert len(set(theme_names)) == 10
    assert theme_ids[0] == "emerald"

    stylesheets: set[str] = set()
    color_field_names = [
        f.name for f in fields(ThemePalette) if f.name not in _METADATA_FIELDS
    ]

    for theme_def in themes:
        for mode_name, palette in (("dark", theme_def.dark), ("light", theme_def.light)):
            assert palette.theme_id == theme_def.theme_id
            assert palette.name == theme_def.name
            assert palette.mode == mode_name
            assert palette.is_dark is (mode_name == "dark")

            for field_name in color_field_names:
                val = getattr(palette, field_name)
                assert isinstance(val, str), f"{theme_def.theme_id}.{mode_name}.{field_name}"
                assert _HEX_COLOR_RE.match(val), (
                    f"Invalid hex color {val!r} on {theme_def.theme_id}.{mode_name}.{field_name}"
                )

            win_lum = _relative_luminance(palette.bg_window)
            if mode_name == "dark":
                assert win_lum < 0.15, f"{theme_def.theme_id} dark bg_window too bright: {win_lum}"
            else:
                assert win_lum > 0.75, f"{theme_def.theme_id} light bg_window too dark: {win_lum}"

            assert _contrast_ratio(palette.text_primary, palette.bg_window) >= 7.0
            assert _contrast_ratio(palette.text_primary, palette.bg_card) >= 7.0
            assert _contrast_ratio(palette.text_on_accent, palette.accent) >= 4.5

            qss = build_stylesheet(palette)
            assert "{p." not in qss
            assert "palette." not in qss
            assert "{{" not in qss
            assert "}}" not in qss
            stylesheets.add(qss)

            fs_qss = build_fullscreen_fallback_stylesheet(palette)
            assert palette.bg_window in fs_qss
            assert len(status_pill_styles(palette)) == 6

    assert len(stylesheets) == 20


def test_normalize_theme_selection_fallbacks():
    assert normalize_theme_selection(None, None) == ("emerald", "dark")
    assert normalize_theme_selection("  OCEAN ", " LiGhT ") == ("ocean", "light")
    assert normalize_theme_selection("unknown-theme", "light") == ("emerald", "light")
    assert normalize_theme_selection("amethyst", "sepia") == ("amethyst", "dark")
    assert normalize_theme_selection("", "") == ("emerald", "dark")


def test_gui_settings_theme_switching_and_persistence(qapp, tmp_path: Path):
    db_path = tmp_path / "themes_lib.sqlite3"
    win = MainWindow(library_db_path=db_path, check_updates_on_startup=False)
    try:
        assert win.current_theme_id == "emerald"
        assert win.current_theme_mode == "dark"
        assert win.styleSheet() == DARK_GREEN_STYLESHEET
        assert not (tmp_path / "settings.json").exists()

        win.show()
        win.settings_tab_btn.click()
        qapp.processEvents()

        assert win.main_stack.currentIndex() == MainWindow.PAGE_SETTINGS
        assert len(win.theme_buttons) == 10
        assert win.dark_mode_btn.isChecked() is True
        assert win.light_mode_btn.isChecked() is False
        assert win.active_theme_label.text() == "Emerald • Dark"

        # Cycle through all 10 themes in Dark mode via swatch clicks
        seen_dark_sheets: set[str] = set()
        for theme_def in list_themes():
            btn = win.theme_buttons[theme_def.theme_id]
            btn.click()
            qapp.processEvents()
            assert win.current_theme_id == theme_def.theme_id
            assert win.current_theme_mode == "dark"
            assert btn.isChecked() is True
            assert win.active_theme_label.text() == f"{theme_def.name} • Dark"
            seen_dark_sheets.add(win.styleSheet())
        assert len(seen_dark_sheets) == 10

        # Render screenshot in dark mode
        dark_png = tmp_path / "settings_dark.png"
        assert win.grab().save(str(dark_png)) is True
        assert dark_png.is_file()

        # Switch to Light mode via button and cycle through all 10 themes
        win.light_mode_btn.click()
        qapp.processEvents()
        assert win.current_theme_mode == "light"
        assert win.dark_mode_btn.isChecked() is False
        assert win.light_mode_btn.isChecked() is True

        seen_light_sheets: set[str] = set()
        for theme_def in list_themes():
            btn = win.theme_buttons[theme_def.theme_id]
            btn.click()
            qapp.processEvents()
            assert win.current_theme_id == theme_def.theme_id
            assert win.current_theme_mode == "light"
            assert btn.isChecked() is True
            assert win.active_theme_label.text() == f"{theme_def.name} • Light"
            seen_light_sheets.add(win.styleSheet())
        assert len(seen_light_sheets) == 10
        assert seen_dark_sheets.isdisjoint(seen_light_sheets)

        # Render screenshots across Settings, Library, and Extractor in Light mode
        for page_btn, fname in (
            (win.settings_tab_btn, "settings_light.png"),
            (win.library_tab_btn, "library_light.png"),
            (win.extractor_tab_btn, "extractor_light.png"),
        ):
            page_btn.click()
            qapp.processEvents()
            out_png = tmp_path / fname
            assert win.grab().save(str(out_png)) is True
            assert out_png.is_file()

        # Persist auto_check_updates alongside theme selection
        win.settings_tab_btn.click()
        win.auto_update_checkbox.setChecked(False)
        win.set_theme("amethyst", "light")
        qapp.processEvents()

        saved_data = json.loads((tmp_path / "settings.json").read_text(encoding="utf-8"))
        assert saved_data == {
            "auto_check_updates": False,
            "theme_id": "amethyst",
            "theme_mode": "light",
        }
    finally:
        win.close()
        set_active_palette(get_theme_palette())

    # Re-opening MainWindow restores saved theme & mode + auto_check_updates
    win2 = MainWindow(library_db_path=db_path, check_updates_on_startup=False)
    try:
        assert win2.current_theme_id == "amethyst"
        assert win2.current_theme_mode == "light"
        assert win2.light_mode_btn.isChecked() is True
        assert win2.theme_buttons["amethyst"].isChecked() is True
        assert win2.active_theme_label.text() == "Amethyst • Light"
        assert win2.auto_update_checkbox.isChecked() is False
        assert win2.styleSheet() == build_stylesheet(get_theme_palette("amethyst", "light"))
    finally:
        win2.close()
        set_active_palette(get_theme_palette())

    # Invalid values in settings.json fall back cleanly to Emerald Dark
    (tmp_path / "settings.json").write_text(
        json.dumps({"theme_id": "nonexistent", "theme_mode": "invalid"}),
        encoding="utf-8",
    )
    win3 = MainWindow(library_db_path=db_path, check_updates_on_startup=False)
    try:
        assert win3.current_theme_id == "emerald"
        assert win3.current_theme_mode == "dark"
        assert win3.styleSheet() == DARK_GREEN_STYLESHEET
    finally:
        win3.close()
        set_active_palette(get_theme_palette())

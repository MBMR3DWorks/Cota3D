"""
theme.py — Cota3D constants, hotkeys, I18N UI strings, QSS stylesheets, and vector icon helpers.
"""

from __future__ import annotations

import math
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap

from layout import PAPER_SIZES_MM

APP_VERSION = "1.5.1"
PROJECT_EXT = ".cota3d"
PROJECT_SCHEMA_VERSION = 1
HOTKEY_DEFS: List[Tuple[str, str, str, str]] = [
    ("open_file", "Archivo", "Abrir modelo 3D o proyecto (.cota3d)", "Ctrl+O"),
    ("save_project", "Archivo", "Guardar proyecto (.cota3d)", "Ctrl+S"),
    ("save_project_as", "Archivo", "Guardar proyecto como...", "Ctrl+Shift+S"),
    ("print_plan", "Archivo", "Imprimir plano 1:1", "Ctrl+P"),
    ("export_pdf", "Archivo", "Exportar PDF vectorial 1:1", "Ctrl+E"),
    ("export_png300", "Archivo", "Exportar PNG 300 DPI", "Ctrl+Shift+E"),
    ("export_svg", "Archivo", "Exportar SVG (hoja actual)", ""),
    ("export_dxf", "Archivo", "Exportar DXF 1:1 con capas (CAD/CNC)", ""),
    ("new_tab", "Pestañas y Comparar", "Nueva pestaña vacía", "Ctrl+T"),
    ("dup_tab", "Pestañas y Comparar", "Duplicar pestaña actual", "Ctrl+Shift+T"),
    ("close_tab", "Pestañas y Comparar", "Cerrar pestaña actual", "Ctrl+W"),
    ("toggle_compare", "Pestañas y Comparar", "Activar/desactivar Comparar", "Ctrl+M"),
    ("zoom_in", "Vista y Lienzo", "Acercar zoom", "Ctrl++"),
    ("zoom_out", "Vista y Lienzo", "Alejar zoom", "Ctrl+-"),
    ("fit_view", "Vista y Lienzo", "Ajustar vista al plano", "Ctrl+0"),
    ("toggle_mosaic", "Vista y Lienzo", "Alternar Mosaico / Hoja individual", "Ctrl+Shift+M"),
    ("toggle_hud", "Vista y Lienzo", "Mostrar/ocultar Info / Coords", "Ctrl+I"),
    ("tool_move_views", "Vista y Lienzo", "Herramienta Mover vistas (estilo Sims)", "Ctrl+Shift+V"),
    ("prev_page", "Vista y Lienzo", "Hoja anterior (vista individual)", "PgUp"),
    ("next_page", "Vista y Lienzo", "Hoja siguiente (vista individual)", "PgDown"),
    ("tool_measure", "Acotación", "Herramienta Acotar (3 clics)", "Ctrl+D"),
    ("tool_radial", "Acotación", "Herramienta Ø / R (IRAM 4513)", "Ctrl+R"),
    ("toggle_cotas", "Acotación", "Mostrar/ocultar panel Cotas Manuales", "Ctrl+L"),
    ("undo_dim", "Edición", "Deshacer (parámetros, vistas y cotas)", "Ctrl+Z"),
    ("redo_dim", "Edición", "Rehacer (parámetros, vistas y cotas)", "Ctrl+Y"),
    ("search_params", "Interfaz", "Buscar propiedad en panel lateral", "Ctrl+F"),
    ("toggle_sidebar", "Interfaz", "Mostrar/ocultar panel lateral", "Ctrl+B"),
    ("reset_all_params", "Interfaz", "Restaurar todos los parámetros a fábrica", ""),
    ("toggle_theme", "Interfaz", "Alternar tema claro / oscuro", "Ctrl+Shift+L"),
    ("open_settings", "Interfaz", "Abrir Ajustes / Configuración", "Ctrl+,"),
    ("open_help", "Interfaz", "Abrir Ayuda y Acerca de Cota3D", "F1"),
]


def _strip_accents(text: str) -> str:
    nfd = unicodedata.normalize("NFD", str(text or ""))
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn").lower()


FACTORY_PREFS: Dict[str, Any] = {
    "views": {"top": True, "front": True, "right": True, "left": False, "bottom": False, "back": False, "iso": True, "cavalier": False},
    "standard": 0,
    "scale": 0,
    "paper_name": "A4",
    "orient": 0,
    "auto_tile": True,
    "overlap": 10.0,
    "gap": 18.0,
    "cal_x": 100.0,
    "cal_y": 100.0,
    "tb_style": 0,
    "sec_active": False,
    "sec_axis": 0,
    "sec_pos": 50.0,
    "theme": 0,
    "blueprint_font": 0,
    "grid_step": 10.0,
    "show_grid": True,
    "show_hidden": True,
    "show_dims": True,
    "show_centerlines": True,
    "dim_unit": 0,
    "show_cal": True,
    "up_axis": 0,
    "units": 0,
    "crease": 25,
    "line_preset": 0,
    "vis_w": 0.35,
    "hid_w": 0.18,
    "dim_w": 0.22,
    "dim_txt": 2.6,
    "exploded_active": False,
    "exploded_separate_sheet": False,
    "exploded_pct": 100,
    "exploded_mode": 0,
    "exploded_view": 0,
    "show_balloons": True,
    "show_bom": True,
    "show_shaded": False,
}

APP_SETTINGS_DEFAULTS: Dict[str, Any] = {
    # General / UI
    "language": "es",
    "ui_theme_mode": "dark",          # "dark", "light", "system"
    "ui_compact": False,
    "remember_window": True,
    "remember_last_dir": True,
    "confirm_close_with_dims": False,
    "confirm_reset_all": False,
    "check_updates_on_startup": True,
    "skipped_update_version": "",
    # Autosave (Blender-style per tab)
    "autosave_enabled": True,
    "autosave_interval_min": 3,
    "autosave_overwrite_saved": False,
    # Usability / Canvas
    "zoom_sensitivity": 1.15,
    "invert_zoom": False,
    "pan_button": "left_or_middle",   # "left_or_middle", "middle_only", "right_or_middle"
    "middle_click_reset": True,
    "sidebar_wheel_protect": True,
    "osnap_radius_px": 14,
    "osnap_always_on": False,
    "dim_decimals": 2,
    # Work Defaults
    "default_standard": 0,
    "default_paper": "A4",
    "default_dim_unit": 0,
    "default_tb_style": 0,
    "default_cal_x": 100.0,
    "default_cal_y": 100.0,
    "default_author": "",
    "default_header": "COTA3D — PLANO TÉCNICO",
    # Performance / 3D
    "preview_quality": "high",        # "fast", "balanced", "high"
    "tile_cache_limit": 48,
    "fast_pan_aa": False,
    "large_model_guard": "auto",      # "auto", "ask", "off"
    "large_model_tile_threshold": 20,
    "mesh_warn_triangles": 250000,
    # Diagnostics
    "log_max_kb": 512,
    "log_retention_files": 10,
}


def normalize_app_settings(raw: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Merge raw config app_settings dict onto defaults with type & range clamping."""
    s = dict(APP_SETTINGS_DEFAULTS)
    if isinstance(raw, dict):
        for k in s:
            if k in raw:
                s[k] = raw[k]
    s["language"] = "en" if str(s["language"]).lower() == "en" else "es"
    if s["ui_theme_mode"] not in ("dark", "light", "system"):
        s["ui_theme_mode"] = "dark"
    s["ui_compact"] = bool(s["ui_compact"])
    s["remember_window"] = bool(s["remember_window"])
    s["remember_last_dir"] = bool(s["remember_last_dir"])
    s["confirm_close_with_dims"] = bool(s["confirm_close_with_dims"])
    s["confirm_reset_all"] = bool(s["confirm_reset_all"])
    s["check_updates_on_startup"] = bool(s.get("check_updates_on_startup", True))
    s["skipped_update_version"] = str(s.get("skipped_update_version", "") or "").strip()
    s["autosave_enabled"] = bool(s.get("autosave_enabled", True))
    try:
        s["autosave_interval_min"] = max(1, min(60, int(s.get("autosave_interval_min", 3))))
    except Exception:
        s["autosave_interval_min"] = 3
    s["autosave_overwrite_saved"] = bool(s.get("autosave_overwrite_saved", False))
    try:
        s["zoom_sensitivity"] = max(1.05, min(1.40, float(s["zoom_sensitivity"])))
    except Exception:
        s["zoom_sensitivity"] = 1.15
    s["invert_zoom"] = bool(s["invert_zoom"])
    if s["pan_button"] not in ("left_or_middle", "middle_only", "right_or_middle"):
        s["pan_button"] = "left_or_middle"
    s["middle_click_reset"] = bool(s["middle_click_reset"])
    s["sidebar_wheel_protect"] = bool(s["sidebar_wheel_protect"])
    try:
        s["osnap_radius_px"] = max(6, min(30, int(s["osnap_radius_px"])))
    except Exception:
        s["osnap_radius_px"] = 14
    s["osnap_always_on"] = bool(s["osnap_always_on"])
    try:
        s["dim_decimals"] = max(0, min(3, int(s["dim_decimals"])))
    except Exception:
        s["dim_decimals"] = 2
    s["default_standard"] = 1 if int(s.get("default_standard", 0)) == 1 else 0
    if s["default_paper"] not in PAPER_SIZES_MM:
        s["default_paper"] = "A4"
    try:
        s["default_dim_unit"] = max(0, min(3, int(s["default_dim_unit"])))
    except Exception:
        s["default_dim_unit"] = 0
    s["default_tb_style"] = 1 if int(s.get("default_tb_style", 0)) == 1 else 0
    try:
        s["default_cal_x"] = max(80.0, min(120.0, float(s["default_cal_x"])))
    except Exception:
        s["default_cal_x"] = 100.0
    try:
        s["default_cal_y"] = max(80.0, min(120.0, float(s["default_cal_y"])))
    except Exception:
        s["default_cal_y"] = 100.0
    s["default_author"] = str(s.get("default_author", "") or "")
    s["default_header"] = str(s.get("default_header", "COTA3D — PLANO TÉCNICO") or "COTA3D — PLANO TÉCNICO")
    if s["preview_quality"] not in ("fast", "balanced", "high"):
        s["preview_quality"] = "high"
    try:
        s["tile_cache_limit"] = max(16, min(160, int(s["tile_cache_limit"])))
    except Exception:
        s["tile_cache_limit"] = 48
    s["fast_pan_aa"] = bool(s["fast_pan_aa"])
    if s["large_model_guard"] not in ("auto", "ask", "off"):
        s["large_model_guard"] = "auto"
    try:
        s["large_model_tile_threshold"] = max(10, min(100, int(s["large_model_tile_threshold"])))
    except Exception:
        s["large_model_tile_threshold"] = 20
    try:
        s["mesh_warn_triangles"] = max(0, min(5000000, int(s["mesh_warn_triangles"])))
    except Exception:
        s["mesh_warn_triangles"] = 250000
    try:
        s["log_max_kb"] = max(128, min(4096, int(s["log_max_kb"])))
    except Exception:
        s["log_max_kb"] = 512
    try:
        s["log_retention_files"] = max(2, min(50, int(s["log_retention_files"])))
    except Exception:
        s["log_retention_files"] = 10
    return s


I18N_UI: Dict[str, Dict[str, str]] = {
    "es": {
        "open": "Abrir",
        "save_btn": "Guardar  ▾",
        "save_act": "Guardar proyecto (.cota3d)",
        "save_as_act": "Guardar proyecto como...",
        "no_model": "Ningún modelo cargado",
        "print": "Imprimir",
        "export": "Exportar  ▾",
        "settings": "Ajustes y Configuración",
        "help": "Guía de ayuda y Acerca de Cota3D",
        "theme_to_light": "Cambiar a modo claro",
        "theme_to_dark": "Cambiar a modo oscuro",
        "sidebar_hdr": "PROPIEDADES",
        "sec_parts": "Piezas / Cuerpos del Modelo",
        "sec_views": "Vistas Ortográficas",
        "sec_rotation": "Rotación del Modelo (±90°)",
        "sec_section": "Corte / Sección (A-A)",
        "sec_assembly": "Ensamble y Vista Explotada",
        "sec_page": "Escala, Hoja y Auto-Tiling",
        "sec_title_block": "Rótulo Técnico (IRAM 4508)",
        "sec_lines": "Grosores de Línea (IRAM 4502)",
        "sec_style": "Estilo, Unidades y Malla 3D",
        "fit_view": "Ajustar vista",
        "mosaic": "Vista: Mosaico",
        "single_page": "Vista: Hoja individual",
        "hud": "Info / Coords",
        "measure": "Acotar (3 clics)",
        "radial": "Ø / R",
        "angle_dim": "∠ Ángulo",
        "leader_note": "Nota",
        "move_views": "Mover vistas",
        "cotas": "Cotas",
        "compare": "Comparar",
        "prev": "‹ Anterior",
        "next": "Siguiente ›",
        "sheet_main": "Hoja 1: Plano",
        "sheet_asm": "Hoja 2: Ensamble",
        "duplicate": "⧉ Duplicar",
        "cotas_hdr": "COTAS MANUALES",
        "compare_hdr": "COMPARATIVA DE DIMENSIONES Y COTAS",
        "fit_both": "Alinear ambos",
        "sync_view": "Sincronizar zoom/paneo",
    },
    "en": {
        "open": "Open",
        "save_btn": "Save  ▾",
        "save_act": "Save Project (.cota3d)",
        "save_as_act": "Save Project As...",
        "no_model": "No model loaded",
        "print": "Print",
        "export": "Export  ▾",
        "settings": "Settings & Preferences",
        "help": "Help Guide & About Cota3D",
        "theme_to_light": "Switch to light mode",
        "theme_to_dark": "Switch to dark mode",
        "sidebar_hdr": "PROPERTIES",
        "sec_parts": "Model Parts / Bodies",
        "sec_views": "Orthographic Views",
        "sec_rotation": "Model Rotation (±90°)",
        "sec_section": "Section Cut (A-A)",
        "sec_assembly": "Assembly & Exploded View",
        "sec_page": "Scale, Sheet & Auto-Tiling",
        "sec_title_block": "Title Block (IRAM 4508)",
        "sec_lines": "Line Weights (IRAM 4502)",
        "sec_style": "Style, Units & 3D Mesh",
        "fit_view": "Fit View",
        "mosaic": "View: Mosaic",
        "single_page": "View: Single Sheet",
        "hud": "Info / Coords",
        "measure": "Dimension (3-click)",
        "radial": "Ø / R",
        "angle_dim": "∠ Angle",
        "leader_note": "Note",
        "move_views": "Move views",
        "cotas": "Dimensions",
        "compare": "Compare",
        "prev": "‹ Prev",
        "next": "Next ›",
        "sheet_main": "Sheet 1: Plan",
        "sheet_asm": "Sheet 2: Assembly",
        "duplicate": "⧉ Duplicate",
        "cotas_hdr": "MANUAL DIMENSIONS",
        "compare_hdr": "DIMENSIONS & MEASUREMENTS COMPARISON",
        "fit_both": "Align both",
        "sync_view": "Sync zoom/pan",
    },
}


def _tr(lang: str, key: str) -> str:
    l = "en" if lang == "en" else "es"
    return I18N_UI.get(l, I18N_UI["es"]).get(key, I18N_UI["es"].get(key, key))

MODEL_EXTS = (".step", ".stp", ".iges", ".igs", ".brep", ".brp", ".stl", ".obj", ".3mf", ".glb", ".gltf", ".kn5", ".ply")
SUPPORTED_EXTS = MODEL_EXTS + (PROJECT_EXT,)


DARK_QSS = """
QMainWindow, QWidget, QDialog {
    background-color: #1c1d1f;
    color: #dcdfe4;
    font-family: "Segoe UI", -apple-system, "SF Pro Text", Arial, sans-serif;
    font-size: 12px;
}
QFrame#topToolbar {
    background-color: #222427;
    border: none;
    border-bottom: 1px solid #2e3136;
}
QScrollArea#sidebarScroll {
    background-color: #202225;
    border: none;
    border-right: 1px solid #2e3136;
}
QWidget#sidebarContainer {
    background-color: #202225;
}
QFrame#sidebarHeaderBar {
    background-color: #202225;
    border: none;
    border-bottom: 1px solid #2e3136;
}
QFrame#sectionFrame {
    border: none;
    border-bottom: 1px solid #2b2e33;
    background-color: transparent;
}
QPushButton#sectionHeader {
    background-color: transparent;
    border: none;
    border-left: 3px solid transparent;
    border-radius: 0px;
    padding: 8px 12px;
    color: #9ca3af;
    font-weight: 600;
    font-size: 12px;
    text-align: left;
}
QPushButton#sectionHeader:hover {
    background-color: #282b30;
    color: #f3f4f6;
}
QPushButton#sectionHeader:checked {
    background-color: #1e2a3b;
    border-left: 3px solid #3b82f6;
    color: #f8fafc;
    font-weight: 700;
}
QPushButton#filePillBtn {
    background-color: #262b35;
    border: 1px solid #343944;
    border-radius: 5px;
    padding: 4px 10px;
    color: #e2e8f0;
    font-weight: 500;
    text-align: left;
}
QPushButton#filePillBtn:hover {
    background-color: #2f3643;
    border-color: #4b5563;
}
QLabel#fileKindBadge {
    background-color: rgba(59, 130, 246, 0.22);
    color: #93c5fd;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 10.5px;
    font-weight: 700;
}
QPushButton#iconTopBtn {
    background-color: #262b35;
    border: 1px solid #343944;
    border-radius: 5px;
    padding: 0px;
    color: #d1d5db;
    font-weight: 700;
    font-size: 13px;
}
QPushButton#iconTopBtn:hover {
    background-color: #343b48;
    color: #ffffff;
}
QFrame#topSep {
    background-color: #34383f;
    border: none;
}
QPushButton, QPushButton#exportDropBtn {
    background-color: #2a2d32;
    border: 1px solid #383c43;
    border-radius: 4px;
    padding: 5px 11px;
    color: #e5e7eb;
    font-weight: 500;
}
QPushButton:hover, QPushButton#exportDropBtn:hover {
    background-color: #34383f;
    border-color: #4b525c;
}
QPushButton:checked {
    background-color: #2e3b4e;
    border-color: #4a6b94;
    color: #ffffff;
}
QPushButton:disabled, QPushButton#exportDropBtn:disabled {
    background-color: #232529;
    color: #636973;
    border-color: #2c2f34;
}
QPushButton#flatBtn {
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 5px 9px;
    color: #b8bec8;
    font-weight: 500;
}
QPushButton#flatBtn:hover {
    background-color: #2d3036;
    color: #ffffff;
}
QPushButton#flatBtn:checked {
    background-color: #30353d;
    color: #ffffff;
}
QPushButton#iconFlatBtn {
    background-color: transparent;
    border: none;
    border-radius: 5px;
    padding: 0px;
}
QPushButton#iconFlatBtn:hover {
    background-color: #2d3036;
}
QPushButton#iconFlatBtn:pressed {
    background-color: #373c44;
}
QPushButton#tabAddBtn {
    background-color: #22252a;
    border: 1px solid #2e3136;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    border-bottom-left-radius: 0px;
    border-bottom-right-radius: 0px;
    padding: 0px;
}
QPushButton#tabAddBtn:hover {
    background-color: #2b2f36;
    border-color: #3a3f48;
}
QPushButton#edgeExpandBtn {
    background-color: #222427;
    border: none;
    border-right: 1px solid #2e3136;
    border-radius: 0px;
    padding: 0px;
    color: #9ca3af;
    font-size: 12px;
}
QPushButton#edgeExpandBtn:hover {
    background-color: #2c2f35;
    color: #ffffff;
}
QPushButton#primaryBtn {
    background-color: #2f6feb;
    border: none;
    border-radius: 4px;
    color: #ffffff;
    font-weight: 600;
    padding: 6px 14px;
}
QPushButton#primaryBtn:hover {
    background-color: #3b7bf5;
}
QPushButton#exportDropBtn {
    background-color: #2b7a5b;
    border: none;
    border-radius: 4px;
    color: #ffffff;
    font-weight: 600;
    padding: 6px 14px;
}
QPushButton#exportDropBtn:hover {
    background-color: #338f6b;
}
QPushButton#exportDropBtn::menu-indicator {
    image: none;
    width: 0px;
}
QFrame#previewNavBar {
    background-color: #1c1d1f;
    border: none;
    border-bottom: 1px solid #2b2e33;
}
QMenu {
    background-color: #25272b;
    border: 1px solid #383c43;
    padding: 4px;
    color: #e5e7eb;
}
QMenu::item {
    padding: 6px 16px;
    border-radius: 3px;
}
QMenu::item:selected {
    background-color: #2f6feb;
    color: #ffffff;
}
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit, QDateEdit {
    background-color: #181a1c;
    border: 1px solid #34383f;
    border-radius: 4px;
    padding: 4px 6px;
    color: #e5e7eb;
}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover, QLineEdit:hover, QDateEdit:hover {
    border-color: #4b525c;
}
QDateEdit:disabled {
    background-color: #212327;
    color: #6b7280;
    border-color: #2b2e33;
}
QPushButton#cancelOpBtn {
    background-color: #2a2d32;
    border: 1px solid #3c4049;
    border-radius: 4px;
    padding: 0px;
    color: #cbd5e1;
    font-size: 11px;
    font-weight: 700;
}
QPushButton#cancelOpBtn:hover {
    background-color: #ef4444;
    border-color: #ef4444;
    color: #ffffff;
}
QCalendarWidget QWidget#qt_calendar_navigationbar {
    background-color: #22252a;
    border-bottom: 1px solid #34383f;
}
QCalendarWidget QToolButton {
    color: #e5e7eb;
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 4px 8px;
    font-weight: 600;
}
QCalendarWidget QToolButton:hover {
    background-color: #30353e;
}
QCalendarWidget QAbstractItemView:enabled {
    background-color: #181a1c;
    color: #e5e7eb;
    selection-background-color: #2f6feb;
    selection-color: #ffffff;
    outline: 0;
}
QCalendarWidget QAbstractItemView:disabled {
    color: #555b66;
}
QTabWidget::pane {
    border: 1px solid #2e3136;
    border-radius: 6px;
    background-color: #202225;
    top: -1px;
}
QTabBar::tab {
    background-color: #26292e;
    border: 1px solid #2e3136;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    padding: 7px 14px;
    margin-right: 3px;
    color: #9ca3af;
    font-weight: 600;
}
QTabBar::tab:hover {
    background-color: #2e3238;
    color: #f3f4f6;
}
QTabBar::tab:selected {
    background-color: #202225;
    color: #60a5fa;
    border-bottom: 2px solid #3b82f6;
}
QListWidget {
    background-color: #181a1c;
    border: 1px solid #2e3136;
    border-radius: 4px;
    padding: 2px;
}
QProgressBar {
    background-color: #181a1c;
    border: none;
    border-radius: 3px;
    text-align: center;
    color: #dcdfe4;
    height: 12px;
}
QProgressBar::chunk {
    background-color: #2f6feb;
    border-radius: 3px;
}
QStatusBar {
    background-color: #18191b;
    color: #8b929e;
    border-top: 1px solid #2b2e33;
}
QSplitter::handle {
    background-color: #2b2e33;
    width: 1px;
}
QScrollArea {
    border: none;
}
QLabel[paramState="default"], QCheckBox[paramState="default"] {
    color: #dcdfe4;
    font-weight: 400;
}
QLabel[paramState="modified"], QCheckBox[paramState="modified"] {
    color: #f97316;
    font-weight: 600;
}
QPushButton#paramResetBtn {
    background-color: transparent;
    border: none;
    border-radius: 3px;
    padding: 0px;
    min-width: 18px;
    max-width: 18px;
    min-height: 18px;
    max-height: 18px;
}
QPushButton#paramResetBtn:hover {
    background-color: #2f333a;
}
QPushButton#sectionHeader[paramState="default"] {
    color: #9ca3af;
    font-weight: 600;
}
QPushButton#sectionHeader[paramState="default"]:checked {
    color: #f8fafc;
    font-weight: 700;
}
QPushButton#sectionHeader[paramState="modified"],
QPushButton#sectionHeader[paramState="modified"]:checked {
    color: #f97316;
    font-weight: 700;
}
QLabel[paramFlash="on"], QCheckBox[paramFlash="on"], QPushButton[paramFlash="on"] {
    background-color: #f97316;
    color: #ffffff;
    border-radius: 3px;
    padding: 1px 4px;
    font-weight: 700;
}
QFrame#tabStripBar {
    background-color: #181a1d;
    border: none;
    border-bottom: 1px solid #2e3136;
}
QTabBar#workspaceTabBar {
    background-color: transparent;
    border: none;
}
QTabBar#workspaceTabBar::tab {
    background-color: #22252a;
    border: 1px solid #2e3136;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    padding: 5px 12px;
    margin-right: 3px;
    color: #9ca3af;
    font-weight: 500;
    max-width: 210px;
}
QTabBar#workspaceTabBar::tab:hover {
    background-color: #2b2f36;
    color: #f3f4f6;
}
QTabBar#workspaceTabBar::tab:selected {
    background-color: #262b33;
    color: #60a5fa;
    font-weight: 700;
    border-top: 2px solid #3b82f6;
}
QFrame#compareHeaderBar {
    background-color: #202328;
    border: none;
    border-bottom: 1px solid #2e3136;
}
QFrame#compareSummaryFrame {
    background-color: #1c1e22;
    border-top: 1px solid #2e3136;
}
QTableWidget#compareTable {
    background-color: #181a1c;
    color: #dcdfe4;
    gridline-color: #2b2e33;
    border: none;
    font-size: 11.5px;
}
QHeaderView::section {
    background-color: #22252a;
    color: #9ca3af;
    border: none;
    border-right: 1px solid #2e3136;
    border-bottom: 1px solid #2e3136;
    padding: 4px 8px;
    font-weight: 600;
}
"""

LIGHT_QSS = """
QMainWindow, QWidget, QDialog {
    background-color: #f4f5f7;
    color: #1f2328;
    font-family: "Segoe UI", -apple-system, "SF Pro Text", Arial, sans-serif;
    font-size: 12px;
}
QFrame#topToolbar {
    background-color: #ffffff;
    border: none;
    border-bottom: 1px solid #dfe3e8;
}
QScrollArea#sidebarScroll {
    background-color: #fafafa;
    border: none;
    border-right: 1px solid #dfe3e8;
}
QWidget#sidebarContainer {
    background-color: #fafafa;
}
QFrame#sidebarHeaderBar {
    background-color: #fafafa;
    border: none;
    border-bottom: 1px solid #e5e7eb;
}
QFrame#sectionFrame {
    border: none;
    border-bottom: 1px solid #e5e7eb;
    background-color: transparent;
}
QPushButton#sectionHeader {
    background-color: transparent;
    border: none;
    border-left: 3px solid transparent;
    border-radius: 0px;
    padding: 8px 12px;
    color: #57606a;
    font-weight: 600;
    font-size: 12px;
    text-align: left;
}
QPushButton#sectionHeader:hover {
    background-color: #eef0f3;
    color: #1f2328;
}
QPushButton#sectionHeader:checked {
    background-color: #dbeafe;
    border-left: 3px solid #2563eb;
    color: #1e3a8a;
    font-weight: 700;
}
QPushButton#filePillBtn {
    background-color: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 5px;
    padding: 4px 10px;
    color: #0f172a;
    font-weight: 500;
    text-align: left;
}
QPushButton#filePillBtn:hover {
    background-color: #e2e8f0;
    border-color: #94a3b8;
}
QLabel#fileKindBadge {
    background-color: rgba(37, 99, 235, 0.14);
    color: #1d4ed8;
    border-radius: 4px;
    padding: 2px 6px;
    font-size: 10.5px;
    font-weight: 700;
}
QPushButton#iconTopBtn {
    background-color: #f1f5f9;
    border: 1px solid #cbd5e1;
    border-radius: 5px;
    padding: 0px;
    color: #334155;
    font-weight: 700;
    font-size: 13px;
}
QPushButton#iconTopBtn:hover {
    background-color: #e2e8f0;
    color: #0f172a;
}
QFrame#topSep {
    background-color: #d0d7de;
    border: none;
}
QPushButton, QPushButton#exportDropBtn {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 4px;
    padding: 5px 11px;
    color: #1f2328;
    font-weight: 500;
}
QPushButton:hover, QPushButton#exportDropBtn:hover {
    background-color: #f0f2f5;
    border-color: #afb8c1;
}
QPushButton:checked {
    background-color: #e6effc;
    border-color: #84b0f0;
    color: #1d4ed8;
}
QPushButton:disabled, QPushButton#exportDropBtn:disabled {
    background-color: #f6f8fa;
    color: #9ca3af;
    border-color: #e5e7eb;
}
QPushButton#flatBtn {
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 5px 9px;
    color: #4b5563;
    font-weight: 500;
}
QPushButton#flatBtn:hover {
    background-color: #eaedf1;
    color: #111827;
}
QPushButton#flatBtn:checked {
    background-color: #e2e8f0;
    color: #111827;
}
QPushButton#iconFlatBtn {
    background-color: transparent;
    border: none;
    border-radius: 5px;
    padding: 0px;
}
QPushButton#iconFlatBtn:hover {
    background-color: #e2e8f0;
}
QPushButton#iconFlatBtn:pressed {
    background-color: #cbd5e1;
}
QPushButton#tabAddBtn {
    background-color: #e2e6ec;
    border: 1px solid #d0d7de;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    border-bottom-left-radius: 0px;
    border-bottom-right-radius: 0px;
    padding: 0px;
}
QPushButton#tabAddBtn:hover {
    background-color: #f8fafc;
    border-color: #afb8c1;
}
QPushButton#edgeExpandBtn {
    background-color: #fafafa;
    border: none;
    border-right: 1px solid #dfe3e8;
    border-radius: 0px;
    padding: 0px;
    color: #57606a;
    font-size: 12px;
}
QPushButton#edgeExpandBtn:hover {
    background-color: #eaedf1;
    color: #111827;
}
QPushButton#primaryBtn {
    background-color: #2563eb;
    border: none;
    border-radius: 4px;
    color: #ffffff;
    font-weight: 600;
    padding: 6px 14px;
}
QPushButton#primaryBtn:hover {
    background-color: #1d4ed8;
}
QPushButton#exportDropBtn {
    background-color: #1f7a55;
    border: none;
    border-radius: 4px;
    color: #ffffff;
    font-weight: 600;
    padding: 6px 14px;
}
QPushButton#exportDropBtn:hover {
    background-color: #196647;
}
QPushButton#exportDropBtn::menu-indicator {
    image: none;
    width: 0px;
}
QFrame#previewNavBar {
    background-color: #f4f5f7;
    border: none;
    border-bottom: 1px solid #dfe3e8;
}
QMenu {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    padding: 4px;
    color: #1f2328;
}
QMenu::item {
    padding: 6px 16px;
    border-radius: 3px;
}
QMenu::item:selected {
    background-color: #2563eb;
    color: #ffffff;
}
QComboBox, QDoubleSpinBox, QSpinBox, QLineEdit, QDateEdit {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 4px;
    padding: 4px 6px;
    color: #1f2328;
}
QComboBox:hover, QDoubleSpinBox:hover, QSpinBox:hover, QLineEdit:hover, QDateEdit:hover {
    border-color: #afb8c1;
}
QDateEdit:disabled {
    background-color: #f1f5f9;
    color: #94a3b8;
    border-color: #e2e8f0;
}
QPushButton#cancelOpBtn {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 4px;
    padding: 0px;
    color: #64748b;
    font-size: 11px;
    font-weight: 700;
}
QPushButton#cancelOpBtn:hover {
    background-color: #ef4444;
    border-color: #ef4444;
    color: #ffffff;
}
QCalendarWidget QWidget#qt_calendar_navigationbar {
    background-color: #f1f5f9;
    border-bottom: 1px solid #dfe3e8;
}
QCalendarWidget QToolButton {
    color: #1f2328;
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 4px 8px;
    font-weight: 600;
}
QCalendarWidget QToolButton:hover {
    background-color: #e2e8f0;
}
QCalendarWidget QAbstractItemView:enabled {
    background-color: #ffffff;
    color: #1f2328;
    selection-background-color: #2563eb;
    selection-color: #ffffff;
    outline: 0;
}
QCalendarWidget QAbstractItemView:disabled {
    color: #9ca3af;
}
QTabWidget::pane {
    border: 1px solid #dfe3e8;
    border-radius: 6px;
    background-color: #ffffff;
    top: -1px;
}
QTabBar::tab {
    background-color: #eef0f3;
    border: 1px solid #dfe3e8;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    padding: 7px 14px;
    margin-right: 3px;
    color: #57606a;
    font-weight: 600;
}
QTabBar::tab:hover {
    background-color: #e5e7eb;
    color: #1f2328;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #2563eb;
    border-bottom: 2px solid #2563eb;
}
QListWidget {
    background-color: #ffffff;
    border: 1px solid #d0d7de;
    border-radius: 4px;
    padding: 2px;
}
QProgressBar {
    background-color: #e5e7eb;
    border: none;
    border-radius: 3px;
    text-align: center;
    color: #1f2328;
    height: 12px;
}
QProgressBar::chunk {
    background-color: #2563eb;
    border-radius: 3px;
}
QStatusBar {
    background-color: #ffffff;
    color: #57606a;
    border-top: 1px solid #dfe3e8;
}
QSplitter::handle {
    background-color: #dfe3e8;
    width: 1px;
}
QScrollArea {
    border: none;
}
QLabel[paramState="default"], QCheckBox[paramState="default"] {
    color: #1f2328;
    font-weight: 400;
}
QLabel[paramState="modified"], QCheckBox[paramState="modified"] {
    color: #ea580c;
    font-weight: 600;
}
QPushButton#paramResetBtn {
    background-color: transparent;
    border: none;
    border-radius: 3px;
    padding: 0px;
    min-width: 18px;
    max-width: 18px;
    min-height: 18px;
    max-height: 18px;
}
QPushButton#paramResetBtn:hover {
    background-color: #e2e8f0;
}
QPushButton#sectionHeader[paramState="default"] {
    color: #57606a;
    font-weight: 600;
}
QPushButton#sectionHeader[paramState="default"]:checked {
    color: #1e3a8a;
    font-weight: 700;
}
QPushButton#sectionHeader[paramState="modified"],
QPushButton#sectionHeader[paramState="modified"]:checked {
    color: #ea580c;
    font-weight: 700;
}
QLabel[paramFlash="on"], QCheckBox[paramFlash="on"], QPushButton[paramFlash="on"] {
    background-color: #ea580c;
    color: #ffffff;
    border-radius: 3px;
    padding: 1px 4px;
    font-weight: 700;
}
QFrame#tabStripBar {
    background-color: #eef1f5;
    border: none;
    border-bottom: 1px solid #d0d7de;
}
QTabBar#workspaceTabBar {
    background-color: transparent;
    border: none;
}
QTabBar#workspaceTabBar::tab {
    background-color: #e2e6ec;
    border: 1px solid #d0d7de;
    border-bottom: none;
    border-top-left-radius: 5px;
    border-top-right-radius: 5px;
    padding: 5px 12px;
    margin-right: 3px;
    color: #57606a;
    font-weight: 500;
    max-width: 210px;
}
QTabBar#workspaceTabBar::tab:hover {
    background-color: #f8fafc;
    color: #1f2328;
}
QTabBar#workspaceTabBar::tab:selected {
    background-color: #ffffff;
    color: #2563eb;
    font-weight: 700;
    border-top: 2px solid #2563eb;
}
QFrame#compareHeaderBar {
    background-color: #f8fafc;
    border: none;
    border-bottom: 1px solid #dfe3e8;
}
QFrame#compareSummaryFrame {
    background-color: #f8fafc;
    border-top: 1px solid #d0d7de;
}
QTableWidget#compareTable {
    background-color: #ffffff;
    color: #1f2328;
    gridline-color: #e5e7eb;
    border: none;
    font-size: 11.5px;
}
QHeaderView::section {
    background-color: #f1f3f5;
    color: #4b5563;
    border: none;
    border-right: 1px solid #dfe3e8;
    border-bottom: 1px solid #dfe3e8;
    padding: 4px 8px;
    font-weight: 600;
}
"""

COMPACT_QSS_OVERRIDE = """
QWidget {
    font-size: 11px;
}
QPushButton {
    padding: 4px 9px;
}
QPushButton#iconFlatBtn, QPushButton#tabAddBtn, QPushButton#edgeExpandBtn, QPushButton#cancelOpBtn, QPushButton#paramResetBtn {
    padding: 0px;
}
QPushButton#sectionHeaderBtn {
    padding: 4px 10px;
}
QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit, QDateEdit {
    padding: 2px 6px;
}
"""


def _make_vector_icon(kind: str, color: str = "#d4d8e0", size: int = 16) -> QIcon:
    """Render a crisp 2x HiDPI monochrome vector icon (scaled onto a 16x16 canonical canvas)."""
    icon = QIcon()
    for mode, col in ((QIcon.Normal, QColor(color)), (QIcon.Disabled, QColor(100, 116, 139, 115))):
        px = max(20, int(size * 2))
        pm = QPixmap(px, px)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        sc = float(px) / 16.0
        p.scale(sc, sc)
        stroke_w = 1.85 if size <= 13 else 1.7
        pen = QPen(col, stroke_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if kind == "search":
            p.drawEllipse(QPointF(6.8, 6.8), 4.1, 4.1)
            p.drawLine(QPointF(9.9, 9.9), QPointF(13.4, 13.4))
        elif kind == "reset":
            cx, cy, rad_arc = 8.4, 8.2, 4.6
            arc_rect = QRectF(cx - rad_arc, cy - rad_arc, 2.0 * rad_arc, 2.0 * rad_arc)
            start_deg = 148.0
            p.drawArc(arc_rect, int(round(start_deg * 16.0)), int(round(-295.0 * 16.0)))
            th = math.radians(start_deg)
            tip_x = cx + rad_arc * math.cos(th)
            tip_y = cy - rad_arc * math.sin(th)
            tip = QPointF(tip_x, tip_y)
            p.drawLine(tip, QPointF(tip_x, tip_y - 2.9))
            p.drawLine(tip, QPointF(tip_x + 2.9, tip_y))
        elif kind == "collapse_left":
            p.drawLine(QPointF(10.0, 3.5), QPointF(5.6, 8.0))
            p.drawLine(QPointF(5.6, 8.0), QPointF(10.0, 12.5))
        elif kind == "collapse_right":
            p.drawLine(QPointF(6.0, 3.5), QPointF(10.4, 8.0))
            p.drawLine(QPointF(10.4, 8.0), QPointF(6.0, 12.5))
        elif kind == "plus":
            p.drawLine(QPointF(8.0, 3.2), QPointF(8.0, 12.8))
            p.drawLine(QPointF(3.2, 8.0), QPointF(12.8, 8.0))
        elif kind == "close":
            p.drawLine(QPointF(4.2, 4.2), QPointF(11.8, 11.8))
            p.drawLine(QPointF(11.8, 4.2), QPointF(4.2, 11.8))
        p.end()
        pm.setDevicePixelRatio(float(px) / float(size))
        icon.addPixmap(pm, mode)
    return icon


def _detect_system_light_mode() -> bool:
    try:
        app = QGuiApplication.instance()
        if app is not None and hasattr(app, "styleHints"):
            scheme = app.styleHints().colorScheme()
            if hasattr(Qt, "ColorScheme") and scheme == Qt.ColorScheme.Light:
                return True
    except Exception:
        pass
    return False


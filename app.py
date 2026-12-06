"""
app.py — Blueprint3D: Native Desktop 1:1 Technical Blueprint Generator (PySide6 + FreeCAD).
"""

from __future__ import annotations

import os

# Disable OpenBLAS multi-threading before importing numpy (prevents Windows 0xc0000005 under background QThreads)
for _blas_env in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_blas_env, "1")

import copy
import dataclasses
import datetime
import faulthandler
import json
import math
import re
import sys
import threading
import time
import traceback
import unicodedata
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from PySide6.QtCore import QDate, QEvent, QObject, QPointF, QRectF, QSize, Qt, QThread, QTimer, QUrl, QtMsgType, Signal, qInstallMessageHandler
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QGuiApplication,
    QIcon,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStatusBar,
    QHeaderView,
    QTabBar,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from engine import (
    LoadedModel,
    ProjectedView,
    ProjectionCancelled,
    fit_and_validate_circle,
    load_model,
    project_model,
    project_section,
)
from layout import (
    BlueprintConfig,
    BlueprintLayout,
    CustomDimension,
    ORTHO_VIEWS,
    PAPER_SIZES_MM,
    SECONDARY_VIEWS,
    TitleBlockData,
    compute_layout,
    format_dim_value,
    solve_view_move,
    validate_view_placement,
    view_clearance_rect,
)
from renderer import (
    export_pdf,
    export_pngs,
    export_svg,
    prebuild_view_paths,
    print_blueprint,
    render_sheet,
)


if getattr(sys, "frozen", False):
    EXE_DIR = os.path.dirname(sys.executable)
    RES_DIR = getattr(sys, "_MEIPASS", EXE_DIR)
    if sys.platform == "darwin":
        # Never write inside Cota3D.app bundle on macOS; use standard Application Support folder
        _cfg_dir = os.path.expanduser("~/Library/Application Support/Cota3D")
        os.makedirs(_cfg_dir, exist_ok=True)
        CONFIG_PATH = os.path.join(_cfg_dir, "config.json")
    else:
        # Portable if exe folder is writable; otherwise store config in %APPDATA%\Cota3D (for Program Files install)
        _test_cfg = os.path.join(EXE_DIR, ".write_test")
        try:
            with open(_test_cfg, "w") as _f:
                _f.write("ok")
            os.remove(_test_cfg)
            CONFIG_PATH = os.path.join(EXE_DIR, "config.json")
        except Exception:
            if sys.platform.startswith("win"):
                _cfg_dir = os.path.join(os.environ.get("APPDATA", EXE_DIR), "Cota3D")
            else:
                _cfg_dir = os.path.join(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config")), "Cota3D")
            os.makedirs(_cfg_dir, exist_ok=True)
            CONFIG_PATH = os.path.join(_cfg_dir, "config.json")
    ASSETS_DIR = os.path.join(RES_DIR, "assets")
    LOGO_PNG_PATH = os.path.join(ASSETS_DIR, "logo_256.png")
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    CONFIG_PATH = os.path.join(APP_DIR, "config.json")
    ASSETS_DIR = os.path.join(APP_DIR, "assets")
    LOGO_PNG_PATH = os.path.join(ASSETS_DIR, "logo_256.png")
APP_VERSION = "1.3.0"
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
    "grid_step": 10.0,
    "show_grid": True,
    "show_hidden": True,
    "show_dims": True,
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
        "move_views": "Mover vistas",
        "cotas": "Cotas",
        "compare": "Comparar",
        "prev": "‹ Anterior",
        "next": "Siguiente ›",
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
        "move_views": "Move views",
        "cotas": "Dimensions",
        "compare": "Compare",
        "prev": "‹ Prev",
        "next": "Next ›",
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
AUTOSAVE_DIR = os.path.join(os.path.dirname(CONFIG_PATH), "autosave")
LOG_DIR = os.path.join(os.path.dirname(CONFIG_PATH), "logs")
LOG_PATH = os.path.join(LOG_DIR, "cota3d_error.log")
LOG_LEVELS = ("OFF", "ERROR", "WARNING", "INFO", "DEBUG")
LOG_LEVEL_NUM = {
    "OFF": 100,
    "ERROR": 40,
    "WARNING": 30,
    "INFO": 20,
    "DEBUG": 10,
}
LOG_RETENTION_MAX_FILES = 10
LOG_MAX_FILE_BYTES = 512 * 1024

_LOG_LEVEL = "INFO"
_FAULT_LOG_FH = None
_LOG_LOCK = threading.Lock()
_PREV_SYS_HOOK = sys.excepthook
_PREV_THREAD_HOOK = getattr(threading, "excepthook", None)
_LOGGING_READY = False


def _normalize_log_level(level: Optional[str]) -> str:
    lvl = str(level or "INFO").strip().upper()
    return lvl if lvl in LOG_LEVEL_NUM else "INFO"


def _level_severity(tag: str) -> int:
    t = str(tag or "").strip().upper()
    if t == "DEBUG":
        return 10
    if t == "INFO":
        return 20
    if t in ("WARNING", "WARN", "QT_WARNING"):
        return 30
    return 40


def get_log_level() -> str:
    return _LOG_LEVEL


def _close_log_handle_locked() -> None:
    global _FAULT_LOG_FH
    try:
        faulthandler.disable()
    except Exception:
        pass
    if _FAULT_LOG_FH is not None:
        try:
            if not _FAULT_LOG_FH.closed:
                _FAULT_LOG_FH.flush()
                _FAULT_LOG_FH.close()
        except Exception:
            pass
        _FAULT_LOG_FH = None


def _prune_old_logs_locked(max_files: int = LOG_RETENTION_MAX_FILES) -> None:
    try:
        if not os.path.isdir(LOG_DIR):
            return
        entries = []
        for name in os.listdir(LOG_DIR):
            if name.startswith("cota3d_") and name.endswith(".log"):
                full = os.path.join(LOG_DIR, name)
                if os.path.isfile(full):
                    entries.append((os.path.getmtime(full), name, full))
        entries.sort(key=lambda item: (item[0], item[1]), reverse=True)
        for _, _, old_path in entries[max(1, int(max_files)):]:
            try:
                os.remove(old_path)
            except Exception:
                pass
    except Exception:
        pass


def _open_new_log_file_locked() -> str:
    global LOG_PATH, _FAULT_LOG_FH
    os.makedirs(LOG_DIR, exist_ok=True)
    _close_log_handle_locked()
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    candidate = os.path.join(LOG_DIR, f"cota3d_{stamp}.log")
    idx = 1
    while os.path.exists(candidate):
        candidate = os.path.join(LOG_DIR, f"cota3d_{stamp}_{idx:02d}.log")
        idx += 1
    LOG_PATH = candidate
    try:
        _FAULT_LOG_FH = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_FAULT_LOG_FH, all_threads=True)
    except Exception:
        _FAULT_LOG_FH = None
    _prune_old_logs_locked(LOG_RETENTION_MAX_FILES)
    return LOG_PATH


def set_log_level(level: str) -> str:
    global _LOG_LEVEL
    new_lvl = _normalize_log_level(level)
    with _LOG_LOCK:
        _LOG_LEVEL = new_lvl
        if new_lvl == "OFF":
            _close_log_handle_locked()
        elif _LOGGING_READY and (_FAULT_LOG_FH is None or _FAULT_LOG_FH.closed):
            _open_new_log_file_locked()
    return _LOG_LEVEL


def log_event(level: str, msg: str) -> None:
    """Append a timestamped entry cleanly to the active session log file when enabled."""
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{ts}] [{level}] {msg.rstrip()}\n"
    try:
        with _LOG_LOCK:
            threshold = LOG_LEVEL_NUM.get(_LOG_LEVEL, 20)
            if _level_severity(level) < threshold:
                return
            if _FAULT_LOG_FH is None or _FAULT_LOG_FH.closed:
                _open_new_log_file_locked()
            elif os.path.isfile(LOG_PATH) and os.path.getsize(LOG_PATH) >= LOG_MAX_FILE_BYTES:
                _open_new_log_file_locked()
            if _FAULT_LOG_FH is not None and not _FAULT_LOG_FH.closed:
                _FAULT_LOG_FH.write(line)
                _FAULT_LOG_FH.flush()
            else:
                os.makedirs(LOG_DIR, exist_ok=True)
                with open(LOG_PATH, "a", encoding="utf-8") as f:
                    f.write(line)
    except Exception:
        pass


def configure_logging(max_kb: int = 512, retention_files: int = 10) -> None:
    """Update log rotation threshold (KB) and maximum retained session log files."""
    global LOG_MAX_FILE_BYTES, LOG_RETENTION_MAX_FILES
    with _LOG_LOCK:
        LOG_MAX_FILE_BYTES = max(128, min(4096, int(max_kb))) * 1024
        LOG_RETENTION_MAX_FILES = max(2, min(50, int(retention_files)))
        _prune_old_logs_locked(LOG_RETENTION_MAX_FILES)


def clear_old_logs() -> int:
    """Delete previous session logs in LOG_DIR while keeping the active session log intact."""
    removed = 0
    with _LOG_LOCK:
        try:
            if not os.path.isdir(LOG_DIR):
                return 0
            cur_abs = os.path.abspath(LOG_PATH) if LOG_PATH else ""
            for name in os.listdir(LOG_DIR):
                if name.startswith("cota3d_") and name.endswith(".log"):
                    full = os.path.abspath(os.path.join(LOG_DIR, name))
                    if full == cur_abs and _FAULT_LOG_FH is not None and not _FAULT_LOG_FH.closed:
                        continue
                    try:
                        os.remove(full)
                        removed += 1
                    except Exception:
                        pass
        except Exception:
            pass
    return removed


def setup_error_logging(level: Optional[str] = None) -> str:
    """Enable Python/Qt/native crash logging into per-session files inside logs/."""
    global _LOG_LEVEL, _LOGGING_READY, LOG_MAX_FILE_BYTES, LOG_RETENTION_MAX_FILES
    resolved = level
    try:
        if os.path.isfile(CONFIG_PATH):
            with open(CONFIG_PATH, "r", encoding="utf-8") as cf:
                cfg_data = json.load(cf)
            if resolved is None:
                resolved = cfg_data.get("log_level", _LOG_LEVEL)
            app_st = cfg_data.get("app_settings", {})
            if isinstance(app_st, dict):
                LOG_MAX_FILE_BYTES = max(128, min(4096, int(app_st.get("log_max_kb", 512)))) * 1024
                LOG_RETENTION_MAX_FILES = max(2, min(50, int(app_st.get("log_retention_files", 10))))
    except Exception:
        if resolved is None:
            resolved = _LOG_LEVEL

    with _LOG_LOCK:
        _LOG_LEVEL = _normalize_log_level(resolved)
        if _LOG_LEVEL == "OFF":
            _close_log_handle_locked()
        elif _FAULT_LOG_FH is None or _FAULT_LOG_FH.closed:
            _open_new_log_file_locked()

    if not _LOGGING_READY:
        _LOGGING_READY = True
        log_event("INFO", f"=== Cota3D v{APP_VERSION} iniciado | Nivel={_LOG_LEVEL} | Python {sys.version.split()[0]} | Platform {sys.platform} | Frozen={getattr(sys, 'frozen', False)} ===")

        def _sys_hook(exc_type, exc_val, exc_tb):
            tb_txt = "".join(traceback.format_exception(exc_type, exc_val, exc_tb))
            log_event("UNHANDLED", tb_txt)
            if _PREV_SYS_HOOK is not None:
                _PREV_SYS_HOOK(exc_type, exc_val, exc_tb)

        sys.excepthook = _sys_hook

        def _thread_hook(args):
            tb_txt = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
            tname = getattr(args.thread, "name", "thread")
            log_event("THREAD_ERR", f"Thread {tname}:\n{tb_txt}")
            if _PREV_THREAD_HOOK is not None:
                _PREV_THREAD_HOOK(args)

        if hasattr(threading, "excepthook"):
            threading.excepthook = _thread_hook

        def _qt_msg_handler(mode, ctx, msg):
            if mode == QtMsgType.QtWarningMsg:
                log_event("WARNING", str(msg))
            elif mode in (QtMsgType.QtCriticalMsg, QtMsgType.QtFatalMsg):
                lvl = "QT_FATAL" if mode == QtMsgType.QtFatalMsg else "QT_CRITICAL"
                log_event(lvl, str(msg))

        try:
            qInstallMessageHandler(_qt_msg_handler)
        except Exception:
            pass

    return LOG_PATH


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


# ---------------------------------------------------------------------------
# Settings Persistence (config.json)
# ---------------------------------------------------------------------------

def load_app_config() -> Dict[str, Any]:
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_app_config(cfg: Dict[str, Any]) -> None:
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def title_block_from_dict(d: Dict[str, Any]) -> TitleBlockData:
    valid_keys = {f.name for f in dataclasses.fields(TitleBlockData)}
    return TitleBlockData(**{k: v for k, v in d.items() if k in valid_keys})


# ---------------------------------------------------------------------------
# Middle-Click Factory Default Reset Filter
# ---------------------------------------------------------------------------

class _MiddleClickResetFilter(QObject):
    """Intercepts middle-click reset and blocks accidental wheel edits on sidebar controls."""

    def __init__(self, parent=None, on_reset=None, scroll_area: Optional[QScrollArea] = None):
        super().__init__(parent)
        self._targets: Dict[QObject, Tuple[str, Any]] = {}
        self._wheel_blocked: set = set()
        self._on_reset = on_reset
        self._scroll_area = scroll_area
        self.wheel_protect_enabled: bool = True
        self.middle_reset_enabled: bool = True

    def block_wheel(self, widget: QWidget) -> None:
        self._wheel_blocked.add(widget)
        widget.setFocusPolicy(Qt.StrongFocus)
        widget.installEventFilter(self)
        if hasattr(widget, "lineEdit"):
            le = widget.lineEdit()
            if le is not None:
                self._wheel_blocked.add(le)
                le.installEventFilter(self)

    def register(self, widget: QWidget, label: str, reset_fn) -> None:
        entry = (label, reset_fn)
        self._targets[widget] = entry
        widget.installEventFilter(self)
        if hasattr(widget, "lineEdit"):
            le = widget.lineEdit()
            if le is not None:
                self._targets[le] = entry
                le.installEventFilter(self)
        tip = (widget.toolTip() or "").strip()
        hint = "Clic medio (rueda): restaurar valor de fábrica"
        if hint not in tip:
            widget.setToolTip(f"{tip}\n{hint}" if tip else hint)

    def eventFilter(self, obj: QObject, ev: QEvent) -> bool:
        etype = ev.type()
        if self.wheel_protect_enabled and etype == QEvent.Wheel and obj in self._wheel_blocked:
            if self._scroll_area is not None:
                sb = self._scroll_area.verticalScrollBar()
                if sb is not None and sb.maximum() > sb.minimum():
                    px = ev.pixelDelta().y() if hasattr(ev, "pixelDelta") else 0
                    dy = ev.angleDelta().y() if hasattr(ev, "angleDelta") else 0
                    if px:
                        sb.setValue(sb.value() - int(px))
                    elif dy:
                        step = max(sb.singleStep(), 24)
                        sb.setValue(sb.value() - int(round((dy / 120.0) * step * 3)))
            ev.accept()
            return True
        if self.middle_reset_enabled and etype in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease) and obj in self._targets:
            if getattr(ev, "button", lambda: None)() == Qt.MiddleButton:
                if etype == QEvent.MouseButtonPress:
                    label, reset_fn = self._targets[obj]
                    reset_fn()
                    if self._on_reset is not None:
                        self._on_reset(f"{label}: restaurado a valor de fábrica (clic medio).")
                return True  # Consume both press & release to avoid Linux X11/Wayland middle-paste
        return False


# ---------------------------------------------------------------------------
# Compact TabBar (+ button follows tabs dynamically without overlapping or locking)
# ---------------------------------------------------------------------------

class _CompactTabBar(QTabBar):
    """QTabBar whose preferred sizeHint matches its open tabs while shrinking cleanly on overflow."""

    def sizeHint(self) -> QSize:
        n = self.count()
        if n <= 0:
            return QSize(40, 26)
        # Qt's tabSizeHint(i) already includes QSS padding, close button, and margin-right
        w = 2
        h = 26
        for i in range(n):
            sh = self.tabSizeHint(i)
            w += sh.width()
            if sh.height() > h:
                h = sh.height()
        return QSize(max(44, w), h)

    def minimumSizeHint(self) -> QSize:
        sh = self.sizeHint()
        return QSize(min(110, sh.width()), sh.height())

    def tabInserted(self, index: int):
        super().tabInserted(index)
        self.updateGeometry()

    def tabRemoved(self, index: int):
        super().tabRemoved(index)
        self.updateGeometry()

    def setTabText(self, index: int, text: str):
        super().setTabText(index, text)
        self.updateGeometry()


# ---------------------------------------------------------------------------
# Collapsible Section Widget (remembers expanded/collapsed state)
# ---------------------------------------------------------------------------

class CollapsibleSection(QFrame):
    toggled = Signal(str, bool)

    def __init__(self, key: str, title: str, expanded: bool = True, parent=None):
        super().__init__(parent)
        self.key = key
        self._title = title
        self._mod_state = "default"
        self.setObjectName("sectionFrame")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        # QPushButton respects `text-align: left` strictly (unlike QToolButton which centers text)
        self.btn_header = QPushButton()
        self.btn_header.setObjectName("sectionHeader")
        self.btn_header.setCheckable(True)
        self.btn_header.setChecked(expanded)
        self.btn_header.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.btn_header.setCursor(Qt.PointingHandCursor)
        self.btn_header.clicked.connect(self._on_click)
        lay.addWidget(self.btn_header)

        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(12, 8, 12, 10)
        self.content_layout.setSpacing(6)
        lay.addWidget(self.content)

        self._apply_state(expanded)

    def _on_click(self):
        exp = self.btn_header.isChecked()
        self._apply_state(exp)
        self.toggled.emit(self.key, exp)

    def set_modified_state(self, state: str):
        if state == self._mod_state:
            return
        self._mod_state = state
        self.btn_header.setProperty("paramState", state)
        self.btn_header.style().unpolish(self.btn_header)
        self.btn_header.style().polish(self.btn_header)
        self.btn_header.update()
        self._apply_state(self.btn_header.isChecked())

    def _apply_state(self, expanded: bool):
        bullet = "▾" if expanded else "▸"
        suffix = "  ●" if self._mod_state == "modified" else ""
        self.btn_header.setText(f"{bullet}   {self._title}{suffix}")
        self.content.setVisible(expanded)

    def is_expanded(self) -> bool:
        return self.btn_header.isChecked()

    def set_expanded(self, expanded: bool):
        changed = (bool(expanded) != self.btn_header.isChecked())
        self.btn_header.setChecked(bool(expanded))
        self._apply_state(bool(expanded))
        if changed:
            self.toggled.emit(self.key, bool(expanded))


# ---------------------------------------------------------------------------
# Title Block Editor Dialog (IRAM 4508)
# ---------------------------------------------------------------------------

class TitleBlockDialog(QDialog):
    def __init__(self, tb: TitleBlockData, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editar Rótulo Técnico (IRAM 4508)")
        self.setMinimumWidth(460)

        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.setSpacing(8)

        self.cmb_style = QComboBox()
        self.cmb_style.addItems(["Compacto (14 mm)", "Técnico IRAM / Escuela Técnica (22 mm)"])
        self.cmb_style.setCurrentIndex(1 if tb.style == "iram" else 0)
        form.addRow("Formato de rótulo:", self.cmb_style)

        self.ed_header = QLineEdit(tb.header)
        self.ed_header.setPlaceholderText('Ej: E.E.S.T. Nº4 "ING. EMILIO MITRE" o MBMR 3D Works')
        form.addRow("Encabezado / Institución:", self.ed_header)

        self.ed_author = QLineEdit(tb.author)
        self.ed_author.setPlaceholderText("Ej: Pérez, Juan")
        form.addRow("Autor / Alumno:", self.ed_author)

        self.ed_project = QLineEdit(tb.project)
        self.ed_project.setPlaceholderText("Ej: Proyecto Micro Satsana / 6º 2ª")
        form.addRow("Proyecto / Año y Div.:", self.ed_project)

        self.ed_title = QLineEdit(tb.title)
        self.ed_title.setPlaceholderText("(Vacío = usa el nombre del archivo 3D)")
        form.addRow("Título de la lámina:", self.ed_title)

        self.ed_sheet = QLineEdit(tb.sheet_no)
        self.ed_sheet.setPlaceholderText("Ej: LÁMINA Nº 1")
        form.addRow("Lámina Nº:", self.ed_sheet)

        self.ed_reviewer = QLineEdit(tb.reviewer)
        self.ed_reviewer.setPlaceholderText("Ej: Prof. García / Revisó")
        form.addRow("Revisó / Profesor:", self.ed_reviewer)

        self.ed_material = QLineEdit(tb.material)
        self.ed_material.setPlaceholderText("Ej: PLA / PETG / Acero / Calif.")
        form.addRow("Material / Obs. / Calif.:", self.ed_material)

        date_row = QWidget()
        date_lay = QHBoxLayout(date_row)
        date_lay.setContentsMargins(0, 0, 0, 0)
        date_lay.setSpacing(10)

        self.chk_date_auto = QCheckBox("Hoy (automática)")
        self.dt_date = QDateEdit()
        self.dt_date.setCalendarPopup(True)
        self.dt_date.setDisplayFormat("dd/MM/yyyy")
        self.dt_date.setMinimumDate(QDate(1900, 1, 1))
        self.dt_date.setMaximumDate(QDate(2100, 12, 31))

        raw_date = (tb.date_str or "").strip()
        parsed_date = QDate()
        for fmt in ("dd/MM/yyyy", "yyyy-MM-dd", "d/M/yyyy"):
            cand = QDate.fromString(raw_date, fmt)
            if cand.isValid():
                parsed_date = cand
                break

        if parsed_date.isValid():
            self.chk_date_auto.setChecked(False)
            self.dt_date.setDate(parsed_date)
            self.dt_date.setEnabled(True)
        else:
            self.chk_date_auto.setChecked(True)
            self.dt_date.setDate(QDate.currentDate())
            self.dt_date.setEnabled(False)

        self.chk_date_auto.toggled.connect(lambda chk: self.dt_date.setEnabled(not chk))
        date_lay.addWidget(self.dt_date, 1)
        date_lay.addWidget(self.chk_date_auto)
        form.addRow("Fecha:", date_row)

        lay.addLayout(form)

        lbl_hint = QLabel("Tus datos se guardan automáticamente para futuras sesiones (config.json).")
        lbl_hint.setStyleSheet("color: #64748b; font-size: 11px;")
        lay.addWidget(lbl_hint)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def get_data(self) -> TitleBlockData:
        return TitleBlockData(
            style="iram" if self.cmb_style.currentIndex() == 1 else "compact",
            header=self.ed_header.text(),
            author=self.ed_author.text(),
            project=self.ed_project.text(),
            title=self.ed_title.text(),
            sheet_no=self.ed_sheet.text(),
            reviewer=self.ed_reviewer.text(),
            material=self.ed_material.text(),
            date_str="" if self.chk_date_auto.isChecked() else self.dt_date.date().toString("dd/MM/yyyy"),
        )


# ---------------------------------------------------------------------------
# Printer Scale Calibration Helper Dialog
# ---------------------------------------------------------------------------

class PrinterCalDialog(QDialog):
    def __init__(self, cur_x: float, cur_y: float, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Calibración de Impresora (Barra 50.0 mm)")
        self.setMinimumWidth(400)
        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        info = QLabel(
            "Imprimí un plano de prueba al 100% y medí con regla o calibre cuánto midió\n"
            "realmente la barra de calibración de 50.0 mm en el papel.\n"
            "Cota3D calculará el factor exacto de compensación para futuras impresiones."
        )
        info.setWordWrap(True)
        lay.addWidget(info)

        form = QFormLayout()
        self.spn_meas_x = QDoubleSpinBox()
        self.spn_meas_x.setRange(40.0, 60.0)
        self.spn_meas_x.setDecimals(2)
        self.spn_meas_x.setSingleStep(0.1)
        self.spn_meas_x.setSuffix(" mm")
        self.spn_meas_x.setValue(round(50.0 * 100.0 / max(cur_x, 50.0), 2))
        form.addRow("Medida real en X (horizontal):", self.spn_meas_x)

        self.spn_meas_y = QDoubleSpinBox()
        self.spn_meas_y.setRange(40.0, 60.0)
        self.spn_meas_y.setDecimals(2)
        self.spn_meas_y.setSingleStep(0.1)
        self.spn_meas_y.setSuffix(" mm")
        self.spn_meas_y.setValue(round(50.0 * 100.0 / max(cur_y, 50.0), 2))
        form.addRow("Medida real en Y (vertical):", self.spn_meas_y)
        lay.addLayout(form)

        self.lbl_preview = QLabel("")
        self.lbl_preview.setStyleSheet("font-weight: 600;")
        lay.addWidget(self.lbl_preview)

        self.spn_meas_x.valueChanged.connect(self._update_preview)
        self.spn_meas_y.valueChanged.connect(self._update_preview)
        self._update_preview()

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_reset = QPushButton("Reset 100%")
        btn_reset.clicked.connect(lambda: (self.spn_meas_x.setValue(50.0), self.spn_meas_y.setValue(50.0)))
        btns.addButton(btn_reset, QDialogButtonBox.ResetRole)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _update_preview(self):
        fx, fy = self.get_factors()
        self.lbl_preview.setText(f"Compensación resultante:  X = {fx:.2f}%   |   Y = {fy:.2f}%")

    def get_factors(self) -> Tuple[float, float]:
        fx = 50.0 / max(self.spn_meas_x.value(), 1.0) * 100.0
        fy = 50.0 / max(self.spn_meas_y.value(), 1.0) * 100.0
        return round(fx, 2), round(fy, 2)


# ---------------------------------------------------------------------------
# Edit Custom Dimension Dialog (Unit Conversion + Optional Custom Text)
# ---------------------------------------------------------------------------

class EditDimensionDialog(QDialog):
    _UNIT_VALUES = ["", "mm", "cm", "m", "in"]

    def __init__(self, cd: CustomDimension, global_unit: str = "mm", parent=None):
        super().__init__(parent)
        self.cd = cd
        self.global_unit = global_unit or "mm"
        self.setWindowTitle("Editar cota manual")
        self.setFixedWidth(380)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        form = QFormLayout()
        self.cmb_unit = QComboBox()
        self.cmb_unit.addItems([
            f"Global del plano ({self.global_unit})",
            "Milímetros (mm)",
            "Centímetros (cm)",
            "Metros (m)",
            "Pulgadas (in)",
        ])
        cur_u = getattr(cd, "unit", "")
        u_idx = self._UNIT_VALUES.index(cur_u) if cur_u in self._UNIT_VALUES else 0
        self.cmb_unit.setCurrentIndex(u_idx)
        form.addRow("Unidad de esta cota:", self.cmb_unit)

        self.lbl_preview = QLabel("")
        self.lbl_preview.setStyleSheet("font-weight: 600; color: #3b82f6;")
        form.addRow("Vista previa:", self.lbl_preview)

        self.ed_label = QLineEdit(cd.label.strip())
        self.ed_label.setPlaceholderText("Automático según unidad")
        form.addRow("Texto personalizado:", self.ed_label)
        lay.addLayout(form)

        self.cmb_unit.currentIndexChanged.connect(self._update_preview)
        self._update_preview()

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btn_auto = QPushButton("Usar automático")
        btn_auto.clicked.connect(lambda: self.ed_label.setText(""))
        btns.addButton(btn_auto, QDialogButtonBox.ResetRole)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

    def _update_preview(self):
        u = self._UNIT_VALUES[self.cmb_unit.currentIndex()] or self.global_unit
        k = getattr(self.cd, "kind", "linear")
        pref = "Ø " if k == "diameter" else ("R " if k == "radius" else "")
        self.lbl_preview.setText(format_dim_value(self.cd.dist_mm, u, pref))

    def get_values(self) -> Tuple[str, str]:
        return self._UNIT_VALUES[self.cmb_unit.currentIndex()], self.ed_label.text().strip()


# ---------------------------------------------------------------------------
# Sidebar Property Search & Hotkey Editor Dialogs
# ---------------------------------------------------------------------------

class ParamSearchDialog(QDialog):
    """Orca Slicer-style quick property search popup for sidebar controls."""

    def __init__(self, items: List[Tuple[str, str, str, QWidget, str]], parent=None):
        super().__init__(parent)
        self._items = items
        self.selected_entry: Optional[Tuple[str, str, QWidget]] = None
        self.setWindowTitle("Buscar propiedad")
        self.resize(470, 390)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        lbl_hint = QLabel("Escribí el nombre o palabra clave del parámetro y hacé clic para ir directo a él:")
        lbl_hint.setWordWrap(True)
        lbl_hint.setStyleSheet("color: #8b949e; font-size: 11px;")
        lay.addWidget(lbl_hint)

        self.ed_query = QLineEdit()
        self.ed_query.setPlaceholderText("Ej: escala, solape, grosor, ángulo, corte, grilla, rótulo...")
        self.ed_query.textChanged.connect(self._apply_filter)
        self.ed_query.returnPressed.connect(self._accept_current)
        self.ed_query.installEventFilter(self)
        lay.addWidget(self.ed_query)

        self.list_results = QListWidget()
        self.list_results.itemClicked.connect(lambda _it: self._accept_current())
        self.list_results.itemActivated.connect(lambda _it: self._accept_current())
        lay.addWidget(self.list_results, 1)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText("Ir a parámetro")
        btns.button(QDialogButtonBox.Cancel).setText("Cerrar")
        btns.accepted.connect(self._accept_current)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self._apply_filter("")
        self.ed_query.setFocus()

    def eventFilter(self, obj: QObject, ev: QEvent) -> bool:
        if obj is self.ed_query and ev.type() == QEvent.KeyPress:
            key = ev.key()
            if key in (Qt.Key_Down, Qt.Key_Up) and self.list_results.count() > 0:
                row = self.list_results.currentRow()
                nxt = (row + 1 if key == Qt.Key_Down else row - 1) % self.list_results.count()
                self.list_results.setCurrentRow(nxt)
                return True
        return super().eventFilter(obj, ev)

    def _apply_filter(self, txt: str):
        q = _strip_accents(txt.strip())
        self.list_results.clear()
        for idx, (skey, stitle, pname, target_w, kw) in enumerate(self._items):
            haystack = _strip_accents(f"{stitle} {pname} {kw}")
            if not q or all(tok in haystack for tok in q.split()):
                it = QListWidgetItem(f"{stitle}  ›  {pname}")
                it.setData(Qt.UserRole, idx)
                self.list_results.addItem(it)
        if self.list_results.count() > 0:
            self.list_results.setCurrentRow(0)

    def _accept_current(self):
        it = self.list_results.currentItem()
        if it is None:
            return
        idx = it.data(Qt.UserRole)
        if 0 <= idx < len(self._items):
            skey, _stitle, pname, target_w, _kw = self._items[idx]
            self.selected_entry = (skey, pname, target_w)
            self.accept()


class _EditHotkeyDialog(QDialog):
    """Capture a custom key combination for any Cota3D action."""

    def __init__(self, action_label: str, current_seq: str, default_seq: str, parent=None):
        super().__init__(parent)
        self._default_seq = default_seq
        self.result_seq = current_seq
        self.setWindowTitle("Editar atajo de teclado")
        self.setFixedWidth(380)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)

        lbl = QLabel(f"Acción: <b>{action_label}</b>")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)

        self.seq_edit = QKeySequenceEdit(QKeySequence(current_seq) if current_seq else QKeySequence())
        lay.addWidget(self.seq_edit)

        lbl_def = QLabel(f"Valor de fábrica: <code>{default_seq or '(Sin asignar)'}</code>")
        lbl_def.setStyleSheet("color: #8b949e; font-size: 11px;")
        lay.addWidget(lbl_def)

        row_tools = QHBoxLayout()
        btn_clr = QPushButton("Sin asignar")
        btn_clr.clicked.connect(lambda: self.seq_edit.setKeySequence(QKeySequence()))
        btn_def = QPushButton("↺ Usar de fábrica")
        btn_def.clicked.connect(lambda: self.seq_edit.setKeySequence(QKeySequence(self._default_seq) if self._default_seq else QKeySequence()))
        row_tools.addWidget(btn_clr)
        row_tools.addWidget(btn_def)
        lay.addLayout(row_tools)

        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.button(QDialogButtonBox.Ok).setText("Guardar atajo")
        btns.button(QDialogButtonBox.Cancel).setText("Cancelar")
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
        self.seq_edit.setFocus()

    def _on_ok(self):
        self.result_seq = self.seq_edit.keySequence().toString(QKeySequence.PortableText)
        self.accept()


# ---------------------------------------------------------------------------
# Help Center & About Dialog ("Ayuda y Acerca de Cota3D")
# ---------------------------------------------------------------------------

class SettingsDialog(QDialog):
    """Dedicated multi-section Settings & Preferences dialog (⚙ / Ctrl+,)."""

    _LOG_LEVEL_ITEMS = [
        ("OFF — Desactivado", "OFF"),
        ("ERROR — Solo errores", "ERROR"),
        ("WARNING — Advertencias y errores", "WARNING"),
        ("INFO — Estándar (recomendado)", "INFO"),
        ("DEBUG — Diagnóstico detallado", "DEBUG"),
    ]

    def __init__(self, main_win: "MainWindow", initial_page: int = 0, parent=None):
        super().__init__(parent or main_win)
        self._main = main_win
        self.setWindowTitle("Ajustes y Configuración — Cota3D")
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowSystemMenuHint
        )
        self.setSizeGripEnabled(True)
        self.resize(880, 620)
        self.setMinimumSize(740, 520)

        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(14, 14, 14, 12)
        root_lay.setSpacing(10)

        body = QHBoxLayout()
        body.setSpacing(12)

        self.nav_list = QListWidget()
        self.nav_list.setFixedWidth(210)
        for txt in (
            "⚙  General e Interfaz",
            "🖱  Usabilidad y Lienzo",
            "⌨  Atajos de teclado",
            "📐  Predeterminados",
            "⚡  Rendimiento y 3D",
            "🛠  Diagnóstico y Respaldo",
        ):
            it = QListWidgetItem(txt)
            it.setSizeHint(it.sizeHint().__class__(195, 34))
            self.nav_list.addItem(it)
        body.addWidget(self.nav_list)

        self.pages = QStackedWidget()
        body.addWidget(self.pages, 1)
        root_lay.addLayout(body, 1)

        def _wrap_page():
            sc = QScrollArea()
            sc.setWidgetResizable(True)
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(8, 4, 12, 12)
            v.setSpacing(10)
            sc.setWidget(w)
            return sc, v

        # ---- Page 0: General e Interfaz ----
        sc0, l0 = _wrap_page()
        gb_lang = QGroupBox("Apariencia e Idioma")
        fl0 = QFormLayout(gb_lang)
        fl0.setSpacing(8)
        self.cmb_lang = QComboBox()
        self.cmb_lang.addItem("Español (Argentina / Latinoamérica)", "es")
        self.cmb_lang.addItem("English", "en")
        fl0.addRow("Idioma de la interfaz:", self.cmb_lang)

        self.cmb_theme_mode = QComboBox()
        self.cmb_theme_mode.addItem("Oscuro", "dark")
        self.cmb_theme_mode.addItem("Claro", "light")
        self.cmb_theme_mode.addItem("Seguir sistema operativo", "system")
        fl0.addRow("Tema visual:", self.cmb_theme_mode)

        self.chk_compact = QCheckBox("Modo compacto de interfaz (espaciado reducido para pantallas chicas)")
        fl0.addRow("", self.chk_compact)
        l0.addWidget(gb_lang)

        gb_beh = QGroupBox("Inicio, Sesión y Confirmaciones")
        vb_beh = QVBoxLayout(gb_beh)
        vb_beh.setSpacing(6)
        self.chk_remember_win = QCheckBox("Recordar tamaño y posición de la ventana al iniciar")
        self.chk_remember_dir = QCheckBox("Recordar última carpeta abierta")
        self.chk_confirm_close = QCheckBox("Pedir confirmación al cerrar si hay cotas manuales cargadas")
        self.chk_confirm_reset = QCheckBox("Pedir confirmación antes de restaurar todos los parámetros a fábrica")
        for cb in (self.chk_remember_win, self.chk_remember_dir, self.chk_confirm_close, self.chk_confirm_reset):
            vb_beh.addWidget(cb)
        l0.addWidget(gb_beh)

        gb_auto = QGroupBox("Autoguardado por Pestaña (estilo Blender)")
        fl_auto = QFormLayout(gb_auto)
        fl_auto.setSpacing(8)
        self.chk_autosave = QCheckBox("Activar autoguardado automático de planos (.cota3d)")
        fl_auto.addRow("", self.chk_autosave)

        self.spn_autosave_min = QSpinBox()
        self.spn_autosave_min.setRange(1, 60)
        self.spn_autosave_min.setSuffix(" min")
        fl_auto.addRow("Intervalo de autoguardado:", self.spn_autosave_min)
        self.chk_autosave.toggled.connect(self.spn_autosave_min.setEnabled)

        self.chk_autosave_overwrite = QCheckBox("Guardar también directo sobre el archivo .cota3d ya guardado")
        fl_auto.addRow("", self.chk_autosave_overwrite)

        row_as = QHBoxLayout()
        self.btn_open_autosave_dir = QPushButton("Abrir carpeta autosave/")
        self.btn_open_autosave_dir.clicked.connect(lambda: (os.makedirs(AUTOSAVE_DIR, exist_ok=True), QDesktopServices.openUrl(QUrl.fromLocalFile(AUTOSAVE_DIR))))
        row_as.addWidget(self.btn_open_autosave_dir)
        row_as.addStretch(1)
        fl_auto.addRow("Respaldo automático:", row_as)
        l0.addWidget(gb_auto)
        l0.addStretch(1)
        self.pages.addWidget(sc0)

        # ---- Page 1: Usabilidad y Lienzo ----
        sc1, l1 = _wrap_page()
        gb_nav = QGroupBox("Navegación y Panel Lateral")
        fl1 = QFormLayout(gb_nav)
        fl1.setSpacing(8)
        self.spn_zoom_sens = QDoubleSpinBox()
        self.spn_zoom_sens.setRange(1.05, 1.40)
        self.spn_zoom_sens.setSingleStep(0.05)
        self.spn_zoom_sens.setDecimals(2)
        self.spn_zoom_sens.setSuffix(" ×")
        fl1.addRow("Sensibilidad de rueda (zoom):", self.spn_zoom_sens)

        self.chk_invert_zoom = QCheckBox("Invertir dirección de la rueda para acercar/alejar")
        fl1.addRow("", self.chk_invert_zoom)

        self.cmb_pan_btn = QComboBox()
        self.cmb_pan_btn.addItem("Clic izquierdo o medio (predeterminado)", "left_or_middle")
        self.cmb_pan_btn.addItem("Solo clic medio (rueda)", "middle_only")
        self.cmb_pan_btn.addItem("Clic derecho o medio", "right_or_middle")
        fl1.addRow("Botón de paneo en lienzo:", self.cmb_pan_btn)

        self.chk_mid_reset = QCheckBox("Clic medio (rueda) sobre parámetro del panel restaura a fábrica")
        self.chk_wheel_prot = QCheckBox("Proteger controles del panel lateral contra rueda accidental al scrollear")
        fl1.addRow("", self.chk_mid_reset)
        fl1.addRow("", self.chk_wheel_prot)
        l1.addWidget(gb_nav)

        gb_dim = QGroupBox("Acotación e Imán OSNAP")
        fl1b = QFormLayout(gb_dim)
        fl1b.setSpacing(8)
        self.spn_osnap_rad = QSpinBox()
        self.spn_osnap_rad.setRange(6, 30)
        self.spn_osnap_rad.setSuffix(" px")
        fl1b.addRow("Radio de captura OSNAP:", self.spn_osnap_rad)

        self.chk_osnap_always = QCheckBox("Imán OSNAP siempre activo en Acotar (mantener Ctrl para suspender)")
        fl1b.addRow("", self.chk_osnap_always)

        self.cmb_dim_decimals = QComboBox()
        self.cmb_dim_decimals.addItem("0 decimales (ej. 32 mm)", 0)
        self.cmb_dim_decimals.addItem("1 decimal (ej. 32.0 mm)", 1)
        self.cmb_dim_decimals.addItem("2 decimales (ej. 32.00 mm — estándar)", 2)
        self.cmb_dim_decimals.addItem("3 decimales (ej. 32.000 mm)", 3)
        fl1b.addRow("Precisión de cotas:", self.cmb_dim_decimals)
        l1.addWidget(gb_dim)
        l1.addStretch(1)
        self.pages.addWidget(sc1)

        # ---- Page 2: Atajos de teclado ----
        w2 = QWidget()
        l2 = QVBoxLayout(w2)
        l2.setContentsMargins(8, 4, 12, 8)
        l2.setSpacing(8)
        lbl_hk_info = QLabel("Hacé doble clic sobre cualquier acción para editar su combinación de teclas (o usá los botones inferiores):")
        lbl_hk_info.setWordWrap(True)
        lbl_hk_info.setStyleSheet("color: #8b949e; font-size: 11.5px;")
        l2.addWidget(lbl_hk_info)

        self.ed_hk_filter = QLineEdit()
        self.ed_hk_filter.setPlaceholderText("Filtrar atajo o acción (ej: zoom, comparar, pdf, Ctrl+P, pestaña)...")
        self.ed_hk_filter.textChanged.connect(self._refresh_hotkeys_table)
        l2.addWidget(self.ed_hk_filter)

        self.tbl_hotkeys = QTableWidget(0, 4)
        self.tbl_hotkeys.setHorizontalHeaderLabels(["Categoría", "Acción", "Atajo actual", "Fábrica"])
        self.tbl_hotkeys.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_hotkeys.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_hotkeys.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl_hotkeys.verticalHeader().setVisible(False)
        self.tbl_hotkeys.verticalHeader().setDefaultSectionSize(24)
        hk_hdr = self.tbl_hotkeys.horizontalHeader()
        hk_hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hk_hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hk_hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hk_hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_hotkeys.cellDoubleClicked.connect(lambda _r, _c: self._on_edit_selected_hotkey())
        l2.addWidget(self.tbl_hotkeys, 1)

        row_hk_btns = QHBoxLayout()
        btn_hk_edit = QPushButton("Editar atajo...")
        btn_hk_edit.clicked.connect(self._on_edit_selected_hotkey)
        btn_hk_clear = QPushButton("Quitar atajo")
        btn_hk_clear.clicked.connect(self._on_clear_selected_hotkey)
        btn_hk_reset_one = QPushButton("↺ Restaurar seleccionado")
        btn_hk_reset_one.clicked.connect(self._on_reset_selected_hotkey)
        btn_hk_reset_all = QPushButton("↺ Restaurar todos a fábrica")
        btn_hk_reset_all.clicked.connect(self._on_reset_all_hotkeys)
        row_hk_btns.addWidget(btn_hk_edit)
        row_hk_btns.addWidget(btn_hk_clear)
        row_hk_btns.addWidget(btn_hk_reset_one)
        row_hk_btns.addStretch(1)
        row_hk_btns.addWidget(btn_hk_reset_all)
        l2.addLayout(row_hk_btns)
        self.pages.addWidget(w2)

        # ---- Page 3: Predeterminados de Trabajo ----
        sc3, l3 = _wrap_page()
        gb_def = QGroupBox("Valores iniciales para proyectos nuevos y nuevas pestañas")
        fl3 = QFormLayout(gb_def)
        fl3.setSpacing(8)
        self.cmb_def_std = QComboBox()
        self.cmb_def_std.addItems(["ISO (1er Diedro / IRAM)", "ANSI (3er Diedro)"])
        fl3.addRow("Norma de proyección:", self.cmb_def_std)

        self.cmb_def_paper = QComboBox()
        self.cmb_def_paper.addItems(list(PAPER_SIZES_MM.keys()))
        fl3.addRow("Tamaño de hoja habitual:", self.cmb_def_paper)

        self.cmb_def_unit = QComboBox()
        self.cmb_def_unit.addItems(["Milímetros (mm)", "Centímetros (cm)", "Metros (m)", "Pulgadas (in)"])
        fl3.addRow("Unidad de cotas por defecto:", self.cmb_def_unit)

        self.cmb_def_tb_style = QComboBox()
        self.cmb_def_tb_style.addItems(["Compacto (14 mm)", "Técnico IRAM 4508 (22 mm)"])
        fl3.addRow("Formato de rótulo:", self.cmb_def_tb_style)

        self.spn_def_cal_x = QDoubleSpinBox()
        self.spn_def_cal_x.setRange(80.0, 120.0)
        self.spn_def_cal_x.setDecimals(2)
        self.spn_def_cal_x.setSingleStep(0.05)
        self.spn_def_cal_x.setSuffix(" %")
        fl3.addRow("Calibración fija impresora X:", self.spn_def_cal_x)

        self.spn_def_cal_y = QDoubleSpinBox()
        self.spn_def_cal_y.setRange(80.0, 120.0)
        self.spn_def_cal_y.setDecimals(2)
        self.spn_def_cal_y.setSingleStep(0.05)
        self.spn_def_cal_y.setSuffix(" %")
        fl3.addRow("Calibración fija impresora Y:", self.spn_def_cal_y)

        self.ed_def_author = QLineEdit()
        self.ed_def_author.setPlaceholderText("Ej: MBMR 3D Works (Rodrigo Gelso)")
        fl3.addRow("Autor por defecto:", self.ed_def_author)

        self.ed_def_header = QLineEdit()
        self.ed_def_header.setPlaceholderText("COTA3D — PLANO TÉCNICO")
        fl3.addRow("Encabezado por defecto:", self.ed_def_header)
        l3.addWidget(gb_def)

        row_apply_now = QHBoxLayout()
        self.btn_apply_work_defaults_now = QPushButton("Aplicar estos predeterminados al plano actual")
        self.btn_apply_work_defaults_now.clicked.connect(self._on_apply_work_defaults_now)
        row_apply_now.addWidget(self.btn_apply_work_defaults_now)
        row_apply_now.addStretch(1)
        l3.addLayout(row_apply_now)
        l3.addStretch(1)
        self.pages.addWidget(sc3)

        # ---- Page 4: Rendimiento y 3D ----
        sc4, l4 = _wrap_page()
        gb_perf = QGroupBox("Caché y Calidad de Vista Previa (Exportar PDF/PNG siempre al máximo)")
        fl4 = QFormLayout(gb_perf)
        fl4.setSpacing(8)
        self.cmb_preview_q = QComboBox()
        self.cmb_preview_q.addItem("Alta nitidez (recomendado)", "high")
        self.cmb_preview_q.addItem("Balanceada (85%)", "balanced")
        self.cmb_preview_q.addItem("Rápida (65% — PCs modestas)", "fast")
        fl4.addRow("Calidad de lienzo:", self.cmb_preview_q)

        self.spn_tile_cache = QSpinBox()
        self.spn_tile_cache.setRange(16, 160)
        self.spn_tile_cache.setSuffix(" hojas")
        fl4.addRow("Límite de caché en RAM (LRU):", self.spn_tile_cache)

        self.chk_fast_pan_aa = QCheckBox("Reducir suavizado (antialiasing) durante arrastre rápido en el lienzo")
        fl4.addRow("", self.chk_fast_pan_aa)
        l4.addWidget(gb_perf)

        gb_3d = QGroupBox("Protección con Modelos Grandes y Mallas 3D")
        fl4b = QFormLayout(gb_3d)
        fl4b.setSpacing(8)
        self.cmb_large_guard = QComboBox()
        self.cmb_large_guard.addItem("Auto-ajustar a 1 hoja si supera umbral", "auto")
        self.cmb_large_guard.addItem("Preguntar antes de ajustar a 1 hoja", "ask")
        self.cmb_large_guard.addItem("Desactivado (mantener escala seleccionada)", "off")
        fl4b.addRow("Modelos gigantes al abrir:", self.cmb_large_guard)

        self.spn_large_thresh = QSpinBox()
        self.spn_large_thresh.setRange(10, 100)
        self.spn_large_thresh.setSuffix(" hojas")
        fl4b.addRow("Umbral de protección:", self.spn_large_thresh)

        self.spn_mesh_warn = QSpinBox()
        self.spn_mesh_warn.setRange(0, 5000000)
        self.spn_mesh_warn.setSingleStep(50000)
        self.spn_mesh_warn.setSpecialValueText("Desactivado")
        self.spn_mesh_warn.setSuffix(" triángulos")
        fl4b.addRow("Aviso de malla pesada:", self.spn_mesh_warn)
        l4.addWidget(gb_3d)
        l4.addStretch(1)
        self.pages.addWidget(sc4)

        # ---- Page 5: Diagnóstico, Logs y Respaldo ----
        sc5, l5 = _wrap_page()
        gb_log = QGroupBox("Registros de Diagnóstico (carpeta logs/)")
        fl5 = QFormLayout(gb_log)
        fl5.setSpacing(8)
        self.cmb_log_level = QComboBox()
        for label_txt, level_val in self._LOG_LEVEL_ITEMS:
            self.cmb_log_level.addItem(label_txt, level_val)
        fl5.addRow("Nivel de log:", self.cmb_log_level)

        self.spn_log_kb = QSpinBox()
        self.spn_log_kb.setRange(128, 4096)
        self.spn_log_kb.setSingleStep(64)
        self.spn_log_kb.setSuffix(" KB")
        fl5.addRow("Tamaño máximo por archivo:", self.spn_log_kb)

        self.spn_log_ret = QSpinBox()
        self.spn_log_ret.setRange(2, 50)
        self.spn_log_ret.setSuffix(" archivos")
        fl5.addRow("Sesiones recientes retenidas:", self.spn_log_ret)

        row_log_btns = QHBoxLayout()
        self.btn_open_logs_dir = QPushButton("Abrir carpeta logs/")
        self.btn_open_logs_dir.clicked.connect(self._on_open_logs_dir)
        self.btn_open_log = QPushButton("Abrir log actual")
        self.btn_open_log.clicked.connect(self._on_open_log)
        self.btn_clear_logs = QPushButton("Limpiar logs antiguos")
        self.btn_clear_logs.clicked.connect(self._on_clear_old_logs)
        row_log_btns.addWidget(self.btn_open_logs_dir)
        row_log_btns.addWidget(self.btn_open_log)
        row_log_btns.addWidget(self.btn_clear_logs)
        row_log_btns.addStretch(1)
        fl5.addRow("Archivos:", row_log_btns)
        l5.addWidget(gb_log)

        gb_bak = QGroupBox("Respaldo y Restablecimiento")
        vb_bak = QHBoxLayout(gb_bak)
        vb_bak.setSpacing(8)
        self.btn_export_cfg = QPushButton("Exportar configuración (.json)...")
        self.btn_export_cfg.clicked.connect(self._on_export_config)
        self.btn_import_cfg = QPushButton("Importar configuración (.json)...")
        self.btn_import_cfg.clicked.connect(self._on_import_config)
        self.btn_factory_app = QPushButton("Restablecer aplicación a fábrica")
        self.btn_factory_app.clicked.connect(self._on_factory_reset_app)
        vb_bak.addWidget(self.btn_export_cfg)
        vb_bak.addWidget(self.btn_import_cfg)
        vb_bak.addStretch(1)
        vb_bak.addWidget(self.btn_factory_app)
        l5.addWidget(gb_bak)
        l5.addStretch(1)
        self.pages.addWidget(sc5)

        self.nav_list.currentRowChanged.connect(self.pages.setCurrentIndex)

        # ---- Bottom Dialog Controls ----
        row_foot = QHBoxLayout()
        self.btn_reset_page = QPushButton("Restaurar página a fábrica")
        self.btn_reset_page.clicked.connect(self._on_restore_page_defaults)
        row_foot.addWidget(self.btn_reset_page)
        row_foot.addStretch(1)

        btn_apply = QPushButton("Aplicar")
        btn_apply.clicked.connect(self.apply_settings)
        btn_ok = QPushButton("Aceptar")
        btn_ok.setObjectName("primaryBtn")
        btn_ok.clicked.connect(self._on_accept)
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        row_foot.addWidget(btn_apply)
        row_foot.addWidget(btn_ok)
        row_foot.addWidget(btn_cancel)
        root_lay.addLayout(row_foot)

        self.load_from_main()
        idx_p = max(0, min(self.pages.count() - 1, int(initial_page)))
        self.nav_list.setCurrentRow(idx_p)
        self.pages.setCurrentIndex(idx_p)

    def _set_combo_data(self, cmb: QComboBox, val: Any):
        i = cmb.findData(val)
        if i >= 0:
            cmb.setCurrentIndex(i)

    def load_from_main(self):
        s = normalize_app_settings(getattr(self._main, "app_settings", {}))
        self._set_combo_data(self.cmb_lang, s["language"])
        self._set_combo_data(self.cmb_theme_mode, s["ui_theme_mode"])
        self.chk_compact.setChecked(s["ui_compact"])
        self.chk_remember_win.setChecked(s["remember_window"])
        self.chk_remember_dir.setChecked(s["remember_last_dir"])
        self.chk_confirm_close.setChecked(s["confirm_close_with_dims"])
        self.chk_confirm_reset.setChecked(s["confirm_reset_all"])
        self.chk_autosave.setChecked(s["autosave_enabled"])
        self.spn_autosave_min.setValue(s["autosave_interval_min"])
        self.spn_autosave_min.setEnabled(s["autosave_enabled"])
        self.chk_autosave_overwrite.setChecked(s["autosave_overwrite_saved"])

        self.spn_zoom_sens.setValue(s["zoom_sensitivity"])
        self.chk_invert_zoom.setChecked(s["invert_zoom"])
        self._set_combo_data(self.cmb_pan_btn, s["pan_button"])
        self.chk_mid_reset.setChecked(s["middle_click_reset"])
        self.chk_wheel_prot.setChecked(s["sidebar_wheel_protect"])
        self.spn_osnap_rad.setValue(s["osnap_radius_px"])
        self.chk_osnap_always.setChecked(s["osnap_always_on"])
        self._set_combo_data(self.cmb_dim_decimals, s["dim_decimals"])

        self.cmb_def_std.setCurrentIndex(s["default_standard"])
        pi = self.cmb_def_paper.findText(s["default_paper"])
        self.cmb_def_paper.setCurrentIndex(pi if pi >= 0 else 0)
        self.cmb_def_unit.setCurrentIndex(s["default_dim_unit"])
        self.cmb_def_tb_style.setCurrentIndex(s["default_tb_style"])
        self.spn_def_cal_x.setValue(s["default_cal_x"])
        self.spn_def_cal_y.setValue(s["default_cal_y"])
        self.ed_def_author.setText(s["default_author"])
        self.ed_def_header.setText(s["default_header"])

        self._set_combo_data(self.cmb_preview_q, s["preview_quality"])
        self.spn_tile_cache.setValue(s["tile_cache_limit"])
        self.chk_fast_pan_aa.setChecked(s["fast_pan_aa"])
        self._set_combo_data(self.cmb_large_guard, s["large_model_guard"])
        self.spn_large_thresh.setValue(s["large_model_tile_threshold"])
        self.spn_mesh_warn.setValue(s["mesh_warn_triangles"])

        self._set_combo_data(self.cmb_log_level, get_log_level())
        self.spn_log_kb.setValue(s["log_max_kb"])
        self.spn_log_ret.setValue(s["log_retention_files"])
        self._refresh_log_ui_state()
        self._refresh_hotkeys_table()

    def collect_settings(self) -> Dict[str, Any]:
        return normalize_app_settings({
            "language": self.cmb_lang.currentData(),
            "ui_theme_mode": self.cmb_theme_mode.currentData(),
            "ui_compact": self.chk_compact.isChecked(),
            "remember_window": self.chk_remember_win.isChecked(),
            "remember_last_dir": self.chk_remember_dir.isChecked(),
            "confirm_close_with_dims": self.chk_confirm_close.isChecked(),
            "confirm_reset_all": self.chk_confirm_reset.isChecked(),
            "autosave_enabled": self.chk_autosave.isChecked(),
            "autosave_interval_min": self.spn_autosave_min.value(),
            "autosave_overwrite_saved": self.chk_autosave_overwrite.isChecked(),
            "zoom_sensitivity": self.spn_zoom_sens.value(),
            "invert_zoom": self.chk_invert_zoom.isChecked(),
            "pan_button": self.cmb_pan_btn.currentData(),
            "middle_click_reset": self.chk_mid_reset.isChecked(),
            "sidebar_wheel_protect": self.chk_wheel_prot.isChecked(),
            "osnap_radius_px": self.spn_osnap_rad.value(),
            "osnap_always_on": self.chk_osnap_always.isChecked(),
            "dim_decimals": self.cmb_dim_decimals.currentData(),
            "default_standard": self.cmb_def_std.currentIndex(),
            "default_paper": self.cmb_def_paper.currentText(),
            "default_dim_unit": self.cmb_def_unit.currentIndex(),
            "default_tb_style": self.cmb_def_tb_style.currentIndex(),
            "default_cal_x": self.spn_def_cal_x.value(),
            "default_cal_y": self.spn_def_cal_y.value(),
            "default_author": self.ed_def_author.text().strip(),
            "default_header": self.ed_def_header.text().strip() or "COTA3D — PLANO TÉCNICO",
            "preview_quality": self.cmb_preview_q.currentData(),
            "tile_cache_limit": self.spn_tile_cache.value(),
            "fast_pan_aa": self.chk_fast_pan_aa.isChecked(),
            "large_model_guard": self.cmb_large_guard.currentData(),
            "large_model_tile_threshold": self.spn_large_thresh.value(),
            "mesh_warn_triangles": self.spn_mesh_warn.value(),
            "log_max_kb": self.spn_log_kb.value(),
            "log_retention_files": self.spn_log_ret.value(),
        })

    def apply_settings(self):
        lvl = str(self.cmb_log_level.currentData() or "INFO")
        self._main.apply_app_settings(self.collect_settings(), new_log_level=lvl, save=True)
        self._refresh_log_ui_state()

    def _on_accept(self):
        self.apply_settings()
        self.accept()

    def _on_apply_work_defaults_now(self):
        self.apply_settings()
        self._main.apply_work_defaults_to_current()
        self._main._set_status("Predeterminados aplicados al plano actual.")

    def _on_restore_page_defaults(self):
        idx = self.pages.currentIndex()
        d = APP_SETTINGS_DEFAULTS
        if idx == 0:
            self._set_combo_data(self.cmb_lang, d["language"])
            self._set_combo_data(self.cmb_theme_mode, d["ui_theme_mode"])
            self.chk_compact.setChecked(d["ui_compact"])
            self.chk_remember_win.setChecked(d["remember_window"])
            self.chk_remember_dir.setChecked(d["remember_last_dir"])
            self.chk_confirm_close.setChecked(d["confirm_close_with_dims"])
            self.chk_confirm_reset.setChecked(d["confirm_reset_all"])
            self.chk_autosave.setChecked(d["autosave_enabled"])
            self.spn_autosave_min.setValue(d["autosave_interval_min"])
            self.chk_autosave_overwrite.setChecked(d["autosave_overwrite_saved"])
        elif idx == 1:
            self.spn_zoom_sens.setValue(d["zoom_sensitivity"])
            self.chk_invert_zoom.setChecked(d["invert_zoom"])
            self._set_combo_data(self.cmb_pan_btn, d["pan_button"])
            self.chk_mid_reset.setChecked(d["middle_click_reset"])
            self.chk_wheel_prot.setChecked(d["sidebar_wheel_protect"])
            self.spn_osnap_rad.setValue(d["osnap_radius_px"])
            self.chk_osnap_always.setChecked(d["osnap_always_on"])
            self._set_combo_data(self.cmb_dim_decimals, d["dim_decimals"])
        elif idx == 2:
            self._on_reset_all_hotkeys()
        elif idx == 3:
            self.cmb_def_std.setCurrentIndex(d["default_standard"])
            self.cmb_def_paper.setCurrentText(d["default_paper"])
            self.cmb_def_unit.setCurrentIndex(d["default_dim_unit"])
            self.cmb_def_tb_style.setCurrentIndex(d["default_tb_style"])
            self.spn_def_cal_x.setValue(d["default_cal_x"])
            self.spn_def_cal_y.setValue(d["default_cal_y"])
            self.ed_def_author.setText(d["default_author"])
            self.ed_def_header.setText(d["default_header"])
        elif idx == 4:
            self._set_combo_data(self.cmb_preview_q, d["preview_quality"])
            self.spn_tile_cache.setValue(d["tile_cache_limit"])
            self.chk_fast_pan_aa.setChecked(d["fast_pan_aa"])
            self._set_combo_data(self.cmb_large_guard, d["large_model_guard"])
            self.spn_large_thresh.setValue(d["large_model_tile_threshold"])
            self.spn_mesh_warn.setValue(d["mesh_warn_triangles"])
        elif idx == 5:
            self._set_combo_data(self.cmb_log_level, "INFO")
            self.spn_log_kb.setValue(d["log_max_kb"])
            self.spn_log_ret.setValue(d["log_retention_files"])

    # ---- Hotkeys management (Page 2) ----

    def _get_hotkeys_map(self) -> Dict[str, str]:
        return dict(self._main._hotkeys)

    def _apply_hotkey_update(self, action_id: str, new_seq: str):
        self._main.set_hotkey(action_id, new_seq)
        self._refresh_hotkeys_table()

    def _refresh_hotkeys_table(self):
        cur_map = self._get_hotkeys_map()
        q = _strip_accents(self.ed_hk_filter.text().strip()) if hasattr(self, "ed_hk_filter") else ""
        rows = []
        for aid, cat, label, dseq in HOTKEY_DEFS:
            cur_s = cur_map.get(aid, dseq)
            hay = _strip_accents(f"{cat} {label} {cur_s} {dseq}")
            if not q or all(tok in hay for tok in q.split()):
                rows.append((aid, cat, label, cur_s, dseq))

        self.tbl_hotkeys.setRowCount(len(rows))
        for r, (aid, cat, label, cur_s, dseq) in enumerate(rows):
            it_cat = QTableWidgetItem(cat)
            it_act = QTableWidgetItem(label)
            it_act.setData(Qt.UserRole, aid)
            it_cur = QTableWidgetItem(cur_s or "—")
            it_def = QTableWidgetItem(dseq or "—")
            it_cur.setTextAlignment(Qt.AlignCenter)
            it_def.setTextAlignment(Qt.AlignCenter)
            if cur_s != dseq:
                it_cur.setForeground(QColor(249, 115, 22))
                f = it_cur.font()
                f.setBold(True)
                it_cur.setFont(f)
            self.tbl_hotkeys.setItem(r, 0, it_cat)
            self.tbl_hotkeys.setItem(r, 1, it_act)
            self.tbl_hotkeys.setItem(r, 2, it_cur)
            self.tbl_hotkeys.setItem(r, 3, it_def)

    def _selected_hotkey_row(self) -> Optional[Tuple[str, str, str]]:
        row = self.tbl_hotkeys.currentRow()
        if row < 0:
            return None
        it = self.tbl_hotkeys.item(row, 1)
        if it is None:
            return None
        aid = it.data(Qt.UserRole)
        for d_aid, _cat, label, dseq in HOTKEY_DEFS:
            if d_aid == aid:
                return d_aid, label, dseq
        return None

    def _on_edit_selected_hotkey(self):
        sel = self._selected_hotkey_row()
        if sel is None:
            return
        aid, label, dseq = sel
        cur_map = self._get_hotkeys_map()
        dlg = _EditHotkeyDialog(label, cur_map.get(aid, dseq), dseq, self)
        if dlg.exec() == QDialog.Accepted:
            new_seq = dlg.result_seq
            if new_seq:
                norm_new = QKeySequence(new_seq).toString(QKeySequence.PortableText)
                conflict = next(
                    ((o_id, o_lbl) for o_id, _c, o_lbl, o_def in HOTKEY_DEFS if o_id != aid and cur_map.get(o_id, o_def) == norm_new),
                    None,
                )
                if conflict is not None:
                    ans = QMessageBox.question(
                        self, "Atajo ya asignado",
                        f"La combinación «{norm_new}» ya está asignada a «{conflict[1]}».\n¿Reasignarla a «{label}»?",
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes,
                    )
                    if ans != QMessageBox.Yes:
                        return
                    self._apply_hotkey_update(conflict[0], "")
                new_seq = norm_new
            self._apply_hotkey_update(aid, new_seq)

    def _on_clear_selected_hotkey(self):
        sel = self._selected_hotkey_row()
        if sel is not None:
            self._apply_hotkey_update(sel[0], "")

    def _on_reset_selected_hotkey(self):
        sel = self._selected_hotkey_row()
        if sel is not None:
            self._apply_hotkey_update(sel[0], sel[2])

    def _on_reset_all_hotkeys(self):
        self._main.reset_all_hotkeys()
        self._refresh_hotkeys_table()

    # ---- Diagnostics & Backup (Page 5) ----

    def _refresh_log_ui_state(self):
        has_log = os.path.isfile(LOG_PATH) and get_log_level() != "OFF"
        self.btn_open_log.setEnabled(has_log or os.path.isfile(LOG_PATH))
        self.btn_open_log.setToolTip(f"Archivo de sesión actual: {LOG_PATH}")
        self.btn_open_logs_dir.setToolTip(f"Abrir carpeta de registros: {LOG_DIR}")

    def _on_open_logs_dir(self):
        os.makedirs(LOG_DIR, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(LOG_DIR))

    def _on_open_log(self):
        target = LOG_PATH if os.path.isfile(LOG_PATH) else LOG_DIR
        if not os.path.exists(target):
            os.makedirs(LOG_DIR, exist_ok=True)
            target = LOG_DIR
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def _on_clear_old_logs(self):
        n = clear_old_logs()
        self._refresh_log_ui_state()
        self._main._set_status(f"Limpieza de logs completada ({n} archivo(s) eliminado(s)).")

    def export_config_to(self, path: str) -> None:
        self.apply_settings()
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self._main.app_cfg, fh, ensure_ascii=False, indent=2)

    def import_config_from(self, path: str) -> None:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError("El archivo JSON no contiene un objeto de configuración válido.")
        self._main.import_full_config(data)
        self.load_from_main()

    def _on_export_config(self):
        path, _ = QFileDialog.getSaveFileName(self, "Exportar configuración", "cota3d_config.json", "JSON (*.json)")
        if not path:
            return
        try:
            self.export_config_to(path)
            self._main._set_status(f"Configuración exportada en {os.path.basename(path)}.")
        except Exception as exc:
            QMessageBox.critical(self, "Error al exportar", str(exc))

    def _on_import_config(self):
        path, _ = QFileDialog.getOpenFileName(self, "Importar configuración", "", "JSON (*.json)")
        if not path:
            return
        try:
            self.import_config_from(path)
            self._main._set_status(f"Configuración importada desde {os.path.basename(path)}.")
        except Exception as exc:
            QMessageBox.critical(self, "Error al importar", str(exc))

    def _on_factory_reset_app(self):
        ans = QMessageBox.question(
            self,
            "Restablecer aplicación a fábrica",
            "Se restaurarán todos los ajustes, atajos de teclado y parámetros del plano a valores de fábrica.\n¿Continuar?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        self._main.reset_all_hotkeys()
        self._main.apply_app_settings(dict(APP_SETTINGS_DEFAULTS), new_log_level="INFO", save=True)
        self._main._apply_prefs_dict(copy.deepcopy(FACTORY_PREFS), include_ui_flags=True)
        self._main._rebuild_layout_only(reset_view=False)
        self.load_from_main()


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Ayuda y Acerca de Cota3D")
        self.setWindowFlags(
            self.windowFlags()
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowMaximizeButtonHint
            | Qt.WindowSystemMenuHint
        )
        self.setSizeGripEnabled(True)
        self.resize(700, 640)
        self.setMinimumSize(620, 520)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(10)

        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        # ---- Tab 1: Guía completa (ordenada top-to-bottom igual que la interfaz) ----
        scroll_guide = QScrollArea()
        scroll_guide.setWidgetResizable(True)
        guide_w = QWidget()
        g_lay = QVBoxLayout(guide_w)
        g_lay.setContentsMargins(14, 12, 14, 14)
        g_lay.setSpacing(10)

        def _add_section_header(title_txt: str):
            lbl = QLabel(title_txt)
            lbl.setStyleSheet("font-size: 13.5px; font-weight: 700; color: #3b82f6; margin-top: 6px;")
            g_lay.addWidget(lbl)

        def _add_body(html_txt: str):
            lbl = QLabel(html_txt)
            lbl.setWordWrap(True)
            lbl.setTextFormat(Qt.RichText)
            lbl.setStyleSheet("font-size: 11.5px; line-height: 1.45;")
            g_lay.addWidget(lbl)

        def _add_help_img(fname: str):
            fpath = os.path.join(ASSETS_DIR, fname)
            if not os.path.isfile(fpath):
                return
            pm = QPixmap(fpath)
            if pm.isNull():
                return
            lbl_img = QLabel()
            lbl_img.setAlignment(Qt.AlignCenter)
            lbl_img.setPixmap(pm.scaledToWidth(600, Qt.SmoothTransformation))
            lbl_img.setStyleSheet("border: 1px solid #34383f; border-radius: 6px; padding: 3px; background-color: #14161a;")
            g_lay.addWidget(lbl_img)

        _add_section_header("1. Barra Superior, Carga de Modelos y Barra de Estado")
        _add_body(
            "• <b>Abrir modelo o proyecto (.cota3d):</b> Hacé clic en <b>Abrir</b>, sobre el recuadro punteado central o arrastrá un archivo directo al lienzo. "
            "Soporta CAD vectoriales (<code>.STEP</code>, <code>.STP</code>, <code>.IGES</code>, <code>.IGS</code>, <code>.BREP</code>), "
            "mallas 3D (<code>.STL</code>, <code>.OBJ</code>, <code>.3MF</code>, <code>.GLB</code>, <code>.GLTF</code>, <code>.KN5</code>) y proyectos guardados <code>.cota3d</code>.<br>"
            "• <b>Guardar proyecto por pestaña (Guardar ▾ / Ctrl+S):</b> Guardá toda la pestaña activa (modelo linkeado, cotas manuales, corte A-A, rotación, parámetros y rótulo) en un archivo <code>.cota3d</code> editable. Además cuenta con autoguardado configurable estilo Blender en Ajustes.<br>"
            "• <b>Píldora de archivo e insignia:</b> Muestra el nombre del modelo cargado (clic para cambiar de archivo) y si es <code>CAD</code> o <code>Malla • triángulos</code>.<br>"
            "• <b>Imprimir y Exportar ▾:</b> Imprimí en escala real 1:1 (<b>Ctrl+P</b>) o exportá en <b>PDF Vectorial 1:1</b>, <b>PNG 300 DPI</b>, <b>PNG 150 DPI</b> o <b>SVG</b> (hoja actual).<br>"
            "• <b>Tema (☀ / ☾), Ajustes (⚙) y Ayuda (?):</b> Alterná modo oscuro/claro, abrí <b>Ajustes (Ctrl+,)</b> para configurar idioma, usabilidad, atajos, rendimiento y logs, o consultá esta guía.<br>"
            "• <b>Barra de estado inferior y cancelar (Esc / ✕):</b> Los archivos pesados se cargan y proyectan en segundo plano con barra animada sin tildar la ventana. "
            "Si elegiste mal un archivo o querés detener un proceso largo, presioná <b>Esc</b> o hacé clic en el botón <b>✕</b> junto a la barra de carga."
        )
        _add_help_img("help_interfaz.png")

        _add_section_header("2. Panel Izquierdo de Propiedades (en orden de aparición)")
        _add_body(
            "Podés ocultar o mostrar este panel en cualquier momento con <b>Ctrl+B</b> o la flecha superior:<br>"
            "• <b>Panel Izquierdo de Propiedades (indicadores de fábrica):</b> Cada parámetro cambiado respecto del valor de fábrica se marca en <b>naranja</b> con un botón <b>↺</b> clickeable para restaurarlo, o <b>clic medio</b> en el encabezado de cualquier sección para restaurar esa sección entera (y <b>↺</b> arriba en PROPIEDADES para restaurar todo).<br>"
            "• <b>Piezas / Cuerpos del Modelo:</b> Muestra las dimensiones totales del modelo (<code>X × Y × Z mm</code>) y te deja tildar o destildar sólidos o sub-mallas individuales (<code>Todas</code> / <code>Ninguna</code>).<br>"
            "• <b>Vistas Ortográficas:</b> Elegí la norma de proyección — <b>ISO (IRAM 4501 — 1er Diedro)</b> o <b>ANSI (3er Diedro)</b> — y activá/desactivá las vistas <i>Frente</i>, <i>Planta</i>, <i>Perfil Der.</i>, <i>Perfil Izq.</i>, <i>Inferior</i>, <i>Posterior</i>, <i>Isométrica</i> y <i>Caballera (45° — IRAM 4540)</i>.<br>"
            "• <b>Rotación del Modelo (±90°):</b> Girá la orientación inicial en pasos exactos de -90° / +90° sobre los ejes <b>X</b>, <b>Y</b> o <b>Z</b>, o volvé a <b>Reset 0°</b>.<br>"
            "• <b>Corte / Sección (A-A):</b> Generá un plano de corte automático en vivo (<b>Plano Z Horizontal</b>, <b>Plano X Transversal</b> o <b>Plano Y Longitudinal</b>) "
            "y definí su posición exacta con el deslizador o escribiendo el valor en <b>%</b> o <b>mm</b>.<br>"
            "• <b>Escala, Hoja y Auto-Tiling:</b> Elegí escala (<code>1:1 Real</code>, <code>1:2</code>, <code>1:5</code>, <code>1:10</code>, <code>1:20</code>, <code>2:1</code> o <code>Ajustar a 1 hoja</code>), formato de papel (<code>A4</code>, <code>A3</code>, <code>A2</code>, <code>A1</code>, <code>Carta</code>, <code>Oficio</code>) y orientación (<code>Auto</code>, <code>Vertical</code>, <code>Horizontal</code>). "
            "Con <b>Auto-tiling multi-hoja</b> definís <i>Solape</i>, <i>Separación entre vistas</i> y compensación exacta de impresora (<i>Calib. X %</i> / <i>Calib. Y %</i> / botón <i>Calibrar con regla (50 mm)...</i>).<br>"
            "• <b>Rótulo Técnico (IRAM 4508):</b> Alterná entre formato <i>Compacto (14 mm)</i> o <i>Técnico IRAM / Escuela Técnica (22 mm)</i>, y personalizá institución, autor, proyecto, título, lámina, revisó, material y fecha con <b>selector de calendario</b> (o fecha automática de hoy). Todos los datos se guardan en <code>config.json</code>.<br>"
            "• <b>Grosores Técnicos (IRAM 4502):</b> Usá presets (<i>Estándar IRAM</i>, <i>Fino / Detalle</i>, <i>Grueso / Póster</i>) o ajustá manualmente en mm contorno visible, líneas ocultas, líneas de cota y tamaño del texto de cota.<br>"
            "• <b>Estilo, Grilla y Geometría:</b> Seleccioná tema del plano (<i>Blanco Técnico</i>, <i>Blueprint Clásico</i>, <i>CAD Oscuro</i>), líneas ocultas punteadas, paso de grilla (mm), cotas generales automáticas, <b>Unidad de cotas global</b> (<code>mm</code>, <code>cm</code>, <code>m</code>, <code>in</code>), barra de calibración de 50 mm, eje vertical (<code>Z-up</code> / <code>Y-up</code>), unidades de origen del archivo y <b>Ángulo aristas malla (°)</b> para filtrar facetas curvas en <code>.STL/.OBJ/.KN5</code>."
        )

        _add_section_header("3. Barra del Lienzo, Pestañas, Comparativa y Acotación (IRAM 4513)")
        _add_body(
            "• <b>Pestañas de proyecto (Ctrl+T / ⧉ Duplicar):</b> Trabajá en múltiples planos o variantes dentro de la misma ventana. Duplicar una pestaña comparte el modelo 3D en memoria sin volver a cargarlo ni consumir RAM adicional.<br>"
            "• <b>Comparar:</b> Abre la vista dividida lado a lado alineada entre la pestaña activa (A) y otra pestaña (B) con <b>zoom y paneo sincronizados</b> más una tabla comparativa en tiempo real con diferencias (Δ mm y %) de dimensiones y cotas manuales.<br>"
            "• <b>Lupa 🔍 (Buscar propiedad) y Ajustes (⚙):</b> Hacé clic en la lupa de <i>PROPIEDADES</i> (o presioná <b>Ctrl+F</b>) para saltar al instante a cualquier parámetro con resaltado intermitente, y personalizá tus atajos desde <b>Ajustes (⚙) → Atajos de teclado</b>.<br>"
            "• <b>Navegación y vista:</b> <b>Ajustar vista</b> encuadra el plano completo; <b>Vista: Mosaico / Hoja individual</b> alterna entre ver todas las hojas o recorrer una por una con <b>&lt; Anterior</b> / <b>Siguiente &gt;</b>.<br>"
            "• <b>Mover vistas estilo Sims (Ctrl+Shift+V):</b> Reubicá libremente <i>Isométrica</i>, <i>Caballera</i> o <i>Corte A-A</i> (o todo el <i>Bloque Ortográfico en grupo</i> sin romper la alineación ISO/ANSI). Se ilumina en <b>verde</b> si entra en márgenes sin superponerse, o en <b>rojo</b> si pisa otra vista, cotas o rótulo. Doble clic o clic medio sobre una vista restaura su posición automática.<br>"
            "• <b>Deshacer / Rehacer unificado (Ctrl+Z / Ctrl+Y):</b> Recuperá hasta 50 pasos de parámetros del panel lateral, movimiento de vistas y cotas manuales en una sola historia.<br>"
            "• <b>Info / Coords:</b> Activa el visor flotante con datos del modelo (archivo, formato, piezas activas, triángulos/vértices, BBox, escala) y coordenadas en tiempo real del cursor (<i>Hoja</i>, <i>Global</i> y <i>Relativa</i> desde el último clic).<br>"
            "• <b>Acotar (3 clics):</b> <b>Clic 1 (P1)</b> → <b>Clic 2 (P2)</b> → <b>Clic 3</b> para ubicar la línea de cota afuera. Mantené <b>Ctrl</b> para imán OSNAP (centro, vértice o arista) y <b>Shift</b> para restringir a 0° / 90°. Clic derecho reinicia la cota actual.<br>"
            "• <b>Ø / R (IRAM 4513):</b> Pasá el mouse sobre cualquier círculo o esquina redondeada para resaltarlo; <b>Clic 1</b> fija el arco/agujero y <b>Clic 2</b> ubica el brazo de lectura. <b>Clic derecho</b> antes del 2do clic alterna entre diámetro (<b>Ø</b>) y radio (<b>R</b>).<br>"
            "• <b>Cancelar sin salir con Esc:</b> Mientras medís con <i>Acotar</i> o <i>Ø / R</i>, el <b>1er Esc</b> cancela la cota en curso y el <b>2do Esc</b> sale de la herramienta. Además, el doble clic en el lienzo queda deshabilitado mientras acotás para que no pierdas el zoom ni el foco."
        )
        _add_help_img("help_comparar.png")
        _add_help_img("help_acotar.png")

        _add_section_header("4. Panel Derecho «Cotas Manuales» y Edición Directa")
        _add_body(
            "• <b>Grips interactivos:</b> Arrastrá cualquier <b>punto azul</b> para mover los extremos P1/P2 de una cota lineal o el <b>punto verde</b> para ajustar la altura o el brazo de <i>Ø / R</i>.<br>"
            "• <b>Lista Cotas Manuales:</b> Hacé clic en <b>Cotas (N)</b> para mostrar u ocultar el panel derecho. Podés prender/apagar cotas individuales con su casilla, usar <b>↶ Deshacer (Ctrl+Z)</b> y <b>↷ Rehacer (Ctrl+Y)</b> (hasta 50 pasos), presionar <b>Supr</b> o <b>Borrar</b>, usar <b>Limpiar todas</b>, o hacer doble clic / <b>Editar texto</b> para convertir esa cota puntual a <code>mm / cm / m / in</code> o escribir un texto propio.<br>"
            "• <b>Cotas ancladas a su vista:</b> Cada cota manual queda vinculada a su vista (Frente, Planta, Perfil, etc.) y acompaña su posición y escala automáticamente cuando activás <i>Corte A-A</i> o cambiás el tamaño de hoja."
        )

        _add_section_header("5. Corte A-A, Escala Real 1:1 y Calibración de Impresora")
        _add_body(
            "• <b>Verificación física 1:1:</b> En la esquina superior izquierda de la Hoja A1 aparece una <b>barra roja de 50.0 mm reales</b>. Al imprimir en PDF o papel elegí siempre <i>Tamaño real / Escala 100%</i> (desactivá «Ajustar a la página»).<br>"
            "• <b>Compensación por regla:</b> Si al medir esa barra impresa con regla o calibre te da distinto de 50.0 mm (ej. 49.4 mm), ingresá lo medido en <b>Calibrar con regla (50 mm)...</b> y Cota3D ajustará X/Y automáticamente para futuras impresiones.<br>"
            "• <b>Mosaicos multi-hoja:</b> Cuando un plano supera una hoja, cada lámina incluye código de grilla (<i>A1, B1, A2...</i>), líneas de solape y cruces de registro para alinear y pegar las hojas sin error."
        )
        _add_help_img("help_corte.png")

        g_lay.addStretch(1)
        scroll_guide.setWidget(guide_w)
        self.tabs.addTab(scroll_guide, "Guía completa")

        # ---- Tab 2: Controles y Atajos (resumen rápido + acceso directo a Ajustes) ----
        scroll_keys = QScrollArea()
        scroll_keys.setWidgetResizable(True)
        keys_w = QWidget()
        k_lay = QVBoxLayout(keys_w)
        k_lay.setContentsMargins(16, 14, 16, 14)
        k_lay.setSpacing(10)

        row_hk_cta = QHBoxLayout()
        lbl_hk_ref = QLabel("<b>Atajos activos actualmente:</b> podés personalizar cualquiera desde <b>Ajustes (⚙) → Atajos de teclado</b>.")
        lbl_hk_ref.setWordWrap(True)
        lbl_hk_ref.setStyleSheet("font-size: 11.5px;")
        self.btn_open_hk_settings = QPushButton("⚙ Personalizar atajos en Ajustes...")
        self.btn_open_hk_settings.clicked.connect(lambda: self._open_settings_page(2))
        row_hk_cta.addWidget(lbl_hk_ref, 1)
        row_hk_cta.addWidget(self.btn_open_hk_settings)
        k_lay.addLayout(row_hk_cta)

        self.tbl_shortcuts_ref = QTableWidget(0, 3)
        self.tbl_shortcuts_ref.setHorizontalHeaderLabels(["Categoría", "Acción", "Atajo"])
        self.tbl_shortcuts_ref.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_shortcuts_ref.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_shortcuts_ref.verticalHeader().setVisible(False)
        self.tbl_shortcuts_ref.verticalHeader().setDefaultSectionSize(22)
        self.tbl_shortcuts_ref.setMinimumHeight(230)
        hk_rh = self.tbl_shortcuts_ref.horizontalHeader()
        hk_rh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hk_rh.setSectionResizeMode(1, QHeaderView.Stretch)
        hk_rh.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        cur_map = self._get_hotkeys_map()
        self.tbl_shortcuts_ref.setRowCount(len(HOTKEY_DEFS))
        for r, (aid, cat, label, dseq) in enumerate(HOTKEY_DEFS):
            self.tbl_shortcuts_ref.setItem(r, 0, QTableWidgetItem(cat))
            self.tbl_shortcuts_ref.setItem(r, 1, QTableWidgetItem(label))
            it_s = QTableWidgetItem(cur_map.get(aid, dseq) or "—")
            it_s.setTextAlignment(Qt.AlignCenter)
            self.tbl_shortcuts_ref.setItem(r, 2, it_s)
        k_lay.addWidget(self.tbl_shortcuts_ref, 1)

        lbl_keys = QLabel(
            "<h3>Controles fijos del mouse y modificadores</h3>"
            "<table cellspacing='6' cellpadding='5' width='100%'>"
            "<tr><td><b>Esc</b></td><td>Cancela carga/proyección en curso o medición activa (2do Esc sale de Acotar / Ø-R).</td></tr>"
            "<tr><td><b>Supr (Delete)</b></td><td>Borra la cota seleccionada en la lista <i>Cotas Manuales</i>.</td></tr>"
            "<tr><td><b>Rueda del mouse</b></td><td>Zoom centrado en la posición del cursor (configurable en Ajustes).</td></tr>"
            "<tr><td><b>Clic izquierdo + arrastrar</b></td><td>Desplazar el lienzo (paneo) o mover grips azules/verdes de una cota.</td></tr>"
            "<tr><td><b>Doble clic en el lienzo</b></td><td>Ajustar plano completo en pantalla (desactivado mientras acotás para no perder foco).</td></tr>"
            "<tr><td><b>Mantener Ctrl (en Acotar)</b></td><td>Activa imán OSNAP preciso hacia centros de círculo, vértices y aristas.</td></tr>"
            "<tr><td><b>Mantener Shift (en Acotar)</b></td><td>Restringe el segundo punto estrictamente a horizontal (0°) o vertical (90°).</td></tr>"
            "<tr><td><b>Clic derecho (en Ø / R)</b></td><td>Alterna el prefijo entre diámetro (<b>Ø</b>) y radio (<b>R</b>) antes de fijar el brazo.</td></tr>"
            "<tr><td><b>Clic derecho (en Acotar 3 clics)</b></td><td>Reinicia los clics de la medición lineal actual.</td></tr>"
            "<tr><td><b>Clic medio (rueda) sobre un parámetro</b></td><td>Restaura ese control del panel lateral a su valor de fábrica (o clic en <b>↺</b> junto al parámetro).</td></tr>"
            "<tr><td><b>Doble clic en pestaña del proyecto</b></td><td>Renombrar la pestaña actual (ideal para comparar variantes con <b>Comparar</b>).</td></tr>"
            "<tr><td><b>Rueda sobre panel lateral</b></td><td>Desplaza únicamente la barra lateral (configurable en Ajustes).</td></tr>"
            "<tr><td><b>Doble clic en cota de la lista</b></td><td>Abre el editor para cambiar unidad (<code>mm/cm/m/in</code>) o texto personalizado.</td></tr>"
            "</table>"
        )
        lbl_keys.setWordWrap(True)
        lbl_keys.setTextFormat(Qt.RichText)
        lbl_keys.setStyleSheet("font-size: 11.5px; line-height: 1.45;")
        k_lay.addWidget(lbl_keys)
        scroll_keys.setWidget(keys_w)
        self.tabs.addTab(scroll_keys, "Controles y Atajos")

        # ---- Tab 3: Acerca de (créditos limpios + acceso directo a Diagnóstico) ----
        scroll_about = QScrollArea()
        scroll_about.setWidgetResizable(True)
        about_w = QWidget()
        a_lay = QVBoxLayout(about_w)
        a_lay.setContentsMargins(24, 16, 24, 16)
        a_lay.setSpacing(8)

        if os.path.isfile(LOGO_PNG_PATH):
            lbl_logo = QLabel()
            pm = QPixmap(LOGO_PNG_PATH).scaled(82, 82, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            lbl_logo.setPixmap(pm)
            lbl_logo.setAlignment(Qt.AlignCenter)
            a_lay.addWidget(lbl_logo)

        lbl_title = QLabel(f"Cota3D  v{APP_VERSION}")
        lbl_title.setAlignment(Qt.AlignCenter)
        lbl_title.setStyleSheet("font-size: 19px; font-weight: 700;")
        a_lay.addWidget(lbl_title)

        lbl_sub = QLabel("De tu modelo 3D a un plano técnico real 1:1 listo para imprimir o enmarcar.")
        lbl_sub.setAlignment(Qt.AlignCenter)
        lbl_sub.setWordWrap(True)
        lbl_sub.setStyleSheet("font-size: 12px; color: #8b929e;")
        a_lay.addWidget(lbl_sub)

        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setStyleSheet("color: #34383f;")
        a_lay.addWidget(sep)

        lbl_quick = QLabel(
            "<b>Guía rápida de uso</b><br>"
            "• <b>Abrir modelo:</b> Arrastrá un .STEP, .STL, .OBJ, .3MF, .GLB o .KN5 al lienzo, o hacé clic en el recuadro punteado / botón <b>Abrir</b> (<b>Esc</b> o <b>✕</b> cancela la carga).<br>"
            "• <b>Acotar lineal (3 clics):</b> Clic 1 (P1) → Clic 2 (P2) → Clic 3 (ubicar cota afuera). Mantené <b>Ctrl</b> para imán (centro/vértice/arista), <b>Shift</b> para 0°/90° y <b>Esc</b> para cancelar.<br>"
            "• <b>Acotar Ø / R (IRAM 4513):</b> Clic 1 sobre un círculo o arco → Clic 2 para ubicar el brazo (Clic derecho alterna Ø ↔ R; <b>Esc</b> cancela).<br>"
            "• <b>Mover y deshacer cotas:</b> Arrastrá los puntos azules/verdes de cualquier cota. <b>Ctrl+Z</b> deshace, <b>Ctrl+Y</b> rehace y <b>Supr</b> borra.<br>"
            "• <b>Atajos:</b> <b>Ctrl+P</b> Imprimir 1:1 · <b>Ctrl+,</b> Ajustes · <b>Ctrl+B</b> Panel lateral · Doble clic en el lienzo = Ajustar vista."
        )
        lbl_quick.setWordWrap(True)
        lbl_quick.setTextFormat(Qt.RichText)
        lbl_quick.setStyleSheet("font-size: 11.5px; line-height: 1.4;")
        a_lay.addWidget(lbl_quick)

        sep_f = QFrame()
        sep_f.setFrameShape(QFrame.HLine)
        sep_f.setStyleSheet("color: #34383f;")
        a_lay.addWidget(sep_f)

        lbl_feat = QLabel(
            "• Proyecciones ortográficas alineadas (ISO IRAM 4501 / ANSI)\n"
            "• Escala exacta 1:1, Auto-tiling multi-hoja y calibración de impresora 50 mm\n"
            "• Cortes / Secciones (A-A), rótulo IRAM 4508 con calendario y exportación PDF / SVG / PNG"
        )
        lbl_feat.setWordWrap(True)
        lbl_feat.setStyleSheet("font-size: 11px; color: #8b929e; line-height: 1.35;")
        a_lay.addWidget(lbl_feat)

        sep2 = QFrame()
        sep2.setFrameShape(QFrame.HLine)
        sep2.setStyleSheet("color: #34383f;")
        a_lay.addWidget(sep2)

        lbl_repo = QLabel(
            '<a href="https://github.com/MBMR3DWorks/Cota3D" style="color: #3b82f6; text-decoration: none;">'
            "github.com/MBMR3DWorks/Cota3D</a>"
        )
        lbl_repo.setAlignment(Qt.AlignCenter)
        lbl_repo.setOpenExternalLinks(True)
        lbl_repo.setStyleSheet("font-size: 11.5px; padding: 2px;")
        a_lay.addWidget(lbl_repo)

        lbl_cred = QLabel(
            "<b>Créditos</b><br>"
            "Idea original, diseño de producto, pruebas y dirección técnica: "
            "<b>MBMR 3D Works (Rodrigo Gelso)</b><br>"
            "Arquitectura, desarrollo e ingeniería de software: <b>Gemini (Antigravity)</b><br>"
            "<span style='color: #8c96a6; font-size: 10.5px;'>"
            "Motor 3D/HLR multipieza (CAD + mallas), acotación interactiva OSNAP, "
            "exportación vectorial 1:1 (PDF/SVG/PNG/impresión), interfaz multiplataforma "
            "y compilación automatizada para Windows, Linux y macOS.</span>"
        )
        lbl_cred.setAlignment(Qt.AlignCenter)
        lbl_cred.setWordWrap(True)
        lbl_cred.setStyleSheet("font-size: 11.5px; padding-top: 2px;")
        a_lay.addWidget(lbl_cred)

        row_diag = QHBoxLayout()
        row_diag.addStretch(1)
        self.btn_open_diag = QPushButton("⚙ Diagnóstico, Logs y Respaldo en Ajustes...")
        self.btn_open_diag.clicked.connect(lambda: self._open_settings_page(5))
        row_diag.addWidget(self.btn_open_diag)
        row_diag.addStretch(1)
        a_lay.addLayout(row_diag)

        scroll_about.setWidget(about_w)
        self.tabs.addTab(scroll_about, "Acerca de")

        btn_ok = QPushButton("Cerrar")
        btn_ok.setObjectName("primaryBtn")
        btn_ok.setFixedWidth(110)
        btn_ok.clicked.connect(self.accept)
        row_btn = QHBoxLayout()
        row_btn.addStretch(1)
        row_btn.addWidget(btn_ok)
        row_btn.addStretch(1)
        lay.addLayout(row_btn)

    def _get_hotkeys_map(self) -> Dict[str, str]:
        p = self.parent()
        if p is not None and hasattr(p, "_hotkeys"):
            return dict(p._hotkeys)
        cfg = load_app_config()
        raw = cfg.get("hotkeys", {}) if isinstance(cfg.get("hotkeys"), dict) else {}
        return {aid: str(raw.get(aid, dseq)) for aid, _c, _l, dseq in HOTKEY_DEFS}

    def _open_settings_page(self, page_idx: int):
        p = self.parent()
        self.accept()
        if p is not None and hasattr(p, "_on_settings"):
            p._on_settings(page_idx)


# ---------------------------------------------------------------------------
# Animated Shimmer / Striped Progress Bar + Background Worker Threads
# ---------------------------------------------------------------------------

class AnimatedProgressBar(QWidget):
    """Smooth continuously animated progress bar (shimmer at any %, striped fill + gliding pulse)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(170, 16)
        self._min: int = 0
        self._max: int = 100
        self._val: int = 0
        self._display_frac: float = 0.0
        self._phase: float = 0.0
        self._text_visible: bool = True
        self._light_ui: bool = False

        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._on_tick)

    def showEvent(self, event):
        if not self._timer.isActive():
            self._timer.start()
        super().showEvent(event)

    def hideEvent(self, event):
        if self._timer.isActive():
            self._timer.stop()
        super().hideEvent(event)

    def set_light_ui(self, light: bool):
        self._light_ui = light
        self.update()

    def setTextVisible(self, visible: bool):
        self._text_visible = visible
        self.update()

    def maximum(self) -> int:
        return self._max

    def setRange(self, mn: int, mx: int):
        self._min = mn
        self._max = mx
        if mn == 0 and mx == 0:
            self._display_frac = 0.0
        self.update()

    def setValue(self, val: int):
        self._val = max(self._min, min(self._max, val)) if self._max > self._min else val
        if self._val <= self._min:
            self._display_frac = 0.0
        self.update()

    def _on_tick(self):
        self._phase = (self._phase + 0.032) % 1.0
        if self._max > self._min:
            target = (self._val - self._min) / max(1, self._max - self._min)
            if abs(target - self._display_frac) < 0.005:
                self._display_frac = target
            else:
                self._display_frac += (target - self._display_frac) * 0.25
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)

        clip = QPainterPath()
        clip.addRoundedRect(rect, 4.0, 4.0)
        p.setClipPath(clip)

        track_bg = QColor("#e2e8f0") if self._light_ui else QColor("#181a1c")
        track_bd = QColor("#cbd5e1") if self._light_ui else QColor("#2c313b")
        p.fillRect(rect, track_bg)

        is_indet = (self._min == 0 and self._max == 0)
        if is_indet:
            # Continuous gliding luminous pulse
            bw = w * 0.45
            x0 = self._phase * (w + bw) - bw
            grad = QLinearGradient(x0, 0.0, x0 + bw, 0.0)
            grad.setColorAt(0.0, QColor(47, 111, 235, 0))
            grad.setColorAt(0.35, QColor(47, 111, 235, 220))
            grad.setColorAt(0.65, QColor(96, 165, 250, 245))
            grad.setColorAt(1.0, QColor(47, 111, 235, 0))
            p.fillRect(QRectF(x0, 0.0, bw, h), grad)
            if self._text_visible:
                p.setPen(QColor("#0f172a") if self._light_ui else QColor("#e5e7eb"))
                p.setFont(QFont("Segoe UI", 8, QFont.DemiBold))
                p.drawText(rect, Qt.AlignCenter, "Cargando...")
        else:
            # 1) Subtle track shimmer wave so even at 0% the UI clearly pulses alive
            sw = w * 0.48
            sx = self._phase * (w + sw) - sw
            sgrad = QLinearGradient(sx, 0.0, sx + sw, 0.0)
            s_alpha = 55 if self._light_ui else 45
            sgrad.setColorAt(0.0, QColor(59, 130, 246, 0))
            sgrad.setColorAt(0.5, QColor(96, 165, 250, s_alpha))
            sgrad.setColorAt(1.0, QColor(59, 130, 246, 0))
            p.fillRect(rect, sgrad)

            # 2) Filled progress bar with animated diagonal stripes + moving highlight sheen
            fw = w * max(0.0, min(1.0, self._display_frac))
            if fw > 1.0:
                f_rect = QRectF(0.0, 0.0, fw, h)
                fgrad = QLinearGradient(0.0, 0.0, fw, 0.0)
                fgrad.setColorAt(0.0, QColor("#2563eb"))
                fgrad.setColorAt(1.0, QColor("#3b82f6"))
                p.fillRect(f_rect, fgrad)

                p.save()
                p.setClipRect(f_rect)
                step = 14.0
                off = self._phase * step
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 42))
                x = -h - step + off
                while x < fw + h:
                    poly = QPainterPath()
                    poly.moveTo(x, h)
                    poly.lineTo(x + 6.0, h)
                    poly.lineTo(x + 6.0 + h * 0.65, 0.0)
                    poly.lineTo(x + h * 0.65, 0.0)
                    poly.closeSubpath()
                    p.drawPath(poly)
                    x += step

                sheen_x = self._phase * (fw + 48.0) - 48.0
                sh_grad = QLinearGradient(sheen_x, 0.0, sheen_x + 48.0, 0.0)
                sh_grad.setColorAt(0.0, QColor(255, 255, 255, 0))
                sh_grad.setColorAt(0.5, QColor(255, 255, 255, 80))
                sh_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
                p.fillRect(f_rect, sh_grad)
                p.restore()

            if self._text_visible:
                pct = int(round((self._val - self._min) * 100.0 / max(1, self._max - self._min)))
                txt_col = QColor("#ffffff") if (fw > w * 0.54 or not self._light_ui) else QColor("#0f172a")
                p.setPen(txt_col)
                p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                p.drawText(rect, Qt.AlignCenter, f"{pct}%")

        p.setClipping(False)
        p.setPen(QPen(track_bd, 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(rect, 4.0, 4.0)
        p.end()


class LoadWorker(QThread):
    loaded = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, req_id: int, filepath: str):
        super().__init__()
        self.req_id = req_id
        self.filepath = filepath
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self):
        try:
            model = load_model(self.filepath, cancel_check=self.is_cancelled)
            if not self._cancelled:
                self.loaded.emit(self.req_id, model)
        except ProjectionCancelled:
            return
        except Exception as e:
            if not self._cancelled:
                self.failed.emit(self.req_id, f"{e}\n\n{traceback.format_exc()}")


class ProjectWorker(QThread):
    progress = Signal(int, int, int, str)
    projected = Signal(int, dict, tuple)
    failed = Signal(int, str)

    def __init__(
        self,
        req_id: int,
        model: LoadedModel,
        views_to_compute: List[str],
        up_axis: str,
        unit_scale: float,
        rot_deg: Tuple[int, int, int],
        crease_angle: float,
        include_hidden: bool,
    ):
        super().__init__()
        self.req_id = req_id
        self.model = model
        self.views_to_compute = views_to_compute
        self.up_axis = up_axis
        self.unit_scale = unit_scale
        self.rot_deg = rot_deg
        self.crease_angle = crease_angle
        self.include_hidden = include_hidden
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self):
        try:
            self.progress.emit(self.req_id, 5, 100, "Calculando dimensiones...")
            bmin, bmax = self.model.get_bounds(self.up_axis, self.unit_scale, self.rot_deg)
            dims = (float(bmax[0] - bmin[0]), float(bmax[1] - bmin[1]), float(bmax[2] - bmin[2]))
            if self._cancelled:
                return

            def _on_proj_cb(cur: int, tot: int, lbl: str):
                pct = 10 + int(70.0 * cur / max(tot, 1))
                self.progress.emit(self.req_id, pct, 100, f"Proyectando vista ({max(1, cur)}/{tot}): {lbl}...")

            res = project_model(
                self.model,
                self.views_to_compute,
                up_axis=self.up_axis,
                unit_scale=self.unit_scale,
                rot_deg=self.rot_deg,
                crease_angle_deg=self.crease_angle,
                include_hidden=self.include_hidden,
                cancel_check=self.is_cancelled,
                progress_cb=_on_proj_cb,
            )
            if self._cancelled:
                return

            # Prebuild heavy QPainterPaths inside background worker so Qt UI thread never freezes!
            n_res = max(1, len(res))
            for idx, (vn, pv) in enumerate(res.items()):
                if self._cancelled:
                    return
                pct = 80 + int(18.0 * idx / n_res)
                self.progress.emit(self.req_id, pct, 100, f"Preparando trazos vectoriales ({idx + 1}/{n_res})...")
                prebuild_view_paths(pv, cancel_check=self.is_cancelled)

            if not self._cancelled:
                self.progress.emit(self.req_id, 99, 100, "Renderizando lámina...")
                self.projected.emit(self.req_id, res, dims)
        except ProjectionCancelled:
            return
        except Exception as e:
            if not self._cancelled:
                self.failed.emit(self.req_id, f"{e}\n\n{traceback.format_exc()}")


# ---------------------------------------------------------------------------
# 60+ FPS Cached-Pixmap Blueprint Preview Canvas + Floating Metadata/Coords HUD
# ---------------------------------------------------------------------------

def _find_view_for_point(layout_data: Optional[BlueprintLayout], gx: float, gy: float) -> str:
    """Return the placed view name containing (gx, gy), or the closest view rect."""
    if not layout_data or not layout_data.placed_views:
        return ""
    for pv in layout_data.placed_views:
        if (pv.x - 2.0) <= gx <= (pv.x + pv.w + 2.0) and (pv.y - 2.0) <= gy <= (pv.y + pv.h + 2.0):
            return pv.view.name
    best_name = ""
    best_d2 = 1e18
    for pv in layout_data.placed_views:
        cx = max(pv.x, min(gx, pv.x + pv.w))
        cy = max(pv.y, min(gy, pv.y + pv.h))
        d2 = (gx - cx) ** 2 + (gy - cy) ** 2
        if d2 < best_d2:
            best_d2 = d2
            best_name = pv.view.name
    return best_name


class BlueprintCanvas(QWidget):
    measurement_added = Signal(object)   # Emits CustomDimension when 3rd click completes
    measurement_drag_started = Signal()  # Emits right before an existing handle drag begins
    measurements_changed = Signal()      # Emits when an existing dimension handle was dragged
    open_file_requested = Signal()       # Emits when user clicks empty drop-zone box
    viewport_changed = Signal(float, float, float)  # zoom, pan_x, pan_y
    views_offsets_committed = Signal(object)           # Dict[unit_key, Tuple[total_dx, total_dy]]
    view_offsets_reset_requested = Signal(object)      # List[unit_key] (empty list = reset all)
    move_rejected = Signal(str)                        # reason when dropped in red zone

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 400)
        self.setMouseTracking(True)

        self.read_only: bool = False
        self._suppress_vp_signal: bool = False
        self._in_paint: bool = False

        self.layout_data: Optional[BlueprintLayout] = None
        self.config: BlueprintConfig = BlueprintConfig()
        self.model_name: str = ""
        self.model_meta_lines: List[str] = []
        self.mosaic_mode: bool = True
        self.current_page: int = 0
        self.light_ui: bool = False
        self.show_hud: bool = False
        self.measure_mode: bool = False
        self.radial_mode: bool = False
        self.move_views_mode: bool = False

        # Sims-style interactive view repositioning + multi-select + auto-reflow state
        self._hover_move_key: str = ""
        self._selected_move_keys: List[str] = []
        self._drag_move_keys: List[str] = []
        self._drag_move_start_canvas: Optional[Tuple[float, float]] = None
        self._drag_move_delta: Tuple[float, float] = (0.0, 0.0)
        self._drag_move_valid: bool = True
        self._drag_move_reason: str = ""
        self._drag_move_solution: Dict[str, Tuple[float, float]] = {}
        self._marquee_start: Optional[QPointF] = None
        self._marquee_cur: Optional[QPointF] = None

        # Configurable canvas UX & performance settings
        self.zoom_sensitivity: float = 1.15
        self.invert_zoom: bool = False
        self.pan_button: str = "left_or_middle"
        self.osnap_radius_px: int = 14
        self.osnap_always_on: bool = False
        self.preview_quality: str = "high"
        self.tile_cache_limit: int = 48
        self.fast_pan_aa: bool = False
        self.ui_language: str = "es"

        self._tile_pixmaps: Dict[int, QPixmap] = {}

        self.zoom: float = 1.0
        self.pan_x: float = 0.0
        self.pan_y: float = 0.0
        self._dragging: bool = False
        self._last_pos: QPointF = QPointF()
        self._need_fit: bool = True

        # Interactive 3-click CAD dimension + OSNAP state:
        #   step 0: waiting P1
        #   step 1: P1 set, waiting P2
        #   step 2: P1 & P2 set, moving mouse outward to place extension-line offset (click 3 confirms!)
        self._meas_p1_canvas: Optional[Tuple[float, float]] = None
        self._meas_p1_screen: Optional[QPointF] = None
        self._meas_p2_canvas: Optional[Tuple[float, float]] = None
        self._meas_p2_screen: Optional[QPointF] = None
        self._meas_offset_mm: float = 0.0
        self._meas_cur_canvas: Optional[Tuple[float, float]] = None
        self._meas_cur_screen: Optional[QPointF] = None
        # Drag-editing existing custom dimension grips: (dim_idx, handle_kind: "p1"|"p2"|"off")
        self._drag_dim_handle: Optional[Tuple[int, str]] = None
        self._drag_dim_moved: bool = False
        self._hover_dim_handle: Optional[Tuple[int, str]] = None
        self._snap_pts: Optional[np.ndarray] = None       # (N, 2) edge/vertex snap points in canvas mm
        self._snap_segs: Optional[np.ndarray] = None      # (K, 4) [x1, y1, x2, y2] edge segments in canvas mm
        self._snap_centers: Optional[np.ndarray] = None   # (M, 2) circle/hole center snap points in canvas mm
        self._snap_circles: Optional[np.ndarray] = None   # (C, 7) [cx, cy, r_canvas, is_full, is_hidden, a_start, a_sweep]
        self._hover_circle: Optional[Tuple[float, float, float, bool]] = None
        self._hover_arc: Optional[Tuple[float, float]] = None
        self._radial_active: Optional[Tuple[float, float, float, str]] = None  # (cx, cy, r_canvas, "diameter"|"radius")
        self._radial_cur_canvas: Optional[Tuple[float, float]] = None
        self._active_snap_screen: Optional[QPointF] = None
        self._active_snap_kind: str = ""                  # "center", "vertex", or "edge"
        self._snap_dirty: bool = False
        self._drop_hover: bool = False

        self._hover_sheet_info: str = "Hoja: —"
        self._hover_global_info: str = "Global: —"
        self._hover_rel_info: str = "Relativa: —"

    def _reset_measure_clicks(self):
        self._meas_p1_canvas = None
        self._meas_p1_screen = None
        self._meas_p2_canvas = None
        self._meas_p2_screen = None
        self._meas_offset_mm = 0.0
        self._meas_cur_canvas = None
        self._meas_cur_screen = None

    def cancel_active_measurement(self) -> bool:
        """Cancel an in-progress linear or Ø/R measurement without exiting the tool. Returns True if cancelled."""
        had_active = (self._meas_p1_canvas is not None) or (self._radial_active is not None)
        if not had_active:
            return False
        self._reset_measure_clicks()
        self._radial_active = None
        self._radial_cur_canvas = None
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.update()
        return True

    def set_measure_mode(self, enabled: bool):
        self.measure_mode = enabled
        if enabled:
            self.radial_mode = False
            self.move_views_mode = False
            self._selected_move_keys = []
            self._drag_move_keys = []
            self._drag_move_solution = {}
            self._marquee_start = None
            self._marquee_cur = None
            self._hover_move_key = ""
            self._radial_active = None
            self._hover_circle = None
            self._hover_arc = None
            self._ensure_snap_cache()
        self._reset_measure_clicks()
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if (self.measure_mode or self.radial_mode) else Qt.ArrowCursor)
        self.update()

    def set_radial_mode(self, enabled: bool):
        self.radial_mode = enabled
        if enabled:
            self.measure_mode = False
            self.move_views_mode = False
            self._selected_move_keys = []
            self._drag_move_keys = []
            self._drag_move_solution = {}
            self._marquee_start = None
            self._marquee_cur = None
            self._hover_move_key = ""
            self._reset_measure_clicks()
            self._ensure_snap_cache()
        self._radial_active = None
        self._hover_circle = None
        self._hover_arc = None
        self._radial_cur_canvas = None
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if (self.measure_mode or self.radial_mode) else Qt.ArrowCursor)
        self.update()

    def set_move_views_mode(self, enabled: bool):
        self.move_views_mode = enabled
        if enabled:
            self.measure_mode = False
            self.radial_mode = False
            self._reset_measure_clicks()
            self._radial_active = None
            self._hover_circle = None
            self._hover_arc = None
            self._active_snap_screen = None
            self._active_snap_kind = ""
        self._selected_move_keys = []
        self._drag_move_keys = []
        self._drag_move_start_canvas = None
        self._drag_move_delta = (0.0, 0.0)
        self._drag_move_solution = {}
        self._marquee_start = None
        self._marquee_cur = None
        self._hover_move_key = ""
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def cancel_active_move_drag(self) -> bool:
        if self._drag_move_keys or self._marquee_start is not None:
            self._drag_move_keys = []
            self._drag_move_start_canvas = None
            self._drag_move_delta = (0.0, 0.0)
            self._drag_move_solution = {}
            self._marquee_start = None
            self._marquee_cur = None
            self.setCursor(Qt.OpenHandCursor if self._hover_move_key else Qt.ArrowCursor)
            self.update()
            return True
        if self._selected_move_keys:
            self._selected_move_keys = []
            self.update()
            return True
        return False

    def _hit_test_view_key(self, cx: float, cy: float) -> str:
        """Return secondary view name or '__ortho__' if cursor is over a placed view."""
        if not self.layout_data or not self.layout_data.placed_views:
            return ""
        # Check secondary movable views first so they take precedence near edges
        for pv in self.layout_data.placed_views:
            if pv.view.name in SECONDARY_VIEWS:
                if pv.x - 4.0 <= cx <= pv.x + pv.w + 4.0 and pv.y - 6.0 <= cy <= pv.y + pv.h + 4.0:
                    return pv.view.name
        for pv in self.layout_data.placed_views:
            if pv.view.name in ORTHO_VIEWS:
                if pv.x - 4.0 <= cx <= pv.x + pv.w + 4.0 and pv.y - 6.0 <= cy <= pv.y + pv.h + 4.0:
                    return "__ortho__"
        return ""

    def _ensure_snap_cache(self):
        if self._snap_dirty:
            self._build_snap_cache()
            self._snap_dirty = False

    def _build_snap_cache(self):
        """Extract lightweight 2D vertex, edge-segment, hole-center & circle/arc snap arrays in virtual poster mm."""
        self._snap_pts = None
        self._snap_segs = None
        self._snap_centers = None
        self._snap_circles = None
        if not self.layout_data:
            return
        pts_list = []
        segs_list = []
        centers_list = []
        circ_ded: Dict[Tuple[int, int, int], Tuple[float, float, float, bool, bool, float, float]] = {}
        show_hid = bool(getattr(self.config, "show_hidden", True))

        for pv in self.layout_data.placed_views:
            v = pv.view
            s = pv.scale
            vis = v.visible_lines
            step = max(1, len(vis) // 15000) if len(vis) > 15000 else 1
            is_proj_3d = v.name in ("iso", "cavalier")

            det_circles = getattr(v, "detected_circles", None) or []
            if not is_proj_3d and det_circles:
                for (cx_m, cy_m, r_m, is_full, is_hid, a_start_m, a_sweep_m) in det_circles:
                    if is_hid and not show_hid:
                        continue
                    r_c = r_m * s
                    if r_c < 0.12 or r_c > 1500.0:
                        continue
                    ccx = pv.x + (cx_m - v.xmin) * s
                    ccy = pv.y + (v.ymax - cy_m) * s
                    if is_full:
                        a_start_c, a_sweep_c = 0.0, 2.0 * math.pi
                        if not is_hid:
                            centers_list.append([ccx, ccy])
                    else:
                        a_start_c, a_sweep_c = -(a_start_m + a_sweep_m), a_sweep_m
                    dk = (int(round(ccx * 10.0)), int(round(ccy * 10.0)), int(round(r_c * 10.0)))
                    prev = circ_ded.get(dk)
                    cand = (ccx, ccy, r_c, bool(is_full), bool(is_hid), a_start_c, a_sweep_c)
                    if prev is None or (not cand[4], cand[3], cand[6]) > (not prev[4], prev[3], prev[6]):
                        circ_ded[dk] = cand

            for poly in vis[::step]:
                if len(poly) < 2:
                    continue
                cx = pv.x + (poly[:, 0] - v.xmin) * s
                cy = pv.y + (v.ymax - poly[:, 1]) * s
                pts_list.append(np.array([[cx[0], cy[0]], [cx[-1], cy[-1]]], dtype=np.float64))
                # Store line segments for edge-snapping
                seg_arr = np.column_stack([cx[:-1], cy[:-1], cx[1:], cy[1:]])
                segs_list.append(seg_arr)
                if not is_proj_3d and not det_circles and len(poly) >= 4:
                    d_close_m = math.hypot(float(poly[0, 0] - poly[-1, 0]), float(poly[0, 1] - poly[-1, 1]))
                    fit = fit_and_validate_circle(poly, is_closed=(d_close_m < 0.05))
                    if fit is not None:
                        cx_m, cy_m, r_m, is_full, a_start_m, a_sweep_m = fit
                        r_c = r_m * s
                        if 0.12 <= r_c <= 1500.0:
                            ccx = pv.x + (cx_m - v.xmin) * s
                            ccy = pv.y + (v.ymax - cy_m) * s
                            if is_full:
                                a_start_c, a_sweep_c = 0.0, 2.0 * math.pi
                                centers_list.append([ccx, ccy])
                            else:
                                a_start_c, a_sweep_c = -(a_start_m + a_sweep_m), a_sweep_m
                            dk = (int(round(ccx * 10.0)), int(round(ccy * 10.0)), int(round(r_c * 10.0)))
                            prev = circ_ded.get(dk)
                            cand = (ccx, ccy, r_c, bool(is_full), False, a_start_c, a_sweep_c)
                            if prev is None or (cand[3], cand[6]) > (prev[3], prev[6]):
                                circ_ded[dk] = cand
                    else:
                        d_close = math.hypot(cx[0] - cx[-1], cy[0] - cy[-1])
                        w_b = float(cx.max() - cx.min())
                        h_b = float(cy.max() - cy.min())
                        if len(poly) >= 6 and d_close < 0.5 and w_b > 0.6 and h_b > 0.6 and 0.80 <= (w_b / h_b) <= 1.25:
                            centers_list.append([0.5 * (cx.min() + cx.max()), 0.5 * (cy.min() + cy.max())])

        if pts_list:
            all_p = np.vstack(pts_list)
            q = np.round(all_p * 20.0).astype(np.int64)
            _, uniq_idx = np.unique(q[:, 0] * 1000000 + q[:, 1], return_index=True)
            all_p = all_p[uniq_idx]
            if len(all_p) > 35000:
                step = len(all_p) // 35000 + 1
                all_p = all_p[::step]
            self._snap_pts = all_p

        if segs_list:
            all_s = np.vstack(segs_list)
            if len(all_s) > 40000:
                step = len(all_s) // 40000 + 1
                all_s = all_s[::step]
            self._snap_segs = all_s

        if centers_list:
            c_arr = np.array(centers_list, dtype=np.float64)
            qc = np.round(c_arr * 20.0).astype(np.int64)
            _, uidx = np.unique(qc[:, 0] * 1000000 + qc[:, 1], return_index=True)
            self._snap_centers = c_arr[uidx]

        if circ_ded:
            self._snap_circles = np.array(
                [
                    [cx, cy, rc, 1.0 if full else 0.0, 1.0 if hid else 0.0, ast, asw]
                    for (cx, cy, rc, full, hid, ast, asw) in circ_ded.values()
                ],
                dtype=np.float64,
            )

    def _hit_test_circle(self, gx: float, gy: float) -> Optional[Tuple[float, float, float, bool]]:
        """Find nearest detected circle/arc rim (or center) within pointer tolerance."""
        self._ensure_snap_cache()
        if self._snap_circles is None or len(self._snap_circles) == 0:
            self._hover_arc = None
            return None
        tol_mm = max(0.6, float(self.osnap_radius_px) / max(self.zoom, 0.2))
        cxs = self._snap_circles[:, 0]
        cys = self._snap_circles[:, 1]
        rs = self._snap_circles[:, 2]
        fulls = self._snap_circles[:, 3] > 0.5
        hids = self._snap_circles[:, 4]
        asts = self._snap_circles[:, 5]
        asws = self._snap_circles[:, 6]

        d_center = np.hypot(cxs - gx, cys - gy)
        d_rim = np.abs(d_center - rs)

        # For full circles, allow hovering rim or center; for partial arcs, restrict to the actual arc span + endpoints
        full_score = np.minimum(d_rim, d_center * 1.15)
        ang = np.arctan2(gy - cys, gx - cxs)
        rel = (ang - asts) % (2.0 * math.pi)
        on_arc = (rel <= asws + 0.25) | (rel >= 2.0 * math.pi - 0.25)
        p1x = cxs + rs * np.cos(asts)
        p1y = cys + rs * np.sin(asts)
        p2x = cxs + rs * np.cos(asts + asws)
        p2y = cys + rs * np.sin(asts + asws)
        d_end = np.minimum(np.hypot(gx - p1x, gy - p1y), np.hypot(gx - p2x, gy - p2y))
        arc_score = np.where(on_arc, d_rim, d_end)

        score = np.where(fulls, full_score, arc_score) + 0.35 * hids + 0.0005 * rs
        idx = int(np.argmin(score))
        if score[idx] <= tol_mm:
            row = self._snap_circles[idx]
            self._hover_arc = (float(row[5]), float(row[6]))
            return float(row[0]), float(row[1]), float(row[2]), bool(row[3] > 0.5)
        self._hover_arc = None
        return None

    def _canvas_mm_to_screen(self, gx: float, gy: float) -> Optional[QPointF]:
        """Map virtual poster canvas mm back to screen pixel coords (for snap reticle & preview)."""
        if not self.layout_data or not self.layout_data.tiles:
            return None
        lay = self.layout_data
        pw, ph = lay.paper_w, lay.paper_h
        gap = 12.0
        if self.mosaic_mode:
            for tile in lay.tiles:
                lx = gx - tile.origin_x + lay.draw_x
                ly = gy - tile.origin_y + lay.draw_y
                if 0.0 <= lx <= pw and 0.0 <= ly <= ph:
                    sx = tile.col * (pw + gap) + lx
                    sy = tile.row * (ph + gap) + ly
                    return QPointF(self.pan_x + sx * self.zoom, self.pan_y + sy * self.zoom)
        else:
            tile = lay.tiles[self.current_page]
            lx = gx - tile.origin_x + lay.draw_x
            ly = gy - tile.origin_y + lay.draw_y
            return QPointF(self.pan_x + lx * self.zoom, self.pan_y + ly * self.zoom)
        return None

    def apply_canvas_settings(self, settings: Dict[str, Any]):
        """Apply live viewport, OSNAP, performance and language settings to this canvas."""
        old_q = self.preview_quality
        old_lim = self.tile_cache_limit
        self.zoom_sensitivity = max(1.05, min(1.40, float(settings.get("zoom_sensitivity", 1.15))))
        self.invert_zoom = bool(settings.get("invert_zoom", False))
        self.pan_button = str(settings.get("pan_button", "left_or_middle"))
        self.osnap_radius_px = max(6, min(30, int(settings.get("osnap_radius_px", 14))))
        self.osnap_always_on = bool(settings.get("osnap_always_on", False))
        self.preview_quality = str(settings.get("preview_quality", "high"))
        self.tile_cache_limit = max(16, min(160, int(settings.get("tile_cache_limit", 48))))
        self.fast_pan_aa = bool(settings.get("fast_pan_aa", False))
        self.ui_language = str(settings.get("language", "es"))
        if self.preview_quality != old_q:
            self._tile_pixmaps.clear()
        elif self.tile_cache_limit < old_lim:
            while len(self._tile_pixmaps) > self.tile_cache_limit:
                self._tile_pixmaps.pop(next(iter(self._tile_pixmaps)))
        self.update()

    def _apply_osnap(
        self,
        gx: float,
        gy: float,
        shift_held: bool = False,
        ctrl_held: bool = False,
    ) -> Tuple[float, float, str]:
        """Hold Ctrl to snap to nearest hole center or vertex/edge; hold Shift for 0°/90° lock."""
        if shift_held and self._meas_p1_canvas is not None:
            x1, y1 = self._meas_p1_canvas
            if abs(gx - x1) >= abs(gy - y1):
                gy = y1
            else:
                gx = x1

        snap_active = (not ctrl_held) if self.osnap_always_on else ctrl_held
        if not snap_active:
            return gx, gy, ""

        self._ensure_snap_cache()
        tol_mm = max(1.2, float(self.osnap_radius_px) / max(self.zoom, 0.2))
        tol2 = tol_mm * tol_mm

        if self._snap_centers is not None and len(self._snap_centers) > 0:
            d2 = (self._snap_centers[:, 0] - gx) ** 2 + (self._snap_centers[:, 1] - gy) ** 2
            idx = int(np.argmin(d2))
            if d2[idx] <= tol2:
                return float(self._snap_centers[idx, 0]), float(self._snap_centers[idx, 1]), "center"

        if self._snap_pts is not None and len(self._snap_pts) > 0:
            d2 = (self._snap_pts[:, 0] - gx) ** 2 + (self._snap_pts[:, 1] - gy) ** 2
            idx = int(np.argmin(d2))
            if d2[idx] <= tol2:
                return float(self._snap_pts[idx, 0]), float(self._snap_pts[idx, 1]), "vertex"

        # Nearest point along any edge segment
        if self._snap_segs is not None and len(self._snap_segs) > 0:
            x1 = self._snap_segs[:, 0]
            y1 = self._snap_segs[:, 1]
            dx = self._snap_segs[:, 2] - x1
            dy = self._snap_segs[:, 3] - y1
            l2 = dx * dx + dy * dy
            t = np.where(l2 > 1e-12, ((gx - x1) * dx + (gy - y1) * dy) / np.maximum(l2, 1e-12), 0.0)
            t = np.clip(t, 0.0, 1.0)
            px = x1 + t * dx
            py = y1 + t * dy
            d2 = (px - gx) ** 2 + (py - gy) ** 2
            idx = int(np.argmin(d2))
            if d2[idx] <= tol2:
                return float(px[idx]), float(py[idx]), "edge"

        return gx, gy, ""

    def set_light_ui(self, light: bool):
        self.light_ui = light
        self.update()

    def set_show_hud(self, show: bool):
        self.show_hud = show
        self.update()

    def set_metadata(self, lines: List[str]):
        self.model_meta_lines = lines
        self.update()

    def set_blueprint(
        self,
        layout_data: Optional[BlueprintLayout],
        cfg: BlueprintConfig,
        model_name: str,
        reset_view: bool = False,
    ):
        self.layout_data = layout_data
        self.config = cfg
        self.model_name = model_name
        self._tile_pixmaps.clear()
        self._snap_pts = None
        self._snap_segs = None
        self._snap_centers = None
        self._snap_circles = None
        self._hover_circle = None
        self._hover_arc = None
        self._snap_dirty = bool(layout_data)
        if layout_data and self._drop_hover:
            self._drop_hover = False
            self.setCursor(Qt.CrossCursor if (self.measure_mode or self.radial_mode) else Qt.ArrowCursor)
        if layout_data and self.current_page >= len(layout_data.tiles):
            self.current_page = 0
        if reset_view:
            self._need_fit = True
        self.update()

    def _get_tile_pixmap(self, tile_idx: int) -> QPixmap:
        if tile_idx in self._tile_pixmaps:
            pm = self._tile_pixmaps.pop(tile_idx)
            self._tile_pixmaps[tile_idx] = pm
            return pm
        assert self.layout_data is not None
        tile = self.layout_data.tiles[tile_idx]
        pw, ph = self.layout_data.paper_w, self.layout_data.paper_h

        n_tiles = len(self.layout_data.tiles)
        if n_tiles == 1:
            max_px = 2200.0
        elif n_tiles <= 16:
            max_px = 1400.0
        elif n_tiles <= 64:
            max_px = 800.0
        else:
            max_px = 420.0
        q_mul = 0.65 if self.preview_quality == "fast" else (0.85 if self.preview_quality == "balanced" else 1.0)
        px_per_mm = min(7.5, (max_px * q_mul) / max(pw, ph))
        w_px = max(1, int(round(pw * px_per_mm)))
        h_px = max(1, int(round(ph * px_per_mm)))

        pm = QPixmap(w_px, h_px)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.scale(px_per_mm, px_per_mm)
        render_sheet(p, self.layout_data, tile, self.config, self.model_name)
        p.end()

        lim = max(16, int(self.tile_cache_limit))
        while len(self._tile_pixmaps) >= lim:
            self._tile_pixmaps.pop(next(iter(self._tile_pixmaps)))
        self._tile_pixmaps[tile_idx] = pm
        return pm

    def set_mosaic_mode(self, mosaic: bool):
        self.mosaic_mode = mosaic
        self._need_fit = True
        self.update()

    def set_current_page(self, idx: int):
        if self.layout_data and 0 <= idx < len(self.layout_data.tiles):
            self.current_page = idx
            self.update()

    def _scene_size_mm(self) -> Tuple[float, float]:
        if not self.layout_data:
            return 210.0, 297.0
        gap = 12.0
        if self.mosaic_mode:
            w = self.layout_data.cols * self.layout_data.paper_w + max(0, self.layout_data.cols - 1) * gap
            h = self.layout_data.rows * self.layout_data.paper_h + max(0, self.layout_data.rows - 1) * gap
            return w, h
        return self.layout_data.paper_w, self.layout_data.paper_h

    def set_viewport(self, zoom: float, pan_x: float, pan_y: float):
        self._suppress_vp_signal = True
        self.zoom = float(zoom)
        self.pan_x = float(pan_x)
        self.pan_y = float(pan_y)
        self._need_fit = False
        self.update()
        self._suppress_vp_signal = False

    def _emit_viewport(self):
        if not self._suppress_vp_signal and not self._in_paint:
            self.viewport_changed.emit(self.zoom, self.pan_x, self.pan_y)

    def fit_view(self):
        sw, sh = self._scene_size_mm()
        pad = 36.0
        avail_w = max(100.0, self.width() - pad)
        avail_h = max(100.0, self.height() - pad)
        self.zoom = min(avail_w / max(sw, 1.0), avail_h / max(sh, 1.0))
        self.pan_x = (self.width() - sw * self.zoom) * 0.5
        self.pan_y = (self.height() - sh * self.zoom) * 0.5
        self._need_fit = False
        self.update()
        self._emit_viewport()

    def zoom_by(self, factor: float):
        if self.layout_data is None:
            return
        old_zoom = max(self.zoom, 1e-6)
        new_zoom = max(0.15, min(30.0, old_zoom * factor))
        cx, cy = self.width() * 0.5, self.height() * 0.5
        self.pan_x = cx - (cx - self.pan_x) * (new_zoom / old_zoom)
        self.pan_y = cy - (cy - self.pan_y) * (new_zoom / old_zoom)
        self.zoom = new_zoom
        self._need_fit = False
        self.update()
        self._emit_viewport()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._need_fit or self.layout_data is None:
            self.fit_view()

    def wheelEvent(self, event: QWheelEvent):
        if self.layout_data is None:
            return
        delta = event.angleDelta().y()
        if delta == 0:
            return
        step = max(1.05, min(1.40, float(self.zoom_sensitivity)))
        zoom_in = (delta < 0) if self.invert_zoom else (delta > 0)
        factor = step if zoom_in else 1.0 / step
        old_zoom = self.zoom
        new_zoom = max(0.15, min(30.0, old_zoom * factor))
        pos = event.position()
        self.pan_x = pos.x() - (pos.x() - self.pan_x) * (new_zoom / old_zoom)
        self.pan_y = pos.y() - (pos.y() - self.pan_y) * (new_zoom / old_zoom)
        self.zoom = new_zoom
        self.update()
        self._emit_viewport()

    def _screen_to_canvas_mm(self, pos: QPointF) -> Optional[Tuple[float, float]]:
        """Map a screen pixel position to virtual poster canvas mm (gx, gy), or None if off-paper."""
        if not self.layout_data or not self.layout_data.tiles:
            return None
        lay = self.layout_data
        sx = (pos.x() - self.pan_x) / max(self.zoom, 1e-6)
        sy = (pos.y() - self.pan_y) / max(self.zoom, 1e-6)
        pw, ph = lay.paper_w, lay.paper_h
        gap = 12.0

        hit_tile = None
        lx, ly = 0.0, 0.0
        if self.mosaic_mode:
            for tile in lay.tiles:
                ox = tile.col * (pw + gap)
                oy = tile.row * (ph + gap)
                if ox <= sx <= ox + pw and oy <= sy <= oy + ph:
                    hit_tile = tile
                    lx, ly = sx - ox, sy - oy
                    break
        else:
            if 0.0 <= sx <= pw and 0.0 <= sy <= ph:
                hit_tile = lay.tiles[self.current_page]
                lx, ly = sx, sy

        if hit_tile is None:
            return None
        gx = (lx - lay.draw_x) + hit_tile.origin_x
        gy = (ly - lay.draw_y) + hit_tile.origin_y
        return gx, gy

    def _compute_perp_offset(self, x1: float, y1: float, x2: float, y2: float, mx: float, my: float) -> float:
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        if L < 1e-6:
            return 0.0
        nx, ny = -dy / L, dx / L
        return (mx - x1) * nx + (my - y1) * ny

    def _dim_handle_points_canvas(self, cd: CustomDimension) -> Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float]]:
        if getattr(cd, "kind", "linear") in ("diameter", "radius"):
            return (cd.x1, cd.y1), (cd.x2, cd.y2), (cd.x2, cd.y2)
        dx, dy = cd.x2 - cd.x1, cd.y2 - cd.y1
        L = math.hypot(dx, dy)
        nx, ny = (-dy / L, dx / L) if L > 1e-6 else (0.0, 0.0)
        off = float(getattr(cd, "offset_mm", 0.0))
        ax1, ay1 = cd.x1 + nx * off, cd.y1 + ny * off
        ax2, ay2 = cd.x2 + nx * off, cd.y2 + ny * off
        return (cd.x1, cd.y1), (cd.x2, cd.y2), (0.5 * (ax1 + ax2), 0.5 * (ay1 + ay2))

    def _hit_test_dim_handle(self, pos: QPointF) -> Optional[Tuple[int, str]]:
        if not self.layout_data or not self.config.custom_dims:
            return None
        best = None
        best_d2 = 11.0 * 11.0  # 11 px hit radius
        for idx, cd in enumerate(self.config.custom_dims):
            if not cd.visible:
                continue
            p1, p2, pmid = self._dim_handle_points_canvas(cd)
            handles = (("off", pmid),) if getattr(cd, "kind", "linear") in ("diameter", "radius") else (("off", pmid), ("p1", p1), ("p2", p2))
            for kind, (cx, cy) in handles:
                sp = self._canvas_mm_to_screen(cx, cy)
                if sp is None:
                    continue
                d2 = (sp.x() - pos.x()) ** 2 + (sp.y() - pos.y()) ** 2
                if d2 <= best_d2:
                    best_d2 = d2
                    best = (idx, kind)
        return best

    def mousePressEvent(self, event):
        if self.read_only:
            if event.button() in (Qt.LeftButton, Qt.MiddleButton):
                self._dragging = True
                self._last_pos = event.position()
                self.setCursor(Qt.ClosedHandCursor)
            return

        if self.layout_data is None and event.button() == Qt.LeftButton:
            if self.rect().adjusted(40, 40, -40, -40).contains(event.position().toPoint()):
                self.open_file_requested.emit()
                return

        if self.move_views_mode and self.layout_data is not None:
            pt = self._screen_to_canvas_mm(event.position())
            key = self._hit_test_view_key(pt[0], pt[1]) if pt is not None else ""
            if event.button() == Qt.RightButton:
                menu = QMenu(self)
                sec_keys = []
                for pv in self.layout_data.placed_views:
                    if pv.view.name in SECONDARY_VIEWS and pv.view.name not in sec_keys:
                        sec_keys.append(pv.view.name)
                if sec_keys:
                    act_sel_sec = menu.addAction("Seleccionar vistas secundarias juntas (Iso / Caballera / Corte)")
                else:
                    act_sel_sec = None
                act_sel_all = menu.addAction("Seleccionar todas las vistas")
                menu.addSeparator()
                target_reset = list(self._selected_move_keys) if (key and key in self._selected_move_keys) else ([key] if key else [])
                act_rst_sel = menu.addAction("Restaurar vista(s) seleccionada(s) a automático") if target_reset else None
                act_rst_all = menu.addAction("Restaurar TODAS las vistas a automático") if (self.config.view_offsets) else None
                chosen = menu.exec(event.globalPosition().toPoint())
                if chosen is not None:
                    if chosen == act_sel_sec:
                        self._selected_move_keys = list(sec_keys)
                        self.update()
                    elif chosen == act_sel_all:
                        all_k = []
                        for pv in self.layout_data.placed_views:
                            uk = "__ortho__" if pv.view.name in ORTHO_VIEWS else pv.view.name
                            if uk not in all_k:
                                all_k.append(uk)
                        self._selected_move_keys = all_k
                        self.update()
                    elif chosen == act_rst_sel and target_reset:
                        self.view_offsets_reset_requested.emit(target_reset)
                    elif chosen == act_rst_all:
                        self.view_offsets_reset_requested.emit([])
                return
            if event.button() == Qt.MiddleButton:
                if key:
                    keys_r = list(self._selected_move_keys) if key in self._selected_move_keys else [key]
                    self.view_offsets_reset_requested.emit(keys_r)
                return
            if event.button() == Qt.LeftButton:
                if key and pt is not None:
                    if event.modifiers() & Qt.ControlModifier:
                        if key in self._selected_move_keys:
                            self._selected_move_keys.remove(key)
                        else:
                            self._selected_move_keys.append(key)
                        self.update()
                        return
                    if key not in self._selected_move_keys:
                        self._selected_move_keys = [key]
                    self._drag_move_keys = list(self._selected_move_keys)
                    self._drag_move_start_canvas = pt
                    self._drag_move_delta = (0.0, 0.0)
                    self._drag_move_valid = True
                    self._drag_move_reason = "Posición válida"
                    self._drag_move_solution = {k: (0.0, 0.0) for k in self._drag_move_keys}
                    self.setCursor(Qt.ClosedHandCursor)
                    self.update()
                    return
                # Start marquee box-selection on empty area
                self._marquee_start = event.position()
                self._marquee_cur = event.position()
                if not (event.modifiers() & Qt.ControlModifier):
                    self._selected_move_keys = []
                self.update()
                return

        # Allow dragging existing dimension grips directly when not mid-creation!
        if (
            event.button() == Qt.LeftButton
            and self._meas_p1_canvas is None
            and self._radial_active is None
            and self.layout_data is not None
        ):
            hit = self._hit_test_dim_handle(event.position())
            if hit is not None:
                self._drag_dim_handle = hit
                self._drag_dim_moved = False
                self.measurement_drag_started.emit()
                self.setCursor(Qt.SizeAllCursor)
                return

        if self.radial_mode and self.layout_data is not None:
            if event.button() == Qt.RightButton:
                if self._radial_active is not None:
                    cx, cy, r_c, kind = self._radial_active
                    new_kind = "radius" if kind == "diameter" else "diameter"
                    self._radial_active = (cx, cy, r_c, new_kind)
                    self.update()
                return
            if event.button() == Qt.LeftButton:
                pt = self._screen_to_canvas_mm(event.position())
                if pt is None:
                    return
                if self._radial_active is None:
                    hc = self._hit_test_circle(pt[0], pt[1])
                    if hc is not None:
                        cx, cy, r_c, is_full = hc
                        kind = "diameter" if is_full else "radius"
                        self._radial_active = (cx, cy, r_c, kind)
                        self._radial_cur_canvas = pt
                        self.update()
                else:
                    cx, cy, r_c, kind = self._radial_active
                    s = max(self.layout_data.effective_scale, 1e-6)
                    val_mm = (2.0 * r_c if kind == "diameter" else r_c) / s
                    vname = _find_view_for_point(self.layout_data, cx, cy)
                    cd = CustomDimension(
                        x1=cx, y1=cy, x2=pt[0], y2=pt[1],
                        dist_mm=val_mm, kind=kind, radius_mm=r_c, view_name=vname,
                    )
                    self.measurement_added.emit(cd)
                    self._radial_active = None
                    self._radial_cur_canvas = None
                    self.update()
                return

        if self.measure_mode and self.layout_data is not None:
            if event.button() == Qt.RightButton:
                self._reset_measure_clicks()
                self.update()
                return
            if event.button() == Qt.LeftButton:
                pt = self._screen_to_canvas_mm(event.position())
                if pt is None:
                    return
                shift_held = bool(event.modifiers() & Qt.ShiftModifier)
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)

                if self._meas_p1_canvas is None:
                    # Click 1: pick P1
                    sx, sy, _ = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    s_scr = self._canvas_mm_to_screen(sx, sy) or event.position()
                    self._meas_p1_canvas = (sx, sy)
                    self._meas_p1_screen = s_scr
                    self._meas_cur_canvas = (sx, sy)
                    self._meas_cur_screen = s_scr
                    self.update()
                elif self._meas_p2_canvas is None:
                    # Click 2: pick P2 (then drag outward for Click 3!)
                    sx, sy, _ = self._apply_osnap(pt[0], pt[1], shift_held=shift_held, ctrl_held=ctrl_held)
                    x1, y1 = self._meas_p1_canvas
                    if math.hypot(sx - x1, sy - y1) < 0.05:
                        return
                    s_scr = self._canvas_mm_to_screen(sx, sy) or event.position()
                    self._meas_p2_canvas = (sx, sy)
                    self._meas_p2_screen = s_scr
                    self._meas_offset_mm = 0.0
                    self.update()
                else:
                    # Click 3: confirm perpendicular offset position outside the part!
                    x1, y1 = self._meas_p1_canvas
                    x2, y2 = self._meas_p2_canvas
                    off = self._compute_perp_offset(x1, y1, x2, y2, pt[0], pt[1])
                    if abs(off) < 1.0:
                        off = 0.0
                    s = max(self.layout_data.effective_scale, 1e-6)
                    dist_mm = math.hypot(x2 - x1, y2 - y1) / s
                    if dist_mm > 0.05:
                        vname = _find_view_for_point(self.layout_data, x1, y1)
                        self.measurement_added.emit(
                            CustomDimension(x1, y1, x2, y2, dist_mm, offset_mm=off, view_name=vname)
                        )
                    self._reset_measure_clicks()
                    self.update()
                return

        pan_btns = (
            (Qt.MiddleButton,)
            if self.pan_button == "middle_only"
            else ((Qt.RightButton, Qt.MiddleButton) if self.pan_button == "right_or_middle" else (Qt.LeftButton, Qt.MiddleButton))
        )
        if event.button() in pan_btns:
            self._dragging = True
            self._last_pos = event.position()
            self.setCursor(Qt.ClosedHandCursor)

    def _update_hover_coords(self, pos: QPointF):
        if not self.layout_data or not self.layout_data.tiles:
            return
        lay = self.layout_data
        sx = (pos.x() - self.pan_x) / max(self.zoom, 1e-6)
        sy = (pos.y() - self.pan_y) / max(self.zoom, 1e-6)
        pw, ph = lay.paper_w, lay.paper_h
        gap = 12.0

        hit_tile = None
        lx, ly = 0.0, 0.0
        if self.mosaic_mode:
            for tile in lay.tiles:
                ox = tile.col * (pw + gap)
                oy = tile.row * (ph + gap)
                if ox <= sx <= ox + pw and oy <= sy <= oy + ph:
                    hit_tile = tile
                    lx, ly = sx - ox, sy - oy
                    break
        else:
            if 0.0 <= sx <= pw and 0.0 <= sy <= ph:
                hit_tile = lay.tiles[self.current_page]
                lx, ly = sx, sy

        if hit_tile is None:
            self._hover_sheet_info = "Hoja: fuera del papel"
            self._hover_global_info = "Global: —"
            self._hover_rel_info = "Relativa: —"
            return

        self._hover_sheet_info = f"Hoja {hit_tile.code}: X={lx:.2f} mm, Y={ly:.2f} mm"
        # Virtual poster coordinates (mm)
        gx = (lx - lay.draw_x) + hit_tile.origin_x
        gy = (ly - lay.draw_y) + hit_tile.origin_y
        self._hover_global_info = f"Global plano: X={gx:.2f} mm, Y={gy:.2f} mm"

        # Check if inside any placed view for exact relative model coordinates (true mm!)
        rel_txt = "Relativa pieza: (fuera de vistas)"
        for pv in lay.placed_views:
            if pv.x <= gx <= pv.x + pv.w and pv.y <= gy <= pv.y + pv.h:
                s = max(pv.scale, 1e-6)
                rx = (gx - pv.x) / s
                ry = (pv.y + pv.h - gy) / s  # Y-up from bottom-left of view
                rel_txt = f"Relativa [{pv.view.name.upper()}]: X={rx:.2f} mm, Y={ry:.2f} mm"
                break
        self._hover_rel_info = rel_txt

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self.layout_data is None:
            in_drop = self.rect().adjusted(40, 40, -40, -40).contains(pos.toPoint())
            if in_drop != self._drop_hover:
                self._drop_hover = in_drop
                self.setCursor(Qt.PointingHandCursor if in_drop else Qt.ArrowCursor)
                self.update()
            return
        if self._marquee_start is not None and self.layout_data is not None:
            self._marquee_cur = pos
            self.update()
            return
        if self._drag_move_keys and self.layout_data is not None and self._drag_move_start_canvas is not None:
            pt = self._screen_to_canvas_mm(pos)
            if pt is None:
                z = max(self.zoom, 1e-6)
                sx = (pos.x() - self.pan_x) / z
                sy = (pos.y() - self.pan_y) / z
                if self.mosaic_mode and self.layout_data.tiles:
                    gap = 12.0
                    pw, ph = self.layout_data.paper_w, self.layout_data.paper_h
                    col_i = max(0, min(self.layout_data.cols - 1, int(sx // (pw + gap))))
                    row_i = max(0, min(self.layout_data.rows - 1, int(sy // (ph + gap))))
                    t_hit = self.layout_data.tiles[row_i * self.layout_data.cols + col_i]
                    pt = (sx - col_i * (pw + gap) - self.layout_data.draw_x + t_hit.origin_x,
                          sy - row_i * (ph + gap) - self.layout_data.draw_y + t_hit.origin_y)
                elif self.layout_data.tiles:
                    t_hit = self.layout_data.tiles[self.current_page]
                    pt = (sx - self.layout_data.draw_x + t_hit.origin_x,
                          sy - self.layout_data.draw_y + t_hit.origin_y)
            if pt is not None:
                ddx = pt[0] - self._drag_move_start_canvas[0]
                ddy = pt[1] - self._drag_move_start_canvas[1]
                if event.modifiers() & Qt.ShiftModifier:
                    if abs(ddx) >= abs(ddy):
                        ddy = 0.0
                    else:
                        ddx = 0.0
                ddx = round(ddx * 2.0) * 0.5
                ddy = round(ddy * 2.0) * 0.5
                ok, reason, sol = solve_view_move(
                    self.layout_data, self.config, self._drag_move_keys, ddx, ddy, self.config.custom_dims
                )
                self._drag_move_delta = (ddx, ddy)
                self._drag_move_valid = ok
                self._drag_move_reason = reason
                self._drag_move_solution = sol
                self.update()
            return
        if self._drag_dim_handle is not None and self.layout_data is not None:
            idx, kind = self._drag_dim_handle
            pt = self._screen_to_canvas_mm(pos)
            if pt is not None and 0 <= idx < len(self.config.custom_dims):
                cd = self.config.custom_dims[idx]
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                if getattr(cd, "kind", "linear") in ("diameter", "radius"):
                    cd.x2, cd.y2 = pt[0], pt[1]
                elif kind == "off":
                    cd.offset_mm = self._compute_perp_offset(cd.x1, cd.y1, cd.x2, cd.y2, pt[0], pt[1])
                else:
                    sx, sy, snap_k = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    self._active_snap_kind = snap_k
                    self._active_snap_screen = (self._canvas_mm_to_screen(sx, sy) if snap_k else None)
                    if kind == "p1":
                        cd.x1, cd.y1 = sx, sy
                    else:
                        cd.x2, cd.y2 = sx, sy
                    s = max(self.layout_data.effective_scale, 1e-6)
                    cd.dist_mm = math.hypot(cd.x2 - cd.x1, cd.y2 - cd.y1) / s
                self._drag_dim_moved = True
                self._tile_pixmaps.clear()
                self.update()
            return

        if self._dragging:
            self.pan_x += pos.x() - self._last_pos.x()
            self.pan_y += pos.y() - self._last_pos.y()
            self._last_pos = pos
            self.update()
            self._emit_viewport()
            return
        need_upd = False
        if self.move_views_mode and self.layout_data is not None and not self._dragging:
            pt = self._screen_to_canvas_mm(pos)
            hk = self._hit_test_view_key(pt[0], pt[1]) if pt is not None else ""
            if hk != self._hover_move_key:
                self._hover_move_key = hk
                self.setCursor(Qt.OpenHandCursor if hk else Qt.ArrowCursor)
                need_upd = True
        if self._meas_p1_canvas is None and self._radial_active is None and not self.move_views_mode and self.layout_data is not None:
            h = self._hit_test_dim_handle(pos)
            if h != self._hover_dim_handle:
                self._hover_dim_handle = h
                self.setCursor(Qt.SizeAllCursor if h is not None else (Qt.CrossCursor if (self.measure_mode or self.radial_mode) else Qt.ArrowCursor))
                need_upd = True
        if self.radial_mode and self.layout_data is not None:
            pt = self._screen_to_canvas_mm(pos)
            if pt is not None:
                if self._radial_active is not None:
                    self._radial_cur_canvas = pt
                    need_upd = True
                else:
                    hc = self._hit_test_circle(pt[0], pt[1])
                    if hc != self._hover_circle:
                        self._hover_circle = hc
                        need_upd = True
            elif self._hover_circle is not None:
                self._hover_circle = None
                self._hover_arc = None
                need_upd = True
        if self.measure_mode and self.layout_data is not None:
            pt = self._screen_to_canvas_mm(pos)
            if pt is not None:
                if self._meas_p2_canvas is not None and self._meas_p1_canvas is not None:
                    # Step 3: dragging outward to place offset dimension line
                    x1, y1 = self._meas_p1_canvas
                    x2, y2 = self._meas_p2_canvas
                    self._meas_offset_mm = self._compute_perp_offset(x1, y1, x2, y2, pt[0], pt[1])
                    self._active_snap_screen = None
                    self._active_snap_kind = ""
                    need_upd = True
                else:
                    shift_held = bool(event.modifiers() & Qt.ShiftModifier)
                    ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                    sx, sy, kind = self._apply_osnap(pt[0], pt[1], shift_held=shift_held, ctrl_held=ctrl_held)
                    s_scr = self._canvas_mm_to_screen(sx, sy) or pos
                    self._active_snap_kind = kind
                    self._active_snap_screen = s_scr if kind else None
                    if self._meas_p1_canvas is not None:
                        self._meas_cur_canvas = (sx, sy)
                        self._meas_cur_screen = s_scr
                    need_upd = True
            elif self._active_snap_screen is not None:
                self._active_snap_screen = None
                self._active_snap_kind = ""
                need_upd = True
        if self.show_hud and self.layout_data is not None:
            self._update_hover_coords(pos)
            need_upd = True
        if need_upd:
            self.update()

    def mouseReleaseEvent(self, event):
        if self._marquee_start is not None and self.layout_data is not None:
            p0 = self._marquee_start
            p1 = self._marquee_cur or event.position()
            self._marquee_start = None
            self._marquee_cur = None
            if abs(p1.x() - p0.x()) >= 6.0 or abs(p1.y() - p0.y()) >= 6.0:
                sel_rect = QRectF(p0, p1).normalized()
                for pv in self.layout_data.placed_views:
                    tl = self._canvas_mm_to_screen(pv.x, pv.y)
                    br = self._canvas_mm_to_screen(pv.x + pv.w, pv.y + pv.h)
                    if tl is not None and br is not None:
                        v_rect = QRectF(tl, br).normalized()
                        if sel_rect.intersects(v_rect):
                            uk = "__ortho__" if pv.view.name in ORTHO_VIEWS else pv.view.name
                            if uk not in self._selected_move_keys:
                                self._selected_move_keys.append(uk)
            self.update()
            return
        if self._drag_move_keys:
            sol = dict(self._drag_move_solution)
            valid = self._drag_move_valid
            reason = self._drag_move_reason
            self._drag_move_keys = []
            self._drag_move_start_canvas = None
            self._drag_move_delta = (0.0, 0.0)
            self._drag_move_solution = {}
            self.setCursor(Qt.OpenHandCursor if self._hover_move_key else Qt.ArrowCursor)
            self.update()
            if valid and sol:
                prev_vo = self.config.view_offsets or {}
                updates: Dict[str, Tuple[float, float]] = {}
                for uk, (ddx, ddy) in sol.items():
                    if math.hypot(ddx, ddy) >= 0.25:
                        px, py = prev_vo.get(uk, (0.0, 0.0))
                        updates[uk] = (round(float(px) + float(ddx), 2), round(float(py) + float(ddy), 2))
                if updates:
                    self.views_offsets_committed.emit(updates)
            elif not valid:
                self.move_rejected.emit(reason)
            return
        if self._drag_dim_handle is not None:
            moved = self._drag_dim_moved
            self._drag_dim_handle = None
            self._drag_dim_moved = False
            self._active_snap_screen = None
            self._active_snap_kind = ""
            self.setCursor(Qt.CrossCursor if (self.measure_mode or self.radial_mode) else Qt.ArrowCursor)
            if moved:
                self.measurements_changed.emit()
            return
        self._dragging = False
        self.setCursor(Qt.CrossCursor if (self.measure_mode or self.radial_mode) else (Qt.OpenHandCursor if (self.move_views_mode and self._hover_move_key) else Qt.ArrowCursor))

    def mouseDoubleClickEvent(self, event):
        if self.move_views_mode and self.layout_data is not None:
            pt = self._screen_to_canvas_mm(event.position())
            if pt is not None:
                key = self._hit_test_view_key(pt[0], pt[1])
                if key:
                    keys_r = list(self._selected_move_keys) if key in self._selected_move_keys else [key]
                    self.view_offsets_reset_requested.emit(keys_r)
                    return
            event.ignore()
            return
        if self.measure_mode or self.radial_mode:
            event.ignore()
            return
        self.fit_view()

    def leaveEvent(self, event):
        if self._drop_hover:
            self._drop_hover = False
            self.setCursor(Qt.ArrowCursor)
            self.update()
        super().leaveEvent(event)

    def _draw_hud_overlay(self, p: QPainter):
        if not self.show_hud:
            return
        lines = list(self.model_meta_lines)
        if lines:
            lines.append("─" * 34)
        lines.extend([self._hover_sheet_info, self._hover_global_info, self._hover_rel_info])

        p.save()
        p.resetTransform()
        f = QFont("Consolas", 9)
        p.setFont(f)
        line_h = 16
        pad = 10
        box_w = 345
        box_h = pad * 2 + len(lines) * line_h

        bg = QColor(255, 255, 255, 225) if self.light_ui else QColor(15, 20, 32, 218)
        border = QColor(37, 99, 235, 190)
        fg = QColor(15, 23, 42) if self.light_ui else QColor(226, 232, 240)
        accent = QColor(29, 78, 216) if self.light_ui else QColor(147, 197, 253)

        rect = QRectF(14, 14, box_w, box_h)
        p.setBrush(bg)
        p.setPen(QPen(border, 1.2))
        p.drawRoundedRect(rect, 8, 8)

        y = 14 + pad + 12
        for idx, txt in enumerate(lines):
            p.setPen(accent if idx == 0 or txt.startswith("Relativa") else fg)
            p.drawText(int(14 + pad), int(y), txt)
            y += line_h
        p.restore()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform, not (self._dragging and self.fast_pan_aa))

        desk_col = QColor(226, 232, 240) if self.light_ui else QColor(28, 33, 45)
        p.fillRect(self.rect(), desk_col)

        if self.layout_data is None or not self.layout_data.tiles:
            r = self.rect().adjusted(40, 40, -40, -40)
            if self._drop_hover:
                p.save()
                p.setBrush(QColor(37, 99, 235, 22))
                p.setPen(QPen(QColor(59, 130, 246), 2.2, Qt.DashLine))
                p.drawRoundedRect(r, 14, 14)
                p.restore()
            else:
                p.setPen(QPen(QColor(148, 163, 184) if self.light_ui else QColor(71, 85, 105), 2, Qt.DashLine))
                p.drawRoundedRect(r, 14, 14)

            is_en = (self.ui_language == "en")
            p.setPen(QColor(30, 41, 59) if self.light_ui else QColor(226, 232, 240))
            p.setFont(QFont("Segoe UI", 16, QFont.DemiBold))
            p.drawText(r.adjusted(0, -82, 0, 0), Qt.AlignCenter, "Drag your 3D model here" if is_en else "Arrastrá acá tu modelo 3D")

            p.setPen(QColor(37, 99, 235) if self.light_ui else QColor(96, 165, 250))
            p.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
            p.drawText(r.adjusted(0, -24, 0, 0), Qt.AlignCenter, "or click this box to browse for a file" if is_en else "o hacé clic en este recuadro para buscar un archivo")

            p.setFont(QFont("Segoe UI", 10))
            p.setPen(QColor(100, 116, 139))
            p.drawText(
                r.adjusted(0, 56, 0, 0),
                Qt.AlignCenter,
                (
                    "Formats: .STEP / .STL / .OBJ / .3MF / .GLB / .GLTF / .KN5 / .IGES\n\nTrue 1:1 scale  •  Aligned orthographic views  •  Multi-sheet auto-tiling"
                    if is_en
                    else "Formatos: .STEP / .STL / .OBJ / .3MF / .GLB / .GLTF / .KN5 / .IGES\n\nEscala real 1:1  •  Vistas ortográficas alineadas  •  Auto-tiling multi-hoja"
                ),
            )
            p.end()
            return

        self._in_paint = True
        try:
            if self._need_fit:
                self.fit_view()
        finally:
            self._in_paint = False

        p.save()
        p.translate(self.pan_x, self.pan_y)
        p.scale(self.zoom, self.zoom)

        gap = 12.0
        pw, ph = self.layout_data.paper_w, self.layout_data.paper_h
        shadow_col = QColor(15, 23, 42, 55) if self.light_ui else QColor(10, 12, 18, 130)

        if self.mosaic_mode:
            z = max(self.zoom, 1e-6)
            vis_x0 = -self.pan_x / z
            vis_y0 = -self.pan_y / z
            vis_x1 = (self.width() - self.pan_x) / z
            vis_y1 = (self.height() - self.pan_y) / z
            n_tiles = len(self.layout_data.tiles)
            overview_only = (n_tiles > 64 and pw * self.zoom < 38.0)
            paper_col = QColor(248, 250, 252) if self.config.theme == "white" else (QColor(15, 36, 72) if self.config.theme == "blueprint" else QColor(30, 35, 45))
            border_col = QColor(148, 163, 184)
            for idx, tile in enumerate(self.layout_data.tiles):
                ox = tile.col * (pw + gap)
                oy = tile.row * (ph + gap)
                if ox + pw < vis_x0 or ox > vis_x1 or oy + ph < vis_y0 or oy > vis_y1:
                    continue
                p.fillRect(QRectF(ox + 2.5, oy + 2.5, pw, ph), shadow_col)
                if overview_only:
                    r_sh = QRectF(ox, oy, pw, ph)
                    p.fillRect(r_sh, paper_col)
                    p.setPen(QPen(border_col, 1.5))
                    p.drawRect(r_sh)
                else:
                    pm = self._get_tile_pixmap(idx)
                    p.drawPixmap(QRectF(ox, oy, pw, ph), pm, QRectF(pm.rect()))
        else:
            p.fillRect(QRectF(2.5, 2.5, pw, ph), shadow_col)
            pm = self._get_tile_pixmap(self.current_page)
            p.drawPixmap(QRectF(0.0, 0.0, pw, ph), pm, QRectF(pm.rect()))

        p.restore()
        # Live interactive 3-click CAD ruler preview
        if self.measure_mode and self._meas_p1_canvas is not None and self.layout_data is not None:
            p.save()
            p.setRenderHint(QPainter.Antialiasing, True)
            if self._meas_p2_canvas is not None:
                # Step 3 preview: show extension lines + offset dimension line live!
                x1, y1 = self._meas_p1_canvas
                x2, y2 = self._meas_p2_canvas
                dx, dy = x2 - x1, y2 - y1
                L = math.hypot(dx, dy)
                nx, ny = (-dy / L, dx / L) if L > 1e-6 else (0.0, 0.0)
                off = self._meas_offset_mm
                ax1, ay1 = x1 + nx * off, y1 + ny * off
                ax2, ay2 = x2 + nx * off, y2 + ny * off
                sp1 = self._canvas_mm_to_screen(x1, y1)
                sp2 = self._canvas_mm_to_screen(x2, y2)
                sa1 = self._canvas_mm_to_screen(ax1, ay1)
                sa2 = self._canvas_mm_to_screen(ax2, ay2)
                if sp1 and sp2 and sa1 and sa2:
                    p.setPen(QPen(QColor(239, 68, 68, 150), 1.2, Qt.DotLine))
                    p.drawLine(sp1, sa1)
                    p.drawLine(sp2, sa2)
                    p.setPen(QPen(QColor(239, 68, 68), 1.8, Qt.SolidLine))
                    p.drawLine(sa1, sa2)
                    dist_mm = L / max(self.layout_data.effective_scale, 1e-6)
                    mid = (sa1 + sa2) * 0.5
                    badge = QRectF(mid.x() - 44, mid.y() - 24, 88, 20)
                    p.setBrush(QColor(220, 38, 38, 235))
                    p.setPen(Qt.NoPen)
                    p.drawRoundedRect(badge, 4, 4)
                    p.setPen(QColor(255, 255, 255))
                    p.setFont(QFont("Consolas", 9, QFont.Bold))
                    p.drawText(badge, Qt.AlignCenter, format_dim_value(dist_mm, self.config.dim_unit))
            elif self._meas_p1_screen is not None and self._meas_cur_screen is not None and self._meas_cur_canvas is not None:
                p.setPen(QPen(QColor(239, 68, 68), 1.8, Qt.DashLine))
                p.drawLine(self._meas_p1_screen, self._meas_cur_screen)
                x1, y1 = self._meas_p1_canvas
                x2, y2 = self._meas_cur_canvas
                dist_mm = math.hypot(x2 - x1, y2 - y1) / max(self.layout_data.effective_scale, 1e-6)
                mid = (self._meas_p1_screen + self._meas_cur_screen) * 0.5
                badge = QRectF(mid.x() - 44, mid.y() - 24, 88, 20)
                p.setBrush(QColor(220, 38, 38, 230))
                p.setPen(Qt.NoPen)
                p.drawRoundedRect(badge, 4, 4)
                p.setPen(QColor(255, 255, 255))
                p.setFont(QFont("Consolas", 9, QFont.Bold))
                p.drawText(badge, Qt.AlignCenter, format_dim_value(dist_mm, self.config.dim_unit))
            p.restore()

        # CAD OSNAP reticle (green circle = hole center, amber square = vertex/edge)
        if self.measure_mode and self._active_snap_screen is not None:
            p.save()
            p.setRenderHint(QPainter.Antialiasing, True)
            sp = self._active_snap_screen
            if self._active_snap_kind == "center":
                p.setPen(QPen(QColor(16, 185, 129), 2.0))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(sp, 6.0, 6.0)
                p.drawLine(QPointF(sp.x() - 9, sp.y()), QPointF(sp.x() + 9, sp.y()))
                p.drawLine(QPointF(sp.x(), sp.y() - 9), QPointF(sp.x(), sp.y() + 9))
            elif self._active_snap_kind == "edge":
                p.setPen(QPen(QColor(56, 189, 248), 2.0))
                p.setBrush(Qt.NoBrush)
                # Diamond reticle ◇ for edge snap
                d = 5.5
                p.drawLine(QPointF(sp.x(), sp.y() - d), QPointF(sp.x() + d, sp.y()))
                p.drawLine(QPointF(sp.x() + d, sp.y()), QPointF(sp.x(), sp.y() + d))
                p.drawLine(QPointF(sp.x(), sp.y() + d), QPointF(sp.x() - d, sp.y()))
                p.drawLine(QPointF(sp.x() - d, sp.y()), QPointF(sp.x(), sp.y() - d))
            else:
                p.setPen(QPen(QColor(245, 158, 11), 2.0))
                p.setBrush(Qt.NoBrush)
                p.drawRect(QRectF(sp.x() - 5.0, sp.y() - 5.0, 10.0, 10.0))
            p.restore()

        # Live interactive IRAM 4513 Ø / R circle-arc highlight & preview
        if self.radial_mode and self.layout_data is not None:
            p.save()
            p.setRenderHint(QPainter.Antialiasing, True)
            s_eff = max(self.layout_data.effective_scale, 1e-6)
            if self._radial_active is not None:
                cx, cy, r_c, kind = self._radial_active
                sc = self._canvas_mm_to_screen(cx, cy)
                r_px = r_c * self.zoom
                if sc is not None:
                    p.setPen(QPen(QColor(16, 185, 129, 210), 1.8, Qt.DashLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(sc, r_px, r_px)
                    p.drawLine(QPointF(sc.x() - 6, sc.y()), QPointF(sc.x() + 6, sc.y()))
                    p.drawLine(QPointF(sc.x(), sc.y() - 6), QPointF(sc.x(), sc.y() + 6))
                if self._radial_cur_canvas is not None:
                    lx, ly = self._radial_cur_canvas
                    sl = self._canvas_mm_to_screen(lx, ly)
                    if sc is not None and sl is not None:
                        p.setPen(QPen(QColor(239, 68, 68), 1.8, Qt.SolidLine))
                        p.drawLine(sc, sl)
                        val_mm = (2.0 * r_c if kind == "diameter" else r_c) / s_eff
                        pref = "Ø " if kind == "diameter" else "R "
                        badge = QRectF(sl.x() - 48, sl.y() - 26, 96, 22)
                        p.setBrush(QColor(220, 38, 38, 235))
                        p.setPen(Qt.NoPen)
                        p.drawRoundedRect(badge, 4, 4)
                        p.setPen(QColor(255, 255, 255))
                        p.setFont(QFont("Consolas", 9, QFont.Bold))
                        p.drawText(badge, Qt.AlignCenter, format_dim_value(val_mm, self.config.dim_unit, pref))
            elif self._hover_circle is not None:
                cx, cy, r_c, is_full = self._hover_circle
                sc = self._canvas_mm_to_screen(cx, cy)
                r_px = r_c * self.zoom
                if sc is not None:
                    if not is_full and self._hover_arc is not None:
                        a_start_c, a_sweep_c = self._hover_arc
                        arc_rect = QRectF(sc.x() - r_px, sc.y() - r_px, 2.0 * r_px, 2.0 * r_px)
                        p.setPen(QPen(QColor(56, 189, 248, 70), 1.2, Qt.DashLine))
                        p.setBrush(Qt.NoBrush)
                        p.drawEllipse(sc, r_px, r_px)
                        p.setPen(QPen(QColor(56, 189, 248), 2.5, Qt.SolidLine, Qt.RoundCap))
                        qt_start = int(round(math.degrees(-a_start_c - a_sweep_c) * 16.0))
                        qt_span = int(round(math.degrees(a_sweep_c) * 16.0))
                        p.drawArc(arc_rect, qt_start, qt_span)
                    else:
                        p.setPen(QPen(QColor(56, 189, 248), 2.2, Qt.SolidLine))
                        p.setBrush(QColor(56, 189, 248, 28))
                        p.drawEllipse(sc, r_px, r_px)
                    p.setPen(QPen(QColor(56, 189, 248), 1.8, Qt.SolidLine))
                    p.drawLine(QPointF(sc.x() - 6, sc.y()), QPointF(sc.x() + 6, sc.y()))
                    p.drawLine(QPointF(sc.x(), sc.y() - 6), QPointF(sc.x(), sc.y() + 6))
                    val_mm = (2.0 * r_c if is_full else r_c) / s_eff
                    pref = "Ø " if is_full else "R "
                    badge = QRectF(sc.x() - 48, sc.y() - r_px - 24, 96, 20)
                    p.setBrush(QColor(2, 132, 199, 230))
                    p.setPen(Qt.NoPen)
                    p.drawRoundedRect(badge, 4, 4)
                    p.setPen(QColor(255, 255, 255))
                    p.setFont(QFont("Consolas", 9, QFont.Bold))
                    p.drawText(badge, Qt.AlignCenter, format_dim_value(val_mm, self.config.dim_unit, pref))
            p.restore()

        # Draw interactive grip handles on custom dimensions (when hovering or in measure/radial mode)
        if self.layout_data is not None and self.config.custom_dims and (self.measure_mode or self.radial_mode or self._hover_dim_handle is not None or self._drag_dim_handle is not None):
            p.save()
            p.setRenderHint(QPainter.Antialiasing, True)
            for idx, cd in enumerate(self.config.custom_dims):
                if not cd.visible:
                    continue
                p1, p2, pmid = self._dim_handle_points_canvas(cd)
                handles = (("off", pmid),) if getattr(cd, "kind", "linear") in ("diameter", "radius") else (("p1", p1), ("p2", p2), ("off", pmid))
                for kind, (cx, cy) in handles:
                    sp = self._canvas_mm_to_screen(cx, cy)
                    if sp is None:
                        continue
                    is_hot = (self._hover_dim_handle == (idx, kind) or self._drag_dim_handle == (idx, kind))
                    r = 5.5 if is_hot else 4.0
                    p.setBrush(QColor(37, 99, 235) if kind != "off" else QColor(16, 185, 129))
                    p.setPen(QPen(QColor(255, 255, 255), 1.4))
                    p.drawEllipse(sp, r, r)
            p.restore()

        # Sims-style interactive "Mover vistas" overlay (multi-select + live auto-reflow ghosts + green/red)
        if self.move_views_mode and self.layout_data is not None:
            p.save()
            p.setRenderHint(QPainter.Antialiasing, True)

            def _canvas_rect_to_screen(rx0: float, ry0: float, rx1: float, ry1: float) -> QRectF:
                tl = self._canvas_mm_to_screen(rx0, ry0)
                br = self._canvas_mm_to_screen(rx1, ry1)
                if tl is None or br is None:
                    z = max(self.zoom, 1e-6)
                    ox = self.layout_data.draw_x
                    oy = self.layout_data.draw_y
                    tl = QPointF((rx0 + ox) * z + self.pan_x, (ry0 + oy) * z + self.pan_y)
                    br = QPointF((rx1 + ox) * z + self.pan_x, (ry1 + oy) * z + self.pan_y)
                return QRectF(tl, br)

            def _unit_views(uk: str) -> List[PlacedView]:
                if uk == "__ortho__":
                    return [pv for pv in self.layout_data.placed_views if pv.view.name in ORTHO_VIEWS]
                return [pv for pv in self.layout_data.placed_views if pv.view.name == uk]

            # Subtle dashed frames around secondary views (and cyan solid for multi-selected keys)
            for pv in self.layout_data.placed_views:
                uk = "__ortho__" if pv.view.name in ORTHO_VIEWS else pv.view.name
                if uk in self._drag_move_keys:
                    continue
                is_sel = (uk in self._selected_move_keys)
                if pv.view.name not in SECONDARY_VIEWS and not is_sel:
                    continue
                x0, y0, x1, y1 = view_clearance_rect(pv, self.config, self.config.custom_dims)
                sr = _canvas_rect_to_screen(x0, y0, x1, y1)
                if is_sel:
                    p.setPen(QPen(QColor(6, 182, 212), 2.0, Qt.SolidLine))
                    p.setBrush(QColor(6, 182, 212, 24))
                else:
                    is_hot = (self._hover_move_key == uk)
                    p.setPen(QPen(QColor(56, 189, 248, 220 if is_hot else 120), 1.8 if is_hot else 1.2, Qt.DashLine))
                    p.setBrush(QColor(56, 189, 248, 26 if is_hot else 10))
                p.drawRoundedRect(sr, 4, 4)

            if self._drag_move_keys:
                sol = self._drag_move_solution if self._drag_move_valid else {}
                # Draw auto-pushed units first (teal dashed "Auto-acomodo" ghost)
                for push_k, (pdx, pdy) in sol.items():
                    if push_k in self._drag_move_keys or math.hypot(pdx, pdy) < 0.25:
                        continue
                    tgs = _unit_views(push_k)
                    if not tgs:
                        continue
                    px0 = min(view_clearance_rect(pv, self.config, self.config.custom_dims)[0] for pv in tgs) + pdx
                    py0 = min(view_clearance_rect(pv, self.config, self.config.custom_dims)[1] for pv in tgs) + pdy
                    px1 = max(view_clearance_rect(pv, self.config, self.config.custom_dims)[2] for pv in tgs) + pdx
                    py1 = max(view_clearance_rect(pv, self.config, self.config.custom_dims)[3] for pv in tgs) + pdy
                    sr_push = _canvas_rect_to_screen(px0, py0, px1, py1)
                    p.setPen(QPen(QColor(14, 165, 233), 2.0, Qt.DashLine))
                    p.setBrush(QColor(14, 165, 233, 30))
                    p.drawRoundedRect(sr_push, 5, 5)
                    p_lbl = "⇄ Auto-acomodo (Bloque)" if push_k == "__ortho__" else f"⇄ Auto-acomodo ({push_k.upper()})"
                    bw_p = max(130, p.fontMetrics().horizontalAdvance(p_lbl) + 16)
                    b_p = QRectF(sr_push.center().x() - bw_p * 0.5, max(8.0, sr_push.top() - 22.0), bw_p, 19.0)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(2, 132, 199, 230))
                    p.drawRoundedRect(b_p, 4, 4)
                    p.setPen(QColor(255, 255, 255))
                    p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                    p.drawText(b_p, Qt.AlignCenter, p_lbl)

                # Draw dragged unit(s) union box at solved delta (green) or raw delta (red)
                ddx, ddy = (
                    sol.get(self._drag_move_keys[0], self._drag_move_delta)
                    if self._drag_move_valid
                    else self._drag_move_delta
                )
                drag_views = [pv for uk in self._drag_move_keys for pv in _unit_views(uk)]
                if drag_views:
                    gx0 = min(view_clearance_rect(pv, self.config, self.config.custom_dims)[0] for pv in drag_views) + ddx
                    gy0 = min(view_clearance_rect(pv, self.config, self.config.custom_dims)[1] for pv in drag_views) + ddy
                    gx1 = max(view_clearance_rect(pv, self.config, self.config.custom_dims)[2] for pv in drag_views) + ddx
                    gy1 = max(view_clearance_rect(pv, self.config, self.config.custom_dims)[3] for pv in drag_views) + ddy
                    sr_grp = _canvas_rect_to_screen(gx0, gy0, gx1, gy1)
                    if self._drag_move_valid:
                        p.setPen(QPen(QColor(16, 185, 129), 2.2, Qt.SolidLine))
                        p.setBrush(QColor(16, 185, 129, 44))
                        badge_col = QColor(5, 150, 105, 235)
                        tag_txt = f"✓ {self._drag_move_reason}" if self._drag_move_reason != "Posición válida" else "✓ Soltar aquí (válido)"
                    else:
                        p.setPen(QPen(QColor(239, 68, 68), 2.2, Qt.SolidLine))
                        p.setBrush(QBrush(QColor(239, 68, 68, 65), Qt.BDiagPattern))
                        badge_col = QColor(220, 38, 38, 240)
                        tag_txt = f"✕ {self._drag_move_reason}"
                    p.drawRoundedRect(sr_grp, 5, 5)
                    bw = max(145, p.fontMetrics().horizontalAdvance(tag_txt) + 20)
                    badge = QRectF(sr_grp.center().x() - bw * 0.5, max(8.0, sr_grp.top() - 26.0), bw, 22.0)
                    p.setPen(Qt.NoPen)
                    p.setBrush(badge_col)
                    p.drawRoundedRect(badge, 4, 4)
                    p.setPen(QColor(255, 255, 255))
                    p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                    p.drawText(badge, Qt.AlignCenter, tag_txt)
            elif self._marquee_start is not None and self._marquee_cur is not None:
                mr = QRectF(self._marquee_start, self._marquee_cur).normalized()
                p.setPen(QPen(QColor(56, 189, 248), 1.8, Qt.DashLine))
                p.setBrush(QColor(56, 189, 248, 35))
                p.drawRect(mr)
            elif self._hover_move_key:
                tgs = _unit_views(self._hover_move_key)
                if tgs:
                    gx0 = min(view_clearance_rect(pv, self.config, self.config.custom_dims)[0] for pv in tgs)
                    gy0 = min(view_clearance_rect(pv, self.config, self.config.custom_dims)[1] for pv in tgs)
                    gx1 = max(view_clearance_rect(pv, self.config, self.config.custom_dims)[2] for pv in tgs)
                    gy1 = max(view_clearance_rect(pv, self.config, self.config.custom_dims)[3] for pv in tgs)
                    sr_grp = _canvas_rect_to_screen(gx0, gy0, gx1, gy1)
                    p.setPen(QPen(QColor(59, 130, 246), 1.8, Qt.DashLine))
                    p.setBrush(QColor(59, 130, 246, 20))
                    p.drawRoundedRect(sr_grp, 5, 5)
                    if len(self._selected_move_keys) > 1 and self._hover_move_key in self._selected_move_keys:
                        tag_txt = f"Mover {len(self._selected_move_keys)} seleccionadas juntas (Ctrl+clic=sumar, 2× clic=reset)"
                    elif self._hover_move_key == "__ortho__":
                        tag_txt = "Bloque Ortográfico en grupo (arrastrar / Ctrl+clic / 2× clic=reset)"
                    else:
                        tag_txt = f"{tgs[0].view.label} (arrastrar / Ctrl+clic / 2× clic=reset)"
                    bw = max(160, p.fontMetrics().horizontalAdvance(tag_txt) + 20)
                    badge = QRectF(sr_grp.center().x() - bw * 0.5, max(8.0, sr_grp.top() - 26.0), bw, 22.0)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(37, 99, 235, 225))
                    p.drawRoundedRect(badge, 4, 4)
                    p.setPen(QColor(255, 255, 255))
                    p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                    p.drawText(badge, Qt.AlignCenter, tag_txt)
            p.restore()

        self._draw_hud_overlay(p)
        p.end()


# ---------------------------------------------------------------------------
# Main Application Window
# ---------------------------------------------------------------------------

def _values_equal(a: Any, b: Any) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return False
        return all(_values_equal(a[k], b[k]) for k in a)
    if isinstance(a, (bool,)) or isinstance(b, (bool,)):
        return bool(a) is bool(b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-4
    return a == b


@dataclasses.dataclass
class _ParamBinding:
    section_key: str
    key: str
    label_widget: QWidget
    reset_btn: QPushButton
    getter: Any
    setter: Any
    factory_val: Any
    display_name: str
    is_view_key: str = ""


@dataclasses.dataclass
class _UndoEntry:
    label: str
    prefs: Dict[str, Any]
    rot_deg: List[int]
    sec_ratio: float
    parts_enabled: List[bool]
    title_block: TitleBlockData
    custom_dims: List[CustomDimension]
    view_offsets: Dict[str, Tuple[float, float]]
    timestamp: float = 0.0
    coalesce_key: str = ""


@dataclasses.dataclass
class TabState:
    tab_id: int
    title: str = "Plano 1"
    custom_title: bool = False
    model: Optional[LoadedModel] = None
    parts_enabled: List[bool] = dataclasses.field(default_factory=list)
    projected_views: Dict[str, ProjectedView] = dataclasses.field(default_factory=dict)
    model_dims: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    current_layout: Optional[BlueprintLayout] = None
    rot_deg: List[int] = dataclasses.field(default_factory=lambda: [0, 0, 0])
    custom_dims: List[CustomDimension] = dataclasses.field(default_factory=list)
    view_offsets: Dict[str, Tuple[float, float]] = dataclasses.field(default_factory=dict)
    history_undo: List[_UndoEntry] = dataclasses.field(default_factory=list)
    history_redo: List[_UndoEntry] = dataclasses.field(default_factory=list)
    view_cache: Dict[tuple, ProjectedView] = dataclasses.field(default_factory=dict)
    cached_dims: Dict[tuple, Tuple[float, float, float]] = dataclasses.field(default_factory=dict)
    prefs: Dict[str, Any] = dataclasses.field(default_factory=dict)
    title_block: TitleBlockData = dataclasses.field(default_factory=TitleBlockData)
    sec_ratio: float = 0.5
    current_page: int = 0
    zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0
    need_fit: bool = True
    mosaic_mode: bool = True
    show_hud: bool = False
    project_path: str = ""
    project_dirty: bool = False


class MainWindow(QMainWindow):
    def __init__(self, initial_file: Optional[str] = None):
        super().__init__()
        self.setWindowTitle("Cota3D — Planos Técnicos 1:1")
        self.resize(1380, 890)
        self.setAcceptDrops(True)

        if os.path.isfile(LOGO_PNG_PATH):
            self.setWindowIcon(QIcon(LOGO_PNG_PATH))

        self.app_cfg: Dict[str, Any] = load_app_config()
        self.app_settings: Dict[str, Any] = normalize_app_settings(self.app_cfg.get("app_settings"))
        configure_logging(self.app_settings["log_max_kb"], self.app_settings["log_retention_files"])
        if "log_level" in self.app_cfg:
            set_log_level(str(self.app_cfg["log_level"]))
        self.title_block: TitleBlockData = title_block_from_dict(self.app_cfg.get("title_block", {}))
        if not self.app_cfg.get("title_block"):
            self.title_block.author = self.app_settings["default_author"]
            self.title_block.header = self.app_settings["default_header"]
            self.title_block.style = "iram" if self.app_settings["default_tb_style"] == 1 else "compact"
        tm = self.app_settings["ui_theme_mode"]
        if tm == "system":
            self.ui_light_mode = _detect_system_light_mode()
        elif "app_settings" in self.app_cfg:
            self.ui_light_mode = (tm == "light")
        else:
            self.ui_light_mode = bool(self.app_cfg.get("ui_light_mode", False))
            self.app_settings["ui_theme_mode"] = "light" if self.ui_light_mode else "dark"
        self.sidebar_visible: bool = bool(self.app_cfg.get("sidebar_visible", True))
        self.last_dir: str = str(self.app_cfg.get("last_dir", "")) if self.app_settings["remember_last_dir"] else ""
        self.sections: Dict[str, CollapsibleSection] = {}

        self._param_bindings: List[_ParamBinding] = []
        self._param_map: Dict[str, _ParamBinding] = {}
        self._rot_reset_btns: List[QPushButton] = []
        self._rot_name_labels: List[QLabel] = []

        raw_hk = self.app_cfg.get("hotkeys", {}) if isinstance(self.app_cfg.get("hotkeys"), dict) else {}
        self._hotkeys: Dict[str, str] = {aid: str(raw_hk.get(aid, dseq)) for aid, _c, _l, dseq in HOTKEY_DEFS}
        self._hotkey_shortcuts: List[QShortcut] = []
        self._flash_target: Optional[QWidget] = None
        self._flash_step: int = 0
        self._flash_timer = QTimer(self)
        self._flash_timer.setInterval(160)
        self._flash_timer.timeout.connect(self._on_flash_tick)

        self._tabs: List[TabState] = []
        self._active_tab_idx: int = 0
        self._next_tab_id: int = 1
        self._switching_tab: bool = False
        self._syncing_vp: bool = False
        self._load_req_tabs: Dict[int, int] = {}
        self._proj_req_meta: Dict[int, Tuple[int, List[str], tuple]] = {}
        self._pending_project_restore: Dict[int, Tuple[str, Dict[str, Any]]] = {}
        self._restoring_project_clean: bool = False

        self.model: Optional[LoadedModel] = None
        self.projected_views: Dict[str, ProjectedView] = {}
        self.model_dims: Tuple[float, float, float] = (0.0, 0.0, 0.0)
        self.current_layout: Optional[BlueprintLayout] = None
        self.rot_deg: List[int] = [0, 0, 0]
        self.custom_dims: List[CustomDimension] = []
        self.view_offsets: Dict[str, Tuple[float, float]] = {}
        self._history_undo: List[_UndoEntry] = []
        self._history_redo: List[_UndoEntry] = []
        self._last_undo_state: Optional[_UndoEntry] = None
        self._applying_undo: bool = False
        self._pending_drag_snapshot: Optional[List[CustomDimension]] = None

        self._view_cache: Dict[tuple, ProjectedView] = {}
        self._cached_dims: Dict[tuple, Tuple[float, float, float]] = {}
        self._just_loaded_model: bool = False
        self._auto_fit_guard_msg: str = ""
        self._sec_ratio: float = 0.5

        self._load_req_id: int = 0
        self._proj_req_id: int = 0
        self._current_load_worker: Optional[LoadWorker] = None
        self._current_proj_worker: Optional[ProjectWorker] = None
        self._active_workers: List[QThread] = []
        self._pending_open_path: Optional[str] = None
        self._pending_start_proj: bool = False
        self._pending_views_req: List[str] = []
        self._pending_cache_prefix: tuple = ()

        self._proj_debounce = QTimer(self)
        self._proj_debounce.setSingleShot(True)
        self._proj_debounce.setInterval(200)
        self._proj_debounce.timeout.connect(self._start_projection)

        self._autosave_timer = QTimer(self)
        self._autosave_timer.timeout.connect(self._on_autosave_tick)

        self._build_ui()
        self._apply_hotkeys()
        self._restore_ui_prefs()
        self._create_initial_tab()
        self._refresh_param_indicators()
        self._reset_undo_history()
        self.apply_app_settings(self.app_settings, save=False, force=True)

        if initial_file and os.path.isfile(initial_file):
            QTimer.singleShot(100, lambda: self.open_file(initial_file))

    def _has_running_workers(self) -> bool:
        for w in list(self._active_workers):
            try:
                if w.isRunning():
                    return True
            except RuntimeError:
                pass
        return False

    def _track_worker(self, worker: QThread):
        self._active_workers.append(worker)
        worker.finished.connect(lambda w=worker: self._release_worker(w))

    def _release_worker(self, worker: QThread):
        if worker in self._active_workers:
            self._active_workers.remove(worker)
        worker.deleteLater()
        if not self._has_running_workers():
            if self._pending_open_path:
                pth = self._pending_open_path
                self._pending_open_path = None
                QTimer.singleShot(0, lambda p=pth: self._launch_open_file(p))
            elif self._pending_start_proj:
                self._pending_start_proj = False
                QTimer.singleShot(0, self._start_projection)

    def _register_default_resets(self):
        rf = self._reset_filter
        default_views = FACTORY_PREFS["views"]
        for key, cb in self.chk_views.items():
            d_val = default_views.get(key, False)
            rf.register(cb, f"Vista {cb.text()}", lambda w=cb, v=d_val: w.setChecked(v))

        for skey, sec in self.sections.items():
            sec.btn_header.setToolTip("Clic izquierdo: expandir / colapsar sección")
            rf.register(
                sec.btn_header,
                f"Sección «{sec._title}»",
                lambda k=skey: self._reset_section_to_factory(k),
            )

        rf.register(self.cmb_standard, "Norma de proyección", lambda: self.cmb_standard.setCurrentIndex(0))
        for axis_i, axis_lbl in enumerate(("Rotación X", "Rotación Y", "Rotación Z")):
            def _reset_one_rot(i=axis_i):
                self.rot_deg[i] = 0
                self.lbl_rot_vals[i].setText("0°")
                self._schedule_projection()
            rf.register(self.lbl_rot_vals[axis_i], axis_lbl, _reset_one_rot)

        rf.register(self.chk_section, "Activar Corte A-A", lambda: self.chk_section.setChecked(False))
        rf.register(self.cmb_sec_axis, "Plano de corte", lambda: self.cmb_sec_axis.setCurrentIndex(0))
        for w_sec in (self.spn_sec_pct, self.spn_sec_mm, self.sld_sec_pos):
            rf.register(w_sec, "Posición de corte", lambda: self._on_section_pct_changed(50.0))

        rf.register(self.cmb_scale, "Escala", lambda: self.cmb_scale.setCurrentIndex(0))
        rf.register(self.cmb_paper, "Papel", lambda: self.cmb_paper.setCurrentText("A4"))
        rf.register(self.cmb_orient, "Orientación", lambda: self.cmb_orient.setCurrentIndex(0))
        rf.register(self.chk_autotile, "Auto-tiling multi-hoja", lambda: self.chk_autotile.setChecked(True))
        rf.register(self.spn_overlap, "Solape", lambda: self.spn_overlap.setValue(10.0))
        rf.register(self.spn_gap, "Separación entre vistas", lambda: self.spn_gap.setValue(18.0))
        rf.register(self.spn_cal_x, "Calibración impresora X", lambda: self.spn_cal_x.setValue(100.0))
        rf.register(self.spn_cal_y, "Calibración impresora Y", lambda: self.spn_cal_y.setValue(100.0))

        rf.register(self.cmb_tb_style, "Formato de rótulo", lambda: self.cmb_tb_style.setCurrentIndex(0))

        def _reset_line_preset():
            self.cmb_line_preset.setCurrentIndex(0)
            self._on_line_preset_changed(0)
        rf.register(self.cmb_line_preset, "Preset de grosores IRAM", _reset_line_preset)
        rf.register(self.spn_vis_w, "Aristas visibles", lambda: self.spn_vis_w.setValue(0.35))
        rf.register(self.spn_hid_w, "Aristas ocultas", lambda: self.spn_hid_w.setValue(0.18))
        rf.register(self.spn_dim_w, "Líneas de cota", lambda: self.spn_dim_w.setValue(0.22))
        rf.register(self.spn_dim_txt, "Tamaño texto cota", lambda: self.spn_dim_txt.setValue(2.6))

        rf.register(self.cmb_theme, "Tema del plano", lambda: self.cmb_theme.setCurrentIndex(0))
        rf.register(self.chk_hidden, "Líneas ocultas punteadas", lambda: self.chk_hidden.setChecked(True))
        rf.register(self.chk_grid, "Mostrar grilla técnica", lambda: self.chk_grid.setChecked(True))
        rf.register(self.spn_grid_step, "Paso de grilla", lambda: self.spn_grid_step.setValue(10.0))
        rf.register(self.chk_dims, "Cotas generales automáticas", lambda: self.chk_dims.setChecked(True))
        rf.register(self.cmb_dim_unit, "Unidad de cotas", lambda: self.cmb_dim_unit.setCurrentIndex(0))
        rf.register(self.chk_cal, "Barra de calibración 50 mm", lambda: self.chk_cal.setChecked(True))
        rf.register(self.cmb_up, "Eje vertical", lambda: self.cmb_up.setCurrentIndex(0))
        rf.register(self.cmb_units, "Unidades del archivo", lambda: self.cmb_units.setCurrentIndex(0))
        for w_cr in (self.spn_crease, self.sld_crease):
            rf.register(w_cr, "Ángulo aristas malla", lambda: self.spn_crease.setValue(25))

    def _collect_profile_prefs(self) -> Dict[str, Any]:
        return {
            "views": {k: cb.isChecked() for k, cb in self.chk_views.items()},
            "standard": self.cmb_standard.currentIndex(),
            "scale": self.cmb_scale.currentIndex(),
            "paper_name": self.cmb_paper.currentText(),
            "orient": self.cmb_orient.currentIndex(),
            "auto_tile": self.chk_autotile.isChecked(),
            "overlap": float(self.spn_overlap.value()),
            "gap": float(self.spn_gap.value()),
            "cal_x": float(self.spn_cal_x.value()),
            "cal_y": float(self.spn_cal_y.value()),
            "tb_style": self.cmb_tb_style.currentIndex(),
            "sec_active": self.chk_section.isChecked(),
            "sec_axis": self.cmb_sec_axis.currentIndex(),
            "sec_pos": round(self._sec_ratio * 100.0, 2),
            "theme": self.cmb_theme.currentIndex(),
            "grid_step": float(self.spn_grid_step.value()),
            "show_grid": self.chk_grid.isChecked(),
            "show_hidden": self.chk_hidden.isChecked(),
            "show_dims": self.chk_dims.isChecked(),
            "dim_unit": self.cmb_dim_unit.currentIndex(),
            "show_cal": self.chk_cal.isChecked(),
            "up_axis": self.cmb_up.currentIndex(),
            "units": self.cmb_units.currentIndex(),
            "crease": int(self.sld_crease.value()),
            "line_preset": self.cmb_line_preset.currentIndex(),
            "vis_w": float(self.spn_vis_w.value()),
            "hid_w": float(self.spn_hid_w.value()),
            "dim_w": float(self.spn_dim_w.value()),
            "dim_txt": float(self.spn_dim_txt.value()),
        }

    def _apply_prefs_dict(self, prefs: Dict[str, Any], include_ui_flags: bool = False):
        if not prefs:
            prefs = copy.deepcopy(FACTORY_PREFS)
        widgets = [
            *self.chk_views.values(),
            self.cmb_standard, self.cmb_scale, self.cmb_paper, self.cmb_orient,
            self.chk_autotile, self.spn_overlap, self.spn_gap,
            self.chk_section, self.cmb_sec_axis, self.sld_sec_pos, self.spn_sec_pct, self.spn_sec_mm,
            self.cmb_tb_style,
            self.cmb_theme, self.spn_grid_step, self.chk_grid, self.chk_hidden,
            self.chk_dims, self.cmb_dim_unit, self.chk_cal,
            self.cmb_up, self.cmb_units, self.sld_crease, self.spn_crease,
            self.cmb_line_preset, self.spn_vis_w, self.spn_hid_w,
            self.spn_dim_w, self.spn_dim_txt, self.spn_cal_x, self.spn_cal_y,
        ]
        if include_ui_flags:
            widgets.extend([self.btn_hud, self.btn_mode_mosaic])
        for w in widgets:
            w.blockSignals(True)
        try:
            saved_views = prefs.get("views", {})
            for k, cb in self.chk_views.items():
                cb.setChecked(bool(saved_views.get(k, FACTORY_PREFS["views"].get(k, False))))
            self.cmb_standard.setCurrentIndex(int(prefs.get("standard", 0)))
            self.cmb_scale.setCurrentIndex(int(prefs.get("scale", 0)))
            saved_paper = prefs.get("paper_name", "A4")
            p_idx = self.cmb_paper.findText(str(saved_paper))
            self.cmb_paper.setCurrentIndex(p_idx if p_idx >= 0 else self.cmb_paper.findText("A4"))
            self.cmb_orient.setCurrentIndex(int(prefs.get("orient", 0)))
            self.chk_autotile.setChecked(bool(prefs.get("auto_tile", True)))
            self.spn_overlap.setValue(float(prefs.get("overlap", 10.0)))
            self.spn_gap.setValue(float(prefs.get("gap", 18.0)))
            self.chk_section.setChecked(bool(prefs.get("sec_active", False)))
            self.cmb_sec_axis.setCurrentIndex(int(prefs.get("sec_axis", 0)))
            sec_pct_v = max(1.0, min(99.0, float(prefs.get("sec_pos", 50.0))))
            self._sec_ratio = sec_pct_v / 100.0
            self.sld_sec_pos.setValue(int(round(sec_pct_v)))
            self.spn_sec_pct.setValue(sec_pct_v)
            tb_idx = int(prefs.get("tb_style", 1 if self.title_block.style == "iram" else 0))
            self.cmb_tb_style.setCurrentIndex(tb_idx)
            self.title_block.style = "iram" if tb_idx == 1 else "compact"
            self.cmb_theme.setCurrentIndex(int(prefs.get("theme", 0)))
            self.spn_grid_step.setValue(float(prefs.get("grid_step", 10.0)))
            self.chk_grid.setChecked(bool(prefs.get("show_grid", True)))
            self.chk_hidden.setChecked(bool(prefs.get("show_hidden", True)))
            self.chk_dims.setChecked(bool(prefs.get("show_dims", True)))
            self.cmb_dim_unit.setCurrentIndex(int(prefs.get("dim_unit", 0)))
            self.chk_cal.setChecked(bool(prefs.get("show_cal", True)))
            if include_ui_flags:
                hud_on = bool(prefs.get("show_hud", False))
                self.btn_hud.setChecked(hud_on)
                self.canvas.set_show_hud(hud_on)
                mosaic_on = bool(prefs.get("mosaic_mode", True))
                self.btn_mode_mosaic.setChecked(mosaic_on)
                self.btn_mode_mosaic.setText("Vista: Mosaico" if mosaic_on else "Vista: Hoja individual")
                self.canvas.mosaic_mode = mosaic_on
            self.cmb_up.setCurrentIndex(int(prefs.get("up_axis", 0)))
            self.cmb_units.setCurrentIndex(int(prefs.get("units", 0)))
            crease_v = int(prefs.get("crease", 25))
            self.sld_crease.setValue(crease_v)
            self.spn_crease.setValue(crease_v)
            self.cmb_line_preset.setCurrentIndex(int(prefs.get("line_preset", 0)))
            self.spn_vis_w.setValue(float(prefs.get("vis_w", 0.35)))
            self.spn_hid_w.setValue(float(prefs.get("hid_w", 0.18)))
            self.spn_dim_w.setValue(float(prefs.get("dim_w", 0.22)))
            self.spn_dim_txt.setValue(float(prefs.get("dim_txt", 2.6)))
            self.spn_cal_x.setValue(float(prefs.get("cal_x", 100.0)))
            self.spn_cal_y.setValue(float(prefs.get("cal_y", 100.0)))
        finally:
            for w in widgets:
                w.blockSignals(False)
        self._update_section_label()

    def _save_all_prefs(self):
        self.app_cfg["log_level"] = get_log_level()
        self.app_cfg["title_block"] = dataclasses.asdict(self.title_block)
        self.app_cfg["ui_light_mode"] = self.ui_light_mode
        self.app_cfg["sidebar_visible"] = self.sidebar_visible
        self.app_cfg["last_dir"] = self.last_dir if self.app_settings.get("remember_last_dir", True) else ""
        self.app_cfg["app_settings"] = dict(self.app_settings)
        self.app_cfg.pop("profiles", None)
        self.app_cfg.pop("active_profile", None)
        self.app_cfg["window_maximized"] = self.isMaximized()
        if not self.isMaximized():
            self.app_cfg["window_size"] = [self.width(), self.height()]
        self.app_cfg["sections_expanded"] = {k: sec.is_expanded() for k, sec in self.sections.items()}
        self.app_cfg["hotkeys"] = dict(self._hotkeys)
        p = self._collect_profile_prefs()
        p["show_hud"] = self.btn_hud.isChecked()
        p["mosaic_mode"] = self.btn_mode_mosaic.isChecked()
        self.app_cfg["prefs"] = p
        save_app_config(self.app_cfg)

    def _work_default_prefs(self) -> Dict[str, Any]:
        p = copy.deepcopy(FACTORY_PREFS)
        s = self.app_settings
        p["standard"] = int(s.get("default_standard", 0))
        p["paper_name"] = str(s.get("default_paper", "A4"))
        p["dim_unit"] = int(s.get("default_dim_unit", 0))
        p["tb_style"] = int(s.get("default_tb_style", 0))
        p["cal_x"] = float(s.get("default_cal_x", 100.0))
        p["cal_y"] = float(s.get("default_cal_y", 100.0))
        return p

    def _restore_ui_prefs(self):
        # Window size / maximized
        if self.app_settings.get("remember_window", True):
            ws = self.app_cfg.get("window_size")
            if isinstance(ws, list) and len(ws) == 2:
                self.resize(max(900, int(ws[0])), max(600, int(ws[1])))
            if self.app_cfg.get("window_maximized", False):
                self.showMaximized()

        # Sidebar visibility
        self._apply_sidebar_visibility()

        prefs = self.app_cfg.get("prefs", {})
        if not prefs:
            self._apply_prefs_dict(self._work_default_prefs(), include_ui_flags=False)
            return
        self._apply_prefs_dict(prefs, include_ui_flags=True)

    def closeEvent(self, event):
        if self.app_settings.get("confirm_close_with_dims", False) and self.isVisible():
            has_dims = bool(self.custom_dims) or any(bool(t.custom_dims) for t in self._tabs)
            if has_dims:
                ans = QMessageBox.question(
                    self,
                    "Cotas manuales cargadas",
                    "Tenés cotas manuales en el proyecto.\n¿Seguro que querés cerrar Cota3D?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No,
                )
                if ans != QMessageBox.Yes:
                    event.ignore()
                    return
        self._save_active_tab_state()
        self._save_all_prefs()
        if self._current_load_worker is not None:
            self._current_load_worker.cancel()
        if self._current_proj_worker is not None:
            self._current_proj_worker.cancel()
        for w in list(self._active_workers):
            if hasattr(w, "cancel"):
                w.cancel()
            w.wait(1500)
        super().closeEvent(event)

    def _add_section(self, parent_layout: QVBoxLayout, key: str, title: str, default_expanded: bool = True) -> CollapsibleSection:
        saved_states = self.app_cfg.get("sections_expanded", {})
        exp = bool(saved_states.get(key, default_expanded))
        sec = CollapsibleSection(key, title, expanded=exp)
        sec.toggled.connect(lambda _k, _e: self._save_all_prefs())
        self.sections[key] = sec
        parent_layout.addWidget(sec)
        return sec

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root_lay = QVBoxLayout(central)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # --- Friendly Option A Top Bar (Logo + Abrir + File Pill/Badge | Imprimir + Exportar | Tema + ?) ---
        toolbar_frame = QFrame()
        toolbar_frame.setObjectName("topToolbar")
        top_bar = QHBoxLayout(toolbar_frame)
        top_bar.setContentsMargins(12, 7, 12, 7)
        top_bar.setSpacing(8)

        if os.path.isfile(LOGO_PNG_PATH):
            lbl_top_logo = QLabel()
            lbl_top_logo.setFixedSize(26, 26)
            pm_top = QPixmap(LOGO_PNG_PATH).scaled(26, 26, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            lbl_top_logo.setPixmap(pm_top)
            lbl_top_logo.setToolTip("Cota3D — Planos Técnicos 1:1")
            top_bar.addWidget(lbl_top_logo)

        self.btn_open = QPushButton("Abrir")
        self.btn_open.setObjectName("primaryBtn")
        self.btn_open.setToolTip("Abrir modelo 3D (.STEP, .STL, .OBJ, .3MF, .GLB, .KN5)")
        self.btn_open.clicked.connect(self._on_open_dialog)
        top_bar.addWidget(self.btn_open)

        self.btn_file_pill = QPushButton("Ningún modelo cargado")
        self.btn_file_pill.setObjectName("filePillBtn")
        self.btn_file_pill.setCursor(Qt.PointingHandCursor)
        self.btn_file_pill.setMaximumWidth(420)
        self.btn_file_pill.setToolTip("Hacé clic para abrir o cambiar de modelo 3D")
        self.btn_file_pill.clicked.connect(self._on_open_dialog)
        top_bar.addWidget(self.btn_file_pill)

        self.lbl_file_badge = QLabel("")
        self.lbl_file_badge.setObjectName("fileKindBadge")
        self.lbl_file_badge.hide()
        top_bar.addWidget(self.lbl_file_badge)

        top_bar.addStretch(1)

        # Save Per-Tab Project Button (.cota3d)
        self.btn_save = QPushButton("Guardar  ▾")
        self.btn_save.setObjectName("exportDropBtn")
        self.btn_save.setCursor(Qt.PointingHandCursor)
        self.btn_save.setEnabled(False)
        self.btn_save.setToolTip("Guardar proyecto de la pestaña actual (.cota3d) (Ctrl+S)")
        save_menu = QMenu(self.btn_save)
        self.act_save_proj = QAction("Guardar proyecto (.cota3d)", self)
        self.act_save_proj.triggered.connect(self._on_save_project)
        save_menu.addAction(self.act_save_proj)
        self.act_save_proj_as = QAction("Guardar proyecto como...", self)
        self.act_save_proj_as.triggered.connect(self._on_save_project_as)
        save_menu.addAction(self.act_save_proj_as)
        self.btn_save.setMenu(save_menu)
        top_bar.addWidget(self.btn_save)

        # Direct Native Print Button
        self.btn_print = QPushButton("Imprimir")
        self.btn_print.setEnabled(False)
        self.btn_print.setToolTip("Imprimir directamente en escala exacta 1:1 (Ctrl+P)")
        self.btn_print.clicked.connect(self._on_print_dialog)
        top_bar.addWidget(self.btn_print)

        # Clean Dropdown Export Button (same clean geometry as Abrir)
        self.btn_export = QPushButton("Exportar  ▾")
        self.btn_export.setObjectName("exportDropBtn")
        self.btn_export.setCursor(Qt.PointingHandCursor)
        self.btn_export.setEnabled(False)

        export_menu = QMenu(self.btn_export)
        act_pdf = QAction("PDF Vectorial 1:1 (Recomendado)", self)
        act_pdf.triggered.connect(self._on_export_pdf)
        export_menu.addAction(act_pdf)

        act_png300 = QAction("PNG 300 DPI (Impresión)", self)
        act_png300.triggered.connect(lambda: self._on_export_png(300))
        export_menu.addAction(act_png300)

        act_png150 = QAction("PNG 150 DPI (Rápido / Vista)", self)
        act_png150.triggered.connect(lambda: self._on_export_png(150))
        export_menu.addAction(act_png150)

        export_menu.addSeparator()
        act_svg = QAction("SVG Vectorial (Hoja actual)", self)
        act_svg.triggered.connect(self._on_export_svg)
        export_menu.addAction(act_svg)

        self.btn_export.setMenu(export_menu)
        top_bar.addWidget(self.btn_export)

        sep_top = QFrame()
        sep_top.setObjectName("topSep")
        sep_top.setFixedSize(1, 20)
        top_bar.addWidget(sep_top)

        self.btn_ui_theme = QPushButton("☀")
        self.btn_ui_theme.setObjectName("iconTopBtn")
        self.btn_ui_theme.setFixedSize(28, 28)
        self.btn_ui_theme.setCursor(Qt.PointingHandCursor)
        self.btn_ui_theme.setToolTip("Cambiar a modo claro")
        self.btn_ui_theme.clicked.connect(self._toggle_ui_theme)
        top_bar.addWidget(self.btn_ui_theme)

        self.btn_settings = QPushButton("⚙")
        self.btn_settings.setObjectName("iconTopBtn")
        self.btn_settings.setFixedSize(28, 28)
        self.btn_settings.setCursor(Qt.PointingHandCursor)
        self.btn_settings.setToolTip("Ajustes y Configuración (Ctrl+,)")
        self.btn_settings.clicked.connect(lambda: self._on_settings(0))
        top_bar.addWidget(self.btn_settings)

        self.btn_about = QPushButton("?")
        self.btn_about.setObjectName("iconTopBtn")
        self.btn_about.setFixedSize(28, 28)
        self.btn_about.setCursor(Qt.PointingHandCursor)
        self.btn_about.setToolTip("Guía de ayuda y Acerca de Cota3D (F1)")
        self.btn_about.clicked.connect(self._on_about)
        top_bar.addWidget(self.btn_about)

        root_lay.addWidget(toolbar_frame)

        # --- Main Workspace: [Edge Expand Strip] | [Collapsible Sidebar] | [Preview] ---
        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)
        root_lay.addLayout(body_row, 1)

        # Slim edge handle built into left border (visible when sidebar is collapsed)
        self.btn_edge_expand = QPushButton("")
        self.btn_edge_expand.setObjectName("edgeExpandBtn")
        self.btn_edge_expand.setFixedWidth(18)
        self.btn_edge_expand.setIconSize(QSize(13, 13))
        self.btn_edge_expand.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.btn_edge_expand.setToolTip("Mostrar panel lateral (Ctrl+B)")
        self.btn_edge_expand.setCursor(Qt.PointingHandCursor)
        self.btn_edge_expand.clicked.connect(self._toggle_sidebar)
        body_row.addWidget(self.btn_edge_expand)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)
        body_row.addWidget(splitter, 1)

        # Left Sidebar Wrapper (Header with built-in collapse button + Scrollable flat sections)
        self.sidebar_panel = QWidget()
        self.sidebar_panel.setMinimumWidth(295)
        self.sidebar_panel.setMaximumWidth(370)
        sb_outer = QVBoxLayout(self.sidebar_panel)
        sb_outer.setContentsMargins(0, 0, 0, 0)
        sb_outer.setSpacing(0)

        sb_hdr = QFrame()
        sb_hdr.setObjectName("sidebarHeaderBar")
        sb_hdr_lay = QHBoxLayout(sb_hdr)
        sb_hdr_lay.setContentsMargins(12, 5, 6, 5)
        self.lbl_sidebar_hdr = QLabel("PROPIEDADES")
        self.lbl_sidebar_hdr.setStyleSheet("font-size: 11px; font-weight: 700; letter-spacing: 0.8px; color: #7c8594;")
        sb_hdr_lay.addWidget(self.lbl_sidebar_hdr, 1)

        self.btn_search_params = QPushButton("")
        self.btn_search_params.setObjectName("iconFlatBtn")
        self.btn_search_params.setFixedSize(26, 26)
        self.btn_search_params.setIconSize(QSize(15, 15))
        self.btn_search_params.setToolTip("Buscar propiedad en el panel (Ctrl+F)")
        self.btn_search_params.setCursor(Qt.PointingHandCursor)
        self.btn_search_params.clicked.connect(self._on_search_params)
        sb_hdr_lay.addWidget(self.btn_search_params)

        self.btn_reset_all_params = QPushButton("")
        self.btn_reset_all_params.setObjectName("iconFlatBtn")
        self.btn_reset_all_params.setFixedSize(26, 26)
        self.btn_reset_all_params.setIconSize(QSize(15, 15))
        self.btn_reset_all_params.setToolTip("Restaurar todos los parámetros a valores de fábrica")
        self.btn_reset_all_params.setCursor(Qt.PointingHandCursor)
        self.btn_reset_all_params.setEnabled(False)
        self.btn_reset_all_params.clicked.connect(self._on_reset_all_to_factory)
        sb_hdr_lay.addWidget(self.btn_reset_all_params)

        self.btn_collapse_sb = QPushButton("")
        self.btn_collapse_sb.setObjectName("iconFlatBtn")
        self.btn_collapse_sb.setFixedSize(26, 26)
        self.btn_collapse_sb.setIconSize(QSize(15, 15))
        self.btn_collapse_sb.setToolTip("Ocultar panel lateral (Ctrl+B)")
        self.btn_collapse_sb.setCursor(Qt.PointingHandCursor)
        self.btn_collapse_sb.clicked.connect(self._toggle_sidebar)
        sb_hdr_lay.addWidget(self.btn_collapse_sb)
        sb_outer.addWidget(sb_hdr)

        self.sidebar_scroll = QScrollArea()
        self.sidebar_scroll.setObjectName("sidebarScroll")
        self.sidebar_scroll.setWidgetResizable(True)
        self.sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        ctrl_container = QWidget()
        ctrl_container.setObjectName("sidebarContainer")
        ctrl_lay = QVBoxLayout(ctrl_container)
        ctrl_lay.setContentsMargins(0, 0, 0, 12)
        ctrl_lay.setSpacing(0)
        sb_outer.addWidget(self.sidebar_scroll, 1)
        scroll = self.sidebar_scroll

        # 1) Parts Checklist (Collapsible)
        sec_parts = self._add_section(ctrl_lay, "parts", "Piezas / Cuerpos del Modelo", default_expanded=True)
        self.lbl_dims = QLabel("Dimensiones: —")
        sec_parts.content_layout.addWidget(self.lbl_dims)

        self.list_parts = QListWidget()
        self.list_parts.setMaximumHeight(96)
        self.list_parts.itemChanged.connect(self._on_part_toggled)
        sec_parts.content_layout.addWidget(self.list_parts)

        row_pbtns = QHBoxLayout()
        btn_all = QPushButton("Todas")
        btn_all.clicked.connect(lambda: self._set_all_parts(True))
        btn_none = QPushButton("Ninguna")
        btn_none.clicked.connect(lambda: self._set_all_parts(False))
        row_pbtns.addWidget(btn_all)
        row_pbtns.addWidget(btn_none)
        sec_parts.content_layout.addLayout(row_pbtns)

        # 2) Orthographic Views (Collapsible)
        sec_views = self._add_section(ctrl_lay, "views", "Vistas Ortográficas", default_expanded=True)
        lay_views = QGridLayout()
        self.chk_views: Dict[str, QCheckBox] = {}
        view_defs = [
            ("top", "Planta (Top)", True, 0, 0),
            ("front", "Frente (Front)", True, 0, 1),
            ("right", "Perfil Der.", True, 1, 0),
            ("left", "Perfil Izq.", False, 1, 1),
            ("bottom", "Inferior", False, 2, 0),
            ("back", "Posterior", False, 2, 1),
            ("iso", "Isométrica", True, 3, 0),
            ("cavalier", "Caballera (45°)", False, 3, 1),
        ]
        for key, label, checked, r, c in view_defs:
            cb = QCheckBox(label)
            cb.setChecked(checked)
            cb.stateChanged.connect(self._on_projection_param_changed)
            self.chk_views[key] = cb
            self._bind_check_param(
                "views", lay_views, r, c, 1, cb,
                f"view_{key}", f"Vista {label}", checked, is_view_key=key,
            )

        self.cmb_standard = QComboBox()
        self.cmb_standard.addItems(["ISO (1er Diedro / IRAM)", "ANSI (3er Diedro)"])
        self.cmb_standard.currentIndexChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "views", lay_views, 4, QLabel("Norma:"), self.cmb_standard,
            "standard", "Norma de proyección",
            lambda: self.cmb_standard.currentIndex(),
            lambda v: self.cmb_standard.setCurrentIndex(int(v)),
            FACTORY_PREFS["standard"],
        )
        sec_views.content_layout.addLayout(lay_views)

        # 3) Model Rotation (Collapsible)
        sec_rot = self._add_section(ctrl_lay, "rotation", "Rotación del Modelo (±90°)", default_expanded=False)
        lay_rot = QGridLayout()
        self.lbl_rot_vals: List[QLabel] = []
        self._rot_name_labels = []
        self._rot_reset_btns = []
        for axis_i, axis_name in enumerate(("Eje X:", "Eje Y:", "Eje Z:")):
            lbl_ax = QLabel(axis_name)
            self._rot_name_labels.append(lbl_ax)
            lay_rot.addWidget(lbl_ax, axis_i, 0)
            btn_m = QPushButton("-90°")
            btn_m.setFixedWidth(48)
            btn_m.clicked.connect(lambda _=False, a=axis_i: self._rotate_axis(a, -90))
            lay_rot.addWidget(btn_m, axis_i, 1)

            lbl_v = QLabel("0°")
            lbl_v.setAlignment(Qt.AlignCenter)
            lbl_v.setStyleSheet("font-weight: 600;")
            self.lbl_rot_vals.append(lbl_v)
            lay_rot.addWidget(lbl_v, axis_i, 2)

            btn_p = QPushButton("+90°")
            btn_p.setFixedWidth(48)
            btn_p.clicked.connect(lambda _=False, a=axis_i: self._rotate_axis(a, 90))
            lay_rot.addWidget(btn_p, axis_i, 3)

            rbtn = self._make_reset_btn(f"rot_{axis_i}", f"Rotación {axis_name.rstrip(':')}")
            rbtn.clicked.connect(lambda _=False, a=axis_i: self._reset_single_rot(a))
            self._rot_reset_btns.append(rbtn)
            lay_rot.addWidget(rbtn, axis_i, 4)

        btn_rot_reset = QPushButton("↺ Resetear rotación (0°)")
        btn_rot_reset.clicked.connect(self._reset_rotation)
        lay_rot.addWidget(btn_rot_reset, 3, 0, 1, 5)
        sec_rot.content_layout.addLayout(lay_rot)

        # 4) Cross-Section / Cut Plane (Collapsible)
        sec_cut = self._add_section(ctrl_lay, "section", "Corte / Sección (A-A)", default_expanded=False)
        lay_sec = QGridLayout()
        self.chk_section = QCheckBox("Activar Corte A-A")
        self.chk_section.setChecked(False)
        self.chk_section.stateChanged.connect(self._on_section_changed)
        self._bind_check_param(
            "section", lay_sec, 0, 0, 2, self.chk_section,
            "sec_active", "Activar Corte A-A", FACTORY_PREFS["sec_active"],
            setter_override=lambda v: self.chk_section.setChecked(bool(v)),
        )

        self.cmb_sec_axis = QComboBox()
        self.cmb_sec_axis.addItems(["Plano Z (Horizontal)", "Plano X (Transversal)", "Plano Y (Longitudinal)"])
        self.cmb_sec_axis.currentIndexChanged.connect(self._on_section_changed)
        self._bind_grid_param(
            "section", lay_sec, 1, QLabel("Plano:"), self.cmb_sec_axis,
            "sec_axis", "Plano de corte",
            lambda: self.cmb_sec_axis.currentIndex(),
            lambda v: self.cmb_sec_axis.setCurrentIndex(int(v)),
            FACTORY_PREFS["sec_axis"],
        )

        self.lbl_sec_pos = QLabel("Posición (Z):")
        self.spn_sec_pct = QDoubleSpinBox()
        self.spn_sec_pct.setRange(1.0, 99.0)
        self.spn_sec_pct.setDecimals(1)
        self.spn_sec_pct.setSingleStep(1.0)
        self.spn_sec_pct.setSuffix(" %")
        self.spn_sec_pct.setValue(50.0)
        self.spn_sec_pct.setKeyboardTracking(False)
        self.spn_sec_pct.setToolTip("Posición exacta del plano de corte en porcentaje (1–99%)")
        self.spn_sec_pct.valueChanged.connect(self._on_section_pct_changed)

        self.spn_sec_mm = QDoubleSpinBox()
        self.spn_sec_mm.setRange(0.0, 100000.0)
        self.spn_sec_mm.setDecimals(2)
        self.spn_sec_mm.setSingleStep(0.5)
        self.spn_sec_mm.setSuffix(" mm")
        self.spn_sec_mm.setValue(0.0)
        self.spn_sec_mm.setEnabled(False)
        self.spn_sec_mm.setKeyboardTracking(False)
        self.spn_sec_mm.setToolTip("Posición exacta del plano de corte en milímetros")
        self.spn_sec_mm.valueChanged.connect(self._on_section_mm_changed)

        rbtn_sec_pos = self._make_reset_btn("sec_pos", "Posición de corte")
        rbtn_sec_pos.clicked.connect(lambda: self._reset_single_param("sec_pos"))
        self._register_binding(
            "section", "sec_pos", self.lbl_sec_pos, rbtn_sec_pos,
            lambda: round(self._sec_ratio * 100.0, 2),
            lambda v: self._on_section_pct_changed(float(v)),
            FACTORY_PREFS["sec_pos"], "Posición de corte",
        )

        row_sec_pos = QHBoxLayout()
        row_sec_pos.setSpacing(4)
        row_sec_pos.addWidget(self.lbl_sec_pos)
        row_sec_pos.addWidget(rbtn_sec_pos)
        row_sec_pos.addWidget(self.spn_sec_pct, 1)
        row_sec_pos.addWidget(self.spn_sec_mm, 1)
        lay_sec.addLayout(row_sec_pos, 2, 0, 1, 2)

        self.sld_sec_pos = QSlider(Qt.Horizontal)
        self.sld_sec_pos.setRange(1, 99)
        self.sld_sec_pos.setValue(50)
        self.sld_sec_pos.valueChanged.connect(self._on_section_slider_changed)
        lay_sec.addWidget(self.sld_sec_pos, 3, 0, 1, 2)
        sec_cut.content_layout.addLayout(lay_sec)

        # 5) Scale, Paper & Auto-Tiling (Collapsible)
        sec_page = self._add_section(ctrl_lay, "page", "Escala, Hoja y Auto-Tiling", default_expanded=True)
        lay_page = QGridLayout()

        self.cmb_scale = QComboBox()
        self.cmb_scale.addItems([
            "1:1 (Real)", "1:2 (50%)", "1:5 (20%)", "1:10 (10%)", "1:20 (5%)",
            "2:1 (200%)", "Ajustar a 1 hoja",
        ])
        self.cmb_scale.currentIndexChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "page", lay_page, 0, QLabel("Escala:"), self.cmb_scale,
            "scale", "Escala",
            lambda: self.cmb_scale.currentIndex(),
            lambda v: self.cmb_scale.setCurrentIndex(int(v)),
            FACTORY_PREFS["scale"],
        )

        self.cmb_paper = QComboBox()
        self.cmb_paper.addItems(list(PAPER_SIZES_MM.keys()))
        self.cmb_paper.setCurrentText("A4")
        self.cmb_paper.currentIndexChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "page", lay_page, 1, QLabel("Papel:"), self.cmb_paper,
            "paper_name", "Papel",
            lambda: self.cmb_paper.currentText(),
            lambda v: self.cmb_paper.setCurrentText(str(v)),
            FACTORY_PREFS["paper_name"],
        )

        self.cmb_orient = QComboBox()
        self.cmb_orient.addItems(["Auto", "Vertical", "Horizontal"])
        self.cmb_orient.currentIndexChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "page", lay_page, 2, QLabel("Orientación:"), self.cmb_orient,
            "orient", "Orientación",
            lambda: self.cmb_orient.currentIndex(),
            lambda v: self.cmb_orient.setCurrentIndex(int(v)),
            FACTORY_PREFS["orient"],
        )

        self.chk_autotile = QCheckBox("Auto-tiling multi-hoja")
        self.chk_autotile.setChecked(True)
        self.chk_autotile.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "page", lay_page, 3, 0, 2, self.chk_autotile,
            "auto_tile", "Auto-tiling multi-hoja", FACTORY_PREFS["auto_tile"],
        )

        self.spn_overlap = QDoubleSpinBox()
        self.spn_overlap.setRange(0.0, 30.0)
        self.spn_overlap.setValue(10.0)
        self.spn_overlap.setSingleStep(2.0)
        self.spn_overlap.valueChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "page", lay_page, 4, QLabel("Solape (mm):"), self.spn_overlap,
            "overlap", "Solape",
            lambda: float(self.spn_overlap.value()),
            lambda v: self.spn_overlap.setValue(float(v)),
            FACTORY_PREFS["overlap"],
        )

        self.spn_gap = QDoubleSpinBox()
        self.spn_gap.setRange(8.0, 60.0)
        self.spn_gap.setValue(18.0)
        self.spn_gap.setSingleStep(2.0)
        self.spn_gap.valueChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "page", lay_page, 5, QLabel("Separación vistas:"), self.spn_gap,
            "gap", "Separación entre vistas",
            lambda: float(self.spn_gap.value()),
            lambda v: self.spn_gap.setValue(float(v)),
            FACTORY_PREFS["gap"],
        )

        self.spn_cal_x = QDoubleSpinBox()
        self.spn_cal_x.setRange(90.0, 110.0)
        self.spn_cal_x.setDecimals(2)
        self.spn_cal_x.setSingleStep(0.1)
        self.spn_cal_x.setSuffix(" %")
        self.spn_cal_x.setValue(100.0)
        self.spn_cal_x.valueChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "page", lay_page, 6, QLabel("Calib. impresora X:"), self.spn_cal_x,
            "cal_x", "Calibración impresora X",
            lambda: float(self.spn_cal_x.value()),
            lambda v: self.spn_cal_x.setValue(float(v)),
            FACTORY_PREFS["cal_x"],
        )

        self.spn_cal_y = QDoubleSpinBox()
        self.spn_cal_y.setRange(90.0, 110.0)
        self.spn_cal_y.setDecimals(2)
        self.spn_cal_y.setSingleStep(0.1)
        self.spn_cal_y.setSuffix(" %")
        self.spn_cal_y.setValue(100.0)
        self.spn_cal_y.valueChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "page", lay_page, 7, QLabel("Calib. impresora Y:"), self.spn_cal_y,
            "cal_y", "Calibración impresora Y",
            lambda: float(self.spn_cal_y.value()),
            lambda v: self.spn_cal_y.setValue(float(v)),
            FACTORY_PREFS["cal_y"],
        )

        self.btn_cal_help = QPushButton("Calibrar con regla (50 mm)...")
        self.btn_cal_help.clicked.connect(self._on_calibrate_printer)
        lay_page.addWidget(self.btn_cal_help, 8, 0, 1, 2)
        sec_page.content_layout.addLayout(lay_page)

        # 6) Title Block IRAM 4508 (Collapsible)
        sec_tb = self._add_section(ctrl_lay, "title_block", "Rótulo Técnico (IRAM 4508)", default_expanded=False)
        lay_tb = QGridLayout()
        self.cmb_tb_style = QComboBox()
        self.cmb_tb_style.addItems(["Compacto (14 mm)", "Técnico IRAM (22 mm)"])
        self.cmb_tb_style.setCurrentIndex(1 if self.title_block.style == "iram" else 0)
        self.cmb_tb_style.currentIndexChanged.connect(self._on_tb_style_changed)
        self._bind_grid_param(
            "title_block", lay_tb, 0, QLabel("Formato:"), self.cmb_tb_style,
            "tb_style", "Formato de rótulo",
            lambda: self.cmb_tb_style.currentIndex(),
            lambda v: self.cmb_tb_style.setCurrentIndex(int(v)),
            FACTORY_PREFS["tb_style"],
        )

        self.btn_edit_tb = QPushButton("✏️ Editar datos del rótulo...")
        self.btn_edit_tb.clicked.connect(self._on_edit_title_block)
        lay_tb.addWidget(self.btn_edit_tb, 1, 0, 1, 2)
        sec_tb.content_layout.addLayout(lay_tb)

        # 7) Line Weights IRAM 4502 (Collapsible)
        sec_lines = self._add_section(ctrl_lay, "lines", "Grosores Técnicos (IRAM 4502)", default_expanded=False)
        lay_lines = QGridLayout()

        self.cmb_line_preset = QComboBox()
        self.cmb_line_preset.addItems([
            "Estándar IRAM (0.35 / 0.18 / 0.22)",
            "Fino técnico (0.25 / 0.13 / 0.15)",
            "Grueso / Póster (0.50 / 0.25 / 0.30)",
            "Personalizado",
        ])
        self.cmb_line_preset.currentIndexChanged.connect(self._on_line_preset_changed)

        def _set_line_preset(v):
            idx_p = int(v)
            self.cmb_line_preset.setCurrentIndex(idx_p)
            self._on_line_preset_changed(idx_p)

        self._bind_grid_param(
            "lines", lay_lines, 0, QLabel("Preset:"), self.cmb_line_preset,
            "line_preset", "Preset de grosores IRAM",
            lambda: self.cmb_line_preset.currentIndex(),
            _set_line_preset,
            FACTORY_PREFS["line_preset"],
        )

        self.spn_vis_w = QDoubleSpinBox()
        self.spn_vis_w.setRange(0.10, 1.20)
        self.spn_vis_w.setSingleStep(0.05)
        self.spn_vis_w.setValue(0.35)
        self.spn_vis_w.valueChanged.connect(self._on_manual_line_changed)
        self._bind_grid_param(
            "lines", lay_lines, 1, QLabel("Aristas visibles (mm):"), self.spn_vis_w,
            "vis_w", "Aristas visibles",
            lambda: float(self.spn_vis_w.value()),
            lambda v: self.spn_vis_w.setValue(float(v)),
            FACTORY_PREFS["vis_w"],
        )

        self.spn_hid_w = QDoubleSpinBox()
        self.spn_hid_w.setRange(0.08, 0.80)
        self.spn_hid_w.setSingleStep(0.03)
        self.spn_hid_w.setValue(0.18)
        self.spn_hid_w.valueChanged.connect(self._on_manual_line_changed)
        self._bind_grid_param(
            "lines", lay_lines, 2, QLabel("Aristas ocultas (mm):"), self.spn_hid_w,
            "hid_w", "Aristas ocultas",
            lambda: float(self.spn_hid_w.value()),
            lambda v: self.spn_hid_w.setValue(float(v)),
            FACTORY_PREFS["hid_w"],
        )

        self.spn_dim_w = QDoubleSpinBox()
        self.spn_dim_w.setRange(0.08, 0.80)
        self.spn_dim_w.setSingleStep(0.04)
        self.spn_dim_w.setValue(0.22)
        self.spn_dim_w.valueChanged.connect(self._on_manual_line_changed)
        self._bind_grid_param(
            "lines", lay_lines, 3, QLabel("Líneas de cota (mm):"), self.spn_dim_w,
            "dim_w", "Líneas de cota",
            lambda: float(self.spn_dim_w.value()),
            lambda v: self.spn_dim_w.setValue(float(v)),
            FACTORY_PREFS["dim_w"],
        )

        self.spn_dim_txt = QDoubleSpinBox()
        self.spn_dim_txt.setRange(1.5, 6.0)
        self.spn_dim_txt.setSingleStep(0.2)
        self.spn_dim_txt.setValue(2.6)
        self.spn_dim_txt.valueChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "lines", lay_lines, 4, QLabel("Texto cotas (mm):"), self.spn_dim_txt,
            "dim_txt", "Tamaño texto cota",
            lambda: float(self.spn_dim_txt.value()),
            lambda v: self.spn_dim_txt.setValue(float(v)),
            FACTORY_PREFS["dim_txt"],
        )
        sec_lines.content_layout.addLayout(lay_lines)

        # 8) Style, Adjustable Grid & Geometry (Collapsible)
        sec_style = self._add_section(ctrl_lay, "style", "Estilo, Grilla y Geometría", default_expanded=True)
        lay_style = QGridLayout()

        self.cmb_theme = QComboBox()
        self.cmb_theme.addItems(["Blanco Técnico (impresión)", "Blueprint Clásico (azul)", "CAD Oscuro"])
        self.cmb_theme.currentIndexChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "style", lay_style, 0, QLabel("Tema plano:"), self.cmb_theme,
            "theme", "Tema del plano",
            lambda: self.cmb_theme.currentIndex(),
            lambda v: self.cmb_theme.setCurrentIndex(int(v)),
            FACTORY_PREFS["theme"],
        )

        self.chk_hidden = QCheckBox("Líneas ocultas punteadas")
        self.chk_hidden.setChecked(True)
        self.chk_hidden.stateChanged.connect(self._on_projection_param_changed)
        self._bind_check_param(
            "style", lay_style, 1, 0, 2, self.chk_hidden,
            "show_hidden", "Líneas ocultas punteadas", FACTORY_PREFS["show_hidden"],
        )

        self.chk_grid = QCheckBox("Grilla técnica (mm):")
        self.chk_grid.setChecked(True)
        self.chk_grid.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "style", lay_style, 2, 0, 1, self.chk_grid,
            "show_grid", "Mostrar grilla técnica", FACTORY_PREFS["show_grid"],
        )

        self.spn_grid_step = QDoubleSpinBox()
        self.spn_grid_step.setRange(1.0, 100.0)
        self.spn_grid_step.setSingleStep(5.0)
        self.spn_grid_step.setValue(10.0)
        self.spn_grid_step.setSuffix(" mm")
        self.spn_grid_step.valueChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "style", lay_style, 2, None, self.spn_grid_step,
            "grid_step", "Paso de grilla",
            lambda: float(self.spn_grid_step.value()),
            lambda v: self.spn_grid_step.setValue(float(v)),
            FACTORY_PREFS["grid_step"],
            col_lbl=-1, col_ctrl=1, label_override=self.chk_grid,
        )

        self.chk_dims = QCheckBox("Cotas generales automáticas")
        self.chk_dims.setChecked(True)
        self.chk_dims.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "style", lay_style, 3, 0, 2, self.chk_dims,
            "show_dims", "Cotas generales automáticas", FACTORY_PREFS["show_dims"],
        )

        self.cmb_dim_unit = QComboBox()
        self.cmb_dim_unit.addItems(["Milímetros (mm)", "Centímetros (cm)", "Metros (m)", "Pulgadas (in)"])
        self.cmb_dim_unit.setToolTip("Unidad de visualización para todas las cotas del plano (automáticas, lineales, Ø y R).")
        self.cmb_dim_unit.currentIndexChanged.connect(self._on_dim_unit_changed)
        self._bind_grid_param(
            "style", lay_style, 4, QLabel("Unidad de cotas:"), self.cmb_dim_unit,
            "dim_unit", "Unidad de cotas",
            lambda: self.cmb_dim_unit.currentIndex(),
            lambda v: self.cmb_dim_unit.setCurrentIndex(int(v)),
            FACTORY_PREFS["dim_unit"],
        )

        self.chk_cal = QCheckBox("Barra calibración 50 mm (Hoja A1)")
        self.chk_cal.setChecked(True)
        self.chk_cal.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "style", lay_style, 5, 0, 2, self.chk_cal,
            "show_cal", "Barra de calibración 50 mm", FACTORY_PREFS["show_cal"],
        )

        self.cmb_up = QComboBox()
        self.cmb_up.addItems(["Z-up (CAD / Impresión 3D)", "Y-up (Blender / OBJ)"])
        self.cmb_up.currentIndexChanged.connect(self._on_projection_param_changed)
        self._bind_grid_param(
            "style", lay_style, 6, QLabel("Eje vertical:"), self.cmb_up,
            "up_axis", "Eje vertical",
            lambda: self.cmb_up.currentIndex(),
            lambda v: self.cmb_up.setCurrentIndex(int(v)),
            FACTORY_PREFS["up_axis"],
        )

        self.cmb_units = QComboBox()
        self.cmb_units.addItems(["Milímetros (mm)", "Centímetros (cm)", "Metros (m)", "Pulgadas (in)"])
        self.cmb_units.setToolTip("Unidad original en la que fue guardado el archivo 3D (para convertirlo a escala real 1:1 en mm).")
        self.cmb_units.currentIndexChanged.connect(self._on_projection_param_changed)
        self._bind_grid_param(
            "style", lay_style, 7, QLabel("Unidades archivo:"), self.cmb_units,
            "units", "Unidades del archivo",
            lambda: self.cmb_units.currentIndex(),
            lambda v: self.cmb_units.setCurrentIndex(int(v)),
            FACTORY_PREFS["units"],
        )

        self.lbl_crease = QLabel("Ángulo aristas malla:")
        self.spn_crease = QSpinBox()
        self.spn_crease.setRange(5, 60)
        self.spn_crease.setSuffix("°")
        self.spn_crease.setValue(25)
        self.spn_crease.setKeyboardTracking(False)
        self.spn_crease.setToolTip("Ángulo umbral de aristas en mallas STL/OBJ/KN5 (5°–60°)")
        self.spn_crease.valueChanged.connect(self._on_crease_spin_changed)
        self._bind_grid_param(
            "style", lay_style, 8, self.lbl_crease, self.spn_crease,
            "crease", "Ángulo aristas malla",
            lambda: int(self.sld_crease.value()),
            lambda v: self.spn_crease.setValue(int(v)),
            FACTORY_PREFS["crease"],
        )

        self.sld_crease = QSlider(Qt.Horizontal)
        self.sld_crease.setRange(5, 60)
        self.sld_crease.setValue(25)
        self.sld_crease.valueChanged.connect(self._on_crease_changed)
        lay_style.addWidget(self.sld_crease, 9, 0, 1, 2)
        sec_style.content_layout.addLayout(lay_style)

        ctrl_lay.addStretch(1)
        # Ensure all combos & spinboxes inside the sidebar resize cleanly without ever clipping on the right!
        for cmb in ctrl_container.findChildren(QComboBox):
            cmb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cmb.setMinimumContentsLength(8)
            cmb.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        for spn in ctrl_container.findChildren(QDoubleSpinBox) + ctrl_container.findChildren(QSpinBox):
            spn.setMinimumWidth(68)
            spn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._reset_filter = _MiddleClickResetFilter(self, self._set_status, scroll_area=self.sidebar_scroll)
        for w_blk in (
            ctrl_container.findChildren(QComboBox)
            + ctrl_container.findChildren(QDoubleSpinBox)
            + ctrl_container.findChildren(QSpinBox)
            + ctrl_container.findChildren(QSlider)
        ):
            self._reset_filter.block_wheel(w_blk)
        self._register_default_resets()
        scroll.setWidget(ctrl_container)
        splitter.addWidget(self.sidebar_panel)

        # --- Right Preview Panel (Tab Strip + Nav Bar + Canvas / Compare Split + Compare Table) ---
        right_widget = QWidget()
        right_lay = QVBoxLayout(right_widget)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)

        tab_strip = QFrame()
        tab_strip.setObjectName("tabStripBar")
        tab_strip_lay = QHBoxLayout(tab_strip)
        tab_strip_lay.setContentsMargins(8, 4, 8, 0)
        tab_strip_lay.setSpacing(0)

        self.tab_bar = _CompactTabBar()
        self.tab_bar.setObjectName("workspaceTabBar")
        self.tab_bar.setTabsClosable(True)
        self.tab_bar.setMovable(True)
        self.tab_bar.setExpanding(False)
        self.tab_bar.setUsesScrollButtons(True)
        self.tab_bar.setElideMode(Qt.ElideRight)
        self.tab_bar.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
        self.tab_bar.setDocumentMode(True)
        self.tab_bar.setDrawBase(False)
        self.tab_bar.setToolTip("Pestañas de proyecto (doble clic para renombrar, ＋ para agregar, ⧉ para duplicar)")
        self.tab_bar.currentChanged.connect(self._on_tab_changed)
        self.tab_bar.tabCloseRequested.connect(self._on_close_tab)
        self.tab_bar.tabBarDoubleClicked.connect(self._on_rename_tab)
        self.tab_bar.tabMoved.connect(self._on_tab_moved)
        tab_strip_lay.addWidget(self.tab_bar, 0, Qt.AlignBottom)

        self.btn_new_tab = QPushButton("")
        self.btn_new_tab.setObjectName("tabAddBtn")
        self.btn_new_tab.setFixedSize(30, 26)
        self.btn_new_tab.setIconSize(QSize(13, 13))
        self.btn_new_tab.setCursor(Qt.PointingHandCursor)
        self.btn_new_tab.setToolTip("Nueva pestaña vacía (Ctrl+T)")
        self.btn_new_tab.clicked.connect(self._on_new_tab)
        tab_strip_lay.addWidget(self.btn_new_tab, 0, Qt.AlignBottom)

        tab_strip_lay.addStretch(1)

        self.btn_dup_tab = QPushButton("⧉ Duplicar")
        self.btn_dup_tab.setObjectName("flatBtn")
        self.btn_dup_tab.setToolTip("Duplicar la pestaña actual para probar otra variante (comparte el modelo 3D sin consumir más RAM)")
        self.btn_dup_tab.clicked.connect(lambda: self._on_duplicate_tab(switch_to_new=True))
        tab_strip_lay.addWidget(self.btn_dup_tab, 0, Qt.AlignVCenter)
        right_lay.addWidget(tab_strip)

        nav_frame = QFrame()
        nav_frame.setObjectName("previewNavBar")
        nav_bar = QHBoxLayout(nav_frame)
        nav_bar.setContentsMargins(10, 5, 10, 5)
        nav_bar.setSpacing(6)

        self.btn_fit = QPushButton("Ajustar vista")
        self.btn_fit.setObjectName("flatBtn")
        self.btn_fit.clicked.connect(lambda: self.canvas.fit_view())
        nav_bar.addWidget(self.btn_fit)

        self.btn_mode_mosaic = QPushButton("Vista: Mosaico")
        self.btn_mode_mosaic.setObjectName("flatBtn")
        self.btn_mode_mosaic.setCheckable(True)
        self.btn_mode_mosaic.setChecked(True)
        self.btn_mode_mosaic.setToolTip("Alternar entre vista Mosaico completo y Hoja individual")
        self.btn_mode_mosaic.toggled.connect(self._on_mosaic_toggled)
        nav_bar.addWidget(self.btn_mode_mosaic)

        self.btn_hud = QPushButton("Info / Coords")
        self.btn_hud.setObjectName("flatBtn")
        self.btn_hud.setCheckable(True)
        self.btn_hud.setChecked(False)
        self.btn_hud.setToolTip("Mostrar metadatos del archivo y coordenadas globales/relativas flotantes")
        self.btn_hud.toggled.connect(self._on_hud_toggled)
        nav_bar.addWidget(self.btn_hud)

        self.btn_measure = QPushButton("Acotar (3 clics)")
        self.btn_measure.setObjectName("flatBtn")
        self.btn_measure.setCheckable(True)
        self.btn_measure.setChecked(False)
        self.btn_measure.setToolTip("Clic 1 = P1, Clic 2 = P2, Clic 3 = ubicar cota afuera con líneas auxiliares (Ctrl=imán, Shift=0°/90°)")
        self.btn_measure.toggled.connect(self._on_measure_toggled)
        nav_bar.addWidget(self.btn_measure)

        self.btn_radial = QPushButton("Ø / R")
        self.btn_radial.setObjectName("flatBtn")
        self.btn_radial.setCheckable(True)
        self.btn_radial.setChecked(False)
        self.btn_radial.setToolTip("Acotar Diámetro (Ø) o Radio (R) IRAM 4513: Clic 1 = círculo/arco, Clic 2 = ubicar cota (Clic der. = alternar Ø/R)")
        self.btn_radial.toggled.connect(self._on_radial_toggled)
        nav_bar.addWidget(self.btn_radial)

        self.btn_move_views = QPushButton("Mover vistas")
        self.btn_move_views.setObjectName("flatBtn")
        self.btn_move_views.setCheckable(True)
        self.btn_move_views.setChecked(False)
        self.btn_move_views.setToolTip("Reubicar libremente Isométrica/Caballera/Corte A-A o el Bloque Ortográfico en grupo estilo Sims (2× clic = auto)")
        self.btn_move_views.toggled.connect(self._on_move_views_toggled)
        nav_bar.addWidget(self.btn_move_views)

        self.btn_cotas_panel = QPushButton("Cotas (0)")
        self.btn_cotas_panel.setObjectName("flatBtn")
        self.btn_cotas_panel.setCheckable(True)
        self.btn_cotas_panel.setChecked(False)
        self.btn_cotas_panel.setToolTip("Mostrar u ocultar el panel derecho de cotas manuales")
        self.btn_cotas_panel.toggled.connect(self._on_toggle_cotas_panel)
        nav_bar.addWidget(self.btn_cotas_panel)

        self.btn_compare = QPushButton("Comparar")
        self.btn_compare.setObjectName("flatBtn")
        self.btn_compare.setCheckable(True)
        self.btn_compare.setChecked(False)
        self.btn_compare.setToolTip("Comparar lado a lado gráficos y mediciones con otra pestaña")
        self.btn_compare.toggled.connect(self._on_toggle_compare)
        nav_bar.addWidget(self.btn_compare)

        nav_bar.addStretch(1)

        self.btn_prev_page = QPushButton("‹ Anterior")
        self.btn_prev_page.setObjectName("flatBtn")
        self.btn_prev_page.setEnabled(False)
        self.btn_prev_page.clicked.connect(self._on_prev_page)
        nav_bar.addWidget(self.btn_prev_page)

        self.lbl_page = QLabel("Hoja 1 / 1")
        self.lbl_page.setStyleSheet("padding: 0 6px; font-weight: 600;")
        nav_bar.addWidget(self.lbl_page)

        self.btn_next_page = QPushButton("Siguiente ›")
        self.btn_next_page.setObjectName("flatBtn")
        self.btn_next_page.setEnabled(False)
        self.btn_next_page.clicked.connect(self._on_next_page)
        nav_bar.addWidget(self.btn_next_page)

        right_lay.addWidget(nav_frame)

        # Full-width aligned Compare header bar (placed ABOVE both canvases so plans align at identical Y)
        self.compare_header_bar = QFrame()
        self.compare_header_bar.setObjectName("compareHeaderBar")
        cmp_hdr_lay = QHBoxLayout(self.compare_header_bar)
        cmp_hdr_lay.setContentsMargins(10, 4, 10, 4)
        cmp_hdr_lay.setSpacing(8)

        self.lbl_compare_a = QLabel("A: Plano 1")
        self.lbl_compare_a.setStyleSheet("font-weight: 700; color: #3b82f6; padding-right: 4px;")
        cmp_hdr_lay.addWidget(self.lbl_compare_a)
        cmp_hdr_lay.addWidget(QLabel("↔   Comparar con B:"))

        self.cmb_compare_tab = QComboBox()
        self.cmb_compare_tab.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cmb_compare_tab.setMinimumContentsLength(14)
        self.cmb_compare_tab.currentIndexChanged.connect(lambda _=0: self._refresh_compare_view())
        cmp_hdr_lay.addWidget(self.cmb_compare_tab, 1)

        self.chk_sync_view = QCheckBox("Sincronizar zoom/paneo")
        self.chk_sync_view.setChecked(True)
        cmp_hdr_lay.addWidget(self.chk_sync_view)

        self.btn_fit_both = QPushButton("Alinear ambos")
        self.btn_fit_both.setObjectName("flatBtn")
        self.btn_fit_both.setToolTip("Ajustar vista y alinear exactamente ambos planos A y B")
        self.btn_fit_both.clicked.connect(self._on_fit_both_compare)
        cmp_hdr_lay.addWidget(self.btn_fit_both)

        self.btn_close_cmp = QPushButton("")
        self.btn_close_cmp.setObjectName("iconFlatBtn")
        self.btn_close_cmp.setFixedSize(24, 24)
        self.btn_close_cmp.setIconSize(QSize(13, 13))
        self.btn_close_cmp.setCursor(Qt.PointingHandCursor)
        self.btn_close_cmp.setToolTip("Cerrar vista comparativa")
        self.btn_close_cmp.clicked.connect(lambda: self.btn_compare.setChecked(False))
        cmp_hdr_lay.addWidget(self.btn_close_cmp)
        self.compare_header_bar.hide()
        right_lay.addWidget(self.compare_header_bar)

        self.workspace_vsplit = QSplitter(Qt.Vertical)
        self.workspace_vsplit.setHandleWidth(2)

        self.compare_hsplit = QSplitter(Qt.Horizontal)
        self.compare_hsplit.setHandleWidth(2)

        self.canvas = BlueprintCanvas()
        self.canvas.measurement_added.connect(self._on_measurement_added)
        self.canvas.measurement_drag_started.connect(self._on_measurement_drag_started)
        self.canvas.measurements_changed.connect(self._on_measurements_changed)
        self.canvas.open_file_requested.connect(self._on_open_dialog)
        self.canvas.viewport_changed.connect(lambda z, px, py: self._on_viewport_sync(self.canvas, z, px, py))
        self.canvas.views_offsets_committed.connect(self._on_views_offsets_committed)
        self.canvas.view_offsets_reset_requested.connect(self._on_view_offsets_reset)
        self.canvas.move_rejected.connect(lambda r: self._set_status(f"No se puede ubicar ahí: {r}"))
        self.compare_hsplit.addWidget(self.canvas)

        # Right side-by-side compare canvas (exact same top Y coordinate as left canvas!)
        self.compare_canvas = BlueprintCanvas()
        self.compare_canvas.read_only = True
        self.compare_canvas.viewport_changed.connect(lambda z, px, py: self._on_viewport_sync(self.compare_canvas, z, px, py))
        self.compare_canvas.hide()
        self.compare_hsplit.addWidget(self.compare_canvas)
        self.compare_hsplit.setSizes([1, 1])
        self.workspace_vsplit.addWidget(self.compare_hsplit)

        # Bottom delta & measurement comparison table
        self.compare_summary_frame = QFrame()
        self.compare_summary_frame.setObjectName("compareSummaryFrame")
        self.compare_summary_frame.setMinimumHeight(110)
        self.compare_summary_frame.setMaximumHeight(200)
        cs_lay = QVBoxLayout(self.compare_summary_frame)
        cs_lay.setContentsMargins(8, 4, 8, 6)
        cs_lay.setSpacing(4)
        self.lbl_compare_title = QLabel("COMPARATIVA DE DIMENSIONES Y COTAS")
        self.lbl_compare_title.setStyleSheet("font-size: 11px; font-weight: 700; letter-spacing: 0.6px; color: #7c8594;")
        cs_lay.addWidget(self.lbl_compare_title)

        self.tbl_compare = QTableWidget(0, 4)
        self.tbl_compare.setObjectName("compareTable")
        self.tbl_compare.setHorizontalHeaderLabels(["Medida / Propiedad", "Pestaña A (Activa)", "Pestaña B (Comparada)", "Diferencia (B − A)"])
        self.tbl_compare.setEditTriggers(QTableWidget.NoEditTriggers)
        self.tbl_compare.setSelectionMode(QTableWidget.SingleSelection)
        self.tbl_compare.setSelectionBehavior(QTableWidget.SelectRows)
        self.tbl_compare.verticalHeader().setVisible(False)
        self.tbl_compare.verticalHeader().setDefaultSectionSize(22)
        hdr = self.tbl_compare.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.Stretch)
        cs_lay.addWidget(self.tbl_compare, 1)

        self.compare_summary_frame.hide()
        self.workspace_vsplit.addWidget(self.compare_summary_frame)
        self.workspace_vsplit.setStretchFactor(0, 1)
        self.workspace_vsplit.setStretchFactor(1, 0)

        right_lay.addWidget(self.workspace_vsplit, 1)
        self._reset_filter.block_wheel(self.cmb_compare_tab)

        splitter.addWidget(right_widget)

        # --- Collapsible Right-Side Custom Measurements Panel ---
        self.cotas_panel = QFrame()
        self.cotas_panel.setObjectName("sidebarContainer")
        self.cotas_panel.setMinimumWidth(220)
        self.cotas_panel.setMaximumWidth(280)
        cotas_lay = QVBoxLayout(self.cotas_panel)
        cotas_lay.setContentsMargins(0, 0, 0, 8)
        cotas_lay.setSpacing(6)

        cotas_hdr = QFrame()
        cotas_hdr.setObjectName("sidebarHeaderBar")
        cotas_hdr_lay = QHBoxLayout(cotas_hdr)
        cotas_hdr_lay.setContentsMargins(10, 5, 6, 5)
        self.lbl_cotas_hdr = QLabel("COTAS MANUALES")
        self.lbl_cotas_hdr.setStyleSheet("font-size: 11px; font-weight: 700; letter-spacing: 0.8px; color: #7c8594;")
        cotas_hdr_lay.addWidget(self.lbl_cotas_hdr, 1)
        self.btn_close_cotas = QPushButton("")
        self.btn_close_cotas.setObjectName("iconFlatBtn")
        self.btn_close_cotas.setFixedSize(26, 26)
        self.btn_close_cotas.setIconSize(QSize(15, 15))
        self.btn_close_cotas.setCursor(Qt.PointingHandCursor)
        self.btn_close_cotas.clicked.connect(lambda: self.btn_cotas_panel.setChecked(False))
        cotas_hdr_lay.addWidget(self.btn_close_cotas)
        cotas_lay.addWidget(cotas_hdr)

        cotas_inner = QVBoxLayout()
        cotas_inner.setContentsMargins(10, 4, 10, 4)
        cotas_inner.setSpacing(6)

        self.list_cotas = QListWidget()
        self.list_cotas.itemChanged.connect(self._on_cota_item_toggled)
        self.list_cotas.itemDoubleClicked.connect(lambda _it: self._on_edit_selected_cota())
        cotas_inner.addWidget(self.list_cotas, 1)

        row_ur = QHBoxLayout()
        self.btn_undo_c = QPushButton("↶ Deshacer")
        self.btn_undo_c.setToolTip("Deshacer último cambio (parámetros, vistas o cotas) (Ctrl+Z)")
        self.btn_undo_c.setEnabled(False)
        self.btn_undo_c.clicked.connect(self._on_undo_dim)
        self.btn_redo_c = QPushButton("↷ Rehacer")
        self.btn_redo_c.setToolTip("Rehacer último cambio (Ctrl+Y)")
        self.btn_redo_c.setEnabled(False)
        self.btn_redo_c.clicked.connect(self._on_redo_dim)
        row_ur.addWidget(self.btn_undo_c)
        row_ur.addWidget(self.btn_redo_c)
        cotas_inner.addLayout(row_ur)

        row_cbtns = QHBoxLayout()
        btn_edit_c = QPushButton("Editar texto")
        btn_edit_c.clicked.connect(self._on_edit_selected_cota)
        btn_del_c = QPushButton("Borrar")
        btn_del_c.setToolTip("Borrar cota seleccionada (Supr)")
        btn_del_c.clicked.connect(self._on_delete_selected_cota)
        row_cbtns.addWidget(btn_edit_c)
        row_cbtns.addWidget(btn_del_c)
        cotas_inner.addLayout(row_cbtns)

        btn_clear_all_c = QPushButton("Limpiar todas")
        btn_clear_all_c.clicked.connect(self._on_clear_measurements)
        cotas_inner.addWidget(btn_clear_all_c)
        cotas_lay.addLayout(cotas_inner, 1)

        # Fixed list Delete + Cancel Esc (all other customizable shortcuts managed by _apply_hotkeys)
        self.sc_redo_alt = QShortcut(QKeySequence("Ctrl+Shift+Z"), self)
        self.sc_redo_alt.activated.connect(self._on_redo_dim)
        self.sc_del_cota = QShortcut(QKeySequence(Qt.Key_Delete), self.list_cotas)
        self.sc_del_cota.setContext(Qt.WidgetWithChildrenShortcut)
        self.sc_del_cota.activated.connect(self._on_delete_selected_cota)
        self.sc_escape = QShortcut(QKeySequence(Qt.Key_Escape), self)
        self.sc_escape.activated.connect(self._on_escape_pressed)

        self.cotas_panel.hide()
        splitter.addWidget(self.cotas_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setStretchFactor(2, 0)

        # --- Status Bar: [Progress Bar] [✕ Cancel] [Status Text] .......... [Sheets Badge] ---
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)

        self.progress_bar = AnimatedProgressBar()
        self.progress_bar.setTextVisible(True)
        self.progress_bar.hide()
        self.status_bar.addWidget(self.progress_bar)

        self.btn_cancel_op = QPushButton("✕")
        self.btn_cancel_op.setObjectName("cancelOpBtn")
        self.btn_cancel_op.setFixedSize(22, 18)
        self.btn_cancel_op.setCursor(Qt.PointingHandCursor)
        self.btn_cancel_op.setToolTip("Cancelar carga o proyección en curso (Esc)")
        self.btn_cancel_op.clicked.connect(self._cancel_active_operation)
        self.btn_cancel_op.hide()
        self.status_bar.addWidget(self.btn_cancel_op)

        self.lbl_status = QLabel("Listo. Arrastrá un archivo .STEP, .STL, .OBJ o .3MF para generar su plano 1:1.")
        self.lbl_status.setStyleSheet("padding-left: 4px;")
        self.status_bar.addWidget(self.lbl_status, 1)

        self.lbl_sheets_badge = QLabel("")
        self.lbl_sheets_badge.setStyleSheet(
            "padding: 2px 10px; font-weight: 600; border-radius: 4px; "
            "background-color: rgba(37, 99, 235, 0.16); color: #3b82f6;"
        )
        self.lbl_sheets_badge.hide()
        self.status_bar.addPermanentWidget(self.lbl_sheets_badge)

    def _repolish(self, widget: Optional[QWidget]):
        if widget is None:
            return
        try:
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()
        except Exception:
            pass

    def _make_reset_btn(self, key: str, display_name: str) -> QPushButton:
        btn = QPushButton("")
        btn.setObjectName("paramResetBtn")
        btn.setProperty("paramState", "default")
        btn.setFixedSize(18, 18)
        btn.setIconSize(QSize(13, 13))
        col_reset = "#ea580c" if getattr(self, "ui_light_mode", False) else "#f97316"
        btn.setIcon(_make_vector_icon("reset", col_reset, 13))
        btn.setCursor(Qt.PointingHandCursor)
        sp = btn.sizePolicy()
        sp.setRetainSizeWhenHidden(True)
        btn.setSizePolicy(sp)
        btn.setToolTip(f"Restaurar «{display_name}»")
        btn.hide()
        return btn

    def _register_binding(
        self,
        section_key: str,
        key: str,
        label_widget: QWidget,
        reset_btn: QPushButton,
        getter,
        setter,
        factory_val: Any,
        display_name: str,
        is_view_key: str = "",
    ):
        b = _ParamBinding(
            section_key=section_key,
            key=key,
            label_widget=label_widget,
            reset_btn=reset_btn,
            getter=getter,
            setter=setter,
            factory_val=factory_val,
            display_name=display_name,
            is_view_key=is_view_key,
        )
        self._param_bindings.append(b)
        self._param_map[key] = b

    def _bind_grid_param(
        self,
        section_key: str,
        grid: QGridLayout,
        row: int,
        label_widget: Optional[QWidget],
        ctrl_widget: QWidget,
        key: str,
        display_name: str,
        getter,
        setter,
        factory_val: Any,
        col_lbl: int = 0,
        col_ctrl: int = 1,
        label_override: Optional[QWidget] = None,
    ):
        if col_lbl >= 0 and label_widget is not None:
            grid.addWidget(label_widget, row, col_lbl)
        target_lbl = label_override if label_override is not None else label_widget
        rbtn = self._make_reset_btn(key, display_name)
        rbtn.clicked.connect(lambda _=False, k=key: self._reset_single_param(k))
        wrap = QHBoxLayout()
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.setSpacing(3)
        wrap.addWidget(rbtn)
        wrap.addWidget(ctrl_widget, 1)
        grid.addLayout(wrap, row, col_ctrl)
        if target_lbl is not None:
            self._register_binding(section_key, key, target_lbl, rbtn, getter, setter, factory_val, display_name)

    def _bind_check_param(
        self,
        section_key: str,
        grid: QGridLayout,
        row: int,
        col: int,
        colspan: int,
        cb: QCheckBox,
        key: str,
        display_name: str,
        factory_val: bool,
        is_view_key: str = "",
        setter_override=None,
    ):
        rbtn = self._make_reset_btn(key, display_name)
        rbtn.clicked.connect(lambda _=False, k=key: self._reset_single_param(k))
        wrap = QHBoxLayout()
        wrap.setContentsMargins(0, 0, 0, 0)
        wrap.setSpacing(2)
        wrap.addWidget(cb)
        wrap.addWidget(rbtn)
        wrap.addStretch(1)
        grid.addLayout(wrap, row, col, 1, colspan)
        setter_fn = setter_override if setter_override is not None else (lambda v, w=cb: w.setChecked(bool(v)))
        self._register_binding(
            section_key, key, cb, rbtn,
            lambda w=cb: bool(w.isChecked()),
            setter_fn,
            bool(factory_val),
            display_name,
            is_view_key=is_view_key,
        )

    def _on_projection_param_changed(self, *_args):
        self._refresh_param_indicators()
        self._record_undo_checkpoint("Cambio de proyección", coalesce_key="proj_param")
        self._schedule_projection()

    def _reset_single_rot(self, axis_i: int):
        self.rot_deg[axis_i] = 0
        self.lbl_rot_vals[axis_i].setText("0°")
        self._refresh_param_indicators()
        self._record_undo_checkpoint(f"Restaurar rotación")
        self._schedule_projection()

    def _reset_single_param(self, key: str):
        b = self._param_map.get(key)
        if b is None:
            return
        b.setter(b.factory_val)
        self._refresh_param_indicators()
        self._record_undo_checkpoint(f"Restaurar {b.display_name}")
        self._set_status(f"{b.display_name}: restaurado a valor de fábrica (↺).")

    def _reset_section_to_factory(self, section_key: str):
        """Reset all parameters belonging to a collapsible section back to factory defaults."""
        if section_key == "parts":
            if self.model is not None:
                self._set_all_parts(True)
            self._refresh_param_indicators()
            return
        if section_key == "rotation":
            self.rot_deg = [0, 0, 0]
            for lbl in self.lbl_rot_vals:
                lbl.setText("0°")
            self._refresh_param_indicators()
            self._save_all_prefs()
            if self.model is not None:
                self._schedule_projection()
            else:
                self._save_active_tab_state()
            return

        bindings = [b for b in self._param_bindings if b.section_key == section_key]
        for b in bindings:
            if not _values_equal(b.getter(), b.factory_val):
                b.setter(b.factory_val)
        if section_key == "section":
            self._sec_ratio = 0.5
            self._update_section_label()
        self._refresh_param_indicators()
        self._save_all_prefs()
        self._record_undo_checkpoint(f"Restaurar sección")
        if self.model is not None and section_key not in ("views", "section", "style"):
            self._rebuild_layout_only(reset_view=False)
        else:
            self._save_active_tab_state()

    def _refresh_param_indicators(self):
        if not self._param_bindings:
            return
        label_agg: Dict[QWidget, str] = {}
        sec_agg: Dict[str, str] = {k: "default" for k in self.sections}
        has_any_modified = False

        for b in self._param_bindings:
            cur_val = b.getter()
            diff_fact = not _values_equal(cur_val, b.factory_val)

            if diff_fact:
                st = "modified"
                has_any_modified = True
                tip_action = (
                    f"Modificado respecto al valor de fábrica (naranja).\n"
                    f"Clic en ↺ (o clic medio en el control) para restaurar valor de fábrica."
                )
            else:
                st = "default"
                tip_action = f"Restaurar «{b.display_name}»"

            if b.reset_btn.property("paramState") != st:
                b.reset_btn.setProperty("paramState", st)
                self._repolish(b.reset_btn)
            b.reset_btn.setVisible(st == "modified")
            b.reset_btn.setToolTip(tip_action)

            if st == "modified" or b.label_widget not in label_agg:
                label_agg[b.label_widget] = "modified" if (label_agg.get(b.label_widget) == "modified" or st == "modified") else "default"
            if st == "modified":
                sec_agg[b.section_key] = "modified"

        for lbl, st in label_agg.items():
            if lbl.property("paramState") != st:
                lbl.setProperty("paramState", st)
                self._repolish(lbl)

        # Rotation indicators (per-tab model orientation vs 0°)
        for axis_i in range(3):
            is_rot = (self.rot_deg[axis_i] != 0)
            st_r = "modified" if is_rot else "default"
            if is_rot:
                has_any_modified = True
            if axis_i < len(self._rot_name_labels):
                lbl_ax = self._rot_name_labels[axis_i]
                if lbl_ax.property("paramState") != st_r:
                    lbl_ax.setProperty("paramState", st_r)
                    self._repolish(lbl_ax)
            if axis_i < len(self._rot_reset_btns):
                rb = self._rot_reset_btns[axis_i]
                if rb.property("paramState") != st_r:
                    rb.setProperty("paramState", st_r)
                    self._repolish(rb)
                rb.setVisible(is_rot)
            if is_rot:
                sec_agg["rotation"] = "modified"

        for skey, sec in self.sections.items():
            sec.set_modified_state(sec_agg.get(skey, "default"))

        if hasattr(self, "btn_reset_all_params"):
            self.btn_reset_all_params.setEnabled(has_any_modified)

    def _on_reset_all_to_factory(self):
        if self.app_settings.get("confirm_reset_all", False) and self.isVisible():
            ans = QMessageBox.question(
                self,
                "Restaurar parámetros a fábrica",
                "¿Seguro que querés restaurar todos los parámetros del plano actual a valores de fábrica?",
                QMessageBox.Yes | QMessageBox.No,
                QMessageBox.No,
            )
            if ans != QMessageBox.Yes:
                return
        self.rot_deg = [0, 0, 0]
        for lbl in self.lbl_rot_vals:
            lbl.setText("0°")
        self.view_offsets.clear()
        self._apply_prefs_dict(copy.deepcopy(FACTORY_PREFS), include_ui_flags=False)
        self._refresh_param_indicators()
        self._save_all_prefs()
        self._record_undo_checkpoint("Restaurar todo a fábrica")
        if self.model is not None:
            self._schedule_projection()
            self._rebuild_layout_only(reset_view=False)
        else:
            self._save_active_tab_state()
        self._set_status("Todos los parámetros restaurados a valores de fábrica.")

    # ------------------------------------------------------------------
    # Multitab Workspace & Side-by-Side Comparison
    # ------------------------------------------------------------------

    def _build_config_from_tab(self, tab: TabState) -> BlueprintConfig:
        p = tab.prefs or FACTORY_PREFS
        std = "ISO" if int(p.get("standard", 0)) == 0 else "ANSI"
        scale_map = [1.0, 0.5, 0.2, 0.1, 0.05, 2.0, 0.0]
        scale = scale_map[min(len(scale_map) - 1, max(0, int(p.get("scale", 0))))]
        ori_map = ["Auto", "Portrait", "Landscape"]
        ori = ori_map[min(2, max(0, int(p.get("orient", 0))))]
        theme_map = ["white", "blueprint", "dark"]
        theme = theme_map[min(2, max(0, int(p.get("theme", 0))))]
        ax_map = ["Z", "X", "Y"]
        sec_ax = ax_map[min(2, max(0, int(p.get("sec_axis", 0))))]
        unit_map = ["mm", "cm", "m", "in"]
        dunit = unit_map[min(3, max(0, int(p.get("dim_unit", 0))))]
        return BlueprintConfig(
            standard=std,
            scale=scale,
            paper_size=str(p.get("paper_name", "A4")),
            orientation=ori,
            auto_tile=bool(p.get("auto_tile", True)),
            overlap_mm=float(p.get("overlap", 10.0)),
            view_gap_mm=float(p.get("gap", 18.0)),
            show_hidden=bool(p.get("show_hidden", True)),
            show_grid=bool(p.get("show_grid", True)),
            grid_step_mm=float(p.get("grid_step", 10.0)),
            show_dimensions=bool(p.get("show_dims", True)),
            show_calibration=bool(p.get("show_cal", True)),
            theme=theme,
            vis_width_mm=float(p.get("vis_w", 0.35)),
            hid_width_mm=float(p.get("hid_w", 0.18)),
            dim_width_mm=float(p.get("dim_w", 0.22)),
            dim_text_mm=float(p.get("dim_txt", 2.6)),
            title_block=tab.title_block,
            section_enabled=bool(p.get("sec_active", False)),
            section_axis=sec_ax,
            section_ratio=tab.sec_ratio,
            cal_x_pct=float(p.get("cal_x", 100.0)),
            cal_y_pct=float(p.get("cal_y", 100.0)),
            custom_dims=list(tab.custom_dims),
            dim_unit=dunit,
            dim_decimals=int(self.app_settings.get("dim_decimals", 2)),
            view_offsets=dict(tab.view_offsets),
        )

    def _find_tab_by_id(self, tab_id: int) -> Optional[TabState]:
        for t in self._tabs:
            if t.tab_id == tab_id:
                return t
        return None

    def _active_tab(self) -> Optional[TabState]:
        if 0 <= self._active_tab_idx < len(self._tabs):
            return self._tabs[self._active_tab_idx]
        return None

    def _apply_tab_parts_mask(self, model: Optional[LoadedModel], mask: List[bool]):
        if model is None or not mask:
            return
        for i, part in enumerate(model.parts):
            if i < len(mask):
                part.enabled = bool(mask[i])

    def _create_initial_tab(self):
        t = TabState(
            tab_id=self._next_tab_id,
            title="Plano 1",
            prefs=self._collect_profile_prefs(),
            title_block=dataclasses.replace(self.title_block),
            sec_ratio=self._sec_ratio,
            mosaic_mode=self.btn_mode_mosaic.isChecked(),
            show_hud=self.btn_hud.isChecked(),
        )
        self._next_tab_id += 1
        self._tabs = [t]
        self._active_tab_idx = 0
        self.tab_bar.blockSignals(True)
        while self.tab_bar.count() > 0:
            self.tab_bar.removeTab(0)
        self.tab_bar.addTab(t.title)
        self.tab_bar.setCurrentIndex(0)
        self.tab_bar.blockSignals(False)
        self._sync_tab_bar_geometry()
        QTimer.singleShot(0, self._sync_tab_bar_geometry)

    def _save_active_tab_state(self):
        t = self._active_tab()
        if t is None:
            return
        t.model = self.model
        t.parts_enabled = [p.enabled for p in self.model.parts] if self.model is not None else []
        t.projected_views = dict(self.projected_views)
        t.model_dims = tuple(self.model_dims)
        t.current_layout = self.current_layout
        t.rot_deg = list(self.rot_deg)
        t.custom_dims = self._snapshot_dims()
        t.view_offsets = dict(self.view_offsets)
        t.history_undo = [self._clone_undo_entry(e) for e in self._history_undo]
        t.history_redo = [self._clone_undo_entry(e) for e in self._history_redo]
        t.view_cache = self._view_cache
        t.cached_dims = self._cached_dims
        t.prefs = self._collect_profile_prefs()
        t.title_block = dataclasses.replace(self.title_block)
        t.sec_ratio = self._sec_ratio
        t.current_page = self.canvas.current_page
        t.zoom = self.canvas.zoom
        t.pan_x = self.canvas.pan_x
        t.pan_y = self.canvas.pan_y
        t.need_fit = self.canvas._need_fit
        t.mosaic_mode = self.btn_mode_mosaic.isChecked()
        t.show_hud = self.btn_hud.isChecked()

    def _load_tab_state(self, idx: int):
        if not (0 <= idx < len(self._tabs)):
            return
        self._switching_tab = True
        try:
            self._active_tab_idx = idx
            t = self._tabs[idx]
            self.model = t.model
            self._apply_tab_parts_mask(self.model, t.parts_enabled)
            self.projected_views = dict(t.projected_views)
            self.model_dims = tuple(t.model_dims)
            self.current_layout = t.current_layout
            self.rot_deg = list(t.rot_deg)
            for i, lbl in enumerate(self.lbl_rot_vals):
                lbl.setText(f"{self.rot_deg[i]}°")
            self.custom_dims = [dataclasses.replace(cd) for cd in t.custom_dims]
            self.view_offsets = dict(t.view_offsets)
            self._history_undo = [self._clone_undo_entry(e) for e in t.history_undo]
            self._history_redo = [self._clone_undo_entry(e) for e in t.history_redo]
            self._view_cache = t.view_cache
            self._cached_dims = t.cached_dims
            self.title_block = dataclasses.replace(t.title_block)
            self._sec_ratio = t.sec_ratio
            self._apply_prefs_dict(t.prefs, include_ui_flags=False)

            self.btn_hud.blockSignals(True)
            self.btn_hud.setChecked(t.show_hud)
            self.btn_hud.blockSignals(False)
            self.canvas.set_show_hud(t.show_hud)

            self.btn_mode_mosaic.blockSignals(True)
            self.btn_mode_mosaic.setChecked(t.mosaic_mode)
            self.btn_mode_mosaic.setText("Vista: Mosaico" if t.mosaic_mode else "Vista: Hoja individual")
            self.btn_mode_mosaic.blockSignals(False)
            self.canvas.mosaic_mode = t.mosaic_mode
            self.canvas.current_page = t.current_page

            self.list_parts.blockSignals(True)
            self.list_parts.clear()
            if self.model is not None:
                for pi, part in enumerate(self.model.parts):
                    item = QListWidgetItem(part.name)
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Checked if part.enabled else Qt.Unchecked)
                    item.setData(Qt.UserRole, pi)
                    self.list_parts.addItem(item)
                if self.model.kind == "cad":
                    badge_str = "CAD"
                else:
                    n_tri = self.model.total_faces
                    tri_str = f"{n_tri / 1000.0:.0f}k tri" if n_tri >= 10000 else f"{n_tri} tri"
                    badge_str = f"Malla • {tri_str}"
                self.btn_file_pill.setText(self.model.filename)
                self.btn_file_pill.setToolTip(f"{self.model.filepath}\nHacé clic para abrir otro archivo")
                self.lbl_file_badge.setText(badge_str)
                self.lbl_file_badge.show()
                is_mesh = (self.model.kind == "mesh")
            else:
                self.btn_file_pill.setText("Ningún modelo cargado")
                self.btn_file_pill.setToolTip("Hacé clic para abrir o cambiar de modelo 3D")
                self.lbl_file_badge.hide()
                is_mesh = False
            self.list_parts.blockSignals(False)
            self.sld_crease.setEnabled(is_mesh or self.model is None)
            self.spn_crease.setEnabled(is_mesh or self.model is None)
            self.lbl_crease.setEnabled(is_mesh or self.model is None)

            if self.model_dims != (0.0, 0.0, 0.0):
                self.lbl_dims.setText(f"Dimensiones: {self.model_dims[0]:.2f} × {self.model_dims[1]:.2f} × {self.model_dims[2]:.2f} mm")
            else:
                self.lbl_dims.setText("Dimensiones: —")

            self._update_dim_undo_buttons()
            self._refresh_cotas_list()

            cfg = self._read_config()
            mname = self.model.filename if self.model is not None else ""
            self.canvas.set_blueprint(self.current_layout, cfg, mname, reset_view=t.need_fit)
            if self.current_layout is not None and not t.need_fit:
                self.canvas.set_viewport(t.zoom, t.pan_x, t.pan_y)
                n = len(self.current_layout.tiles)
                ori_es = "Horizontal" if self.current_layout.orientation_used == "Landscape" else "Vertical"
                self.lbl_sheets_badge.setText(
                    f"1 hoja {cfg.paper_size} ({ori_es})" if n == 1 else f"{n} hojas {cfg.paper_size} ({self.current_layout.cols}×{self.current_layout.rows} {ori_es})"
                )
                self.lbl_sheets_badge.show()
            else:
                self.lbl_sheets_badge.hide()

            has_views = bool(self.projected_views)
            self.btn_save.setEnabled(self.model is not None)
            self.btn_print.setEnabled(has_views)
            self.btn_export.setEnabled(has_views)
            self._update_tab_title_display(self._active_tab_idx)
            self._refresh_metadata_hud()
            self._update_page_controls()
            self._refresh_param_indicators()
            self._last_undo_state = self._capture_undo_state("Pestaña")
            if self.btn_compare.isChecked():
                self._populate_compare_selector()
                self._refresh_compare_view()
        finally:
            self._switching_tab = False

    def _on_tab_changed(self, new_idx: int):
        if self._switching_tab or new_idx < 0 or new_idx >= len(self._tabs) or new_idx == self._active_tab_idx:
            return
        self._save_active_tab_state()
        self._load_tab_state(new_idx)

    def _on_tab_moved(self, from_idx: int, to_idx: int):
        if self._switching_tab:
            return
        if 0 <= from_idx < len(self._tabs) and 0 <= to_idx < len(self._tabs):
            tab = self._tabs.pop(from_idx)
            self._tabs.insert(to_idx, tab)
            self._active_tab_idx = self.tab_bar.currentIndex()
            if self.btn_compare.isChecked():
                self._populate_compare_selector()
                self._refresh_compare_view()

    def _on_new_tab(self):
        self._save_active_tab_state()
        tid = self._next_tab_id
        self._next_tab_id += 1
        t = TabState(
            tab_id=tid,
            title=f"Plano {tid}",
            prefs=self._work_default_prefs(),
            title_block=dataclasses.replace(self.title_block),
            sec_ratio=0.5,
            mosaic_mode=self.btn_mode_mosaic.isChecked(),
            show_hud=self.btn_hud.isChecked(),
        )
        self._tabs.append(t)
        self._switching_tab = True
        new_idx = self.tab_bar.addTab(t.title)
        self.tab_bar.setCurrentIndex(new_idx)
        self._switching_tab = False
        self._load_tab_state(new_idx)
        self._sync_tab_bar_geometry()
        QTimer.singleShot(0, self._sync_tab_bar_geometry)
        self._set_status(f"Nueva pestaña creada: {t.title}.")

    def _on_duplicate_tab(self, switch_to_new: bool = True) -> TabState:
        self._save_active_tab_state()
        src = self._active_tab()
        tid = self._next_tab_id
        self._next_tab_id += 1
        base_name = src.title if src else "Plano"
        dup_title = f"{base_name} (Copia)"
        if src is None:
            dup = TabState(tab_id=tid, title=dup_title)
        else:
            dup = TabState(
                tab_id=tid,
                title=dup_title,
                custom_title=True,
                model=src.model,  # Shared LoadedModel reference (zero extra mesh RAM!)
                parts_enabled=list(src.parts_enabled),
                projected_views=dict(src.projected_views),
                model_dims=tuple(src.model_dims),
                current_layout=src.current_layout,
                rot_deg=list(src.rot_deg),
                custom_dims=[dataclasses.replace(cd) for cd in src.custom_dims],
                view_offsets=dict(src.view_offsets),
                history_undo=[],
                history_redo=[],
                view_cache=dict(src.view_cache),
                cached_dims=dict(src.cached_dims),
                prefs=copy.deepcopy(src.prefs),
                title_block=dataclasses.replace(src.title_block),
                sec_ratio=src.sec_ratio,
                current_page=src.current_page,
                zoom=src.zoom,
                pan_x=src.pan_x,
                pan_y=src.pan_y,
                need_fit=src.need_fit,
                mosaic_mode=src.mosaic_mode,
                show_hud=src.show_hud,
            )
        self._tabs.append(dup)
        self._switching_tab = True
        new_idx = self.tab_bar.addTab(dup.title)
        if switch_to_new:
            self.tab_bar.setCurrentIndex(new_idx)
        self._switching_tab = False
        if switch_to_new:
            self._load_tab_state(new_idx)
        elif self.btn_compare.isChecked():
            self._populate_compare_selector()
        self._sync_tab_bar_geometry()
        QTimer.singleShot(0, self._sync_tab_bar_geometry)
        self._set_status(f"Pestaña duplicada: {dup.title}.")
        return dup

    def _on_close_tab(self, idx: int):
        if not (0 <= idx < len(self._tabs)):
            return
        if len(self._tabs) <= 1:
            t = self._tabs[0]
            t.model = None
            t.parts_enabled = []
            t.projected_views = {}
            t.model_dims = (0.0, 0.0, 0.0)
            t.current_layout = None
            t.rot_deg = [0, 0, 0]
            t.custom_dims = []
            t.dims_undo_stack = []
            t.dims_redo_stack = []
            t.view_cache = {}
            t.cached_dims = {}
            t.custom_title = False
            t.title = "Plano 1"
            t.project_path = ""
            t.project_dirty = False
            t.need_fit = True
            self.tab_bar.setTabText(0, t.title)
            self._load_tab_state(0)
            self._sync_tab_bar_geometry()
            QTimer.singleShot(0, self._sync_tab_bar_geometry)
            self._set_status("Pestaña reiniciada.")
            return

        if idx == self._active_tab_idx:
            self._save_active_tab_state()
        self._tabs.pop(idx)
        self._switching_tab = True
        self.tab_bar.removeTab(idx)
        new_idx = self.tab_bar.currentIndex()
        self._switching_tab = False
        self._load_tab_state(max(0, min(new_idx, len(self._tabs) - 1)))
        self._sync_tab_bar_geometry()
        QTimer.singleShot(0, self._sync_tab_bar_geometry)
        if self.btn_compare.isChecked():
            if len(self._tabs) < 2:
                self.btn_compare.setChecked(False)
            else:
                self._populate_compare_selector()
                self._refresh_compare_view()

    def _on_rename_tab(self, idx: int):
        if not (0 <= idx < len(self._tabs)):
            return
        t = self._tabs[idx]
        name, ok = QInputDialog.getText(self, "Renombrar pestaña", "Nombre de la pestaña:", text=t.title)
        if ok and name.strip():
            t.title = name.strip()
            t.custom_title = True
            self.tab_bar.setTabText(idx, t.title)
            self._sync_tab_bar_geometry()
            QTimer.singleShot(0, self._sync_tab_bar_geometry)
            if self.btn_compare.isChecked():
                self._populate_compare_selector()
                self._refresh_compare_view()

    def _on_viewport_sync(self, source_canvas: BlueprintCanvas, zoom: float, pan_x: float, pan_y: float):
        if self._syncing_vp or not self.btn_compare.isChecked() or not self.chk_sync_view.isChecked():
            return
        target = self.compare_canvas if source_canvas is self.canvas else self.canvas
        if target.layout_data is None:
            return
        self._syncing_vp = True
        try:
            target.set_viewport(zoom, pan_x, pan_y)
        finally:
            self._syncing_vp = False

    def _on_toggle_compare(self, checked: bool):
        if checked and len(self._tabs) < 2:
            self._on_duplicate_tab(switch_to_new=False)
        self.compare_header_bar.setVisible(checked)
        self.compare_canvas.setVisible(checked)
        self.compare_summary_frame.setVisible(checked)
        if checked:
            self._populate_compare_selector()
            self._refresh_compare_view()
            w_tot = max(400, self.compare_hsplit.width())
            self.compare_hsplit.setSizes([w_tot // 2, w_tot - w_tot // 2])
            QTimer.singleShot(25, self._sync_compare_after_layout)
            self._set_status("Modo Comparar activo: ambos planos alineados horizontal y verticalmente.")
        else:
            self._set_status("Modo Comparar desactivado.")

    def _sync_compare_after_layout(self):
        if not self.btn_compare.isChecked():
            return
        w_tot = max(400, self.compare_hsplit.width())
        self.compare_hsplit.setSizes([w_tot // 2, w_tot - w_tot // 2])
        if self.chk_sync_view.isChecked() and self.canvas.layout_data is not None and self.compare_canvas.layout_data is not None:
            self.canvas.fit_view()

    def _on_fit_both_compare(self):
        self._refresh_compare_view()
        self._syncing_vp = True
        try:
            if self.canvas.layout_data is not None:
                self.canvas.fit_view()
            if self.compare_canvas.layout_data is not None:
                self.compare_canvas.fit_view()
        finally:
            self._syncing_vp = False

    # ------------------------------------------------------------------
    # Orca-style Property Search (🔍 + auto-expand + scroll + blink)
    # ------------------------------------------------------------------

    def _build_param_search_catalog(self) -> List[Tuple[str, str, str, QWidget, str]]:
        sec_titles = {k: sec._title for k, sec in self.sections.items()}
        kw_map = {
            "views": "ortograficas frente planta perfil iso caballera 45 perspectiva iram diedro ansi",
            "page": "escala papel a4 a3 hoja tiling solape separacion impresora regla calibracion",
            "section": "corte seccion plano x y z porcentaje mm",
            "title_block": "rotulo iram 4508 formato autor proyecto fecha",
            "lines": "grosores iram 4502 aristas visibles ocultas cota texto espesor",
            "style": "tema blueprint blanco oscuro grilla cotas unidad mm cm in eje vertical malla angulo facetas",
        }
        items: List[Tuple[str, str, str, QWidget, str]] = []
        items.append(("parts", sec_titles.get("parts", "Piezas / Cuerpos"), "Piezas / Cuerpos y Dimensiones", self.lbl_dims, "piezas cuerpos dimensiones solidos"))
        for b in self._param_bindings:
            extra = kw_map.get(b.section_key, "")
            items.append((b.section_key, sec_titles.get(b.section_key, b.section_key), b.display_name, b.label_widget, extra))
        for i, lbl in enumerate(self._rot_name_labels):
            ax = ("X", "Y", "Z")[i]
            items.append(("rotation", sec_titles.get("rotation", "Rotación"), f"Rotación Eje {ax} (±90°)", lbl, "rotacion girar 90 grados eje"))
        items.append(("page", sec_titles.get("page", "Escala, Hoja y Auto-Tiling"), "Calibrar con regla (50 mm)...", self.btn_cal_help, "regla calibrar impresora 50mm"))
        items.append(("title_block", sec_titles.get("title_block", "Rótulo Técnico"), "Editar datos del rótulo...", self.btn_edit_tb, "rotulo encabezado autor institucion fecha calendario"))
        return items

    def _on_search_params(self):
        if not self.sidebar_visible:
            self._toggle_sidebar()
        dlg = ParamSearchDialog(self._build_param_search_catalog(), self)
        if dlg.exec() == QDialog.Accepted and dlg.selected_entry is not None:
            skey, pname, target_w = dlg.selected_entry
            self._focus_and_flash_param(skey, target_w, pname)

    def _focus_and_flash_param(self, section_key: str, target_w: QWidget, display_name: str):
        if not self.sidebar_visible:
            self._toggle_sidebar()
        sec = self.sections.get(section_key)
        if sec is not None and not sec.is_expanded():
            sec.set_expanded(True)
        QApplication.processEvents()
        self.sidebar_scroll.ensureWidgetVisible(target_w, 20, 48)
        self._start_flash_widget(target_w)
        self._set_status(f"Parámetro ubicado: «{display_name}».")

    def _start_flash_widget(self, widget: QWidget):
        self._flash_timer.stop()
        if self._flash_target is not None:
            self._flash_target.setProperty("paramFlash", "off")
            self._repolish(self._flash_target)
        self._flash_target = widget
        self._flash_step = 0
        widget.setProperty("paramFlash", "on")
        self._repolish(widget)
        self._flash_timer.start()

    def _on_flash_tick(self):
        w = self._flash_target
        if w is None:
            self._flash_timer.stop()
            return
        self._flash_step += 1
        if self._flash_step >= 6:
            self._flash_timer.stop()
            w.setProperty("paramFlash", "off")
            self._repolish(w)
            self._flash_target = None
            self._refresh_param_indicators()
            return
        on = (self._flash_step % 2 == 0)
        w.setProperty("paramFlash", "on" if on else "off")
        self._repolish(w)

    # ------------------------------------------------------------------
    # Customizable Hotkeys Engine
    # ------------------------------------------------------------------

    def _on_zoom_in(self):
        self.canvas.zoom_by(1.2)

    def _on_zoom_out(self):
        self.canvas.zoom_by(1.0 / 1.2)

    def _make_hotkey_callback(self, fn):
        def _cb():
            fw = QApplication.focusWidget()
            if isinstance(fw, (QLineEdit, QSpinBox, QDoubleSpinBox, QDateEdit, QKeySequenceEdit)):
                # Only guard unmodified single-key presses while editing text/numbers
                return
            fn()
        return _cb

    def _hotkey_actions_map(self) -> Dict[str, Any]:
        return {
            "open_file": self._on_open_dialog,
            "save_project": self._on_save_project,
            "save_project_as": self._on_save_project_as,
            "print_plan": self._on_print_dialog,
            "export_pdf": self._on_export_pdf,
            "export_png300": lambda: self._on_export_png(300),
            "export_svg": self._on_export_svg,
            "new_tab": self._on_new_tab,
            "dup_tab": lambda: self._on_duplicate_tab(switch_to_new=True),
            "close_tab": lambda: self._on_close_tab(self._active_tab_idx),
            "toggle_compare": lambda: self.btn_compare.toggle(),
            "zoom_in": self._on_zoom_in,
            "zoom_out": self._on_zoom_out,
            "fit_view": lambda: self.canvas.fit_view(),
            "toggle_mosaic": lambda: self.btn_mode_mosaic.toggle(),
            "toggle_hud": lambda: self.btn_hud.toggle(),
            "prev_page": self._on_prev_page,
            "next_page": self._on_next_page,
            "tool_measure": lambda: self.btn_measure.toggle(),
            "tool_radial": lambda: self.btn_radial.toggle(),
            "tool_move_views": lambda: self.btn_move_views.toggle(),
            "toggle_cotas": lambda: self.btn_cotas_panel.toggle(),
            "undo_dim": self._on_undo_dim,
            "redo_dim": self._on_redo_dim,
            "search_params": self._on_search_params,
            "toggle_sidebar": self._toggle_sidebar,
            "reset_all_params": self._on_reset_all_to_factory,
            "toggle_theme": self._toggle_ui_theme,
            "open_settings": lambda: self._on_settings(0),
            "open_help": self._on_about,
        }

    def _apply_hotkeys(self):
        for sc in self._hotkey_shortcuts:
            try:
                sc.setEnabled(False)
                sc.deleteLater()
            except Exception:
                pass
        self._hotkey_shortcuts.clear()

        actions = self._hotkey_actions_map()
        for aid, _cat, _lbl, dseq in HOTKEY_DEFS:
            seq = self._hotkeys.get(aid, dseq).strip()
            fn = actions.get(aid)
            if not seq or fn is None:
                continue
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.WindowShortcut)
            has_mod = any(m in seq for m in ("Ctrl", "Alt", "Shift", "Meta")) or seq.startswith("F") or seq in ("PgUp", "PgDown", "Home", "End")
            sc.activated.connect(fn if has_mod else self._make_hotkey_callback(fn))
            self._hotkey_shortcuts.append(sc)
            if aid == "zoom_in" and seq == "Ctrl++":
                sc_eq = QShortcut(QKeySequence("Ctrl+="), self)
                sc_eq.setContext(Qt.WindowShortcut)
                sc_eq.activated.connect(fn)
                self._hotkey_shortcuts.append(sc_eq)
        self._update_hotkey_tooltips()

    def _update_hotkey_tooltips(self):
        hk = self._hotkeys
        def _fmt(base: str, aid: str) -> str:
            s = hk.get(aid, "")
            return f"{base} ({s})" if s else base
        self.btn_open.setToolTip(_fmt("Abrir modelo 3D o proyecto (.STEP, .STL, .OBJ, .3MF, .GLB, .KN5, .cota3d)", "open_file"))
        if hasattr(self, "btn_save"):
            self.btn_save.setToolTip(_fmt("Guardar proyecto de la pestaña actual (.cota3d)", "save_project"))
        self.btn_print.setToolTip(_fmt("Imprimir directamente en escala exacta 1:1", "print_plan"))
        self.btn_new_tab.setToolTip(_fmt("Nueva pestaña vacía", "new_tab"))
        self.btn_dup_tab.setToolTip(_fmt("Duplicar pestaña actual (comparte el modelo 3D sin RAM extra)", "dup_tab"))
        self.btn_fit.setToolTip(_fmt("Ajustar plano completo en pantalla", "fit_view"))
        self.btn_mode_mosaic.setToolTip(_fmt("Alternar entre vista Mosaico completo y Hoja individual", "toggle_mosaic"))
        self.btn_hud.setToolTip(_fmt("Mostrar metadatos y coordenadas flotantes", "toggle_hud"))
        self.btn_measure.setToolTip(_fmt("Acotar (3 clics): P1 → P2 → posición (Ctrl=imán, Shift=0°/90°)", "tool_measure"))
        self.btn_radial.setToolTip(_fmt("Acotar Diámetro (Ø) o Radio (R) IRAM 4513", "tool_radial"))
        if hasattr(self, "btn_move_views"):
            self.btn_move_views.setToolTip(_fmt("Reubicar libremente Isométrica/Caballera/Corte A-A o Bloque Ortográfico (estilo Sims)", "tool_move_views"))
        self.btn_cotas_panel.setToolTip(_fmt("Mostrar u ocultar el panel derecho de cotas manuales", "toggle_cotas"))
        self.btn_compare.setToolTip(_fmt("Comparar lado a lado gráficos y mediciones con otra pestaña", "toggle_compare"))
        self.btn_collapse_sb.setToolTip(_fmt("Ocultar panel lateral", "toggle_sidebar"))
        self.btn_edge_expand.setToolTip(_fmt("Mostrar panel lateral", "toggle_sidebar"))
        self.btn_search_params.setToolTip(_fmt("Buscar propiedad en el panel lateral", "search_params"))
        self.btn_reset_all_params.setToolTip(_fmt("Restaurar todos los parámetros a valores de fábrica", "reset_all_params"))
        if hasattr(self, "btn_settings"):
            self.btn_settings.setToolTip(_fmt(_tr(self.app_settings.get("language", "es"), "settings"), "open_settings"))
        self.btn_about.setToolTip(_fmt(_tr(self.app_settings.get("language", "es"), "help"), "open_help"))

    def set_hotkey(self, action_id: str, seq: str):
        self._hotkeys[action_id] = QKeySequence(seq).toString(QKeySequence.PortableText) if seq.strip() else ""
        self._apply_hotkeys()
        self._save_all_prefs()

    def reset_all_hotkeys(self):
        self._hotkeys = {aid: dseq for aid, _c, _l, dseq in HOTKEY_DEFS}
        self._apply_hotkeys()
        self._save_all_prefs()
        self._set_status("Todos los atajos restaurados a valores de fábrica.")

    def _populate_compare_selector(self):
        cur_sel_id = self.cmb_compare_tab.currentData()
        active = self._active_tab()
        active_id = active.tab_id if active else -1
        self.cmb_compare_tab.blockSignals(True)
        self.cmb_compare_tab.clear()
        for t in self._tabs:
            if t.tab_id != active_id:
                self.cmb_compare_tab.addItem(t.title, t.tab_id)
        if self.cmb_compare_tab.count() > 0:
            idx = self.cmb_compare_tab.findData(cur_sel_id)
            self.cmb_compare_tab.setCurrentIndex(idx if idx >= 0 else 0)
        self.cmb_compare_tab.blockSignals(False)

    def _format_delta_val(self, val_a: float, val_b: float, unit: str) -> str:
        diff = val_b - val_a
        prec = int(self.app_settings.get("dim_decimals", 2))
        d_txt = format_dim_value(abs(diff), unit, "", decimals=prec)
        if abs(diff) <= 1e-4:
            return "0.00 (Sin cambio)"
        prefix = "+" if diff > 0 else "-"
        pct = f" ({prefix}{abs(diff) / val_a * 100.0:.1f}%)" if val_a > 1e-6 else ""
        return f"{prefix}{d_txt}{pct}"

    def _refresh_compare_view(self):
        if not hasattr(self, "btn_compare") or not self.btn_compare.isChecked():
            return
        self._save_active_tab_state()
        tab_a = self._active_tab()
        if hasattr(self, "lbl_compare_a"):
            self.lbl_compare_a.setText(f"A: {tab_a.title if tab_a else '—'}")
        cmp_id = self.cmb_compare_tab.currentData()
        tab_b = self._find_tab_by_id(int(cmp_id)) if cmp_id is not None else None

        if tab_b is None:
            self.compare_canvas.set_blueprint(None, self._read_config(), "", reset_view=True)
            self.tbl_compare.setRowCount(0)
            return

        cfg_b = self._build_config_from_tab(tab_b)
        if tab_b.current_layout is None and tab_b.model is not None and tab_b.projected_views:
            tab_b.current_layout = compute_layout(tab_b.projected_views, cfg_b, tab_b.model_dims)
        self.compare_canvas.mosaic_mode = tab_b.mosaic_mode
        if tab_b.current_layout is not None:
            self.compare_canvas.current_page = min(tab_b.current_page, max(0, len(tab_b.current_layout.tiles) - 1))
        mname_b = tab_b.model.filename if tab_b.model is not None else ""
        self.compare_canvas.set_blueprint(tab_b.current_layout, cfg_b, mname_b, reset_view=(tab_b.current_layout is None))
        if tab_b.current_layout is not None and self.chk_sync_view.isChecked() and self.canvas.layout_data is not None:
            self.compare_canvas.set_viewport(self.canvas.zoom, self.canvas.pan_x, self.canvas.pan_y)

        title_a = tab_a.title if tab_a else "A"
        title_b = tab_b.title
        self.tbl_compare.setHorizontalHeaderLabels([
            "Medida / Propiedad", f"A: {title_a}", f"B: {title_b}", "Diferencia (B − A)"
        ])
        unit = self._current_dim_unit()
        rows: List[Tuple[str, str, str, str]] = []

        da = tab_a.model_dims if tab_a else (0.0, 0.0, 0.0)
        db = tab_b.model_dims
        prec = int(self.app_settings.get("dim_decimals", 2))
        for axis_i, axis_lbl in enumerate(("Ancho total (X)", "Profundidad total (Y)", "Alto total (Z)")):
            va, vb = da[axis_i], db[axis_i]
            sa = format_dim_value(va, unit, "", decimals=prec) if va > 0 else "—"
            sb = format_dim_value(vb, unit, "", decimals=prec) if vb > 0 else "—"
            sd = self._format_delta_val(va, vb, unit) if (va > 0 and vb > 0) else "—"
            rows.append((axis_lbl, sa, sb, sd))

        cfg_a = self._read_config()
        la = tab_a.current_layout if tab_a else None
        lb = tab_b.current_layout
        esc_a = (f"{'1:1' if abs(la.effective_scale - 1.0) < 1e-3 else f'{la.effective_scale:.2f}:1'} • {len(la.tiles)} hoja(s) {cfg_a.paper_size}") if la else "—"
        esc_b = (f"{'1:1' if abs(lb.effective_scale - 1.0) < 1e-3 else f'{lb.effective_scale:.2f}:1'} • {len(lb.tiles)} hoja(s) {cfg_b.paper_size}") if lb else "—"
        rows.append(("Escala y papel", esc_a, esc_b, "Igual" if esc_a == esc_b else "Distinta"))

        ca = tab_a.custom_dims if tab_a else []
        cb = tab_b.custom_dims
        for i in range(max(len(ca), len(cb))):
            dim_a = ca[i] if i < len(ca) else None
            dim_b = cb[i] if i < len(cb) else None
            lbl_name = f"Cota #{i + 1}"
            if dim_a and dim_a.label.strip():
                lbl_name += f" ({dim_a.label.strip()})"
            elif dim_b and dim_b.label.strip():
                lbl_name += f" ({dim_b.label.strip()})"
            sa = self._dim_default_text(dim_a) if dim_a else "—"
            sb = self._dim_default_text(dim_b) if dim_b else "—"
            sd = self._format_delta_val(dim_a.dist_mm, dim_b.dist_mm, unit) if (dim_a and dim_b) else "Solo en 1 pestaña"
            rows.append((lbl_name, sa, sb, sd))

        self.tbl_compare.setRowCount(len(rows))
        for r_i, vals in enumerate(rows):
            for c_i, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if c_i in (1, 2):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if c_i == 3 and ("+" in val or "-" in val) and val != "—":
                    it.setForeground(QColor(249, 115, 22))
                self.tbl_compare.setItem(r_i, c_i, it)

    def _set_status(self, msg: str):
        self.lbl_status.setText(msg)

    def _toggle_sidebar(self):
        self.sidebar_visible = not self.sidebar_visible
        self._apply_sidebar_visibility()
        self._save_all_prefs()
        QTimer.singleShot(30, self.canvas.fit_view)

    def _apply_sidebar_visibility(self):
        self.sidebar_panel.setVisible(self.sidebar_visible)
        self.btn_edge_expand.setVisible(not self.sidebar_visible)

    def _toggle_ui_theme(self):
        self.ui_light_mode = not self.ui_light_mode
        self.app_settings["ui_theme_mode"] = "light" if self.ui_light_mode else "dark"
        self._apply_ui_theme()
        self._save_all_prefs()

    def _refresh_vector_icons(self):
        col = "#374151" if self.ui_light_mode else "#d4d8e0"
        if hasattr(self, "btn_search_params"):
            self.btn_search_params.setIcon(_make_vector_icon("search", col, 15))
        if hasattr(self, "btn_reset_all_params"):
            self.btn_reset_all_params.setIcon(_make_vector_icon("reset", col, 15))
        if hasattr(self, "btn_collapse_sb"):
            self.btn_collapse_sb.setIcon(_make_vector_icon("collapse_left", col, 15))
        if hasattr(self, "btn_edge_expand"):
            self.btn_edge_expand.setIcon(_make_vector_icon("collapse_right", col, 13))
        if hasattr(self, "btn_new_tab"):
            self.btn_new_tab.setIcon(_make_vector_icon("plus", col, 13))
        if hasattr(self, "btn_close_cmp"):
            self.btn_close_cmp.setIcon(_make_vector_icon("close", col, 13))
        if hasattr(self, "btn_close_cotas"):
            self.btn_close_cotas.setIcon(_make_vector_icon("collapse_right", col, 15))
        orange_reset = _make_vector_icon("reset", "#ea580c" if self.ui_light_mode else "#f97316", 13)
        for b in getattr(self, "_param_bindings", ()):
            if b.reset_btn is not None:
                b.reset_btn.setIcon(orange_reset)
        for rb in getattr(self, "_rot_reset_btns", ()):
            if rb is not None:
                rb.setIcon(orange_reset)

    def _apply_ui_theme(self):
        app = QApplication.instance()
        if app is not None:
            qss = LIGHT_QSS if self.ui_light_mode else DARK_QSS
            if self.app_settings.get("ui_compact", False):
                qss = qss + "\n" + COMPACT_QSS_OVERRIDE
            app.setStyleSheet(qss)
        self._refresh_vector_icons()
        self._sync_tab_bar_geometry()
        QTimer.singleShot(0, self._sync_tab_bar_geometry)
        lang = self.app_settings.get("language", "es")
        self.btn_ui_theme.setText("☾" if self.ui_light_mode else "☀")
        self.btn_ui_theme.setToolTip(_tr(lang, "theme_to_dark" if self.ui_light_mode else "theme_to_light"))
        self.canvas.set_light_ui(self.ui_light_mode)
        if hasattr(self, "compare_canvas"):
            self.compare_canvas.set_light_ui(self.ui_light_mode)
        self.progress_bar.set_light_ui(self.ui_light_mode)

    def _apply_language(self):
        lang = self.app_settings.get("language", "es")
        self.btn_open.setText(_tr(lang, "open"))
        if hasattr(self, "btn_save"):
            self.btn_save.setText(_tr(lang, "save_btn"))
            self.act_save_proj.setText(_tr(lang, "save_act"))
            self.act_save_proj_as.setText(_tr(lang, "save_as_act"))
        if self.model is None:
            self.btn_file_pill.setText(_tr(lang, "no_model"))
        self.btn_print.setText(_tr(lang, "print"))
        self.btn_export.setText(_tr(lang, "export"))
        self.lbl_sidebar_hdr.setText(_tr(lang, "sidebar_hdr"))
        for skey, sec in self.sections.items():
            tkey = f"sec_{skey}"
            if tkey in I18N_UI["es"]:
                sec._title = _tr(lang, tkey)
                sec._apply_state(sec.is_expanded())
        self.btn_fit.setText(_tr(lang, "fit_view"))
        self.btn_mode_mosaic.setText(_tr(lang, "mosaic" if self.btn_mode_mosaic.isChecked() else "single_page"))
        self.btn_hud.setText(_tr(lang, "hud"))
        self.btn_measure.setText(_tr(lang, "measure"))
        self.btn_radial.setText(_tr(lang, "radial"))
        if hasattr(self, "btn_move_views"):
            self.btn_move_views.setText(_tr(lang, "move_views"))
        self.btn_cotas_panel.setText(f"{_tr(lang, 'cotas')} ({len(self.custom_dims)})")
        self.btn_compare.setText(_tr(lang, "compare"))
        self.btn_prev_page.setText(_tr(lang, "prev"))
        self.btn_next_page.setText(_tr(lang, "next"))
        self.btn_dup_tab.setText(_tr(lang, "duplicate"))
        self.lbl_cotas_hdr.setText(_tr(lang, "cotas_hdr"))
        self.lbl_compare_title.setText(_tr(lang, "compare_hdr"))
        self.btn_fit_both.setText(_tr(lang, "fit_both"))
        self.chk_sync_view.setText(_tr(lang, "sync_view"))
        self._update_hotkey_tooltips()

    def apply_app_settings(
        self,
        new_settings: Dict[str, Any],
        new_log_level: Optional[str] = None,
        save: bool = True,
        force: bool = False,
    ) -> set:
        old_s = dict(self.app_settings)
        s = normalize_app_settings(new_settings)
        changed = {k for k in s if s[k] != old_s.get(k)}

        norm_lvl = _normalize_log_level(new_log_level) if new_log_level is not None else None
        log_lvl_changed = (norm_lvl is not None and norm_lvl != get_log_level())

        if not force and not changed and not log_lvl_changed:
            self._set_status("Sin cambios pendientes en Ajustes.")
            return set()

        self.app_settings = s

        # 1) Expensive full-app QSS re-polish ONLY if theme or compact density actually changed!
        if force or bool(changed & {"ui_theme_mode", "ui_compact"}):
            tm = s["ui_theme_mode"]
            if tm == "system":
                self.ui_light_mode = _detect_system_light_mode()
            else:
                self.ui_light_mode = (tm == "light")
            self._apply_ui_theme()

        # 2) Sidebar wheel / middle-click toggles
        if force or bool(changed & {"sidebar_wheel_protect", "middle_click_reset"}):
            self._reset_filter.wheel_protect_enabled = s["sidebar_wheel_protect"]
            self._reset_filter.middle_reset_enabled = s["middle_click_reset"]

        # 3) Canvas viewport / OSNAP / preview quality
        canvas_keys = {
            "zoom_sensitivity", "invert_zoom", "pan_button",
            "osnap_radius_px", "osnap_always_on", "preview_quality",
            "tile_cache_limit", "fast_pan_aa", "language",
        }
        if force or bool(changed & canvas_keys):
            self.canvas.apply_canvas_settings(s)
            if hasattr(self, "compare_canvas"):
                self.compare_canvas.apply_canvas_settings(s)

        # 4) Logging lifecycle & level
        if force or bool(changed & {"log_max_kb", "log_retention_files"}):
            configure_logging(s["log_max_kb"], s["log_retention_files"])
        if log_lvl_changed and norm_lvl is not None:
            set_log_level(norm_lvl)

        # 5) Live chrome language
        if force or "language" in changed:
            self._apply_language()

        # 6) Decimal precision rebuild
        if "dim_decimals" in changed:
            self._refresh_cotas_list()
            if self.model is not None:
                self._rebuild_layout_only(reset_view=False)
            else:
                self._refresh_compare_view()

        # 7) Blender-style autosave timer
        if force or bool(changed & {"autosave_enabled", "autosave_interval_min"}):
            self._configure_autosave_timer()

        if save:
            self._save_all_prefs()
        self._set_status("Ajustes aplicados y guardados.")
        return changed

    def _configure_autosave_timer(self):
        if self.app_settings.get("autosave_enabled", True):
            mins = max(1, min(60, int(self.app_settings.get("autosave_interval_min", 3))))
            self._autosave_timer.start(mins * 60 * 1000)
        else:
            self._autosave_timer.stop()

    def _on_autosave_tick(self):
        if self._has_running_workers():
            return
        self.run_autosave_now()

    def run_autosave_now(self) -> List[str]:
        """Save recovery .cota3d snapshots per tab (and optionally update saved project files)."""
        self._save_active_tab_state()
        written: List[str] = []
        os.makedirs(AUTOSAVE_DIR, exist_ok=True)
        overwrite_saved = bool(self.app_settings.get("autosave_overwrite_saved", False))

        for idx, t in enumerate(self._tabs):
            if t.model is None:
                continue
            was_dirty = bool(t.project_dirty)
            if t.project_path and was_dirty and overwrite_saved:
                try:
                    payload = self._serialize_tab_project(t, t.project_path)
                    with open(t.project_path, "w", encoding="utf-8") as fh:
                        json.dump(payload, fh, ensure_ascii=False, indent=2)
                    t.project_dirty = False
                    self._update_tab_title_display(idx)
                    written.append(t.project_path)
                except Exception as exc:
                    log_event("WARNING", f"No se pudo autoguardar {t.project_path}: {exc}")

            if was_dirty or not t.project_path:
                stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", os.path.splitext(t.model.filename)[0] or f"tab{t.tab_id}")
                rec_path = os.path.join(AUTOSAVE_DIR, f"{stem}_tab{t.tab_id}_autosave{PROJECT_EXT}")
                try:
                    payload = self._serialize_tab_project(t, rec_path)
                    with open(rec_path, "w", encoding="utf-8") as fh:
                        json.dump(payload, fh, ensure_ascii=False, indent=2)
                    written.append(rec_path)
                except Exception as exc:
                    log_event("WARNING", f"Fallo al escribir respaldo autosave {rec_path}: {exc}")

        try:
            rec_files = [
                (os.path.getmtime(os.path.join(AUTOSAVE_DIR, fn)), os.path.join(AUTOSAVE_DIR, fn))
                for fn in os.listdir(AUTOSAVE_DIR)
                if fn.endswith(PROJECT_EXT)
            ]
            rec_files.sort(reverse=True)
            for _mt, old_f in rec_files[20:]:
                os.remove(old_f)
        except Exception:
            pass

        if written:
            log_event("DEBUG", f"Autoguardado completado ({len(written)} archivo/s).")
            self._set_status(f"Autoguardado completado ({len(written)} plano/s).")
        return written

    def _sync_tab_bar_geometry(self):
        """Refresh compact tab bar sizeHint and match '+' button height without clamping maxWidth."""
        if not hasattr(self, "tab_bar") or not hasattr(self, "btn_new_tab"):
            return
        self.tab_bar.updateGeometry()
        n = self.tab_bar.count()
        tab_h = max(25, self.tab_bar.sizeHint().height())
        if n > 0:
            r0 = self.tab_bar.tabRect(0)
            if r0.height() > 0:
                tab_h = max(25, r0.height())
        self.btn_new_tab.setFixedSize(30, tab_h)

    def _update_tab_title_display(self, idx: int):
        if not (0 <= idx < len(self._tabs)):
            return
        t = self._tabs[idx]
        suffix = " *" if (t.project_path and t.project_dirty) else ""
        self.tab_bar.setTabText(idx, f"{t.title}{suffix}")
        self._sync_tab_bar_geometry()
        QTimer.singleShot(0, self._sync_tab_bar_geometry)

    def _mark_active_tab_dirty(self):
        if self._switching_tab or self._restoring_project_clean:
            return
        t = self._active_tab()
        if t is None or self.model is None:
            return
        if not t.project_dirty:
            t.project_dirty = True
            self._update_tab_title_display(self._active_tab_idx)

    def _serialize_tab_project(self, tab: TabState, target_path: str) -> Dict[str, Any]:
        assert tab.model is not None
        proj_dir = os.path.dirname(os.path.abspath(target_path))
        abs_model = os.path.abspath(tab.model.filepath)
        try:
            rel_model = os.path.relpath(abs_model, proj_dir)
        except Exception:
            rel_model = abs_model
        return {
            "format": "Cota3D Project",
            "schema_version": PROJECT_SCHEMA_VERSION,
            "app_version": APP_VERSION,
            "saved_at": datetime.datetime.now().isoformat(timespec="seconds"),
            "tab_title": tab.title,
            "model": {
                "filepath_abs": abs_model,
                "filepath_rel": rel_model,
                "filename": tab.model.filename,
                "kind": tab.model.kind,
            },
            "parts_enabled": list(tab.parts_enabled),
            "rot_deg": list(tab.rot_deg),
            "sec_ratio": float(tab.sec_ratio),
            "prefs": copy.deepcopy(tab.prefs),
            "title_block": dataclasses.asdict(tab.title_block),
            "custom_dims": [dataclasses.asdict(cd) for cd in tab.custom_dims],
            "view_offsets": {k: [float(v[0]), float(v[1])] for k, v in tab.view_offsets.items()},
            "view_state": {
                "mosaic_mode": bool(tab.mosaic_mode),
                "show_hud": bool(tab.show_hud),
                "current_page": int(tab.current_page),
            },
        }

    def save_project_to(self, filepath: str) -> str:
        """Save ONLY the active tab as an editable .cota3d project file."""
        if self.model is None:
            raise ValueError("No hay ningún modelo cargado en la pestaña activa para guardar.")
        if not filepath.lower().endswith(PROJECT_EXT):
            filepath = f"{filepath}{PROJECT_EXT}"
        filepath = os.path.abspath(filepath)
        self._save_active_tab_state()
        tab = self._active_tab()
        assert tab is not None
        proj_name = os.path.splitext(os.path.basename(filepath))[0]
        tab.title = proj_name
        tab.custom_title = True
        payload = self._serialize_tab_project(tab, filepath)
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        tab.project_path = filepath
        tab.project_dirty = False
        self._update_tab_title_display(self._active_tab_idx)
        self.last_dir = os.path.dirname(filepath)
        self._save_all_prefs()
        self._set_status(f"Proyecto guardado: {os.path.basename(filepath)}")
        log_event("INFO", f"Proyecto .cota3d guardado: {filepath}")
        return filepath

    def _on_save_project(self):
        if self.model is None:
            return
        tab = self._active_tab()
        if tab is not None and tab.project_path and os.path.isdir(os.path.dirname(tab.project_path)):
            try:
                self.save_project_to(tab.project_path)
            except Exception as exc:
                QMessageBox.critical(self, "Error al guardar proyecto", str(exc))
            return
        self._on_save_project_as()

    def _on_save_project_as(self):
        if self.model is None:
            return
        tab = self._active_tab()
        base = (
            tab.project_path
            if tab and tab.project_path
            else os.path.join(
                self.last_dir if self.last_dir and os.path.isdir(self.last_dir) else os.path.dirname(self.model.filepath),
                f"{os.path.splitext(self.model.filename)[0]}{PROJECT_EXT}",
            )
        )
        path, _ = QFileDialog.getSaveFileName(self, "Guardar proyecto Cota3D", base, f"Proyecto Cota3D (*{PROJECT_EXT})")
        if not path:
            return
        try:
            self.save_project_to(path)
        except Exception as exc:
            QMessageBox.critical(self, "Error al guardar proyecto", str(exc))

    def open_project_file(self, project_path: str, relink_resolver=None) -> bool:
        """Open a saved .cota3d project file into the current empty tab (or a new tab)."""
        abs_proj = os.path.abspath(project_path)
        try:
            with open(abs_proj, "r", encoding="utf-8") as fh:
                payload = json.load(fh)
            if not isinstance(payload, dict) or "model" not in payload:
                raise ValueError("El archivo .cota3d no tiene una estructura de proyecto válida.")
        except Exception as exc:
            QMessageBox.critical(self, "Error al abrir proyecto", str(exc))
            return False

        proj_dir = os.path.dirname(abs_proj)
        m_info = payload.get("model", {}) if isinstance(payload.get("model"), dict) else {}
        rel_p = str(m_info.get("filepath_rel", "") or "")
        abs_p = str(m_info.get("filepath_abs", "") or "")
        fname = str(m_info.get("filename", "") or "")

        candidates = []
        if rel_p:
            candidates.append(os.path.normpath(os.path.join(proj_dir, rel_p)))
        if abs_p:
            candidates.append(abs_p)
        if fname:
            candidates.append(os.path.join(proj_dir, fname))

        resolved_model = next((c for c in candidates if c and os.path.isfile(c)), "")
        if not resolved_model:
            if relink_resolver is not None:
                cand = str(relink_resolver(fname, proj_dir) or "")
                if cand and os.path.isfile(cand):
                    resolved_model = os.path.abspath(cand)
            else:
                ans = QMessageBox.question(
                    self,
                    "Modelo 3D no encontrado",
                    f"No se encontró el archivo 3D original «{fname or abs_p}» vinculado a este proyecto.\n"
                    "¿Querés buscar manualmente su nueva ubicación?",
                    QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.Yes,
                )
                if ans == QMessageBox.Yes:
                    ext_pats = " ".join(f"*{e} *{e.upper()}" for e in MODEL_EXTS)
                    picked, _ = QFileDialog.getOpenFileName(
                        self,
                        f"Buscar modelo 3D ({fname})",
                        proj_dir,
                        f"Modelos 3D ({ext_pats});;Todos (*.*)",
                    )
                    if picked and os.path.isfile(picked):
                        resolved_model = os.path.abspath(picked)

        if not resolved_model:
            self._set_status("Apertura de proyecto cancelada: modelo 3D faltante.")
            return False

        if self.model is not None:
            self._on_new_tab()

        self.last_dir = proj_dir
        self.open_file(resolved_model, project_payload=(abs_proj, payload))
        return True

    def apply_work_defaults_to_current(self):
        s = self.app_settings
        self.title_block.author = s["default_author"]
        self.title_block.header = s["default_header"]
        self.title_block.style = "iram" if int(s["default_tb_style"]) == 1 else "compact"
        cur_p = self._collect_profile_prefs()
        cur_p.update({
            "standard": int(s["default_standard"]),
            "paper_name": str(s["default_paper"]),
            "dim_unit": int(s["default_dim_unit"]),
            "tb_style": int(s["default_tb_style"]),
            "cal_x": float(s["default_cal_x"]),
            "cal_y": float(s["default_cal_y"]),
        })
        self._apply_prefs_dict(cur_p, include_ui_flags=False)
        self._refresh_cotas_list()
        self._refresh_param_indicators()
        self._save_all_prefs()
        if self.model is not None:
            self._rebuild_layout_only(reset_view=False)

    def import_full_config(self, data: Dict[str, Any]):
        if "hotkeys" in data and isinstance(data["hotkeys"], dict):
            self._hotkeys = {aid: str(data["hotkeys"].get(aid, dseq)) for aid, _c, _l, dseq in HOTKEY_DEFS}
            self._apply_hotkeys()
        if "title_block" in data and isinstance(data["title_block"], dict):
            self.title_block = title_block_from_dict(data["title_block"])
        if "prefs" in data and isinstance(data["prefs"], dict):
            self._apply_prefs_dict(data["prefs"], include_ui_flags=True)
        new_lvl = str(data["log_level"]) if "log_level" in data else None
        self.apply_app_settings(data.get("app_settings", self.app_settings), new_log_level=new_lvl, save=True)
        if self.model is not None:
            self._rebuild_layout_only(reset_view=False)

    def _on_settings(self, initial_page: int = 0):
        SettingsDialog(self, initial_page=initial_page, parent=self).exec()

    def _on_about(self):
        AboutDialog(self).exec()

    def _on_calibrate_printer(self):
        dlg = PrinterCalDialog(self.spn_cal_x.value(), self.spn_cal_y.value(), self)
        if dlg.exec() == QDialog.Accepted:
            fx, fy = dlg.get_factors()
            self.spn_cal_x.setValue(fx)
            self.spn_cal_y.setValue(fy)
            self._save_all_prefs()
            self._set_status(f"Calibración de impresora guardada: X={fx:.2f}%, Y={fy:.2f}%.")

    def _on_toggle_cotas_panel(self, checked: bool):
        self.cotas_panel.setVisible(checked)
        QTimer.singleShot(30, self.canvas.fit_view)

    def _current_dim_unit(self) -> str:
        return ["mm", "cm", "m", "in"][self.cmb_dim_unit.currentIndex()]

    def _on_dim_unit_changed(self):
        self._refresh_cotas_list()
        self._rebuild_layout_only(reset_view=False)

    def _dim_default_text(self, cd: CustomDimension) -> str:
        k = getattr(cd, "kind", "linear")
        u = getattr(cd, "unit", "") or self._current_dim_unit()
        pref = "Ø " if k == "diameter" else ("R " if k == "radius" else "")
        prec = int(self.app_settings.get("dim_decimals", 2))
        return format_dim_value(cd.dist_mm, u, pref, decimals=prec)

    def _refresh_cotas_list(self):
        self.list_cotas.blockSignals(True)
        self.list_cotas.clear()
        for i, cd in enumerate(self.custom_dims):
            txt = cd.label.strip() if cd.label.strip() else self._dim_default_text(cd)
            item = QListWidgetItem(f"#{i + 1}  {txt}")
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if cd.visible else Qt.Unchecked)
            item.setData(Qt.UserRole, i)
            self.list_cotas.addItem(item)
        self.list_cotas.blockSignals(False)
        lang = self.app_settings.get("language", "es")
        self.btn_cotas_panel.setText(f"{_tr(lang, 'cotas')} ({len(self.custom_dims)})")

    def _snapshot_dims(self) -> List[CustomDimension]:
        return [dataclasses.replace(cd) for cd in self.custom_dims]

    def _clone_undo_entry(self, e: _UndoEntry) -> _UndoEntry:
        return _UndoEntry(
            label=e.label,
            prefs=copy.deepcopy(e.prefs),
            rot_deg=list(e.rot_deg),
            sec_ratio=float(e.sec_ratio),
            parts_enabled=list(e.parts_enabled),
            title_block=dataclasses.replace(e.title_block),
            custom_dims=[dataclasses.replace(cd) for cd in e.custom_dims],
            view_offsets={k: (float(v[0]), float(v[1])) for k, v in e.view_offsets.items()},
            timestamp=float(e.timestamp),
            coalesce_key=e.coalesce_key,
        )

    def _capture_undo_state(self, label: str = "", coalesce_key: str = "") -> _UndoEntry:
        return _UndoEntry(
            label=label or "Cambio",
            prefs=self._collect_profile_prefs(),
            rot_deg=list(self.rot_deg),
            sec_ratio=round(float(self._sec_ratio), 5),
            parts_enabled=[p.enabled for p in self.model.parts] if self.model is not None else [],
            title_block=dataclasses.replace(self.title_block),
            custom_dims=self._snapshot_dims(),
            view_offsets={k: (float(v[0]), float(v[1])) for k, v in self.view_offsets.items()},
            timestamp=time.monotonic(),
            coalesce_key=coalesce_key,
        )

    def _undo_states_equal(self, a: _UndoEntry, b: _UndoEntry) -> bool:
        return (
            _values_equal(a.prefs, b.prefs)
            and a.rot_deg == b.rot_deg
            and abs(a.sec_ratio - b.sec_ratio) < 1e-4
            and a.parts_enabled == b.parts_enabled
            and a.title_block == b.title_block
            and a.custom_dims == b.custom_dims
            and _values_equal(a.view_offsets, b.view_offsets)
        )

    def _update_dim_undo_buttons(self):
        if hasattr(self, "btn_undo_c"):
            self.btn_undo_c.setEnabled(bool(self._history_undo))
        if hasattr(self, "btn_redo_c"):
            self.btn_redo_c.setEnabled(bool(self._history_redo))

    def _reset_undo_history(self):
        self._history_undo.clear()
        self._history_redo.clear()
        self._last_undo_state = self._capture_undo_state("Inicio")
        self._update_dim_undo_buttons()

    def _record_undo_checkpoint(self, label: str, coalesce_key: str = ""):
        if self._applying_undo or self._switching_tab or self._restoring_project_clean:
            return
        cur = self._capture_undo_state(label, coalesce_key)
        if self._last_undo_state is None:
            self._last_undo_state = cur
            return
        if self._undo_states_equal(self._last_undo_state, cur):
            return
        if not coalesce_key:
            diff_keys = {
                k for k in cur.prefs
                if not _values_equal(self._last_undo_state.prefs.get(k), cur.prefs.get(k))
            } - {"line_preset"}
            if len(diff_keys) == 1:
                dk = next(iter(diff_keys))
                if dk in ("gap", "overlap", "cal_x", "cal_y", "grid_step", "vis_w", "hid_w", "dim_w", "dim_txt", "crease", "sec_pos"):
                    coalesce_key = f"pref_{dk}"
                    cur.coalesce_key = coalesce_key
        if (
            coalesce_key
            and self._history_undo
            and self._last_undo_state.coalesce_key == coalesce_key
            and (cur.timestamp - self._last_undo_state.timestamp) <= 0.45
        ):
            # Merge rapid sequential adjustments (sliders/spinboxes) into one undo step
            self._last_undo_state = cur
        else:
            prev_snap = self._clone_undo_entry(self._last_undo_state)
            prev_snap.label = label
            self._history_undo.append(prev_snap)
            if len(self._history_undo) > 50:
                self._history_undo.pop(0)
            self._history_redo.clear()
            self._last_undo_state = cur
        self._update_dim_undo_buttons()

    def _push_dims_undo(self, snapshot: Optional[List[CustomDimension]] = None):
        if self._applying_undo:
            return
        if snapshot is not None and self._last_undo_state is not None:
            self._last_undo_state.custom_dims = [dataclasses.replace(cd) for cd in snapshot]
        elif self._last_undo_state is None:
            self._last_undo_state = self._capture_undo_state("Cotas")

    def _restore_undo_state(self, target: _UndoEntry):
        prev = self._last_undo_state or self._capture_undo_state()
        need_proj = (
            prev.prefs.get("views") != target.prefs.get("views")
            or prev.prefs.get("up_axis") != target.prefs.get("up_axis")
            or prev.prefs.get("units") != target.prefs.get("units")
            or prev.prefs.get("crease") != target.prefs.get("crease")
            or prev.prefs.get("show_hidden") != target.prefs.get("show_hidden")
            or prev.rot_deg != target.rot_deg
            or prev.parts_enabled != target.parts_enabled
        )
        need_sec = (
            prev.prefs.get("sec_active") != target.prefs.get("sec_active")
            or prev.prefs.get("sec_axis") != target.prefs.get("sec_axis")
            or abs(prev.sec_ratio - target.sec_ratio) > 1e-4
        )

        self._applying_undo = True
        try:
            self.rot_deg = list(target.rot_deg)
            for i, lbl in enumerate(self.lbl_rot_vals):
                lbl.setText(f"{self.rot_deg[i]}°")
            self.title_block = dataclasses.replace(target.title_block)
            self._sec_ratio = float(target.sec_ratio)
            self.custom_dims = [dataclasses.replace(cd) for cd in target.custom_dims]
            self.view_offsets = {k: (float(v[0]), float(v[1])) for k, v in target.view_offsets.items()}
            if self.model is not None and len(target.parts_enabled) == len(self.model.parts):
                self._apply_tab_parts_mask(self.model, target.parts_enabled)
                cur_t = self._active_tab()
                if cur_t is not None:
                    cur_t.parts_enabled = list(target.parts_enabled)
                self.list_parts.blockSignals(True)
                for i in range(self.list_parts.count()):
                    self.list_parts.item(i).setCheckState(Qt.Checked if target.parts_enabled[i] else Qt.Unchecked)
                self.list_parts.blockSignals(False)

            self._apply_prefs_dict(copy.deepcopy(target.prefs), include_ui_flags=False)
            self._last_undo_state = self._clone_undo_entry(target)
            self._refresh_cotas_list()
            self._refresh_param_indicators()
            self._save_all_prefs()
            if self.model is not None:
                if need_proj:
                    self._start_projection()
                elif need_sec:
                    self._refresh_section_view()
                else:
                    self._rebuild_layout_only(reset_view=False)
            else:
                self._save_active_tab_state()
        finally:
            self._applying_undo = False

    def _on_undo_dim(self):
        if not self._history_undo:
            return
        cur_state = self._clone_undo_entry(self._last_undo_state or self._capture_undo_state())
        prev_state = self._history_undo.pop()
        cur_state.label = prev_state.label
        self._history_redo.append(cur_state)
        self._restore_undo_state(prev_state)
        self._update_dim_undo_buttons()
        self._set_status(f"Deshacer ({prev_state.label}) — {len(self._history_undo)} paso/s restantes.")

    def _on_redo_dim(self):
        if not self._history_redo:
            return
        cur_state = self._clone_undo_entry(self._last_undo_state or self._capture_undo_state())
        next_state = self._history_redo.pop()
        cur_state.label = next_state.label
        self._history_undo.append(cur_state)
        self._restore_undo_state(next_state)
        self._update_dim_undo_buttons()
        self._set_status(f"Rehacer ({next_state.label}).")

    def _on_cota_item_toggled(self, item: QListWidgetItem):
        idx = item.data(Qt.UserRole)
        if 0 <= idx < len(self.custom_dims):
            new_vis = (item.checkState() == Qt.Checked)
            if self.custom_dims[idx].visible != new_vis:
                self._push_dims_undo()
                self.custom_dims[idx].visible = new_vis
                self._rebuild_layout_only(reset_view=False, undo_label="Visibilidad de cota", undo_coalesce="")

    def _on_edit_selected_cota(self):
        row = self.list_cotas.currentRow()
        if not (0 <= row < len(self.custom_dims)):
            return
        cd = self.custom_dims[row]
        dlg = EditDimensionDialog(cd, self._current_dim_unit(), self)
        if dlg.exec() == QDialog.Accepted:
            new_unit, new_lbl = dlg.get_values()
            if cd.unit != new_unit or cd.label != new_lbl:
                self._push_dims_undo()
                cd.unit = new_unit
                cd.label = new_lbl
                self._refresh_cotas_list()
                self._rebuild_layout_only(reset_view=False, undo_label="Editar texto de cota", undo_coalesce="")

    def _on_delete_selected_cota(self):
        row = self.list_cotas.currentRow()
        if not (0 <= row < len(self.custom_dims)):
            return
        self._push_dims_undo()
        self.custom_dims.pop(row)
        self._refresh_cotas_list()
        self._rebuild_layout_only(reset_view=False, undo_label="Borrar cota", undo_coalesce="")
        self._set_status("Cota eliminada (Ctrl+Z para deshacer).")

    def _on_measure_toggled(self, checked: bool):
        if checked:
            for other in (self.btn_radial, self.btn_move_views):
                if other.isChecked():
                    other.blockSignals(True)
                    other.setChecked(False)
                    other.blockSignals(False)
        self.canvas.set_measure_mode(checked)
        if checked:
            self._set_status("Acotar: Clic 1 (P1) → Clic 2 (P2) → Clic 3 (ubicar cota). Ctrl=imán, Shift=0°/90°, Esc=cancelar, Ctrl+Z=deshacer.")
        else:
            self._set_status("Regla lineal desactivada.")

    def _on_radial_toggled(self, checked: bool):
        if checked:
            for other in (self.btn_measure, self.btn_move_views):
                if other.isChecked():
                    other.blockSignals(True)
                    other.setChecked(False)
                    other.blockSignals(False)
        self.canvas.set_radial_mode(checked)
        if checked:
            self._set_status("Acotar Ø / R (IRAM 4513): Clic 1 sobre círculo o arco → Clic 2 para ubicar (Clic der. Ø↔R, Esc=cancelar, Ctrl+Z=deshacer).")
        else:
            self._set_status("Herramienta Ø / R desactivada.")

    def _on_move_views_toggled(self, checked: bool):
        if checked:
            for other in (self.btn_measure, self.btn_radial):
                if other.isChecked():
                    other.blockSignals(True)
                    other.setChecked(False)
                    other.blockSignals(False)
        self.canvas.set_move_views_mode(checked)
        if checked:
            self._set_status(
                "Mover vistas: arrastrá para mover (auto-acomodo inteligente), Ctrl+clic o caja para mover varias juntas, clic der. = menú, 2× clic = auto."
            )
        else:
            self._set_status("Modo Mover vistas desactivado.")

    def _on_views_offsets_committed(self, updates: Dict[str, Tuple[float, float]]):
        if not updates:
            return
        for k, val in updates.items():
            self.view_offsets[str(k)] = (round(float(val[0]), 2), round(float(val[1]), 2))
        lbl = ", ".join("Bloque" if k == "__ortho__" else k.upper() for k in updates)
        self._rebuild_layout_only(reset_view=False, undo_label=f"Mover ({lbl})", undo_coalesce="")
        self._set_status(f"Reubicado: {lbl} (Ctrl+Z para deshacer, 2× clic para volver a automático).")

    def _on_view_offsets_reset(self, keys: List[str]):
        if not self.view_offsets:
            return
        if not keys:
            self.view_offsets.clear()
            lbl = "Todas las vistas"
        else:
            removed = [k for k in keys if self.view_offsets.pop(k, None) is not None]
            if not removed:
                return
            lbl = ", ".join("Bloque" if k == "__ortho__" else k.upper() for k in removed)
        self._rebuild_layout_only(reset_view=False, undo_label=f"Auto-ubicar ({lbl})", undo_coalesce="")
        self._set_status(f"{lbl}: devuelta(s) a posición automática según norma.")

    def _on_measurement_drag_started(self):
        self._pending_drag_snapshot = self._snapshot_dims()

    def _on_measurements_changed(self):
        if self._pending_drag_snapshot is not None:
            self._push_dims_undo(self._pending_drag_snapshot)
            self._pending_drag_snapshot = None
        self._refresh_cotas_list()
        self._save_active_tab_state()
        self._refresh_compare_view()
        self._record_undo_checkpoint("Editar cota")
        self._set_status("Cota actualizada (Ctrl+Z para deshacer).")

    def _on_measurement_added(self, cd: CustomDimension):
        self._push_dims_undo()
        self.custom_dims.append(cd)
        self._refresh_cotas_list()
        if not self.btn_cotas_panel.isChecked():
            self.btn_cotas_panel.setChecked(True)
        self._rebuild_layout_only(reset_view=False, undo_label="Agregar cota", undo_coalesce="")
        self._set_status(f"Cota agregada: {self._dim_default_text(cd)} ({len(self.custom_dims)} cota/s manuales).")

    def _on_clear_measurements(self):
        if not self.custom_dims:
            return
        self._push_dims_undo()
        self.custom_dims.clear()
        self._refresh_cotas_list()
        self._rebuild_layout_only(reset_view=False, undo_label="Limpiar cotas", undo_coalesce="")
        self._set_status("Cotas manuales eliminadas (Ctrl+Z para deshacer).")

    def _on_hud_toggled(self, checked: bool):
        self.canvas.set_show_hud(checked)
        self._save_all_prefs()

    def _refresh_metadata_hud(self):
        if self.model is None:
            self.canvas.set_metadata([])
            return
        try:
            fsize = os.path.getsize(self.model.filepath)
            size_str = f"{fsize / (1024 * 1024):.2f} MB" if fsize >= 1024 * 1024 else f"{fsize / 1024.0:.1f} KB"
        except Exception:
            size_str = "—"
        ext = os.path.splitext(self.model.filename)[1].upper().lstrip(".")
        n_parts = len(self.model.parts)
        en_parts = sum(1 for p in self.model.parts if p.enabled)
        lines = [
            f"ARCHIVO: {self.model.filename[:32]}",
            f"Formato: {ext} ({'CAD Vectorial' if self.model.kind == 'cad' else 'Malla 3D'}) • {size_str}",
            f"Piezas:  {en_parts}/{n_parts} activas",
        ]
        if self.model.kind == "mesh":
            n_tri = self.model.total_faces
            n_v = sum(len(p.vertices) for p in self.model.parts if p.vertices is not None)
            lines.append(f"Malla:   {n_tri:,} triángulos • {n_v:,} vértices")
        dx, dy, dz = self.model_dims
        lines.append(f"BBox:    {dx:.2f} × {dy:.2f} × {dz:.2f} mm")
        if self.current_layout:
            s = self.current_layout.effective_scale
            s_str = "1:1" if abs(s - 1.0) < 1e-3 else f"{s:.3f}:1"
            lines.append(f"Escala:  {s_str} • Rot: ({self.rot_deg[0]}°, {self.rot_deg[1]}°, {self.rot_deg[2]}°)")
        self.canvas.set_metadata(lines)

    # ------------------------------------------------------------------
    # Rotation, Section, Title Block & Line Weights
    # ------------------------------------------------------------------

    def _rotate_axis(self, axis_idx: int, delta_deg: int):
        self.rot_deg[axis_idx] = (self.rot_deg[axis_idx] + delta_deg) % 360
        self.lbl_rot_vals[axis_idx].setText(f"{self.rot_deg[axis_idx]}°")
        self._refresh_param_indicators()
        self._record_undo_checkpoint("Rotación del modelo", coalesce_key="rot")
        self._schedule_projection()

    def _reset_rotation(self):
        self.rot_deg = [0, 0, 0]
        for lbl in self.lbl_rot_vals:
            lbl.setText("0°")
        self._refresh_param_indicators()
        self._record_undo_checkpoint("Restaurar rotación")
        self._schedule_projection()

    def _section_axis_letter(self) -> str:
        return ["Z", "X", "Y"][self.cmb_sec_axis.currentIndex()]

    def _update_section_label(self):
        ax = self._section_axis_letter()
        ax_i = {"X": 0, "Y": 1, "Z": 2}[ax]
        span = self.model_dims[ax_i] if self.model_dims[ax_i] > 0 else 0.0
        self.lbl_sec_pos.setText(f"Posición ({ax}):")

        for w in (self.spn_sec_pct, self.spn_sec_mm, self.sld_sec_pos):
            w.blockSignals(True)
        try:
            self.spn_sec_pct.setValue(self._sec_ratio * 100.0)
            self.sld_sec_pos.setValue(max(1, min(99, int(round(self._sec_ratio * 100.0)))))
            if span > 0:
                self.spn_sec_mm.setEnabled(True)
                self.spn_sec_mm.setRange(round(span * 0.01, 2), round(span * 0.99, 2))
                self.spn_sec_mm.setValue(span * self._sec_ratio)
            else:
                self.spn_sec_mm.setEnabled(False)
                self.spn_sec_mm.setValue(0.0)
        finally:
            for w in (self.spn_sec_pct, self.spn_sec_mm, self.sld_sec_pos):
                w.blockSignals(False)
        self._refresh_param_indicators()

    def _on_section_slider_changed(self, val: int):
        self._sec_ratio = max(0.01, min(0.99, val / 100.0))
        self._update_section_label()
        self._record_undo_checkpoint("Posición Corte A-A", coalesce_key="sec_pos")
        if self.chk_section.isChecked():
            self._refresh_section_view()

    def _on_section_pct_changed(self, val: float):
        self._sec_ratio = max(0.01, min(0.99, val / 100.0))
        self._update_section_label()
        self._record_undo_checkpoint("Posición Corte A-A", coalesce_key="sec_pos")
        if self.chk_section.isChecked():
            self._refresh_section_view()

    def _on_section_mm_changed(self, val: float):
        ax = self._section_axis_letter()
        ax_i = {"X": 0, "Y": 1, "Z": 2}[ax]
        span = self.model_dims[ax_i] if self.model_dims[ax_i] > 0 else 0.0
        if span > 0:
            self._sec_ratio = max(0.01, min(0.99, val / span))
            self._update_section_label()
            self._record_undo_checkpoint("Posición Corte A-A", coalesce_key="sec_pos")
            if self.chk_section.isChecked():
                self._refresh_section_view()

    def _on_section_changed(self):
        self._update_section_label()
        self._refresh_param_indicators()
        self._record_undo_checkpoint("Corte / Sección A-A")
        self._refresh_section_view()

    def _refresh_section_view(self):
        if self.model is None:
            return
        if not self.chk_section.isChecked():
            self.projected_views.pop("section", None)
            self._rebuild_layout_only(reset_view=False)
            return
        up_axis = "Z" if self.cmb_up.currentIndex() == 0 else "Y"
        unit_scale = [1.0, 10.0, 1000.0, 25.4][self.cmb_units.currentIndex()]
        rot_tuple = (self.rot_deg[0], self.rot_deg[1], self.rot_deg[2])
        sec = project_section(
            self.model,
            axis=self._section_axis_letter(),
            pos_ratio=self._sec_ratio,
            up_axis=up_axis,
            unit_scale=unit_scale,
            rot_deg=rot_tuple,
        )
        if sec is not None:
            self.projected_views["section"] = sec
        else:
            self.projected_views.pop("section", None)
        self._rebuild_layout_only(reset_view=False)

    def _on_tb_style_changed(self, idx: int):
        self.title_block.style = "iram" if idx == 1 else "compact"
        self._save_all_prefs()
        self._rebuild_layout_only()

    def _on_edit_title_block(self):
        dlg = TitleBlockDialog(self.title_block, self)
        if dlg.exec() == QDialog.Accepted:
            self.title_block = dlg.get_data()
            self._save_all_prefs()
            self.cmb_tb_style.blockSignals(True)
            self.cmb_tb_style.setCurrentIndex(1 if self.title_block.style == "iram" else 0)
            self.cmb_tb_style.blockSignals(False)
            self._rebuild_layout_only()

    def _on_line_preset_changed(self, idx: int):
        presets = {
            0: (0.35, 0.18, 0.22),
            1: (0.25, 0.13, 0.15),
            2: (0.50, 0.25, 0.30),
        }
        if idx in presets:
            v, h, d = presets[idx]
            for spn, val in ((self.spn_vis_w, v), (self.spn_hid_w, h), (self.spn_dim_w, d)):
                spn.blockSignals(True)
                spn.setValue(val)
                spn.blockSignals(False)
            self._rebuild_layout_only()

    def _on_manual_line_changed(self):
        self.cmb_line_preset.blockSignals(True)
        self.cmb_line_preset.setCurrentIndex(3)
        self.cmb_line_preset.blockSignals(False)
        self._rebuild_layout_only()

    # ------------------------------------------------------------------
    # Drag & Drop
    # ------------------------------------------------------------------

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith(SUPPORTED_EXTS):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(SUPPORTED_EXTS):
                self.open_file(path)
                return

    # ------------------------------------------------------------------
    # Model Loading & Cached Projection + Animated Progress Bar & Esc
    # ------------------------------------------------------------------

    def _is_operation_running(self) -> bool:
        return bool(
            self.btn_cancel_op.isVisible()
            or self._current_load_worker is not None
            or self._current_proj_worker is not None
            or self._pending_open_path is not None
            or self._pending_start_proj
        )

    def _hide_progress_ui(self):
        self.progress_bar.hide()
        self.btn_cancel_op.hide()

    def _hide_progress_if_proj_req(self, req_id: int):
        if (
            req_id == self._proj_req_id
            and self._current_load_worker is None
            and self._current_proj_worker is None
            and not self._pending_open_path
            and not self._pending_start_proj
        ):
            self._hide_progress_ui()

    def _cancel_active_operation(self):
        self._proj_debounce.stop()
        self._pending_open_path = None
        self._pending_start_proj = False
        for w in list(self._active_workers):
            if hasattr(w, "cancel"):
                w.cancel()
        self._current_load_worker = None
        self._load_req_id += 1
        self._current_proj_worker = None
        self._proj_req_id += 1
        self._hide_progress_ui()
        self.btn_open.setEnabled(True)
        has_views = bool(self.projected_views)
        self.btn_save.setEnabled(self.model is not None)
        self.btn_print.setEnabled(has_views)
        self.btn_export.setEnabled(has_views)
        if self._restoring_project_clean:
            self._restoring_project_clean = False
            cur_t = self._active_tab()
            if cur_t is not None:
                cur_t.project_dirty = False
                self._update_tab_title_display(self._active_tab_idx)
        self._set_status("Operación cancelada (Esc).")
        log_event("INFO", "Operación cancelada por el usuario.")

    def _on_escape_pressed(self):
        if self._is_operation_running():
            self._cancel_active_operation()
            return
        if self.canvas.cancel_active_move_drag():
            self._set_status("Movimiento de vista cancelado (Esc).")
            return
        if self.canvas.cancel_active_measurement():
            self._set_status("Medición en curso cancelada (presioná Esc otra vez para salir del modo acotar).")
            return
        if self.btn_measure.isChecked():
            self.btn_measure.setChecked(False)
            self._set_status("Herramienta Acotar desactivada (Esc).")
        elif self.btn_radial.isChecked():
            self.btn_radial.setChecked(False)
            self._set_status("Herramienta Ø / R desactivada (Esc).")
        elif self.btn_move_views.isChecked():
            self.btn_move_views.setChecked(False)
            self._set_status("Herramienta Mover vistas desactivada (Esc).")
            self._set_status("Herramienta Ø / R desactivada (Esc).")

    def _on_open_dialog(self):
        ext_pats = " ".join(f"*{e} *{e.upper()}" for e in MODEL_EXTS)
        filt = (
            f"Modelos 3D y Proyectos ({ext_pats} *{PROJECT_EXT});;"
            f"Proyectos Cota3D (*{PROJECT_EXT});;"
            "Todos (*.*)"
        )
        start_dir = self.last_dir if self.last_dir and os.path.isdir(self.last_dir) else ""
        path, _ = QFileDialog.getOpenFileName(self, "Abrir Modelo 3D o Proyecto Cota3D", start_dir, filt)
        if path:
            self.open_file(path)

    def open_file(self, filepath: str, project_payload: Optional[Tuple[str, Dict[str, Any]]] = None):
        if project_payload is None and filepath.lower().endswith(PROJECT_EXT):
            self.open_project_file(filepath)
            return
        self._proj_debounce.stop()
        self._pending_start_proj = False
        for w in list(self._active_workers):
            if hasattr(w, "cancel"):
                w.cancel()
        self._current_load_worker = None
        self._current_proj_worker = None
        self._load_req_id += 1
        self._proj_req_id += 1
        self.last_dir = os.path.dirname(filepath)

        if self._has_running_workers():
            self._pending_open_path = filepath
            if project_payload is not None:
                self._next_pending_proj_payload = project_payload
            self._set_status(f"Deteniendo tarea anterior para abrir {os.path.basename(filepath)}... (Esc para cancelar)")
            self.progress_bar.setRange(0, 0)
            self.progress_bar.show()
            self.btn_cancel_op.show()
            self.btn_open.setEnabled(False)
            self.btn_save.setEnabled(False)
            self.btn_print.setEnabled(False)
            self.btn_export.setEnabled(False)
            return

        self._launch_open_file(filepath, project_payload=project_payload)

    def _launch_open_file(self, filepath: str, project_payload: Optional[Tuple[str, Dict[str, Any]]] = None):
        self._pending_open_path = None
        if project_payload is None:
            project_payload = getattr(self, "_next_pending_proj_payload", None)
        self._next_pending_proj_payload = None
        self._load_req_id += 1
        req_id = self._load_req_id
        cur_tab = self._active_tab()
        self._load_req_tabs[req_id] = cur_tab.tab_id if cur_tab else 0
        if project_payload is not None:
            self._pending_project_restore[req_id] = project_payload

        self._set_status(f"Cargando {os.path.basename(filepath)}... (Esc para cancelar)")
        self.progress_bar.setRange(0, 0)  # Animated pulsing indeterminate bar
        self.progress_bar.show()
        self.btn_cancel_op.show()
        self.btn_open.setEnabled(False)
        self.btn_save.setEnabled(False)
        self.btn_print.setEnabled(False)
        self.btn_export.setEnabled(False)

        worker = LoadWorker(req_id, filepath)
        log_event("DEBUG", f"Abriendo archivo: {filepath}")
        worker.loaded.connect(self._on_model_loaded)
        worker.failed.connect(self._on_load_error)
        self._current_load_worker = worker
        self._track_worker(worker)
        worker.start(QThread.LowPriority)

    def _on_model_loaded(self, req_id: int, model: LoadedModel):
        target_tab_id = self._load_req_tabs.pop(req_id, None)
        proj_restore = self._pending_project_restore.pop(req_id, None)
        cur_tab = self._active_tab()
        cur_tab_id = cur_tab.tab_id if cur_tab else None
        if req_id != self._load_req_id:
            return

        self._current_load_worker = None
        self.btn_open.setEnabled(True)

        if target_tab_id is not None and cur_tab_id is not None and target_tab_id != cur_tab_id:
            bg_tab = self._find_tab_by_id(target_tab_id)
            if bg_tab is not None:
                bg_tab.model = model
                bg_tab.parts_enabled = [p.enabled for p in model.parts]
                bg_tab.view_cache = {}
                bg_tab.cached_dims = {}
                bg_tab.custom_dims = []
                bg_tab.rot_deg = [0, 0, 0]
                bg_tab.project_path = ""
                bg_tab.project_dirty = False
                if not bg_tab.custom_title:
                    bg_tab.title = model.filename
                    tidx = self._tabs.index(bg_tab)
                    self.tab_bar.setTabText(tidx, bg_tab.title)
                self._sync_tab_bar_geometry()
                self._hide_progress_ui()
                self._set_status(f"Modelo cargado en pestaña «{bg_tab.title}».")
            return

        self.model = model
        self._view_cache.clear()
        self._cached_dims.clear()
        self._history_undo.clear()
        self._history_redo.clear()
        self._last_undo_state = None
        self._pending_drag_snapshot = None

        if proj_restore is not None:
            proj_path, payload = proj_restore
            self._restoring_project_clean = True
            self._just_loaded_model = False
            parts_en = payload.get("parts_enabled", [])
            if isinstance(parts_en, list):
                for idx_p, part in enumerate(model.parts):
                    if idx_p < len(parts_en):
                        part.enabled = bool(parts_en[idx_p])
            rot = payload.get("rot_deg", [0, 0, 0])
            if isinstance(rot, list) and len(rot) == 3:
                self.rot_deg = [int(rot[0]), int(rot[1]), int(rot[2])]
            else:
                self.rot_deg = [0, 0, 0]
            for i, lbl in enumerate(self.lbl_rot_vals):
                lbl.setText(f"{self.rot_deg[i]}°")

            tb_d = payload.get("title_block", {})
            if isinstance(tb_d, dict) and tb_d:
                self.title_block = title_block_from_dict(tb_d)
            try:
                self._sec_ratio = max(0.01, min(0.99, float(payload.get("sec_ratio", 0.5))))
            except Exception:
                self._sec_ratio = 0.5

            prefs_d = payload.get("prefs", {})
            if isinstance(prefs_d, dict) and prefs_d:
                self._apply_prefs_dict(prefs_d, include_ui_flags=False)

            vs = payload.get("view_state", {}) if isinstance(payload.get("view_state"), dict) else {}
            mos = bool(vs.get("mosaic_mode", True))
            hud = bool(vs.get("show_hud", False))
            self.btn_mode_mosaic.blockSignals(True)
            self.btn_mode_mosaic.setChecked(mos)
            self.btn_mode_mosaic.setText(_tr(self.app_settings.get("language", "es"), "mosaic" if mos else "single_page"))
            self.btn_mode_mosaic.blockSignals(False)
            self.canvas.mosaic_mode = mos
            self.canvas.current_page = max(0, int(vs.get("current_page", 0)))
            self.btn_hud.blockSignals(True)
            self.btn_hud.setChecked(hud)
            self.btn_hud.blockSignals(False)
            self.canvas.set_show_hud(hud)

            valid_cd_keys = {f.name for f in dataclasses.fields(CustomDimension)}
            self.custom_dims = [
                CustomDimension(**{k: v for k, v in item.items() if k in valid_cd_keys})
                for item in payload.get("custom_dims", [])
                if isinstance(item, dict)
            ]
            raw_vo = payload.get("view_offsets", {})
            self.view_offsets = {
                str(k): (float(v[0]), float(v[1]))
                for k, v in raw_vo.items()
                if isinstance(v, (list, tuple)) and len(v) >= 2
            } if isinstance(raw_vo, dict) else {}
            if cur_tab is not None:
                cur_tab.parts_enabled = [p.enabled for p in model.parts]
                cur_tab.project_path = proj_path
                cur_tab.project_dirty = False
                cur_tab.title = str(payload.get("tab_title") or os.path.splitext(os.path.basename(proj_path))[0])
                cur_tab.custom_title = True
                self._update_tab_title_display(self._active_tab_idx)
        else:
            if cur_tab is not None:
                cur_tab.parts_enabled = [p.enabled for p in model.parts]
                cur_tab.project_path = ""
                cur_tab.project_dirty = False
                if not cur_tab.custom_title:
                    cur_tab.title = model.filename
                    self.tab_bar.setTabText(self._active_tab_idx, cur_tab.title)
                self._sync_tab_bar_geometry()
            self._just_loaded_model = True
            self.custom_dims.clear()
            self.view_offsets.clear()
            self.rot_deg = [0, 0, 0]
            for lbl in self.lbl_rot_vals:
                lbl.setText("0°")

        self._auto_fit_guard_msg = ""
        self._update_dim_undo_buttons()
        self._refresh_cotas_list()
        self._refresh_param_indicators()
        self.btn_save.setEnabled(True)

        if model.kind == "cad":
            badge_str = "CAD"
        else:
            n_tri = model.total_faces
            tri_str = f"{n_tri / 1000.0:.0f}k tri" if n_tri >= 10000 else f"{n_tri} tri"
            badge_str = f"Malla • {tri_str}"
        self.btn_file_pill.setText(model.filename)
        self.btn_file_pill.setToolTip(f"{model.filepath}\nHacé clic para abrir otro archivo")
        self.lbl_file_badge.setText(badge_str)
        self.lbl_file_badge.show()
        log_event("DEBUG", f"Modelo cargado ({model.kind}): {model.filename} | partes={len(model.parts)} | tris={model.total_faces}")

        self.list_parts.blockSignals(True)
        self.list_parts.clear()
        for idx, part in enumerate(model.parts):
            item = QListWidgetItem(part.name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if part.enabled else Qt.Unchecked)
            item.setData(Qt.UserRole, idx)
            self.list_parts.addItem(item)
        self.list_parts.blockSignals(False)

        is_mesh = (model.kind == "mesh")
        self.sld_crease.setEnabled(is_mesh)
        self.spn_crease.setEnabled(is_mesh)
        self.lbl_crease.setEnabled(is_mesh)

        warn_tris = int(self.app_settings.get("mesh_warn_triangles", 250000))
        if is_mesh and warn_tris > 0 and model.total_faces >= warn_tris:
            msg_w = (
                f"Malla pesada ({model.total_faces:,} triángulos). "
                "Podés ajustar calidad de lienzo en ⚙ Ajustes → Rendimiento."
            )
            self._auto_fit_guard_msg = msg_w
            self._set_status(msg_w)

        self._start_projection()

    def _on_load_error(self, req_id: int, msg: str):
        if req_id != self._load_req_id:
            return
        self._current_load_worker = None
        self._hide_progress_ui()
        self.btn_open.setEnabled(True)
        has_views = bool(self.projected_views)
        self.btn_save.setEnabled(self.model is not None)
        self.btn_print.setEnabled(has_views)
        self.btn_export.setEnabled(has_views)
        if self._restoring_project_clean:
            self._restoring_project_clean = False
            cur_t = self._active_tab()
            if cur_t is not None:
                cur_t.project_dirty = False
                self._update_tab_title_display(self._active_tab_idx)
        log_event("LOAD_ERROR", msg)
        self._set_status("Error al cargar el archivo.")
        QMessageBox.critical(self, "Error de carga", msg[:1200])

    def _on_part_toggled(self, item: QListWidgetItem):
        if self.model is None:
            return
        idx = item.data(Qt.UserRole)
        if 0 <= idx < len(self.model.parts):
            en = (item.checkState() == Qt.Checked)
            self.model.parts[idx].enabled = en
            cur = self._active_tab()
            if cur is not None and idx < len(cur.parts_enabled):
                cur.parts_enabled[idx] = en
            self._record_undo_checkpoint("Alternar pieza")
            self._schedule_projection()

    def _set_all_parts(self, enabled: bool):
        if self.model is None:
            return
        cur = self._active_tab()
        self.list_parts.blockSignals(True)
        for i in range(self.list_parts.count()):
            item = self.list_parts.item(i)
            item.setCheckState(Qt.Checked if enabled else Qt.Unchecked)
            self.model.parts[i].enabled = enabled
            if cur is not None and i < len(cur.parts_enabled):
                cur.parts_enabled[i] = enabled
        self.list_parts.blockSignals(False)
        self._record_undo_checkpoint("Piezas activas")
        self._schedule_projection()

    def _on_crease_changed(self, val: int):
        self.spn_crease.blockSignals(True)
        self.spn_crease.setValue(val)
        self.spn_crease.blockSignals(False)
        self._refresh_param_indicators()
        self._schedule_projection()

    def _on_crease_spin_changed(self, val: int):
        self.sld_crease.blockSignals(True)
        self.sld_crease.setValue(val)
        self.sld_crease.blockSignals(False)
        self._refresh_param_indicators()
        self._schedule_projection()

    def _schedule_projection(self):
        self._refresh_param_indicators()
        if self.model is None:
            return
        self._proj_debounce.start()

    def _start_projection(self):
        if self.model is None:
            return
        cur_tab = self._active_tab()
        if cur_tab is not None and cur_tab.parts_enabled:
            self._apply_tab_parts_mask(self.model, cur_tab.parts_enabled)

        views = [k for k, cb in self.chk_views.items() if cb.isChecked()]
        if not views:
            self.projected_views = {}
            self._hide_progress_ui()
            self._rebuild_layout_only()
            return

        parts_mask = tuple(p.enabled for p in self.model.parts)
        up_axis = "Z" if self.cmb_up.currentIndex() == 0 else "Y"
        unit_scale = [1.0, 10.0, 1000.0, 25.4][self.cmb_units.currentIndex()]
        rot_tuple = (self.rot_deg[0], self.rot_deg[1], self.rot_deg[2])
        crease = float(self.sld_crease.value()) if self.model.kind == "mesh" else 0.0
        inc_hidden = self.chk_hidden.isChecked()

        cache_prefix = (parts_mask, up_axis, unit_scale, rot_tuple, crease, inc_hidden)
        missing = [vn for vn in views if (*cache_prefix, vn) not in self._view_cache]

        if not missing and cache_prefix in self._cached_dims:
            self._hide_progress_ui()
            self.projected_views = {vn: self._view_cache[(*cache_prefix, vn)] for vn in views}
            self.model_dims = self._cached_dims[cache_prefix]
            self.lbl_dims.setText(f"Dimensiones: {self.model_dims[0]:.2f} × {self.model_dims[1]:.2f} × {self.model_dims[2]:.2f} mm")
            self._update_section_label()
            if self.chk_section.isChecked():
                self._refresh_section_view()
            else:
                self._rebuild_layout_only(reset_view=False)
            self.btn_print.setEnabled(True)
            self.btn_export.setEnabled(True)
            if self._auto_fit_guard_msg:
                self._set_status(self._auto_fit_guard_msg)
                self._auto_fit_guard_msg = ""
            else:
                self._set_status("Plano actualizado al instante (desde caché).")
            return

        if self._has_running_workers():
            for w in list(self._active_workers):
                if hasattr(w, "cancel"):
                    w.cancel()
            self._current_proj_worker = None
            self._proj_req_id += 1
            self._pending_start_proj = True
            self.progress_bar.setRange(0, 0)
            self.progress_bar.show()
            self.btn_cancel_op.show()
            self._set_status("Deteniendo tarea anterior... (Esc para cancelar)")
            return

        self._pending_start_proj = False
        self._proj_req_id += 1
        req_id = self._proj_req_id
        self._pending_views_req = views
        self._pending_cache_prefix = cache_prefix
        self._proj_req_meta[req_id] = (cur_tab.tab_id if cur_tab else 0, list(views), cache_prefix)

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(2)
        self.progress_bar.show()
        self.btn_cancel_op.show()
        self._set_status(f"Proyectando {len(missing)} vista(s) nueva(s)... (Esc para cancelar)")

        worker = ProjectWorker(req_id, self.model, missing, up_axis, unit_scale, rot_tuple, crease, inc_hidden)
        worker.progress.connect(self._on_proj_progress)
        worker.projected.connect(self._on_projection_done)
        worker.failed.connect(self._on_proj_error)
        self._current_proj_worker = worker
        self._track_worker(worker)
        worker.start(QThread.LowPriority)

    def _on_proj_progress(self, req_id: int, cur: int, total: int, label: str):
        if req_id != self._proj_req_id:
            return
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(cur)
        self._set_status(label)

    def _on_projection_done(self, req_id: int, new_views: Dict[str, ProjectedView], dims: tuple):
        meta = self._proj_req_meta.pop(req_id, None)
        if req_id != self._proj_req_id:
            return

        self._current_proj_worker = None
        self.progress_bar.setValue(self.progress_bar.maximum())
        self.btn_cancel_op.hide()
        QTimer.singleShot(350, lambda r=req_id: self._hide_progress_if_proj_req(r))

        target_tab_id, req_views, prefix = meta if meta is not None else (None, self._pending_views_req, self._pending_cache_prefix)
        cur_tab = self._active_tab()
        cur_tab_id = cur_tab.tab_id if cur_tab else None

        if target_tab_id is not None and cur_tab_id is not None and target_tab_id != cur_tab_id:
            bg_tab = self._find_tab_by_id(target_tab_id)
            if bg_tab is not None:
                bg_tab.cached_dims[prefix] = dims
                for vn, pv in new_views.items():
                    bg_tab.view_cache[(*prefix, vn)] = pv
                bg_tab.projected_views = {vn: bg_tab.view_cache[(*prefix, vn)] for vn in req_views if (*prefix, vn) in bg_tab.view_cache}
                bg_tab.model_dims = dims
                bg_tab.current_layout = compute_layout(bg_tab.projected_views, self._build_config_from_tab(bg_tab), dims)
                self._refresh_compare_view()
            return

        self._cached_dims[prefix] = dims
        for vn, pv in new_views.items():
            self._view_cache[(*prefix, vn)] = pv

        first_render = not bool(self.projected_views)
        self.projected_views = {
            vn: self._view_cache[(*prefix, vn)]
            for vn in req_views
            if (*prefix, vn) in self._view_cache
        }
        self.model_dims = dims
        self.lbl_dims.setText(f"Dimensiones: {dims[0]:.2f} × {dims[1]:.2f} × {dims[2]:.2f} mm")
        self._update_section_label()
        if self.chk_section.isChecked():
            self._refresh_section_view()
        else:
            self._rebuild_layout_only(reset_view=first_render)
        if first_render:
            self._reset_undo_history()
        has_views = bool(self.projected_views)
        self.btn_save.setEnabled(self.model is not None)
        self.btn_print.setEnabled(has_views)
        self.btn_export.setEnabled(has_views)
        if self._restoring_project_clean:
            self._restoring_project_clean = False
            cur_t = self._active_tab()
            if cur_t is not None:
                cur_t.project_dirty = False
                self._update_tab_title_display(self._active_tab_idx)
        if self._auto_fit_guard_msg:
            self._set_status(self._auto_fit_guard_msg)
            self._auto_fit_guard_msg = ""
        else:
            self._set_status("Plano actualizado en escala exacta.")
        log_event("DEBUG", f"Proyección completada: vistas={list(self.projected_views.keys())} | dims={dims[0]:.2f}x{dims[1]:.2f}x{dims[2]:.2f} mm")

    def _on_proj_error(self, req_id: int, msg: str):
        if req_id != self._proj_req_id:
            return
        self._current_proj_worker = None
        self._hide_progress_ui()
        log_event("PROJ_ERROR", msg)
        self._set_status("Error al proyectar el modelo.")
        QMessageBox.critical(self, "Error de proyección", msg[:1200])

    # ------------------------------------------------------------------
    # Instant Layout & Preview Update
    # ------------------------------------------------------------------

    def _read_config(self) -> BlueprintConfig:
        std = "ISO" if self.cmb_standard.currentIndex() == 0 else "ANSI"
        scale_map = [1.0, 0.5, 0.2, 0.1, 0.05, 2.0, 0.0]
        scale = scale_map[self.cmb_scale.currentIndex()]
        paper = self.cmb_paper.currentText()
        ori_map = ["Auto", "Portrait", "Landscape"]
        ori = ori_map[self.cmb_orient.currentIndex()]
        theme_map = ["white", "blueprint", "dark"]
        theme = theme_map[self.cmb_theme.currentIndex()]

        return BlueprintConfig(
            standard=std,
            scale=scale,
            paper_size=paper,
            orientation=ori,
            auto_tile=self.chk_autotile.isChecked(),
            overlap_mm=float(self.spn_overlap.value()),
            view_gap_mm=float(self.spn_gap.value()),
            show_hidden=self.chk_hidden.isChecked(),
            show_grid=self.chk_grid.isChecked(),
            grid_step_mm=float(self.spn_grid_step.value()),
            show_dimensions=self.chk_dims.isChecked(),
            show_calibration=self.chk_cal.isChecked(),
            theme=theme,
            vis_width_mm=float(self.spn_vis_w.value()),
            hid_width_mm=float(self.spn_hid_w.value()),
            dim_width_mm=float(self.spn_dim_w.value()),
            dim_text_mm=float(self.spn_dim_txt.value()),
            title_block=self.title_block,
            section_enabled=self.chk_section.isChecked(),
            section_axis=self._section_axis_letter(),
            section_ratio=self._sec_ratio,
            cal_x_pct=float(self.spn_cal_x.value()),
            cal_y_pct=float(self.spn_cal_y.value()),
            custom_dims=list(self.custom_dims),
            dim_unit=self._current_dim_unit(),
            dim_decimals=int(self.app_settings.get("dim_decimals", 2)),
            view_offsets=dict(self.view_offsets),
        )

    def _rebuild_layout_only(
        self,
        reset_view: bool = False,
        undo_label: str = "Cambio de parámetro",
        undo_coalesce: str = "",
    ):
        self._refresh_param_indicators()
        self._mark_active_tab_dirty()
        if self.model is None or not self.projected_views:
            self.current_layout = None
            self.canvas.set_blueprint(None, self._read_config(), "", reset_view=True)
            self.lbl_sheets_badge.hide()
            self._refresh_metadata_hud()
            self._save_active_tab_state()
            self._refresh_compare_view()
            if undo_label:
                self._record_undo_checkpoint(undo_label, coalesce_key=undo_coalesce)
            return

        prev_layout = self.current_layout
        was_just_loaded = self._just_loaded_model
        cfg = self._read_config()
        layout_data = compute_layout(self.projected_views, cfg, self.model_dims)
        if layout_data.invalidated_offsets:
            for k_inv in layout_data.invalidated_offsets:
                self.view_offsets.pop(k_inv, None)
            cfg.view_offsets = dict(self.view_offsets)
            self._set_status("Vista(s) reacomodadas automáticamente al cambiar la lámina para evitar superposiciones.")
        if self._just_loaded_model:
            self._just_loaded_model = False
            guard = str(self.app_settings.get("large_model_guard", "auto"))
            thresh = max(10, int(self.app_settings.get("large_model_tile_threshold", 20)))
            if guard != "off" and cfg.scale > 0.0 and len(layout_data.tiles) > thresh:
                orig_n = len(layout_data.tiles)
                do_fit = (guard == "auto")
                if guard == "ask":
                    ans = QMessageBox.question(
                        self,
                        "Modelo grande detectado",
                        f"El modelo requiere {orig_n} hojas en la escala actual (umbral: {thresh}).\n¿Ajustar automáticamente a 1 hoja?",
                        QMessageBox.Yes | QMessageBox.No,
                        QMessageBox.Yes,
                    )
                    do_fit = (ans == QMessageBox.Yes)
                if do_fit:
                    self.cmb_scale.blockSignals(True)
                    self.cmb_scale.setCurrentIndex(6)
                    self.cmb_scale.blockSignals(False)
                    cfg = self._read_config()
                    layout_data = compute_layout(self.projected_views, cfg, self.model_dims)
                    msg = f"Modelo grande ({orig_n} hojas en escala anterior) → ajustado automáticamente a 1 hoja para evitar sobrecarga."
                    self._auto_fit_guard_msg = msg
                    self._set_status(msg)

        if prev_layout is not None and self.custom_dims:
            old_map = {pv.view.name: pv for pv in prev_layout.placed_views}
            new_map = {pv.view.name: pv for pv in layout_data.placed_views}
            for cd in self.custom_dims:
                if not cd.view_name:
                    cd.view_name = _find_view_for_point(prev_layout, cd.x1, cd.y1)
                if cd.view_name in old_map and cd.view_name in new_map:
                    opv = old_map[cd.view_name]
                    npv = new_map[cd.view_name]
                    ratio = npv.scale / max(opv.scale, 1e-6)
                    if abs(npv.x - opv.x) > 1e-6 or abs(npv.y - opv.y) > 1e-6 or abs(ratio - 1.0) > 1e-6:
                        cd.x1 = npv.x + (cd.x1 - opv.x) * ratio
                        cd.y1 = npv.y + (cd.y1 - opv.y) * ratio
                        cd.x2 = npv.x + (cd.x2 - opv.x) * ratio
                        cd.y2 = npv.y + (cd.y2 - opv.y) * ratio
                        cd.offset_mm *= ratio
                        cd.radius_mm *= ratio
            cfg.custom_dims = list(self.custom_dims)

        self.current_layout = layout_data

        n = len(layout_data.tiles)
        ori_es = "Horizontal" if layout_data.orientation_used == "Landscape" else "Vertical"
        if n == 1:
            self.lbl_sheets_badge.setText(f"1 hoja {cfg.paper_size} ({ori_es})")
        else:
            self.lbl_sheets_badge.setText(f"{n} hojas {cfg.paper_size} ({layout_data.cols}×{layout_data.rows} {ori_es})")
        self.lbl_sheets_badge.show()

        self.canvas.set_blueprint(layout_data, cfg, self.model.filename, reset_view=reset_view)
        self._refresh_metadata_hud()
        self._update_page_controls()
        self._save_active_tab_state()
        self._refresh_compare_view()
        if was_just_loaded:
            self._reset_undo_history()
        elif undo_label:
            self._record_undo_checkpoint(undo_label, coalesce_key=undo_coalesce)

    def _on_mosaic_toggled(self, checked: bool):
        lang = self.app_settings.get("language", "es")
        self.btn_mode_mosaic.setText(_tr(lang, "mosaic" if checked else "single_page"))
        self.canvas.set_mosaic_mode(checked)
        self._update_page_controls()

    def _update_page_controls(self):
        if not self.current_layout:
            self.btn_prev_page.setEnabled(False)
            self.btn_next_page.setEnabled(False)
            self.lbl_page.setText("Hoja 0 / 0")
            return
        n = len(self.current_layout.tiles)
        single = not self.canvas.mosaic_mode
        self.btn_prev_page.setEnabled(single and self.canvas.current_page > 0)
        self.btn_next_page.setEnabled(single and self.canvas.current_page < n - 1)
        if single:
            code = self.current_layout.tiles[self.canvas.current_page].code
            self.lbl_page.setText(f"Hoja {self.canvas.current_page + 1}/{n} ({code})")
        else:
            self.lbl_page.setText(f"Mosaico ({n} hoja{'s' if n > 1 else ''})")

    def _on_prev_page(self):
        self.canvas.set_current_page(self.canvas.current_page - 1)
        self._update_page_controls()

    def _on_next_page(self):
        self.canvas.set_current_page(self.canvas.current_page + 1)
        self._update_page_controls()

    # ------------------------------------------------------------------
    # Export Actions (Dropdown Menu)
    # ------------------------------------------------------------------

    def _on_print_dialog(self):
        if not self.current_layout or not self.model:
            return
        from PySide6.QtCore import QMarginsF, QSizeF
        from PySide6.QtGui import QPageLayout, QPageSize
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter

        lay = self.current_layout
        printer = QPrinter(QPrinter.HighResolution)
        printer.setDocName(f"Blueprint3D - {self.model.filename}")
        page_size = QPageSize(QSizeF(lay.paper_w, lay.paper_h), QPageSize.Millimeter, "BlueprintSheet")
        page_layout = QPageLayout(page_size, QPageLayout.Portrait, QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Millimeter)
        printer.setPageLayout(page_layout)
        printer.setFullPage(True)

        dlg = QPrintDialog(printer, self)
        dlg.setWindowTitle("Imprimir Plano 1:1")
        if dlg.exec() == QDialog.Accepted:
            try:
                print_blueprint(printer, lay, self._read_config(), self.model.filename)
                self._set_status(f"Enviado a impresora ({len(lay.tiles)} hoja/s).")
            except Exception as e:
                log_event("PRINT_ERROR", traceback.format_exc())
                QMessageBox.critical(self, "Error de impresión", str(e))

    def _on_export_pdf(self):
        if not self.current_layout or not self.model:
            return
        stem = os.path.splitext(self.model.filename)[0]
        default_dir = os.path.dirname(self.model.filepath)
        default_path = os.path.join(default_dir, f"{stem}_Blueprint_1to1.pdf")
        path, _ = QFileDialog.getSaveFileName(self, "Guardar PDF 1:1 Vectorial", default_path, "PDF (*.pdf)")
        if not path:
            return
        try:
            export_pdf(path, self.current_layout, self._read_config(), self.model.filename)
            self._set_status(f"PDF exportado: {path}")
            QMessageBox.information(
                self,
                "PDF 1:1 Exportado",
                f"Se guardó correctamente en:\n{path}\n\n"
                "Recordá imprimir al 100% / 'Tamaño real' (sin 'Ajustar a página') "
                "y verificar la barra de 50.0 mm en la Hoja A1 con regla.",
            )
        except Exception as e:
            log_event("EXPORT_PDF_ERROR", traceback.format_exc())
            QMessageBox.critical(self, "Error al exportar PDF", str(e))

    def _on_export_png(self, dpi: int = 300):
        if not self.current_layout or not self.model:
            return
        stem = os.path.splitext(self.model.filename)[0]
        default_dir = os.path.dirname(self.model.filepath)
        default_path = os.path.join(default_dir, f"{stem}_Blueprint_{dpi}dpi.png")
        path, _ = QFileDialog.getSaveFileName(self, f"Guardar PNG {dpi} DPI", default_path, "PNG (*.png)")
        if not path:
            return
        try:
            saved = export_pngs(path, self.current_layout, self._read_config(), self.model.filename, dpi=dpi)
            self._set_status(f"Exportadas {len(saved)} imagen(es) PNG {dpi} DPI.")
            QMessageBox.information(
                self,
                f"PNG {dpi} DPI Exportado",
                "Archivos guardados:\n" + "\n".join(saved),
            )
        except Exception as e:
            log_event("EXPORT_PNG_ERROR", traceback.format_exc())
            QMessageBox.critical(self, "Error al exportar PNG", str(e))

    def _on_export_svg(self):
        if not self.current_layout or not self.model:
            return
        stem = os.path.splitext(self.model.filename)[0]
        default_dir = os.path.dirname(self.model.filepath)
        tile_idx = self.canvas.current_page if not self.canvas.mosaic_mode else 0
        code = self.current_layout.tiles[tile_idx].code
        suffix = "" if len(self.current_layout.tiles) == 1 else f"_{code}"
        default_path = os.path.join(default_dir, f"{stem}_Blueprint{suffix}.svg")
        path, _ = QFileDialog.getSaveFileName(self, "Guardar SVG Vectorial", default_path, "SVG (*.svg)")
        if not path:
            return
        try:
            export_svg(path, self.current_layout, tile_idx, self._read_config(), self.model.filename)
            self._set_status(f"SVG exportado: {path}")
            QMessageBox.information(self, "SVG Exportado", f"Archivo vectorial guardado:\n{path}")
        except Exception as e:
            log_event("EXPORT_SVG_ERROR", traceback.format_exc())
            QMessageBox.critical(self, "Error al exportar SVG", str(e))


class Cota3DApp(QApplication):
    """QApplication subclass handling macOS Finder FileOpen events cleanly."""

    def __init__(self, argv):
        super().__init__(argv)
        self._main_win: Optional[MainWindow] = None
        self._queued_file: Optional[str] = None

    def set_main_window(self, win: MainWindow):
        self._main_win = win
        if self._queued_file and os.path.isfile(self._queued_file):
            f = self._queued_file
            self._queued_file = None
            QTimer.singleShot(120, lambda p=f: win.open_file(p))

    def event(self, ev):
        if ev.type() == QEvent.FileOpen:
            try:
                fp = ev.file()
                if fp and os.path.isfile(fp):
                    if self._main_win is not None:
                        self._main_win.open_file(fp)
                    else:
                        self._queued_file = fp
                    return True
            except Exception:
                pass
        return super().event(ev)


def main():
    setup_error_logging()
    app = Cota3DApp(sys.argv)
    app.setApplicationName("Cota3D")
    app.setDesktopFileName("cota3d")
    if os.path.isfile(LOGO_PNG_PATH):
        app.setWindowIcon(QIcon(LOGO_PNG_PATH))
    initial = sys.argv[1] if len(sys.argv) > 1 else None
    win = MainWindow(initial_file=initial)
    app.set_main_window(win)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

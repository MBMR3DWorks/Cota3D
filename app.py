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

from PySide6.QtCore import QDate, QEasingCurve, QEvent, QObject, QPointF, QPropertyAnimation, QRectF, QSize, Qt, QThread, QTimer, QUrl, QtMsgType, Signal, qInstallMessageHandler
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
    BomEntry,
    LoadedModel,
    ProjectedView,
    ProjectionCancelled,
    fit_and_validate_circle,
    load_model,
    project_exploded_view,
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
    compute_layouts_with_assembly,
    format_dim_value,
    solve_view_move,
    validate_view_placement,
    view_clearance_rect,
)
from dxf_exporter import export_dxf
from renderer import (
    ensure_technical_fonts_loaded,
    export_pdf,
    export_pngs,
    export_svg,
    make_qt_page_layout,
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

from canvas import BlueprintCanvas, _find_view_for_point
from dialogs import (
    AboutDialog,
    AnimatedProgressBar,
    BomEditorDialog,
    CollapsibleSection,
    EditDimensionDialog,
    ParamSearchDialog,
    PrinterCalDialog,
    QuickStartDialog,
    SettingsDialog,
    TitleBlockDialog,
    UpdateDialog,
    _CompactTabBar,
    _EditHotkeyDialog,
    _MiddleClickResetFilter,
)
from theme import (
    APP_SETTINGS_DEFAULTS,
    APP_VERSION,
    COMPACT_QSS_OVERRIDE,
    DARK_QSS,
    FACTORY_PREFS,
    HOTKEY_DEFS,
    I18N_UI,
    LIGHT_QSS,
    MODEL_EXTS,
    PROJECT_EXT,
    PROJECT_SCHEMA_VERSION,
    SUPPORTED_EXTS,
    _detect_system_light_mode,
    _make_vector_icon,
    _strip_accents,
    _tr,
    normalize_app_settings,
)
from home_view import HomeView
from updater import UpdateCheckWorker, UpdateInfo

AUTOSAVE_DIR = os.path.join(os.path.dirname(CONFIG_PATH), "autosave")
THUMB_DIR = os.path.join(os.path.dirname(CONFIG_PATH), "thumbnails")
SAMPLES_DIR = os.path.join(ASSETS_DIR, "samples")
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


def _global_title_block_defaults(tb: TitleBlockData) -> TitleBlockData:
    """Keep studio-wide title block defaults while clearing per-document fields."""
    return TitleBlockData(
        style=tb.style,
        header=tb.header,
        author=tb.author,
        project="",
        title="",
        sheet_no="LÁMINA Nº 1",
        reviewer=tb.reviewer,
        material="",
        date_str="",
    )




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
        compute_shading: bool = False,
        exploded_cfg: Optional[Tuple[float, str, str]] = None,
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
        self.compute_shading = bool(compute_shading)
        self.exploded_cfg = exploded_cfg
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
                pct = 10 + int(60.0 * cur / max(tot, 1))
                self.progress.emit(self.req_id, pct, 100, f"Proyectando vista ({max(1, cur)}/{tot}): {lbl}...")

            res: Dict[str, ProjectedView] = {}
            if self.views_to_compute:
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
                    compute_shading=self.compute_shading,
                )
                if self._cancelled:
                    return

            if self.exploded_cfg is not None:
                if len(self.exploded_cfg) >= 4:
                    ef, em, ev, exp_ord = self.exploded_cfg[0], self.exploded_cfg[1], self.exploded_cfg[2], list(self.exploded_cfg[3])
                else:
                    ef, em, ev = self.exploded_cfg[0], self.exploded_cfg[1], self.exploded_cfg[2]
                    exp_ord = []
                self.progress.emit(self.req_id, 72, 100, "Proyectando vista explotada...")
                pv_exp = project_exploded_view(
                    self.model,
                    explode_factor=ef,
                    explode_mode=em,
                    view_name=ev,
                    up_axis=self.up_axis,
                    unit_scale=self.unit_scale,
                    rot_deg=self.rot_deg,
                    crease_angle_deg=self.crease_angle,
                    include_hidden=False,
                    cancel_check=self.is_cancelled,
                    compute_shading=self.compute_shading,
                    part_order=exp_ord or None,
                )
                if self._cancelled:
                    return
                if pv_exp is not None:
                    res["exploded"] = pv_exp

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
    bom_overrides: Dict[str, Tuple[str, str]] = dataclasses.field(default_factory=dict)
    balloon_offsets: Dict[int, Tuple[float, float]] = dataclasses.field(default_factory=dict)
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
    assembly_layout: Optional[BlueprintLayout] = None
    main_cfg: Optional[BlueprintConfig] = None
    assembly_cfg: Optional[BlueprintConfig] = None
    active_sheet_kind: str = "main"
    rot_deg: List[int] = dataclasses.field(default_factory=lambda: [0, 0, 0])
    custom_dims: List[CustomDimension] = dataclasses.field(default_factory=list)
    view_offsets: Dict[str, Tuple[float, float]] = dataclasses.field(default_factory=dict)
    bom_overrides: Dict[str, Tuple[str, str]] = dataclasses.field(default_factory=dict)
    balloon_offsets: Dict[int, Tuple[float, float]] = dataclasses.field(default_factory=dict)
    explode_order: List[int] = dataclasses.field(default_factory=list)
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


class _LxLabel(QLabel):
    """QLabel cujo setText passa por MainWindow._lx (espanhol -> pt-BR em textos dinâmicos)."""

    def __init__(self, text: str, win: "MainWindow"):
        super().__init__(text)
        self._win = win

    def setText(self, text: str) -> None:  # noqa: N802 (API do Qt)
        super().setText(self._win._lx(text))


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
        self.title_block: TitleBlockData = _global_title_block_defaults(
            title_block_from_dict(self.app_cfg.get("title_block", {}))
        )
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
        self.assembly_layout: Optional[BlueprintLayout] = None
        self._main_cfg: Optional[BlueprintConfig] = None
        self._assembly_cfg: Optional[BlueprintConfig] = None
        self.active_sheet_kind: str = "main"
        self.rot_deg: List[int] = [0, 0, 0]
        self.custom_dims: List[CustomDimension] = []
        self.view_offsets: Dict[str, Tuple[float, float]] = {}
        self.bom_overrides: Dict[str, Tuple[str, str]] = {}
        self.balloon_offsets: Dict[int, Tuple[float, float]] = {}
        self.explode_order: List[int] = []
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
        self._update_check_worker: Optional[UpdateCheckWorker] = None
        self._updating_now: bool = False

        self._build_ui()
        self._apply_hotkeys()
        self._restore_ui_prefs()
        self._create_initial_tab()
        self._refresh_param_indicators()
        self._reset_undo_history()
        self.apply_app_settings(self.app_settings, save=False, force=True)

        if initial_file and os.path.isfile(initial_file):
            self._show_editor_view()
            QTimer.singleShot(100, lambda: self.open_file(initial_file))
        else:
            self._show_home_view()
        if (
            os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen"
            and os.environ.get("COTA3D_DISABLE_WELCOME") != "1"
            and self.app_settings.get("show_welcome_tutorial", True)
        ):
            QTimer.singleShot(450, self._maybe_show_welcome_tutorial)
        if (
            os.environ.get("QT_QPA_PLATFORM", "").lower() != "offscreen"
            and os.environ.get("COTA3D_DISABLE_AUTO_UPDATE") != "1"
        ):
            QTimer.singleShot(2500, self._maybe_check_updates_on_startup)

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
        rf.register(self.cmb_font, "Tipografía del plano", lambda: self.cmb_font.setCurrentIndex(0))
        rf.register(self.chk_hidden, "Líneas ocultas punteadas", lambda: self.chk_hidden.setChecked(True))
        rf.register(self.chk_grid, "Mostrar grilla técnica", lambda: self.chk_grid.setChecked(True))
        rf.register(self.spn_grid_step, "Paso de grilla", lambda: self.spn_grid_step.setValue(10.0))
        rf.register(self.chk_dims, "Cotas generales automáticas", lambda: self.chk_dims.setChecked(True))
        rf.register(self.chk_centerlines, "Líneas de centro (+) en agujeros", lambda: self.chk_centerlines.setChecked(True))
        rf.register(self.cmb_dim_unit, "Unidad de cotas", lambda: self.cmb_dim_unit.setCurrentIndex(0))
        rf.register(self.chk_cal, "Barra de calibración 50 mm", lambda: self.chk_cal.setChecked(True))
        rf.register(self.chk_shaded, "Sombreado técnico en vistas 3D", lambda: self.chk_shaded.setChecked(False))
        rf.register(self.cmb_up, "Eje vertical", lambda: self.cmb_up.setCurrentIndex(0))
        rf.register(self.cmb_units, "Unidades del archivo", lambda: self.cmb_units.setCurrentIndex(0))
        for w_cr in (self.spn_crease, self.sld_crease):
            rf.register(w_cr, "Ángulo aristas malla", lambda: self.spn_crease.setValue(25))
        rf.register(self.chk_exploded, "Activar Vista Explotada", lambda: self.chk_exploded.setChecked(False))
        rf.register(self.chk_exp_separate, "Vista de ensamble en hoja aparte", lambda: self.chk_exp_separate.setChecked(False))
        rf.register(self.cmb_exp_mode, "Modo de explosión", lambda: self.cmb_exp_mode.setCurrentIndex(0))
        rf.register(self.cmb_exp_view, "Vista de explosión", lambda: self.cmb_exp_view.setCurrentIndex(0))
        for w_exp in (self.spn_exp_pct, self.sld_exp_pct):
            rf.register(w_exp, "Factor de explosión", lambda: self.spn_exp_pct.setValue(100))
        rf.register(self.chk_balloons, "Globos numerados", lambda: self.chk_balloons.setChecked(True))
        rf.register(self.chk_bom, "Tabla BOM", lambda: self.chk_bom.setChecked(True))

    def _collect_profile_prefs(self) -> Dict[str, Any]:
        return {
            "views": {k: cb.isChecked() for k, cb in self.chk_views.items()},
            "standard": self.cmb_standard.currentIndex(),
            "scale": self.cmb_scale.currentIndex(),
            "paper_name": self.cmb_paper.currentText(),
            "orient": self.cmb_orient.currentIndex(),
            "auto_tile": self.chk_autotile.isChecked(),
            "show_mosaic_header": self.chk_mosaic_header.isChecked(),
            "show_mosaic_crosses": self.chk_mosaic_crosses.isChecked(),
            "show_mosaic_grid_in_title": self.chk_mosaic_grid_title.isChecked(),
            "show_iso_frame": self.chk_iso_frame.isChecked(),
            "binding_margin": self.chk_binding_margin.isChecked(),
            "overlap": float(self.spn_overlap.value()),
            "gap": float(self.spn_gap.value()),
            "cal_x": float(self.spn_cal_x.value()),
            "cal_y": float(self.spn_cal_y.value()),
            "tb_style": self.cmb_tb_style.currentIndex(),
            "sec_active": self.chk_section.isChecked(),
            "sec_axis": self.cmb_sec_axis.currentIndex(),
            "sec_pos": round(self._sec_ratio * 100.0, 2),
            "theme": self.cmb_theme.currentIndex(),
            "blueprint_font": self.cmb_font.currentIndex(),
            "grid_step": float(self.spn_grid_step.value()),
            "show_grid": self.chk_grid.isChecked(),
            "show_hidden": self.chk_hidden.isChecked(),
            "show_dims": self.chk_dims.isChecked(),
            "show_centerlines": self.chk_centerlines.isChecked(),
            "dim_unit": self.cmb_dim_unit.currentIndex(),
            "show_cal": self.chk_cal.isChecked(),
            "show_shaded": self.chk_shaded.isChecked(),
            "up_axis": self.cmb_up.currentIndex(),
            "units": self.cmb_units.currentIndex(),
            "crease": int(self.sld_crease.value()),
            "line_preset": self.cmb_line_preset.currentIndex(),
            "vis_w": float(self.spn_vis_w.value()),
            "hid_w": float(self.spn_hid_w.value()),
            "dim_w": float(self.spn_dim_w.value()),
            "dim_txt": float(self.spn_dim_txt.value()),
            "exploded_active": self.chk_exploded.isChecked(),
            "exploded_separate_sheet": self.chk_exp_separate.isChecked(),
            "exploded_pct": int(self.sld_exp_pct.value()),
            "exploded_mode": self.cmb_exp_mode.currentIndex(),
            "exploded_view": self.cmb_exp_view.currentIndex(),
            "show_balloons": self.chk_balloons.isChecked(),
            "show_bom": self.chk_bom.isChecked(),
        }

    def _apply_prefs_dict(self, prefs: Dict[str, Any], include_ui_flags: bool = False):
        if not prefs:
            prefs = copy.deepcopy(FACTORY_PREFS)
        widgets = [
            *self.chk_views.values(),
            self.cmb_standard, self.cmb_scale, self.cmb_paper, self.cmb_orient,
            self.chk_autotile, self.chk_mosaic_header, self.chk_mosaic_crosses, self.chk_mosaic_grid_title,
            self.chk_iso_frame, self.chk_binding_margin,
            self.spn_overlap, self.spn_gap,
            self.chk_section, self.cmb_sec_axis, self.sld_sec_pos, self.spn_sec_pct, self.spn_sec_mm,
            self.chk_exploded, self.chk_exp_separate, self.cmb_exp_mode, self.cmb_exp_view, self.spn_exp_pct, self.sld_exp_pct,
            self.chk_balloons, self.chk_bom,
            self.cmb_tb_style,
            self.cmb_theme, self.cmb_font, self.spn_grid_step, self.chk_grid, self.chk_hidden,
            self.chk_dims, self.chk_centerlines, self.cmb_dim_unit, self.chk_cal, self.chk_shaded,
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
            self.chk_mosaic_header.setChecked(bool(prefs.get("show_mosaic_header", True)))
            self.chk_mosaic_crosses.setChecked(bool(prefs.get("show_mosaic_crosses", True)))
            self.chk_mosaic_grid_title.setChecked(bool(prefs.get("show_mosaic_grid_in_title", True)))
            self.chk_iso_frame.setChecked(bool(prefs.get("show_iso_frame", False)))
            self.chk_binding_margin.setChecked(bool(prefs.get("binding_margin", False)))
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
            self.cmb_font.setCurrentIndex(max(0, min(4, int(prefs.get("blueprint_font", 0)))))
            self.spn_grid_step.setValue(float(prefs.get("grid_step", 10.0)))
            self.chk_grid.setChecked(bool(prefs.get("show_grid", True)))
            self.chk_hidden.setChecked(bool(prefs.get("show_hidden", True)))
            self.chk_dims.setChecked(bool(prefs.get("show_dims", True)))
            self.chk_centerlines.setChecked(bool(prefs.get("show_centerlines", True)))
            self.cmb_dim_unit.setCurrentIndex(int(prefs.get("dim_unit", 0)))
            self.chk_cal.setChecked(bool(prefs.get("show_cal", True)))
            self.chk_shaded.setChecked(bool(prefs.get("show_shaded", False)))
            self.chk_exploded.setChecked(bool(prefs.get("exploded_active", False)))
            self.chk_exp_separate.setChecked(bool(prefs.get("exploded_separate_sheet", False)))
            exp_pct_v = max(0, min(200, int(prefs.get("exploded_pct", 100))))
            self.spn_exp_pct.setValue(exp_pct_v)
            self.sld_exp_pct.setValue(exp_pct_v)
            self.cmb_exp_mode.setCurrentIndex(max(0, min(4, int(prefs.get("exploded_mode", 0)))))
            self.cmb_exp_view.setCurrentIndex(max(0, min(1, int(prefs.get("exploded_view", 0)))))
            self.chk_balloons.setChecked(bool(prefs.get("show_balloons", True)))
            self.chk_bom.setChecked(bool(prefs.get("show_bom", True)))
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
        self.app_cfg["title_block"] = dataclasses.asdict(_global_title_block_defaults(self.title_block))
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

    def _confirm_save_dirty_tab(self, tab: WorkspaceTab) -> bool:
        """Prompt Save / Discard / Cancel when closing a tab with unsaved changes. Returns True if safe to close."""
        if not tab or tab.model is None or not tab.project_dirty:
            return True
        if os.environ.get("QT_QPA_PLATFORM", "").lower() == "offscreen":
            return True
        name = tab.title or (tab.model.filename if tab.model else "Plano")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Cambios sin guardar")
        box.setText(f"¿Querés guardar los cambios en «{name}» antes de cerrar?")
        btn_save = box.addButton("Guardar", QMessageBox.AcceptRole)
        btn_discard = box.addButton("No guardar", QMessageBox.DestructiveRole)
        btn_cancel = box.addButton("Cancelar", QMessageBox.RejectRole)
        box.setDefaultButton(btn_save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is btn_cancel:
            return False
        if clicked is btn_save:
            # Make sure this tab is active before saving
            if tab in self._tabs:
                tidx = self._tabs.index(tab)
                if tidx != self._active_tab_idx:
                    self.tab_bar.setCurrentIndex(tidx)
            if tab.project_path:
                self._on_save_project()
            else:
                self._on_save_project_as()
            # If user cancelled the Save As dialog, abort close
            if tab.project_dirty:
                return False
        return True

    def closeEvent(self, event):
        if not self._updating_now and self.isVisible():
            self._save_active_tab_state()
            for t in list(self._tabs):
                if t.model is not None and t.project_dirty:
                    if not self._confirm_save_dirty_tab(t):
                        event.ignore()
                        return
        if (
            not self._updating_now
            and self.app_settings.get("confirm_close_with_dims", False)
            and self.isVisible()
        ):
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
        uw = getattr(self, "_update_check_worker", None)
        if uw is not None:
            try:
                if uw.isRunning():
                    uw.wait(1500)
            except RuntimeError:
                pass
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
        self.main_stack = QStackedWidget()
        self.setCentralWidget(self.main_stack)

        brand_ic = QIcon(LOGO_PNG_PATH) if os.path.isfile(LOGO_PNG_PATH) else self.windowIcon()
        self.home_view = HomeView(brand_ic, SAMPLES_DIR, THUMB_DIR, self)
        self.home_view.open_dialog_requested.connect(self._on_open_dialog)
        self.home_view.open_file_requested.connect(self._on_home_open_file)
        self.home_view.remove_recent_requested.connect(self._on_remove_recent_file)
        self.home_view.clear_recent_requested.connect(self._on_clear_recent_files)
        self.home_view.settings_requested.connect(self._on_settings)
        self.home_view.about_requested.connect(self._on_about)
        self.home_view.tutorial_requested.connect(self._on_home_tutorial)
        self.home_view.back_to_editor_requested.connect(self._show_editor_view)
        self.main_stack.addWidget(self.home_view)

        central = QWidget()
        self.main_stack.addWidget(central)
        root_lay = QVBoxLayout(central)
        root_lay.setContentsMargins(0, 0, 0, 0)
        root_lay.setSpacing(0)

        # --- v3.0.0 Unified CAD Exchanger Top Bar (MBMR + Abrir + Integrated Tabs | Badge + Guardar + Imprimir + Exportar | Tema + Ajustes + ?) ---
        toolbar_frame = QFrame()
        toolbar_frame.setObjectName("topToolbar")
        top_bar = QHBoxLayout(toolbar_frame)
        top_bar.setContentsMargins(10, 5, 10, 5)
        top_bar.setSpacing(6)

        self.btn_home_menu = QPushButton("☰")
        self.btn_home_menu.setObjectName("flatBtn")
        self.btn_home_menu.setFixedHeight(28)
        self.btn_home_menu.setMinimumWidth(34)
        self.btn_home_menu.setCursor(Qt.PointingHandCursor)
        self.btn_home_menu.setToolTip("Menú principal / Volver a Inicio")
        home_menu = QMenu(self.btn_home_menu)
        self.act_back_home = QAction("← Volver a Inicio", self)
        self.act_back_home.triggered.connect(self._show_home_view)
        home_menu.addAction(self.act_back_home)
        home_menu.addSeparator()
        act_m_open = QAction("Abrir archivo / proyecto...", self)
        act_m_open.triggered.connect(self._on_open_dialog)
        home_menu.addAction(act_m_open)
        act_m_save = QAction("Guardar proyecto (.cota3d)", self)
        act_m_save.triggered.connect(self._on_save_project)
        home_menu.addAction(act_m_save)
        act_m_print = QAction("Imprimir 1:1...", self)
        act_m_print.triggered.connect(self._on_print_dialog)
        home_menu.addAction(act_m_print)
        home_menu.addSeparator()
        act_m_set = QAction("Ajustes...", self)
        act_m_set.triggered.connect(self._on_settings)
        home_menu.addAction(act_m_set)
        act_m_about = QAction("Acerca de...", self)
        act_m_about.triggered.connect(self._on_about)
        home_menu.addAction(act_m_about)
        self.btn_home_menu.setMenu(home_menu)
        if os.path.isfile(LOGO_PNG_PATH):
            self.btn_home_menu.setIcon(QIcon(LOGO_PNG_PATH))
            self.btn_home_menu.setIconSize(QSize(20, 20))
            self.btn_home_menu.setText("")
            self.btn_home_menu.setFixedSize(44, 28)
        top_bar.addWidget(self.btn_home_menu)

        self.btn_open = QPushButton("Abrir")
        self.btn_open.setObjectName("primaryBtn")
        self.btn_open.setToolTip("Abrir modelo 3D (.STEP, .STL, .OBJ, .3MF, .GLB, .KN5)")
        self.btn_open.clicked.connect(self._on_open_dialog)
        top_bar.addWidget(self.btn_open)

        sep_tabs = QFrame()
        sep_tabs.setObjectName("topSep")
        sep_tabs.setFixedSize(1, 20)
        top_bar.addWidget(sep_tabs)

        # Integrated document tabs right inside the top bar (CAD Exchanger / Fusion 360 style)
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
        top_bar.addWidget(self.tab_bar, 0, Qt.AlignVCenter)

        self.btn_new_tab = QPushButton("")
        self.btn_new_tab.setObjectName("tabAddBtn")
        self.btn_new_tab.setFixedSize(28, 26)
        self.btn_new_tab.setIconSize(QSize(13, 13))
        self.btn_new_tab.setCursor(Qt.PointingHandCursor)
        self.btn_new_tab.setToolTip("Nueva pestaña vacía (Ctrl+T)")
        self.btn_new_tab.clicked.connect(self._on_new_tab)
        top_bar.addWidget(self.btn_new_tab, 0, Qt.AlignVCenter)

        self.btn_dup_tab = QPushButton("⧉")
        self.btn_dup_tab.setObjectName("iconTopBtn")
        self.btn_dup_tab.setFixedSize(28, 26)
        self.btn_dup_tab.setCursor(Qt.PointingHandCursor)
        self.btn_dup_tab.setToolTip("Duplicar la pestaña actual para probar otra variante (Ctrl+Shift+T)")
        self.btn_dup_tab.clicked.connect(lambda: self._on_duplicate_tab(switch_to_new=True))
        top_bar.addWidget(self.btn_dup_tab, 0, Qt.AlignVCenter)

        # Backwards-compat hidden file pill (active tab now displays filename cleanly)
        self.btn_file_pill = QPushButton("Ningún modelo cargado")
        self.btn_file_pill.setObjectName("filePillBtn")
        self.btn_file_pill.hide()

        top_bar.addStretch(1)

        self.lbl_file_badge = QLabel("")
        self.lbl_file_badge.setObjectName("fileKindBadge")
        self.lbl_file_badge.hide()
        top_bar.addWidget(self.lbl_file_badge)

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

        act_dxf = QAction("DXF 1:1 con Capas (AutoCAD / CNC / Láser)", self)
        act_dxf.triggered.connect(self._on_export_dxf)
        export_menu.addAction(act_dxf)

        act_dxf_laser = QAction("DXF Láser / CAM (solo contornos 1:1)", self)
        act_dxf_laser.triggered.connect(self._on_export_dxf_laser)
        export_menu.addAction(act_dxf_laser)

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

        # --- v3.0.0 Floating-Style CAD Exchanger Tool Ribbon (Unified Centered Pill Dock + Compact Page Pill) ---
        nav_frame = QFrame()
        nav_frame.setObjectName("previewNavBar")
        nav_bar = QHBoxLayout(nav_frame)
        nav_bar.setContentsMargins(10, 6, 10, 6)
        nav_bar.setSpacing(8)

        nav_bar.addStretch(1)

        # Centered rounded CAD Tool Pill Dock (includes Propiedades & Cotas integrated!)
        self.cad_pill_dock = QFrame()
        self.cad_pill_dock.setObjectName("cadPillDock")
        dock_lay = QHBoxLayout(self.cad_pill_dock)
        dock_lay.setContentsMargins(6, 3, 6, 3)
        dock_lay.setSpacing(3)

        def _add_dock_sep():
            s = QFrame()
            s.setObjectName("cadToolSep")
            s.setFixedSize(1, 18)
            dock_lay.addWidget(s)

        self.btn_props_pill = QPushButton("☰ Propiedades")
        self.btn_props_pill.setObjectName("flatBtn")
        self.btn_props_pill.setCheckable(True)
        self.btn_props_pill.setChecked(True)
        self.btn_props_pill.setCursor(Qt.PointingHandCursor)
        self.btn_props_pill.setToolTip("Mostrar u ocultar panel de Propiedades (Ctrl+B)")
        self.btn_props_pill.clicked.connect(self._toggle_sidebar)
        dock_lay.addWidget(self.btn_props_pill)

        _add_dock_sep()

        self.btn_fit = QPushButton("Ajustar")
        self.btn_fit.setObjectName("flatBtn")
        self.btn_fit.setToolTip("Ajustar plano a la ventana (Ctrl+0)")
        self.btn_fit.clicked.connect(lambda: self.canvas.fit_view())
        dock_lay.addWidget(self.btn_fit)

        self.btn_mode_mosaic = QPushButton("Vista: Mosaico")
        self.btn_mode_mosaic.setObjectName("flatBtn")
        self.btn_mode_mosaic.setCheckable(True)
        self.btn_mode_mosaic.setChecked(True)
        self.btn_mode_mosaic.setToolTip("Alternar entre vista Mosaico completo y Hoja individual")
        self.btn_mode_mosaic.toggled.connect(self._on_mosaic_toggled)
        dock_lay.addWidget(self.btn_mode_mosaic)

        self.btn_hud = QPushButton("Coords")
        self.btn_hud.setObjectName("flatBtn")
        self.btn_hud.setCheckable(True)
        self.btn_hud.setChecked(False)
        self.btn_hud.setToolTip("Mostrar metadatos del archivo y coordenadas globales/relativas flotantes (Ctrl+I)")
        self.btn_hud.toggled.connect(self._on_hud_toggled)
        dock_lay.addWidget(self.btn_hud)

        _add_dock_sep()

        self.btn_measure = QPushButton("Acotar")
        self.btn_measure.setObjectName("flatBtn")
        self.btn_measure.setCheckable(True)
        self.btn_measure.setChecked(False)
        self.btn_measure.setToolTip("Acotar (3 clics): Ctrl=imán, Shift=0°/90°, Alt=movimiento fino 5×")
        self.btn_measure.toggled.connect(self._on_measure_toggled)
        dock_lay.addWidget(self.btn_measure)

        self.btn_radial = QPushButton("Ø / R")
        self.btn_radial.setObjectName("flatBtn")
        self.btn_radial.setCheckable(True)
        self.btn_radial.setChecked(False)
        self.btn_radial.setToolTip("Acotar Diámetro (Ø) o Radio (R) IRAM 4513: Clic 1 = círculo/arco, Clic 2 = ubicar (Clic der. = Ø/R)")
        self.btn_radial.toggled.connect(self._on_radial_toggled)
        dock_lay.addWidget(self.btn_radial)

        self.btn_angle = QPushButton("∠ Ángulo")
        self.btn_angle.setObjectName("flatBtn")
        self.btn_angle.setCheckable(True)
        self.btn_angle.setChecked(False)
        self.btn_angle.setToolTip("Acotar ángulo (∠): Clic 1 = Vértice, Clic 2 = Brazo 1, Clic 3 = Brazo 2")
        self.btn_angle.toggled.connect(self._on_angle_toggled)
        dock_lay.addWidget(self.btn_angle)

        self.btn_pcd = QPushButton("◎ PCD")
        self.btn_pcd.setObjectName("flatBtn")
        self.btn_pcd.setCheckable(True)
        self.btn_pcd.setChecked(False)
        self.btn_pcd.setToolTip("Círculo de centros / PCD (Bolt Circle): Clic 1 = Centro, Clic 2 = Agujero, Clic 3 = Ubicar")
        self.btn_pcd.toggled.connect(self._on_pcd_toggled)
        dock_lay.addWidget(self.btn_pcd)

        self.btn_note = QPushButton("Nota")
        self.btn_note.setObjectName("flatBtn")
        self.btn_note.setCheckable(True)
        self.btn_note.setChecked(False)
        self.btn_note.setToolTip("Nota con flecha: Clic 1 = punta sobre pieza, Clic 2 = ubicación del texto")
        self.btn_note.toggled.connect(self._on_note_toggled)
        dock_lay.addWidget(self.btn_note)

        self.btn_roughness = QPushButton("Ra")
        self.btn_roughness.setObjectName("flatBtn")
        self.btn_roughness.setCheckable(True)
        self.btn_roughness.setChecked(False)
        self.btn_roughness.setToolTip("Símbolo de rugosidad superficial (ISO 1302 / IRAM 4517)")
        self.btn_roughness.toggled.connect(self._on_roughness_toggled)
        dock_lay.addWidget(self.btn_roughness)

        self.btn_detail = QPushButton("Detalle")
        self.btn_detail.setObjectName("flatBtn")
        self.btn_detail.setCheckable(True)
        self.btn_detail.setChecked(False)
        self.btn_detail.setToolTip("Vista de Detalle circular (2:1): Clic 1 = centro, Clic 2 = radio, Clic 3 = ubicar (Ctrl = libre)")
        self.btn_detail.toggled.connect(self._on_detail_toggled)
        dock_lay.addWidget(self.btn_detail)

        _add_dock_sep()

        self.btn_move_views = QPushButton("Mover vistas")
        self.btn_move_views.setObjectName("flatBtn")
        self.btn_move_views.setCheckable(True)
        self.btn_move_views.setChecked(False)
        self.btn_move_views.setToolTip("Reubicar vistas estilo Sims (Shift=eje, Alt=fino 0.1 mm, 2× clic=auto)")
        self.btn_move_views.toggled.connect(self._on_move_views_toggled)
        dock_lay.addWidget(self.btn_move_views)

        self.btn_quick_explode = QPushButton("Explotar ▾")
        self.btn_quick_explode.setObjectName("flatBtn")
        self.btn_quick_explode.setToolTip("Control flotante rápido de Vista Explotada")
        self.btn_quick_explode.clicked.connect(self._on_open_quick_explode_popover)
        dock_lay.addWidget(self.btn_quick_explode)

        self.btn_compare = QPushButton("Comparar")
        self.btn_compare.setObjectName("flatBtn")
        self.btn_compare.setCheckable(True)
        self.btn_compare.setChecked(False)
        self.btn_compare.setToolTip("Comparar lado a lado gráficos y mediciones con otra pestaña")
        self.btn_compare.toggled.connect(self._on_toggle_compare)
        dock_lay.addWidget(self.btn_compare)

        _add_dock_sep()

        self.btn_cotas_panel = QPushButton("Cotas (0)")
        self.btn_cotas_panel.setObjectName("flatBtn")
        self.btn_cotas_panel.setCheckable(True)
        self.btn_cotas_panel.setChecked(False)
        self.btn_cotas_panel.setCursor(Qt.PointingHandCursor)
        self.btn_cotas_panel.setToolTip("Mostrar u ocultar el panel derecho de cotas manuales (Ctrl+L)")
        self.btn_cotas_panel.toggled.connect(self._on_toggle_cotas_panel)
        dock_lay.addWidget(self.btn_cotas_panel)

        nav_bar.addWidget(self.cad_pill_dock)
        nav_bar.addStretch(1)

        self.btn_sheet_main = QPushButton("Hoja 1: Plano")
        self.btn_sheet_main.setObjectName("flatBtn")
        self.btn_sheet_main.setCheckable(True)
        self.btn_sheet_main.setChecked(True)
        self.btn_sheet_main.setToolTip("Ver Hoja 1 (Plano técnico con vistas ortográficas y cortes)")
        self.btn_sheet_main.clicked.connect(lambda: self._switch_active_sheet("main"))
        self.btn_sheet_main.hide()
        nav_bar.addWidget(self.btn_sheet_main)

        self.btn_sheet_asm = QPushButton("Hoja 2: Ensamble")
        self.btn_sheet_asm.setObjectName("flatBtn")
        self.btn_sheet_asm.setCheckable(True)
        self.btn_sheet_asm.setChecked(False)
        self.btn_sheet_asm.setToolTip("Ver Hoja 2 independiente (Vista explosionada + globos + tabla BOM)")
        self.btn_sheet_asm.clicked.connect(lambda: self._switch_active_sheet("assembly"))
        self.btn_sheet_asm.hide()
        nav_bar.addWidget(self.btn_sheet_asm)

        page_pill = QFrame()
        page_pill.setObjectName("cadPillDock")
        page_lay = QHBoxLayout(page_pill)
        page_lay.setContentsMargins(4, 2, 4, 2)
        page_lay.setSpacing(2)

        self.btn_prev_page = QPushButton("‹")
        self.btn_prev_page.setObjectName("flatBtn")
        self.btn_prev_page.setFixedWidth(24)
        self.btn_prev_page.setEnabled(False)
        self.btn_prev_page.setToolTip("Hoja anterior (PgUp)")
        self.btn_prev_page.clicked.connect(self._on_prev_page)
        page_lay.addWidget(self.btn_prev_page)

        self.lbl_page = _LxLabel("Hoja 1 / 1", self)
        self.lbl_page.setStyleSheet("padding: 0 6px; font-weight: 600; font-size: 11px;")
        page_lay.addWidget(self.lbl_page)

        self.btn_next_page = QPushButton("›")
        self.btn_next_page.setObjectName("flatBtn")
        self.btn_next_page.setFixedWidth(24)
        self.btn_next_page.setEnabled(False)
        self.btn_next_page.setToolTip("Hoja siguiente (PgDown)")
        self.btn_next_page.clicked.connect(self._on_next_page)
        page_lay.addWidget(self.btn_next_page)
        nav_bar.addWidget(page_pill)

        root_lay.addWidget(nav_frame)

        # --- Main Workspace: [Collapsible Properties Drawer] | [Full-Bleed Canvas] | [Collapsible Cotas Drawer] ---
        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)
        root_lay.addLayout(body_row, 1)

        # Backwards-compat hidden edge button (replaced by sleek btn_props_pill in CAD ribbon)
        self.btn_edge_expand = QPushButton("")
        self.btn_edge_expand.setObjectName("edgeExpandBtn")
        self.btn_edge_expand.hide()

        splitter = QSplitter(Qt.Horizontal)
        splitter.setHandleWidth(1)
        body_row.addWidget(splitter, 1)

        # Left Sidebar Wrapper (Header with built-in collapse button + Scrollable flat sections)
        self.sidebar_panel = QWidget()
        self.sidebar_panel.setMinimumWidth(276)
        self.sidebar_panel.setMaximumWidth(356)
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
        self.lbl_dims = _LxLabel("Dimensiones: —", self)
        sec_parts.content_layout.addWidget(self.lbl_dims)

        self.list_parts = QListWidget()
        self.list_parts.setMaximumHeight(96)
        self.list_parts.itemChanged.connect(self._on_part_toggled)
        sec_parts.content_layout.addWidget(self.list_parts)

        row_pbtns = QHBoxLayout()
        self.btn_parts_all = QPushButton("Todas")
        self.btn_parts_all.clicked.connect(lambda: self._set_all_parts(True))
        self.btn_parts_none = QPushButton("Ninguna")
        self.btn_parts_none.clicked.connect(lambda: self._set_all_parts(False))
        row_pbtns.addWidget(self.btn_parts_all)
        row_pbtns.addWidget(self.btn_parts_none)
        sec_parts.content_layout.addLayout(row_pbtns)

        # 2) Orthographic Views (Collapsible)
        sec_views = self._add_section(ctrl_lay, "views", "Vistas Ortográficas", default_expanded=True)
        lay_views = QGridLayout()
        self.chk_views: Dict[str, QCheckBox] = {}
        view_defs = [
            ("top", "Planta", True, 0, 0),
            ("front", "Frente", True, 0, 1),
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

        self.btn_rot_reset = QPushButton("↺ Resetear rotación (0°)")
        self.btn_rot_reset.clicked.connect(self._reset_rotation)
        lay_rot.addWidget(self.btn_rot_reset, 3, 0, 1, 5)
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

        # 4b) Assembly & Exploded View + BOM (Collapsible)
        sec_asm = self._add_section(ctrl_lay, "assembly", "Ensamble y Vista Explotada", default_expanded=False)
        lay_asm = QGridLayout()

        self.chk_exploded = QCheckBox("Activar Vista Explotada")
        self.chk_exploded.setChecked(False)
        self.chk_exploded.stateChanged.connect(self._on_projection_param_changed)
        self._bind_check_param(
            "assembly", lay_asm, 0, 0, 2, self.chk_exploded,
            "exploded_active", "Activar Vista Explotada", FACTORY_PREFS["exploded_active"],
        )

        self.chk_exp_separate = QCheckBox("Vista de ensamble en hoja aparte")
        self.chk_exp_separate.setChecked(False)
        self.chk_exp_separate.setToolTip(
            "Separa en 2 hojas dentro de la misma pestaña:\n"
            "• Hoja 1: Plano técnico (vistas ortográficas y cortes)\n"
            "• Hoja 2: Vista explosionada + globos + tabla BOM (navegable y exportable en el mismo PDF/impresión)"
        )
        self.chk_exp_separate.stateChanged.connect(self._on_exp_separate_changed)
        self._bind_check_param(
            "assembly", lay_asm, 1, 0, 2, self.chk_exp_separate,
            "exploded_separate_sheet", "Vista de ensamble en hoja aparte", FACTORY_PREFS["exploded_separate_sheet"],
        )

        self.btn_assembly_sheet = QPushButton("⚡ Solo Lámina de Ensamble")
        self.btn_assembly_sheet.setToolTip("Oculta las vistas ortográficas, activa Vista Explotada + Globos + Tabla BOM y ajusta a 1 hoja.")
        self.btn_assembly_sheet.clicked.connect(self._on_preset_assembly_sheet)
        lay_asm.addWidget(self.btn_assembly_sheet, 2, 0, 1, 2)

        self.cmb_exp_mode = QComboBox()
        self.cmb_exp_mode.addItems(["Automático (Smart)", "Eje X", "Eje Y", "Eje Z", "Radial 3D"])
        self.cmb_exp_mode.currentIndexChanged.connect(self._on_projection_param_changed)
        self._bind_grid_param(
            "assembly", lay_asm, 3, QLabel("Dirección:"), self.cmb_exp_mode,
            "exploded_mode", "Modo de explosión",
            lambda: self.cmb_exp_mode.currentIndex(),
            lambda v: self.cmb_exp_mode.setCurrentIndex(int(v)),
            FACTORY_PREFS["exploded_mode"],
        )

        self.cmb_exp_view = QComboBox()
        self.cmb_exp_view.addItems(["Isométrica (ISO)", "Caballera (45°)"])
        self.cmb_exp_view.currentIndexChanged.connect(self._on_projection_param_changed)
        self._bind_grid_param(
            "assembly", lay_asm, 4, QLabel("Vista base:"), self.cmb_exp_view,
            "exploded_view", "Vista de explosión",
            lambda: self.cmb_exp_view.currentIndex(),
            lambda v: self.cmb_exp_view.setCurrentIndex(int(v)),
            FACTORY_PREFS["exploded_view"],
        )

        self.spn_exp_pct = QSpinBox()
        self.spn_exp_pct.setRange(0, 200)
        self.spn_exp_pct.setSuffix(" %")
        self.spn_exp_pct.setValue(100)
        self.spn_exp_pct.setKeyboardTracking(False)
        self.spn_exp_pct.valueChanged.connect(self._on_exp_pct_spin_changed)
        self._bind_grid_param(
            "assembly", lay_asm, 5, QLabel("Separación:"), self.spn_exp_pct,
            "exploded_pct", "Factor de explosión (%)",
            lambda: int(self.sld_exp_pct.value()),
            lambda v: self.spn_exp_pct.setValue(int(v)),
            FACTORY_PREFS["exploded_pct"],
        )

        self.sld_exp_pct = QSlider(Qt.Horizontal)
        self.sld_exp_pct.setRange(0, 200)
        self.sld_exp_pct.setValue(100)
        self.sld_exp_pct.valueChanged.connect(self._on_exp_pct_changed)
        lay_asm.addWidget(self.sld_exp_pct, 6, 0, 1, 2)

        self.chk_balloons = QCheckBox("Globos numerados (1, 2, 3...)")
        self.chk_balloons.setChecked(True)
        self.chk_balloons.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "assembly", lay_asm, 7, 0, 2, self.chk_balloons,
            "show_balloons", "Globos numerados", FACTORY_PREFS["show_balloons"],
        )

        self.chk_bom = QCheckBox("Tabla BOM (Lista de Materiales)")
        self.chk_bom.setChecked(True)
        self.chk_bom.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "assembly", lay_asm, 8, 0, 2, self.chk_bom,
            "show_bom", "Tabla BOM", FACTORY_PREFS["show_bom"],
        )

        self.btn_edit_bom = QPushButton("Editar Tabla BOM...")
        self.btn_edit_bom.clicked.connect(self._on_edit_bom)
        lay_asm.addWidget(self.btn_edit_bom, 9, 0, 1, 2)

        self.btn_exp_order = QPushButton("Orden de explosión...")
        self.btn_exp_order.setToolTip("Reordenar la secuencia de explosión de piezas (ancla fija y orden de separación).")
        self.btn_exp_order.clicked.connect(self._on_edit_explosion_order)
        lay_asm.addWidget(self.btn_exp_order, 10, 0, 1, 2)
        sec_asm.content_layout.addLayout(lay_asm)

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

        self.chk_mosaic_header = QCheckBox("Encabezado superior de mosaico")
        self.chk_mosaic_header.setChecked(True)
        self.chk_mosaic_header.setToolTip("Muestra u oculta el rótulo superior «MOSAICO A1 (Hoja 1/N)...» en planos multi-hoja.")
        self.chk_mosaic_header.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "page", lay_page, 9, 0, 2, self.chk_mosaic_header,
            "show_mosaic_header", "Encabezado superior de mosaico", FACTORY_PREFS["show_mosaic_header"],
        )

        self.chk_mosaic_crosses = QCheckBox("Cruces de registro (+) en mosaico")
        self.chk_mosaic_crosses.setChecked(True)
        self.chk_mosaic_crosses.setToolTip("Muestra u oculta las cruces de registro (+) sobre las líneas de corte en planos multi-hoja.")
        self.chk_mosaic_crosses.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "page", lay_page, 10, 0, 2, self.chk_mosaic_crosses,
            "show_mosaic_crosses", "Cruces de registro (+) en mosaico", FACTORY_PREFS["show_mosaic_crosses"],
        )

        self.chk_mosaic_grid_title = QCheckBox("Indicar grilla (2×1) en rótulo")
        self.chk_mosaic_grid_title.setChecked(True)
        self.chk_mosaic_grid_title.setToolTip("Si se desactiva, muestra solo «LÁMINA Nº 1» limpia en el rótulo incluso en planos multi-hoja.")
        self.chk_mosaic_grid_title.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "page", lay_page, 11, 0, 2, self.chk_mosaic_grid_title,
            "show_mosaic_grid_in_title", "Indicar grilla (2×1) en rótulo", FACTORY_PREFS["show_mosaic_grid_in_title"],
        )

        self.chk_iso_frame = QCheckBox("Marco con coordenadas (ISO 5457 / IRAM 4504)")
        self.chk_iso_frame.setChecked(False)
        self.chk_iso_frame.setToolTip("Dibuja la banda perimetral de 5 mm con zonas alfanuméricas (A–D / 1–6), 4 señales de centrado y flecha de orientación.")
        self.chk_iso_frame.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "page", lay_page, 12, 0, 2, self.chk_iso_frame,
            "show_iso_frame", "Marco con coordenadas (ISO 5457)", FACTORY_PREFS["show_iso_frame"],
        )

        self.chk_binding_margin = QCheckBox("Margen de archivado (25 mm izq.)")
        self.chk_binding_margin.setChecked(False)
        self.chk_binding_margin.setToolTip("Aplica el margen izquierdo oficial de 25 mm (IRAM 4504) para perforar y encarpetar el plano.")
        self.chk_binding_margin.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "page", lay_page, 13, 0, 2, self.chk_binding_margin,
            "binding_margin", "Margen de archivado (25 mm izq.)", FACTORY_PREFS["binding_margin"],
        )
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
        self.cmb_theme.addItems([
            "Blanco Técnico (impresión)",
            "Blueprint Clásico (azul)",
            "CAD Oscuro",
            "Estilógrafo (blanco y negro)",
        ])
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

        self.chk_centerlines = QCheckBox("Líneas de centro (+) en agujeros")
        self.chk_centerlines.setChecked(True)
        self.chk_centerlines.setToolTip("Dibuja ejes trazo-punto (IRAM 4502) en los agujeros detectados de las vistas ortográficas.")
        self.chk_centerlines.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "style", lay_style, 4, 0, 2, self.chk_centerlines,
            "show_centerlines", "Líneas de centro (+)", FACTORY_PREFS["show_centerlines"],
        )

        self.cmb_dim_unit = QComboBox()
        self.cmb_dim_unit.addItems(["Milímetros (mm)", "Centímetros (cm)", "Metros (m)", "Pulgadas (in)"])
        self.cmb_dim_unit.setToolTip("Unidad de visualización para todas las cotas del plano (automáticas, lineales, Ø y R).")
        self.cmb_dim_unit.currentIndexChanged.connect(self._on_dim_unit_changed)
        self._bind_grid_param(
            "style", lay_style, 5, QLabel("Unidad de cotas:"), self.cmb_dim_unit,
            "dim_unit", "Unidad de cotas",
            lambda: self.cmb_dim_unit.currentIndex(),
            lambda v: self.cmb_dim_unit.setCurrentIndex(int(v)),
            FACTORY_PREFS["dim_unit"],
        )

        self.chk_cal = QCheckBox("Barra calibración 50 mm (Hoja A1)")
        self.chk_cal.setChecked(True)
        self.chk_cal.stateChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_check_param(
            "style", lay_style, 6, 0, 2, self.chk_cal,
            "show_cal", "Barra de calibración 50 mm", FACTORY_PREFS["show_cal"],
        )

        self.cmb_up = QComboBox()
        self.cmb_up.addItems(["Z-up (CAD / Impresión 3D)", "Y-up (Blender / OBJ)"])
        self.cmb_up.currentIndexChanged.connect(self._on_projection_param_changed)
        self._bind_grid_param(
            "style", lay_style, 7, QLabel("Eje vertical:"), self.cmb_up,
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
            "style", lay_style, 8, QLabel("Unidades archivo:"), self.cmb_units,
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
            "style", lay_style, 9, self.lbl_crease, self.spn_crease,
            "crease", "Ángulo aristas malla",
            lambda: int(self.sld_crease.value()),
            lambda v: self.spn_crease.setValue(int(v)),
            FACTORY_PREFS["crease"],
        )

        self.sld_crease = QSlider(Qt.Horizontal)
        self.sld_crease.setRange(5, 60)
        self.sld_crease.setValue(25)
        self.sld_crease.valueChanged.connect(self._on_crease_changed)
        lay_style.addWidget(self.sld_crease, 10, 0, 1, 2)

        self.chk_shaded = QCheckBox("Sombreado técnico en vistas 3D")
        self.chk_shaded.setChecked(False)
        self.chk_shaded.setToolTip("Aplica sombreado plano con colores del modelo en Isométrica, Caballera y Vista Explotada.")
        self.chk_shaded.stateChanged.connect(self._on_projection_param_changed)
        self._bind_check_param(
            "style", lay_style, 11, 0, 2, self.chk_shaded,
            "show_shaded", "Sombreado técnico en vistas 3D", FACTORY_PREFS["show_shaded"],
        )

        self.cmb_font = QComboBox()
        self.cmb_font.addItems([
            "Tecnico Fino (IRAM 4503)",
            "Tecnico Fino Inclinado (IRAM 75°)",
            "Tecnico Grueso (Negrita)",
            "Tecnico Grueso Inclinado",
            "Monoespaciada (Consolas)",
        ])
        self.cmb_font.setToolTip("Tipografía técnica IRAM 4503 (Fino, Inclinado 75°, Grueso o Grueso Inclinado) o monoespaciada.")
        self.cmb_font.currentIndexChanged.connect(lambda _=0: self._rebuild_layout_only())
        self._bind_grid_param(
            "style", lay_style, 12, QLabel("Tipografía:"), self.cmb_font,
            "blueprint_font", "Tipografía del plano",
            lambda: self.cmb_font.currentIndex(),
            lambda v: self.cmb_font.setCurrentIndex(int(v)),
            FACTORY_PREFS["blueprint_font"],
        )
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

        # --- Right Preview Panel (Full-Bleed Canvas / Compare Split + Compare Table) ---
        right_widget = QWidget()
        right_lay = QVBoxLayout(right_widget)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)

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
        self.canvas.balloon_offset_committed.connect(self._on_balloon_offset_committed)
        self.canvas.balloon_offset_reset_requested.connect(self._on_balloon_offset_reset)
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
        btn_tol_c = QPushButton("Tolerancia (±)...")
        btn_tol_c.setToolTip("Agregar tolerancia (±0.10, +0.05/-0.02, H7) o escala de Detalle (2:1, 3:1)")
        btn_tol_c.clicked.connect(self._on_edit_selected_cota_tolerance)
        btn_del_c = QPushButton("Borrar")
        btn_del_c.setToolTip("Borrar cota seleccionada (Supr)")
        btn_del_c.clicked.connect(self._on_delete_selected_cota)
        row_cbtns.addWidget(btn_edit_c)
        row_cbtns.addWidget(btn_del_c)
        cotas_inner.addLayout(row_cbtns)
        cotas_inner.addWidget(btn_tol_c)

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

        self.lbl_sheets_badge = _LxLabel("", self)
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
        if self.model is not None and section_key not in ("views", "section", "style", "assembly"):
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
        self.bom_overrides.clear()
        self.balloon_offsets.clear()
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
        theme_map = ["white", "blueprint", "dark", "ink"]
        theme = theme_map[min(3, max(0, int(p.get("theme", 0))))]
        ax_map = ["Z", "X", "Y"]
        sec_ax = ax_map[min(2, max(0, int(p.get("sec_axis", 0))))]
        unit_map = ["mm", "cm", "m", "in"]
        dunit = unit_map[min(3, max(0, int(p.get("dim_unit", 0))))]
        exp_mode_map = ["auto", "axis_x", "axis_y", "axis_z", "radial"]
        exp_mode = exp_mode_map[min(4, max(0, int(p.get("exploded_mode", 0))))]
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
            show_centerlines=bool(p.get("show_centerlines", True)),
            show_calibration=bool(p.get("show_cal", True)),
            show_mosaic_header=bool(p.get("show_mosaic_header", True)),
            show_mosaic_crosses=bool(p.get("show_mosaic_crosses", True)),
            show_mosaic_grid_in_title=bool(p.get("show_mosaic_grid_in_title", True)),
            show_iso_frame=bool(p.get("show_iso_frame", False)),
            binding_margin=bool(p.get("binding_margin", False)),
            model_volume_cm3=(tab.model.volume_cm3(unit_scale=1.0) if tab.model is not None else 0.0),
            theme=theme,
            blueprint_font=["tecnico", "tecnico_italic", "tecnico_bold", "tecnico_bold_italic", "mono"][max(0, min(4, int(p.get("blueprint_font", 0))))],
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
            exploded_enabled=bool(p.get("exploded_active", False)),
            exploded_separate_sheet=bool(p.get("exploded_separate_sheet", False)),
            exploded_factor=max(0.0, float(p.get("exploded_pct", 100)) / 100.0),
            exploded_mode=exp_mode,
            show_balloons=bool(p.get("show_balloons", True)),
            balloon_offsets=dict(tab.balloon_offsets),
            show_bom=bool(p.get("show_bom", True)),
            bom_entries=self._current_bom_entries(tab.model, tab.bom_overrides),
            show_shaded=bool(p.get("show_shaded", False)),
            lang=str(self.app_settings.get("language", "es")),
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
            title_block=_global_title_block_defaults(self.title_block),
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
        t.assembly_layout = self.assembly_layout
        t.main_cfg = self._main_cfg
        t.assembly_cfg = self._assembly_cfg
        t.active_sheet_kind = self.active_sheet_kind
        t.rot_deg = list(self.rot_deg)
        t.custom_dims = self._snapshot_dims()
        t.view_offsets = dict(self.view_offsets)
        t.bom_overrides = dict(self.bom_overrides)
        t.balloon_offsets = dict(self.balloon_offsets)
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
            self.assembly_layout = t.assembly_layout
            self._main_cfg = t.main_cfg
            self._assembly_cfg = t.assembly_cfg
            self.active_sheet_kind = t.active_sheet_kind if t.assembly_layout is not None else "main"
            self.rot_deg = list(t.rot_deg)
            for i, lbl in enumerate(self.lbl_rot_vals):
                lbl.setText(f"{self.rot_deg[i]}°")
            self.custom_dims = [dataclasses.replace(cd) for cd in t.custom_dims]
            self.view_offsets = dict(t.view_offsets)
            self.bom_overrides = dict(t.bom_overrides)
            self.explode_order = list(getattr(t, "explode_order", []) or [])
            self.balloon_offsets = dict(t.balloon_offsets)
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
                self.btn_file_pill.setToolTip(self._lx(f"{self.model.filepath}\nHacé clic para abrir otro archivo"))
                self.lbl_file_badge.setText(self._lx(badge_str))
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
                self.lbl_dims.setText(self._lx(f"Dimensiones: {self.model_dims[0]:.2f} × {self.model_dims[1]:.2f} × {self.model_dims[2]:.2f} mm"))
            else:
                self.lbl_dims.setText(self._lx("Dimensiones: —"))

            self._update_dim_undo_buttons()
            self._refresh_cotas_list()

            cfg = self._read_config()
            mname = self.model.filename if self.model is not None else ""
            show_asm = (self.active_sheet_kind == "assembly" and self.assembly_layout is not None)
            disp_lay = self.assembly_layout if show_asm else self.current_layout
            disp_cfg = (self._assembly_cfg if show_asm else self._main_cfg) or cfg
            self.canvas.set_blueprint(disp_lay, disp_cfg, mname, reset_view=t.need_fit)
            if self.current_layout is not None and not t.need_fit:
                self.canvas.set_viewport(t.zoom, t.pan_x, t.pan_y)
                n_main = len(self.current_layout.tiles)
                n_asm = len(self.assembly_layout.tiles) if self.assembly_layout is not None else 0
                n_tot = n_main + n_asm
                ori_es = "Horizontal" if self.current_layout.orientation_used == "Landscape" else "Vertical"
                if n_asm > 0:
                    self.lbl_sheets_badge.setText(self._lx(f"{n_tot} hojas {cfg.paper_size} (Plano + Ensamble)"))
                else:
                    self.lbl_sheets_badge.setText(self._lx(
                        f"1 hoja {cfg.paper_size} ({ori_es})" if n_main == 1 else f"{n_main} hojas {cfg.paper_size} ({self.current_layout.cols}×{self.current_layout.rows} {ori_es})"
                    ))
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
            title_block=_global_title_block_defaults(self.title_block),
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
                assembly_layout=src.assembly_layout,
                main_cfg=src.main_cfg,
                assembly_cfg=src.assembly_cfg,
                active_sheet_kind=src.active_sheet_kind,
                rot_deg=list(src.rot_deg),
                custom_dims=[dataclasses.replace(cd) for cd in src.custom_dims],
                view_offsets=dict(src.view_offsets),
                bom_overrides=dict(src.bom_overrides),
                balloon_offsets=dict(src.balloon_offsets),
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
        if idx == self._active_tab_idx:
            self._save_active_tab_state()
        if not self._confirm_save_dirty_tab(self._tabs[idx]):
            return
        if len(self._tabs) <= 1:
            t = self._tabs[0]
            t.model = None
            t.parts_enabled = []
            t.projected_views = {}
            t.model_dims = (0.0, 0.0, 0.0)
            t.current_layout = None
            t.assembly_layout = None
            t.main_cfg = None
            t.assembly_cfg = None
            t.active_sheet_kind = "main"
            t.rot_deg = [0, 0, 0]
            t.custom_dims = []
            t.balloon_offsets = {}
            t.dims_undo_stack = []
            t.dims_redo_stack = []
            t.view_cache = {}
            t.cached_dims = {}
            t.custom_title = False
            t.title = "Plano 1"
            t.title_block = _global_title_block_defaults(t.title_block)
            t.project_path = ""
            t.project_dirty = False
            t.need_fit = True
            self.tab_bar.setTabText(0, t.title)
            self._load_tab_state(0)
            self._sync_tab_bar_geometry()
            QTimer.singleShot(0, self._sync_tab_bar_geometry)
            self._set_status("Pestaña reiniciada.")
            self._show_home_view()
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
        return [(k, sec, self._lx(name), w, kw) for k, sec, name, w, kw in items]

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
            "export_dxf": self._on_export_dxf,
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
            m_b, cm_b, a_b, ca_b = compute_layouts_with_assembly(
                tab_b.projected_views, cfg_b, tab_b.model_dims, model_name=tab_b.model.filename
            )
            tab_b.current_layout = m_b
            tab_b.main_cfg = cm_b
            tab_b.assembly_layout = a_b
            tab_b.assembly_cfg = ca_b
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
            self._lx("Medida / Propiedad"), f"A: {title_a}", f"B: {title_b}", self._lx("Diferencia (B − A)")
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
                it = QTableWidgetItem(self._lx(val) if c_i in (0, 3) or "hoja" in val else val)
                if c_i in (1, 2):
                    it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                if c_i == 3 and ("+" in val or "-" in val) and val != "—":
                    it.setForeground(QColor(249, 115, 22))
                self.tbl_compare.setItem(r_i, c_i, it)

    def _lx(self, text: str) -> str:
        """Translate dynamic Spanish strings to the active UI language (all 8 languages)."""
        lang = self.app_settings.get("language", "en")
        if lang == "es":
            return text
        from i18n_ui_full import fix_dynamic_text
        return fix_dynamic_text(text, lang)

    def _set_status(self, msg: str):
        self.lbl_status.setText(self._lx(msg))

    def _animate_drawer(
        self,
        panel: QWidget,
        show: bool,
        min_w: int,
        max_w: int,
        target_w: int,
        anim_attr: str,
        on_done=None,
    ):
        """Smoothly slide a side drawer open/closed with OutCubic easing (instant in offscreen tests)."""
        prev = getattr(self, anim_attr, None)
        if prev is not None:
            try:
                prev.stop()
            except Exception:
                pass
        if os.environ.get("QT_QPA_PLATFORM") == "offscreen" or not self.isVisible():
            panel.setMinimumWidth(min_w if show else 0)
            panel.setMaximumWidth(max_w if show else 0)
            panel.setVisible(show)
            if on_done:
                on_done()
            return
        if show:
            start_w = panel.width() if panel.isVisible() else 0
            panel.setMinimumWidth(0)
            panel.setMaximumWidth(max(0, start_w))
            panel.setVisible(True)
            end_w = target_w
        else:
            start_w = max(0, panel.width())
            panel.setMinimumWidth(0)
            panel.setMaximumWidth(start_w)
            end_w = 0

        anim = QPropertyAnimation(panel, b"maximumWidth", self)
        anim.setDuration(200)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.setStartValue(start_w)
        anim.setEndValue(end_w)

        def _finish():
            if show:
                panel.setMinimumWidth(min_w)
                panel.setMaximumWidth(max_w)
            else:
                panel.setVisible(False)
                panel.setMinimumWidth(min_w)
                panel.setMaximumWidth(max_w)
            if on_done:
                on_done()

        anim.finished.connect(_finish)
        setattr(self, anim_attr, anim)
        anim.start()

    def _toggle_sidebar(self):
        self.sidebar_visible = not self.sidebar_visible
        self._apply_sidebar_visibility(animate=True)
        self._save_all_prefs()

    def _apply_sidebar_visibility(self, animate: bool = False):
        self.btn_edge_expand.setVisible(False)
        if hasattr(self, "btn_props_pill"):
            self.btn_props_pill.blockSignals(True)
            self.btn_props_pill.setChecked(self.sidebar_visible)
            self.btn_props_pill.blockSignals(False)
        if animate:
            self._animate_drawer(
                self.sidebar_panel,
                self.sidebar_visible,
                min_w=276,
                max_w=356,
                target_w=292,
                anim_attr="_anim_left_drawer",
            )
        else:
            self.sidebar_panel.setMinimumWidth(276)
            self.sidebar_panel.setMaximumWidth(356)
            self.sidebar_panel.setVisible(self.sidebar_visible)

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
        if hasattr(self, "home_view"):
            self.home_view.apply_theme(not self.ui_light_mode)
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
        if hasattr(self, "btn_angle"):
            self.btn_angle.setText(_tr(lang, "angle_dim"))
        if hasattr(self, "btn_note"):
            self.btn_note.setText(_tr(lang, "leader_note"))
        if hasattr(self, "btn_move_views"):
            self.btn_move_views.setText(_tr(lang, "move_views"))
        self.btn_cotas_panel.setText(f"{_tr(lang, 'cotas')} ({len(self.custom_dims)})")
        self.btn_compare.setText(_tr(lang, "compare"))
        self.btn_prev_page.setText(_tr(lang, "prev"))
        self.btn_next_page.setText(_tr(lang, "next"))
        if hasattr(self, "home_view"):
            self.home_view.set_language(lang)
        if hasattr(self, "btn_sheet_main"):
            self.btn_sheet_main.setText(_tr(lang, "sheet_main"))
        if hasattr(self, "btn_sheet_asm"):
            self.btn_sheet_asm.setText(_tr(lang, "sheet_asm"))
        self.btn_dup_tab.setText("⧉")
        self.btn_dup_tab.setToolTip(_tr(lang, "duplicate"))
        self.lbl_cotas_hdr.setText(_tr(lang, "cotas_hdr"))
        self.lbl_compare_title.setText(_tr(lang, "compare_hdr"))
        self.btn_fit_both.setText(_tr(lang, "fit_both"))
        self.chk_sync_view.setText(_tr(lang, "sync_view"))

        # Sidebar checkboxes, view toggles & buttons (8 languages via i18n.py)
        for vk, cb in getattr(self, "chk_views", {}).items():
            cb.setText(_tr(lang, f"view_{vk}"))
        for attr in (
            "chk_section",
            "chk_autotile",
            "chk_hidden",
            "chk_grid",
            "chk_dims",
            "chk_centerlines",
            "chk_cal",
            "chk_shaded",
            "chk_exploded",
            "chk_exp_separate",
            "chk_balloons",
            "chk_bom",
        ):
            w = getattr(self, attr, None)
            if w is not None:
                w.setText(_tr(lang, attr))
        btn_i18n = {
            "btn_parts_all": "btn_parts_all",
            "btn_parts_none": "btn_parts_none",
            "btn_assembly_sheet": "btn_only_asm",
            "btn_edit_bom": "btn_edit_bom",
            "btn_cal_help": "btn_cal_printer",
            "btn_edit_tb": "btn_edit_tb",
            "btn_rot_reset": "btn_rot_reset",
        }
        for attr, tkey in btn_i18n.items():
            w = getattr(self, attr, None)
            if w is not None:
                w.setText(_tr(lang, tkey))
        self.setWindowTitle(_tr(lang, "win_title"))
        # Translate all sidebar form QLabels cleanly across all 8 languages
        from i18n import SIDEBAR_LABELS, tr_sidebar_label
        if hasattr(self, "sidebar_scroll"):
            for lbl in self.sidebar_scroll.findChildren(QLabel):
                k = lbl.property("_i18n_key")
                if k is None:
                    txt = lbl.text()
                    if txt in SIDEBAR_LABELS:
                        lbl.setProperty("_i18n_key", txt)
                        k = txt
                if k:
                    lbl.setText(tr_sidebar_label(str(k), lang))
        if hasattr(self, "_update_page_controls"):
            try:
                self._update_page_controls()
            except Exception:
                pass
        import i18n_pt_extra
        i18n_pt_extra.ACTIVE = (lang == "pt")
        i18n_pt_extra.ACTIVE_LANG = lang
        from i18n_ui_full import translate_widget_tree
        translate_widget_tree(self, lang)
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

        # 5) Live chrome & blueprint language
        if force or "language" in changed:
            self._apply_language()
            if "language" in changed and self.model is not None:
                self._rebuild_layout_only(reset_view=False)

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
            "bom_overrides": {k: [v[0], v[1]] for k, v in tab.bom_overrides.items()},
            "balloon_offsets": {str(k): [float(v[0]), float(v[1])] for k, v in tab.balloon_offsets.items()},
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

    def _show_home_view(self):
        if hasattr(self, "home_view") and hasattr(self, "main_stack"):
            has_model = self.model is not None or any(t.model is not None for t in getattr(self, "_tabs", ()))
            self.home_view.set_has_open_tabs(has_model)
            self.home_view.set_recent_files(self.app_cfg.get("recent_files", []))
            self.main_stack.setCurrentWidget(self.home_view)
            self.statusBar().setVisible(False)

    def _show_editor_view(self):
        if hasattr(self, "main_stack") and self.main_stack.count() > 1:
            self.main_stack.setCurrentIndex(1)
            self.statusBar().setVisible(True)

    def _on_home_open_file(self, filepath: str):
        if not filepath or not os.path.isfile(filepath):
            QMessageBox.warning(self, "Archivo no encontrado", f"No se encontró el archivo:\n{filepath}")
            self._on_remove_recent_file(filepath)
            return
        self.open_file(filepath)

    def _on_home_tutorial(self, topic_idx: int):
        if topic_idx in (0, 1, 2, 4):
            step_map = {0: 0, 1: 1, 2: 1, 4: 2}
            dlg = QuickStartDialog(self, show_dont_show=False)
            if hasattr(dlg, "_go_step"):
                dlg._go_step(step_map[topic_idx])
            dlg.exec()
        else:
            AboutDialog(self).exec()

    def _record_recent_file(self, filepath: str):
        if not filepath:
            return
        norm = os.path.normpath(os.path.abspath(filepath))
        recents = [r for r in self.app_cfg.get("recent_files", []) if isinstance(r, dict) and r.get("path")]
        existing_thumb = ""
        filtered = []
        for r in recents:
            if os.path.normcase(os.path.normpath(r["path"])) == os.path.normcase(norm):
                existing_thumb = r.get("thumb", "")
            else:
                filtered.append(r)
        filtered.insert(0, {"path": norm, "thumb": existing_thumb})
        self.app_cfg["recent_files"] = filtered[:12]
        if hasattr(self, "home_view"):
            self.home_view.set_recent_files(self.app_cfg["recent_files"])
        try:
            save_app_config(self.app_cfg)
        except Exception:
            pass

    def _on_remove_recent_file(self, filepath: str):
        norm = os.path.normcase(os.path.normpath(filepath))
        recents = [
            r for r in self.app_cfg.get("recent_files", [])
            if isinstance(r, dict) and os.path.normcase(os.path.normpath(r.get("path", ""))) != norm
        ]
        self.app_cfg["recent_files"] = recents
        if hasattr(self, "home_view"):
            self.home_view.set_recent_files(recents)
        try:
            save_app_config(self.app_cfg)
        except Exception:
            pass

    def _on_clear_recent_files(self):
        self.app_cfg["recent_files"] = []
        if hasattr(self, "home_view"):
            self.home_view.set_recent_files([])
        try:
            save_app_config(self.app_cfg)
        except Exception:
            pass

    def _capture_recent_thumbnail(self, layout_data: BlueprintLayout, cfg: BlueprintConfig):
        if self.model is None or not layout_data.tiles:
            return
        cur_tab = self._active_tab()
        proj_p = (cur_tab.project_path if cur_tab and cur_tab.project_path else "") or getattr(self, "_active_project_path", "")
        src_path = proj_p or getattr(self.model, "filepath", "")
        if not src_path:
            return
        import hashlib
        from PySide6.QtCore import QPointF
        from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPolygonF

        key = "v2_" + hashlib.md5(os.path.normcase(os.path.abspath(src_path)).encode("utf-8", errors="ignore")).hexdigest()[:12]
        if getattr(self, "_last_thumb_key", "") == key:
            return
        self._last_thumb_key = key
        try:
            os.makedirs(THUMB_DIR, exist_ok=True)
            out_png = os.path.join(THUMB_DIR, f"{key}.png")

            # Render crisp 3D isometric preview (full polylines for CAD/STEP + segments for Mesh)
            v = (
                self.projected_views.get("iso")
                or self.projected_views.get("exploded")
                or self.projected_views.get("cavalier")
                or next(iter(self.projected_views.values()), None)
            )
            W, H = 360, 220
            img = QImage(W, H, QImage.Format_ARGB32)
            img.fill(Qt.transparent)
            painter = QPainter(img)
            try:
                painter.setRenderHint(QPainter.Antialiasing, True)
                if v is not None and v.width > 1e-4 and v.height > 1e-4:
                    pad = 18.0
                    sc = min((W - 2 * pad) / v.width, (H - 2 * pad) / v.height)
                    ox = (W - v.width * sc) * 0.5
                    oy = (H - v.height * sc) * 0.5
                    st = getattr(v, "shaded_tris", None)
                    if isinstance(st, tuple) and len(st) >= 2:
                        pts, cols = st[0], st[1]
                        painter.setPen(Qt.NoPen)
                        for i in range(len(pts)):
                            t = pts[i]
                            c = cols[i]
                            poly = QPolygonF([
                                QPointF(ox + (float(t[k][0]) - v.xmin) * sc, oy + (v.ymax - float(t[k][1])) * sc)
                                for k in range(3)
                            ])
                            painter.setBrush(QColor(int(c[0]), int(c[1]), int(c[2]), 235))
                            painter.drawPolygon(poly)
                    edge_col = QColor(186, 214, 255) if not self.ui_light_mode else QColor(24, 42, 72)
                    painter.setPen(QPen(edge_col, 1.35))
                    painter.setBrush(Qt.NoBrush)
                    vp = QPainterPath()
                    for seg in v.visible_lines:
                        if len(seg) < 2:
                            continue
                        vp.moveTo(ox + (float(seg[0][0]) - v.xmin) * sc, oy + (v.ymax - float(seg[0][1])) * sc)
                        for pt in seg[1:]:
                            vp.lineTo(ox + (float(pt[0]) - v.xmin) * sc, oy + (v.ymax - float(pt[1])) * sc)
                    painter.drawPath(vp)
                else:
                    tile = layout_data.tiles[0]
                    sc = min(W / max(layout_data.paper_w, 1.0), H / max(layout_data.paper_h, 1.0))
                    painter.scale(sc, sc)
                    render_sheet(painter, layout_data, tile, cfg, self.model.filename)
            finally:
                painter.end()
            img.save(out_png)
            norm = os.path.normcase(os.path.normpath(os.path.abspath(src_path)))
            for r in self.app_cfg.get("recent_files", []):
                if isinstance(r, dict) and os.path.normcase(os.path.normpath(r.get("path", ""))) == norm:
                    r["thumb"] = out_png
                    break
            save_app_config(self.app_cfg)
            if hasattr(self, "home_view"):
                self.home_view.set_recent_files(self.app_cfg.get("recent_files", []))
        except Exception:
            pass

    def _on_open_quick_explode_popover(self):
        """CAD Exchanger-style floating Quick Explode popover right below the canvas toolbar."""
        pop = QFrame(self, Qt.Popup | Qt.FramelessWindowHint)
        pop.setObjectName("quickExplodePopover")
        bg = "#ffffff" if self.ui_light_mode else "#1a2230"
        bd = "#cbd5e1" if self.ui_light_mode else "#334155"
        fg = "#0f172a" if self.ui_light_mode else "#e8eef8"
        pop.setStyleSheet(
            f"QFrame#quickExplodePopover {{ background: {bg}; border: 1px solid {bd}; border-radius: 9px; }}"
            f"QFrame#quickExplodePopover QLabel, QFrame#quickExplodePopover QCheckBox {{ color: {fg}; }}"
        )
        lay = QVBoxLayout(pop)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(10)

        lbl = QLabel("Vista Explotada")
        lbl.setStyleSheet("font-weight: 700; font-size: 13px;")
        lay.addWidget(lbl)

        chk = QCheckBox("Activar Vista Explotada")
        chk.setChecked(self.chk_exploded.isChecked())
        chk.toggled.connect(self.chk_exploded.setChecked)
        lay.addWidget(chk)

        row = QHBoxLayout()
        sld = QSlider(Qt.Horizontal)
        sld.setRange(0, 200)
        sld.setValue(int(self.sld_exp_pct.value()))
        sld.setMinimumWidth(165)
        lbl_v = QLabel(f"{sld.value()} %")
        lbl_v.setFixedWidth(44)
        lbl_v.setAlignment(Qt.AlignRight | Qt.AlignVCenter)

        def _on_sld(val: int):
            lbl_v.setText(f"{val} %")
            if not chk.isChecked() and val > 0:
                chk.setChecked(True)
            self.sld_exp_pct.setValue(val)

        sld.valueChanged.connect(_on_sld)
        row.addWidget(sld, 1)
        row.addWidget(lbl_v)
        lay.addLayout(row)

        btn_rst = QPushButton("Restaurar (100%)")
        btn_rst.setObjectName("flatBtn")
        def _do_rst():
            sld.setValue(100)
            self.sld_exp_pct.setValue(100)
        btn_rst.clicked.connect(_do_rst)
        lay.addWidget(btn_rst)

        pop.adjustSize()
        pos = self.btn_quick_explode.mapToGlobal(self.btn_quick_explode.rect().bottomLeft())
        pop.move(pos.x(), pos.y() + 4)
        pop.show()

    def _on_about(self):
        AboutDialog(self).exec()

    def _maybe_show_welcome_tutorial(self):
        if not self.app_settings.get("show_welcome_tutorial", True):
            return
        dlg = QuickStartDialog(self, show_dont_show=True)
        dlg.exec()
        if dlg.should_hide_permanently():
            self.app_settings["show_welcome_tutorial"] = False
            self._save_all_prefs()

    def _maybe_check_updates_on_startup(self):
        if not self.app_settings.get("check_updates_on_startup", True):
            return
        if self._update_check_worker is not None:
            return
        w = UpdateCheckWorker(APP_VERSION, parent=self)
        w.result_ready.connect(self._on_startup_update_result)
        w.failed.connect(lambda err: log_event("INFO", f"Startup update check skipped/failed: {err}"))

        def _cleanup():
            self._update_check_worker = None
            w.deleteLater()

        w.finished.connect(_cleanup)
        self._update_check_worker = w
        w.start()

    def _on_startup_update_result(self, info: UpdateInfo):
        if not info.has_update:
            return
        skipped = str(self.app_settings.get("skipped_update_version", "") or "").strip()
        if skipped and skipped == str(info.latest_version).strip():
            return
        if self.isVisible():
            UpdateDialog(info, main_win=self, is_startup=True, parent=self).exec()

    def skip_update_version(self, version_str: str):
        self.app_settings["skipped_update_version"] = str(version_str or "").strip()
        self._save_all_prefs()

    def _prepare_for_update_exit(self) -> bool:
        try:
            self._save_active_tab_state()
        except Exception:
            pass
        if self.app_settings.get("autosave_enabled", True):
            try:
                self._on_autosave_tick()
            except Exception:
                pass
        try:
            self._save_all_prefs()
        except Exception:
            pass
        self._updating_now = True
        return True

    def _on_calibrate_printer(self):
        dlg = PrinterCalDialog(self.spn_cal_x.value(), self.spn_cal_y.value(), self)
        if dlg.exec() == QDialog.Accepted:
            fx, fy = dlg.get_factors()
            self.spn_cal_x.setValue(fx)
            self.spn_cal_y.setValue(fy)
            self._save_all_prefs()
            self._set_status(f"Calibración de impresora guardada: X={fx:.2f}%, Y={fy:.2f}%.")

    def _on_toggle_cotas_panel(self, checked: bool):
        self._animate_drawer(
            self.cotas_panel,
            checked,
            min_w=220,
            max_w=280,
            target_w=248,
            anim_attr="_anim_right_drawer",
        )
        QTimer.singleShot(30, self.canvas.fit_view)

    def _current_dim_unit(self) -> str:
        return ["mm", "cm", "m", "in"][self.cmb_dim_unit.currentIndex()]

    def _on_dim_unit_changed(self):
        self._refresh_cotas_list()
        self._rebuild_layout_only(reset_view=False)

    def _dim_default_text(self, cd: CustomDimension) -> str:
        k = getattr(cd, "kind", "linear")
        if k == "angle":
            return f"∠ {cd.dist_mm:.1f}°"
        if k == "note":
            return cd.label.strip() or "Nota"
        if k == "roughness":
            return cd.label.strip() or "Ra 1.6"
        if k == "detail":
            tag = (cd.label.strip() or "A").upper()
            zk = float(getattr(cd, "detail_scale", 2.0) or 2.0)
            return f"DETALLE {tag} ({zk:g}:1)"
        if k == "pcd":
            u = getattr(cd, "unit", "") or self._current_dim_unit()
            prec = int(self.app_settings.get("dim_decimals", 2))
            base = format_dim_value(cd.dist_mm, u, "PCD Ø ", decimals=prec)
            nh = int(round(float(getattr(cd, "x3", 0.0))))
            return f"{base} ({nh}×)" if nh >= 2 else base
        u = getattr(cd, "unit", "") or self._current_dim_unit()
        pref = "Ø " if k == "diameter" else ("R " if k == "radius" else "")
        prec = int(self.app_settings.get("dim_decimals", 2))
        base_v = format_dim_value(cd.dist_mm, u, pref, decimals=prec)
        tol = (getattr(cd, "tolerance", "") or "").strip()
        return f"{base_v} {tol}" if tol else base_v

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
            bom_overrides=dict(e.bom_overrides),
            balloon_offsets={int(k): (float(v[0]), float(v[1])) for k, v in e.balloon_offsets.items()},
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
            title_block=_global_title_block_defaults(self.title_block),
            custom_dims=self._snapshot_dims(),
            view_offsets={k: (float(v[0]), float(v[1])) for k, v in self.view_offsets.items()},
            bom_overrides=dict(self.bom_overrides),
            balloon_offsets={int(k): (float(v[0]), float(v[1])) for k, v in self.balloon_offsets.items()},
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
            and a.bom_overrides == b.bom_overrides
            and _values_equal(a.balloon_offsets, b.balloon_offsets)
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
                if dk in ("gap", "overlap", "cal_x", "cal_y", "grid_step", "vis_w", "hid_w", "dim_w", "dim_txt", "crease", "sec_pos", "exploded_pct"):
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
            or prev.prefs.get("show_shaded") != target.prefs.get("show_shaded")
            or prev.prefs.get("exploded_active") != target.prefs.get("exploded_active")
            or prev.prefs.get("exploded_pct") != target.prefs.get("exploded_pct")
            or prev.prefs.get("exploded_mode") != target.prefs.get("exploded_mode")
            or prev.prefs.get("exploded_view") != target.prefs.get("exploded_view")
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
            self.bom_overrides = dict(target.bom_overrides)
            self.balloon_offsets = {int(k): (float(v[0]), float(v[1])) for k, v in target.balloon_offsets.items()}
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

    def _on_edit_selected_cota_tolerance(self):
        row = self.list_cotas.currentRow()
        if not (0 <= row < len(self.custom_dims)):
            return
        cd = self.custom_dims[row]
        if getattr(cd, "kind", "linear") == "detail":
            scales = ["1.5", "2", "3", "4", "5"]
            cur = f"{float(getattr(cd, 'detail_scale', 2.0) or 2.0):g}"
            idx = scales.index(cur) if cur in scales else 1
            val, ok = QInputDialog.getItem(
                self, "Escala de Vista de Detalle", "Factor de ampliación (ej. 2 → 2:1):", scales, idx, True
            )
            if not ok:
                return
            try:
                zk = max(1.25, min(6.0, float(val.replace(":1", "").strip())))
            except Exception:
                return
            self._push_dims_undo()
            cd.detail_scale = zk
            self._refresh_cotas_list()
            self._rebuild_layout_only(reset_view=False, undo_label="Escala de detalle", undo_coalesce="")
            return
        presets = ["", "±0.10", "±0.05", "±0.20", "+0.05/-0.02", "+0.02/-0.00", "H7", "g6", "H7/g6"]
        cur_tol = getattr(cd, "tolerance", "") or ""
        if cur_tol and cur_tol not in presets:
            presets.insert(1, cur_tol)
        idx = presets.index(cur_tol) if cur_tol in presets else 0
        txt, ok = QInputDialog.getItem(
            self,
            "Tolerancia dimensional (IRAM 4513 / ISO 286)",
            "Elegí o escribí la tolerancia (vacío para quitar; usá «+0.05/-0.02» para apilar):",
            presets,
            idx,
            True,
        )
        if not ok:
            return
        self._push_dims_undo()
        cd.tolerance = txt.strip()
        self._refresh_cotas_list()
        self._rebuild_layout_only(reset_view=False, undo_label="Tolerancia de cota", undo_coalesce="")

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

    def _uncheck_other_canvas_tools(self, keep: QPushButton):
        for btn in (self.btn_measure, self.btn_radial, self.btn_angle, self.btn_pcd, self.btn_note, self.btn_roughness, self.btn_detail, self.btn_move_views):
            if btn is not keep and btn.isChecked():
                btn.blockSignals(True)
                btn.setChecked(False)
                btn.blockSignals(False)

    def _on_measure_toggled(self, checked: bool):
        if checked:
            self._uncheck_other_canvas_tools(self.btn_measure)
        self.canvas.set_measure_mode(checked)
        if checked:
            self._set_status("Acotar: Clic 1 (P1) → Clic 2 (P2) → Clic 3 (ubicar cota). Ctrl=imán, Shift=0°/90°, Esc=cancelar, Ctrl+Z=deshacer.")
        else:
            self._set_status("Regla lineal desactivada.")

    def _on_radial_toggled(self, checked: bool):
        if checked:
            self._uncheck_other_canvas_tools(self.btn_radial)
        self.canvas.set_radial_mode(checked)
        if checked:
            self._set_status("Acotar Ø / R (IRAM 4513): Clic 1 sobre círculo o arco → Clic 2 para ubicar (Clic der. Ø↔R, Esc=cancelar, Ctrl+Z=deshacer).")
        else:
            self._set_status("Herramienta Ø / R desactivada.")

    def _on_angle_toggled(self, checked: bool):
        if checked:
            self._uncheck_other_canvas_tools(self.btn_angle)
        self.canvas.set_angle_mode(checked)
        if checked:
            self._set_status("Acotar Ángulo (∠): Clic 1 (Vértice) → Clic 2 (Lado 1) → Clic 3 (Lado 2) → Clic 4 afuera para ubicar el arco. Ctrl=imán, Shift=0°/90°, Esc=cancelar.")
        else:
            self._set_status("Herramienta de ángulo desactivada.")

    def _on_pcd_toggled(self, checked: bool):
        if checked:
            self._uncheck_other_canvas_tools(self.btn_pcd)
        self.canvas.set_pcd_mode(checked)
        if checked:
            self._set_status("PCD / Círculo de centros: Clic 1 (Centro) → Clic 2 (Centro de un agujero) → Clic 3 (ubicar cota). Ctrl=imán, Esc=cancelar.")
        else:
            self._set_status("Herramienta PCD desactivada.")

    def _on_note_toggled(self, checked: bool):
        if checked:
            self._uncheck_other_canvas_tools(self.btn_note)
        self.canvas.set_note_mode(checked)
        if checked:
            self._set_status("Nota con flecha: Clic 1 (punta sobre pieza) → Clic 2 (ubicación del texto). Ctrl=imán, Shift=0°/90°, Esc=cancelar.")
        else:
            self._set_status("Herramienta de nota desactivada.")

    def _on_roughness_toggled(self, checked: bool):
        if checked:
            self._uncheck_other_canvas_tools(self.btn_roughness)
        self.canvas.set_roughness_mode(checked)
        if checked:
            self._set_status("Rugosidad (ISO 1302): Clic 1 (superficie) → Clic 2 (ubicar símbolo Ra). Ctrl=imán, Esc=cancelar.")
        else:
            self._set_status("Herramienta de rugosidad desactivada.")

    def _on_detail_toggled(self, checked: bool):
        if checked:
            self._uncheck_other_canvas_tools(self.btn_detail)
        self.canvas.set_detail_mode(checked)
        if checked:
            self._set_status("Vista de Detalle (2:1): Clic 1 (centro de zona) → Clic 2 (radio) → Clic 3 (ubicar círculo ampliado). Esc=cancelar.")
        else:
            self._set_status("Herramienta Vista de Detalle desactivada.")

    def _on_move_views_toggled(self, checked: bool):
        if checked:
            self._uncheck_other_canvas_tools(self.btn_move_views)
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

    def _sync_balloon_offsets_to_configs(self):
        bo_copy = dict(self.balloon_offsets)
        if self.canvas.config is not None:
            self.canvas.config.balloon_offsets = dict(bo_copy)
        if self._assembly_cfg is not None:
            self._assembly_cfg.balloon_offsets = dict(bo_copy)
        if self._main_cfg is not None:
            self._main_cfg.balloon_offsets = ({} if (self.assembly_layout is not None) else dict(bo_copy))
        self.canvas._tile_pixmaps.clear()
        self.canvas.update()

    def _on_balloon_offset_committed(self, item_no: int, dx: float, dy: float):
        item_k = int(item_no)
        self.balloon_offsets[item_k] = (round(float(dx), 2), round(float(dy), 2))
        self._sync_balloon_offsets_to_configs()
        self._mark_active_tab_dirty()
        self._save_active_tab_state()
        self._refresh_compare_view()
        self._record_undo_checkpoint(f"Mover globo Nº {item_k}")
        self._set_status(f"Globo Nº {item_k} reposicionado. Doble clic o clic medio para restaurar.")

    def _on_balloon_offset_reset(self, item_no: int):
        if not self.balloon_offsets:
            return
        if int(item_no) < 0:
            self.balloon_offsets.clear()
            msg = "Todos los globos restaurados a posición automática."
            lbl = "Restaurar globos"
        else:
            item_k = int(item_no)
            if self.balloon_offsets.pop(item_k, None) is None:
                return
            msg = f"Globo Nº {item_k} restaurado a posición automática."
            lbl = f"Restaurar globo Nº {item_k}"
        self._sync_balloon_offsets_to_configs()
        self._mark_active_tab_dirty()
        self._save_active_tab_state()
        self._refresh_compare_view()
        self._record_undo_checkpoint(lbl)
        self._set_status(msg)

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
        if getattr(cd, "kind", "linear") == "note" and not cd.label.strip():
            txt, ok = QInputDialog.getText(
                self,
                "Nota con flecha",
                "Texto de la nota técnica:",
                text="M3×0.5",
            )
            if not ok or not txt.strip():
                return
            cd.label = txt.strip()
        elif getattr(cd, "kind", "linear") == "roughness" and not cd.label.strip():
            presets = ["Ra 1.6", "Ra 3.2", "Ra 0.8", "Ra 6.3", "Ra 0.4", "Ra 12.5"]
            txt, ok = QInputDialog.getItem(
                self,
                "Rugosidad superficial (ISO 1302)",
                "Valor de rugosidad (Ra):",
                presets,
                0,
                True,
            )
            if not ok or not txt.strip():
                return
            cd.label = txt.strip()
        elif getattr(cd, "kind", "linear") == "detail" and not cd.label.strip():
            used = {d.label.strip().upper() for d in self.custom_dims if getattr(d, "kind", "") == "detail"}
            letter = next((chr(c) for c in range(ord("A"), ord("Z") + 1) if chr(c) not in used), "A")
            cd.label = letter
        self._push_dims_undo()
        self.custom_dims.append(cd)
        self._refresh_cotas_list()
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
        active_lay = self.assembly_layout if (self.active_sheet_kind == "assembly" and self.assembly_layout is not None) else self.current_layout
        if active_lay:
            s = active_lay.effective_scale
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
                if url.toLocalFile().lower().endswith(SUPPORTED_EXTS + (".sldprt", ".sldasm")):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(SUPPORTED_EXTS + (".sldprt", ".sldasm")):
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
        self.canvas.set_loading(False)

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
        elif self.btn_angle.isChecked():
            self.btn_angle.setChecked(False)
        elif hasattr(self, "btn_pcd") and self.btn_pcd.isChecked():
            self.btn_pcd.setChecked(False)
            self._set_status("Herramienta de ángulo desactivada (Esc).")
        elif self.btn_note.isChecked():
            self.btn_note.setChecked(False)
            self._set_status("Herramienta de nota desactivada (Esc).")
        elif self.btn_move_views.isChecked():
            self.btn_move_views.setChecked(False)
            self._set_status("Herramienta Mover vistas desactivada (Esc).")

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

    def _prepare_target_tab_for_open(self, filepath: str) -> bool:
        """When a model is already open in the active tab, ask: New Tab / Replace (+Save guard) / Cancel."""
        if self.model is None or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
            return True
        cur_tab = self._active_tab()
        cur_name = os.path.basename(cur_tab.title) if cur_tab else "plano actual"
        new_name = os.path.basename(filepath)
        box = QMessageBox(self)
        box.setWindowTitle("Abrir archivo")
        box.setIcon(QMessageBox.Question)
        box.setText(f"Ya tenés abierto «{cur_name}» en la pestaña actual.")
        box.setInformativeText(f"¿Cómo querés abrir «{new_name}»?")
        btn_new = box.addButton("Abrir en nueva pestaña", QMessageBox.AcceptRole)
        btn_rep = box.addButton("Reemplazar pestaña actual", QMessageBox.DestructiveRole)
        btn_cancel = box.addButton("Cancelar", QMessageBox.RejectRole)
        box.setDefaultButton(btn_new)
        box.exec()
        clicked = box.clickedButton()
        if clicked == btn_cancel or clicked is None:
            return False
        if clicked == btn_new:
            self._on_new_tab()
            return True
        # Replacing current tab: guard unsaved changes first!
        if cur_tab is not None and not self._confirm_save_dirty_tab(cur_tab):
            return False
        return True

    def open_file(self, filepath: str, project_payload: Optional[Tuple[str, Dict[str, Any]]] = None):
        if filepath.lower().endswith((".sldprt", ".sldasm")):
            msg = (
                "Los archivos nativos de SolidWorks (.SLDPRT / .SLDASM) usan un formato propietario cerrado.\n\n"
                "Exportá tu pieza o ensamble desde SolidWorks como .STEP (AP214 o AP242) para abrirlo en Cota3D "
                "con geometría exacta, nombres de piezas, colores y vista explotada."
            )
            self._set_status("SolidWorks nativo (.SLDPRT/.SLDASM): exportá como .STEP AP214/AP242.")
            QMessageBox.information(self, "Formato nativo de SolidWorks", msg)
            return
        if project_payload is None and filepath.lower().endswith(PROJECT_EXT):
            self._show_editor_view()
            self._record_recent_file(filepath)
            self.open_project_file(filepath)
            return
        if project_payload is None and not self._prepare_target_tab_for_open(filepath):
            return
        self._show_editor_view()
        if project_payload is None:
            self._record_recent_file(filepath)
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
        self.canvas.set_loading(True, f"Cargando {os.path.basename(filepath)}...", -1)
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
            raw_bo = payload.get("bom_overrides", {})
            self.bom_overrides = {
                str(k): (str(v[0]), str(v[1]))
                for k, v in raw_bo.items()
                if isinstance(v, (list, tuple)) and len(v) >= 2
            } if isinstance(raw_bo, dict) else {}
            raw_bl = payload.get("balloon_offsets", {})
            parsed_bl: Dict[int, Tuple[float, float]] = {}
            if isinstance(raw_bl, dict):
                for k, v in raw_bl.items():
                    if isinstance(v, (list, tuple)) and len(v) >= 2:
                        try:
                            parsed_bl[int(k)] = (float(v[0]), float(v[1]))
                        except (TypeError, ValueError):
                            pass
            self.balloon_offsets = parsed_bl
            if cur_tab is not None:
                cur_tab.parts_enabled = [p.enabled for p in model.parts]
                cur_tab.bom_overrides = dict(self.bom_overrides)
                cur_tab.balloon_offsets = dict(self.balloon_offsets)
                cur_tab.project_path = proj_path
                cur_tab.project_dirty = False
                cur_tab.title = str(payload.get("tab_title") or os.path.splitext(os.path.basename(proj_path))[0])
                cur_tab.custom_title = True
                self._update_tab_title_display(self._active_tab_idx)
        else:
            self.bom_overrides = {}
            self.balloon_offsets = {}
            if cur_tab is not None:
                cur_tab.bom_overrides = {}
                cur_tab.balloon_offsets = {}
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
        self.btn_file_pill.setToolTip(self._lx(f"{model.filepath}\nHacé clic para abrir otro archivo"))
        self.lbl_file_badge.setText(self._lx(badge_str))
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

    def _current_bom_entries(
        self,
        model: Optional[LoadedModel] = None,
        overrides: Optional[Dict[str, Tuple[str, str]]] = None,
    ) -> List[BomEntry]:
        m = model if model is not None else self.model
        if m is None:
            return []
        ov = overrides if overrides is not None else self.bom_overrides
        base = m.build_bom(only_enabled=True)
        if not ov:
            return base
        out: List[BomEntry] = []
        for e in base:
            key = (e.name or "").strip().lower()
            if key in ov:
                n_name, n_mat = ov[key]
                out.append(
                    BomEntry(
                        item_no=e.item_no,
                        name=n_name or e.name,
                        material=n_mat,
                        quantity=e.quantity,
                        part_indices=list(e.part_indices),
                        color_rgb=e.color_rgb,
                    )
                )
            else:
                out.append(e)
        return out

    def _on_preset_assembly_sheet(self):
        for cb in self.chk_views.values():
            cb.blockSignals(True)
            cb.setChecked(False)
            cb.blockSignals(False)
        for w, val in (
            (self.chk_exploded, True),
            (self.chk_exp_separate, False),
            (self.chk_balloons, True),
            (self.chk_bom, True),
        ):
            w.blockSignals(True)
            w.setChecked(val)
            w.blockSignals(False)
        self.cmb_scale.blockSignals(True)
        self.cmb_scale.setCurrentIndex(6)  # Ajustar a 1 hoja
        self.cmb_scale.blockSignals(False)
        self.view_offsets.clear()
        self.active_sheet_kind = "main"
        self._refresh_param_indicators()
        self._record_undo_checkpoint("Solo Lámina de Ensamble")
        self._save_all_prefs()
        if self.model is not None:
            self._start_projection()
            self._set_status("Lámina de Ensamble activada (Vista Explotada + Globos + Tabla BOM).")
        else:
            self._save_active_tab_state()

    def _on_exp_separate_changed(self, _state: int = 0):
        if self.chk_exp_separate.isChecked() and not self.chk_exploded.isChecked():
            self.chk_exploded.blockSignals(True)
            self.chk_exploded.setChecked(True)
            self.chk_exploded.blockSignals(False)
            self._on_projection_param_changed()
            return
        self._save_all_prefs()
        self._rebuild_layout_only(reset_view=True, undo_label="Vista de ensamble en hoja aparte")

    def _on_edit_bom(self):
        if self.model is None:
            QMessageBox.information(self, "Tabla BOM", "Cargá un modelo o ensamble 3D primero para editar su Lista de Materiales.")
            return
        orig = self.model.build_bom(only_enabled=True)
        cur = self._current_bom_entries()
        if not cur:
            QMessageBox.information(self, "Tabla BOM", "No hay piezas activas en el modelo.")
            return
        dlg = BomEditorDialog(cur, orig_entries=orig, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.bom_overrides = dlg.get_overrides()
            self._save_active_tab_state()
            self._rebuild_layout_only(reset_view=False, undo_label="Editar Tabla BOM")

    def _on_edit_explosion_order(self):
        if self.model is None or len(self.model.parts) < 2:
            QMessageBox.information(
                self,
                "Orden de Explosión",
                "Cargá un ensamble 3D con 2 o más piezas para definir el orden de explosión.",
            )
            return
        from dialogs import ExplosionOrderDialog
        enabled_parts = [(i, (p.definition_name or p.name or f"Pieza {i + 1}").strip()) for i, p in enumerate(self.model.parts) if p.enabled]
        if len(enabled_parts) < 2:
            QMessageBox.information(self, "Orden de Explosión", "Activá al menos 2 piezas en el modelo.")
            return
        dlg = ExplosionOrderDialog(enabled_parts, current_order=self.explode_order, parent=self)
        if dlg.exec() == QDialog.Accepted:
            self.explode_order = dlg.get_order()
            if self._active_tab_idx >= 0 and self._active_tab_idx < len(self._tabs):
                self._tabs[self._active_tab_idx].explode_order = list(self.explode_order)
            if not self.chk_exploded.isChecked():
                self.chk_exploded.setChecked(True)
            self._schedule_projection()
            self._set_status("Orden de explosión actualizado." if self.explode_order else "Orden de explosión restaurado a Automático (Smart).")
            self._set_status("Tabla BOM actualizada.")

    def _on_exp_pct_changed(self, val: int):
        self.spn_exp_pct.blockSignals(True)
        self.spn_exp_pct.setValue(val)
        self.spn_exp_pct.blockSignals(False)
        self._refresh_param_indicators()
        self._record_undo_checkpoint("Separación de explosión", coalesce_key="exploded_pct")
        if self.chk_exploded.isChecked():
            self._schedule_projection()

    def _on_exp_pct_spin_changed(self, val: int):
        self.sld_exp_pct.blockSignals(True)
        self.sld_exp_pct.setValue(val)
        self.sld_exp_pct.blockSignals(False)
        self._refresh_param_indicators()
        self._record_undo_checkpoint("Separación de explosión", coalesce_key="exploded_pct")
        if self.chk_exploded.isChecked():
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
        exp_active = self.chk_exploded.isChecked()
        if not views and not exp_active:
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
        show_shaded = self.chk_shaded.isChecked()

        base_prefix = (parts_mask, up_axis, unit_scale, rot_tuple, crease, inc_hidden)
        req_keys: Dict[str, tuple] = {}
        for vn in views:
            if vn in ("iso", "cavalier"):
                req_keys[vn] = (*base_prefix, show_shaded, vn)
            else:
                req_keys[vn] = (*base_prefix, vn)

        exploded_cfg: Optional[Tuple[float, str, str]] = None
        need_exploded = False
        if exp_active:
            exp_mode_map = ["auto", "axis_x", "axis_y", "axis_z", "radial"]
            exp_view_map = ["iso", "cavalier"]
            exp_pct = int(self.sld_exp_pct.value())
            exp_mode = exp_mode_map[self.cmb_exp_mode.currentIndex()]
            exp_view = exp_view_map[self.cmb_exp_view.currentIndex()]
            exp_ord = tuple(getattr(self, "explode_order", []) or [])
            req_keys["exploded"] = (parts_mask, up_axis, unit_scale, rot_tuple, crease, show_shaded, exp_pct, exp_mode, exp_view, exp_ord, "exploded")
            exploded_cfg = (exp_pct / 100.0, exp_mode, exp_view, exp_ord)
            need_exploded = req_keys["exploded"] not in self._view_cache

        missing_norm = [vn for vn in views if req_keys[vn] not in self._view_cache]

        if not missing_norm and not need_exploded and base_prefix in self._cached_dims:
            self._hide_progress_ui()
            self.projected_views = {vn: self._view_cache[ck] for vn, ck in req_keys.items()}
            self.model_dims = self._cached_dims[base_prefix]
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
        self._pending_views_req = list(req_keys.keys())
        self._pending_cache_prefix = base_prefix
        self._proj_req_meta[req_id] = (cur_tab.tab_id if cur_tab else 0, req_keys, base_prefix)

        n_jobs = len(missing_norm) + (1 if need_exploded else 0)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(2)
        self.progress_bar.show()
        self.canvas.set_loading(True, "Proyectando vistas técnicas...", 2)
        self.btn_cancel_op.show()
        self._set_status(f"Proyectando {n_jobs} vista(s) nueva(s)... (Esc para cancelar)")

        worker = ProjectWorker(
            req_id,
            self.model,
            missing_norm,
            up_axis,
            unit_scale,
            rot_tuple,
            crease,
            inc_hidden,
            compute_shading=show_shaded,
            exploded_cfg=(exploded_cfg if need_exploded else None),
        )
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
        pct = int(round((cur / max(1, total)) * 100))
        self.canvas.set_loading(True, label or "Proyectando vistas...", pct)
        self._set_status(label)

    def _on_projection_done(self, req_id: int, new_views: Dict[str, ProjectedView], dims: tuple):
        meta = self._proj_req_meta.pop(req_id, None)
        if req_id != self._proj_req_id:
            return

        self._current_proj_worker = None
        self.progress_bar.setValue(self.progress_bar.maximum())
        self.btn_cancel_op.hide()
        QTimer.singleShot(350, lambda r=req_id: self._hide_progress_if_proj_req(r))

        if meta is not None:
            target_tab_id, req_keys, prefix = meta
        else:
            target_tab_id = None
            prefix = self._pending_cache_prefix
            req_keys = {vn: (*prefix, vn) for vn in self._pending_views_req}

        cur_tab = self._active_tab()
        cur_tab_id = cur_tab.tab_id if cur_tab else None

        if target_tab_id is not None and cur_tab_id is not None and target_tab_id != cur_tab_id:
            bg_tab = self._find_tab_by_id(target_tab_id)
            if bg_tab is not None:
                bg_tab.cached_dims[prefix] = dims
                for vn, pv in new_views.items():
                    if vn in req_keys:
                        bg_tab.view_cache[req_keys[vn]] = pv
                bg_tab.projected_views = {vn: bg_tab.view_cache[ck] for vn, ck in req_keys.items() if ck in bg_tab.view_cache}
                bg_tab.model_dims = dims
                mname_bg = bg_tab.model.filename if bg_tab.model is not None else ""
                lay_bg, cfg_m_bg, asm_bg, cfg_a_bg = compute_layouts_with_assembly(
                    bg_tab.projected_views, self._build_config_from_tab(bg_tab), dims, model_name=mname_bg
                )
                bg_tab.current_layout = lay_bg
                bg_tab.main_cfg = cfg_m_bg
                bg_tab.assembly_layout = asm_bg
                bg_tab.assembly_cfg = cfg_a_bg
                if asm_bg is None:
                    bg_tab.active_sheet_kind = "main"
                self._refresh_compare_view()
            return

        self._cached_dims[prefix] = dims
        for vn, pv in new_views.items():
            if vn in req_keys:
                self._view_cache[req_keys[vn]] = pv

        first_render = not bool(self.projected_views)
        self.projected_views = {
            vn: self._view_cache[ck]
            for vn, ck in req_keys.items()
            if ck in self._view_cache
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
        theme_map = ["white", "blueprint", "dark", "ink"]
        theme = theme_map[min(3, max(0, self.cmb_theme.currentIndex()))]
        exp_mode_map = ["auto", "axis_x", "axis_y", "axis_z", "radial"]
        exp_mode = exp_mode_map[self.cmb_exp_mode.currentIndex()]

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
            show_centerlines=self.chk_centerlines.isChecked(),
            show_calibration=self.chk_cal.isChecked(),
            show_mosaic_header=self.chk_mosaic_header.isChecked(),
            show_mosaic_crosses=self.chk_mosaic_crosses.isChecked(),
            show_mosaic_grid_in_title=self.chk_mosaic_grid_title.isChecked(),
            show_iso_frame=self.chk_iso_frame.isChecked(),
            binding_margin=self.chk_binding_margin.isChecked(),
            model_volume_cm3=(
                self.model.volume_cm3(unit_scale=[1.0, 10.0, 1000.0, 25.4][max(0, min(3, self.cmb_units.currentIndex()))])
                if self.model is not None else 0.0
            ),
            theme=theme,
            blueprint_font=["tecnico", "tecnico_italic", "tecnico_bold", "tecnico_bold_italic", "mono"][max(0, min(4, self.cmb_font.currentIndex()))],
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
            exploded_enabled=self.chk_exploded.isChecked(),
            exploded_separate_sheet=self.chk_exp_separate.isChecked(),
            exploded_factor=max(0.0, float(self.sld_exp_pct.value()) / 100.0),
            exploded_mode=exp_mode,
            show_balloons=self.chk_balloons.isChecked(),
            balloon_offsets=dict(self.balloon_offsets),
            show_bom=self.chk_bom.isChecked(),
            bom_entries=self._current_bom_entries(),
            show_shaded=self.chk_shaded.isChecked(),
            lang=str(self.app_settings.get("language", "es")),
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
            self.assembly_layout = None
            self._main_cfg = None
            self._assembly_cfg = None
            self.active_sheet_kind = "main"
            self.canvas.set_blueprint(None, self._read_config(), "", reset_view=True)
            self.lbl_sheets_badge.hide()
            self._update_page_controls()
            self._refresh_metadata_hud()
            self._save_active_tab_state()
            self._refresh_compare_view()
            if undo_label:
                self._record_undo_checkpoint(undo_label, coalesce_key=undo_coalesce)
            return

        prev_layout = self.current_layout
        prev_asm = self.assembly_layout
        was_just_loaded = self._just_loaded_model
        cfg = self._read_config()
        layout_data, cfg_main, asm_layout, cfg_asm = compute_layouts_with_assembly(
            self.projected_views, cfg, self.model_dims, model_name=self.model.filename
        )
        inv_keys: List[str] = list(layout_data.invalidated_offsets)
        if asm_layout is not None:
            inv_keys.extend(asm_layout.invalidated_offsets)
        if inv_keys:
            for k_inv in inv_keys:
                self.view_offsets.pop(k_inv, None)
            cfg.view_offsets = dict(self.view_offsets)
            cfg_main.view_offsets = {k: v for k, v in self.view_offsets.items() if k != "exploded"}
            if cfg_asm is not None:
                cfg_asm.view_offsets = (
                    {"exploded": self.view_offsets["exploded"]} if "exploded" in self.view_offsets else {}
                )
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
                    layout_data, cfg_main, asm_layout, cfg_asm = compute_layouts_with_assembly(
                        self.projected_views, cfg, self.model_dims, model_name=self.model.filename
                    )
                    msg = f"Modelo grande ({orig_n} hojas en escala anterior) → ajustado automáticamente a 1 hoja para evitar sobrecarga."
                    self._auto_fit_guard_msg = msg
                    self._set_status(msg)

        if prev_layout is not None and self.custom_dims:
            old_map = {pv.view.name: pv for pv in prev_layout.placed_views}
            if prev_asm is not None:
                for pv in prev_asm.placed_views:
                    old_map[pv.view.name] = pv
            new_map = {pv.view.name: pv for pv in layout_data.placed_views}
            if asm_layout is not None:
                for pv in asm_layout.placed_views:
                    new_map[pv.view.name] = pv
            for cd in self.custom_dims:
                if not cd.view_name:
                    src_lay = prev_asm if (prev_asm is not None and self.active_sheet_kind == "assembly") else prev_layout
                    cd.view_name = _find_view_for_point(src_lay, cd.x1, cd.y1)
                if cd.view_name in old_map and cd.view_name in new_map:
                    opv = old_map[cd.view_name]
                    npv = new_map[cd.view_name]
                    ratio = npv.scale / max(opv.scale, 1e-6)
                    if abs(npv.x - opv.x) > 1e-6 or abs(npv.y - opv.y) > 1e-6 or abs(ratio - 1.0) > 1e-6:
                        cd.x1 = npv.x + (cd.x1 - opv.x) * ratio
                        cd.y1 = npv.y + (cd.y1 - opv.y) * ratio
                        if getattr(cd, "kind", "linear") != "detail":
                            cd.x2 = npv.x + (cd.x2 - opv.x) * ratio
                            cd.y2 = npv.y + (cd.y2 - opv.y) * ratio
                        if getattr(cd, "kind", "linear") == "angle":
                            cd.x3 = npv.x + (cd.x3 - opv.x) * ratio
                            cd.y3 = npv.y + (cd.y3 - opv.y) * ratio
                        else:
                            cd.offset_mm *= ratio
                        cd.radius_mm *= ratio
            if asm_layout is not None:
                cfg_main.custom_dims = [cd for cd in self.custom_dims if getattr(cd, "view_name", "") != "exploded"]
                if cfg_asm is not None:
                    cfg_asm.custom_dims = [cd for cd in self.custom_dims if getattr(cd, "view_name", "") == "exploded"]
            else:
                cfg_main.custom_dims = list(self.custom_dims)

        self.current_layout = layout_data
        self.assembly_layout = asm_layout
        self._main_cfg = cfg_main
        self._capture_recent_thumbnail(layout_data, cfg_main)
        self._assembly_cfg = cfg_asm
        if asm_layout is None:
            self.active_sheet_kind = "main"

        n_main = len(layout_data.tiles)
        n_asm = len(asm_layout.tiles) if asm_layout is not None else 0
        n_tot = n_main + n_asm
        ori_es = "Horizontal" if layout_data.orientation_used == "Landscape" else "Vertical"
        if n_asm > 0:
            self.lbl_sheets_badge.setText(f"{n_tot} hojas {cfg.paper_size} (Plano + Ensamble)")
        elif n_main == 1:
            self.lbl_sheets_badge.setText(f"1 hoja {cfg.paper_size} ({ori_es})")
        else:
            self.lbl_sheets_badge.setText(f"{n_main} hojas {cfg.paper_size} ({layout_data.cols}×{layout_data.rows} {ori_es})")
        self.lbl_sheets_badge.show()

        show_asm = (self.active_sheet_kind == "assembly" and asm_layout is not None)
        disp_lay = asm_layout if show_asm else layout_data
        disp_cfg = cfg_asm if (show_asm and cfg_asm is not None) else cfg_main
        self.canvas.set_blueprint(disp_lay, disp_cfg, self.model.filename, reset_view=reset_view)
        self._refresh_metadata_hud()
        self._update_page_controls()
        self._save_active_tab_state()
        self._refresh_compare_view()
        if was_just_loaded:
            self._reset_undo_history()
        elif undo_label:
            self._record_undo_checkpoint(undo_label, coalesce_key=undo_coalesce)

    def _switch_active_sheet(self, kind: str, reset_view: bool = True, page_idx: int = 0):
        target_kind = "assembly" if (kind == "assembly" and self.assembly_layout is not None) else "main"
        self.active_sheet_kind = target_kind
        lay = self.assembly_layout if target_kind == "assembly" else self.current_layout
        cfg = (
            (self._assembly_cfg if target_kind == "assembly" else self._main_cfg)
            or self._read_config()
        )
        if lay and lay.tiles:
            self.canvas.current_page = max(0, min(int(page_idx), len(lay.tiles) - 1))
        else:
            self.canvas.current_page = 0
        mname = self.model.filename if self.model is not None else ""
        self.canvas.set_blueprint(lay, cfg, mname, reset_view=reset_view)
        self._update_page_controls()
        self._refresh_metadata_hud()
        self._save_active_tab_state()

    def _on_mosaic_toggled(self, checked: bool):
        lang = self.app_settings.get("language", "es")
        self.btn_mode_mosaic.setText(_tr(lang, "mosaic" if checked else "single_page"))
        self.canvas.set_mosaic_mode(checked)
        self._update_page_controls()

    def _update_page_controls(self):
        has_asm = (self.assembly_layout is not None and self.current_layout is not None)
        if hasattr(self, "btn_sheet_main"):
            self.btn_sheet_main.setVisible(has_asm)
            self.btn_sheet_main.setChecked(self.active_sheet_kind != "assembly")
        if hasattr(self, "btn_sheet_asm"):
            self.btn_sheet_asm.setVisible(has_asm)
            self.btn_sheet_asm.setChecked(self.active_sheet_kind == "assembly")

        if not self.current_layout:
            self.btn_prev_page.setEnabled(False)
            self.btn_next_page.setEnabled(False)
            self.lbl_page.setText("Hoja 0 / 0")
            return

        if has_asm:
            n_main = len(self.current_layout.tiles)
            n_asm = len(self.assembly_layout.tiles)
            n_tot = n_main + n_asm
            if self.canvas.mosaic_mode:
                self.btn_prev_page.setEnabled(self.active_sheet_kind == "assembly")
                self.btn_next_page.setEnabled(self.active_sheet_kind == "main")
                if self.active_sheet_kind == "assembly":
                    _sw = _tr(self.app_settings.get("language", "en"), "sheet_word")
                    self.lbl_page.setText(f"{_sw} {n_tot}/{n_tot}")
                else:
                    self.lbl_page.setText("Hoja 1/2 — Plano" if n_main == 1 else f"Plano ({n_main} hojas) • 1/2")
            else:
                cur_global = (n_main + self.canvas.current_page) if self.active_sheet_kind == "assembly" else self.canvas.current_page
                self.btn_prev_page.setEnabled(cur_global > 0)
                self.btn_next_page.setEnabled(cur_global < n_tot - 1)
                if self.active_sheet_kind == "assembly":
                    code = self.assembly_layout.tiles[self.canvas.current_page].code
                    tag = "Ensamble" if n_asm == 1 else f"{code} • Ensamble"
                else:
                    code = self.current_layout.tiles[self.canvas.current_page].code
                    tag = f"{code} • Plano"
                _sw = _tr(self.app_settings.get("language", "en"), "sheet_word")
                self.lbl_page.setText(f"{_sw} {cur_global + 1}/{n_tot} ({tag})")
            return

        n = len(self.current_layout.tiles)
        single = not self.canvas.mosaic_mode
        self.btn_prev_page.setEnabled(single and self.canvas.current_page > 0)
        self.btn_next_page.setEnabled(single and self.canvas.current_page < n - 1)
        if single:
            code = self.current_layout.tiles[self.canvas.current_page].code
            _sw = _tr(self.app_settings.get("language", "en"), "sheet_word")
            self.lbl_page.setText(f"{_sw} {self.canvas.current_page + 1}/{n} ({code})")
        else:
            self.lbl_page.setText(f"Mosaico ({n} hoja{'s' if n > 1 else ''})")

    def _on_prev_page(self):
        if self.assembly_layout is not None and self.current_layout is not None:
            if self.canvas.mosaic_mode:
                if self.active_sheet_kind == "assembly":
                    self._switch_active_sheet("main", reset_view=True, page_idx=0)
                return
            if self.active_sheet_kind == "assembly":
                if self.canvas.current_page > 0:
                    self.canvas.set_current_page(self.canvas.current_page - 1)
                    self._update_page_controls()
                else:
                    self._switch_active_sheet("main", reset_view=True, page_idx=max(0, len(self.current_layout.tiles) - 1))
                return
            if self.canvas.current_page > 0:
                self.canvas.set_current_page(self.canvas.current_page - 1)
                self._update_page_controls()
            return
        self.canvas.set_current_page(self.canvas.current_page - 1)
        self._update_page_controls()

    def _on_next_page(self):
        if self.assembly_layout is not None and self.current_layout is not None:
            if self.canvas.mosaic_mode:
                if self.active_sheet_kind == "main":
                    self._switch_active_sheet("assembly", reset_view=True, page_idx=0)
                return
            if self.active_sheet_kind == "main":
                if self.canvas.current_page < len(self.current_layout.tiles) - 1:
                    self.canvas.set_current_page(self.canvas.current_page + 1)
                    self._update_page_controls()
                else:
                    self._switch_active_sheet("assembly", reset_view=True, page_idx=0)
                return
            if self.canvas.current_page < len(self.assembly_layout.tiles) - 1:
                self.canvas.set_current_page(self.canvas.current_page + 1)
                self._update_page_controls()
            return
        self.canvas.set_current_page(self.canvas.current_page + 1)
        self._update_page_controls()

    # ------------------------------------------------------------------
    # Export Actions (Dropdown Menu)
    # ------------------------------------------------------------------

    def _export_sheets_args(self) -> Tuple[BlueprintLayout, BlueprintConfig, Optional[List[Tuple[BlueprintLayout, BlueprintConfig]]]]:
        assert self.current_layout is not None
        main_lay = self.current_layout
        main_cfg = self._main_cfg or self._read_config()
        extra: Optional[List[Tuple[BlueprintLayout, BlueprintConfig]]] = None
        if self.assembly_layout is not None and self._assembly_cfg is not None:
            extra = [(self.assembly_layout, self._assembly_cfg)]
        return main_lay, main_cfg, extra

    def _on_print_dialog(self):
        if not self.current_layout or not self.model:
            return
        from PySide6.QtCore import QMarginsF, QSizeF
        from PySide6.QtGui import QPageLayout, QPageSize
        from PySide6.QtPrintSupport import QPrintDialog, QPrinter

        lay, main_cfg, extra_sheets = self._export_sheets_args()
        printer = QPrinter(QPrinter.HighResolution)
        printer.setDocName(f"Cota3D - {self.model.filename}")
        page_layout = make_qt_page_layout(lay.paper_w, lay.paper_h, main_cfg.paper_size)
        printer.setPageLayout(page_layout)
        printer.setFullPage(True)

        dlg = QPrintDialog(printer, self)
        dlg.setWindowTitle("Imprimir Plano 1:1")
        if dlg.exec() == QDialog.Accepted:
            try:
                # Re-assert exact full-page layout after native dialog (some Windows drivers reset margins)
                printer.setPageLayout(page_layout)
                printer.setFullPage(True)
                print_blueprint(printer, lay, main_cfg, self.model.filename, extra_sheets=extra_sheets)
                tot = len(lay.tiles) + sum(len(el.tiles) for el, _ in (extra_sheets or []))
                self._set_status(f"Enviado a impresora ({tot} hoja/s).")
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
            lay, main_cfg, extra_sheets = self._export_sheets_args()
            export_pdf(path, lay, main_cfg, self.model.filename, extra_sheets=extra_sheets)
            tot = len(lay.tiles) + sum(len(el.tiles) for el, _ in (extra_sheets or []))
            self._set_status(f"PDF exportado ({tot} página/s): {path}")
            extra_txt = f"\nIncluye {tot} hojas (Plano + Ensamble/BOM)." if extra_sheets else ""
            QMessageBox.information(
                self,
                "PDF 1:1 Exportado",
                f"Se guardó correctamente en:\n{path}{extra_txt}\n\n"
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
            lay, main_cfg, extra_sheets = self._export_sheets_args()
            saved = export_pngs(path, lay, main_cfg, self.model.filename, dpi=dpi, extra_sheets=extra_sheets)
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
        show_asm = (self.active_sheet_kind == "assembly" and self.assembly_layout is not None and self._assembly_cfg is not None)
        lay = self.assembly_layout if show_asm else self.current_layout
        cfg = (self._assembly_cfg if show_asm else self._main_cfg) or self._read_config()
        tile_idx = self.canvas.current_page if not self.canvas.mosaic_mode else 0
        tile_idx = max(0, min(tile_idx, len(lay.tiles) - 1))
        code = lay.tiles[tile_idx].code
        if show_asm:
            suffix = "_Ensamble" if len(lay.tiles) == 1 else f"_Ensamble_{code}"
        else:
            suffix = "" if len(lay.tiles) == 1 else f"_{code}"
        default_path = os.path.join(default_dir, f"{stem}_Blueprint{suffix}.svg")
        path, _ = QFileDialog.getSaveFileName(self, "Guardar SVG Vectorial", default_path, "SVG (*.svg)")
        if not path:
            return
        try:
            export_svg(path, lay, tile_idx, cfg, self.model.filename)
            self._set_status(f"SVG exportado: {path}")
            QMessageBox.information(self, "SVG Exportado", f"Archivo vectorial guardado:\n{path}")
        except Exception as e:
            log_event("EXPORT_SVG_ERROR", traceback.format_exc())
            QMessageBox.critical(self, "Error al exportar SVG", str(e))

    def _on_export_dxf(self):
        if not self.current_layout or not self.model:
            return
        stem = os.path.splitext(self.model.filename)[0]
        default_dir = os.path.dirname(self.model.filepath)
        default_path = os.path.join(default_dir, f"{stem}_Blueprint_1to1.dxf")
        path, _ = QFileDialog.getSaveFileName(self, "Exportar DXF 1:1 con Capas", default_path, "DXF (*.dxf)")
        if not path:
            return
        try:
            lay, main_cfg, extra_sheets = self._export_sheets_args()
            saved = export_dxf(path, lay, main_cfg, self.model.filename, extra_sheets=extra_sheets)
            self._set_status(f"DXF 1:1 exportado ({len(saved)} archivo/s).")
            QMessageBox.information(
                self,
                "DXF 1:1 Exportado",
                "Archivo(s) CAD con capas (CONTORNOS, OCULTAS, EJES, COTAS, ROTULO):\n"
                + "\n".join(saved),
            )
        except Exception as e:
            log_event("EXPORT_DXF_ERROR", traceback.format_exc())
            QMessageBox.critical(self, "Error al exportar DXF", str(e))

    def _on_export_dxf_laser(self):
        if not self.current_layout or not self.model:
            return
        stem = os.path.splitext(self.model.filename)[0]
        default_dir = os.path.dirname(self.model.filepath)
        default_path = os.path.join(default_dir, f"{stem}_Laser_1to1.dxf")
        path, _ = QFileDialog.getSaveFileName(self, "Exportar DXF Láser / CAM (solo contornos)", default_path, "DXF (*.dxf)")
        if not path:
            return
        try:
            lay, main_cfg, _extra_sheets = self._export_sheets_args()
            saved = export_dxf(path, lay, main_cfg, self.model.filename, extra_sheets=None, laser_only=True)
            self._set_status(f"DXF Láser 1:1 exportado ({len(saved)} archivo/s).")
            QMessageBox.information(
                self,
                "DXF Láser / CAM Exportado",
                "Archivo(s) DXF limpios 1:1 listos para corte láser / CAM (LWPOLYLINE cerradas + círculos):\n"
                + "\n".join(saved),
            )
        except Exception as e:
            log_event("EXPORT_DXF_ERROR", traceback.format_exc())
            QMessageBox.critical(self, "Error al exportar DXF", str(e))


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
    ensure_technical_fonts_loaded()
    app.setApplicationName("Cota3D")
    app.setDesktopFileName("cota3d")
    if os.path.isfile(LOGO_PNG_PATH):
        app.setWindowIcon(QIcon(LOGO_PNG_PATH))
    initial = sys.argv[1] if len(sys.argv) > 1 else None
    import i18n_pt_extra
    try:
        with open(CONFIG_PATH, encoding="utf-8") as fh:
            _raw_lang = json.load(fh).get("app_settings", {}).get("language", "auto")
            from i18n import normalize_lang as _norm_l
            _eff_l = _norm_l(_raw_lang, default="en")
            i18n_pt_extra.ACTIVE = (_eff_l == "pt")
            i18n_pt_extra.ACTIVE_LANG = _eff_l
    except Exception:
        pass
    i18n_pt_extra.install_pt_hooks()  # antes da janela: as dicas são criadas junto com ela
    win = MainWindow(initial_file=initial)
    app.set_main_window(win)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

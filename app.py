"""
app.py — Blueprint3D: Native Desktop 1:1 Technical Blueprint Generator (PySide6 + FreeCAD).
"""

from __future__ import annotations

import os

# Disable OpenBLAS multi-threading before importing numpy (prevents Windows 0xc0000005 under background QThreads)
for _blas_env in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
    os.environ.setdefault(_blas_env, "1")

import dataclasses
import datetime
import faulthandler
import json
import math
import sys
import threading
import traceback
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from PySide6.QtCore import QDate, QEvent, QObject, QPointF, QRectF, Qt, QThread, QTimer, QUrl, QtMsgType, Signal, qInstallMessageHandler
from PySide6.QtGui import (
    QAction,
    QColor,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QFont,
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
    QHBoxLayout,
    QInputDialog,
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
    QStatusBar,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from engine import LoadedModel, ProjectedView, ProjectionCancelled, load_model, project_model, project_section
from layout import (
    BlueprintConfig,
    BlueprintLayout,
    CustomDimension,
    PAPER_SIZES_MM,
    TitleBlockData,
    compute_layout,
    format_dim_value,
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
SUPPORTED_EXTS = (".step", ".stp", ".iges", ".igs", ".brep", ".brp", ".stl", ".obj", ".3mf", ".glb", ".gltf", ".kn5", ".ply")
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


def setup_error_logging(level: Optional[str] = None) -> str:
    """Enable Python/Qt/native crash logging into per-session files inside logs/."""
    global _LOG_LEVEL, _LOGGING_READY
    resolved = level
    if resolved is None:
        try:
            if os.path.isfile(CONFIG_PATH):
                with open(CONFIG_PATH, "r", encoding="utf-8") as cf:
                    cfg_data = json.load(cf)
                resolved = cfg_data.get("log_level", _LOG_LEVEL)
        except Exception:
            resolved = _LOG_LEVEL

    with _LOG_LOCK:
        _LOG_LEVEL = _normalize_log_level(resolved)
        if _LOG_LEVEL == "OFF":
            _close_log_handle_locked()
        elif _FAULT_LOG_FH is None or _FAULT_LOG_FH.closed:
            _open_new_log_file_locked()

    if not _LOGGING_READY:
        _LOGGING_READY = True
        log_event("INFO", f"=== Cota3D iniciado | Nivel={_LOG_LEVEL} | Python {sys.version.split()[0]} | Platform {sys.platform} | Frozen={getattr(sys, 'frozen', False)} ===")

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
"""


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
        if etype == QEvent.Wheel and obj in self._wheel_blocked:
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
        if etype in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease) and obj in self._targets:
            if getattr(ev, "button", lambda: None)() == Qt.MiddleButton:
                if etype == QEvent.MouseButtonPress:
                    label, reset_fn = self._targets[obj]
                    reset_fn()
                    if self._on_reset is not None:
                        self._on_reset(f"{label}: restaurado a valor de fábrica (clic medio).")
                return True  # Consume both press & release to avoid Linux X11/Wayland middle-paste
        return False


# ---------------------------------------------------------------------------
# Collapsible Section Widget (remembers expanded/collapsed state)
# ---------------------------------------------------------------------------

class CollapsibleSection(QFrame):
    toggled = Signal(str, bool)

    def __init__(self, key: str, title: str, expanded: bool = True, parent=None):
        super().__init__(parent)
        self.key = key
        self._title = title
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

    def _apply_state(self, expanded: bool):
        bullet = "▾" if expanded else "▸"
        self.btn_header.setText(f"{bullet}   {self._title}")
        self.content.setVisible(expanded)

    def is_expanded(self) -> bool:
        return self.btn_header.isChecked()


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
# Help Center & About Dialog ("Ayuda y Acerca de Cota3D")
# ---------------------------------------------------------------------------

class AboutDialog(QDialog):
    _LOG_LEVEL_ITEMS = [
        ("OFF — Desactivado", "OFF"),
        ("ERROR — Solo errores", "ERROR"),
        ("WARNING — Advertencias y errores", "WARNING"),
        ("INFO — Estándar (recomendado)", "INFO"),
        ("DEBUG — Diagnóstico detallado", "DEBUG"),
    ]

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
            "• <b>Abrir modelo:</b> Hacé clic en <b>Abrir</b>, sobre el recuadro punteado central o arrastrá un archivo directo al lienzo. "
            "Soporta CAD vectoriales (<code>.STEP</code>, <code>.STP</code>, <code>.IGES</code>, <code>.IGS</code>, <code>.BREP</code>) "
            "y mallas 3D (<code>.STL</code>, <code>.OBJ</code>, <code>.3MF</code>, <code>.GLB</code>, <code>.GLTF</code>, <code>.KN5</code>).<br>"
            "• <b>Píldora de archivo e insignia:</b> Muestra el nombre del modelo cargado (clic para cambiar de archivo) y si es <code>CAD</code> o <code>Malla • triángulos</code>.<br>"
            "• <b>Imprimir y Exportar ▾:</b> Imprimí en escala real 1:1 (<b>Ctrl+P</b>) o exportá en <b>PDF Vectorial 1:1</b>, <b>PNG 300 DPI</b>, <b>PNG 150 DPI</b> o <b>SVG</b> (hoja actual).<br>"
            "• <b>Tema de interfaz (☀ / ☾) y Ayuda (?):</b> Cambiá entre modo oscuro y claro para el programa (independiente del color del plano).<br>"
            "• <b>Barra de estado inferior y cancelar (Esc / ✕):</b> Los archivos pesados se cargan y proyectan en segundo plano con barra animada sin tildar la ventana. "
            "Si elegiste mal un archivo o querés detener un proceso largo, presioná <b>Esc</b> o hacé clic en el botón <b>✕</b> junto a la barra de carga."
        )
        _add_help_img("help_interfaz.png")

        _add_section_header("2. Panel Izquierdo de Propiedades (en orden de aparición)")
        _add_body(
            "Podés ocultar o mostrar este panel en cualquier momento con <b>Ctrl+B</b> o la flecha superior:<br>"
            "• <b>Piezas / Cuerpos del Modelo:</b> Muestra las dimensiones totales del modelo (<code>X × Y × Z mm</code>) y te deja tildar o destildar sólidos o sub-mallas individuales (<code>Todas</code> / <code>Ninguna</code>).<br>"
            "• <b>Vistas Ortográficas:</b> Elegí la norma de proyección — <b>ISO (IRAM 4501 — 1er Diedro)</b> o <b>ANSI (3er Diedro)</b> — y activá/desactivá las vistas <i>Frente</i>, <i>Planta</i>, <i>Perfil Der.</i>, <i>Perfil Izq.</i>, <i>Inferior</i>, <i>Posterior</i> e <i>Isométrica</i>.<br>"
            "• <b>Rotación del Modelo (±90°):</b> Girá la orientación inicial en pasos exactos de -90° / +90° sobre los ejes <b>X</b>, <b>Y</b> o <b>Z</b>, o volvé a <b>Reset 0°</b>.<br>"
            "• <b>Corte / Sección (A-A):</b> Generá un plano de corte automático en vivo (<b>Plano Z Horizontal</b>, <b>Plano X Transversal</b> o <b>Plano Y Longitudinal</b>) "
            "y definí su posición exacta con el deslizador o escribiendo el valor en <b>%</b> o <b>mm</b>.<br>"
            "• <b>Escala, Hoja y Auto-Tiling:</b> Elegí escala (<code>1:1 Real</code>, <code>1:2</code>, <code>1:5</code>, <code>1:10</code>, <code>1:20</code>, <code>2:1</code> o <code>Ajustar a 1 hoja</code>), formato de papel (<code>A4</code>, <code>A3</code>, <code>A2</code>, <code>A1</code>, <code>Carta</code>, <code>Oficio</code>) y orientación (<code>Auto</code>, <code>Vertical</code>, <code>Horizontal</code>). "
            "Con <b>Auto-tiling multi-hoja</b> definís <i>Solape</i>, <i>Separación entre vistas</i> y compensación exacta de impresora (<i>Calib. X %</i> / <i>Calib. Y %</i> / botón <i>Calibrar con regla (50 mm)...</i>).<br>"
            "• <b>Rótulo Técnico (IRAM 4508):</b> Alterná entre formato <i>Compacto (14 mm)</i> o <i>Técnico IRAM / Escuela Técnica (22 mm)</i>, y personalizá institución, autor, proyecto, título, lámina, revisó, material y fecha con <b>selector de calendario</b> (o fecha automática de hoy). Todos los datos se guardan en <code>config.json</code>.<br>"
            "• <b>Grosores Técnicos (IRAM 4502):</b> Usá presets (<i>Estándar IRAM</i>, <i>Fino / Detalle</i>, <i>Grueso / Póster</i>) o ajustá manualmente en mm contorno visible, líneas ocultas, líneas de cota y tamaño del texto de cota.<br>"
            "• <b>Estilo, Grilla y Geometría:</b> Seleccioná tema del plano (<i>Blanco Técnico</i>, <i>Blueprint Clásico</i>, <i>CAD Oscuro</i>), líneas ocultas punteadas, paso de grilla (mm), cotas generales automáticas, <b>Unidad de cotas global</b> (<code>mm</code>, <code>cm</code>, <code>m</code>, <code>in</code>), barra de calibración de 50 mm, eje vertical (<code>Z-up</code> / <code>Y-up</code>), unidades de origen del archivo y <b>Ángulo aristas malla (°)</b> para filtrar facetas curvas en <code>.STL/.OBJ/.KN5</code>."
        )

        _add_section_header("3. Barra del Lienzo y Herramientas de Acotación (IRAM 4513)")
        _add_body(
            "• <b>Navegación y vista:</b> <b>Ajustar vista</b> encuadra el plano completo; <b>Vista: Mosaico / Hoja individual</b> alterna entre ver todas las hojas o recorrer una por una con <b>&lt; Anterior</b> / <b>Siguiente &gt;</b>.<br>"
            "• <b>Info / Coords:</b> Activa el visor flotante con datos del modelo (archivo, formato, piezas activas, triángulos/vértices, BBox, escala) y coordenadas en tiempo real del cursor (<i>Hoja</i>, <i>Global</i> y <i>Relativa</i> desde el último clic).<br>"
            "• <b>Acotar (3 clics):</b> <b>Clic 1 (P1)</b> → <b>Clic 2 (P2)</b> → <b>Clic 3</b> para ubicar la línea de cota afuera. Mantené <b>Ctrl</b> para imán OSNAP (centro, vértice o arista) y <b>Shift</b> para restringir a 0° / 90°. Clic derecho reinicia la cota actual.<br>"
            "• <b>Ø / R (IRAM 4513):</b> Pasá el mouse sobre cualquier círculo o esquina redondeada para resaltarlo; <b>Clic 1</b> fija el arco/agujero y <b>Clic 2</b> ubica el brazo de lectura. <b>Clic derecho</b> antes del 2do clic alterna entre diámetro (<b>Ø</b>) y radio (<b>R</b>).<br>"
            "• <b>Cancelar sin salir con Esc:</b> Mientras medís con <i>Acotar</i> o <i>Ø / R</i>, el <b>1er Esc</b> cancela la cota en curso y el <b>2do Esc</b> sale de la herramienta. Además, el doble clic en el lienzo queda deshabilitado mientras acotás para que no pierdas el zoom ni el foco."
        )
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

        # ---- Tab 2: Atajos y Controles ----
        scroll_keys = QScrollArea()
        scroll_keys.setWidgetResizable(True)
        keys_w = QWidget()
        k_lay = QVBoxLayout(keys_w)
        k_lay.setContentsMargins(16, 14, 16, 14)
        k_lay.setSpacing(10)

        lbl_keys = QLabel(
            "<h3>Atajos de teclado</h3>"
            "<table cellspacing='6' cellpadding='5' width='100%'>"
            "<tr><td><b>Esc</b></td><td>Cancela carga/proyección en curso; si estás midiendo, cancela la cota actual (2do Esc sale de la herramienta).</td></tr>"
            "<tr><td><b>Ctrl + Z</b></td><td>Deshacer último cambio en cotas manuales (hasta 50 pasos).</td></tr>"
            "<tr><td><b>Ctrl + Y</b> / <b>Ctrl + Shift + Z</b></td><td>Rehacer cota deshecha.</td></tr>"
            "<tr><td><b>Supr (Delete)</b></td><td>Borrar la cota seleccionada en la lista <i>Cotas Manuales</i>.</td></tr>"
            "<tr><td><b>Ctrl + P</b></td><td>Imprimir plano directamente en escala real 1:1.</td></tr>"
            "<tr><td><b>Ctrl + B</b></td><td>Mostrar u ocultar el panel lateral izquierdo de propiedades.</td></tr>"
            "</table><br>"
            "<h3>Controles del mouse y modificadores</h3>"
            "<table cellspacing='6' cellpadding='5' width='100%'>"
            "<tr><td><b>Rueda del mouse</b></td><td>Zoom centrado en la posición del cursor.</td></tr>"
            "<tr><td><b>Clic izquierdo + arrastrar</b></td><td>Desplazar el lienzo (paneo) o mover grips azules/verdes de una cota.</td></tr>"
            "<tr><td><b>Doble clic en el lienzo</b></td><td>Ajustar plano completo en pantalla (desactivado mientras acotás para no perder foco).</td></tr>"
            "<tr><td><b>Mantener Ctrl (en Acotar)</b></td><td>Activa imán OSNAP preciso hacia centros de círculo, vértices y aristas.</td></tr>"
            "<tr><td><b>Mantener Shift (en Acotar)</b></td><td>Restringe el segundo punto estrictamente a horizontal (0°) o vertical (90°).</td></tr>"
            "<tr><td><b>Clic derecho (en Ø / R)</b></td><td>Alterna el prefijo entre diámetro (<b>Ø</b>) y radio (<b>R</b>) antes de fijar el brazo.</td></tr>"
            "<tr><td><b>Clic derecho (en Acotar 3 clics)</b></td><td>Reinicia los clics de la medición lineal actual.</td></tr>"
            "<tr><td><b>Clic medio (rueda) sobre un parámetro</b></td><td>Restaura ese control del panel lateral a su valor de fábrica.</td></tr>"
            "<tr><td><b>Rueda sobre panel lateral</b></td><td>Desplaza únicamente la barra lateral (evita modificar desplegables o valores numéricos por accidente).</td></tr>"
            "<tr><td><b>Doble clic en cota de la lista</b></td><td>Abre el editor para cambiar unidad (<code>mm/cm/m/in</code>) o texto personalizado.</td></tr>"
            "</table>"
        )
        lbl_keys.setWordWrap(True)
        lbl_keys.setTextFormat(Qt.RichText)
        lbl_keys.setStyleSheet("font-size: 11.5px; line-height: 1.45;")
        k_lay.addWidget(lbl_keys)
        k_lay.addStretch(1)
        scroll_keys.setWidget(keys_w)
        self.tabs.addTab(scroll_keys, "Atajos y Controles")

        # ---- Tab 3: Acerca de (con guía rápida restaurada + créditos + acceso al log) ----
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

        lbl_title = QLabel("Cota3D  v1.0")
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
            "• <b>Atajos:</b> <b>Ctrl+P</b> Imprimir 1:1 · <b>Ctrl+B</b> Panel lateral · Doble clic en el lienzo = Ajustar vista (bloqueado al medir)."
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

        row_log = QHBoxLayout()
        row_log.setSpacing(8)
        row_log.addStretch(1)
        row_log.addWidget(QLabel("Nivel de log:"))
        self.cmb_log_level = QComboBox()
        for label_txt, level_val in self._LOG_LEVEL_ITEMS:
            self.cmb_log_level.addItem(label_txt, level_val)
        cur_lvl = get_log_level()
        idx_lvl = self.cmb_log_level.findData(cur_lvl)
        self.cmb_log_level.setCurrentIndex(idx_lvl if idx_lvl >= 0 else 3)
        self.cmb_log_level.setToolTip(
            "Define cuánto detalle registra Cota3D en la carpeta logs/ "
            "(máximo 10 sesiones recientes y rotación automática por tamaño)."
        )
        self.cmb_log_level.currentIndexChanged.connect(self._on_log_level_changed)
        row_log.addWidget(self.cmb_log_level)

        self.btn_open_logs_dir = QPushButton("Abrir carpeta logs/")
        self.btn_open_logs_dir.setToolTip(f"Abrir carpeta de registros: {LOG_DIR}")
        self.btn_open_logs_dir.clicked.connect(self._on_open_logs_dir)
        row_log.addWidget(self.btn_open_logs_dir)

        self.btn_open_log = QPushButton("Abrir log actual")
        self.btn_open_log.clicked.connect(self._on_open_log)
        row_log.addWidget(self.btn_open_log)
        row_log.addStretch(1)
        a_lay.addLayout(row_log)
        self._refresh_log_ui_state()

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

    def _refresh_log_ui_state(self):
        has_log = os.path.isfile(LOG_PATH) and get_log_level() != "OFF"
        self.btn_open_log.setEnabled(has_log or os.path.isfile(LOG_PATH))
        self.btn_open_log.setToolTip(f"Archivo de sesión actual: {LOG_PATH}")

    def _on_log_level_changed(self):
        new_lvl = str(self.cmb_log_level.currentData() or "INFO")
        set_log_level(new_lvl)
        if new_lvl != "OFF":
            log_event("INFO", f"Nivel de log actualizado a {new_lvl}.")
        p = self.parent()
        if p is not None and hasattr(p, "app_cfg") and hasattr(p, "_save_all_prefs"):
            p.app_cfg["log_level"] = new_lvl
            p._save_all_prefs()
        else:
            cfg = load_app_config()
            cfg["log_level"] = new_lvl
            save_app_config(cfg)
        self._refresh_log_ui_state()

    def _on_open_logs_dir(self):
        os.makedirs(LOG_DIR, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(LOG_DIR))

    def _on_open_log(self):
        target = LOG_PATH if os.path.isfile(LOG_PATH) else LOG_DIR
        if not os.path.exists(target):
            os.makedirs(LOG_DIR, exist_ok=True)
            target = LOG_DIR
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))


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

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 400)
        self.setMouseTracking(True)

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
        self._snap_circles: Optional[np.ndarray] = None   # (C, 4) [cx, cy, r_canvas, is_full] detected circles/arcs
        self._hover_circle: Optional[Tuple[float, float, float, bool]] = None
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
            self._radial_active = None
            self._hover_circle = None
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
            self._reset_measure_clicks()
            self._ensure_snap_cache()
        self._radial_active = None
        self._hover_circle = None
        self._radial_cur_canvas = None
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if (self.measure_mode or self.radial_mode) else Qt.ArrowCursor)
        self.update()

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
        circles_list = []
        for pv in self.layout_data.placed_views:
            v = pv.view
            s = pv.scale
            vis = v.visible_lines
            step = max(1, len(vis) // 15000) if len(vis) > 15000 else 1
            for poly in vis[::step]:
                if len(poly) < 2:
                    continue
                cx = pv.x + (poly[:, 0] - v.xmin) * s
                cy = pv.y + (v.ymax - poly[:, 1]) * s
                pts_list.append(np.array([[cx[0], cy[0]], [cx[-1], cy[-1]]], dtype=np.float64))
                # Store line segments for edge-snapping
                seg_arr = np.column_stack([cx[:-1], cy[:-1], cx[1:], cy[1:]])
                segs_list.append(seg_arr)
                if len(poly) >= 4:
                    d_close = math.hypot(cx[0] - cx[-1], cy[0] - cy[-1])
                    w_b = float(cx.max() - cx.min())
                    h_b = float(cy.max() - cy.min())
                    if max(w_b, h_b) >= 0.4 and min(w_b, h_b) >= 0.15:
                        # Algebraic Kasa circle fit (works on both CAD .STEP curves/4-5pt fillets and .STL/.OBJ polygons!)
                        xm = float(cx.mean())
                        ym = float(cy.mean())
                        x0 = cx - xm
                        y0 = cy - ym
                        A = np.column_stack([2.0 * x0, 2.0 * y0, np.ones_like(x0)])
                        rhs = x0 * x0 + y0 * y0
                        try:
                            sol, _, rank, _ = np.linalg.lstsq(A, rhs, rcond=None)
                            if rank == 3:
                                a, b, c_val = float(sol[0]), float(sol[1]), float(sol[2])
                                r2 = c_val + a * a + b * b
                                if r2 > 0.12:
                                    r_fit = math.sqrt(r2)
                                    if 0.35 <= r_fit <= 450.0:
                                        ccx = xm + a
                                        ccy = ym + b
                                        dists = np.hypot(cx - ccx, cy - ccy)
                                        max_err = float(np.max(np.abs(dists - r_fit)))
                                        if max_err <= max(0.08, r_fit * 0.045):
                                            angs = np.sort(np.arctan2(cy - ccy, cx - ccx))
                                            gaps = np.diff(angs)
                                            wrap_gap = float(2.0 * math.pi - (angs[-1] - angs[0]))
                                            max_gap = max(float(gaps.max()) if len(gaps) else 2.0 * math.pi, wrap_gap)
                                            sweep_rad = 2.0 * math.pi - max_gap
                                            if sweep_rad >= math.radians(32.0):
                                                is_full = 1.0 if (d_close < max(0.4, r_fit * 0.14) or sweep_rad > math.radians(300.0)) else 0.0
                                                circles_list.append([ccx, ccy, r_fit, is_full])
                                                if is_full > 0.5:
                                                    centers_list.append([ccx, ccy])
                        except Exception:
                            pass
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

        if circles_list:
            circ_arr = np.array(circles_list, dtype=np.float64)
            q = np.round(circ_arr[:, :3] * 10.0).astype(np.int64)
            keys = q[:, 0] * 100000000 + q[:, 1] * 10000 + q[:, 2]
            _, uidx = np.unique(keys, return_index=True)
            self._snap_circles = circ_arr[uidx]

    def _hit_test_circle(self, gx: float, gy: float) -> Optional[Tuple[float, float, float, bool]]:
        """Find nearest detected circle/arc rim (or center) within pointer tolerance."""
        self._ensure_snap_cache()
        if self._snap_circles is None or len(self._snap_circles) == 0:
            return None
        tol_mm = max(1.8, 14.0 / max(self.zoom, 0.2))
        d_center = np.hypot(self._snap_circles[:, 0] - gx, self._snap_circles[:, 1] - gy)
        d_rim = np.abs(d_center - self._snap_circles[:, 2])
        score = np.minimum(d_rim, d_center * 1.15)
        idx = int(np.argmin(score))
        if score[idx] <= tol_mm:
            row = self._snap_circles[idx]
            return float(row[0]), float(row[1]), float(row[2]), bool(row[3] > 0.5)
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

        if not ctrl_held:
            return gx, gy, ""

        self._ensure_snap_cache()
        tol_mm = max(1.2, 14.0 / max(self.zoom, 0.2))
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
        px_per_mm = min(7.5, max_px / max(pw, ph))
        w_px = max(1, int(round(pw * px_per_mm)))
        h_px = max(1, int(round(ph * px_per_mm)))

        pm = QPixmap(w_px, h_px)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)
        p.scale(px_per_mm, px_per_mm)
        render_sheet(p, self.layout_data, tile, self.config, self.model_name)
        p.end()

        while len(self._tile_pixmaps) >= 48:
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

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._need_fit or self.layout_data is None:
            self.fit_view()

    def wheelEvent(self, event: QWheelEvent):
        if self.layout_data is None:
            return
        delta = event.angleDelta().y()
        factor = 1.15 if delta > 0 else 1.0 / 1.15
        old_zoom = self.zoom
        new_zoom = max(0.15, min(30.0, old_zoom * factor))
        pos = event.position()
        self.pan_x = pos.x() - (pos.x() - self.pan_x) * (new_zoom / old_zoom)
        self.pan_y = pos.y() - (pos.y() - self.pan_y) * (new_zoom / old_zoom)
        self.zoom = new_zoom
        self.update()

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
        if self.layout_data is None and event.button() == Qt.LeftButton:
            if self.rect().adjusted(40, 40, -40, -40).contains(event.position().toPoint()):
                self.open_file_requested.emit()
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

        if event.button() in (Qt.LeftButton, Qt.MiddleButton):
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
            return
        need_upd = False
        if self._meas_p1_canvas is None and self._radial_active is None and self.layout_data is not None:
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
        self.setCursor(Qt.CrossCursor if (self.measure_mode or self.radial_mode) else Qt.ArrowCursor)

    def mouseDoubleClickEvent(self, event):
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
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)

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

            p.setPen(QColor(30, 41, 59) if self.light_ui else QColor(226, 232, 240))
            p.setFont(QFont("Segoe UI", 16, QFont.DemiBold))
            p.drawText(r.adjusted(0, -82, 0, 0), Qt.AlignCenter, "Arrastrá acá tu modelo 3D")

            p.setPen(QColor(37, 99, 235) if self.light_ui else QColor(96, 165, 250))
            p.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
            p.drawText(r.adjusted(0, -24, 0, 0), Qt.AlignCenter, "o hacé clic en este recuadro para buscar un archivo")

            p.setFont(QFont("Segoe UI", 10))
            p.setPen(QColor(100, 116, 139))
            p.drawText(
                r.adjusted(0, 56, 0, 0),
                Qt.AlignCenter,
                "Formatos: .STEP / .STL / .OBJ / .3MF / .GLB / .GLTF / .KN5 / .IGES\n\nEscala real 1:1  •  Vistas ortográficas alineadas  •  Auto-tiling multi-hoja",
            )
            p.end()
            return

        if self._need_fit:
            self.fit_view()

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
                    p.setPen(QPen(QColor(56, 189, 248), 2.2, Qt.SolidLine))
                    p.setBrush(QColor(56, 189, 248, 28))
                    p.drawEllipse(sc, r_px, r_px)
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

        self._draw_hud_overlay(p)
        p.end()


# ---------------------------------------------------------------------------
# Main Application Window
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self, initial_file: Optional[str] = None):
        super().__init__()
        self.setWindowTitle("Cota3D — Planos Técnicos 1:1")
        self.resize(1380, 890)
        self.setAcceptDrops(True)

        if os.path.isfile(LOGO_PNG_PATH):
            self.setWindowIcon(QIcon(LOGO_PNG_PATH))

        self.app_cfg: Dict[str, Any] = load_app_config()
        if "log_level" in self.app_cfg:
            set_log_level(str(self.app_cfg["log_level"]))
        self.title_block: TitleBlockData = title_block_from_dict(self.app_cfg.get("title_block", {}))
        self.ui_light_mode: bool = bool(self.app_cfg.get("ui_light_mode", False))
        self.sidebar_visible: bool = bool(self.app_cfg.get("sidebar_visible", True))
        self.last_dir: str = str(self.app_cfg.get("last_dir", ""))
        self.sections: Dict[str, CollapsibleSection] = {}

        self.model: Optional[LoadedModel] = None
        self.projected_views: Dict[str, ProjectedView] = {}
        self.model_dims: Tuple[float, float, float] = (0.0, 0.0, 0.0)
        self.current_layout: Optional[BlueprintLayout] = None
        self.rot_deg: List[int] = [0, 0, 0]
        self.custom_dims: List[CustomDimension] = []
        self._dims_undo_stack: List[List[CustomDimension]] = []
        self._dims_redo_stack: List[List[CustomDimension]] = []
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

        self._build_ui()
        self._restore_ui_prefs()
        self._apply_ui_theme()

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
        default_views = {"top": True, "front": True, "right": True, "left": False, "bottom": False, "back": False, "iso": True}
        for key, cb in self.chk_views.items():
            d_val = default_views.get(key, False)
            rf.register(cb, f"Vista {cb.text()}", lambda w=cb, v=d_val: w.setChecked(v))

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

    def _save_all_prefs(self):
        self.app_cfg["log_level"] = get_log_level()
        self.app_cfg["title_block"] = dataclasses.asdict(self.title_block)
        self.app_cfg["ui_light_mode"] = self.ui_light_mode
        self.app_cfg["sidebar_visible"] = self.sidebar_visible
        self.app_cfg["last_dir"] = self.last_dir
        self.app_cfg["window_maximized"] = self.isMaximized()
        if not self.isMaximized():
            self.app_cfg["window_size"] = [self.width(), self.height()]
        self.app_cfg["sections_expanded"] = {k: sec.is_expanded() for k, sec in self.sections.items()}
        self.app_cfg["prefs"] = {
            "views": {k: cb.isChecked() for k, cb in self.chk_views.items()},
            "standard": self.cmb_standard.currentIndex(),
            "scale": self.cmb_scale.currentIndex(),
            "paper_name": self.cmb_paper.currentText(),
            "orient": self.cmb_orient.currentIndex(),
            "auto_tile": self.chk_autotile.isChecked(),
            "overlap": float(self.spn_overlap.value()),
            "gap": float(self.spn_gap.value()),
            "sec_axis": self.cmb_sec_axis.currentIndex(),
            "sec_pos": int(self.sld_sec_pos.value()),
            "theme": self.cmb_theme.currentIndex(),
            "grid_step": float(self.spn_grid_step.value()),
            "show_grid": self.chk_grid.isChecked(),
            "show_hidden": self.chk_hidden.isChecked(),
            "show_dims": self.chk_dims.isChecked(),
            "dim_unit": self.cmb_dim_unit.currentIndex(),
            "show_cal": self.chk_cal.isChecked(),
            "show_hud": self.btn_hud.isChecked(),
            "mosaic_mode": self.btn_mode_mosaic.isChecked(),
            "up_axis": self.cmb_up.currentIndex(),
            "units": self.cmb_units.currentIndex(),
            "crease": int(self.sld_crease.value()),
            "line_preset": self.cmb_line_preset.currentIndex(),
            "vis_w": float(self.spn_vis_w.value()),
            "hid_w": float(self.spn_hid_w.value()),
            "dim_w": float(self.spn_dim_w.value()),
            "dim_txt": float(self.spn_dim_txt.value()),
            "cal_x": float(self.spn_cal_x.value()),
            "cal_y": float(self.spn_cal_y.value()),
        }
        save_app_config(self.app_cfg)

    def _restore_ui_prefs(self):
        # Window size / maximized
        ws = self.app_cfg.get("window_size")
        if isinstance(ws, list) and len(ws) == 2:
            self.resize(max(900, int(ws[0])), max(600, int(ws[1])))
        if self.app_cfg.get("window_maximized", False):
            self.showMaximized()

        # Sidebar visibility
        self._apply_sidebar_visibility()

        prefs = self.app_cfg.get("prefs", {})
        if not prefs:
            return
        widgets = [
            *self.chk_views.values(),
            self.cmb_standard, self.cmb_scale, self.cmb_paper, self.cmb_orient,
            self.chk_autotile, self.spn_overlap, self.spn_gap,
            self.cmb_sec_axis, self.sld_sec_pos, self.spn_sec_pct, self.spn_sec_mm,
            self.cmb_theme, self.spn_grid_step, self.chk_grid, self.chk_hidden,
            self.chk_dims, self.cmb_dim_unit, self.chk_cal, self.btn_hud, self.btn_mode_mosaic,
            self.cmb_up, self.cmb_units, self.sld_crease, self.spn_crease,
            self.cmb_line_preset, self.spn_vis_w, self.spn_hid_w,
            self.spn_dim_w, self.spn_dim_txt, self.spn_cal_x, self.spn_cal_y,
        ]
        for w in widgets:
            w.blockSignals(True)
        try:
            saved_views = prefs.get("views", {})
            for k, cb in self.chk_views.items():
                if k in saved_views:
                    cb.setChecked(bool(saved_views[k]))
            self.cmb_standard.setCurrentIndex(int(prefs.get("standard", 0)))
            self.cmb_scale.setCurrentIndex(int(prefs.get("scale", 0)))
            saved_paper = prefs.get("paper_name", "A4")
            p_idx = self.cmb_paper.findText(str(saved_paper))
            self.cmb_paper.setCurrentIndex(p_idx if p_idx >= 0 else self.cmb_paper.findText("A4"))
            self.cmb_orient.setCurrentIndex(int(prefs.get("orient", 0)))
            self.chk_autotile.setChecked(bool(prefs.get("auto_tile", True)))
            self.spn_overlap.setValue(float(prefs.get("overlap", 10.0)))
            self.spn_gap.setValue(float(prefs.get("gap", 18.0)))
            self.cmb_sec_axis.setCurrentIndex(int(prefs.get("sec_axis", 0)))
            sec_pct_v = max(1.0, min(99.0, float(prefs.get("sec_pos", 50))))
            self._sec_ratio = sec_pct_v / 100.0
            self.sld_sec_pos.setValue(int(round(sec_pct_v)))
            self.spn_sec_pct.setValue(sec_pct_v)
            self.cmb_theme.setCurrentIndex(int(prefs.get("theme", 0)))
            self.spn_grid_step.setValue(float(prefs.get("grid_step", 10.0)))
            self.chk_grid.setChecked(bool(prefs.get("show_grid", True)))
            self.chk_hidden.setChecked(bool(prefs.get("show_hidden", True)))
            self.chk_dims.setChecked(bool(prefs.get("show_dims", True)))
            self.cmb_dim_unit.setCurrentIndex(int(prefs.get("dim_unit", 0)))
            self.chk_cal.setChecked(bool(prefs.get("show_cal", True)))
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

    def closeEvent(self, event):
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

        # Direct Native Print Button
        self.btn_print = QPushButton("Imprimir")
        self.btn_print.setEnabled(False)
        self.btn_print.setShortcut("Ctrl+P")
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

        self.btn_about = QPushButton("?")
        self.btn_about.setObjectName("iconTopBtn")
        self.btn_about.setFixedSize(28, 28)
        self.btn_about.setCursor(Qt.PointingHandCursor)
        self.btn_about.setToolTip("Ayuda, atajos y Acerca de Cota3D")
        self.btn_about.clicked.connect(self._on_about)
        top_bar.addWidget(self.btn_about)

        root_lay.addWidget(toolbar_frame)

        # --- Main Workspace: [Edge Expand Strip] | [Collapsible Sidebar] | [Preview] ---
        body_row = QHBoxLayout()
        body_row.setContentsMargins(0, 0, 0, 0)
        body_row.setSpacing(0)
        root_lay.addLayout(body_row, 1)

        # Slim edge handle built into left border (visible when sidebar is collapsed)
        self.btn_edge_expand = QPushButton("›")
        self.btn_edge_expand.setObjectName("edgeExpandBtn")
        self.btn_edge_expand.setFixedWidth(18)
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
        lbl_sb = QLabel("PROPIEDADES")
        lbl_sb.setStyleSheet("font-size: 11px; font-weight: 700; letter-spacing: 0.8px; color: #7c8594;")
        sb_hdr_lay.addWidget(lbl_sb, 1)

        self.btn_collapse_sb = QPushButton("‹")
        self.btn_collapse_sb.setObjectName("flatBtn")
        self.btn_collapse_sb.setFixedSize(26, 24)
        self.btn_collapse_sb.setShortcut("Ctrl+B")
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
        ]
        for key, label, checked, r, c in view_defs:
            cb = QCheckBox(label)
            cb.setChecked(checked)
            cb.stateChanged.connect(self._schedule_projection)
            self.chk_views[key] = cb
            lay_views.addWidget(cb, r, c)

        lay_views.addWidget(QLabel("Norma:"), 4, 0)
        self.cmb_standard = QComboBox()
        self.cmb_standard.addItems(["ISO (1er Diedro / IRAM)", "ANSI (3er Diedro)"])
        self.cmb_standard.currentIndexChanged.connect(self._rebuild_layout_only)
        lay_views.addWidget(self.cmb_standard, 4, 1)
        sec_views.content_layout.addLayout(lay_views)

        # 3) Model Rotation (Collapsible)
        sec_rot = self._add_section(ctrl_lay, "rotation", "Rotación del Modelo (±90°)", default_expanded=False)
        lay_rot = QGridLayout()
        self.lbl_rot_vals: List[QLabel] = []
        for axis_i, axis_name in enumerate(("Eje X:", "Eje Y:", "Eje Z:")):
            lay_rot.addWidget(QLabel(axis_name), axis_i, 0)
            btn_m = QPushButton("-90°")
            btn_m.setFixedWidth(52)
            btn_m.clicked.connect(lambda _=False, a=axis_i: self._rotate_axis(a, -90))
            lay_rot.addWidget(btn_m, axis_i, 1)

            lbl_v = QLabel("0°")
            lbl_v.setAlignment(Qt.AlignCenter)
            lbl_v.setStyleSheet("font-weight: 600;")
            self.lbl_rot_vals.append(lbl_v)
            lay_rot.addWidget(lbl_v, axis_i, 2)

            btn_p = QPushButton("+90°")
            btn_p.setFixedWidth(52)
            btn_p.clicked.connect(lambda _=False, a=axis_i: self._rotate_axis(a, 90))
            lay_rot.addWidget(btn_p, axis_i, 3)

        btn_rot_reset = QPushButton("↺ Resetear rotación (0°)")
        btn_rot_reset.clicked.connect(self._reset_rotation)
        lay_rot.addWidget(btn_rot_reset, 3, 0, 1, 4)
        sec_rot.content_layout.addLayout(lay_rot)

        # 4) Cross-Section / Cut Plane (Collapsible)
        sec_cut = self._add_section(ctrl_lay, "section", "Corte / Sección (A-A)", default_expanded=False)
        lay_sec = QGridLayout()
        self.chk_section = QCheckBox("Activar Corte A-A")
        self.chk_section.setChecked(False)
        self.chk_section.stateChanged.connect(self._on_section_changed)
        lay_sec.addWidget(self.chk_section, 0, 0, 1, 2)

        lay_sec.addWidget(QLabel("Plano:"), 1, 0)
        self.cmb_sec_axis = QComboBox()
        self.cmb_sec_axis.addItems(["Plano Z (Horizontal)", "Plano X (Transversal)", "Plano Y (Longitudinal)"])
        self.cmb_sec_axis.currentIndexChanged.connect(self._on_section_changed)
        lay_sec.addWidget(self.cmb_sec_axis, 1, 1)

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

        row_sec_pos = QHBoxLayout()
        row_sec_pos.setSpacing(6)
        row_sec_pos.addWidget(self.lbl_sec_pos)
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

        lay_page.addWidget(QLabel("Escala:"), 0, 0)
        self.cmb_scale = QComboBox()
        self.cmb_scale.addItems([
            "1:1 (Real)", "1:2 (50%)", "1:5 (20%)", "1:10 (10%)", "1:20 (5%)",
            "2:1 (200%)", "Ajustar a 1 hoja",
        ])
        self.cmb_scale.currentIndexChanged.connect(self._rebuild_layout_only)
        lay_page.addWidget(self.cmb_scale, 0, 1)

        lay_page.addWidget(QLabel("Papel:"), 1, 0)
        self.cmb_paper = QComboBox()
        self.cmb_paper.addItems(list(PAPER_SIZES_MM.keys()))
        self.cmb_paper.setCurrentText("A4")
        self.cmb_paper.currentIndexChanged.connect(self._rebuild_layout_only)
        lay_page.addWidget(self.cmb_paper, 1, 1)

        lay_page.addWidget(QLabel("Orientación:"), 2, 0)
        self.cmb_orient = QComboBox()
        self.cmb_orient.addItems(["Auto", "Vertical", "Horizontal"])
        self.cmb_orient.currentIndexChanged.connect(self._rebuild_layout_only)
        lay_page.addWidget(self.cmb_orient, 2, 1)

        self.chk_autotile = QCheckBox("Auto-tiling multi-hoja")
        self.chk_autotile.setChecked(True)
        self.chk_autotile.stateChanged.connect(self._rebuild_layout_only)
        lay_page.addWidget(self.chk_autotile, 3, 0, 1, 2)

        lay_page.addWidget(QLabel("Solape (mm):"), 4, 0)
        self.spn_overlap = QDoubleSpinBox()
        self.spn_overlap.setRange(0.0, 30.0)
        self.spn_overlap.setValue(10.0)
        self.spn_overlap.setSingleStep(2.0)
        self.spn_overlap.valueChanged.connect(self._rebuild_layout_only)
        lay_page.addWidget(self.spn_overlap, 4, 1)

        lay_page.addWidget(QLabel("Separación vistas:"), 5, 0)
        self.spn_gap = QDoubleSpinBox()
        self.spn_gap.setRange(8.0, 60.0)
        self.spn_gap.setValue(18.0)
        self.spn_gap.setSingleStep(2.0)
        self.spn_gap.valueChanged.connect(self._rebuild_layout_only)
        lay_page.addWidget(self.spn_gap, 5, 1)

        lay_page.addWidget(QLabel("Calib. impresora X:"), 6, 0)
        self.spn_cal_x = QDoubleSpinBox()
        self.spn_cal_x.setRange(90.0, 110.0)
        self.spn_cal_x.setDecimals(2)
        self.spn_cal_x.setSingleStep(0.1)
        self.spn_cal_x.setSuffix(" %")
        self.spn_cal_x.setValue(100.0)
        lay_page.addWidget(self.spn_cal_x, 6, 1)

        lay_page.addWidget(QLabel("Calib. impresora Y:"), 7, 0)
        self.spn_cal_y = QDoubleSpinBox()
        self.spn_cal_y.setRange(90.0, 110.0)
        self.spn_cal_y.setDecimals(2)
        self.spn_cal_y.setSingleStep(0.1)
        self.spn_cal_y.setSuffix(" %")
        self.spn_cal_y.setValue(100.0)
        lay_page.addWidget(self.spn_cal_y, 7, 1)

        btn_cal_help = QPushButton("Calibrar con regla (50 mm)...")
        btn_cal_help.clicked.connect(self._on_calibrate_printer)
        lay_page.addWidget(btn_cal_help, 8, 0, 1, 2)
        sec_page.content_layout.addLayout(lay_page)

        # 6) Title Block IRAM 4508 (Collapsible)
        sec_tb = self._add_section(ctrl_lay, "title_block", "Rótulo Técnico (IRAM 4508)", default_expanded=False)
        lay_tb = QGridLayout()
        lay_tb.addWidget(QLabel("Formato:"), 0, 0)
        self.cmb_tb_style = QComboBox()
        self.cmb_tb_style.addItems(["Compacto (14 mm)", "Técnico IRAM (22 mm)"])
        self.cmb_tb_style.setCurrentIndex(1 if self.title_block.style == "iram" else 0)
        self.cmb_tb_style.currentIndexChanged.connect(self._on_tb_style_changed)
        lay_tb.addWidget(self.cmb_tb_style, 0, 1)

        self.btn_edit_tb = QPushButton("✏️ Editar datos del rótulo...")
        self.btn_edit_tb.clicked.connect(self._on_edit_title_block)
        lay_tb.addWidget(self.btn_edit_tb, 1, 0, 1, 2)
        sec_tb.content_layout.addLayout(lay_tb)

        # 7) Line Weights IRAM 4502 (Collapsible)
        sec_lines = self._add_section(ctrl_lay, "lines", "Grosores Técnicos (IRAM 4502)", default_expanded=False)
        lay_lines = QGridLayout()

        lay_lines.addWidget(QLabel("Preset:"), 0, 0)
        self.cmb_line_preset = QComboBox()
        self.cmb_line_preset.addItems([
            "Estándar IRAM (0.35 / 0.18 / 0.22)",
            "Fino técnico (0.25 / 0.13 / 0.15)",
            "Grueso / Póster (0.50 / 0.25 / 0.30)",
            "Personalizado",
        ])
        self.cmb_line_preset.currentIndexChanged.connect(self._on_line_preset_changed)
        lay_lines.addWidget(self.cmb_line_preset, 0, 1)

        lay_lines.addWidget(QLabel("Aristas visibles (mm):"), 1, 0)
        self.spn_vis_w = QDoubleSpinBox()
        self.spn_vis_w.setRange(0.10, 1.20)
        self.spn_vis_w.setSingleStep(0.05)
        self.spn_vis_w.setValue(0.35)
        self.spn_vis_w.valueChanged.connect(self._on_manual_line_changed)
        lay_lines.addWidget(self.spn_vis_w, 1, 1)

        lay_lines.addWidget(QLabel("Aristas ocultas (mm):"), 2, 0)
        self.spn_hid_w = QDoubleSpinBox()
        self.spn_hid_w.setRange(0.08, 0.80)
        self.spn_hid_w.setSingleStep(0.03)
        self.spn_hid_w.setValue(0.18)
        self.spn_hid_w.valueChanged.connect(self._on_manual_line_changed)
        lay_lines.addWidget(self.spn_hid_w, 2, 1)

        lay_lines.addWidget(QLabel("Líneas de cota (mm):"), 3, 0)
        self.spn_dim_w = QDoubleSpinBox()
        self.spn_dim_w.setRange(0.08, 0.80)
        self.spn_dim_w.setSingleStep(0.04)
        self.spn_dim_w.setValue(0.22)
        self.spn_dim_w.valueChanged.connect(self._on_manual_line_changed)
        lay_lines.addWidget(self.spn_dim_w, 3, 1)

        lay_lines.addWidget(QLabel("Texto cotas (mm):"), 4, 0)
        self.spn_dim_txt = QDoubleSpinBox()
        self.spn_dim_txt.setRange(1.5, 6.0)
        self.spn_dim_txt.setSingleStep(0.2)
        self.spn_dim_txt.setValue(2.6)
        self.spn_dim_txt.valueChanged.connect(self._rebuild_layout_only)
        lay_lines.addWidget(self.spn_dim_txt, 4, 1)
        sec_lines.content_layout.addLayout(lay_lines)

        # 8) Style, Adjustable Grid & Geometry (Collapsible)
        sec_style = self._add_section(ctrl_lay, "style", "Estilo, Grilla y Geometría", default_expanded=True)
        lay_style = QGridLayout()

        lay_style.addWidget(QLabel("Tema plano:"), 0, 0)
        self.cmb_theme = QComboBox()
        self.cmb_theme.addItems(["Blanco Técnico (impresión)", "Blueprint Clásico (azul)", "CAD Oscuro"])
        self.cmb_theme.currentIndexChanged.connect(self._rebuild_layout_only)
        lay_style.addWidget(self.cmb_theme, 0, 1)

        self.chk_hidden = QCheckBox("Líneas ocultas punteadas")
        self.chk_hidden.setChecked(True)
        self.chk_hidden.stateChanged.connect(self._schedule_projection)
        lay_style.addWidget(self.chk_hidden, 1, 0, 1, 2)

        self.chk_grid = QCheckBox("Grilla técnica (mm):")
        self.chk_grid.setChecked(True)
        self.chk_grid.stateChanged.connect(self._rebuild_layout_only)
        lay_style.addWidget(self.chk_grid, 2, 0)

        self.spn_grid_step = QDoubleSpinBox()
        self.spn_grid_step.setRange(1.0, 100.0)
        self.spn_grid_step.setSingleStep(5.0)
        self.spn_grid_step.setValue(10.0)
        self.spn_grid_step.setSuffix(" mm")
        self.spn_grid_step.valueChanged.connect(self._rebuild_layout_only)
        lay_style.addWidget(self.spn_grid_step, 2, 1)

        self.chk_dims = QCheckBox("Cotas generales automáticas")
        self.chk_dims.setChecked(True)
        self.chk_dims.stateChanged.connect(self._rebuild_layout_only)
        lay_style.addWidget(self.chk_dims, 3, 0, 1, 2)

        lay_style.addWidget(QLabel("Unidad de cotas:"), 4, 0)
        self.cmb_dim_unit = QComboBox()
        self.cmb_dim_unit.addItems(["Milímetros (mm)", "Centímetros (cm)", "Metros (m)", "Pulgadas (in)"])
        self.cmb_dim_unit.setToolTip("Unidad de visualización para todas las cotas del plano (automáticas, lineales, Ø y R).")
        self.cmb_dim_unit.currentIndexChanged.connect(self._on_dim_unit_changed)
        lay_style.addWidget(self.cmb_dim_unit, 4, 1)

        self.chk_cal = QCheckBox("Barra calibración 50 mm (Hoja A1)")
        self.chk_cal.setChecked(True)
        self.chk_cal.stateChanged.connect(self._rebuild_layout_only)
        lay_style.addWidget(self.chk_cal, 5, 0, 1, 2)

        lay_style.addWidget(QLabel("Eje vertical:"), 6, 0)
        self.cmb_up = QComboBox()
        self.cmb_up.addItems(["Z-up (CAD / Impresión 3D)", "Y-up (Blender / OBJ)"])
        self.cmb_up.currentIndexChanged.connect(self._schedule_projection)
        lay_style.addWidget(self.cmb_up, 6, 1)

        lay_style.addWidget(QLabel("Unidades archivo:"), 7, 0)
        self.cmb_units = QComboBox()
        self.cmb_units.addItems(["Milímetros (mm)", "Centímetros (cm)", "Metros (m)", "Pulgadas (in)"])
        self.cmb_units.setToolTip("Unidad original en la que fue guardado el archivo 3D (para convertirlo a escala real 1:1 en mm).")
        self.cmb_units.currentIndexChanged.connect(self._schedule_projection)
        lay_style.addWidget(self.cmb_units, 7, 1)

        self.lbl_crease = QLabel("Ángulo aristas malla:")
        lay_style.addWidget(self.lbl_crease, 8, 0)
        self.spn_crease = QSpinBox()
        self.spn_crease.setRange(5, 60)
        self.spn_crease.setSuffix("°")
        self.spn_crease.setValue(25)
        self.spn_crease.setKeyboardTracking(False)
        self.spn_crease.setToolTip("Ángulo umbral de aristas en mallas STL/OBJ/KN5 (5°–60°)")
        self.spn_crease.valueChanged.connect(self._on_crease_spin_changed)
        lay_style.addWidget(self.spn_crease, 8, 1)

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

        # --- Right Preview Panel ---
        right_widget = QWidget()
        right_lay = QVBoxLayout(right_widget)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(0)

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

        self.btn_cotas_panel = QPushButton("Cotas (0)")
        self.btn_cotas_panel.setObjectName("flatBtn")
        self.btn_cotas_panel.setCheckable(True)
        self.btn_cotas_panel.setChecked(False)
        self.btn_cotas_panel.setToolTip("Mostrar u ocultar el panel derecho de cotas manuales")
        self.btn_cotas_panel.toggled.connect(self._on_toggle_cotas_panel)
        nav_bar.addWidget(self.btn_cotas_panel)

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

        self.canvas = BlueprintCanvas()
        self.canvas.measurement_added.connect(self._on_measurement_added)
        self.canvas.measurement_drag_started.connect(self._on_measurement_drag_started)
        self.canvas.measurements_changed.connect(self._on_measurements_changed)
        self.canvas.open_file_requested.connect(self._on_open_dialog)
        right_lay.addWidget(self.canvas, 1)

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
        lbl_ch = QLabel("COTAS MANUALES")
        lbl_ch.setStyleSheet("font-size: 11px; font-weight: 700; letter-spacing: 0.8px; color: #7c8594;")
        cotas_hdr_lay.addWidget(lbl_ch, 1)
        btn_close_cotas = QPushButton("›")
        btn_close_cotas.setObjectName("flatBtn")
        btn_close_cotas.setFixedSize(26, 24)
        btn_close_cotas.clicked.connect(lambda: self.btn_cotas_panel.setChecked(False))
        cotas_hdr_lay.addWidget(btn_close_cotas)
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
        self.btn_undo_c.setToolTip("Deshacer último cambio de cota (Ctrl+Z)")
        self.btn_undo_c.setEnabled(False)
        self.btn_undo_c.clicked.connect(self._on_undo_dim)
        self.btn_redo_c = QPushButton("↷ Rehacer")
        self.btn_redo_c.setToolTip("Rehacer cambio de cota (Ctrl+Y)")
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

        # Global Undo/Redo shortcuts for custom dimensions + Delete (Supr) in list
        self.sc_undo = QShortcut(QKeySequence("Ctrl+Z"), self)
        self.sc_undo.activated.connect(self._on_undo_dim)
        self.sc_redo = QShortcut(QKeySequence("Ctrl+Y"), self)
        self.sc_redo.activated.connect(self._on_redo_dim)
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
        self._apply_ui_theme()
        self._save_all_prefs()

    def _apply_ui_theme(self):
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(LIGHT_QSS if self.ui_light_mode else DARK_QSS)
        self.btn_ui_theme.setText("☾" if self.ui_light_mode else "☀")
        self.btn_ui_theme.setToolTip("Cambiar a modo oscuro" if self.ui_light_mode else "Cambiar a modo claro")
        self.canvas.set_light_ui(self.ui_light_mode)
        self.progress_bar.set_light_ui(self.ui_light_mode)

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
        return format_dim_value(cd.dist_mm, u, pref)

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
        self.btn_cotas_panel.setText(f"Cotas ({len(self.custom_dims)})")

    def _snapshot_dims(self) -> List[CustomDimension]:
        return [dataclasses.replace(cd) for cd in self.custom_dims]

    def _update_dim_undo_buttons(self):
        if hasattr(self, "btn_undo_c"):
            self.btn_undo_c.setEnabled(bool(self._dims_undo_stack))
        if hasattr(self, "btn_redo_c"):
            self.btn_redo_c.setEnabled(bool(self._dims_redo_stack))

    def _push_dims_undo(self, snapshot: Optional[List[CustomDimension]] = None):
        snap = snapshot if snapshot is not None else self._snapshot_dims()
        self._dims_undo_stack.append(snap)
        if len(self._dims_undo_stack) > 50:
            self._dims_undo_stack.pop(0)
        self._dims_redo_stack.clear()
        self._update_dim_undo_buttons()

    def _on_undo_dim(self):
        if not self._dims_undo_stack:
            return
        self._dims_redo_stack.append(self._snapshot_dims())
        self.custom_dims = self._dims_undo_stack.pop()
        self._refresh_cotas_list()
        self._rebuild_layout_only(reset_view=False)
        self._update_dim_undo_buttons()
        self._set_status(f"Deshacer cota aplicado ({len(self._dims_undo_stack)} paso/s restantes).")

    def _on_redo_dim(self):
        if not self._dims_redo_stack:
            return
        self._dims_undo_stack.append(self._snapshot_dims())
        self.custom_dims = self._dims_redo_stack.pop()
        self._refresh_cotas_list()
        self._rebuild_layout_only(reset_view=False)
        self._update_dim_undo_buttons()
        self._set_status("Rehacer cota aplicado.")

    def _on_cota_item_toggled(self, item: QListWidgetItem):
        idx = item.data(Qt.UserRole)
        if 0 <= idx < len(self.custom_dims):
            new_vis = (item.checkState() == Qt.Checked)
            if self.custom_dims[idx].visible != new_vis:
                self._push_dims_undo()
                self.custom_dims[idx].visible = new_vis
                self._rebuild_layout_only(reset_view=False)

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
                self._rebuild_layout_only(reset_view=False)

    def _on_delete_selected_cota(self):
        row = self.list_cotas.currentRow()
        if not (0 <= row < len(self.custom_dims)):
            return
        self._push_dims_undo()
        self.custom_dims.pop(row)
        self._refresh_cotas_list()
        self._rebuild_layout_only(reset_view=False)
        self._set_status("Cota eliminada (Ctrl+Z para deshacer).")

    def _on_measure_toggled(self, checked: bool):
        if checked and self.btn_radial.isChecked():
            self.btn_radial.blockSignals(True)
            self.btn_radial.setChecked(False)
            self.btn_radial.blockSignals(False)
        self.canvas.set_measure_mode(checked)
        if checked:
            self._set_status("Acotar: Clic 1 (P1) → Clic 2 (P2) → Clic 3 (ubicar cota). Ctrl=imán, Shift=0°/90°, Esc=cancelar, Ctrl+Z=deshacer.")
        else:
            self._set_status("Regla lineal desactivada.")

    def _on_radial_toggled(self, checked: bool):
        if checked and self.btn_measure.isChecked():
            self.btn_measure.blockSignals(True)
            self.btn_measure.setChecked(False)
            self.btn_measure.blockSignals(False)
        self.canvas.set_radial_mode(checked)
        if checked:
            self._set_status("Acotar Ø / R (IRAM 4513): Clic 1 sobre círculo o arco → Clic 2 para ubicar (Clic der. Ø↔R, Esc=cancelar, Ctrl+Z=deshacer).")
        else:
            self._set_status("Herramienta Ø / R desactivada.")

    def _on_measurement_drag_started(self):
        self._pending_drag_snapshot = self._snapshot_dims()

    def _on_measurements_changed(self):
        if self._pending_drag_snapshot is not None:
            self._push_dims_undo(self._pending_drag_snapshot)
            self._pending_drag_snapshot = None
        self._refresh_cotas_list()
        self._set_status("Cota actualizada (Ctrl+Z para deshacer).")

    def _on_measurement_added(self, cd: CustomDimension):
        self._push_dims_undo()
        self.custom_dims.append(cd)
        self._refresh_cotas_list()
        if not self.btn_cotas_panel.isChecked():
            self.btn_cotas_panel.setChecked(True)
        self._rebuild_layout_only(reset_view=False)
        self._set_status(f"Cota agregada: {self._dim_default_text(cd)} ({len(self.custom_dims)} cota/s manuales).")

    def _on_clear_measurements(self):
        if not self.custom_dims:
            return
        self._push_dims_undo()
        self.custom_dims.clear()
        self._refresh_cotas_list()
        self._rebuild_layout_only(reset_view=False)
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
        self._schedule_projection()

    def _reset_rotation(self):
        self.rot_deg = [0, 0, 0]
        for lbl in self.lbl_rot_vals:
            lbl.setText("0°")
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

    def _on_section_slider_changed(self, val: int):
        self._sec_ratio = max(0.01, min(0.99, val / 100.0))
        self._update_section_label()
        if self.chk_section.isChecked():
            self._refresh_section_view()

    def _on_section_pct_changed(self, val: float):
        self._sec_ratio = max(0.01, min(0.99, val / 100.0))
        self._update_section_label()
        if self.chk_section.isChecked():
            self._refresh_section_view()

    def _on_section_mm_changed(self, val: float):
        ax = self._section_axis_letter()
        ax_i = {"X": 0, "Y": 1, "Z": 2}[ax]
        span = self.model_dims[ax_i] if self.model_dims[ax_i] > 0 else 0.0
        if span > 0:
            self._sec_ratio = max(0.01, min(0.99, val / span))
            self._update_section_label()
            if self.chk_section.isChecked():
                self._refresh_section_view()

    def _on_section_changed(self):
        self._update_section_label()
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
        self.btn_print.setEnabled(has_views)
        self.btn_export.setEnabled(has_views)
        self._set_status("Operación cancelada (Esc).")
        log_event("INFO", "Operación cancelada por el usuario.")

    def _on_escape_pressed(self):
        if self._is_operation_running():
            self._cancel_active_operation()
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

    def _on_open_dialog(self):
        filt = (
            "Modelos 3D ("
            "*.step *.STEP *.stp *.STP *.stl *.STL *.obj *.OBJ *.3mf *.3MF "
            "*.glb *.GLB *.gltf *.GLTF *.kn5 *.KN5 *.iges *.IGES *.igs *.IGS *.brep *.BREP"
            ");;Todos (*.*)"
        )
        start_dir = self.last_dir if self.last_dir and os.path.isdir(self.last_dir) else ""
        path, _ = QFileDialog.getOpenFileName(self, "Abrir Modelo 3D", start_dir, filt)
        if path:
            self.open_file(path)

    def open_file(self, filepath: str):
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
            self._set_status(f"Deteniendo tarea anterior para abrir {os.path.basename(filepath)}... (Esc para cancelar)")
            self.progress_bar.setRange(0, 0)
            self.progress_bar.show()
            self.btn_cancel_op.show()
            self.btn_open.setEnabled(False)
            self.btn_print.setEnabled(False)
            self.btn_export.setEnabled(False)
            return

        self._launch_open_file(filepath)

    def _launch_open_file(self, filepath: str):
        self._pending_open_path = None
        self._load_req_id += 1
        req_id = self._load_req_id

        self._set_status(f"Cargando {os.path.basename(filepath)}... (Esc para cancelar)")
        self.progress_bar.setRange(0, 0)  # Animated pulsing indeterminate bar
        self.progress_bar.show()
        self.btn_cancel_op.show()
        self.btn_open.setEnabled(False)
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
        if req_id != self._load_req_id:
            return

        self._current_load_worker = None
        self.btn_open.setEnabled(True)
        self.model = model
        self._just_loaded_model = True
        self._auto_fit_guard_msg = ""
        self._view_cache.clear()
        self._cached_dims.clear()
        self.custom_dims.clear()
        self._dims_undo_stack.clear()
        self._dims_redo_stack.clear()
        self._pending_drag_snapshot = None
        self._update_dim_undo_buttons()
        self._refresh_cotas_list()
        self.rot_deg = [0, 0, 0]
        for lbl in self.lbl_rot_vals:
            lbl.setText("0°")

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

        self._start_projection()

    def _on_load_error(self, req_id: int, msg: str):
        if req_id != self._load_req_id:
            return
        self._current_load_worker = None
        self._hide_progress_ui()
        self.btn_open.setEnabled(True)
        has_views = bool(self.projected_views)
        self.btn_print.setEnabled(has_views)
        self.btn_export.setEnabled(has_views)
        log_event("LOAD_ERROR", msg)
        self._set_status("Error al cargar el archivo.")
        QMessageBox.critical(self, "Error de carga", msg[:1200])

    def _on_part_toggled(self, item: QListWidgetItem):
        if self.model is None:
            return
        idx = item.data(Qt.UserRole)
        if 0 <= idx < len(self.model.parts):
            self.model.parts[idx].enabled = (item.checkState() == Qt.Checked)
            self._schedule_projection()

    def _set_all_parts(self, enabled: bool):
        if self.model is None:
            return
        self.list_parts.blockSignals(True)
        for i in range(self.list_parts.count()):
            item = self.list_parts.item(i)
            item.setCheckState(Qt.Checked if enabled else Qt.Unchecked)
            self.model.parts[i].enabled = enabled
        self.list_parts.blockSignals(False)
        self._schedule_projection()

    def _on_crease_changed(self, val: int):
        self.spn_crease.blockSignals(True)
        self.spn_crease.setValue(val)
        self.spn_crease.blockSignals(False)
        self._schedule_projection()

    def _on_crease_spin_changed(self, val: int):
        self.sld_crease.blockSignals(True)
        self.sld_crease.setValue(val)
        self.sld_crease.blockSignals(False)
        self._schedule_projection()

    def _schedule_projection(self):
        if self.model is None:
            return
        self._proj_debounce.start()

    def _start_projection(self):
        if self.model is None:
            return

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
        if req_id != self._proj_req_id:
            return

        self._current_proj_worker = None
        self.progress_bar.setValue(self.progress_bar.maximum())
        self.btn_cancel_op.hide()
        QTimer.singleShot(350, lambda r=req_id: self._hide_progress_if_proj_req(r))

        prefix = self._pending_cache_prefix
        self._cached_dims[prefix] = dims
        for vn, pv in new_views.items():
            self._view_cache[(*prefix, vn)] = pv

        first_render = not bool(self.projected_views)
        self.projected_views = {
            vn: self._view_cache[(*prefix, vn)]
            for vn in self._pending_views_req
            if (*prefix, vn) in self._view_cache
        }
        self.model_dims = dims
        self.lbl_dims.setText(f"Dimensiones: {dims[0]:.2f} × {dims[1]:.2f} × {dims[2]:.2f} mm")
        self._update_section_label()
        if self.chk_section.isChecked():
            self._refresh_section_view()
        else:
            self._rebuild_layout_only(reset_view=first_render)
        has_views = bool(self.projected_views)
        self.btn_print.setEnabled(has_views)
        self.btn_export.setEnabled(has_views)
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
        )

    def _rebuild_layout_only(self, reset_view: bool = False):
        if self.model is None or not self.projected_views:
            self.current_layout = None
            self.canvas.set_blueprint(None, self._read_config(), "", reset_view=True)
            self.lbl_sheets_badge.hide()
            self._refresh_metadata_hud()
            return

        prev_layout = self.current_layout
        cfg = self._read_config()
        layout_data = compute_layout(self.projected_views, cfg, self.model_dims)
        if self._just_loaded_model:
            self._just_loaded_model = False
            if cfg.scale > 0.0 and len(layout_data.tiles) > 20:
                orig_n = len(layout_data.tiles)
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

    def _on_mosaic_toggled(self, checked: bool):
        self.btn_mode_mosaic.setText("Vista: Mosaico" if checked else "Vista: Hoja individual")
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

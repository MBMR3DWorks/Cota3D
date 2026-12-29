"""
dialogs.py — Secondary UI widgets, Preferences, Shortcuts, Search, Title Block, About, and Progress dialogs.
"""

from __future__ import annotations

import copy
import datetime
import json
import os
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QDate, QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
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
    QHeaderView,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabBar,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from i18n_ui_full import translate_text, translate_widget_tree
from layout import CustomDimension, PAPER_SIZES_MM, TitleBlockData, format_dim_value
from updater import (
    GITHUB_API_LATEST_URL,
    GITHUB_RELEASES_URL,
    UpdateCheckWorker,
    UpdateDownloadWorker,
    UpdateInfo,
    prepare_and_launch_install,
)

_ORPHAN_UPD_WORKERS: set = set()
from theme import (
    APP_SETTINGS_DEFAULTS,
    APP_VERSION,
    FACTORY_PREFS,
    HOTKEY_DEFS,
    _strip_accents,
    normalize_app_settings,
)


def _app_mod():
    """Resolve app module whether launched as __main__ or imported as app."""
    return sys.modules.get("app") or sys.modules.get("__main__")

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

        self.cmb_gen_tol = QComboBox()
        self.cmb_gen_tol.setEditable(True)
        self.cmb_gen_tol.addItems([
            "",
            "ISO 2768-m",
            "ISO 2768-f",
            "ISO 2768-c",
            "IRAM 4513",
            "ASME Y14.5",
        ])
        self.cmb_gen_tol.setCurrentText(getattr(tb, "general_tolerance", "") or "")
        form.addRow("Tolerancia general:", self.cmb_gen_tol)

        self._density_presets = [
            ("No mostrar", 0.0),
            ("PLA (1.24 g/cm³)", 1.24),
            ("PETG (1.27 g/cm³)", 1.27),
            ("ABS (1.04 g/cm³)", 1.04),
            ("Aluminio 6061 (2.70 g/cm³)", 2.70),
            ("Acero 1045 (7.85 g/cm³)", 7.85),
            ("Acero Inox 304 (8.00 g/cm³)", 8.00),
            ("Latón (8.50 g/cm³)", 8.50),
        ]
        self.cmb_density = QComboBox()
        for lbl_d, _val_d in self._density_presets:
            self.cmb_density.addItem(lbl_d)
        cur_d = float(getattr(tb, "material_density", 0.0) or 0.0)
        best_di = 0
        for di, (_, vd) in enumerate(self._density_presets):
            if abs(vd - cur_d) < 0.02:
                best_di = di
                break
        self.cmb_density.setCurrentIndex(best_di)
        form.addRow("Masa estimada (material):", self.cmb_density)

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
        from i18n_ui_full import translate_widget_tree
        _p_lang = getattr(parent, "app_settings", {}).get("language", "en") if parent is not None else "en"
        translate_widget_tree(self, _p_lang)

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
            general_tolerance=self.cmb_gen_tol.currentText().strip(),
            material_density=self._density_presets[max(0, self.cmb_density.currentIndex())][1],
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
        from i18n_ui_full import translate_widget_tree
        _p_lang = getattr(parent, "app_settings", {}).get("language", "en") if parent is not None else "en"
        translate_widget_tree(self, _p_lang)

    def _update_preview(self):
        fx, fy = self.get_factors()
        import i18n_pt_extra as _pt
        txt = f"Compensación resultante:  X = {fx:.2f}%   |   Y = {fy:.2f}%"
        self.lbl_preview.setText(_pt.pt_ui(txt) if _pt.ACTIVE else txt)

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
        if getattr(cd, "kind", "linear") in ("angle", "note"):
            self.cmb_unit.setEnabled(False)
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
        from i18n_ui_full import translate_widget_tree
        _p_lang = getattr(parent, "app_settings", {}).get("language", "en") if parent is not None else "en"
        translate_widget_tree(self, _p_lang)

    def _update_preview(self):
        k = getattr(self.cd, "kind", "linear")
        if k == "angle":
            self.lbl_preview.setText(f"∠ {self.cd.dist_mm:.1f}°")
            return
        if k == "note":
            self.lbl_preview.setText(self.cd.label.strip() or "Nota")
            return
        u = self._UNIT_VALUES[self.cmb_unit.currentIndex()] or self.global_unit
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
        from i18n_ui_full import translate_widget_tree
        _p_lang = getattr(parent, "app_settings", {}).get("language", "en") if parent is not None else "en"
        translate_widget_tree(self, _p_lang)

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
        from i18n_ui_full import translate_widget_tree
        _p_lang = getattr(parent, "app_settings", {}).get("language", "en") if parent is not None else "en"
        translate_widget_tree(self, _p_lang)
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
        from i18n import LANGUAGE_CHOICES
        for _lcode, _llabel in LANGUAGE_CHOICES:
            self.cmb_lang.addItem(_llabel, _lcode)
        fl0.addRow("Idioma / Language:", self.cmb_lang)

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
        self.chk_check_updates = QCheckBox("Buscar actualizaciones automáticamente al iniciar")
        for cb in (
            self.chk_remember_win,
            self.chk_remember_dir,
            self.chk_confirm_close,
            self.chk_confirm_reset,
            self.chk_check_updates,
        ):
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
        self.btn_open_autosave_dir.clicked.connect(lambda: (os.makedirs(_app_mod().AUTOSAVE_DIR, exist_ok=True), QDesktopServices.openUrl(QUrl.fromLocalFile(_app_mod().AUTOSAVE_DIR))))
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
        from i18n_ui_full import translate_widget_tree
        _cur_lang = self.cmb_lang.currentData() or "en"
        translate_widget_tree(self, _cur_lang)
        self.cmb_lang.currentIndexChanged.connect(
            lambda _=0: translate_widget_tree(self, self.cmb_lang.currentData() or "en")
        )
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
        self.chk_check_updates.setChecked(s["check_updates_on_startup"])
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

        self._set_combo_data(self.cmb_log_level, _app_mod().get_log_level())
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
            "check_updates_on_startup": self.chk_check_updates.isChecked(),
            "skipped_update_version": str(getattr(self._main, "app_settings", {}).get("skipped_update_version", "")),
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
            self.chk_check_updates.setChecked(d["check_updates_on_startup"])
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
        _lg = self.cmb_lang.currentData() or "en"
        for r, (aid, cat, label, cur_s, dseq) in enumerate(rows):
            it_cat = QTableWidgetItem(translate_text(cat, _lg))
            it_act = QTableWidgetItem(translate_text(label, _lg))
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
        appm = _app_mod()
        has_log = os.path.isfile(appm.LOG_PATH) and appm.get_log_level() != "OFF"
        self.btn_open_log.setEnabled(has_log or os.path.isfile(appm.LOG_PATH))
        self.btn_open_log.setToolTip(f"Archivo de sesión actual: {appm.LOG_PATH}")
        self.btn_open_logs_dir.setToolTip(f"Abrir carpeta de registros: {appm.LOG_DIR}")

    def _on_open_logs_dir(self):
        log_dir = _app_mod().LOG_DIR
        os.makedirs(log_dir, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(log_dir))

    def _on_open_log(self):
        appm = _app_mod()
        target = appm.LOG_PATH if os.path.isfile(appm.LOG_PATH) else appm.LOG_DIR
        if not os.path.exists(target):
            os.makedirs(appm.LOG_DIR, exist_ok=True)
            target = appm.LOG_DIR
        QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def _on_clear_old_logs(self):
        n = _app_mod().clear_old_logs()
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
        self._upd_worker: Optional[UpdateCheckWorker] = None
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
            fpath = os.path.join(_app_mod().ASSETS_DIR, fname)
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
        _ab_lang = getattr(parent, "app_settings", {}).get("language", "en") if parent is not None else "en"
        self.tbl_shortcuts_ref.setHorizontalHeaderLabels([translate_text(h, _ab_lang) for h in ("Categoría", "Acción", "Atajo")])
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
            self.tbl_shortcuts_ref.setItem(r, 0, QTableWidgetItem(translate_text(cat, _ab_lang)))
            self.tbl_shortcuts_ref.setItem(r, 1, QTableWidgetItem(translate_text(label, _ab_lang)))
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

        logo_p = _app_mod().LOGO_PNG_PATH
        if os.path.isfile(logo_p):
            lbl_logo = QLabel()
            pm = QPixmap(logo_p).scaled(82, 82, Qt.KeepAspectRatio, Qt.SmoothTransformation)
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

        row_upd = QHBoxLayout()
        row_upd.addStretch(1)
        self.btn_check_updates = QPushButton("↻ Buscar actualizaciones")
        self.btn_check_updates.clicked.connect(self._on_check_updates)
        row_upd.addWidget(self.btn_check_updates)
        row_upd.addStretch(1)
        a_lay.addLayout(row_upd)

        row_upd_prog = QHBoxLayout()
        row_upd_prog.addStretch(1)
        self.upd_progress = AnimatedProgressBar(self)
        self.upd_progress.setFixedSize(230, 10)
        self.upd_progress.setTextVisible(False)
        self.upd_progress.setRange(0, 0)
        if parent is not None and hasattr(parent, "ui_light_mode"):
            self.upd_progress.set_light_ui(bool(parent.ui_light_mode))
        self.upd_progress.hide()
        row_upd_prog.addWidget(self.upd_progress)
        row_upd_prog.addStretch(1)
        a_lay.addLayout(row_upd_prog)

        self.lbl_update_status = QLabel("")
        self.lbl_update_status.setAlignment(Qt.AlignCenter)
        self.lbl_update_status.setWordWrap(True)
        self.lbl_update_status.setStyleSheet("font-size: 11px; color: #8b929e;")
        self.lbl_update_status.hide()
        a_lay.addWidget(self.lbl_update_status)

        row_diag = QHBoxLayout()
        row_diag.addStretch(1)
        self.btn_open_diag = QPushButton("⚙ Diagnóstico, Logs y Respaldo en Ajustes...")
        self.btn_open_diag.clicked.connect(lambda: self._open_settings_page(5))
        row_diag.addWidget(self.btn_open_diag)
        row_diag.addStretch(1)
        a_lay.addLayout(row_diag)

        scroll_about.setWidget(about_w)
        self.tabs.addTab(scroll_about, "Acerca de")

        btn_tutorial = QPushButton("🎓 Tutorial rápido")
        btn_tutorial.clicked.connect(self._on_open_tutorial)
        btn_ok = QPushButton("Cerrar")
        btn_ok.setObjectName("primaryBtn")
        btn_ok.setFixedWidth(110)
        btn_ok.clicked.connect(self.accept)
        row_btn = QHBoxLayout()
        row_btn.addWidget(btn_tutorial)
        row_btn.addStretch(1)
        row_btn.addWidget(btn_ok)
        lay.addLayout(row_btn)
        translate_widget_tree(self, _ab_lang)

    def _on_open_tutorial(self):
        dlg = QuickStartDialog(self.parent() or self, show_dont_show=False)
        dlg.exec()

    def _get_hotkeys_map(self) -> Dict[str, str]:
        p = self.parent()
        if p is not None and hasattr(p, "_hotkeys"):
            return dict(p._hotkeys)
        cfg = _app_mod().load_app_config()
        raw = cfg.get("hotkeys", {}) if isinstance(cfg.get("hotkeys"), dict) else {}
        return {aid: str(raw.get(aid, dseq)) for aid, _c, _l, dseq in HOTKEY_DEFS}

    def _get_main_win(self):
        p = self.parent()
        return p if (p is not None and hasattr(p, "skip_update_version")) else None

    def _on_check_updates(self, _checked: bool = False):
        self._start_update_check()

    def _start_update_check(self, api_url: Optional[str] = None):
        w_cur = getattr(self, "_upd_worker", None)
        if w_cur is not None and w_cur.isRunning():
            return
        self.btn_check_updates.setEnabled(False)
        self.btn_check_updates.setText("Buscando actualizaciones...")
        self.upd_progress.setRange(0, 0)
        self.upd_progress.show()
        self.lbl_update_status.setStyleSheet("font-size: 11px; color: #8b929e;")
        self.lbl_update_status.setText("Conectando con GitHub Releases...")
        self.lbl_update_status.show()

        url = api_url or GITHUB_API_LATEST_URL
        w = UpdateCheckWorker(APP_VERSION, api_url=url, parent=None)
        w.result_ready.connect(self._on_update_check_ok)
        w.failed.connect(self._on_update_check_err)

        def _cleanup_worker(worker_ref=w):
            if getattr(self, "_upd_worker", None) is worker_ref:
                self._upd_worker = None
            _ORPHAN_UPD_WORKERS.discard(worker_ref)
            worker_ref.deleteLater()

        w.finished.connect(_cleanup_worker)
        self._upd_worker = w
        w.start()

    def _on_update_check_ok(self, info: UpdateInfo):
        self.upd_progress.hide()
        self.btn_check_updates.setText("↻ Buscar actualizaciones")
        self.btn_check_updates.setEnabled(True)
        if info.has_update:
            self.lbl_update_status.setStyleSheet("font-size: 11px; color: #3b82f6; font-weight: 600;")
            self.lbl_update_status.setText(f"Nueva versión disponible: v{info.latest_version}")
            self.lbl_update_status.show()
            UpdateDialog(info, main_win=self._get_main_win(), is_startup=False, parent=self).exec()
        else:
            self.lbl_update_status.setStyleSheet("font-size: 11px; color: #16a34a; font-weight: 600;")
            self.lbl_update_status.setText(f"✓ Estás al día — Tenés la última versión instalada (v{APP_VERSION}).")
            self.lbl_update_status.show()

    def _on_update_check_err(self, err: str):
        self.upd_progress.hide()
        self.btn_check_updates.setText("↻ Buscar actualizaciones")
        self.btn_check_updates.setEnabled(True)
        self.lbl_update_status.setStyleSheet("font-size: 11px; color: #f97316;")
        self.lbl_update_status.setText(f"No se pudo verificar: {err}")
        self.lbl_update_status.show()

    def done(self, r: int):
        try:
            w = getattr(self, "_upd_worker", None)
            if w is not None:
                try:
                    w.result_ready.disconnect(self._on_update_check_ok)
                except Exception:
                    pass
                try:
                    w.failed.disconnect(self._on_update_check_err)
                except Exception:
                    pass
                try:
                    if w.isRunning():
                        _ORPHAN_UPD_WORKERS.add(w)
                except Exception:
                    pass
                self._upd_worker = None
        finally:
            super().done(r)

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


# ---------------------------------------------------------------------------
# Auto-Update Dialog (GitHub Releases)
# ---------------------------------------------------------------------------

class UpdateDialog(QDialog):
    """Displays release notes, allows skipping/deferring, and downloads + applies updates."""

    def __init__(self, info: UpdateInfo, main_win=None, is_startup: bool = False, parent=None):
        super().__init__(parent)
        self.info = info
        self._main = main_win
        self._is_startup = bool(is_startup)
        self._dl_worker: Optional[UpdateDownloadWorker] = None
        self._dl_temp_dir: str = ""

        self.setWindowTitle("Actualización disponible — Cota3D")
        self.setMinimumSize(540, 440)
        self.resize(580, 490)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)

        # Header
        hdr_row = QHBoxLayout()
        hdr_row.setSpacing(12)
        app_m = _app_mod()
        logo_p = getattr(app_m, "LOGO_PNG_PATH", "") if app_m is not None else ""
        if logo_p and os.path.isfile(logo_p):
            lbl_logo = QLabel()
            lbl_logo.setPixmap(QPixmap(logo_p).scaled(52, 52, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            hdr_row.addWidget(lbl_logo, 0, Qt.AlignTop)

        hdr_txt = QVBoxLayout()
        hdr_txt.setSpacing(3)
        lbl_title = QLabel(f"Nueva versión disponible: Cota3D v{info.latest_version}")
        lbl_title.setStyleSheet("font-size: 16px; font-weight: 700;")
        hdr_txt.addWidget(lbl_title)

        meta_parts = [f"Instalada: <b>v{info.current_version}</b> → Nueva: <b>v{info.latest_version}</b>"]
        if info.asset is not None:
            size_mb = info.asset.size / (1024.0 * 1024.0) if info.asset.size > 0 else 0.0
            size_txt = f" ({size_mb:.1f} MB)" if size_mb > 0 else ""
            meta_parts.append(f"Paquete: <code>{info.asset.name}</code>{size_txt}")
        else:
            meta_parts.append("No se encontró un paquete automático para tu sistema; podés descargarlo desde GitHub.")
        if info.install_mode == "manual" and info.asset is not None:
            meta_parts.append("<span style='color: #f59e0b;'>Modo manual / código fuente: descarga y verifica SHA-256 en carpeta.</span>")

        lbl_meta = QLabel("<br>".join(meta_parts))
        lbl_meta.setWordWrap(True)
        lbl_meta.setTextFormat(Qt.RichText)
        lbl_meta.setStyleSheet("font-size: 11.5px; color: #9ca3af;")
        hdr_txt.addWidget(lbl_meta)
        hdr_row.addLayout(hdr_txt, 1)
        lay.addLayout(hdr_row)

        lbl_notes_hdr = QLabel("Novedades de esta versión:")
        lbl_notes_hdr.setStyleSheet("font-size: 12px; font-weight: 600;")
        lay.addWidget(lbl_notes_hdr)

        self.txt_notes = QTextBrowser()
        self.txt_notes.setOpenExternalLinks(True)
        self.txt_notes.setMinimumHeight(180)
        notes_md = info.release_notes.strip() or (
            f"### Cota3D v{info.latest_version}\n\n"
            "No se incluyeron notas detalladas en este release. "
            "Podés ver los detalles completos en GitHub."
        )
        self.txt_notes.setMarkdown(notes_md)
        lay.addWidget(self.txt_notes, 1)

        # Progress bar row (hidden until downloading)
        self.prog_box = QWidget()
        prog_lay = QHBoxLayout(self.prog_box)
        prog_lay.setContentsMargins(0, 2, 0, 2)
        prog_lay.setSpacing(10)
        self.prog_bar = AnimatedProgressBar(self)
        self.prog_bar.setFixedHeight(18)
        if main_win is not None and hasattr(main_win, "ui_light_mode"):
            self.prog_bar.set_light_ui(bool(main_win.ui_light_mode))
        self.lbl_dl_status = QLabel("Preparando descarga...")
        self.lbl_dl_status.setStyleSheet("font-size: 11.5px; color: #9ca3af;")
        prog_lay.addWidget(self.prog_bar)
        prog_lay.addWidget(self.lbl_dl_status, 1)
        self.prog_box.hide()
        lay.addWidget(self.prog_box)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_skip = QPushButton("Omitir esta versión")
        self.btn_skip.clicked.connect(self._on_skip_version)
        self.btn_github = QPushButton("Ver en GitHub")
        self.btn_github.clicked.connect(self._on_open_github)
        btn_row.addWidget(self.btn_skip)
        btn_row.addWidget(self.btn_github)
        btn_row.addStretch(1)

        self.btn_later = QPushButton("Más tarde")
        self.btn_later.clicked.connect(self._on_later_or_cancel)
        btn_row.addWidget(self.btn_later)

        if info.asset is None:
            upd_lbl = "Abrir GitHub"
        elif info.install_mode == "manual":
            upd_lbl = "Descargar paquete"
        else:
            upd_lbl = "Actualizar ahora"
        self.btn_update = QPushButton(upd_lbl)
        self.btn_update.setObjectName("primaryBtn")
        self.btn_update.clicked.connect(self._on_start_update)
        btn_row.addWidget(self.btn_update)
        lay.addLayout(btn_row)

    def _on_skip_version(self):
        if self._main is not None and hasattr(self._main, "skip_update_version"):
            self._main.skip_update_version(self.info.latest_version)
        self.reject()

    def _on_open_github(self):
        QDesktopServices.openUrl(QUrl(self.info.html_url or GITHUB_RELEASES_URL))

    def _on_later_or_cancel(self):
        if self._dl_worker is not None and self._dl_worker.isRunning():
            self._dl_worker.cancel()
            self.lbl_dl_status.setText("Cancelando descarga...")
            self.btn_later.setEnabled(False)
            return
        self.reject()

    def _set_downloading_ui(self, active: bool):
        self.btn_update.setEnabled(not active)
        self.btn_skip.setEnabled(not active)
        self.btn_github.setEnabled(not active)
        self.btn_later.setEnabled(True)
        self.btn_later.setText("Cancelar" if active else "Más tarde")
        self.prog_box.setVisible(active)

    def _on_start_update(self):
        if self.info.asset is None:
            self._on_open_github()
            return
        if self._dl_worker is not None and self._dl_worker.isRunning():
            return

        self._dl_temp_dir = tempfile.mkdtemp(prefix="cota3d_upd_")
        self._set_downloading_ui(True)
        self.prog_bar.setRange(0, 0)
        self.lbl_dl_status.setText("Conectando con GitHub...")

        w = UpdateDownloadWorker(self.info, self._dl_temp_dir, parent=self)
        w.progress.connect(self._on_dl_progress)
        w.finished_ok.connect(self._on_dl_finished)
        w.failed.connect(self._on_dl_failed)
        w.cancelled.connect(self._on_dl_cancelled)
        w.finished.connect(lambda: setattr(self, "_dl_worker", None))
        self._dl_worker = w
        w.start()

    def _on_dl_progress(self, cur: int, tot: int):
        if tot > 0:
            if self.prog_bar.maximum() == 0:
                self.prog_bar.setRange(0, 100)
            pct = max(0, min(100, int(round(cur * 100.0 / tot))))
            self.prog_bar.setValue(pct)
            self.lbl_dl_status.setText(
                f"Descargando: {cur / (1024 * 1024):.1f} / {tot / (1024 * 1024):.1f} MB..."
            )
        else:
            if self.prog_bar.maximum() != 0:
                self.prog_bar.setRange(0, 0)
            self.lbl_dl_status.setText(f"Descargando: {cur / (1024 * 1024):.1f} MB...")

    def _on_dl_cancelled(self):
        self._set_downloading_ui(False)
        self.lbl_dl_status.setText("Descarga cancelada.")

    def _on_dl_failed(self, err: str):
        self._set_downloading_ui(False)
        QMessageBox.warning(self, "Error al actualizar", err)

    def _on_dl_finished(self, path: str, sha_status: str):
        sha_note = " (SHA-256 verificado)" if sha_status == "verified" else ""
        self.lbl_dl_status.setText(f"Paquete listo{sha_note}. Preparando instalación...")
        QApplication.processEvents()

        if self._main is not None and self.info.install_mode in ("win_installer", "win_portable", "linux_portable"):
            if hasattr(self._main, "_prepare_for_update_exit"):
                self._main._prepare_for_update_exit()

        try:
            should_close, msg, _ = prepare_and_launch_install(path, self.info.install_mode)
        except Exception as exc:
            if self._main is not None:
                self._main._updating_now = False
            self._set_downloading_ui(False)
            QMessageBox.critical(self, "Error al preparar actualización", str(exc))
            return

        if should_close:
            if self._main is not None and hasattr(self._main, "_set_status"):
                self._main._set_status(msg)
            parent_dlg = self.parent()
            self.accept()

            def _quit_for_update():
                if isinstance(parent_dlg, QDialog):
                    try:
                        parent_dlg.close()
                    except Exception:
                        pass
                if self._main is not None:
                    try:
                        self._main.close()
                    except Exception:
                        pass
                QApplication.quit()

            QTimer.singleShot(150, _quit_for_update)
        else:
            self._set_downloading_ui(False)
            QMessageBox.information(self, "Actualización descargada", f"{msg}{sha_note}")
            self.accept()

    def reject(self):
        w = self._dl_worker
        if w is not None and w.isRunning():
            w.cancel()
            w.wait(1500)
        super().reject()

    def closeEvent(self, event):
        w = self._dl_worker
        if w is not None and w.isRunning():
            w.cancel()
            w.wait(1500)
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# BOM (Bill of Materials) Editor Dialog (v1.4.0)
# ---------------------------------------------------------------------------

class BomEditorDialog(QDialog):
    """Editable table allowing custom part descriptions and materials per BOM item."""

    def __init__(self, bom_entries: List[Any], orig_entries: Optional[List[Any]] = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Editar Tabla BOM (Lista de Materiales)")
        self.setMinimumSize(560, 360)
        self.resize(620, 420)

        self._orig_rows: List[Tuple[str, str]] = []
        base_list = orig_entries if (orig_entries and len(orig_entries) == len(bom_entries)) else bom_entries
        for base_e in base_list:
            self._orig_rows.append(
                (str(getattr(base_e, "name", "") or "").strip(), str(getattr(base_e, "material", "") or "").strip())
            )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        lbl_info = QLabel(
            "Hacé doble clic en <b>Pieza / Descripción</b> o <b>Material</b> para personalizar los textos de la lámina:"
        )
        lbl_info.setWordWrap(True)
        lbl_info.setStyleSheet("font-size: 11.5px; color: #9ca3af;")
        lay.addWidget(lbl_info)

        self.tbl_bom = QTableWidget(len(bom_entries), 4)
        self.tbl_bom.setHorizontalHeaderLabels(["Nº", "Pieza / Descripción", "Material", "Cant."])
        self.tbl_bom.verticalHeader().setVisible(False)
        hdr = self.tbl_bom.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.Interactive)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.tbl_bom.setColumnWidth(2, 140)

        for r, entry in enumerate(bom_entries):
            it_no = QTableWidgetItem(str(getattr(entry, "item_no", r + 1)))
            it_no.setFlags(it_no.flags() & ~Qt.ItemIsEditable)
            it_no.setTextAlignment(Qt.AlignCenter)

            it_name = QTableWidgetItem(str(getattr(entry, "name", "") or ""))
            it_mat = QTableWidgetItem(str(getattr(entry, "material", "") or ""))

            it_qty = QTableWidgetItem(str(getattr(entry, "quantity", 1)))
            it_qty.setFlags(it_qty.flags() & ~Qt.ItemIsEditable)
            it_qty.setTextAlignment(Qt.AlignCenter)

            self.tbl_bom.setItem(r, 0, it_no)
            self.tbl_bom.setItem(r, 1, it_name)
            self.tbl_bom.setItem(r, 2, it_mat)
            self.tbl_bom.setItem(r, 3, it_qty)

        lay.addWidget(self.tbl_bom, 1)

        row_btns = QHBoxLayout()
        btn_reset = QPushButton("Restaurar originales")
        btn_reset.clicked.connect(self._on_restore_originals)
        row_btns.addWidget(btn_reset)
        row_btns.addStretch(1)

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("Aceptar")
        btn_ok.setObjectName("primaryBtn")
        btn_ok.clicked.connect(self.accept)
        row_btns.addWidget(btn_cancel)
        row_btns.addWidget(btn_ok)
        lay.addLayout(row_btns)
        _p_lang = getattr(parent, "app_settings", {}).get("language", "en") if parent is not None else "en"
        translate_widget_tree(self, _p_lang)

    def _on_restore_originals(self):
        for r, (orig_name, orig_mat) in enumerate(self._orig_rows):
            if r < self.tbl_bom.rowCount():
                self.tbl_bom.item(r, 1).setText(orig_name)
                self.tbl_bom.item(r, 2).setText(orig_mat)

    def get_overrides(self) -> Dict[str, Tuple[str, str]]:
        overrides: Dict[str, Tuple[str, str]] = {}
        for r, (orig_name, orig_mat) in enumerate(self._orig_rows):
            if r >= self.tbl_bom.rowCount():
                break
            cur_name = self.tbl_bom.item(r, 1).text().strip() or orig_name
            cur_mat = self.tbl_bom.item(r, 2).text().strip()
            if cur_name != orig_name or cur_mat != orig_mat:
                overrides[orig_name.lower()] = (cur_name, cur_mat)
        return overrides




# ---------------------------------------------------------------------------
# Exploded View Part Order Dialog (SolidWorks/Fusion-style explicit sequence)
# ---------------------------------------------------------------------------

class ExplosionOrderDialog(QDialog):
    def __init__(
        self,
        parts: List[Tuple[int, str]],
        current_order: Optional[List[int]] = None,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("Orden de Explosión (Piezas)")
        self.resize(440, 380)
        self._orig_parts = list(parts)
        self._reset_auto = False

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lbl = QLabel(
            "Definí el orden en que se separan las piezas (la 1ª queda como ancla fija y las siguientes se apilan hacia afuera):"
        )
        lbl.setWordWrap(True)
        lbl.setStyleSheet("color: #94a3b8; font-size: 11px;")
        lay.addWidget(lbl)

        self.lst = QListWidget()
        self.lst.setDragDropMode(QListWidget.InternalMove)
        self.lst.setDefaultDropAction(Qt.MoveAction)
        by_idx = {idx: nm for idx, nm in parts}
        ordered_indices: List[int] = []
        if current_order:
            for oi in current_order:
                if oi in by_idx and oi not in ordered_indices:
                    ordered_indices.append(oi)
        for oi, _ in parts:
            if oi not in ordered_indices:
                ordered_indices.append(oi)
        for oi in ordered_indices:
            it = QListWidgetItem(f"#{oi + 1}  {by_idx[oi]}")
            it.setData(Qt.UserRole, oi)
            self.lst.addItem(it)
        if self.lst.count() > 0:
            self.lst.setCurrentRow(0)
        lay.addWidget(self.lst, 1)

        row_move = QHBoxLayout()
        btn_up = QPushButton("▲ Subir")
        btn_up.clicked.connect(lambda: self._move_row(-1))
        btn_dn = QPushButton("▼ Bajar")
        btn_dn.clicked.connect(lambda: self._move_row(1))
        btn_rev = QPushButton("↕ Invertir orden")
        btn_rev.clicked.connect(self._reverse_order)
        row_move.addWidget(btn_up)
        row_move.addWidget(btn_dn)
        row_move.addWidget(btn_rev)
        lay.addLayout(row_move)

        row_btns = QHBoxLayout()
        btn_auto = QPushButton("↺ Automático (Smart)")
        btn_auto.clicked.connect(self._on_auto)
        row_btns.addWidget(btn_auto)
        row_btns.addStretch(1)
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("Aceptar")
        btn_ok.setObjectName("primaryBtn")
        btn_ok.clicked.connect(self.accept)
        row_btns.addWidget(btn_cancel)
        row_btns.addWidget(btn_ok)
        lay.addLayout(row_btns)

        from i18n_ui_full import translate_widget_tree
        _p_lang = getattr(parent, "app_settings", {}).get("language", "en") if parent is not None else "en"
        translate_widget_tree(self, _p_lang)

    def _move_row(self, delta: int):
        r = self.lst.currentRow()
        if r < 0:
            return
        nr = r + delta
        if 0 <= nr < self.lst.count():
            it = self.lst.takeItem(r)
            self.lst.insertItem(nr, it)
            self.lst.setCurrentRow(nr)

    def _reverse_order(self):
        items = [self.lst.takeItem(0) for _ in range(self.lst.count())]
        for it in reversed(items):
            self.lst.addItem(it)
        if self.lst.count() > 0:
            self.lst.setCurrentRow(0)

    def _on_auto(self):
        self._reset_auto = True
        self.accept()

    def get_order(self) -> List[int]:
        if self._reset_auto:
            return []
        return [int(self.lst.item(i).data(Qt.UserRole)) for i in range(self.lst.count())]


_QUICKSTART_I18N: Dict[str, Dict[str, Any]] = {
    "es": {
        "win_title": "Bienvenido a Cota3D — Tutorial rápido",
        "subtitle": "Primeros pasos en 3 pantallas para dominar tus planos 1:1",
        "step_fmt": "Paso {cur} de {tot}",
        "dont_show": "No volver a mostrar al iniciar",
        "skip": "Omitir por ahora",
        "prev": "← Anterior",
        "next": "Siguiente →",
        "finish": "¡Empezar a usar Cota3D!",
        "pages": [
            (
                "1. Abrí tu modelo 3D y elegí las vistas",
                [
                    "Arrastrá cualquier archivo <b>.STEP, .IGES, .STL, .3MF, .OBJ, .GLB o .KN5</b> directo sobre el lienzo (o usá <b>Abrir</b>).",
                    "Activá o desactivá vistas ortográficas (Planta, Frente, Perfil, Isométrica, Corte A-A) desde el panel izquierdo.",
                    "Usá <b>Mover vistas</b> para reacomodar el plano arrastrando con el mouse y <b>clic medio</b> sobre cualquier parámetro para restaurarlo.",
                ],
            ),
            (
                "2. Acotá con precisión OSNAP, PCD y Vista Explotada",
                [
                    "Medí distancias con <b>Acotar (3 clics)</b>, diámetros/radios con <b>Ø / R</b>, ángulos con <b>∠</b> y círculos de pernos con <b>◎ PCD</b>.",
                    "Mantené <b>Ctrl</b> para activar el imán OSNAP hacia vértices y centros exactos, o <b>Shift</b> para fijar 0°/90°.",
                    "Para ensambles multipieza, activá <b>Vista Explotada</b> con globos arrastrables, orden personalizable y <b>Tabla BOM</b> automática.",
                ],
            ),
            (
                "3. Exportá 1:1 real para imprimir, Láser o CNC",
                [
                    "Exportá a <b>PDF 1:1</b> (con Auto-Tiling multi-hoja y barra de calibración de 50 mm para verificar tu impresora).",
                    "Usá <b>DXF 1:1 con Capas</b> para AutoCAD o <b>DXF Láser / CAM (solo contornos)</b> con polilíneas cerradas limpias para LightBurn.",
                    "¿Necesitás volver a ver esta guía? La encontrás siempre en el botón <b>? (Ayuda) → Tutorial rápido</b>.",
                ],
            ),
        ],
    },
    "en": {
        "win_title": "Welcome to Cota3D — Quick Start",
        "subtitle": "3 quick steps to get true 1:1 blueprints in seconds",
        "step_fmt": "Step {cur} of {tot}",
        "dont_show": "Don't show again on startup",
        "skip": "Skip for now",
        "prev": "← Back",
        "next": "Next →",
        "finish": "Start using Cota3D!",
        "pages": [
            (
                "1. Drop your 3D model & choose views",
                [
                    "Drag any <b>.STEP, .IGES, .STL, .3MF, .OBJ, .GLB or .KN5</b> file directly onto the canvas (or click <b>Open</b>).",
                    "Toggle orthographic views (Top, Front, Side, Isometric, Section A-A) from the left panel.",
                    "Use <b>Move views</b> to rearrange the sheet visually, and <b>middle-click</b> any parameter to reset it to default.",
                ],
            ),
            (
                "2. Dimension with OSNAP, PCD & Exploded Views",
                [
                    "Add <b>Linear (3-click)</b>, <b>Ø / R</b>, <b>∠ Angular</b> and <b>◎ PCD (Bolt Circle)</b> dimensions interactively.",
                    "Hold <b>Ctrl</b> for magnetic OSNAP to exact centers and vertices, or <b>Shift</b> to lock horizontal/vertical.",
                    "For multi-part assemblies, enable <b>Exploded View</b> with draggable balloons, custom part order, and automatic <b>BOM Table</b>.",
                ],
            ),
            (
                "3. Export true 1:1 for Print, Laser or CNC",
                [
                    "Export to <b>1:1 PDF</b> (with multi-page Auto-Tiling and a 50 mm calibration bar to verify home printers).",
                    "Choose <b>Layered 1:1 DXF</b> for CAD or <b>Laser / CAM DXF (outlines only)</b> with clean closed polylines for LightBurn.",
                    "Want to revisit this guide anytime? Open <b>? (Help) → Quick Start Tutorial</b>.",
                ],
            ),
        ],
    },
    "pt": {
        "win_title": "Bem-vindo ao Cota3D — Tutorial rápido",
        "subtitle": "3 passos rápidos para gerar desenhos técnicos 1:1 reais",
        "step_fmt": "Passo {cur} de {tot}",
        "dont_show": "Não mostrar novamente ao iniciar",
        "skip": "Pular por agora",
        "prev": "← Anterior",
        "next": "Próximo →",
        "finish": "Começar a usar o Cota3D!",
        "pages": [
            (
                "1. Abra seu modelo 3D e escolha as vistas",
                [
                    "Arraste qualquer arquivo <b>.STEP, .IGES, .STL, .3MF, .OBJ, .GLB ou .KN5</b> direto na área de desenho (ou clique em <b>Abrir</b>).",
                    "Ative ou desative vistas ortográficas (Superior, Frontal, Lateral, Isométrica, Corte A-A) no painel esquerdo.",
                    "Use <b>Mover vistas</b> para reorganizar a folha e o <b>botão do meio</b> do mouse para restaurar qualquer parâmetro.",
                ],
            ),
            (
                "2. Cote com OSNAP, PCD e Vista Explodida",
                [
                    "Meça distâncias com <b>Cotar (3 cliques)</b>, <b>Ø / R</b>, <b>∠ Ângulo</b> e círculos de furos com <b>◎ PCD</b>.",
                    "Segure <b>Ctrl</b> para ativar o imã OSNAP em centros e vértices exatos, ou <b>Shift</b> para travar em 0°/90°.",
                    "Em montagens com várias peças, ative a <b>Vista Explodida</b> com balões arrastáveis, ordem personalizada e <b>Tabela BOM</b>.",
                ],
            ),
            (
                "3. Exporte em 1:1 real para Impressão, Laser ou CNC",
                [
                    "Exporte em <b>PDF 1:1</b> (com Auto-Tiling em várias folhas e barra de calibração de 50 mm).",
                    "Use <b>DXF 1:1 com Camadas</b> para CAD ou <b>DXF Laser / CAM (somente contornos)</b> com polilinhas fechadas para LightBurn.",
                    "Precisa rever este guia? Ele está sempre disponível em <b>? (Ajuda) → Tutorial rápido</b>.",
                ],
            ),
        ],
    },
    "de": {
        "win_title": "Willkommen bei Cota3D — Schnellstart",
        "subtitle": "In 3 kurzen Schritten zu maßstabsgetreuen 1:1-Zeichnungen",
        "step_fmt": "Schritt {cur} von {tot}",
        "dont_show": "Beim Start nicht mehr anzeigen",
        "skip": "Jetzt überspringen",
        "prev": "← Zurück",
        "next": "Weiter →",
        "finish": "Cota3D starten!",
        "pages": [
            (
                "1. 3D-Modell öffnen & Ansichten wählen",
                [
                    "Ziehen Sie eine <b>.STEP-, .IGES-, .STL-, .3MF-, .OBJ-, .GLB- oder .KN5</b>-Datei auf die Zeichenfläche (oder <b>Öffnen</b>).",
                    "Schalten Sie Ansichten (Draufsicht, Vorne, Seite, Isometrie, Schnitt A-A) im linken Panel um.",
                    "Mit <b>Ansichten verschieben</b> ordnen Sie das Blatt frei an; <b>Mittelklick</b> setzt jeden Parameter zurück.",
                ],
            ),
            (
                "2. Bemaßen mit OSNAP, PCD & Explosionsansicht",
                [
                    "Setzen Sie <b>Linear- (3 Klicks)</b>, <b>Ø / R-</b>, <b>∠ Winkel-</b> und <b>◎ PCD-Lochkreis</b>-Bemaßungen.",
                    "Halten Sie <b>Strg</b> für präzisen OSNAP auf Mittelpunkte/Ecken oder <b>Shift</b> für 0°/90°.",
                    "Für Baugruppen aktivieren Sie die <b>Explosionsansicht</b> mit Positionsnummern, Reihenfolge und automatischer <b>Stückliste (BOM)</b>.",
                ],
            ),
            (
                "3. Exakt 1:1 exportieren für Druck, Laser & CNC",
                [
                    "Export als <b>1:1 PDF</b> (inkl. Auto-Tiling über mehrere Seiten und 50-mm-Kalibrierbalken).",
                    "Wählen Sie <b>DXF 1:1 mit Layern</b> für CAD oder <b>Laser/CAM-DXF (nur Konturen)</b> mit geschlossenen Polylinien.",
                    "Diese Anleitung finden Sie jederzeit unter <b>? (Hilfe) → Schnellstart-Tutorial</b>.",
                ],
            ),
        ],
    },
    "fr": {
        "win_title": "Bienvenue dans Cota3D — Guide rapide",
        "subtitle": "3 étapes rapides pour créer vos plans techniques 1:1",
        "step_fmt": "Étape {cur} sur {tot}",
        "dont_show": "Ne plus afficher au démarrage",
        "skip": "Ignorer pour l'instant",
        "prev": "← Précédent",
        "next": "Suivant →",
        "finish": "Commencer avec Cota3D !",
        "pages": [
            (
                "1. Ouvrez votre modèle 3D et choisissez les vues",
                [
                    "Glissez un fichier <b>.STEP, .IGES, .STL, .3MF, .OBJ, .GLB ou .KN5</b> sur le canevas (ou cliquez sur <b>Ouvrir</b>).",
                    "Activez les vues orthographiques (Dessus, Face, Profil, Isométrique, Coupe A-A) depuis le panneau gauche.",
                    "Utilisez <b>Déplacer les vues</b> pour ajuster la mise en page et le <b>clic milieu</b> pour réinitialiser un paramètre.",
                ],
            ),
            (
                "2. Cotez avec OSNAP, PCD et Vue Éclatée",
                [
                    "Ajoutez des cotes <b>Linéaires (3 clics)</b>, <b>Ø / R</b>, <b>∠ Angle</b> et <b>◎ PCD (cercle de perçage)</b>.",
                    "Maintenez <b>Ctrl</b> pour l'accrochage OSNAP sur les centres et sommets, ou <b>Shift</b> pour 0°/90°.",
                    "Pour les assemblages, activez la <b>Vue Éclatée</b> avec repères déplaçables, ordre personnalisé et <b>Nomenclature (BOM)</b>.",
                ],
            ),
            (
                "3. Exportez en 1:1 réel pour Impression, Laser ou CNC",
                [
                    "Exportez en <b>PDF 1:1</b> (avec découpage multi-pages Auto-Tiling et barre de calibration 50 mm).",
                    "Choisissez <b>DXF 1:1 avec calques</b> pour CAO ou <b>DXF Laser / CAM (contours seuls)</b> avec polylignes fermées.",
                    "Retrouvez ce guide à tout moment via <b>? (Aide) → Tutoriel rapide</b>.",
                ],
            ),
        ],
    },
    "it": {
        "win_title": "Benvenuto in Cota3D — Guida rapida",
        "subtitle": "3 passaggi rapidi per creare tavole tecniche 1:1 reali",
        "step_fmt": "Passaggio {cur} di {tot}",
        "dont_show": "Non mostrare più all'avvio",
        "skip": "Salta per ora",
        "prev": "← Indietro",
        "next": "Avanti →",
        "finish": "Inizia a usare Cota3D!",
        "pages": [
            (
                "1. Apri il modello 3D e scegli le viste",
                [
                    "Trascina un file <b>.STEP, .IGES, .STL, .3MF, .OBJ, .GLB o .KN5</b> sull'area di lavoro (o clicca su <b>Apri</b>).",
                    "Attiva o disattiva le viste ortografiche (Pianta, Fronte, Lato, Isometrica, Sezione A-A) dal pannello sinistro.",
                    "Usa <b>Sposta viste</b> per riorganizzare il foglio e il <b>tasto centrale</b> per ripristinare ogni parametro.",
                ],
            ),
            (
                "2. Quota con OSNAP, PCD e Vista Esplosa",
                [
                    "Inserisci quote <b>Lineari (3 clic)</b>, <b>Ø / R</b>, <b>∠ Angolari</b> e <b>◎ PCD (cerchio fori)</b>.",
                    "Tieni premuto <b>Ctrl</b> per lo snap OSNAP su centri e vertici esatti, oppure <b>Shift</b> per 0°/90°.",
                    "Per gli assiemi, attiva la <b>Vista Esplosa</b> con pallinature spostabili, ordine personalizzato e <b>Tabella BOM</b>.",
                ],
            ),
            (
                "3. Esporta 1:1 reale per Stampa, Laser o CNC",
                [
                    "Esporta in <b>PDF 1:1</b> (con Auto-Tiling multi-foglio e barra di calibrazione da 50 mm).",
                    "Usa <b>DXF 1:1 con Layer</b> per CAD o <b>DXF Laser / CAM (solo contorni)</b> con polilinee chiuse per LightBurn.",
                    "Puoi riaprire questa guida in qualsiasi momento da <b>? (Aiuto) → Tutorial rapido</b>.",
                ],
            ),
        ],
    },
    "zh": {
        "win_title": "欢迎使用 Cota3D — 快速入门",
        "subtitle": "3 步快速掌握 1:1 工程图纸生成",
        "step_fmt": "第 {cur} 步，共 {tot} 步",
        "dont_show": "启动时不再显示",
        "skip": "暂时跳过",
        "prev": "← 上一步",
        "next": "下一步 →",
        "finish": "开始使用 Cota3D！",
        "pages": [
            (
                "1. 导入 3D 模型并选择视图",
                [
                    "将任意 <b>.STEP、.IGES、.STL、.3MF、.OBJ、.GLB 或 .KN5</b> 文件拖入画布（或点击 <b>打开</b>）。",
                    "在左侧面板切换俯视、主视、侧视、等轴测与 A-A 剖面图。",
                    "使用 <b>移动视图</b> 自由排布图纸，在任意参数上点击 <b>鼠标中键</b> 可恢复默认值。",
                ],
            ),
            (
                "2. 使用 OSNAP、PCD 与爆炸图精准标注",
                [
                    "支持 <b>线性标注（3点）</b>、<b>Ø / R 直径半径</b>、<b>∠ 角度</b> 与 <b>◎ PCD 分度圆</b> 交互标注。",
                    "按住 <b>Ctrl</b> 启用 OSNAP 吸附圆心与顶点，按住 <b>Shift</b> 锁定水平/垂直方向。",
                    "多零件装配体可开启 <b>爆炸视图</b>，自动生成可拖动气泡编号与 <b>BOM 物料表</b>。",
                ],
            ),
            (
                "3. 导出真实 1:1 图纸用于打印、激光或 CNC",
                [
                    "导出 <b>1:1 PDF</b>（支持多页自动拼接与 50 mm 打印机校准条）。",
                    "可选 <b>分层 1:1 DXF</b> 用于 CAD，或 <b>激光/CAM 轮廓 DXF</b>（自动闭合多段线，适配 LightBurn）。",
                    "随时可在 <b>?（帮助）→ 快速入门教程</b> 中重新查看本指南。",
                ],
            ),
        ],
    },
    "ja": {
        "win_title": "Cota3D へようこそ — クイックスタート",
        "subtitle": "3 ステップで実寸 1:1 図面をすばやく作成",
        "step_fmt": "ステップ {cur} / {tot}",
        "dont_show": "次回から起動時に表示しない",
        "skip": "今はスキップ",
        "prev": "← 戻る",
        "next": "次へ →",
        "finish": "Cota3D を使い始める！",
        "pages": [
            (
                "1. 3D モデルを開いて投影図を選択",
                [
                    "<b>.STEP / .IGES / .STL / .3MF / .OBJ / .GLB / .KN5</b> ファイルをキャンバスにドロップ（または <b>開く</b>）。",
                    "左パネルで平面図・正面図・側面図・等角投影図・A-A 断面図を切り替えられます。",
                    "<b>ビュー移動</b> で配置を自由に調整でき、パラメータ上で <b>中クリック</b> すると初期値に戻ります。",
                ],
            ),
            (
                "2. OSNAP・PCD・分解図で正確に寸法記入",
                [
                    "<b>長さ寸法（3クリック）</b>、<b>Ø / R</b>、<b>∠ 角度</b>、<b>◎ PCD（ピッチ円直径）</b> を直感的に記入できます。",
                    "<b>Ctrl</b> キーで正確な中心・頂点へ OSNAP 吸着、<b>Shift</b> キーで水平/垂直に固定します。",
                    "複数部品のアセンブリでは <b>分解図</b> を有効にし、移動可能なバルーン番号と <b>BOM 部品表</b> を自動生成できます。",
                ],
            ),
            (
                "3. 印刷・レーザー・CNC 向けに実寸 1:1 出力",
                [
                    "<b>1:1 PDF</b> 出力（複数ページ自動分割と 50 mm 校正バー付き）。",
                    "CAD 向けの <b>レイヤー付き 1:1 DXF</b> に加え、LightBurn 向けの <b>レーザー/CAM DXF（外形線のみ・閉ポリライン）</b> を搭載。",
                    "このガイドはいつでも <b>?（ヘルプ）→ クイックスタート</b> から再表示できます。",
                ],
            ),
        ],
    },
}


class _QuickStartAnimWidget(QWidget):
    """Lightweight 30-FPS vector CAD animation widget for the 3-step Quick Start dialog."""

    def __init__(self, light_mode: bool = False, parent=None):
        super().__init__(parent)
        self._page = 0
        self._phase = 0.0
        self._light = bool(light_mode)
        self.setMinimumHeight(205)
        self.setMaximumHeight(215)
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def set_page(self, page: int):
        self._page = max(0, min(2, int(page)))
        self._phase = 0.0
        self.update()

    def _tick(self):
        self._phase = (self._phase + 0.012) % 1.0
        self.update()

    def closeEvent(self, event):
        self._timer.stop()
        super().closeEvent(event)

    def paintEvent(self, event):
        import math
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())

        # Blueprint-style subtle background card
        bg = QColor("#f4f7fb") if self._light else QColor("#0d1626")
        border = QColor("#cbd5e1") if self._light else QColor("#253652")
        grid_c = QColor(148, 163, 184, 34) if self._light else QColor(56, 189, 248, 22)
        ink = QColor("#0f2544") if self._light else QColor("#e2e8f0")
        accent = QColor("#2563eb") if self._light else QColor("#38bdf8")
        red = QColor("#dc2626") if self._light else QColor("#f87171")
        green = QColor("#059669") if self._light else QColor("#34d399")

        p.setPen(QPen(border, 1.2))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 10, 10)

        # Engineering 16px grid
        p.setPen(QPen(grid_c, 1.0))
        gx = 16.0
        while gx < w - 4:
            p.drawLine(QPointF(gx, 2), QPointF(gx, h - 2))
            gx += 16.0
        gy = 16.0
        while gy < h - 4:
            p.drawLine(QPointF(2, gy), QPointF(w - 2, gy))
            gy += 16.0

        t = self._phase
        if self._page == 0:
            # Step 1: Drop STEP/STL file -> expands into 3 aligned ortho views
            drop_t = min(1.0, t / 0.35)
            ease = 1.0 - (1.0 - drop_t) ** 3
            cx, cy = w * 0.22, h * 0.50
            # File badge dropping in
            fy = (cy - 44.0) + 44.0 * ease
            card = QRectF(cx - 56, fy - 28, 112, 56)
            p.setPen(QPen(accent, 1.8, Qt.DashLine if t < 0.35 else Qt.SolidLine))
            p.setBrush(QColor(37, 99, 235, 28))
            p.drawRoundedRect(card, 8, 8)
            p.setPen(ink)
            p.setFont(QFont("Segoe UI", 9, QFont.Bold))
            p.drawText(card, Qt.AlignCenter, "Part.STEP\n.STL / .3MF")

            # Arrow ->
            p.setPen(QPen(accent, 2.0))
            ax0, ax1 = w * 0.37, w * 0.45
            p.drawLine(QPointF(ax0, cy), QPointF(ax1, cy))
            p.drawLine(QPointF(ax1 - 6, cy - 5), QPointF(ax1, cy))
            p.drawLine(QPointF(ax1 - 6, cy + 5), QPointF(ax1, cy))

            # Animated blueprint sheet with 3 aligned views
            sheet = QRectF(w * 0.49, 18, w * 0.45, h - 36)
            p.setPen(QPen(border, 1.4))
            p.setBrush(QColor("#ffffff") if self._light else QColor("#111e33"))
            p.drawRoundedRect(sheet, 6, 6)
            reveal = max(0.0, min(1.0, (t - 0.25) / 0.45))
            if reveal > 0.02:
                sx, sy, sw, sh = sheet.x(), sheet.y(), sheet.width(), sheet.height()
                p.setPen(QPen(ink, 1.7))
                p.setBrush(Qt.NoBrush)
                # Front view
                fw, fh = sw * 0.36 * reveal, sh * 0.36 * reveal
                fx, fy0 = sx + sw * 0.14, sy + sh * 0.14
                p.drawRect(QRectF(fx, fy0, fw, fh))
                p.drawEllipse(QPointF(fx + fw * 0.5, fy0 + fh * 0.5), fw * 0.22, fw * 0.22)
                # Right view
                rw = sw * 0.16 * reveal
                p.drawRect(QRectF(fx + fw + 18, fy0, rw, fh))
                # Top view
                th = sh * 0.18 * reveal
                p.drawRect(QRectF(fx, fy0 + fh + 16, fw, th))
                # Red 1:1 dimension line
                if reveal > 0.7:
                    p.setPen(QPen(red, 1.2))
                    dy_l = fy0 + fh + th + 26
                    p.drawLine(QPointF(fx, dy_l), QPointF(fx + fw, dy_l))
                    p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                    p.drawText(QRectF(fx, dy_l - 13, fw, 12), Qt.AlignCenter, "90.00 mm")

        elif self._page == 1:
            # Step 2: Left = Bolt Circle PCD animation; Right = Exploded assembly with balloons
            # Left half: Flange + animated PCD
            cx, cy, r_out = w * 0.27, h * 0.52, 58.0
            r_pcd = 38.0
            p.setPen(QPen(ink, 1.8))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), r_out, r_out)
            p.drawEllipse(QPointF(cx, cy), 14.0, 14.0)
            for k in range(6):
                a = math.radians(k * 60.0)
                p.drawEllipse(QPointF(cx + math.cos(a) * r_pcd, cy + math.sin(a) * r_pcd), 5.5, 5.5)
            # Animated red dash-dot PCD circle
            p.setPen(QPen(red, 1.5, Qt.DashDotLine))
            sweep = int(360 * 16 * min(1.0, t * 1.4))
            p.drawArc(QRectF(cx - r_pcd, cy - r_pcd, r_pcd * 2, r_pcd * 2), 90 * 16, -sweep)
            # PCD callout
            p.setPen(QPen(red, 1.4))
            lx, ly = cx + r_pcd * 0.72, cy - r_pcd * 0.72
            ex, ey = cx + 64, cy - 58
            p.drawLine(QPointF(lx, ly), QPointF(ex, ey))
            p.drawLine(QPointF(ex, ey), QPointF(ex + 72, ey))
            p.setFont(QFont("Segoe UI", 8, QFont.Bold))
            p.drawText(QRectF(ex + 2, ey - 14, 88, 13), Qt.AlignLeft | Qt.AlignVCenter, "PCD Ø 50 (6x)")

            # Right half: Exploded 3-part stack
            exp = 0.5 - 0.5 * math.cos(t * 2.0 * math.pi)  # smooth 0..1..0
            ex_c, ey_c = w * 0.74, h * 0.52
            offsets = [-28.0 * exp - 14.0, 0.0, 28.0 * exp + 14.0]
            colors = [accent, green, QColor("#f59e0b")]
            # Trail line
            p.setPen(QPen(accent, 1.1, Qt.DashDotLine))
            p.drawLine(QPointF(ex_c, ey_c + offsets[0]), QPointF(ex_c, ey_c + offsets[2]))
            for idx, dy_o in enumerate(offsets):
                ry = ey_c + dy_o
                p.setPen(QPen(ink, 1.5))
                p.setBrush(QColor(colors[idx].red(), colors[idx].green(), colors[idx].blue(), 75))
                p.drawRoundedRect(QRectF(ex_c - 34, ry - 9, 68, 18), 4, 4)
                # Numbered balloon
                bx, by = ex_c + 56, ry
                p.setPen(QPen(ink, 1.1))
                p.drawLine(QPointF(ex_c + 34, ry), QPointF(bx - 10, by))
                p.setBrush(bg)
                p.drawEllipse(QPointF(bx, by), 10, 10)
                p.setFont(QFont("Segoe UI", 8, QFont.Bold))
                p.drawText(QRectF(bx - 10, by - 10, 20, 20), Qt.AlignCenter, str(idx + 1))

        else:
            # Step 3: 3 Export cards pulsing sequentially (PDF 1:1, Laser DXF, SVG/PNG)
            cards = [
                ("PDF 1:1", "Auto-Tiling\n50 mm bar", red),
                ("DXF Laser/CAM", "Closed LWPOLYLINE\n5 CAD layers", accent),
                ("SVG / PNG", "300 DPI\nVector 1:1", green),
            ]
            active_idx = int(t * 3.0) % 3
            cw = min(148.0, (w - 64.0) / 3.0)
            ch = 112.0
            gap = 14.0
            total_w = cw * 3.0 + gap * 2.0
            x0 = (w - total_w) * 0.5
            y0 = (h - ch) * 0.5
            for i, (title, sub, col) in enumerate(cards):
                is_act = (i == active_idx)
                dy_lift = -5.0 if is_act else 0.0
                r = QRectF(x0 + i * (cw + gap), y0 + dy_lift, cw, ch)
                p.setPen(QPen(col if is_act else border, 2.2 if is_act else 1.2))
                p.setBrush(QColor(col.red(), col.green(), col.blue(), 34 if is_act else 14))
                p.drawRoundedRect(r, 10, 10)
                p.setPen(col if is_act else ink)
                p.setFont(QFont("Segoe UI", 10, QFont.Bold))
                p.drawText(QRectF(r.x() + 6, r.y() + 18, r.width() - 12, 26), Qt.AlignCenter, title)
                p.setPen(ink)
                p.setFont(QFont("Segoe UI", 8.5))
                p.drawText(QRectF(r.x() + 6, r.y() + 48, r.width() - 12, 46), Qt.AlignCenter, sub)


class QuickStartDialog(QDialog):
    """3-step animated onboarding dialog shown on first launch (and re-openable from Help)."""

    def __init__(self, parent=None, show_dont_show: bool = True):
        super().__init__(parent)
        self._lang = "en"
        if parent is not None and hasattr(parent, "app_settings"):
            self._lang = str(parent.app_settings.get("language", "en") or "en")
        tr = _QUICKSTART_I18N.get(self._lang, _QUICKSTART_I18N["en"])
        self._tr = tr
        self._page_idx = 0
        self._skipped_for_now = False
        self._light = bool(getattr(parent, "ui_light_mode", False))

        self.setWindowTitle(tr["win_title"])
        self.setMinimumSize(560, 470)
        self.resize(600, 495)
        self.setModal(True)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(10)

        # Header row
        hdr = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        lbl_h = QLabel(f"Cota3D  v{APP_VERSION}")
        lbl_h.setStyleSheet("font-size: 16px; font-weight: 700;")
        lbl_s = QLabel(tr["subtitle"])
        lbl_s.setStyleSheet("font-size: 11.5px; color: #8b929e;")
        title_box.addWidget(lbl_h)
        title_box.addWidget(lbl_s)
        hdr.addLayout(title_box, 1)

        self.lbl_step = QLabel("")
        self.lbl_step.setStyleSheet("font-size: 11px; font-weight: 600; color: #38bdf8;")
        hdr.addWidget(self.lbl_step, 0, Qt.AlignRight | Qt.AlignTop)
        lay.addLayout(hdr)

        # Animated vector preview
        self.anim = _QuickStartAnimWidget(light_mode=self._light, parent=self)
        lay.addWidget(self.anim)

        # Step title + 3 concise bullet points
        self.lbl_page_title = QLabel("")
        self.lbl_page_title.setStyleSheet("font-size: 14px; font-weight: 700; padding-top: 2px;")
        lay.addWidget(self.lbl_page_title)

        self.lbl_bullets = QLabel("")
        self.lbl_bullets.setWordWrap(True)
        self.lbl_bullets.setTextFormat(Qt.RichText)
        self.lbl_bullets.setStyleSheet("font-size: 12px; line-height: 1.48;")
        lay.addWidget(self.lbl_bullets, 1)

        # Step dots indicator
        self.lbl_dots = QLabel("")
        self.lbl_dots.setAlignment(Qt.AlignCenter)
        self.lbl_dots.setStyleSheet("font-size: 13px; letter-spacing: 6px; color: #38bdf8;")
        lay.addWidget(self.lbl_dots)

        # Footer controls
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.chk_dont_show = QCheckBox(tr["dont_show"])
        self.chk_dont_show.setChecked(False)
        self.chk_dont_show.setVisible(bool(show_dont_show))
        foot.addWidget(self.chk_dont_show)
        foot.addStretch(1)

        self.btn_skip = QPushButton(tr["skip"])
        self.btn_skip.setVisible(bool(show_dont_show))
        self.btn_skip.clicked.connect(self._on_skip)
        foot.addWidget(self.btn_skip)

        self.btn_prev = QPushButton(tr["prev"])
        self.btn_prev.clicked.connect(self._on_prev)
        foot.addWidget(self.btn_prev)

        self.btn_next = QPushButton(tr["next"])
        self.btn_next.setObjectName("primaryBtn")
        self.btn_next.clicked.connect(self._on_next)
        foot.addWidget(self.btn_next)
        lay.addLayout(foot)

        self._refresh_page()

    def _refresh_page(self):
        pages = self._tr["pages"]
        tot = len(pages)
        title, bullets = pages[self._page_idx]
        self.lbl_step.setText(self._tr["step_fmt"].format(cur=self._page_idx + 1, tot=tot))
        self.lbl_page_title.setText(title)
        html = "<ul style='margin:4px 0 0 16px; padding:0;'>" + "".join(
            f"<li style='margin-bottom:6px;'>{b}</li>" for b in bullets
        ) + "</ul>"
        self.lbl_bullets.setText(html)
        dots = " ".join("●" if i == self._page_idx else "○" for i in range(tot))
        self.lbl_dots.setText(dots)
        self.btn_prev.setEnabled(self._page_idx > 0)
        self.btn_next.setText(self._tr["finish"] if self._page_idx == tot - 1 else self._tr["next"])
        self.anim.set_page(self._page_idx)

    def _on_prev(self):
        if self._page_idx > 0:
            self._page_idx -= 1
            self._refresh_page()

    def _on_next(self):
        if self._page_idx < len(self._tr["pages"]) - 1:
            self._page_idx += 1
            self._refresh_page()
        else:
            self._skipped_for_now = False
            self.accept()

    def _on_skip(self):
        self._skipped_for_now = True
        self.reject()

    def should_hide_permanently(self) -> bool:
        """True if user checked 'Don't show again' or completed the tutorial."""
        if self.chk_dont_show.isChecked():
            return True
        return (not self._skipped_for_now) and (self.result() == QDialog.Accepted)

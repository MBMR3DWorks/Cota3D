"""
renderer.py — Exact-Scale Vector Blueprint Renderer (Screen, Vector PDF, 300 DPI PNG).

Features:
  - Lazy QPainterPath caching per ProjectedView.
  - Configurable IRAM 4502 physical line weights (visible, hidden, dimensions, text).
  - Two engineering title blocks:
      * Compact (14 mm)
      * IRAM 4508 / Technical School (26 mm, fully customizable header/author/project/sheet/reviewer/material)
  - True seamless multi-page poster rendering (single outer border, single A1 calibration bar,
    single bottom-right title block, dashed interior cut/overlap lines + registration crosshairs).
"""

from __future__ import annotations

import datetime
import math
import os
import sys
import time
from typing import Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontDatabase,
    QFontMetricsF,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
    QPolygonF,
)

from engine import ProjectedView
from i18n import (
    BP_I18N as _BP_I18N,
    VIEW_TITLES as _VIEW_TITLES,
    localize_header as _i18n_localize_header,
    localize_sheet_no as _i18n_localize_sheet_no,
    localize_view_title as _i18n_localize_view_title,
    tr_bp,
)
from layout import (
    BlueprintConfig,
    BlueprintLayout,
    CustomDimension,
    ORTHO_VIEWS,
    PlacedView,
    SheetTile,
    bom_table_metrics,
    bom_table_rect_mm,
    bom_table_size_mm,
    format_dim_value,
    view_clearance_rect,
)


THEMES: Dict[str, Dict[str, QColor]] = {
    "white": {
        "bg":        QColor(255, 255, 255),
        "grid_min":  QColor(232, 240, 250),
        "grid_maj":  QColor(205, 220, 242),
        "border":    QColor(15, 65, 145),
        "visible":   QColor(15, 35, 75),
        "hidden":    QColor(125, 145, 175),
        "dim":       QColor(190, 35, 35),
        "cal":       QColor(195, 30, 30),
        "text":      QColor(15, 50, 120),
        "subtext":   QColor(70, 85, 105),
        "tile_cut":  QColor(150, 160, 175),
        "title_bg":  QColor(248, 250, 255),
        "guide":     QColor(210, 222, 240),
    },
    "ink": {
        "bg":        QColor(255, 255, 255),
        "grid_min":  QColor(238, 238, 238),
        "grid_maj":  QColor(214, 214, 214),
        "border":    QColor(17, 17, 17),
        "visible":   QColor(17, 17, 17),
        "hidden":    QColor(110, 110, 110),
        "dim":       QColor(34, 34, 34),
        "cal":       QColor(17, 17, 17),
        "text":      QColor(17, 17, 17),
        "subtext":   QColor(75, 75, 75),
        "tile_cut":  QColor(155, 155, 155),
        "title_bg":  QColor(250, 250, 250),
        "guide":     QColor(220, 220, 220),
    },
    "blueprint": {
        "bg":        QColor(16, 54, 118),
        "grid_min":  QColor(28, 74, 146),
        "grid_maj":  QColor(46, 98, 176),
        "border":    QColor(225, 240, 255),
        "visible":   QColor(255, 255, 255),
        "hidden":    QColor(145, 190, 240),
        "dim":       QColor(255, 220, 110),
        "cal":       QColor(255, 130, 115),
        "text":      QColor(235, 246, 255),
        "subtext":   QColor(175, 210, 248),
        "tile_cut":  QColor(255, 165, 130),
        "title_bg":  QColor(12, 43, 98),
        "guide":     QColor(42, 92, 168),
    },
    "dark": {
        "bg":        QColor(24, 28, 36),
        "grid_min":  QColor(36, 42, 54),
        "grid_maj":  QColor(50, 58, 74),
        "border":    QColor(110, 168, 254),
        "visible":   QColor(235, 242, 252),
        "hidden":    QColor(115, 135, 165),
        "dim":       QColor(255, 125, 105),
        "cal":       QColor(255, 105, 95),
        "text":      QColor(210, 225, 248),
        "subtext":   QColor(145, 160, 185),
        "tile_cut":  QColor(255, 140, 110),
        "title_bg":  QColor(18, 22, 29),
        "guide":     QColor(48, 56, 72),
    },
}


def prebuild_view_paths(
    v: ProjectedView,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> None:
    """Build QPainterPath geometry (safe to invoke from worker QThread so UI never freezes)."""
    if v._cached_vis_path is None:
        vp = QPainterPath()
        xmin, ymax = v.xmin, v.ymax
        for idx, poly in enumerate(v.visible_lines):
            if (idx & 4095) == 0:
                if cancel_check and cancel_check():
                    return
                time.sleep(0)
            if len(poly) < 2:
                continue
            vp.moveTo(float(poly[0, 0]) - xmin, ymax - float(poly[0, 1]))
            for i in range(1, len(poly)):
                vp.lineTo(float(poly[i, 0]) - xmin, ymax - float(poly[i, 1]))
        v._cached_vis_path = vp

    if v._cached_hid_path is None:
        hp = QPainterPath()
        xmin, ymax = v.xmin, v.ymax
        for idx, poly in enumerate(v.hidden_lines):
            if (idx & 4095) == 0:
                if cancel_check and cancel_check():
                    return
                time.sleep(0)
            if len(poly) < 2:
                continue
            hp.moveTo(float(poly[0, 0]) - xmin, ymax - float(poly[0, 1]))
            for i in range(1, len(poly)):
                hp.lineTo(float(poly[i, 0]) - xmin, ymax - float(poly[i, 1]))
        v._cached_hid_path = hp


def _get_cached_paths(v: ProjectedView):
    if v._cached_vis_path is None or v._cached_hid_path is None:
        prebuild_view_paths(v)
    return v._cached_vis_path, v._cached_hid_path


_LOADED_TECH_FONT_FAMILY: Optional[str] = None
_TECH_FONTS_CHECKED: bool = False
_ACTIVE_BLUEPRINT_FONT_PREF: str = "tecnico"


def ensure_technical_fonts_loaded(fonts_dir: Optional[str] = None) -> Optional[str]:
    """Load bundled IRAM 4503 technical fonts (e.g. Tecnico) into Qt if present."""
    global _LOADED_TECH_FONT_FAMILY, _TECH_FONTS_CHECKED
    if fonts_dir is None and _TECH_FONTS_CHECKED:
        return _LOADED_TECH_FONT_FAMILY
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        return None
    if fonts_dir is None:
        _TECH_FONTS_CHECKED = True
        base_dirs = [getattr(sys, "_MEIPASS", ""), os.path.dirname(os.path.abspath(__file__))]
        cand_dirs = [os.path.join(d, "assets", "fonts") for d in base_dirs if d]
    else:
        cand_dirs = [fonts_dir]

    families: List[str] = []
    for fdir in cand_dirs:
        if not os.path.isdir(fdir):
            continue
        for fname in sorted(os.listdir(fdir)):
            if not fname.lower().endswith((".ttf", ".otf")):
                continue
            fpath = os.path.join(fdir, fname)
            fid = QFontDatabase.addApplicationFont(fpath)
            if fid != -1:
                families.extend(QFontDatabase.applicationFontFamilies(fid))

    chosen: Optional[str] = None
    for fam in families:
        if "tecnico" in fam.lower():
            chosen = fam
            break
    if chosen is None and families:
        chosen = families[0]
    if fonts_dir is None and chosen:
        _LOADED_TECH_FONT_FAMILY = chosen
    return chosen


def resolve_blueprint_font_family(font_pref: str = "tecnico") -> str:
    """Return active Qt font family for blueprint text (Tecnico IRAM 4503 or monospace fallback)."""
    pref = str(font_pref or "tecnico").lower()
    if pref != "mono":
        tech = ensure_technical_fonts_loaded()
        if tech:
            return tech
    return "Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono"


def resolve_blueprint_font_style(font_pref: str = "tecnico", base_bold: bool = False) -> Tuple[str, bool, bool]:
    """Return (family, is_bold, is_italic) for all Tecnico IRAM 4503 variants and monospace."""
    pref = str(font_pref or "tecnico").lower()
    fam = resolve_blueprint_font_family(pref)
    if pref == "tecnico_italic":
        return fam, bool(base_bold), True
    if pref == "tecnico_bold":
        return fam, True, False
    if pref == "tecnico_bold_italic":
        return fam, True, True
    return fam, bool(base_bold), False


def _draw_text_mm(
    p: QPainter,
    x: float,
    y: float,
    text: str,
    mm_height: float,
    color: QColor,
    bold: bool = False,
    align: Qt.AlignmentFlag = Qt.AlignLeft | Qt.AlignVCenter,
    box_w: float = 120.0,
    box_h: float = 10.0,
    auto_fit: bool = True,
) -> None:
    """Draw crisp text scaled cleanly in exact mm height, auto-fitting inside box_w without early clipping."""
    if not text:
        return
    p.save()
    p.setPen(color)
    base_px = 100
    pref = _ACTIVE_BLUEPRINT_FONT_PREF
    has_cjk = any(ord(ch) > 0x2E7F for ch in text)
    if has_cjk:
        if sys.platform.startswith("win"):
            fam = "Microsoft YaHei UI"
        elif sys.platform == "darwin":
            fam = "PingFang SC"
        else:
            fam = "Noto Sans CJK SC"
        is_bold, is_italic = bool(bold), False
    else:
        fam, is_bold, is_italic = resolve_blueprint_font_style(pref, base_bold=bold)
    f = QFont(fam)
    f.setStyleHint(QFont.SansSerif if has_cjk else (QFont.TypeWriter if pref == "mono" or fam in ("Consolas", "DejaVu Sans Mono") else QFont.SansSerif))
    f.setPixelSize(base_px)
    f.setBold(is_bold)
    f.setItalic(is_italic)

    fm = QFontMetricsF(f)
    cap_h = float(fm.capHeight()) if hasattr(fm, "capHeight") else 72.0
    if not (50.0 <= cap_h <= 95.0):
        cap_h = 72.0
    scale = max(0.005, mm_height / cap_h)

    if auto_fit and box_w > 2.0:
        adv_mm = fm.horizontalAdvance(text) * scale
        if adv_mm > box_w - 0.8:
            scale *= (box_w - 0.8) / adv_mm

    p.setFont(f)
    p.translate(x, y)
    p.scale(scale, scale)
    rect = QRectF(0.0, -box_h / (2.0 * scale), box_w / scale, box_h / scale)
    if align & Qt.AlignHCenter:
        rect.moveLeft(-box_w / (2.0 * scale))
    elif align & Qt.AlignRight:
        rect.moveLeft(-box_w / scale)
    p.drawText(rect, align, text)
    p.restore()


def _draw_arrow_dim(
    p: QPainter,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    label: str,
    color: QColor,
    line_w: float = 0.22,
    text_mm: float = 2.6,
    horizontal: bool = True,
) -> None:
    pen = QPen(color, line_w)
    p.setPen(pen)
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))

    # Scale arrowhead slightly with line weight
    aw = max(1.4, 1.8 * (line_w / 0.22) ** 0.4)
    ah = max(0.45, 0.55 * (line_w / 0.22) ** 0.4)
    if horizontal:
        if abs(x2 - x1) > 4.5:
            p.drawLine(QPointF(x1, y1), QPointF(x1 + aw, y1 - ah))
            p.drawLine(QPointF(x1, y1), QPointF(x1 + aw, y1 + ah))
            p.drawLine(QPointF(x2, y2), QPointF(x2 - aw, y2 - ah))
            p.drawLine(QPointF(x2, y2), QPointF(x2 - aw, y2 + ah))
        p.drawLine(QPointF(x1, y1 - 1.5), QPointF(x1, y1 + 1.5))
        p.drawLine(QPointF(x2, y2 - 1.5), QPointF(x2, y2 + 1.5))
        _draw_text_mm(
            p,
            (x1 + x2) * 0.5,
            y1 - (text_mm * 0.85),
            label,
            mm_height=text_mm,
            color=color,
            bold=True,
            align=Qt.AlignHCenter | Qt.AlignVCenter,
            box_w=46.0,
            box_h=text_mm * 2.2,
        )
    else:
        if abs(y2 - y1) > 4.5:
            p.drawLine(QPointF(x1, y1), QPointF(x1 - ah, y1 + aw))
            p.drawLine(QPointF(x1, y1), QPointF(x1 + ah, y1 + aw))
            p.drawLine(QPointF(x2, y2), QPointF(x2 - ah, y2 - aw))
            p.drawLine(QPointF(x2, y2), QPointF(x2 + ah, y2 - aw))
        p.drawLine(QPointF(x1 - 1.5, y1), QPointF(x1 + 1.5, y1))
        p.drawLine(QPointF(x2 - 1.5, y2), QPointF(x2 + 1.5, y2))
        p.save()
        p.translate(x1 - (text_mm * 0.92), (y1 + y2) * 0.5)
        p.rotate(-90.0)
        _draw_text_mm(
            p,
            0.0,
            0.0,
            label,
            mm_height=text_mm,
            color=color,
            bold=True,
            align=Qt.AlignHCenter | Qt.AlignVCenter,
            box_w=46.0,
            box_h=text_mm * 2.2,
        )
        p.restore()


# ---------------------------------------------------------------------------
# Blueprint Localization (8 Languages via i18n.py) & Standard Qt Page Layout Helper
# ---------------------------------------------------------------------------

def bp_i18n(cfg: Optional[BlueprintConfig]) -> Dict[str, str]:
    return tr_bp(getattr(cfg, "lang", "es") if cfg is not None else "es")


def localize_view_label(view_name: str, raw_label: str, lang: str = "es") -> str:
    return _i18n_localize_view_title(view_name, raw_label, lang)


def localize_default_header(header: str, lang: str = "es") -> str:
    return _i18n_localize_header(header, lang)


def localize_default_sheet_no(sheet_no: str, lang: str = "es") -> str:
    return _i18n_localize_sheet_no(sheet_no, lang)


_QT_PAGE_SIZE_IDS = {
    "A5": QPageSize.A5,
    "A4": QPageSize.A4,
    "A3": QPageSize.A3,
    "A2": QPageSize.A2,
    "A1": QPageSize.A1,
    "A0": QPageSize.A0,
    "CARTA": QPageSize.Letter,
    "LETTER": QPageSize.Letter,
    "OFICIO": QPageSize.Legal,
    "LEGAL": QPageSize.Legal,
    "TABLOIDE": QPageSize.Tabloid,
    "TABLOID": QPageSize.Tabloid,
}


def make_qt_page_layout(
    paper_w_mm: float,
    paper_h_mm: float,
    paper_size_name: str = "",
) -> QPageLayout:
    """
    Build a standards-compliant QPageLayout for QPdfWriter and QPrinter.
    Maps standard paper names (A4, A3, Letter/Carta, Legal, Tabloid, etc.) to
    native QPageSize.PageSizeId + proper Landscape/Portrait orientation so OS
    PDF/print drivers (e.g. Microsoft Print to PDF) never reject custom page
    sizes or fall back to mismatched Portrait Letter/A4 and clip the drawing.
    """
    is_landscape = float(paper_w_mm) > float(paper_h_mm) + 0.1
    orient = QPageLayout.Landscape if is_landscape else QPageLayout.Portrait
    key = str(paper_size_name or "").strip().upper()
    ps_id = _QT_PAGE_SIZE_IDS.get(key)
    if ps_id is not None:
        ps = QPageSize(ps_id)
    else:
        # Match by physical portrait dimensions (within 1.5 mm tolerance)
        short_mm = min(float(paper_w_mm), float(paper_h_mm))
        long_mm = max(float(paper_w_mm), float(paper_h_mm))
        matched_id = None
        for cand_id in (
            QPageSize.A4, QPageSize.Letter, QPageSize.A3, QPageSize.Legal,
            QPageSize.Tabloid, QPageSize.A5, QPageSize.A2, QPageSize.A1, QPageSize.A0,
        ):
            sz = QPageSize.size(cand_id, QPageSize.Millimeter)
            if abs(sz.width() - short_mm) < 1.5 and abs(sz.height() - long_mm) < 1.5:
                matched_id = cand_id
                break
        if matched_id is not None:
            ps = QPageSize(matched_id)
        else:
            ps = QPageSize(QSizeF(short_mm, long_mm), QPageSize.Millimeter, "CustomBlueprint")
    pl = QPageLayout(ps, orient, QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Millimeter)
    pl.setMode(QPageLayout.FullPageMode)
    return pl


def _draw_calibration_bar(
    p: QPainter,
    x: float,
    y: float,
    scale: float,
    theme: Dict[str, QColor],
    lang: str = "es",
) -> None:
    bar_mm = 50.0
    h = 2.8
    col = theme["cal"]
    tr = tr_bp(lang)

    p.setPen(QPen(col, 0.25))
    for i in range(5):
        bx = x + i * 10.0
        if i % 2 == 0:
            p.fillRect(QRectF(bx, y, 10.0, h), col)
        else:
            p.drawRect(QRectF(bx, y, 10.0, h))
    p.drawRect(QRectF(x, y, bar_mm, h))

    scale_str = "1:1" if abs(scale - 1.0) < 1e-3 else f"{scale:.2f}:1"
    _draw_text_mm(
        p,
        x + bar_mm + 2.5,
        y + h * 0.5,
        tr["cal_bar"].format(scale=scale_str),
        mm_height=2.4,
        color=col,
        bold=True,
        align=Qt.AlignLeft | Qt.AlignVCenter,
        box_w=135.0,
        box_h=5.0,
    )


def _seg_hits_rect(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    rx0: float,
    ry0: float,
    rx1: float,
    ry1: float,
) -> bool:
    """Return True if segment (x0,y0)-(x1,y1) intersects axis-aligned rect [rx0,rx1]x[ry0,ry1]."""
    dx = x1 - x0
    dy = y1 - y0
    t0, t1 = 0.0, 1.0
    for p_val, q_val in (
        (-dx, x0 - rx0),
        (dx, rx1 - x0),
        (-dy, y0 - ry0),
        (dy, ry1 - y0),
    ):
        if abs(p_val) < 1e-9:
            if q_val < 0.0:
                return False
        else:
            r = q_val / p_val
            if p_val < 0.0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def compute_exploded_balloons(
    pv: PlacedView,
    cfg: BlueprintConfig,
    layout: Optional[BlueprintLayout] = None,
) -> List[Tuple[int, float, float, float, float, float, float]]:
    """
    Compute (item_no, ax_mm, ay_mm, bx_mm, by_mm, r_b, font_h) for exploded view balloons,
    combining automatic non-crossing placement with any user manual relative offsets.
    """
    v = pv.view
    anchors = getattr(v, "part_anchors", None)
    if not anchors:
        return []
    s = pv.scale
    cx = pv.x + pv.w * 0.5
    cy = pv.y + pv.h * 0.5

    # Build 2D canvas-mm part rects & pick outermost instance per BOM item
    part_rects_mm: List[Tuple[int, float, float, float, float]] = []
    best_by_item: Dict[int, Tuple[float, float, float, float, float, float, float]] = {}
    for anc in anchors:
        ax_mm = pv.x + (anc.anchor_xy[0] - v.xmin) * s
        ay_mm = pv.y + (v.ymax - anc.anchor_xy[1]) * s
        b2 = getattr(anc, "bbox_2d", None)
        if b2 and len(b2) == 4:
            rx0 = pv.x + (float(b2[0]) - v.xmin) * s
            rx1 = pv.x + (float(b2[1]) - v.xmin) * s
            ry0 = pv.y + (v.ymax - float(b2[3])) * s
            ry1 = pv.y + (v.ymax - float(b2[2])) * s
        else:
            rx0, rx1, ry0, ry1 = ax_mm - 2.0, ax_mm + 2.0, ay_mm - 2.0, ay_mm + 2.0
        part_rects_mm.append((int(anc.item_no), rx0, ry0, rx1, ry1))
        d2 = (ax_mm - cx) ** 2 + (ay_mm - cy) ** 2
        cur = best_by_item.get(anc.item_no)
        if cur is None or d2 > cur[2]:
            best_by_item[anc.item_no] = (ax_mm, ay_mm, d2, rx0, ry0, rx1, ry1)

    if not best_by_item:
        return []

    n_items = len(best_by_item)
    r_b = 3.0 if n_items <= 10 else (2.6 if n_items <= 18 else 2.3)
    font_h = 2.3 if r_b >= 2.9 else (2.0 if r_b >= 2.5 else 1.85)
    d_min = 2.0 * r_b + 1.2

    halo = 11.5 if n_items <= 10 else 13.5
    vx0, vx1 = pv.x - 5.5, pv.x + pv.w + 5.5
    vy0, vy1 = pv.y - 5.0, pv.y + pv.h + 5.5
    hx0, hx1 = pv.x - halo, pv.x + pv.w + halo
    hy0, hy1 = pv.y - (halo + 1.5), pv.y + pv.h + halo

    # Hard drawable sheet bounds so balloons NEVER leave margins
    usable_h = 1e9
    if layout is not None:
        usable_h = (layout.canvas_h - layout.title_h) if layout.is_mosaic else layout.canvas_h
        sheet_x0 = r_b + 1.5
        sheet_x1 = max(sheet_x0 + 1.0, layout.canvas_w - r_b - 1.5)
        sheet_y0 = r_b + 1.5
        sheet_y1 = max(sheet_y0 + 1.0, usable_h - r_b - 1.5)
        hx0 = max(sheet_x0, min(sheet_x1, hx0))
        hx1 = max(hx0, min(sheet_x1, hx1))
        hy0 = max(sheet_y0, min(sheet_y1, hy0))
        hy1 = max(hy0, min(sheet_y1, hy1))
    else:
        sheet_x0, sheet_y0, sheet_x1, sheet_y1 = -1e6, -1e6, 1e6, 1e6

    # Obstacles in canvas mm that balloons must stay clear of
    obstacles: List[Tuple[float, float, float, float]] = []
    if layout is not None:
        if cfg.show_calibration:
            obstacles.append((2.5, 2.0, 128.0, 8.2))
        bom_r = bom_table_rect_mm(cfg, layout.draw_w, has_exploded=True, draw_h=layout.draw_h)
        if bom_r is not None:
            obstacles.append(bom_r)
        for opv in layout.placed_views:
            if opv is not pv:
                obstacles.append(view_clearance_rect(opv, cfg, None))
        if layout.is_mosaic:
            tb_w = min(185.0, layout.draw_w)
            obstacles.append((layout.canvas_w - tb_w - 1.0, layout.canvas_h - layout.title_h - 1.0, layout.canvas_w, layout.canvas_h))

    title_half_w = max(pv.w * 0.5, 32.0) + r_b + 1.0
    ang_dirs = [(math.cos(k * math.pi / 6.0), math.sin(k * math.pi / 6.0)) for k in range(12)]

    def _candidate_cost(item_no: int, ax_c: float, ay_c: float, bx_c: float, by_c: float, ux: float, uy: float, ux_out: float, uy_out: float) -> float:
        cost = 1.8 * math.hypot(bx_c - ax_c, by_c - ay_c) - 4.0 * (ux * ux_out + uy * uy_out)
        p_pad = r_b + 1.2
        for o_item, orx0, ory0, orx1, ory1 in part_rects_mm:
            if (orx0 - p_pad) < bx_c < (orx1 + p_pad) and (ory0 - p_pad) < by_c < (ory1 + p_pad):
                cost += 12000.0
            if o_item != item_no and _seg_hits_rect(ax_c, ay_c, bx_c, by_c, orx0 - 0.5, ory0 - 0.5, orx1 + 0.5, ory1 + 0.5):
                cost += 2500.0
        ob_pad = r_b + 1.0
        for ox0, oy0, ox1, oy1 in obstacles:
            if (ox0 - ob_pad) < bx_c < (ox1 + ob_pad) and (oy0 - ob_pad) < by_c < (oy1 + ob_pad):
                cost += 12000.0
            if _seg_hits_rect(ax_c, ay_c, bx_c, by_c, ox0, oy0, ox1, oy1):
                cost += 1200.0
        if cfg.show_labels and layout is not None:
            if abs(bx_c - cx) < title_half_w and (by_c < (r_b + 7.2) or (pv.y - 7.5 <= by_c <= pv.y + 1.0)):
                cost += 800.0
        return cost

    nodes: List[List[float]] = []  # [item_no, ax, ay, bx, by]
    for item_no in sorted(best_by_item.keys()):
        ax_orig, ay_orig, _, rx0, ry0, rx1, ry1 = best_by_item[item_no]
        rcx, rcy = 0.5 * (rx0 + rx1), 0.5 * (ry0 + ry1)
        rw, rh = max(1.0, rx1 - rx0), max(1.0, ry1 - ry0)
        dx_out, dy_out = rcx - cx, rcy - cy
        dn_out = math.hypot(dx_out, dy_out)
        ux_out, uy_out = (dx_out / dn_out, dy_out / dn_out) if dn_out > 1e-4 else (0.7071, -0.7071)

        cands_pos: List[Tuple[float, float, float, float, float]] = []
        for ux, uy in ang_dirs:
            tx_p = (0.5 * rw / abs(ux)) if abs(ux) > 1e-6 else 1e9
            ty_p = (0.5 * rh / abs(uy)) if abs(uy) > 1e-6 else 1e9
            t_part = min(tx_p, ty_p)
            ax_c = rcx + ux * (t_part * 0.52)
            ay_c = rcy + uy * (t_part * 0.52)
            for pad_out in (r_b + 5.5, r_b + 10.5):
                bx_c = max(hx0, min(hx1, rcx + ux * (t_part + pad_out)))
                by_c = max(hy0, min(hy1, rcy + uy * (t_part + pad_out)))
                c_val = _candidate_cost(item_no, ax_c, ay_c, bx_c, by_c, ux, uy, ux_out, uy_out)
                cands_pos.append((c_val, ax_c, ay_c, bx_c, by_c))

        # View-perimeter ray fallback
        dx = ax_orig - cx
        dy = ay_orig - cy
        if math.hypot(dx, dy) < 1e-4:
            ang = 2.0 * math.pi * (item_no % 8) / 8.0
            dx, dy = math.cos(ang), math.sin(ang)
        dn = math.hypot(dx, dy)
        ux_f, uy_f = dx / dn, dy / dn
        tx = ((vx1 - cx) / dx) if dx > 1e-6 else (((vx0 - cx) / dx) if dx < -1e-6 else 1e9)
        ty = ((vy1 - cy) / dy) if dy > 1e-6 else (((vy0 - cy) / dy) if dy < -1e-6 else 1e9)
        t_edge = max(1.0, min(tx, ty))
        bx_f = max(hx0, min(hx1, cx + dx * t_edge))
        by_f = max(hy0, min(hy1, cy + dy * t_edge))
        cands_pos.append((_candidate_cost(item_no, ax_orig, ay_orig, bx_f, by_f, ux_f, uy_f, ux_out, uy_out), ax_orig, ay_orig, bx_f, by_f))

        _, best_ax, best_ay, best_bx, best_by = min(cands_pos, key=lambda t: t[0])
        nodes.append([float(item_no), best_ax, best_ay, best_bx, best_by])

    # Iterative separation pass: non-overlapping balloons, border sliding, obstacle & part avoidance, title clearance
    part_pad = r_b + 0.8
    for _ in range(55):
        for i in range(len(nodes)):
            for j in range(i + 1, len(nodes)):
                ddx = nodes[j][3] - nodes[i][3]
                ddy = nodes[j][4] - nodes[i][4]
                dist = math.hypot(ddx, ddy)
                if dist < d_min:
                    if dist < 1e-4:
                        ux, uy = 1.0, 0.0
                    else:
                        ux, uy = ddx / dist, ddy / dist
                    push = 0.52 * (d_min - dist) + 0.06
                    nodes[i][3] -= ux * push
                    nodes[i][4] -= uy * push
                    nodes[j][3] += ux * push
                    nodes[j][4] += uy * push

                    # Tangential border sliding when clamped near the same sheet edge
                    near_x_edge = (nodes[i][3] <= hx0 + 0.6 and nodes[j][3] <= hx0 + 0.6) or (
                        nodes[i][3] >= hx1 - 0.6 and nodes[j][3] >= hx1 - 0.6
                    )
                    near_y_edge = (nodes[i][4] <= hy0 + 0.6 and nodes[j][4] <= hy0 + 0.6) or (
                        nodes[i][4] >= hy1 - 0.6 and nodes[j][4] >= hy1 - 0.6
                    )
                    if near_x_edge and abs(ddy) < d_min:
                        s_dir = -1.0 if nodes[i][4] <= nodes[j][4] else 1.0
                        t_push = 0.5 * (d_min - abs(ddy)) + 0.25
                        nodes[i][4] += s_dir * t_push
                        nodes[j][4] -= s_dir * t_push
                    if near_y_edge and abs(ddx) < d_min:
                        s_dir = -1.0 if nodes[i][3] <= nodes[j][3] else 1.0
                        t_push = 0.5 * (d_min - abs(ddx)) + 0.25
                        nodes[i][3] += s_dir * t_push
                        nodes[j][3] -= s_dir * t_push

            # Keep balloons clear of every obstacle (other views, BOM, calibration bar, title block) & part geometry
            ob_pad = r_b + 1.0
            for ox0, oy0, ox1, oy1 in obstacles:
                ex0, ey0, ex1, ey1 = ox0 - ob_pad, oy0 - ob_pad, ox1 + ob_pad, oy1 + ob_pad
                bx, by = nodes[i][3], nodes[i][4]
                if ex0 < bx < ex1 and ey0 < by < ey1:
                    cands = [
                        (abs(bx - ex0), ex0, by),
                        (abs(ex1 - bx), ex1, by),
                        (abs(by - ey0), bx, ey0),
                        (abs(ey1 - by), bx, ey1),
                    ]
                    valid_c = [
                        (d, nx, ny)
                        for d, nx, ny in cands
                        if hx0 - 1e-4 <= nx <= hx1 + 1e-4 and hy0 - 1e-4 <= ny <= hy1 + 1e-4
                    ]
                    _, best_nx, best_ny = min(valid_c or cands, key=lambda t: t[0])
                    nodes[i][3] = best_nx
                    nodes[i][4] = best_ny

            for _o_item, prx0, pry0, prx1, pry1 in part_rects_mm:
                ex0, ey0, ex1, ey1 = prx0 - part_pad, pry0 - part_pad, prx1 + part_pad, pry1 + part_pad
                bx, by = nodes[i][3], nodes[i][4]
                if ex0 < bx < ex1 and ey0 < by < ey1:
                    cands = [
                        (abs(bx - ex0), ex0, by),
                        (abs(ex1 - bx), ex1, by),
                        (abs(by - ey0), bx, ey0),
                        (abs(ey1 - by), bx, ey1),
                    ]
                    valid_c = [
                        (d, nx, ny)
                        for d, nx, ny in cands
                        if hx0 - 1e-4 <= nx <= hx1 + 1e-4 and hy0 - 1e-4 <= ny <= hy1 + 1e-4
                    ]
                    _, best_nx, best_ny = min(valid_c or cands, key=lambda t: t[0])
                    nodes[i][3] = best_nx
                    nodes[i][4] = best_ny

            # Top-title headroom guard when view sits near the top of the sheet
            if cfg.show_labels and layout is not None:
                if abs(nodes[i][3] - cx) < title_half_w and nodes[i][4] < (r_b + 7.2):
                    nodes[i][4] = min(hy1, r_b + 7.2)

            nodes[i][3] = max(hx0, min(hx1, nodes[i][3]))
            nodes[i][4] = max(hy0, min(hy1, nodes[i][4]))

    manual_offsets = getattr(cfg, "balloon_offsets", None) or {}
    balloons: List[Tuple[int, float, float, float, float, float, float]] = []
    for item_no_f, ax_mm, ay_mm, bx, by in nodes:
        item_no = int(item_no_f)
        off = manual_offsets.get(item_no)
        if off is None:
            off = manual_offsets.get(str(item_no))
        if off is not None and len(off) >= 2:
            odx, ody = float(off[0]), float(off[1])
            if abs(odx) > 1e-4 or abs(ody) > 1e-4:
                bx = max(sheet_x0, min(sheet_x1, bx + odx))
                by = max(sheet_y0, min(sheet_y1, by + ody))
                part_info = best_by_item.get(item_no)
                if part_info is not None:
                    _, _, _, rx0, ry0, rx1, ry1 = part_info
                    rcx, rcy = 0.5 * (rx0 + rx1), 0.5 * (ry0 + ry1)
                    rw, rh = max(1.0, rx1 - rx0), max(1.0, ry1 - ry0)
                    dx_b, dy_b = bx - rcx, by - rcy
                    dn_b = math.hypot(dx_b, dy_b)
                    if dn_b > 1e-4:
                        ux_b, uy_b = dx_b / dn_b, dy_b / dn_b
                        tx_p = (0.5 * rw / abs(ux_b)) if abs(ux_b) > 1e-6 else 1e9
                        ty_p = (0.5 * rh / abs(uy_b)) if abs(uy_b) > 1e-6 else 1e9
                        t_part = min(tx_p, ty_p)
                        ax_mm = rcx + ux_b * (t_part * 0.52)
                        ay_mm = rcy + uy_b * (t_part * 0.52)
        balloons.append((item_no, ax_mm, ay_mm, bx, by, r_b, font_h))
    return balloons


def _draw_exploded_balloons(
    p: QPainter,
    pv: PlacedView,
    cfg: BlueprintConfig,
    theme: Dict[str, QColor],
    layout: Optional[BlueprintLayout] = None,
) -> List[Tuple[float, float, float]]:
    """Draw Solid Edge-style numbered item balloons strictly inside margins and clear of views/parts/BOM."""
    balloons = compute_exploded_balloons(pv, cfg, layout=layout)
    if not balloons:
        return []

    p.save()
    line_col = theme["text"]
    result_circles: List[Tuple[float, float, float]] = []
    for item_no, ax_mm, ay_mm, bx, by, r_b, font_h in balloons:
        dx = bx - ax_mm
        dy = by - ay_mm
        dist = math.hypot(dx, dy)
        if dist > r_b + 0.3:
            ux, uy = dx / dist, dy / dist
            lx = bx - ux * r_b
            ly = by - uy * r_b
        else:
            lx, ly = bx, by

        p.setPen(QPen(line_col, 0.22, Qt.SolidLine))
        p.drawLine(QPointF(ax_mm, ay_mm), QPointF(lx, ly))

        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(line_col))
        p.drawEllipse(QPointF(ax_mm, ay_mm), 0.55, 0.55)

        p.setPen(QPen(line_col, 0.28, Qt.SolidLine))
        p.setBrush(QBrush(theme["bg"]))
        p.drawEllipse(QPointF(bx, by), r_b, r_b)

        _draw_text_mm(
            p,
            bx,
            by,
            str(item_no),
            mm_height=font_h,
            color=line_col,
            bold=True,
            align=Qt.AlignHCenter | Qt.AlignVCenter,
            box_w=r_b * 1.9,
            box_h=r_b * 1.9,
        )
        result_circles.append((bx, by, r_b))
    p.restore()
    return result_circles


def _draw_bom_table(
    p: QPainter,
    x: float,
    y: float,
    w: float,
    entries: List[object],
    theme: Dict[str, QColor],
    n_cols: int = 1,
    rows_per_col: int = 18,
    hdr_h: float = 5.8,
    row_h: float = 4.6,
    col_gap: float = 2.5,
    lang: str = "es",
) -> None:
    """Draw Solid Edge-style Bill of Materials (BOM) table in top-left of Sheet A1 (1 or 2 columns)."""
    if not entries or w <= 5.0:
        return
    tr = tr_bp(lang)
    n_cols = max(1, int(n_cols))
    rows_per_col = max(1, int(rows_per_col))
    cap = n_cols * rows_per_col
    extra = max(0, len(entries) - cap)
    col_w = w if n_cols == 1 else (w - col_gap * (n_cols - 1)) / n_cols

    f_hdr = 2.0 if hdr_h >= 5.2 else 1.75
    f_row = 1.9 if row_h >= 4.2 else (1.7 if row_h >= 3.8 else 1.55)
    f_sub = max(1.45, f_row - 0.05)

    p.save()
    max_col_h = 0.0
    for ci in range(n_cols):
        start_i = ci * rows_per_col
        col_entries = entries[start_i : start_i + rows_per_col]
        if not col_entries:
            continue
        cx0 = x + ci * (col_w + col_gap)
        col_body_h = len(col_entries) * row_h
        col_h = hdr_h + col_body_h
        max_col_h = max(max_col_h, col_h)

        c1 = cx0 + col_w * 0.12
        c2 = cx0 + col_w * 0.62
        c3 = cx0 + col_w * 0.86

        p.fillRect(QRectF(cx0, y, col_w, hdr_h), theme["title_bg"])
        p.fillRect(QRectF(cx0, y + hdr_h, col_w, col_body_h), theme["bg"])

        p.setPen(QPen(theme["border"], 0.40))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(cx0, y, col_w, col_h))

        p.setPen(QPen(theme["border"], 0.30))
        p.drawLine(QPointF(cx0, y + hdr_h), QPointF(cx0 + col_w, y + hdr_h))

        p.setPen(QPen(theme["border"], 0.22))
        p.drawLine(QPointF(c1, y), QPointF(c1, y + col_h))
        p.drawLine(QPointF(c2, y), QPointF(c2, y + col_h))
        p.drawLine(QPointF(c3, y), QPointF(c3, y + col_h))

        _draw_text_mm(p, (cx0 + c1) * 0.5, y + hdr_h * 0.5, tr["bom_no"], f_hdr, theme["text"], bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=(c1 - cx0) - 1.0, box_h=hdr_h)
        _draw_text_mm(p, c1 + 1.2, y + hdr_h * 0.5, tr["bom_desc"], f_hdr, theme["text"], bold=True, align=Qt.AlignLeft | Qt.AlignVCenter, box_w=(c2 - c1) - 2.0, box_h=hdr_h)
        _draw_text_mm(p, c2 + 1.2, y + hdr_h * 0.5, tr["bom_mat"], f_hdr, theme["text"], bold=True, align=Qt.AlignLeft | Qt.AlignVCenter, box_w=(c3 - c2) - 2.0, box_h=hdr_h)
        _draw_text_mm(p, (c3 + cx0 + col_w) * 0.5, y + hdr_h * 0.5, tr["bom_qty"], f_hdr, theme["text"], bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=(cx0 + col_w - c3) - 1.0, box_h=hdr_h)

        for ri, e in enumerate(col_entries):
            ry = y + hdr_h + ri * row_h
            if ri > 0:
                p.setPen(QPen(theme["border"], 0.20))
                p.drawLine(QPointF(cx0, ry), QPointF(cx0 + col_w, ry))
            cy_row = ry + row_h * 0.5
            item_no = str(getattr(e, "item_no", start_i + ri + 1))
            name_txt = str(getattr(e, "name", "") or tr["bom_part_fallback"])
            mat_txt = str(getattr(e, "material", "") or "—")
            qty_txt = str(getattr(e, "quantity", 1))

            _draw_text_mm(p, (cx0 + c1) * 0.5, cy_row, item_no, f_row, theme["text"], bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=(c1 - cx0) - 1.0, box_h=row_h)
            _draw_text_mm(p, c1 + 1.2, cy_row, name_txt, f_row, theme["text"], bold=False, align=Qt.AlignLeft | Qt.AlignVCenter, box_w=(c2 - c1) - 2.0, box_h=row_h)
            _draw_text_mm(p, c2 + 1.2, cy_row, mat_txt, f_sub, theme["subtext"], bold=False, align=Qt.AlignLeft | Qt.AlignVCenter, box_w=(c3 - c2) - 2.0, box_h=row_h)
            _draw_text_mm(p, (c3 + cx0 + col_w) * 0.5, cy_row, qty_txt, f_row, theme["text"], bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=(cx0 + col_w - c3) - 1.0, box_h=row_h)

    if extra > 0:
        fy = y + max_col_h
        p.fillRect(QRectF(x, fy, w, 4.2), theme["bg"])
        p.setPen(QPen(theme["border"], 0.30))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(x, fy, w, 4.2))
        _extra_fmt = {
            "es": f"... +{extra} ítem(s) adicionales",
            "en": f"... +{extra} more item(s)",
            "pt": f"... +{extra} item(ns) adicional(is)",
            "de": f"... +{extra} weitere Pos.",
            "fr": f"... +{extra} élément(s) suppl.",
            "it": f"... +{extra} altri elementi",
            "zh": f"... 另有 +{extra} 项",
            "ja": f"... 他 +{extra} 件",
        }
        extra_txt = _extra_fmt.get(str(lang or "en").lower().split("-")[0], _extra_fmt["en"])
        _draw_text_mm(p, x + 2.0, fy + 2.1, extra_txt, 1.7, theme["subtext"], bold=False, align=Qt.AlignLeft | Qt.AlignVCenter, box_w=w - 4.0, box_h=4.0)

    p.restore()


def _draw_view_centerlines(
    p: QPainter,
    pv: PlacedView,
    cfg: BlueprintConfig,
    theme: Dict[str, QColor],
) -> None:
    """Draw IRAM 4502 dash-dot centerlines (+) through detected full holes on orthographic views."""
    if not getattr(cfg, "show_centerlines", True) or pv.view.name not in ORTHO_VIEWS:
        return
    det = getattr(pv.view, "detected_circles", None)
    if not det:
        return
    v = pv.view
    s = pv.scale
    by_center: Dict[Tuple[int, int], Tuple[float, float, float]] = {}
    for cx_m, cy_m, r_m, is_full, is_hid, _as, _sw in det:
        if not is_full or is_hid:
            continue
        r_c = float(r_m) * s
        if r_c < 1.2 or r_c > 1500.0:
            continue
        ccx = pv.x + (float(cx_m) - v.xmin) * s
        ccy = pv.y + (v.ymax - float(cy_m)) * s
        key = (int(round(ccx * 2.0)), int(round(ccy * 2.0)))
        prev = by_center.get(key)
        if prev is None or r_c > prev[2]:
            by_center[key] = (ccx, ccy, r_c)
    if not by_center:
        return

    p.save()
    col_cl = QColor(theme["subtext"])
    col_cl.setAlpha(205)
    pen_cl = QPen(col_cl, max(0.14, cfg.hid_width_mm * 0.85), Qt.CustomDashLine)
    pen_cl.setDashPattern([16.0, 5.0, 3.0, 5.0])
    pen_cl.setCapStyle(Qt.FlatCap)
    p.setPen(pen_cl)
    for ccx, ccy, r_c in by_center.values():
        ext = max(1.8, min(4.5, r_c * 0.25))
        arm = r_c + ext
        p.drawLine(QPointF(ccx - arm, ccy), QPointF(ccx + arm, ccy))
        p.drawLine(QPointF(ccx, ccy - arm), QPointF(ccx, ccy + arm))
    p.restore()


def _draw_placed_view(
    p: QPainter,
    pv: PlacedView,
    cfg: BlueprintConfig,
    theme: Dict[str, QColor],
    layout: Optional[BlueprintLayout] = None,
) -> None:
    global _ACTIVE_BLUEPRINT_FONT_PREF
    prev_fp = _ACTIVE_BLUEPRINT_FONT_PREF
    _ACTIVE_BLUEPRINT_FONT_PREF = getattr(cfg, "blueprint_font", "tecnico") or "tecnico"
    try:
        _draw_placed_view_inner(p, pv, cfg, theme, layout=layout)
    finally:
        _ACTIVE_BLUEPRINT_FONT_PREF = prev_fp


def _draw_placed_view_inner(
    p: QPainter,
    pv: PlacedView,
    cfg: BlueprintConfig,
    theme: Dict[str, QColor],
    layout: Optional[BlueprintLayout] = None,
) -> None:
    v = pv.view
    s = pv.scale
    vis_path, hid_path = _get_cached_paths(v)

    p.save()
    p.translate(pv.x, pv.y)
    p.scale(s, s)

    # Optional technical flat shading (secondary 3D views only)
    if getattr(cfg, "show_shaded", False) and v.name in ("iso", "cavalier", "exploded"):
        sh_data = getattr(v, "shaded_tris", None)
        if sh_data is not None:
            pts2, cols_u8 = sh_data
            xmin, ymax = v.xmin, v.ymax
            hair_w = 0.08 / max(s, 1e-4)
            for ti in range(len(pts2)):
                tri = pts2[ti]
                r, g, b = int(cols_u8[ti, 0]), int(cols_u8[ti, 1]), int(cols_u8[ti, 2])
                qc = QColor(r, g, b)
                p.setBrush(QBrush(qc))
                p.setPen(QPen(qc, hair_w))
                p.drawPolygon(
                    QPolygonF([
                        QPointF(float(tri[0, 0]) - xmin, ymax - float(tri[0, 1])),
                        QPointF(float(tri[1, 0]) - xmin, ymax - float(tri[1, 1])),
                        QPointF(float(tri[2, 0]) - xmin, ymax - float(tri[2, 1])),
                    ])
                )

    p.setBrush(Qt.NoBrush)

    # Explosion trajectory trails
    if v.name == "exploded" and getattr(v, "trail_lines", None):
        pen_tr = QPen(theme["subtext"], max(0.14, cfg.hid_width_mm * 0.85) / max(s, 1e-4), Qt.DashDotLine)
        p.setPen(pen_tr)
        xmin, ymax = v.xmin, v.ymax
        for seg in v.trail_lines:
            if len(seg) >= 2:
                p.drawLine(
                    QPointF(float(seg[0, 0]) - xmin, ymax - float(seg[0, 1])),
                    QPointF(float(seg[1, 0]) - xmin, ymax - float(seg[1, 1])),
                )

    if cfg.show_hidden and not hid_path.isEmpty():
        pen_hid = QPen(theme["hidden"], cfg.hid_width_mm / s, Qt.DashLine)
        pen_hid.setDashPattern([4.0, 3.0])
        pen_hid.setCapStyle(Qt.FlatCap)
        p.setPen(pen_hid)
        p.drawPath(hid_path)

    if not vis_path.isEmpty():
        w_mult = 1.35 if v.name == "section" else 1.0
        pen_vis = QPen(theme["visible"], (cfg.vis_width_mm * w_mult) / s, Qt.SolidLine)
        pen_vis.setCapStyle(Qt.RoundCap)
        pen_vis.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen_vis)
        p.drawPath(vis_path)

    p.restore()

    _draw_view_centerlines(p, pv, cfg, theme)

    drawn_balloons: List[Tuple[float, float, float]] = []
    if v.name == "exploded" and getattr(cfg, "show_balloons", True) and getattr(v, "part_anchors", None):
        drawn_balloons = _draw_exploded_balloons(p, pv, cfg, theme, layout=layout)

    # Draw IRAM 4507 cutting-plane line (A —·— A) on parent orthographic view
    if cfg.section_enabled and v.name in ("front", "top", "right", "left"):
        ax = cfg.section_axis.upper()
        r = max(0.01, min(0.99, cfg.section_ratio))
        draw_h = (ax == "Z" and v.name == "front") or (ax == "Y" and v.name == "top")
        draw_v = (ax == "X" and v.name == "front")
        if draw_h or draw_v:
            pen_sec = QPen(theme["cal"], 0.30, Qt.DashDotLine)
            p.setPen(pen_sec)
            ext = 4.5
            if draw_h:
                cy = pv.y + pv.h * (1.0 - r)
                p.drawLine(QPointF(pv.x - ext, cy), QPointF(pv.x + pv.w + ext, cy))
                # Place "A" cleanly above the cut-line tips so it never collides with vertical dimensions
                _draw_text_mm(p, pv.x - ext + 0.5, cy - 2.3, "A", 2.7, theme["cal"], bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=6.0, box_h=5.0)
                _draw_text_mm(p, pv.x + pv.w + ext - 0.5, cy - 2.3, "A", 2.7, theme["cal"], bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=6.0, box_h=5.0)
            else:
                cx = pv.x + pv.w * r
                p.drawLine(QPointF(cx, pv.y - ext), QPointF(cx, pv.y + pv.h + ext))
                _draw_text_mm(p, cx + 2.3, pv.y - ext + 0.5, "A", 2.7, theme["cal"], bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=6.0, box_h=5.0)
                _draw_text_mm(p, cx + 2.3, pv.y + pv.h + ext - 0.5, "A", 2.7, theme["cal"], bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=6.0, box_h=5.0)

    if cfg.show_labels:
        label_y = pv.y - 4.0
        if v.name == "exploded" and drawn_balloons:
            cx_lbl = pv.x + pv.w * 0.5
            title_band_half = max(pv.w * 0.5, 32.0) + 1.5
            top_hit_ys = [
                by - rb
                for bx, by, rb in drawn_balloons
                if abs(bx - cx_lbl) < (title_band_half + rb) and (by - rb) < (pv.y - 0.5)
            ]
            if top_hit_ys:
                label_y = min(label_y, min(top_hit_ys) - 3.2)
            if layout is not None:
                label_y = max(3.4, label_y)
        _draw_text_mm(
            p,
            pv.x + pv.w * 0.5,
            label_y,
            localize_view_label(v.name, v.label, getattr(cfg, "lang", "es")),
            mm_height=2.7,
            color=theme["text"],
            bold=True,
            align=Qt.AlignHCenter | Qt.AlignVCenter,
            box_w=max(pv.w, 60.0),
            box_h=6.0,
        )

    if cfg.show_dimensions and v.name not in ("iso", "cavalier", "exploded"):
        if v.width > 0.05:
            _draw_arrow_dim(
                p,
                pv.x,
                pv.y + pv.h + 5.5,
                pv.x + pv.w,
                pv.y + pv.h + 5.5,
                format_dim_value(v.width, cfg.dim_unit, decimals=getattr(cfg, "dim_decimals", 2)),
                theme["dim"],
                line_w=cfg.dim_width_mm,
                text_mm=cfg.dim_text_mm,
                horizontal=True,
            )
        if v.height > 0.05:
            _draw_arrow_dim(
                p,
                pv.x - 5.5,
                pv.y,
                pv.x - 5.5,
                pv.y + pv.h,
                format_dim_value(v.height, cfg.dim_unit, decimals=getattr(cfg, "dim_decimals", 2)),
                theme["dim"],
                line_w=cfg.dim_width_mm,
                text_mm=cfg.dim_text_mm,
                horizontal=False,
            )


def _draw_registration_marks(
    p: QPainter,
    layout: BlueprintLayout,
    tile: SheetTile,
    overlap: float,
    theme: Dict[str, QColor],
    show_crosses: bool = True,
) -> None:
    if not layout.is_mosaic:
        return

    dx, dy, dw, dh = layout.draw_x, layout.draw_y, layout.draw_w, layout.draw_h
    col = theme["tile_cut"]
    cut_col = QColor(col)
    cut_col.setAlpha(150)
    p.setPen(QPen(cut_col, 0.10, Qt.DashLine))

    half_ov = overlap * 0.5
    edge_off_y = min(20.0, dh * 0.22)
    edge_off_x = min(20.0, dw * 0.22)
    cross_pts: List[QPointF] = []

    if tile.has_left:
        cx = dx + half_ov
        p.drawLine(QPointF(cx, dy), QPointF(cx, dy + dh))
        cross_pts.extend([QPointF(cx, dy + edge_off_y), QPointF(cx, dy + dh - edge_off_y)])
    if tile.has_right:
        cx = dx + dw - half_ov
        p.drawLine(QPointF(cx, dy), QPointF(cx, dy + dh))
        cross_pts.extend([QPointF(cx, dy + edge_off_y), QPointF(cx, dy + dh - edge_off_y)])
    if tile.has_top:
        cy = dy + half_ov
        p.drawLine(QPointF(dx, cy), QPointF(dx + dw, cy))
        cross_pts.extend([QPointF(dx + edge_off_x, cy), QPointF(dx + dw - edge_off_x, cy)])
    if tile.has_bottom:
        cy = dy + dh - half_ov
        p.drawLine(QPointF(dx, cy), QPointF(dx + dw, cy))
        cross_pts.extend([QPointF(dx + edge_off_x, cy), QPointF(dx + dw - edge_off_x, cy)])

    if tile.has_left and tile.has_top:
        cross_pts.append(QPointF(dx + half_ov, dy + half_ov))
    if tile.has_right and tile.has_top:
        cross_pts.append(QPointF(dx + dw - half_ov, dy + half_ov))
    if tile.has_left and tile.has_bottom:
        cross_pts.append(QPointF(dx + half_ov, dy + dh - half_ov))
    if tile.has_right and tile.has_bottom:
        cross_pts.append(QPointF(dx + dw - half_ov, dy + dh - half_ov))

    if not show_crosses:
        return

    # Exclude crosshairs that fall inside the bottom-right mosaic title block
    tb_rect = None
    if tile.col == layout.cols - 1 and tile.row == layout.rows - 1:
        safe_left = dx + (half_ov + 3.0 if tile.has_left else 0.0)
        tb_w = min(185.0, (dx + dw) - safe_left)
        tb_h = layout.title_h
        tb_rect = QRectF(dx + dw - tb_w - 2.5, dy + dh - tb_h - 2.5, tb_w + 5.0, tb_h + 5.0)

    p.setPen(QPen(col, 0.16, Qt.SolidLine))
    r = 1.8
    for pt in cross_pts:
        if tb_rect is not None and tb_rect.contains(pt):
            continue
        p.drawEllipse(pt, r, r)
        p.drawLine(QPointF(pt.x() - r - 1.0, pt.y()), QPointF(pt.x() + r + 1.0, pt.y()))
        p.drawLine(QPointF(pt.x(), pt.y() - r - 1.0), QPointF(pt.x(), pt.y() + r + 1.0))


def _draw_projection_symbol(
    p: QPainter,
    cx: float,
    cy: float,
    h: float,
    standard: str,
    color: QColor,
) -> None:
    """Draw official ISO-E (1st-angle / IRAM 4501) or ANSI (3rd-angle) projection symbol."""
    p.save()
    r_big = h * 0.42
    r_small = r_big * 0.52
    trap_w = h * 0.78
    gap = h * 0.42

    if standard.upper() == "ANSI":
        # 3rd angle: circles on left, cone on right (small side facing circles)
        circ_x = cx - (trap_w * 0.5 + gap * 0.5)
        cone_x0 = cx + (gap * 0.5 - trap_w * 0.5) + r_big * 0.5
        cone_x1 = cone_x0 + trap_w
        y_left_r, y_right_r = r_small, r_big
    else:
        # ISO 1st angle (IRAM 4501): cone on left (big side facing circles), circles on right
        cone_x0 = cx - (trap_w + gap * 0.5 + r_big) * 0.5
        cone_x1 = cone_x0 + trap_w
        circ_x = cone_x1 + gap + r_big * 0.5
        y_left_r, y_right_r = r_small, r_big

    # Centerlines (thin dash-dot)
    p.setPen(QPen(color, 0.14, Qt.DashDotLine))
    p.drawLine(QPointF(min(cone_x0, circ_x - r_big) - 1.0, cy), QPointF(max(cone_x1, circ_x + r_big) + 1.0, cy))
    p.drawLine(QPointF(circ_x, cy - r_big - 0.8), QPointF(circ_x, cy + r_big + 0.8))

    # Solid geometry
    p.setPen(QPen(color, 0.24, Qt.SolidLine))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(circ_x, cy), r_big, r_big)
    p.drawEllipse(QPointF(circ_x, cy), r_small, r_small)

    poly = QPainterPath()
    poly.moveTo(cone_x0, cy - y_left_r)
    poly.lineTo(cone_x1, cy - y_right_r)
    poly.lineTo(cone_x1, cy + y_right_r)
    poly.lineTo(cone_x0, cy + y_left_r)
    poly.closeSubpath()
    p.drawPath(poly)
    p.restore()


def _normalize_dim_angle(dx: float, dy: float) -> float:
    """Keep rotated dimension labels upright/bottom-to-top (-90° < angle < 89.5°) per IRAM 4513 Fig. IV-13."""
    angle_deg = math.degrees(math.atan2(dy, dx))
    if angle_deg >= 89.5:
        angle_deg -= 180.0
    elif angle_deg < -90.5:
        angle_deg += 180.0
    return angle_deg


def _draw_filled_arrow(
    p: QPainter,
    tip_x: float,
    tip_y: float,
    bx: float,
    by: float,
    aw: float,
    ah: float,
    color: QColor,
) -> None:
    """Draw a filled IRAM 4513 4:1 triangular arrowhead. (bx, by) is unit vector from tip toward base."""
    nx, ny = -by, bx
    path = QPainterPath()
    path.moveTo(tip_x, tip_y)
    path.lineTo(tip_x + bx * aw + nx * ah, tip_y + by * aw + ny * ah)
    path.lineTo(tip_x + bx * aw - nx * ah, tip_y + by * aw - ny * ah)
    path.closeSubpath()
    p.save()
    p.setPen(Qt.NoPen)
    p.setBrush(color)
    p.drawPath(path)
    p.restore()


def _draw_radial_dim(
    p: QPainter,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    color: QColor,
) -> None:
    """Draw an IRAM 4513 compliant Diameter (Ø) or Radius (R) dimension."""
    cx, cy = cd.x1, cd.y1
    lx, ly = cd.x2, cd.y2
    r = max(float(getattr(cd, "radius_mm", 0.0)), 0.2)
    is_diam = (cd.kind == "diameter")

    dx, dy = lx - cx, ly - cy
    dist_c = math.hypot(dx, dy)
    if dist_c < 1e-4:
        ux, uy = 0.7071, -0.7071
        dist_c = r * 1.6
        lx, ly = cx + ux * dist_c, cy + uy * dist_c
    else:
        ux, uy = dx / dist_c, dy / dist_c

    aw = max(1.6, 2.0 * (cfg.dim_width_mm / 0.22) ** 0.4)
    ah = aw * 0.22  # IRAM 4513 ~4:1 sleek filled arrow
    prefix = "Ø " if is_diam else "R "
    u = getattr(cd, "unit", "") or cfg.dim_unit
    txt = cd.label.strip() if cd.label.strip() else format_dim_value(cd.dist_mm, u, prefix, decimals=getattr(cfg, "dim_decimals", 2))

    p.save()
    # 1) Small center crosshair (+) per IRAM 4513 Fig. IV-25 / IV-26 / IV-28
    ch = max(0.8, min(1.8, r * 0.28))
    p.setPen(QPen(color, max(0.14, cfg.dim_width_mm * 0.65), Qt.SolidLine))
    p.drawLine(QPointF(cx - ch, cy), QPointF(cx + ch, cy))
    p.drawLine(QPointF(cx, cy - ch), QPointF(cx, cy + ch))

    p.setPen(QPen(color, max(0.20, cfg.dim_width_mm), Qt.SolidLine))

    rx1, ry1 = cx + ux * r, cy + uy * r
    rx2, ry2 = cx - ux * r, cy - uy * r

    use_internal = (dist_c < r * 0.96) and ((is_diam and r * 2.0 >= aw * 3.8) or (not is_diam and r >= aw * 2.4))

    if use_internal:
        if is_diam:
            p.drawLine(QPointF(rx2, ry2), QPointF(rx1, ry1))
            _draw_filled_arrow(p, rx1, ry1, -ux, -uy, aw, ah, color)
            _draw_filled_arrow(p, rx2, ry2, ux, uy, aw, ah, color)
            mx, my = cx, cy
        else:
            p.drawLine(QPointF(cx, cy), QPointF(rx1, ry1))
            _draw_filled_arrow(p, rx1, ry1, -ux, -uy, aw, ah, color)
            mx, my = 0.5 * (cx + rx1), 0.5 * (cy + ry1)

        angle_deg = _normalize_dim_angle(ux, uy)
        rad = math.radians(angle_deg)
        txt_off = cfg.dim_text_mm * 0.82
        tx = mx + math.sin(rad) * txt_off
        ty = my - math.cos(rad) * txt_off
        p.translate(tx, ty)
        p.rotate(angle_deg)
        tol = (getattr(cd, "tolerance", "") or "").strip()
        _draw_dim_label_with_tol(p, 0.0, 0.0, txt, tol, cfg.dim_text_mm, color, box_w=54.0)
    else:
        ext_dist = max(dist_c, r + aw * 1.8)
        ex, ey = cx + ux * ext_dist, cy + uy * ext_dist
        if is_diam and r * 2.0 >= aw * 3.0:
            p.drawLine(QPointF(rx2, ry2), QPointF(ex, ey))
            _draw_filled_arrow(p, rx1, ry1, -ux, -uy, aw, ah, color)
            _draw_filled_arrow(p, rx2, ry2, ux, uy, aw, ah, color)
        else:
            p.drawLine(QPointF(rx1, ry1), QPointF(ex, ey))
            _draw_filled_arrow(p, rx1, ry1, ux, uy, aw, ah, color)

        tol = (getattr(cd, "tolerance", "") or "").strip()
        extra_chars = (max(len(s) for s in tol.split("/")) + 1) if "/" in tol else (len(tol) + 1 if tol else 0)
        h_dir = 1.0 if ux >= -0.05 else -1.0
        shelf_len = max(9.0, (len(txt) + extra_chars * 0.85) * cfg.dim_text_mm * 0.66 + 3.0)
        sx_end = ex + h_dir * shelf_len
        p.drawLine(QPointF(ex, ey), QPointF(sx_end, ey))

        tx = (ex + sx_end) * 0.5
        ty = ey - cfg.dim_text_mm * 0.84
        _draw_dim_label_with_tol(p, tx, ty, txt, tol, cfg.dim_text_mm, color, box_w=shelf_len + 8.0)
    p.restore()


def _draw_angle_dim(
    p: QPainter,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    color: QColor,
) -> None:
    """Draw an IRAM 4513 angular dimension (∠) defined by vertex (x1,y1) and two arm points (x2,y2), (x3,y3)."""
    vx, vy = cd.x1, cd.y1
    dx1, dy1 = cd.x2 - vx, cd.y2 - vy
    dx2, dy2 = cd.x3 - vx, cd.y3 - vy
    l1 = math.hypot(dx1, dy1)
    l2 = math.hypot(dx2, dy2)
    if l1 < 0.2 or l2 < 0.2:
        return

    u1x, u1y = dx1 / l1, dy1 / l1
    u2x, u2y = dx2 / l2, dy2 / l2
    dot = max(-1.0, min(1.0, u1x * u2x + u1y * u2y))
    ang_deg = math.degrees(math.acos(dot))
    if ang_deg < 0.2:
        return

    r_arc = max(4.0, float(getattr(cd, "radius_mm", 0.0) or 12.0))
    sgn = -1.0 if float(getattr(cd, "offset_mm", 0.0)) < 0.0 else 1.0
    a1x, a1y = sgn * u1x, sgn * u1y
    a2x, a2y = sgn * u2x, sgn * u2y

    cross = a1x * a2y - a1y * a2x
    qt_start_deg = math.degrees(math.atan2(-a1y, a1x))
    qt_span_deg = ang_deg if cross < 0.0 else -ang_deg

    ax1, ay1 = vx + a1x * r_arc, vy + a1y * r_arc
    ax2, ay2 = vx + a2x * r_arc, vy + a2y * r_arc

    p.save()
    ext_col = QColor(color)
    ext_col.setAlpha(185)
    p.setPen(QPen(ext_col, max(0.14, cfg.dim_width_mm * 0.65), Qt.SolidLine))
    over = 1.8
    if sgn < 0.0:
        # Exterior vertical-angle quadrant: project thin extension lines cleanly outside the vertex
        gap = min(1.0, r_arc * 0.2)
        p.drawLine(QPointF(vx + a1x * gap, vy + a1y * gap), QPointF(vx + a1x * (r_arc + over), vy + a1y * (r_arc + over)))
        p.drawLine(QPointF(vx + a2x * gap, vy + a2y * gap), QPointF(vx + a2x * (r_arc + over), vy + a2y * (r_arc + over)))
    else:
        for ax_u, ay_u, arm_l in ((a1x, a1y, l1), (a2x, a2y, l2)):
            if r_arc > arm_l + 0.8:
                gap = min(1.0, (r_arc - arm_l) * 0.35)
                p.drawLine(
                    QPointF(vx + ax_u * (arm_l + gap), vy + ay_u * (arm_l + gap)),
                    QPointF(vx + ax_u * (r_arc + over), vy + ay_u * (r_arc + over)),
                )
            else:
                s0 = max(1.0, r_arc - 1.5)
                p.drawLine(
                    QPointF(vx + ax_u * s0, vy + ay_u * s0),
                    QPointF(vx + ax_u * (r_arc + over), vy + ay_u * (r_arc + over)),
                )

    p.setPen(QPen(color, max(0.22, cfg.dim_width_mm), Qt.SolidLine))
    p.setBrush(Qt.NoBrush)
    p.drawArc(
        QRectF(vx - r_arc, vy - r_arc, 2.0 * r_arc, 2.0 * r_arc),
        int(round(qt_start_deg * 16.0)),
        int(round(qt_span_deg * 16.0)),
    )

    aw = max(1.6, 2.0 * (cfg.dim_width_mm / 0.22) ** 0.4)
    ah = aw * 0.22
    if cross < 0.0:
        t1x, t1y = a1y, -a1x
        t2x, t2y = -a2y, a2x
    else:
        t1x, t1y = -a1y, a1x
        t2x, t2y = a2y, -a2x
    arc_len = r_arc * math.radians(ang_deg)
    if arc_len >= aw * 3.2:
        _draw_filled_arrow(p, ax1, ay1, t1x, t1y, aw, ah, color)
        _draw_filled_arrow(p, ax2, ay2, t2x, t2y, aw, ah, color)
    else:
        # Tight angle arc: external arrows pointing cleanly inward at arc endpoints
        _draw_filled_arrow(p, ax1, ay1, -t1x, -t1y, aw, ah, color)
        _draw_filled_arrow(p, ax2, ay2, -t2x, -t2y, aw, ah, color)

    mx, my = a1x + a2x, a1y + a2y
    mn = math.hypot(mx, my)
    if mn > 1e-4:
        umx, umy = mx / mn, my / mn
    else:
        umx, umy = (-a1y, a1x) if cross >= 0.0 else (a1y, -a1x)

    val_deg = cd.dist_mm if cd.dist_mm > 0.0 else ang_deg
    txt = cd.label.strip() if cd.label.strip() else f"{val_deg:.1f}°"
    extra_tight = cfg.dim_text_mm * 0.65 if arc_len < aw * 3.2 else 0.0
    narrow_push = max(0.0, (60.0 - ang_deg) * 0.075)
    lbl_r = max(
        r_arc + cfg.dim_text_mm * 1.95 + extra_tight,
        r_arc + over + cfg.dim_text_mm * 1.15 + narrow_push,
    )
    _draw_text_mm(
        p,
        vx + umx * lbl_r,
        vy + umy * lbl_r,
        txt,
        mm_height=cfg.dim_text_mm,
        color=color,
        bold=True,
        align=Qt.AlignHCenter | Qt.AlignVCenter,
        box_w=36.0,
        box_h=cfg.dim_text_mm * 2.2,
    )
    p.restore()


def _draw_note_dim(
    p: QPainter,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    color: QColor,
) -> None:
    """Draw a CAD leader note with arrow tip (x1,y1), elbow (x2,y2), horizontal shelf, and label."""
    tx, ty = cd.x1, cd.y1
    ex, ey = cd.x2, cd.y2
    dx, dy = ex - tx, ey - ty
    dist = math.hypot(dx, dy)
    if dist < 0.2:
        ux, uy = 0.7071, -0.7071
        ex, ey = tx + ux * 8.0, ty + uy * 8.0
    else:
        ux, uy = dx / dist, dy / dist

    txt = cd.label.strip() or "Nota"
    aw = max(1.6, 2.0 * (cfg.dim_width_mm / 0.22) ** 0.4)
    ah = aw * 0.22

    p.save()
    p.setPen(QPen(color, max(0.20, cfg.dim_width_mm), Qt.SolidLine))
    p.drawLine(QPointF(tx, ty), QPointF(ex, ey))
    _draw_filled_arrow(p, tx, ty, ux, uy, aw, ah, color)

    h_dir = 1.0 if (ex - tx) >= -0.05 else -1.0
    shelf_len = max(9.0, len(txt) * cfg.dim_text_mm * 0.66 + 2.5)
    sx_end = ex + h_dir * shelf_len
    p.drawLine(QPointF(ex, ey), QPointF(sx_end, ey))

    _draw_text_mm(
        p,
        (ex + sx_end) * 0.5,
        ey - cfg.dim_text_mm * 0.78,
        txt,
        mm_height=cfg.dim_text_mm,
        color=color,
        bold=True,
        align=Qt.AlignHCenter | Qt.AlignVCenter,
        box_w=shelf_len + 8.0,
        box_h=cfg.dim_text_mm * 2.2,
    )
    p.restore()


def _draw_dim_label_with_tol(
    p: QPainter,
    x: float,
    y: float,
    base_txt: str,
    tol_str: str,
    mm_height: float,
    color: QColor,
    box_w: float = 64.0,
) -> None:
    """Draw dimension text with optional symmetric (±0.10), fit (H7), or stacked asymmetric (+0.05/-0.02) tolerance."""
    tol = (tol_str or "").strip()
    if not tol:
        _draw_text_mm(p, x, y, base_txt, mm_height=mm_height, color=color, bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=box_w, box_h=mm_height * 2.2)
        return
    if "/" in tol:
        parts = [s.strip() for s in tol.split("/", 1)]
        up_t, lo_t = parts[0], parts[1]
        sub_h = max(1.4, mm_height * 0.62)
        est_base_w = len(base_txt) * mm_height * 0.56
        est_tol_w = max(len(up_t), len(lo_t)) * sub_h * 0.62 + 1.2
        bx = x - est_tol_w * 0.5
        tx = bx + est_base_w * 0.5 + 0.8
        _draw_text_mm(p, bx, y, base_txt, mm_height=mm_height, color=color, bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=box_w, box_h=mm_height * 2.0)
        _draw_text_mm(p, tx, y - mm_height * 0.34, up_t, mm_height=sub_h, color=color, bold=True, align=Qt.AlignLeft | Qt.AlignVCenter, box_w=24.0, box_h=sub_h * 1.5)
        _draw_text_mm(p, tx, y + mm_height * 0.34, lo_t, mm_height=sub_h, color=color, bold=True, align=Qt.AlignLeft | Qt.AlignVCenter, box_w=24.0, box_h=sub_h * 1.5)
    else:
        full_txt = f"{base_txt} {tol}"
        _draw_text_mm(p, x, y, full_txt, mm_height=mm_height, color=color, bold=True, align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=box_w + 18.0, box_h=mm_height * 2.2)


def _draw_roughness_dim(
    p: QPainter,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    color: QColor,
) -> None:
    """Draw official ISO 1302 / IRAM 4517 surface roughness symbol (Ra checkmark-bar) at (x1,y1) -> (x2,y2)."""
    tx, ty = float(cd.x1), float(cd.y1)
    ex, ey = float(cd.x2), float(cd.y2)
    txt = cd.label.strip() or "Ra 1.6"

    p.save()
    pen = QPen(color, max(0.20, cfg.dim_width_mm))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)

    # Leader from surface point (tx, ty) to elbow (ex, ey), then clean horizontal landing shelf
    h_dir = 1.0 if (ex - tx) >= -0.05 else -1.0
    dist_l = math.hypot(ex - tx, ey - ty)
    if dist_l > 1.2:
        p.drawLine(QPointF(tx, ty), QPointF(ex, ey))
        _draw_filled_arrow(p, tx, ty, (ex - tx) / dist_l, (ey - ty) / dist_l, 1.8, 0.45, color)

    # ISO 1302 checkmark (60° V: left short leg h1, right tall leg h2, horizontal top bar)
    h1 = max(2.6, cfg.dim_text_mm * 1.12)
    h2 = h1 * 1.95
    dx1 = h1 * 0.577
    dx2 = h2 * 0.577
    top_bar = max(8.5, len(txt) * cfg.dim_text_mm * 0.62 + 2.5)
    total_sym_w = dx1 + dx2 + top_bar + 2.5

    # Horizontal landing shelf extending cleanly away from leader so arrow NEVER crosses symbol/text
    shelf_end_x = ex + h_dir * total_sym_w
    p.drawLine(QPointF(ex, ey), QPointF(shelf_end_x, ey))

    # Seat checkmark tip cleanly on the landing shelf
    sym_x = (ex + dx1 + 1.8) if h_dir > 0 else (shelf_end_x + dx1 + 1.2)
    p_left = QPointF(sym_x - dx1, ey - h1)
    p_tip = QPointF(sym_x, ey)
    p_top = QPointF(sym_x + dx2, ey - h2)
    p_end = QPointF(sym_x + dx2 + top_bar, ey - h2)

    p.drawLine(p_left, p_tip)
    p.drawLine(p_tip, p_top)
    p.drawLine(p_left, QPointF(sym_x + dx1, ey - h1))
    p.drawLine(p_top, p_end)

    _draw_text_mm(
        p,
        sym_x + dx2 + top_bar * 0.5,
        ey - h2 - cfg.dim_text_mm * 0.72,
        txt,
        mm_height=cfg.dim_text_mm * 0.92,
        color=color,
        bold=True,
        align=Qt.AlignHCenter | Qt.AlignVCenter,
        box_w=top_bar + 4.0,
        box_h=cfg.dim_text_mm * 1.8,
    )
    p.restore()


def _draw_detail_view(
    p: QPainter,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    theme: Dict[str, QColor],
    layout: Optional[BlueprintLayout],
) -> None:
    """Draw circular Detail View (DETALLE A (2:1)): source dashed circle + vector-clipped zoomed circle."""
    if layout is None:
        return
    sx, sy = float(cd.x1), float(cd.y1)
    dx, dy = float(cd.x2), float(cd.y2)
    r_src = max(3.5, min(35.0, float(getattr(cd, "radius_mm", 0.0) or 10.0)))
    zoom_k = max(1.25, min(6.0, float(getattr(cd, "detail_scale", 2.0) or 2.0)))
    max_r_dst = max(18.0, min(layout.draw_w, layout.draw_h) * 0.36)
    r_dst = min(r_src * zoom_k, max_r_dst)
    tag_letter = (cd.label.strip()[:3] or "A").upper()

    p.save()
    col = theme["dim"]
    # 1) Source callout circle (thin dash-dot) + letter tag
    pen_src = QPen(col, max(0.18, cfg.dim_width_mm * 0.85), Qt.DashDotLine)
    p.setPen(pen_src)
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(sx, sy), r_src, r_src)
    _draw_text_mm(
        p, sx + r_src * 0.85 + 2.5, sy - r_src * 0.85 - 1.5,
        tag_letter, mm_height=cfg.dim_text_mm * 1.05, color=col, bold=True,
        align=Qt.AlignCenter, box_w=12.0, box_h=cfg.dim_text_mm * 1.8,
    )

    # 2) Destination circular magnified viewport (intersect clip with sheet viewport so it NEVER overflows title block!)
    clip_path = QPainterPath()
    clip_path.addEllipse(QPointF(dx, dy), r_dst, r_dst)
    p.save()
    p.setClipPath(clip_path, Qt.IntersectClip)
    p.setBrush(theme["bg"])
    p.setPen(Qt.NoPen)
    p.drawPath(clip_path)

    # Transform so source point (sx, sy) maps to (dx, dy) at zoom_k magnification
    p.translate(dx, dy)
    p.scale(zoom_k, zoom_k)
    p.translate(-sx, -sy)
    for pv in layout.placed_views:
        # Only re-render views whose bounding box intersects the source circle
        if (pv.x - r_src <= sx <= pv.x + pv.w + r_src) and (pv.y - r_src <= sy <= pv.y + pv.h + r_src):
            v = pv.view
            prebuild_view_paths(v)
            p.save()
            p.translate(pv.x, pv.y)
            p.scale(pv.scale, pv.scale)
            if cfg.show_hidden and v._cached_hid_path is not None:
                hp = QPen(theme["hidden"], max(0.10, cfg.hid_width_mm / max(pv.scale * zoom_k, 1e-4)), Qt.DashLine)
                hp.setCosmetic(False)
                p.setPen(hp)
                p.setBrush(Qt.NoBrush)
                p.drawPath(v._cached_hid_path)
            if v._cached_vis_path is not None:
                vp = QPen(theme["visible"], max(0.14, cfg.vis_width_mm / max(pv.scale * zoom_k, 1e-4)), Qt.SolidLine)
                vp.setJoinStyle(Qt.RoundJoin)
                vp.setCapStyle(Qt.RoundCap)
                p.setPen(vp)
                p.setBrush(Qt.NoBrush)
                p.drawPath(v._cached_vis_path)
            p.restore()
    p.restore()

    # 3) Outer detail border circle + title
    p.setPen(QPen(theme["border"], max(0.28, cfg.vis_width_mm * 0.85), Qt.DashLine))
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(dx, dy), r_dst, r_dst)

    lang = getattr(cfg, "lang", "es")
    det_word = {"en": "DETAIL", "de": "DETAIL", "fr": "DÉTAIL", "it": "DETTAGLIO", "pt": "DETALHE", "zh": "局部放大", "ja": "詳細"}.get(lang, "DETALLE")
    sc_lbl = f"{zoom_k:g}:1"
    _draw_text_mm(
        p, dx, dy + r_dst + cfg.dim_text_mm * 1.45,
        f"{det_word} {tag_letter} ({sc_lbl})",
        mm_height=cfg.dim_text_mm * 0.95, color=theme["text"], bold=True,
        align=Qt.AlignHCenter | Qt.AlignVCenter, box_w=r_dst * 2.4 + 20.0, box_h=cfg.dim_text_mm * 2.0,
    )
    p.restore()


def _draw_custom_dim(
    p: QPainter,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    color: QColor,
    theme: Optional[Dict[str, QColor]] = None,
    layout: Optional[BlueprintLayout] = None,
) -> None:
    """Draw a CAD-style linear, Ø, R, ∠, PCD, leader note, Ra roughness, or Detail View annotation."""
    if not cd.visible:
        return
    global _ACTIVE_BLUEPRINT_FONT_PREF
    prev_fp = _ACTIVE_BLUEPRINT_FONT_PREF
    _ACTIVE_BLUEPRINT_FONT_PREF = getattr(cfg, "blueprint_font", "tecnico") or "tecnico"
    try:
        _draw_custom_dim_inner(p, cd, cfg, color, theme=theme, layout=layout)
    finally:
        _ACTIVE_BLUEPRINT_FONT_PREF = prev_fp


def _draw_pcd_dim(
    p: QPainter,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    color: QColor,
) -> None:
    """Draw IRAM/ISO Bolt Circle Diameter (PCD) with dash-dot pitch circle + leader callout."""
    cx, cy = float(cd.x1), float(cd.y1)
    lx, ly = float(cd.x2), float(cd.y2)
    r = max(float(getattr(cd, "radius_mm", 0.0)), 0.5)
    n_holes = int(round(float(getattr(cd, "x3", 0.0))))

    p.save()
    cl_col = QColor(color)
    cl_col.setAlpha(210)
    cl_pen = QPen(cl_col, max(0.16, cfg.dim_width_mm * 0.85), Qt.DashDotLine)
    cl_pen.setCapStyle(Qt.FlatCap)
    p.setPen(cl_pen)
    p.setBrush(Qt.NoBrush)
    p.drawEllipse(QPointF(cx, cy), r, r)

    arm = min(max(1.8, r * 0.14), 4.0)
    p.setPen(QPen(cl_col, max(0.14, cfg.dim_width_mm * 0.72), Qt.SolidLine))
    p.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
    p.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))

    dx, dy = lx - cx, ly - cy
    dist_c = math.hypot(dx, dy)
    ux, uy = (dx / dist_c, dy / dist_c) if dist_c >= 1e-4 else (0.7071, -0.7071)
    aw = max(1.8, min(3.4, cfg.dim_text_mm * 1.15))
    ah = aw * 0.34
    ext_dist = max(dist_c if dist_c >= 1e-4 else r + 8.0, r + aw * 2.2)
    ex, ey = cx + ux * ext_dist, cy + uy * ext_dist
    rx1, ry1 = cx + ux * r, cy + uy * r

    pen = QPen(color, cfg.dim_width_mm)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(rx1, ry1), QPointF(ex, ey))
    _draw_filled_arrow(p, rx1, ry1, ux, uy, aw, ah, color)

    dec = getattr(cfg, "dim_decimals", 2)
    u = getattr(cd, "unit", "") or cfg.dim_unit
    if cd.label.strip():
        txt = cd.label.strip()
    else:
        base_txt = format_dim_value(cd.dist_mm, u, "PCD Ø ", decimals=dec)
        txt = f"{base_txt} ({n_holes}×)" if n_holes >= 2 else base_txt

    tol = (getattr(cd, "tolerance", "") or "").strip()
    extra_chars = (max(len(s) for s in tol.split("/")) + 1) if "/" in tol else (len(tol) + 1 if tol else 0)
    h_dir = 1.0 if ux >= -0.05 else -1.0
    shelf_len = max(12.0, (len(txt) + extra_chars * 0.85) * cfg.dim_text_mm * 0.64 + 3.5)
    sx, sy = ex + h_dir * shelf_len, ey
    p.drawLine(QPointF(ex, ey), QPointF(sx, sy))
    _draw_dim_label_with_tol(p, (ex + sx) * 0.5, ey - cfg.dim_text_mm * 0.84, txt, tol, cfg.dim_text_mm, color, box_w=shelf_len + 4.0)
    p.restore()


def _draw_custom_dim_inner(
    p: QPainter,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    color: QColor,
    theme: Optional[Dict[str, QColor]] = None,
    layout: Optional[BlueprintLayout] = None,
) -> None:
    k = getattr(cd, "kind", "linear")
    if k in ("diameter", "radius"):
        _draw_radial_dim(p, cd, cfg, color)
        return
    if k == "pcd":
        _draw_pcd_dim(p, cd, cfg, color)
        return
    if k == "angle":
        _draw_angle_dim(p, cd, cfg, color)
        return
    if k == "note":
        _draw_note_dim(p, cd, cfg, color)
        return
    if k == "roughness":
        _draw_roughness_dim(p, cd, cfg, color)
        return
    if k == "detail":
        _draw_detail_view(p, cd, cfg, theme or THEMES["white"], layout)
        return
    dx = cd.x2 - cd.x1
    dy = cd.y2 - cd.y1
    length = math.hypot(dx, dy)
    if length < 0.2:
        return

    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux  # perpendicular unit vector

    off = float(getattr(cd, "offset_mm", 0.0))
    # Dimension line endpoints (shifted perpendicular by offset_mm)
    ax1, ay1 = cd.x1 + nx * off, cd.y1 + ny * off
    ax2, ay2 = cd.x2 + nx * off, cd.y2 + ny * off

    p.save()
    # 1) Thin extension lines from part (with 1.0 mm gap from part, 1.5 mm overshoot past dim line)
    if abs(off) > 0.8:
        sgn = 1.0 if off > 0.0 else -1.0
        gap = min(1.0, abs(off) * 0.25)
        over = 1.5
        ext_col = QColor(color)
        ext_col.setAlpha(185)
        p.setPen(QPen(ext_col, max(0.14, cfg.dim_width_mm * 0.65), Qt.SolidLine))
        p.drawLine(
            QPointF(cd.x1 + nx * sgn * gap, cd.y1 + ny * sgn * gap),
            QPointF(ax1 + nx * sgn * over, ay1 + ny * sgn * over),
        )
        p.drawLine(
            QPointF(cd.x2 + nx * sgn * gap, cd.y2 + ny * sgn * gap),
            QPointF(ax2 + nx * sgn * over, ay2 + ny * sgn * over),
        )
    else:
        tick = 1.5
        p.setPen(QPen(color, max(0.20, cfg.dim_width_mm), Qt.SolidLine))
        p.drawLine(QPointF(ax1 - nx * tick, ay1 - ny * tick), QPointF(ax1 + nx * tick, ay1 + ny * tick))
        p.drawLine(QPointF(ax2 - nx * tick, ay2 - ny * tick), QPointF(ax2 + nx * tick, ay2 + ny * tick))

    # 2) Main dimension line + filled IRAM 4513 4:1 arrowheads (external when narrow!)
    p.setPen(QPen(color, max(0.22, cfg.dim_width_mm), Qt.SolidLine))
    p.drawLine(QPointF(ax1, ay1), QPointF(ax2, ay2))
    aw = max(1.6, 2.0 * (cfg.dim_width_mm / 0.22) ** 0.4)
    ah = aw * 0.22
    if length >= aw * 2.8:
        _draw_filled_arrow(p, ax1, ay1, ux, uy, aw, ah, color)
        _draw_filled_arrow(p, ax2, ay2, -ux, -uy, aw, ah, color)
    else:
        # External leaders for tiny dimensions (e.g. 1.76 mm, 2.73 mm)
        ext_l = aw * 2.2
        p.drawLine(QPointF(ax1 - ux * ext_l, ay1 - uy * ext_l), QPointF(ax1, ay1))
        p.drawLine(QPointF(ax2, ay2), QPointF(ax2 + ux * ext_l, ay2 + uy * ext_l))
        _draw_filled_arrow(p, ax1, ay1, -ux, -uy, aw, ah, color)
        _draw_filled_arrow(p, ax2, ay2, ux, uy, aw, ah, color)

    # 3) Rotated readable label centered cleanly above the offset dimension line
    angle_deg = _normalize_dim_angle(dx, dy)

    mx, my = (ax1 + ax2) * 0.5, (ay1 + ay2) * 0.5
    rad = math.radians(angle_deg)
    txt_off = cfg.dim_text_mm * 0.88
    lx = mx + math.sin(rad) * txt_off
    ly = my - math.cos(rad) * txt_off

    p.translate(lx, ly)
    p.rotate(angle_deg)
    u = getattr(cd, "unit", "") or cfg.dim_unit
    txt = cd.label.strip() if cd.label.strip() else format_dim_value(cd.dist_mm, u, decimals=getattr(cfg, "dim_decimals", 2))
    tol = getattr(cd, "tolerance", "") or ""
    _draw_dim_label_with_tol(p, 0.0, 0.0, txt, tol, cfg.dim_text_mm, color, box_w=64.0)
    p.restore()


def _draw_title_block_compact(
    p: QPainter,
    x: float,
    y: float,
    w: float,
    h: float,
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    model_name: str,
    theme: Dict[str, QColor],
) -> None:
    tb = cfg.title_block
    title_str = tb.title.strip() or model_name
    date_str = tb.date_str.strip() or datetime.date.today().strftime("%d/%m/%Y")

    p.fillRect(QRectF(x, y, w, h), theme["title_bg"])
    p.setPen(QPen(theme["border"], 0.38))
    p.drawRect(QRectF(x, y, w, h))

    c1 = x + w * 0.44
    c2 = x + w * 0.68
    c3 = x + w * 0.85
    p.drawLine(QPointF(c1, y), QPointF(c1, y + h))
    p.drawLine(QPointF(c2, y), QPointF(c2, y + h))
    p.drawLine(QPointF(c3, y), QPointF(c3, y + h))

    mx, my, mz = layout.model_dims_mm
    _draw_text_mm(p, x + 2.5, y + 4.5, title_str, 2.8, theme["text"], bold=True, box_w=w * 0.41)
    sub_left = f"Dims: {mx:.2f} × {my:.2f} × {mz:.2f} mm"
    if tb.author.strip():
        sub_left += f"  |  {tb.author.strip()[:16]}"
    _draw_text_mm(p, x + 2.5, y + 10.2, sub_left, 2.0, theme["subtext"], box_w=w * 0.41)

    tr = bp_i18n(cfg)
    lang = getattr(cfg, "lang", "es")
    s_txt = tr["scale_real"] if abs(layout.effective_scale - 1.0) < 1e-3 else f"{layout.effective_scale:.2f}:1"
    std_txt = tr["std_iso"] if cfg.standard.upper() == "ISO" else tr["std_ansi"]
    _draw_text_mm(p, c1 + 2.0, y + 4.5, f"{tr['scale']}: {s_txt}", 2.4, theme["text"], bold=True, box_w=w * 0.16)
    _draw_text_mm(p, c1 + 2.0, y + 10.2, f"{tr['std_prefix']}: {std_txt}", 2.0, theme["subtext"], box_w=w * 0.16)
    _draw_projection_symbol(p, c2 - 9.0, y + h * 0.5, 6.2, cfg.standard, theme["text"])

    paper_lbl = "Letter" if (lang == "en" and cfg.paper_size == "Carta") else ("Legal" if (lang == "en" and cfg.paper_size == "Oficio") else ("Tabloid" if (lang == "en" and cfg.paper_size == "Tabloide") else cfg.paper_size))
    _draw_text_mm(p, c2 + 2.0, y + 4.5, f"{tr['paper']}: {paper_lbl}", 2.3, theme["text"], bold=True, box_w=w * 0.16)
    _draw_text_mm(p, c2 + 2.0, y + 10.2, f"{tr['date_short']}: {date_str}", 2.0, theme["subtext"], box_w=w * 0.16)

    total_sheets = len(layout.tiles)
    show_grid_in_title = getattr(cfg, "show_mosaic_grid_in_title", True)
    if total_sheets == 1 or not show_grid_in_title:
        sh_lbl = localize_default_sheet_no(tb.sheet_no, lang)[:14] or tr["sheet_compact"]
        _draw_text_mm(p, c3 + 2.0, y + 4.5, sh_lbl, 2.3, theme["text"], bold=True, box_w=w * 0.14)
        _draw_text_mm(p, c3 + 2.0, y + 10.2, tr["print_100"] if total_sheets == 1 else tr["sheets_100"].format(n=total_sheets), 1.9, theme["subtext"], box_w=w * 0.14)
    else:
        _draw_text_mm(p, c3 + 2.0, y + 4.5, f"{tr['mosaic']} {layout.cols}×{layout.rows}", 2.3, theme["cal"], bold=True, box_w=w * 0.14)
        _draw_text_mm(p, c3 + 2.0, y + 10.2, tr["sheets_100"].format(n=total_sheets), 1.9, theme["subtext"], box_w=w * 0.14)


def _draw_title_block_iram(
    p: QPainter,
    x: float,
    y: float,
    w: float,
    h: float,
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    model_name: str,
    theme: Dict[str, QColor],
) -> None:
    """
    Classic Argentine Technical School / IRAM 4508 Title Block (26 mm tall):
      - Top full-width banner: Institution / Studio / Brand
      - 3 columns below (Left: Autor / Proyecto / Fecha | Center: Title + Dims/Scale | Right: Lámina / Revisó / Mat.)
    """
    tb = cfg.title_block
    tr = bp_i18n(cfg)
    lang = getattr(cfg, "lang", "es")
    header_str = localize_default_header(tb.header, lang)
    title_str = (tb.title.strip() or os.path.splitext(model_name)[0]).upper()
    date_str = tb.date_str.strip() or datetime.date.today().strftime("%d/%m/%Y")
    s_txt = "1:1" if abs(layout.effective_scale - 1.0) < 1e-3 else f"{layout.effective_scale:.2f}:1"
    std_txt = "ISO" if cfg.standard.upper() == "ISO" else "ANSI"
    mx, my, mz = layout.model_dims_mm

    p.fillRect(QRectF(x, y, w, h), theme["title_bg"])

    # Outer thick border (IRAM 0.55 mm)
    p.setPen(QPen(theme["border"], 0.55))
    p.drawRect(QRectF(x, y, w, h))

    # Top banner divider (7.0 mm tall for sleek 22 mm IRAM block)
    banner_h = min(7.2, h * 0.33)
    y_mid = y + banner_h
    p.setPen(QPen(theme["border"], 0.45))
    p.drawLine(QPointF(x, y_mid), QPointF(x + w, y_mid))

    # Subtle calligraphy guide lines inside banner
    p.setPen(QPen(theme["guide"], 0.12))
    p.drawLine(QPointF(x + 1.0, y + 1.3), QPointF(x + w - 1.0, y + 1.3))
    p.drawLine(QPointF(x + 1.0, y_mid - 1.3), QPointF(x + w - 1.0, y_mid - 1.3))

    _draw_text_mm(
        p,
        x + w * 0.5,
        y + banner_h * 0.5,
        header_str,
        mm_height=3.9,
        color=theme["text"],
        bold=True,
        align=Qt.AlignHCenter | Qt.AlignVCenter,
        box_w=w - 6.0,
        box_h=banner_h,
    )

    # Lower section split into 3 symmetric columns (exact 50% center alignment on A5..A0!)
    rem_h = h - banner_h
    row_h = rem_h / 3.0
    c1 = x + w * 0.33
    c2 = x + w * 0.67

    p.setPen(QPen(theme["border"], 0.42))
    p.drawLine(QPointF(c1, y_mid), QPointF(c1, y + h))
    p.drawLine(QPointF(c2, y_mid), QPointF(c2, y + h))

    p.setPen(QPen(theme["border"], 0.30))
    for i in (1, 2):
        ry = y_mid + i * row_h
        p.drawLine(QPointF(x, ry), QPointF(c1, ry))
        p.drawLine(QPointF(c2, ry), QPointF(x + w, ry))

    cy_split = y_mid + rem_h * 0.56
    p.setPen(QPen(theme["guide"], 0.20))
    p.drawLine(QPointF(c1, cy_split), QPointF(c2, cy_split))

    # Left column rows (no arbitrary truncation — auto-fits inside full column width!)
    l_w = (c1 - x) - 3.6
    _draw_text_mm(p, x + 2.0, y_mid + row_h * 0.5, f"{tr['author']}: {tb.author.strip()}", 2.1, theme["text"], bold=True, box_w=l_w)
    _draw_text_mm(p, x + 2.0, y_mid + row_h * 1.5, f"{tr['project']}: {tb.project.strip()}", 2.0, theme["text"], box_w=l_w)
    _draw_text_mm(p, x + 2.0, y_mid + row_h * 2.5, f"{tr['date']}: {date_str}", 2.0, theme["text"], box_w=l_w)

    # Center column
    c_w = (c2 - c1) - 3.6
    _draw_text_mm(
        p,
        (c1 + c2) * 0.5,
        y_mid + (cy_split - y_mid) * 0.5,
        title_str,
        mm_height=3.2,
        color=theme["text"],
        bold=True,
        align=Qt.AlignHCenter | Qt.AlignVCenter,
        box_w=c_w,
        box_h=cy_split - y_mid,
    )
    _draw_text_mm(
        p,
        (c1 + c2) * 0.5 - 5.5,
        cy_split + (y + h - cy_split) * 0.5,
        f"{tr['scale_short']} {s_txt} ({std_txt}) • {mx:.1f}×{my:.1f}×{mz:.1f} mm",
        mm_height=1.95,
        color=theme["subtext"],
        bold=True,
        align=Qt.AlignHCenter | Qt.AlignVCenter,
        box_w=max(20.0, c_w - 13.0),
        box_h=y + h - cy_split,
    )
    _draw_projection_symbol(p, c2 - 7.5, cy_split + (y + h - cy_split) * 0.5, 4.6, cfg.standard, theme["text"])

    # Right column rows
    r_w = (x + w - c2) - 3.6
    total_sheets = len(layout.tiles)
    show_grid_in_title = getattr(cfg, "show_mosaic_grid_in_title", True)
    lam_txt = localize_default_sheet_no(tb.sheet_no, lang) or (
        f"{tr['mosaic']} {layout.cols}×{layout.rows}" if (total_sheets > 1 and show_grid_in_title) else tr["sheet_default"]
    )
    if total_sheets > 1 and show_grid_in_title and tr["mosaic"] not in lam_txt.upper() and "MOSAICO" not in lam_txt.upper():
        lam_txt = f"{lam_txt} ({layout.cols}×{layout.rows})"
    lam_col = theme["cal"] if (total_sheets > 1 and show_grid_in_title) else theme["text"]
    _draw_text_mm(p, c2 + 2.0, y_mid + row_h * 0.5, lam_txt, 2.1, lam_col, bold=True, box_w=r_w)
    _draw_text_mm(p, c2 + 2.0, y_mid + row_h * 1.5, f"{tr['reviewer']}: {tb.reviewer.strip()}", 2.0, theme["text"], box_w=r_w)
    mat_str = tb.material.strip()
    gen_tol = getattr(tb, "general_tolerance", "").strip()
    dens = float(getattr(tb, "material_density", 0.0) or 0.0)
    vol_cm3 = float(getattr(cfg, "model_volume_cm3", 0.0) or 0.0)
    extras = []
    if mat_str:
        extras.append(mat_str)
    if gen_tol:
        extras.append(gen_tol)
    if dens > 0.0 and vol_cm3 > 0.0:
        mass_g = vol_cm3 * dens
        extras.append(f"~{mass_g:.1f} g" if mass_g < 1000.0 else f"~{mass_g / 1000.0:.2f} kg")
    _draw_text_mm(p, c2 + 2.0, y_mid + row_h * 2.5, f"{tr['material']}: {' • '.join(extras)}", 2.0, theme["text"], box_w=r_w)


def _draw_title_block_rect(
    p: QPainter,
    x: float,
    y: float,
    w: float,
    h: float,
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    model_name: str,
    theme: Dict[str, QColor],
) -> None:
    if cfg.title_block.style == "iram":
        _draw_title_block_iram(p, x, y, w, h, layout, cfg, model_name, theme)
    else:
        _draw_title_block_compact(p, x, y, w, h, layout, cfg, model_name, theme)


def render_sheet(
    p: QPainter,
    layout: BlueprintLayout,
    tile: SheetTile,
    cfg: BlueprintConfig,
    model_name: str,
) -> None:
    global _ACTIVE_BLUEPRINT_FONT_PREF
    prev_fp = _ACTIVE_BLUEPRINT_FONT_PREF
    _ACTIVE_BLUEPRINT_FONT_PREF = getattr(cfg, "blueprint_font", "tecnico") or "tecnico"
    try:
        _render_sheet_inner(p, layout, tile, cfg, model_name)
    finally:
        _ACTIVE_BLUEPRINT_FONT_PREF = prev_fp


def _render_sheet_inner(
    p: QPainter,
    layout: BlueprintLayout,
    tile: SheetTile,
    cfg: BlueprintConfig,
    model_name: str,
) -> None:
    theme = THEMES.get(cfg.theme, THEMES["white"])
    pw, ph = layout.paper_w, layout.paper_h
    dx, dy, dw, dh = layout.draw_x, layout.draw_y, layout.draw_w, layout.draw_h
    is_mosaic = layout.is_mosaic

    # 1) Paper background
    p.fillRect(QRectF(0.0, 0.0, pw, ph), theme["bg"])

    # 2) Clipped drawing viewport
    p.save()
    p.setClipRect(QRectF(dx, dy, dw, dh))

    # 2a) Adjustable engineering grid (minor = grid_step_mm, major = 5 * grid_step_mm)
    if cfg.show_grid and cfg.grid_step_mm >= 1.0:
        step = float(cfg.grid_step_mm)
        maj_step = step * 5.0
        pen_min = QPen(theme["grid_min"], 0.12)
        pen_maj = QPen(theme["grid_maj"], 0.22)

        start_gx = math.floor(tile.origin_x / step) * step
        gx = start_gx
        while gx <= tile.origin_x + dw + 0.1:
            sx = dx + (gx - tile.origin_x)
            is_maj = abs(round(gx / maj_step) * maj_step - gx) < 1e-3
            p.setPen(pen_maj if is_maj else pen_min)
            p.drawLine(QPointF(sx, dy), QPointF(sx, dy + dh))
            gx += step

        start_gy = math.floor(tile.origin_y / step) * step
        gy = start_gy
        while gy <= tile.origin_y + dh + 0.1:
            sy = dy + (gy - tile.origin_y)
            is_maj = abs(round(gy / maj_step) * maj_step - gy) < 1e-3
            p.setPen(pen_maj if is_maj else pen_min)
            p.drawLine(QPointF(dx, sy), QPointF(dx + dw, sy))
            gy += step

    # 2b) Placed views + custom user measurements
    p.save()
    p.translate(dx - tile.origin_x, dy - tile.origin_y)
    for pv in layout.placed_views:
        _draw_placed_view(p, pv, cfg, theme, layout=layout)
    for cd in cfg.custom_dims:
        _draw_custom_dim(p, cd, cfg, theme["dim"], theme=theme, layout=layout)
    p.restore()

    # 2c) Calibration bar & BOM table: ONLY ONCE, top-left of A1
    lang = getattr(cfg, "lang", "es")
    if cfg.show_calibration and tile.col == 0 and tile.row == 0:
        _draw_calibration_bar(p, dx + 3.0, dy + 3.0, layout.effective_scale, theme, lang=lang)

    if tile.col == 0 and tile.row == 0 and getattr(cfg, "show_bom", True) and getattr(cfg, "bom_entries", None):
        if getattr(cfg, "exploded_enabled", False) or any(pv.view.name == "exploded" for pv in layout.placed_views):
            bom_w, _bom_h, n_cols, rows_pc, hdr_h, row_h = bom_table_metrics(cfg, dw, draw_h=dh)
            if bom_w > 0.0:
                bom_y = dy + (10.0 if cfg.show_calibration else 3.0)
                _draw_bom_table(
                    p, dx + 3.0, bom_y, bom_w, cfg.bom_entries, theme,
                    n_cols=n_cols, rows_per_col=rows_pc, hdr_h=hdr_h, row_h=row_h, lang=lang,
                )

    # 2d) Interior seam cut lines & crosshairs
    _draw_registration_marks(
        p, layout, tile, cfg.overlap_mm, theme,
        show_crosses=getattr(cfg, "show_mosaic_crosses", True),
    )

    # 2e) Multi-page single title block: ONLY in bottom-right corner of bottom-right sheet
    if is_mosaic and tile.col == layout.cols - 1 and tile.row == layout.rows - 1:
        safe_left = dx + (cfg.overlap_mm * 0.5 + 3.0 if tile.has_left else 0.0)
        tb_w = min(185.0, (dx + dw) - safe_left)
        tb_h = layout.title_h
        _draw_title_block_rect(p, dx + dw - tb_w, dy + dh - tb_h, tb_w, tb_h, layout, cfg, model_name, theme)

    p.restore()

    # 3) Technical Frame (+ optional ISO 5457 / IRAM 4504 5 mm reference zones, centering marks & orientation arrow)
    if getattr(cfg, "show_iso_frame", False) and not is_mosaic:
        band = 5.0
        fx, fy = dx - band, dy - band
        fw, fh = dw + 2.0 * band, dh + layout.title_h + 2.0 * band
        p.setPen(QPen(theme["border"], 0.25))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(fx, fy, fw, fh))

        # Horizontal & vertical zone divisions (even count: 2, 4, 6, 8 based on sheet size)
        n_cols_z = max(2, min(8, 2 * max(1, int(round(dw / 110.0)))))
        n_rows_z = max(2, min(8, 2 * max(1, int(round((dh + layout.title_h) / 110.0)))))
        z_cw = dw / n_cols_z
        z_rh = (dh + layout.title_h) / n_rows_z
        for i in range(n_cols_z):
            x0 = dx + i * z_cw
            if i > 0:
                p.drawLine(QPointF(x0, fy), QPointF(x0, dy))
                p.drawLine(QPointF(x0, dy + dh + layout.title_h), QPointF(x0, fy + fh))
            lbl_num = str(i + 1)
            _draw_text_mm(p, x0 + z_cw * 0.5, fy + band * 0.5, lbl_num, 2.2, theme["text"], bold=True, align=Qt.AlignCenter, box_w=z_cw, box_h=band)
            _draw_text_mm(p, x0 + z_cw * 0.5, fy + fh - band * 0.5, lbl_num, 2.2, theme["text"], bold=True, align=Qt.AlignCenter, box_w=z_cw, box_h=band)
        for j in range(n_rows_z):
            y0 = dy + j * z_rh
            if j > 0:
                p.drawLine(QPointF(fx, y0), QPointF(dx, y0))
                p.drawLine(QPointF(dx + dw, y0), QPointF(fx + fw, y0))
            lbl_let = chr(ord("A") + j)
            _draw_text_mm(p, fx + band * 0.5, y0 + z_rh * 0.5, lbl_let, 2.2, theme["text"], bold=True, align=Qt.AlignCenter, box_w=band, box_h=z_rh)
            _draw_text_mm(p, fx + fw - band * 0.5, y0 + z_rh * 0.5, lbl_let, 2.2, theme["text"], bold=True, align=Qt.AlignCenter, box_w=band, box_h=z_rh)

        # 4 official IRAM 4504 / ISO 5457 centering marks (0.5 mm wide, +5 mm inward)
        mid_x = dx + dw * 0.5
        mid_y = dy + (dh + layout.title_h) * 0.5
        p.setPen(QPen(theme["border"], 0.50))
        p.drawLine(QPointF(mid_x, fy), QPointF(mid_x, dy + 5.0))
        p.drawLine(QPointF(mid_x, fy + fh), QPointF(mid_x, dy + dh + layout.title_h - 5.0))
        p.drawLine(QPointF(fx, mid_y), QPointF(dx + 5.0, mid_y))
        p.drawLine(QPointF(fx + fw, mid_y), QPointF(dx + dw - 5.0, mid_y))

        # Bottom orientation arrow (▼ 6 mm equilateral triangle pointing down/toward draftsman)
        p.setPen(Qt.NoPen)
        p.setBrush(theme["border"])
        ay = dy + dh + layout.title_h
        tri = QPolygonF([QPointF(mid_x - 3.0, ay), QPointF(mid_x + 3.0, ay), QPointF(mid_x, ay + 4.5)])
        p.drawPolygon(tri)

    p.setPen(QPen(theme["border"], 0.45))
    p.setBrush(Qt.NoBrush)
    if not is_mosaic:
        p.drawRect(QRectF(dx, dy, dw, dh))
        _draw_title_block_rect(p, dx, dy + dh, dw, layout.title_h, layout, cfg, model_name, theme)
    else:
        if not tile.has_top:
            p.drawLine(QPointF(dx, dy), QPointF(dx + dw, dy))
        if not tile.has_bottom:
            p.drawLine(QPointF(dx, dy + dh), QPointF(dx + dw, dy + dh))
        if not tile.has_left:
            p.drawLine(QPointF(dx, dy), QPointF(dx, dy + dh))
        if not tile.has_right:
            p.drawLine(QPointF(dx + dw, dy), QPointF(dx + dw, dy + dh))

        if getattr(cfg, "show_mosaic_header", True):
            total_sheets = len(layout.tiles)
            tr = bp_i18n(cfg)
            tag = tr["mosaic_tag"].format(
                code=tile.code,
                idx=tile.index,
                tot=total_sheets,
                row=tile.row + 1,
                col=tile.col + 1,
                name=model_name[:32],
            )
            _draw_text_mm(
                p,
                dx,
                dy - 3.6,
                tag,
                mm_height=2.1,
                color=theme["subtext"],
                bold=True,
                align=Qt.AlignLeft | Qt.AlignVCenter,
                box_w=dw,
                box_h=5.0,
            )


# ---------------------------------------------------------------------------
# Export helpers (True Vector PDF & 300 DPI PNG)
# ---------------------------------------------------------------------------

def export_pdf(
    filepath: str,
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    model_name: str,
    extra_sheets: Optional[List[Tuple[BlueprintLayout, BlueprintConfig]]] = None,
) -> None:
    writer = QPdfWriter(filepath)
    writer.setTitle(f"Cota3D - {model_name}")
    writer.setCreator("Cota3D")

    dpi = 600
    writer.setResolution(dpi)

    cur_size = (layout.paper_w, layout.paper_h)
    page_layout = make_qt_page_layout(layout.paper_w, layout.paper_h, getattr(cfg, "paper_size", ""))
    writer.setPageLayout(page_layout)
    writer.setPageMargins(QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Millimeter)

    painter = QPainter(writer)
    painter.setRenderHint(QPainter.Antialiasing, True)
    sheets = [(layout, cfg)] + list(extra_sheets or [])
    page_idx = 0
    try:
        for sh_lay, sh_cfg in sheets:
            mm_to_dev_x = (dpi / 25.4) * (sh_cfg.cal_x_pct / 100.0)
            mm_to_dev_y = (dpi / 25.4) * (sh_cfg.cal_y_pct / 100.0)
            for tile in sh_lay.tiles:
                if page_idx > 0:
                    if abs(sh_lay.paper_w - cur_size[0]) > 0.1 or abs(sh_lay.paper_h - cur_size[1]) > 0.1:
                        pl = make_qt_page_layout(sh_lay.paper_w, sh_lay.paper_h, getattr(sh_cfg, "paper_size", ""))
                        writer.setPageLayout(pl)
                        writer.setPageMargins(QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Millimeter)
                        cur_size = (sh_lay.paper_w, sh_lay.paper_h)
                    writer.newPage()
                painter.save()
                painter.scale(mm_to_dev_x, mm_to_dev_y)
                render_sheet(painter, sh_lay, tile, sh_cfg, model_name)
                painter.restore()
                page_idx += 1
    finally:
        painter.end()


def export_pngs(
    base_filepath: str,
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    model_name: str,
    dpi: int = 300,
    extra_sheets: Optional[List[Tuple[BlueprintLayout, BlueprintConfig]]] = None,
) -> List[str]:
    mm_to_px = dpi / 25.4
    dpm = int(round(dpi / 0.0254))

    stem, _ = os.path.splitext(base_filepath)
    saved: List[str] = []
    has_extra = bool(extra_sheets)
    sheets: List[Tuple[str, BlueprintLayout, BlueprintConfig]] = [("_Plano" if has_extra else "", layout, cfg)]
    for ex_i, (ex_lay, ex_cfg) in enumerate(extra_sheets or []):
        tag = "_Ensamble" if len(extra_sheets or []) == 1 else f"_Ensamble{ex_i + 1}"
        sheets.append((tag, ex_lay, ex_cfg))

    for tag, sh_lay, sh_cfg in sheets:
        w_px = int(round(sh_lay.paper_w * mm_to_px))
        h_px = int(round(sh_lay.paper_h * mm_to_px))
        for tile in sh_lay.tiles:
            if len(sh_lay.tiles) == 1:
                out_path = f"{stem}{tag}.png"
            else:
                out_path = f"{stem}{tag}_{tile.code}.png"
            img = QImage(w_px, h_px, QImage.Format_RGB32)
            img.setDotsPerMeterX(dpm)
            img.setDotsPerMeterY(dpm)

            painter = QPainter(img)
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setRenderHint(QPainter.TextAntialiasing, True)
            try:
                painter.scale(mm_to_px * (sh_cfg.cal_x_pct / 100.0), mm_to_px * (sh_cfg.cal_y_pct / 100.0))
                render_sheet(painter, sh_lay, tile, sh_cfg, model_name)
            finally:
                painter.end()

            img.save(out_path, "PNG")
            saved.append(out_path)

    return saved


def export_svg(
    filepath: str,
    layout: BlueprintLayout,
    tile_index: int,
    cfg: BlueprintConfig,
    model_name: str,
) -> None:
    """Export a single sheet as clean scalable vector SVG (exact physical mm at 96 DPI)."""
    from PySide6.QtSvg import QSvgGenerator
    from PySide6.QtCore import QSize

    dpi = 96
    mm_to_px = dpi / 25.4
    w_px = int(round(layout.paper_w * mm_to_px))
    h_px = int(round(layout.paper_h * mm_to_px))

    gen = QSvgGenerator()
    gen.setFileName(filepath)
    gen.setSize(QSize(w_px, h_px))
    gen.setViewBox(QRectF(0, 0, w_px, h_px))
    gen.setResolution(dpi)
    gen.setTitle(f"Cota3D - {model_name}")

    tile = layout.tiles[max(0, min(tile_index, len(layout.tiles) - 1))]
    painter = QPainter(gen)
    painter.setRenderHint(QPainter.Antialiasing, True)
    try:
        painter.scale(mm_to_px, mm_to_px)
        render_sheet(painter, layout, tile, cfg, model_name)
    finally:
        painter.end()


def print_blueprint(
    printer,
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    model_name: str,
    extra_sheets: Optional[List[Tuple[BlueprintLayout, BlueprintConfig]]] = None,
) -> None:
    """Print all sheets directly to a QPrinter at exact 1:1 physical mm scale (with printer calibration)."""
    res = max(72, printer.resolution())
    dpi_x = max(72, int(getattr(printer, "physicalDpiX", lambda: res)() or res))
    dpi_y = max(72, int(getattr(printer, "physicalDpiY", lambda: res)() or res))
    cur_size = (layout.paper_w, layout.paper_h)
    sheets = [(layout, cfg)] + list(extra_sheets or [])
    painter = QPainter(printer)
    painter.setRenderHint(QPainter.Antialiasing, True)
    page_idx = 0
    try:
        for sh_lay, sh_cfg in sheets:
            mm_to_dev_x = (dpi_x / 25.4) * (sh_cfg.cal_x_pct / 100.0)
            mm_to_dev_y = (dpi_y / 25.4) * (sh_cfg.cal_y_pct / 100.0)
            for tile in sh_lay.tiles:
                if page_idx > 0:
                    if abs(sh_lay.paper_w - cur_size[0]) > 0.1 or abs(sh_lay.paper_h - cur_size[1]) > 0.1:
                        pl = make_qt_page_layout(sh_lay.paper_w, sh_lay.paper_h, getattr(sh_cfg, "paper_size", ""))
                        printer.setPageLayout(pl)
                        cur_size = (sh_lay.paper_w, sh_lay.paper_h)
                    printer.newPage()
                painter.save()
                painter.scale(mm_to_dev_x, mm_to_dev_y)
                render_sheet(painter, sh_lay, tile, sh_cfg, model_name)
                painter.restore()
                page_idx += 1
    finally:
        painter.end()


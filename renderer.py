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
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QMarginsF, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPainterPath,
    QPdfWriter,
    QPen,
)

from engine import ProjectedView
from layout import BlueprintConfig, BlueprintLayout, CustomDimension, PlacedView, SheetTile, format_dim_value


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
        "tile_cut":  QColor(185, 65, 65),
        "title_bg":  QColor(248, 250, 255),
        "guide":     QColor(210, 222, 240),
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
    scale = max(0.005, mm_height / 72.0)
    f = QFont("Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono")
    f.setStyleHint(QFont.TypeWriter)
    f.setPixelSize(base_px)
    f.setBold(bold)

    if auto_fit and box_w > 2.0:
        adv_mm = QFontMetricsF(f).horizontalAdvance(text) * scale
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


def _draw_calibration_bar(
    p: QPainter,
    x: float,
    y: float,
    scale: float,
    theme: Dict[str, QColor],
) -> None:
    bar_mm = 50.0
    h = 2.8
    col = theme["cal"]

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
        f"50.0 mm REALES — VERIFICAR CON REGLA (Escala {scale_str})",
        mm_height=2.4,
        color=col,
        bold=True,
        align=Qt.AlignLeft | Qt.AlignVCenter,
        box_w=135.0,
        box_h=5.0,
    )


def _draw_placed_view(
    p: QPainter,
    pv: PlacedView,
    cfg: BlueprintConfig,
    theme: Dict[str, QColor],
) -> None:
    v = pv.view
    s = pv.scale
    vis_path, hid_path = _get_cached_paths(v)

    p.save()
    p.translate(pv.x, pv.y)
    p.scale(s, s)
    p.setBrush(Qt.NoBrush)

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
        _draw_text_mm(
            p,
            pv.x + pv.w * 0.5,
            pv.y - 4.0,
            v.label,
            mm_height=2.7,
            color=theme["text"],
            bold=True,
            align=Qt.AlignHCenter | Qt.AlignVCenter,
            box_w=max(pv.w, 60.0),
            box_h=6.0,
        )

    if cfg.show_dimensions and v.name not in ("iso", "cavalier"):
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
) -> None:
    if not layout.is_mosaic:
        return

    dx, dy, dw, dh = layout.draw_x, layout.draw_y, layout.draw_w, layout.draw_h
    col = theme["tile_cut"]
    p.setPen(QPen(col, 0.22, Qt.DashDotLine))

    half_ov = overlap * 0.5
    cross_pts: List[QPointF] = []

    if tile.has_left:
        cx = dx + half_ov
        p.drawLine(QPointF(cx, dy), QPointF(cx, dy + dh))
        cross_pts.extend([QPointF(cx, dy + 8.0), QPointF(cx, dy + dh - 8.0)])
    if tile.has_right:
        cx = dx + dw - half_ov
        p.drawLine(QPointF(cx, dy), QPointF(cx, dy + dh))
        cross_pts.extend([QPointF(cx, dy + 8.0), QPointF(cx, dy + dh - 8.0)])
    if tile.has_top:
        cy = dy + half_ov
        p.drawLine(QPointF(dx, cy), QPointF(dx + dw, cy))
        cross_pts.extend([QPointF(dx + 8.0, cy), QPointF(dx + dw - 8.0, cy)])
    if tile.has_bottom:
        cy = dy + dh - half_ov
        p.drawLine(QPointF(dx, cy), QPointF(dx + dw, cy))
        cross_pts.extend([QPointF(dx + 8.0, cy), QPointF(dx + dw - 8.0, cy)])

    if tile.has_left and tile.has_top:
        cross_pts.append(QPointF(dx + half_ov, dy + half_ov))
    if tile.has_right and tile.has_top:
        cross_pts.append(QPointF(dx + dw - half_ov, dy + half_ov))
    if tile.has_left and tile.has_bottom:
        cross_pts.append(QPointF(dx + half_ov, dy + dh - half_ov))
    if tile.has_right and tile.has_bottom:
        cross_pts.append(QPointF(dx + dw - half_ov, dy + dh - half_ov))

    p.setPen(QPen(col, 0.25, Qt.SolidLine))
    r = 2.0
    for pt in cross_pts:
        p.drawEllipse(pt, r, r)
        p.drawLine(QPointF(pt.x() - r - 1.2, pt.y()), QPointF(pt.x() + r + 1.2, pt.y()))
        p.drawLine(QPointF(pt.x(), pt.y() - r - 1.2), QPointF(pt.x(), pt.y() + r + 1.2))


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
        _draw_text_mm(
            p, 0.0, 0.0, txt,
            mm_height=cfg.dim_text_mm,
            color=color,
            bold=True,
            align=Qt.AlignHCenter | Qt.AlignVCenter,
            box_w=54.0,
            box_h=cfg.dim_text_mm * 2.2,
        )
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

        h_dir = 1.0 if ux >= -0.05 else -1.0
        shelf_len = max(9.0, len(txt) * cfg.dim_text_mm * 0.66 + 2.5)
        sx_end = ex + h_dir * shelf_len
        p.drawLine(QPointF(ex, ey), QPointF(sx_end, ey))

        tx = (ex + sx_end) * 0.5
        ty = ey - cfg.dim_text_mm * 0.78
        _draw_text_mm(
            p, tx, ty, txt,
            mm_height=cfg.dim_text_mm,
            color=color,
            bold=True,
            align=Qt.AlignHCenter | Qt.AlignVCenter,
            box_w=shelf_len + 8.0,
            box_h=cfg.dim_text_mm * 2.2,
        )
    p.restore()


def _draw_custom_dim(
    p: QPainter,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    color: QColor,
) -> None:
    """Draw a CAD-style linear, diameter (Ø), or radius (R) dimension per IRAM 4513."""
    if not cd.visible:
        return
    if getattr(cd, "kind", "linear") in ("diameter", "radius"):
        _draw_radial_dim(p, cd, cfg, color)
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
    _draw_text_mm(
        p,
        0.0,
        0.0,
        txt,
        mm_height=cfg.dim_text_mm,
        color=color,
        bold=True,
        align=Qt.AlignHCenter | Qt.AlignVCenter,
        box_w=64.0,
        box_h=cfg.dim_text_mm * 2.2,
    )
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

    s_txt = "1:1 (REAL)" if abs(layout.effective_scale - 1.0) < 1e-3 else f"{layout.effective_scale:.2f}:1"
    std_txt = "ISO (1er Diedro)" if cfg.standard.upper() == "ISO" else "ANSI (3er Diedro)"
    _draw_text_mm(p, c1 + 2.0, y + 4.5, f"ESCALA: {s_txt}", 2.4, theme["text"], bold=True, box_w=w * 0.16)
    _draw_text_mm(p, c1 + 2.0, y + 10.2, f"Norma: {std_txt}", 2.0, theme["subtext"], box_w=w * 0.16)
    _draw_projection_symbol(p, c2 - 9.0, y + h * 0.5, 6.2, cfg.standard, theme["text"])

    _draw_text_mm(p, c2 + 2.0, y + 4.5, f"PAPEL: {cfg.paper_size}", 2.3, theme["text"], bold=True, box_w=w * 0.16)
    _draw_text_mm(p, c2 + 2.0, y + 10.2, f"Fecha: {date_str}", 2.0, theme["subtext"], box_w=w * 0.16)

    total_sheets = len(layout.tiles)
    if total_sheets == 1:
        _draw_text_mm(p, c3 + 2.0, y + 4.5, tb.sheet_no.strip()[:12] or "HOJA 1/1", 2.3, theme["text"], bold=True, box_w=w * 0.14)
        _draw_text_mm(p, c3 + 2.0, y + 10.2, "Imprimir 100%", 1.9, theme["subtext"], box_w=w * 0.14)
    else:
        _draw_text_mm(p, c3 + 2.0, y + 4.5, f"MOSAICO {layout.cols}×{layout.rows}", 2.3, theme["cal"], bold=True, box_w=w * 0.14)
        _draw_text_mm(p, c3 + 2.0, y + 10.2, f"{total_sheets} hojas 100%", 1.9, theme["subtext"], box_w=w * 0.14)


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
    header_str = (tb.header.strip() or "BLUEPRINT 3D — PLANO TÉCNICO").upper()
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

    # Lower section split into 3 columns
    rem_h = h - banner_h
    row_h = rem_h / 3.0
    c1 = x + w * 0.36
    c2 = x + w * 0.70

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
    _draw_text_mm(p, x + 2.0, y_mid + row_h * 0.5, f"AUTOR: {tb.author.strip()}", 2.1, theme["text"], bold=True, box_w=l_w)
    _draw_text_mm(p, x + 2.0, y_mid + row_h * 1.5, f"PROY./DIV.: {tb.project.strip()}", 2.0, theme["text"], box_w=l_w)
    _draw_text_mm(p, x + 2.0, y_mid + row_h * 2.5, f"FECHA: {date_str}", 2.0, theme["text"], box_w=l_w)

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
        f"ESC. {s_txt} ({std_txt}) • {mx:.1f}×{my:.1f}×{mz:.1f} mm",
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
    lam_txt = tb.sheet_no.strip() or (f"MOSAICO {layout.cols}×{layout.rows}" if total_sheets > 1 else "LÁMINA Nº 1")
    if total_sheets > 1 and "MOSAICO" not in lam_txt.upper():
        lam_txt = f"{lam_txt} ({layout.cols}×{layout.rows})"
    _draw_text_mm(p, c2 + 2.0, y_mid + row_h * 0.5, lam_txt, 2.1, theme["cal"] if total_sheets > 1 else theme["text"], bold=True, box_w=r_w)
    _draw_text_mm(p, c2 + 2.0, y_mid + row_h * 1.5, f"REVISÓ: {tb.reviewer.strip()}", 2.0, theme["text"], box_w=r_w)
    _draw_text_mm(p, c2 + 2.0, y_mid + row_h * 2.5, f"MAT./OBS.: {tb.material.strip()}", 2.0, theme["text"], box_w=r_w)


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
        _draw_placed_view(p, pv, cfg, theme)
    for cd in cfg.custom_dims:
        _draw_custom_dim(p, cd, cfg, theme["dim"])
    p.restore()

    # 2c) Calibration bar: ONLY ONCE, top-left of A1
    if cfg.show_calibration and tile.col == 0 and tile.row == 0:
        _draw_calibration_bar(p, dx + 3.0, dy + 3.0, layout.effective_scale, theme)

    # 2d) Interior seam cut lines & crosshairs
    _draw_registration_marks(p, layout, tile, cfg.overlap_mm, theme)

    # 2e) Multi-page single title block: ONLY in bottom-right corner of bottom-right sheet
    if is_mosaic and tile.col == layout.cols - 1 and tile.row == layout.rows - 1:
        safe_left = dx + (cfg.overlap_mm * 0.5 + 3.0 if tile.has_left else 0.0)
        tb_w = min(185.0, (dx + dw) - safe_left)
        tb_h = layout.title_h
        _draw_title_block_rect(p, dx + dw - tb_w, dy + dh - tb_h, tb_w, tb_h, layout, cfg, model_name, theme)

    p.restore()

    # 3) Technical Frame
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

        total_sheets = len(layout.tiles)
        tag = (
            f"MOSAICO {tile.code} (Hoja {tile.index}/{total_sheets} • Fila {tile.row + 1}, Col {tile.col + 1})"
            f" — {model_name[:32]} • Cortar por línea punteada y alinear cruces (+)"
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
) -> None:
    writer = QPdfWriter(filepath)
    writer.setTitle(f"Cota3D - {model_name}")
    writer.setCreator("Cota3D")

    dpi = 600
    writer.setResolution(dpi)

    page_size = QPageSize(QSizeF(layout.paper_w, layout.paper_h), QPageSize.Millimeter, "CustomBlueprint")
    page_layout = QPageLayout(page_size, QPageLayout.Portrait, QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Millimeter)
    writer.setPageLayout(page_layout)
    writer.setPageMargins(QMarginsF(0.0, 0.0, 0.0, 0.0), QPageLayout.Millimeter)

    mm_to_dev_x = (dpi / 25.4) * (cfg.cal_x_pct / 100.0)
    mm_to_dev_y = (dpi / 25.4) * (cfg.cal_y_pct / 100.0)
    painter = QPainter(writer)
    painter.setRenderHint(QPainter.Antialiasing, True)
    try:
        for i, tile in enumerate(layout.tiles):
            if i > 0:
                writer.newPage()
            painter.save()
            painter.scale(mm_to_dev_x, mm_to_dev_y)
            render_sheet(painter, layout, tile, cfg, model_name)
            painter.restore()
    finally:
        painter.end()


def export_pngs(
    base_filepath: str,
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    model_name: str,
    dpi: int = 300,
) -> List[str]:
    mm_to_px = dpi / 25.4
    w_px = int(round(layout.paper_w * mm_to_px))
    h_px = int(round(layout.paper_h * mm_to_px))
    dpm = int(round(dpi / 0.0254))

    stem, _ = os.path.splitext(base_filepath)
    saved: List[str] = []

    for tile in layout.tiles:
        out_path = f"{stem}.png" if len(layout.tiles) == 1 else f"{stem}_{tile.code}.png"
        img = QImage(w_px, h_px, QImage.Format_RGB32)
        img.setDotsPerMeterX(dpm)
        img.setDotsPerMeterY(dpm)

        painter = QPainter(img)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        try:
            painter.scale(mm_to_px * (cfg.cal_x_pct / 100.0), mm_to_px * (cfg.cal_y_pct / 100.0))
            render_sheet(painter, layout, tile, cfg, model_name)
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
) -> None:
    """Print all sheets directly to a QPrinter at exact 1:1 physical mm scale (with printer calibration)."""
    dpi = max(72, printer.resolution())
    mm_to_dev_x = (dpi / 25.4) * (cfg.cal_x_pct / 100.0)
    mm_to_dev_y = (dpi / 25.4) * (cfg.cal_y_pct / 100.0)
    painter = QPainter(printer)
    painter.setRenderHint(QPainter.Antialiasing, True)
    try:
        for i, tile in enumerate(layout.tiles):
            if i > 0:
                printer.newPage()
            painter.save()
            painter.scale(mm_to_dev_x, mm_to_dev_y)
            render_sheet(painter, layout, tile, cfg, model_name)
            painter.restore()
    finally:
        painter.end()


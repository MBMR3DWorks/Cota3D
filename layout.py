"""
layout.py — Technical Orthographic Layout & Seamless Multi-Page Auto-Tiling Engine.

Computes strictly aligned engineering views (ISO First-Angle or ANSI Third-Angle)
in exact physical millimeters, with smart Landscape/Portrait isometric placement,
anti-seam mosaic anchoring, custom IRAM line weights, and editable title block data.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional, Tuple

from engine import ProjectedView


PAPER_SIZES_MM: Dict[str, Tuple[float, float]] = {
    "A5":       (148.0, 210.0),
    "A4":       (210.0, 297.0),
    "A3":       (297.0, 420.0),
    "A2":       (420.0, 594.0),
    "A1":       (594.0, 841.0),
    "A0":       (841.0, 1189.0),
    "Carta":    (215.9, 279.4),
    "Oficio":   (215.9, 355.6),
    "Tabloide": (279.4, 431.8),
}


def format_dim_value(val_mm: float, unit: str = "mm", prefix: str = "", decimals: int = 2) -> str:
    """Format a length/radius/diameter (stored in mm) into the chosen display unit."""
    prec = max(0, min(3, int(decimals)))
    u = (unit or "mm").lower()
    if u == "cm":
        return f"{prefix}{val_mm / 10.0:.{prec}f} cm"
    if u == "m":
        return f"{prefix}{val_mm / 1000.0:.{min(4, prec + 1)}f} m"
    if u == "in":
        return f"{prefix}{val_mm / 25.4:.{prec}f} in"
    return f"{prefix}{val_mm:.{prec}f} mm"


@dataclass
class CustomDimension:
    # Linear: (x1,y1)-(x2,y2) endpoints in virtual poster canvas mm + offset_mm.
    # Radial ("diameter" / "radius"): (x1,y1) = circle center, (x2,y2) = leader/label anchor, radius_mm = canvas radius.
    x1: float
    y1: float
    x2: float
    y2: float
    dist_mm: float
    offset_mm: float = 0.0   # Perpendicular offset in canvas mm (pulls linear dim outside the part)
    label: str = ""          # Optional custom text override
    visible: bool = True
    kind: str = "linear"     # "linear", "diameter", "radius", "angle", "note", "pcd", "roughness", or "detail"
    radius_mm: float = 0.0   # Circle/arc radius in canvas mm (for "diameter"/"radius"/"angle"/"pcd"/"detail")
    unit: str = ""           # "" = inherit global dim_unit, or "mm"/"cm"/"m"/"in"
    view_name: str = ""      # Parent orthographic view name ("front", "top", etc.) so dims reflow with view
    x3: float = 0.0          # 2nd arm point X in canvas mm (used by kind == "angle", or hole count for "pcd")
    y3: float = 0.0          # 2nd arm point Y in canvas mm (used by kind == "angle")
    tolerance: str = ""      # Optional dimensional tolerance ("±0.10", "+0.05/-0.02", "H7")
    detail_scale: float = 2.0  # Zoom factor for kind == "detail" (e.g. 2.0 -> 2:1)


@dataclass
class TitleBlockData:
    style: str = "compact"         # "compact" (14 mm) or "iram" (22 mm technical school style)
    header: str = "COTA3D — PLANO TÉCNICO"
    author: str = ""
    project: str = ""
    title: str = ""                # Empty = auto-use model filename
    sheet_no: str = "LÁMINA Nº 1"
    reviewer: str = ""
    material: str = ""
    date_str: str = ""             # Empty = auto-use today's date
    general_tolerance: str = ""    # Optional general tolerance note (e.g. "ISO 2768-m")
    material_density: float = 0.0  # Optional material density in g/cm³ for estimated mass display


@dataclass
class BlueprintConfig:
    standard: str = "ISO"          # "ISO" (1st-angle / IRAM) or "ANSI" (3rd-angle)
    scale: float = 1.0             # 1.0 = 1:1, 0.5 = 1:2, 2.0 = 2:1; <= 0 means Auto-Fit
    paper_size: str = "A4"         # "A4", "A3", "Carta"
    orientation: str = "Auto"      # "Auto", "Portrait", "Landscape"
    auto_tile: bool = True         # Split across multiple sheets if larger than 1 sheet
    overlap_mm: float = 10.0       # Overlap between adjacent tiled sheets
    margin_mm: float = 10.0        # Printer-safe border margin
    view_gap_mm: float = 18.0      # Spacing between aligned views
    show_hidden: bool = True
    show_grid: bool = True
    grid_step_mm: float = 10.0     # Adjustable grid spacing (mm)
    show_dimensions: bool = True
    show_centerlines: bool = True
    show_labels: bool = True
    show_calibration: bool = True
    show_mosaic_header: bool = True
    show_mosaic_crosses: bool = True
    show_mosaic_grid_in_title: bool = True
    show_iso_frame: bool = False   # ISO 5457 / IRAM 4504 5 mm alphanumeric reference zones + centering marks
    binding_margin: bool = False   # IRAM 4504 25 mm left binding margin
    model_volume_cm3: float = 0.0  # Optional 3D volume in cm³ for estimated mass in title block
    theme: str = "white"           # "white", "blueprint", "dark", "ink"
    blueprint_font: str = "tecnico"  # "tecnico" (IRAM 4503) or "mono" (Consolas/DejaVu)
    # IRAM 4502 line weights (exact mm)
    vis_width_mm: float = 0.35
    hid_width_mm: float = 0.18
    dim_width_mm: float = 0.22
    dim_text_mm: float = 2.6
    # Editable title block
    title_block: TitleBlockData = field(default_factory=TitleBlockData)
    # Cross-section (Corte A-A)
    section_enabled: bool = False
    section_axis: str = "Z"        # "Z", "Y", "X"
    section_ratio: float = 0.5     # 0.01 .. 0.99
    # Printer scale calibration compensation (100.0 = exact 1:1)
    cal_x_pct: float = 100.0
    cal_y_pct: float = 100.0
    # Custom user measurements
    custom_dims: List[CustomDimension] = field(default_factory=list)
    dim_unit: str = "mm"           # Display unit for all dimensions: "mm", "cm", "m", "in"
    dim_decimals: int = 2          # Precision decimals for displayed dimensions (0..3)
    # Manual Sims-style view offsets (canvas mm): "__ortho__" (rigid block) or secondary view name
    view_offsets: Dict[str, Tuple[float, float]] = field(default_factory=dict)
    # Assembly / Exploded View + BOM + Technical Shading (v1.4.0)
    exploded_enabled: bool = False
    exploded_separate_sheet: bool = False
    exploded_factor: float = 1.0
    exploded_mode: str = "auto"
    show_balloons: bool = True
    balloon_offsets: Dict[int, Tuple[float, float]] = field(default_factory=dict)
    show_bom: bool = True
    bom_entries: List[Any] = field(default_factory=list)
    show_shaded: bool = False
    lang: str = "es"               # "es" or "en" — controls blueprint labels, title block, BOM & DXF text


def bom_table_metrics(
    cfg: BlueprintConfig,
    draw_w: float,
    draw_h: float = 240.0,
) -> Tuple[float, float, int, int, float, float]:
    """
    Compute adaptive BOM table metrics:
      (total_w, total_h, n_cols, rows_per_col, hdr_h, row_h).
    Supports >18 items seamlessly via compact rows and optional 2-column layout.
    """
    if not (getattr(cfg, "show_bom", True) and getattr(cfg, "bom_entries", None)):
        return 0.0, 0.0, 1, 0, 5.8, 4.6
    entries = cfg.bom_entries
    n = len(entries)
    col_w = min(88.0, max(58.0, draw_w * 0.34))

    if n <= 18:
        hdr_h, row_h = 5.8, 4.6
    elif n <= 30:
        hdr_h, row_h = 5.2, 4.0
    else:
        hdr_h, row_h = 4.8, 3.5

    cal_top = 10.0 if cfg.show_calibration else 3.0
    avail_h = max(60.0, float(draw_h) - cal_top - 6.0)
    max_per_col = max(10, int((avail_h - hdr_h - 4.2) // row_h))
    col_gap = 2.5

    if n <= max_per_col:
        n_cols = 1
        rows_per_col = n
        extra = 0
    elif col_w * 2.0 + col_gap + 0.5 <= draw_w * 0.72:
        n_cols = 2
        cap = 2 * max_per_col
        shown = min(n, cap)
        rows_per_col = min(max_per_col, (shown + 1) // 2)
        extra = max(0, n - shown)
    else:
        n_cols = 1
        rows_per_col = max_per_col
        extra = max(0, n - max_per_col)

    total_w = col_w if n_cols == 1 else (col_w * 2.0 + col_gap)
    total_h = hdr_h + rows_per_col * row_h + (4.2 if extra > 0 else 0.0)
    return total_w, total_h, n_cols, rows_per_col, hdr_h, row_h


def bom_table_size_mm(cfg: BlueprintConfig, draw_w: float, draw_h: float = 240.0) -> Tuple[float, float]:
    """Return physical (width_mm, height_mm) of the top-left BOM table when active."""
    w, h, _, _, _, _ = bom_table_metrics(cfg, draw_w, draw_h=draw_h)
    return w, h


def bom_table_rect_mm(
    cfg: BlueprintConfig,
    draw_w: float,
    has_exploded: bool = False,
    draw_h: float = 240.0,
) -> Optional[Tuple[float, float, float, float]]:
    """Return physical (x0, y0, x1, y1) on Sheet A1 of the BOM table when active, or None."""
    if not (
        getattr(cfg, "show_bom", True)
        and getattr(cfg, "bom_entries", None)
        and (getattr(cfg, "exploded_enabled", False) or has_exploded)
    ):
        return None
    bom_w, bom_h = bom_table_size_mm(cfg, draw_w, draw_h=draw_h)
    if bom_w <= 0.0 or bom_h <= 0.0:
        return None
    cal_top = 10.0 if cfg.show_calibration else 3.0
    return (3.0, cal_top, 3.0 + bom_w, cal_top + bom_h)


@dataclass
class PlacedView:
    view: ProjectedView
    x: float
    y: float
    w: float
    h: float
    scale: float
    auto_x: float = 0.0
    auto_y: float = 0.0


@dataclass
class SheetTile:
    col: int
    row: int
    code: str            # e.g. "A1", "B1", "A2"
    index: int           # 1-based sheet index
    origin_x: float
    origin_y: float
    has_left: bool
    has_right: bool
    has_top: bool
    has_bottom: bool


@dataclass
class BlueprintLayout:
    placed_views: List[PlacedView] = field(default_factory=list)
    tiles: List[SheetTile] = field(default_factory=list)
    effective_scale: float = 1.0
    paper_w: float = 210.0
    paper_h: float = 297.0
    orientation_used: str = "Portrait"
    cols: int = 1
    rows: int = 1
    draw_x: float = 10.0
    draw_y: float = 10.0
    draw_w: float = 190.0
    draw_h: float = 263.0
    title_h: float = 14.0
    canvas_w: float = 190.0
    canvas_h: float = 263.0
    model_dims_mm: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    invalidated_offsets: List[str] = field(default_factory=list)

    @property
    def is_mosaic(self) -> bool:
        return self.cols > 1 or self.rows > 1


ORTHO_VIEWS: Tuple[str, ...] = ("front", "top", "bottom", "right", "left", "back")
SECONDARY_VIEWS: Tuple[str, ...] = ("iso", "cavalier", "section", "exploded")


def _base_grid_slots(standard: str) -> Dict[str, Tuple[int, int]]:
    if standard.upper() == "ANSI":
        return {
            "top":    (1, 0),
            "left":   (0, 1),
            "front":  (1, 1),
            "right":  (2, 1),
            "back":   (3, 1),
            "bottom": (1, 2),
        }
    else:
        return {
            "bottom": (1, 0),
            "right":  (0, 1),
            "front":  (1, 1),
            "left":   (2, 1),
            "back":   (3, 1),
            "top":    (1, 2),
        }


def _has_secondary(views: Dict[str, ProjectedView]) -> bool:
    return any(k in views for k in SECONDARY_VIEWS)


def _exploded_balloon_extra_pads(
    views: Dict[str, ProjectedView],
    config: BlueprintConfig,
) -> Optional[Dict[str, Tuple[float, float, float, float]]]:
    """Return extra (left, top, right, bottom) mm clearance around the exploded view for balloons + title."""
    v_exp = views.get("exploded")
    if v_exp is None or not getattr(config, "show_balloons", True) or not getattr(v_exp, "part_anchors", None):
        return None
    n_items = len({getattr(a, "item_no", idx) for idx, a in enumerate(v_exp.part_anchors)})
    side_pad = 13.5 if n_items <= 10 else 15.5
    top_pad = 16.5 if n_items <= 10 else 18.5
    return {"exploded": (side_pad, top_pad, side_pad, side_pad)}


def _rects_clear(
    ax: float,
    ay: float,
    aw: float,
    ah: float,
    others: List[PlacedView],
    gap: float,
    a_pad: Tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0),
    extra_pads: Optional[Dict[str, Tuple[float, float, float, float]]] = None,
) -> bool:
    """Return True iff expanded [ax, ay, ax+aw, ay+ah] maintains >= gap clearance from all views in others."""
    eps = 1e-4
    ax0 = ax - a_pad[0]
    ay0 = ay - a_pad[1]
    ax1 = ax + aw + a_pad[2]
    ay1 = ay + ah + a_pad[3]
    for opv in others:
        op = (extra_pads or {}).get(opv.view.name, (0.0, 0.0, 0.0, 0.0))
        ox0, oy0 = opv.x - op[0], opv.y - op[1]
        ox1, oy1 = opv.x + opv.w + op[2], opv.y + opv.h + op[3]
        ov_x = min(ax1, ox1) - max(ax0, ox0)
        ov_y = min(ay1, oy1) - max(ay0, oy0)
        if ov_x > -gap + eps and ov_y > -gap + eps:
            return False
    return True


def _candidate_iso_slots(views: Dict[str, ProjectedView], standard: str) -> List[object]:
    if not _has_secondary(views):
        return [None]
    return ["pocket_strict", "pocket_expand", "bottom_row", "side_right", "side_right_row"]


def _place_views_at_scale(
    views: Dict[str, ProjectedView],
    scale: float,
    standard: str,
    gap_mm: float,
    iso_slot: object = None,
    pad_left: float = 14.0,
    pad_right: float = 8.0,
    pad_top: float = 15.0,
    pad_bottom: float = 11.0,
    extra_pads: Optional[Dict[str, Tuple[float, float, float, float]]] = None,
) -> Tuple[List[PlacedView], float, float]:
    if not views:
        return [], 0.0, 0.0

    # --- Phase 1: Immutable Orthographic Grid (ONLY ORTHO_VIEWS ever affect col_w / row_h) ---
    base = _base_grid_slots(standard)
    ortho_items = [(k, views[k], base[k]) for k in ORTHO_VIEWS if k in views and k in base]

    placed: List[PlacedView] = []
    col_w: Dict[int, float] = {}
    row_h: Dict[int, float] = {}
    col_x: Dict[int, float] = {}
    row_y: Dict[int, float] = {}

    if ortho_items:
        ortho_cols = sorted({c for _, _, (c, _) in ortho_items})
        ortho_rows = sorted({r for _, _, (_, r) in ortho_items})
        col_w = {c: 0.0 for c in ortho_cols}
        row_h = {r: 0.0 for r in ortho_rows}
        for _, v, (c, r) in ortho_items:
            col_w[c] = max(col_w[c], v.width * scale)
            row_h[r] = max(row_h[r], v.height * scale)

        cur_x = 0.0
        for c in ortho_cols:
            col_x[c] = cur_x
            cur_x += col_w[c] + gap_mm

        cur_y = 0.0
        for r in ortho_rows:
            row_y[r] = cur_y
            cur_y += row_h[r] + gap_mm

        for _, v, (c, r) in ortho_items:
            vw = v.width * scale
            vh = v.height * scale
            px = col_x[c] + (col_w[c] - vw) * 0.5
            py = row_y[r] + (row_h[r] - vh)
            placed.append(PlacedView(view=v, x=px, y=py, w=vw, h=vh, scale=scale))

        ortho_min_x = min(pv.x for pv in placed)
        ortho_min_y = min(pv.y for pv in placed)
        ortho_max_x = max(pv.x + pv.w for pv in placed)
        ortho_max_y = max(pv.y + pv.h for pv in placed)
    else:
        ortho_min_x = ortho_min_y = ortho_max_x = ortho_max_y = 0.0

    # --- Phase 2: True 2D Non-Overlapping Placement for Secondary Views (ISO / Cavalier / Section / Exploded) ---
    sec_keys = [k for k in SECONDARY_VIEWS if k in views]
    ep_map = extra_pads or {}
    if sec_keys:
        if not ortho_items:
            max_h = max(views[k].height * scale for k in sec_keys)
            cur_x = 0.0
            prev_r = 0.0
            for idx_s, skey in enumerate(sec_keys):
                v = views[skey]
                ep = ep_map.get(skey, (0.0, 0.0, 0.0, 0.0))
                if idx_s > 0:
                    cur_x += prev_r + ep[0]
                vw, vh = v.width * scale, v.height * scale
                py = (max_h - vh) * 0.5
                placed.append(PlacedView(view=v, x=cur_x, y=py, w=vw, h=vh, scale=scale))
                cur_x += vw + gap_mm
                prev_r = ep[2]
        else:
            mode = iso_slot if isinstance(iso_slot, str) else "pocket_strict"
            if mode == "bottom_row":
                pads_x = sum(
                    (ep_map.get(sec_keys[i], (0, 0, 0, 0))[2] + ep_map.get(sec_keys[i + 1], (0, 0, 0, 0))[0])
                    for i in range(len(sec_keys) - 1)
                )
                row_w = sum(views[k].width * scale for k in sec_keys) + gap_mm * max(0, len(sec_keys) - 1) + pads_x
                max_h = max(views[k].height * scale for k in sec_keys)
                max_top = max(ep_map.get(k, (0.0, 0.0, 0.0, 0.0))[1] for k in sec_keys)
                cur_x = 0.5 * (ortho_min_x + ortho_max_x - row_w)
                y0 = ortho_max_y + gap_mm + max_top
                prev_r = 0.0
                for idx_s, skey in enumerate(sec_keys):
                    v = views[skey]
                    ep = ep_map.get(skey, (0.0, 0.0, 0.0, 0.0))
                    if idx_s > 0:
                        cur_x += prev_r + ep[0]
                    vw, vh = v.width * scale, v.height * scale
                    placed.append(PlacedView(view=v, x=cur_x, y=y0 + (max_h - vh) * 0.5, w=vw, h=vh, scale=scale))
                    cur_x += vw + gap_mm
                    prev_r = ep[2]
            elif mode == "side_right":
                pads_y = sum(
                    (ep_map.get(sec_keys[i], (0, 0, 0, 0))[3] + ep_map.get(sec_keys[i + 1], (0, 0, 0, 0))[1])
                    for i in range(len(sec_keys) - 1)
                )
                col_tot_h = sum(views[k].height * scale for k in sec_keys) + gap_mm * max(0, len(sec_keys) - 1) + pads_y
                max_w = max(views[k].width * scale for k in sec_keys)
                max_left = max(ep_map.get(k, (0.0, 0.0, 0.0, 0.0))[0] for k in sec_keys)
                x0 = ortho_max_x + gap_mm + max_left
                cur_y = 0.5 * (ortho_min_y + ortho_max_y - col_tot_h)
                prev_b = 0.0
                for idx_s, skey in enumerate(sec_keys):
                    v = views[skey]
                    ep = ep_map.get(skey, (0.0, 0.0, 0.0, 0.0))
                    if idx_s > 0:
                        cur_y += prev_b + ep[1]
                    vw, vh = v.width * scale, v.height * scale
                    placed.append(PlacedView(view=v, x=x0 + (max_w - vw) * 0.5, y=cur_y, w=vw, h=vh, scale=scale))
                    cur_y += vh + gap_mm
                    prev_b = ep[3]
            elif mode == "side_right_row":
                max_h = max(views[k].height * scale for k in sec_keys)
                cur_x = ortho_max_x + gap_mm
                y0 = 0.5 * (ortho_min_y + ortho_max_y - max_h)
                prev_r = 0.0
                for idx_s, skey in enumerate(sec_keys):
                    v = views[skey]
                    ep = ep_map.get(skey, (0.0, 0.0, 0.0, 0.0))
                    cur_x += (ep[0] if idx_s == 0 else prev_r + ep[0])
                    vw, vh = v.width * scale, v.height * scale
                    placed.append(PlacedView(view=v, x=cur_x, y=y0 + (max_h - vh) * 0.5, w=vw, h=vh, scale=scale))
                    cur_x += vw + gap_mm
                    prev_r = ep[2]
            else:
                allow_expand = (mode == "pocket_expand")
                pocket_order = ("TR", "TL", "BR", "BL") if standard.upper() == "ANSI" else ("BL", "BR", "TL", "TR")
                sec_placed: List[PlacedView] = []
                deferred: List[str] = []

                for skey in sec_keys:
                    v = views[skey]
                    vw, vh = v.width * scale, v.height * scale
                    ep = ep_map.get(skey, (0.0, 0.0, 0.0, 0.0))
                    chosen_xy: Optional[Tuple[float, float]] = None

                    # 1) Try open L-quadrant pockets around center column 1 / row 1 without ever shifting ortho
                    if 1 in col_x and 1 in row_y:
                        for qname in pocket_order:
                            px: Optional[float] = None
                            py: Optional[float] = None
                            if qname == "BL" and 2 in row_y:
                                y_min = row_y[1] + row_h[1] + gap_mm + ep[1]
                                x_max = col_x[1] - gap_mm - ep[2]
                                avail_w = max(0.0, x_max - (ortho_min_x + ep[0]))
                                avail_h = max(0.0, (ortho_max_y - ep[3]) - y_min)
                                if vw <= avail_w + 1e-4:
                                    px = ortho_min_x + ep[0] + (avail_w - vw) * 0.5
                                elif allow_expand:
                                    px = x_max - vw
                                py = y_min + (avail_h - vh) * 0.5 if vh <= avail_h + 1e-4 else y_min
                            elif qname == "BR" and 2 in row_y:
                                y_min = row_y[1] + row_h[1] + gap_mm + ep[1]
                                x_min = col_x[1] + col_w[1] + gap_mm + ep[0]
                                avail_w = max(0.0, (ortho_max_x - ep[2]) - x_min)
                                avail_h = max(0.0, (ortho_max_y - ep[3]) - y_min)
                                if vw <= avail_w + 1e-4:
                                    px = x_min + (avail_w - vw) * 0.5
                                elif allow_expand:
                                    px = x_min
                                py = y_min + (avail_h - vh) * 0.5 if vh <= avail_h + 1e-4 else y_min
                            elif qname == "TR" and 0 in row_y:
                                y_max = row_y[1] - gap_mm - ep[3]
                                x_min = col_x[1] + col_w[1] + gap_mm + ep[0]
                                avail_w = max(0.0, (ortho_max_x - ep[2]) - x_min)
                                avail_h = max(0.0, y_max - (ortho_min_y + ep[1]))
                                if vw <= avail_w + 1e-4:
                                    px = x_min + (avail_w - vw) * 0.5
                                elif allow_expand:
                                    px = x_min
                                py = ortho_min_y + ep[1] + (avail_h - vh) * 0.5 if vh <= avail_h + 1e-4 else (y_max - vh)
                            elif qname == "TL" and 0 in row_y:
                                y_max = row_y[1] - gap_mm - ep[3]
                                x_max = col_x[1] - gap_mm - ep[2]
                                avail_w = max(0.0, x_max - (ortho_min_x + ep[0]))
                                avail_h = max(0.0, y_max - (ortho_min_y + ep[1]))
                                if vw <= avail_w + 1e-4:
                                    px = ortho_min_x + ep[0] + (avail_w - vw) * 0.5
                                elif allow_expand:
                                    px = x_max - vw
                                py = ortho_min_y + ep[1] + (avail_h - vh) * 0.5 if vh <= avail_h + 1e-4 else (y_max - vh)

                            if px is not None and py is not None and _rects_clear(px, py, vw, vh, placed, gap_mm, a_pad=ep, extra_pads=ep_map):
                                chosen_xy = (px, py)
                                break

                    # 2) If a secondary view already took a lower pocket, try pairing cleanly below ortho beside it
                    if chosen_xy is None and sec_placed:
                        y_base = ortho_max_y + gap_mm + ep[1]
                        left_sec = min(sec_placed, key=lambda sp: sp.x)
                        right_sec = max(sec_placed, key=lambda sp: sp.x + sp.w)
                        ls_ep = ep_map.get(left_sec.view.name, (0.0, 0.0, 0.0, 0.0))
                        rs_ep = ep_map.get(right_sec.view.name, (0.0, 0.0, 0.0, 0.0))
                        cand_spans = [
                            (ortho_min_x + ep[0], left_sec.x - ls_ep[0] - gap_mm - ep[2], left_sec),
                            (right_sec.x + right_sec.w + rs_ep[2] + gap_mm + ep[0], ortho_max_x - ep[2], right_sec),
                        ]
                        for sx0, sx1, ref_pv in cand_spans:
                            span_w = sx1 - sx0
                            if vw <= span_w + 1e-4:
                                px = sx0 + (span_w - vw) * 0.5
                                py = max(y_base, ref_pv.y + (ref_pv.h - vh) * 0.5)
                                if _rects_clear(px, py, vw, vh, placed, gap_mm, a_pad=ep, extra_pads=ep_map):
                                    chosen_xy = (px, py)
                                    break

                    if chosen_xy is not None:
                        pv_sec = PlacedView(view=v, x=chosen_xy[0], y=chosen_xy[1], w=vw, h=vh, scale=scale)
                        placed.append(pv_sec)
                        sec_placed.append(pv_sec)
                    else:
                        deferred.append(skey)

                # 3) Any remaining secondary views share one centered horizontal band beneath everything
                if deferred:
                    cur_min_x = min(pv.x for pv in placed)
                    cur_max_x = max(pv.x + pv.w for pv in placed)
                    cur_max_y = max(pv.y + pv.h + ep_map.get(pv.view.name, (0.0, 0.0, 0.0, 0.0))[3] for pv in placed)
                    pads_x = sum(
                        (ep_map.get(deferred[i], (0, 0, 0, 0))[2] + ep_map.get(deferred[i + 1], (0, 0, 0, 0))[0])
                        for i in range(len(deferred) - 1)
                    )
                    row_w = sum(views[k].width * scale for k in deferred) + gap_mm * max(0, len(deferred) - 1) + pads_x
                    max_h = max(views[k].height * scale for k in deferred)
                    max_top = max(ep_map.get(k, (0.0, 0.0, 0.0, 0.0))[1] for k in deferred)
                    cur_x = 0.5 * (cur_min_x + cur_max_x - row_w)
                    y0 = cur_max_y + gap_mm + max_top
                    prev_r = 0.0
                    for idx_d, skey in enumerate(deferred):
                        v = views[skey]
                        ep = ep_map.get(skey, (0.0, 0.0, 0.0, 0.0))
                        if idx_d > 0:
                            cur_x += prev_r + ep[0]
                        vw, vh = v.width * scale, v.height * scale
                        placed.append(PlacedView(view=v, x=cur_x, y=y0 + (max_h - vh) * 0.5, w=vw, h=vh, scale=scale))
                        cur_x += vw + gap_mm
                        prev_r = ep[2]

    if not placed:
        return [], 0.0, 0.0

    # --- Final Normalization including extra pads (for exploded balloons & titles) ---
    min_x = min(pv.x for pv in placed)
    min_y = min(pv.y for pv in placed)
    max_x = max(pv.x + pv.w for pv in placed)
    max_y = max(pv.y + pv.h for pv in placed)
    if ep_map:
        exp_min_x = min(pv.x - ep_map.get(pv.view.name, (0.0, 0.0, 0.0, 0.0))[0] - 2.0 for pv in placed)
        exp_min_y = min(pv.y - ep_map.get(pv.view.name, (0.0, 0.0, 0.0, 0.0))[1] - 2.0 for pv in placed)
        exp_max_x = max(pv.x + pv.w + ep_map.get(pv.view.name, (0.0, 0.0, 0.0, 0.0))[2] + 2.0 for pv in placed)
        exp_max_y = max(pv.y + pv.h + ep_map.get(pv.view.name, (0.0, 0.0, 0.0, 0.0))[3] + 2.0 for pv in placed)
        env_x0 = min(min_x - pad_left, exp_min_x)
        env_y0 = min(min_y - pad_top, exp_min_y)
        env_x1 = max(max_x + pad_right, exp_max_x)
        env_y1 = max(max_y + pad_bottom, exp_max_y)
    else:
        env_x0 = min_x - pad_left
        env_y0 = min_y - pad_top
        env_x1 = max_x + pad_right
        env_y1 = max_y + pad_bottom

    shift_x = -env_x0
    shift_y = -env_y0
    for pv in placed:
        pv.x += shift_x
        pv.y += shift_y

    total_w = env_x1 - env_x0
    total_h = env_y1 - env_y0
    return placed, total_w, total_h


def _sheet_metrics(
    paper_size: str,
    orientation: str,
    margin_mm: float,
    reserve_title_h: float,
    left_margin_mm: Optional[float] = None,
    frame_band_mm: float = 0.0,
) -> Tuple[float, float, float, float]:
    pw, ph = PAPER_SIZES_MM.get(paper_size, (210.0, 297.0))
    if orientation == "Landscape":
        pw, ph = max(pw, ph), min(pw, ph)
    else:
        pw, ph = min(pw, ph), max(pw, ph)
    lm = margin_mm if left_margin_mm is None else float(left_margin_mm)
    draw_w = max(40.0, pw - lm - margin_mm - 2.0 * frame_band_mm)
    draw_h = max(40.0, ph - 2.0 * margin_mm - 2.0 * frame_band_mm - reserve_title_h)
    return pw, ph, draw_w, draw_h


def _compute_tile_grid(
    total_w: float,
    total_h: float,
    single_w: float,
    single_h: float,
    mosaic_w: float,
    mosaic_h: float,
    overlap: float,
    title_h: float,
) -> Tuple[int, int]:
    if total_w <= single_w + 0.05 and total_h <= single_h + 0.05:
        return 1, 1
    poster_h = total_h + title_h
    step_x = max(20.0, mosaic_w - overlap)
    step_y = max(20.0, mosaic_h - overlap)
    cols = 1 if total_w <= mosaic_w + 0.05 else max(1, math.ceil((total_w - overlap - 0.05) / step_x))
    rows = 1 if poster_h <= mosaic_h + 0.05 else max(1, math.ceil((poster_h - overlap - 0.05) / step_y))
    return cols, rows


def _layout_overlaps_bom(
    placed: List[PlacedView],
    config: BlueprintConfig,
    bom_rect: Optional[Tuple[float, float, float, float]],
    shift_x: float = 0.0,
    shift_y: float = 0.0,
    bom_pad: float = 3.5,
) -> bool:
    if bom_rect is None or not placed:
        return False
    bx0 = bom_rect[0] - 1.5
    by0 = bom_rect[1] - 1.5
    bx1 = bom_rect[2] + bom_pad
    by1 = bom_rect[3] + bom_pad
    for pv in placed:
        x0, y0, x1, y1 = view_clearance_rect(pv, config, None)
        if min(x1 + shift_x, bx1) - max(x0 + shift_x, bx0) > 0.0 and min(y1 + shift_y, by1) - max(y0 + shift_y, by0) > 0.0:
            return True
    return False


def _compute_zone_shifts(
    placed: List[PlacedView],
    total_w: float,
    total_h: float,
    avail_w: float,
    avail_h: float,
    config: BlueprintConfig,
    bom_rect: Optional[Tuple[float, float, float, float]],
    zone: str,
) -> Tuple[float, float, bool]:
    """Compute centered (shift_x, shift_y) within a BOM-free zone ('full', 'right', 'below') and whether it fits."""
    if not placed or total_w > avail_w + 1e-4 or total_h > avail_h + 1e-4:
        return 0.0, 0.0, False

    if zone == "full" or bom_rect is None:
        sx = max(0.0, (avail_w - total_w) * 0.5)
        sy = max(0.0, (avail_h - total_h) * 0.5)
        if _layout_overlaps_bom(placed, config, bom_rect, sx, sy):
            return 0.0, 0.0, False
        return sx, sy, True

    clear_rects = [view_clearance_rect(pv, config, None) for pv in placed]
    min_cx = min(r[0] for r in clear_rects)
    min_cy = min(r[1] for r in clear_rects)

    if zone == "right":
        base_sx = max(0.0, (bom_rect[2] + 4.0) - min_cx)
        max_sx = avail_w - total_w
        if base_sx > max_sx + 1e-4:
            return 0.0, 0.0, False
        sx = 0.5 * (base_sx + max_sx)
        cal_min_sy = max(0.0, 8.8 - min_cy) if (config.show_calibration and (min_cx + sx) < 126.0) else 0.0
        max_sy = avail_h - total_h
        if cal_min_sy > max_sy + 1e-4:
            return 0.0, 0.0, False
        sy = 0.5 * (cal_min_sy + max_sy)
        if _layout_overlaps_bom(placed, config, bom_rect, sx, sy):
            return 0.0, 0.0, False
        return sx, sy, True

    if zone == "below":
        base_sy = max(0.0, (bom_rect[3] + 4.0) - min_cy)
        max_sy = avail_h - total_h
        if base_sy > max_sy + 1e-4:
            return 0.0, 0.0, False
        sx = max(0.0, (avail_w - total_w) * 0.5)
        sy = 0.5 * (base_sy + max_sy)
        if _layout_overlaps_bom(placed, config, bom_rect, sx, sy):
            return 0.0, 0.0, False
        return sx, sy, True

    return 0.0, 0.0, False


def _pick_best_placement(
    views: Dict[str, ProjectedView],
    scale: float,
    config: BlueprintConfig,
    title_h: float,
    orientations: List[str],
) -> Tuple[str, Tuple[int, int] | None, int, int]:
    """
    Evaluate orientation(s) and candidate Isometric slot positions to minimize sheet count
    and maximize fit (e.g., placing Iso on the right side in Landscape so 4 views fit on 1 A4!).
    """
    iso_cands: List[object] = (
        _candidate_iso_slots(views, config.standard) if _has_secondary(views) else [None]
    )
    extra_pads = _exploded_balloon_extra_pads(views, config)
    has_exp = ("exploded" in views)

    best_choice = (orientations[0], iso_cands[0], 1, 1)
    best_score = (999999, 999999.0, 999999.0)

    for ori in orientations:
        lm = 25.0 if getattr(config, "binding_margin", False) else config.margin_mm
        fb = 5.0 if getattr(config, "show_iso_frame", False) else 0.0
        _, _, sw, sh = _sheet_metrics(config.paper_size, ori, config.margin_mm, title_h, left_margin_mm=lm, frame_band_mm=fb)
        _, _, mw, mh = _sheet_metrics(config.paper_size, ori, config.margin_mm, 0.0, left_margin_mm=lm, frame_band_mm=fb)
        bom_rect_s = bom_table_rect_mm(config, sw, has_exploded=has_exp, draw_h=sh)
        for slot_idx, iso_slot in enumerate(iso_cands):
            placed_cand, tw, th = _place_views_at_scale(
                views,
                scale,
                config.standard,
                config.view_gap_mm,
                iso_slot=iso_slot,
                extra_pads=extra_pads,
            )
            if config.auto_tile and config.scale > 0.0:
                c, r = _compute_tile_grid(tw, th, sw, sh, mw, mh, config.overlap_mm, title_h)
                if c == 1 and r == 1 and bom_rect_s is not None:
                    # Prefer orientation/slot where 1 sheet clears BOM without forcing extra sheets
                    ok_single = any(
                        _compute_zone_shifts(placed_cand, tw, th, sw, sh, config, bom_rect_s, zn)[2]
                        for zn in ("full", "right", "below")
                    )
                    if not ok_single:
                        # Check if unit-level nudge keeps it on 1 sheet
                        _, bom_fit_unit = _nudge_fixed_layout_around_bom(
                            placed_cand, tw, th, sw, sh, config, bom_rect_s, allow_unit=True
                        )
                        if not bom_fit_unit:
                            # Account for BOM space in mosaic grid
                            c_b, r_b = _compute_tile_grid(tw, th + (bom_rect_s[3] + 4.0), sw, sh, mw, mh, config.overlap_mm, title_h)
                            c_r, r_r = _compute_tile_grid(tw + (bom_rect_s[2] + 4.0), th, sw, sh, mw, mh, config.overlap_mm, title_h)
                            c, r = min((c_b, r_b), (c_r, r_r), key=lambda cr: (cr[0] * cr[1], cr[0], cr[1]))
            else:
                c, r = 1, 1
            sheets = c * r
            # Prefer fewer sheets, then tighter bounding area, then preferred slot order
            overflow = max(0.0, tw - sw) + max(0.0, th - sh) if sheets == 1 else 0.0
            area_waste = (c * mw * r * mh) - (tw * th)
            score = (sheets, overflow + area_waste * 0.001, float(slot_idx))
            if score < best_score:
                best_score = score
                best_choice = (ori, iso_slot, c, r)

    return best_choice


def _nudge_fixed_layout_around_bom(
    placed: List[PlacedView],
    total_w: float,
    total_h: float,
    canvas_w: float,
    usable_h: float,
    config: BlueprintConfig,
    bom_rect: Optional[Tuple[float, float, float, float]],
    allow_unit: bool = True,
) -> Tuple[Tuple[float, float], bool]:
    """
    When bom_rect is active and centered views overlap BOM at fixed scale:
    try shifting whole layout below/right, then try shifting only overlapping ortho/sec units right.
    Returns ((global_shift_x, global_shift_y), solved_without_overlap). Mutates nothing unless called directly on placed.
    """
    sx_def = max(0.0, (canvas_w - total_w) * 0.5)
    sy_def = max(0.0, (usable_h - total_h) * 0.5)
    if bom_rect is None or not _layout_overlaps_bom(placed, config, bom_rect, sx_def, sy_def):
        return (sx_def, sy_def), True

    # 1) Whole-layout "below" or "right" zone
    zone_cands: List[Tuple[float, float, float]] = []
    for zn in ("right", "below"):
        zx, zy, z_ok = _compute_zone_shifts(placed, total_w, total_h, canvas_w, usable_h, config, bom_rect, zn)
        if z_ok:
            zone_cands.append((math.hypot(zx - sx_def, zy - sy_def), zx, zy))
    if zone_cands:
        zone_cands.sort(key=lambda t: t[0])
        _, best_zx, best_zy = zone_cands[0]
        return (best_zx, best_zy), True

    if not allow_unit:
        return (sx_def, sy_def), False

    # 2) Unit-level nudge (keep e.g. wide Exploded view at bottom, shift overlapping upper Ortho right!)
    bx0, by0, bx1, by1 = bom_rect[0] - 1.5, bom_rect[1] - 1.5, bom_rect[2] + 3.5, bom_rect[3] + 3.5
    unit_rects: Dict[str, List[Tuple[float, float, float, float]]] = {}
    for pv in placed:
        uk = _unit_key_for_view(pv.view.name)
        r = view_clearance_rect(pv, config, None)
        unit_rects.setdefault(uk, []).append((r[0] + sx_def, r[1] + sy_def, r[2] + sx_def, r[3] + sy_def))

    ov_units = {
        uk
        for uk, rs in unit_rects.items()
        if any(min(r[2], bx1) - max(r[0], bx0) > 0.0 and min(r[3], by1) - max(r[1], by0) > 0.0 for r in rs)
    }
    if not ov_units or len(ov_units) == len(unit_rects):
        return (sx_def, sy_def), False

    # Iteratively pull in any unit that collides if ov_units is shifted right clear of BOM
    group = set(ov_units)
    target_dx = 0.0
    for _ in range(len(unit_rects)):
        grp_rects = [r for uk in group for r in unit_rects[uk]]
        gx0 = min(r[0] for r in grp_rects)
        gx1 = max(r[2] for r in grp_rects)
        target_dx = (bom_rect[2] + 4.0) - gx0
        if target_dx <= 0.0:
            break
        if gx1 + target_dx > canvas_w - 1.5:
            return (sx_def, sy_def), False
        # Check calibration bar height when shifted right
        cal_min_dy = 0.0
        if config.show_calibration and gx0 + target_dx < 126.0:
            gy0 = min(r[1] for r in grp_rects)
            if gy0 < 8.5:
                cal_min_dy = 8.5 - gy0
        shifted_grp = [(r[0] + target_dx, r[1] + cal_min_dy, r[2] + target_dx, r[3] + cal_min_dy) for r in grp_rects]
        # Ensure shifted group stays inside printable sheet
        if max(r[3] for r in shifted_grp) > usable_h - 1.5:
            return (sx_def, sy_def), False
        newly_hit = set()
        for other_uk, other_rs in unit_rects.items():
            if other_uk in group:
                continue
            for sr in shifted_grp:
                for orr in other_rs:
                    if min(sr[2], orr[2]) - max(sr[0], orr[0]) > -2.0 and min(sr[3], orr[3]) - max(sr[1], orr[1]) > -2.0:
                        newly_hit.add(other_uk)
        if not newly_hit:
            # Also try applying cleanly when called from compute_layout; signal success here
            return (sx_def, sy_def), True
        group |= newly_hit
        if len(group) == len(unit_rects):
            return (sx_def, sy_def), False

    return (sx_def, sy_def), False


def _apply_unit_bom_nudge(
    placed: List[PlacedView],
    canvas_w: float,
    usable_h: float,
    config: BlueprintConfig,
    bom_rect: Optional[Tuple[float, float, float, float]],
) -> bool:
    """In-place unit-level nudge right of BOM for already-shifted placed views. Returns True if clean."""
    if bom_rect is None:
        return True
    bx0, by0, bx1, by1 = bom_rect[0] - 1.5, bom_rect[1] - 1.5, bom_rect[2] + 3.5, bom_rect[3] + 3.5
    unit_views: Dict[str, List[PlacedView]] = {}
    unit_rects: Dict[str, List[Tuple[float, float, float, float]]] = {}
    for pv in placed:
        uk = _unit_key_for_view(pv.view.name)
        unit_views.setdefault(uk, []).append(pv)
        unit_rects.setdefault(uk, []).append(view_clearance_rect(pv, config, None))

    ov_units = {
        uk
        for uk, rs in unit_rects.items()
        if any(min(r[2], bx1) - max(r[0], bx0) > 0.0 and min(r[3], by1) - max(r[1], by0) > 0.0 for r in rs)
    }
    if not ov_units:
        return True
    if len(ov_units) == len(unit_views):
        return False

    group = set(ov_units)
    for _ in range(len(unit_views)):
        grp_rects = [r for uk in group for r in unit_rects[uk]]
        gx0 = min(r[0] for r in grp_rects)
        gx1 = max(r[2] for r in grp_rects)
        target_dx = (bom_rect[2] + 4.0) - gx0
        if target_dx <= 0.0:
            return False
        if gx1 + target_dx > canvas_w - 1.5:
            return False
        cal_dy = 0.0
        if config.show_calibration and gx0 + target_dx < 126.0:
            gy0 = min(r[1] for r in grp_rects)
            if gy0 < 8.5:
                cal_dy = 8.5 - gy0
        shifted_grp = [(r[0] + target_dx, r[1] + cal_dy, r[2] + target_dx, r[3] + cal_dy) for r in grp_rects]
        if max(r[3] for r in shifted_grp) > usable_h - 1.5:
            return False
        newly_hit = set()
        for other_uk, other_rs in unit_rects.items():
            if other_uk in group:
                continue
            for sr in shifted_grp:
                for orr in other_rs:
                    if min(sr[2], orr[2]) - max(sr[0], orr[0]) > -2.0 and min(sr[3], orr[3]) - max(sr[1], orr[1]) > -2.0:
                        newly_hit.add(other_uk)
        if not newly_hit:
            for uk in group:
                for pv in unit_views[uk]:
                    pv.x += target_dx
                    pv.y += cal_dy
                    pv.auto_x = pv.x
                    pv.auto_y = pv.y
            return True
        group |= newly_hit
        if len(group) == len(unit_views):
            return False
    return False


def compute_layout(
    views: Dict[str, ProjectedView],
    config: BlueprintConfig,
    model_dims_mm: Tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> BlueprintLayout:
    title_h = 22.0 if config.title_block.style == "iram" else 14.0
    margin = config.margin_mm
    left_margin = 25.0 if getattr(config, "binding_margin", False) else margin
    frame_band = 5.0 if getattr(config, "show_iso_frame", False) else 0.0
    orientations = ["Portrait", "Landscape"] if config.orientation == "Auto" else [config.orientation]
    extra_pads = _exploded_balloon_extra_pads(views, config)
    has_exp = ("exploded" in views)
    fit_zone = "full"

    if config.scale <= 0.0 and views:
        # Exact binary-search Auto-Fit to 1 sheet (accounts for non-scaling gaps, pads, balloons & BOM table!)
        iso_cands: List[object] = (
            _candidate_iso_slots(views, config.standard) if _has_secondary(views) else [None]
        )
        best_ori = orientations[0]
        best_iso = iso_cands[0]
        best_zone = "full"
        best_scale = 0.001
        best_area = 1e18
        for ori in orientations:
            _, _, dw, dh = _sheet_metrics(config.paper_size, ori, margin, title_h, left_margin_mm=left_margin, frame_band_mm=frame_band)
            bom_rect_ori = bom_table_rect_mm(config, dw, has_exploded=has_exp, draw_h=dh)
            zones = ("full", "right", "below") if bom_rect_ori is not None else ("full",)
            for iso_slot in iso_cands:
                for zn in zones:
                    # Quick upper feasibility check at minimal scale
                    pl_min, tw_min, th_min = _place_views_at_scale(
                        views, 0.001, config.standard, config.view_gap_mm, iso_slot=iso_slot, extra_pads=extra_pads
                    )
                    if not _compute_zone_shifts(pl_min, tw_min, th_min, dw - 1.0, dh - 1.0, config, bom_rect_ori, zn)[2]:
                        continue
                    min_span = min(
                        (max(v.width, v.height) for v in views.values() if max(v.width, v.height) > 1e-4),
                        default=10.0,
                    )
                    lo = 0.001
                    hi = min(500.0, max(20.0, (max(dw, dh) / max(0.05, min_span)) * 1.5))
                    for _ in range(32):
                        mid = 0.5 * (lo + hi)
                        pl_mid, tw, th = _place_views_at_scale(
                            views, mid, config.standard, config.view_gap_mm, iso_slot=iso_slot, extra_pads=extra_pads
                        )
                        if _compute_zone_shifts(pl_mid, tw, th, dw - 1.0, dh - 1.0, config, bom_rect_ori, zn)[2]:
                            lo = mid
                        else:
                            hi = mid
                    pl_fit, fit_w, fit_h = _place_views_at_scale(
                        views, lo, config.standard, config.view_gap_mm, iso_slot=iso_slot, extra_pads=extra_pads
                    )
                    if not _compute_zone_shifts(pl_fit, fit_w, fit_h, dw - 1.0, dh - 1.0, config, bom_rect_ori, zn)[2]:
                        continue
                    area = fit_w * fit_h
                    if lo > best_scale + 1e-4 or (abs(lo - best_scale) <= 1e-4 and area < best_area):
                        best_scale = lo
                        best_area = area
                        best_ori = ori
                        best_iso = iso_slot
                        best_zone = zn
        # Round slightly down to 2 decimals (or 3 if < 0.2) and verify non-overflow & BOM clearance
        step_round = 0.01 if best_scale >= 0.2 else 0.001
        eff_scale = max(0.001, math.floor(best_scale / step_round) * step_round)
        _, _, best_dw, best_dh = _sheet_metrics(config.paper_size, best_ori, margin, title_h, left_margin_mm=left_margin, frame_band_mm=frame_band)
        best_bom = bom_table_rect_mm(config, best_dw, has_exploded=has_exp, draw_h=best_dh)
        for _ in range(6):
            pl_chk, tw_chk, th_chk = _place_views_at_scale(
                views, eff_scale, config.standard, config.view_gap_mm, iso_slot=best_iso, extra_pads=extra_pads
            )
            if _compute_zone_shifts(pl_chk, tw_chk, th_chk, best_dw, best_dh, config, best_bom, best_zone)[2]:
                break
            eff_scale = max(0.001, round(eff_scale - step_round, 3))
        orient_used = best_ori
        chosen_iso = best_iso
        fit_zone = best_zone
        cols, rows = 1, 1
    else:
        eff_scale = max(0.05, config.scale)
        orient_used, chosen_iso, cols, rows = _pick_best_placement(views, eff_scale, config, title_h, orientations)

    pw, ph, single_w, single_h = _sheet_metrics(config.paper_size, orient_used, margin, title_h, left_margin_mm=left_margin, frame_band_mm=frame_band)
    _, _, mosaic_w, mosaic_h = _sheet_metrics(config.paper_size, orient_used, margin, 0.0, left_margin_mm=left_margin, frame_band_mm=frame_band)
    placed, total_w, total_h = _place_views_at_scale(
        views, eff_scale, config.standard, config.view_gap_mm, iso_slot=chosen_iso, extra_pads=extra_pads
    )

    is_mosaic = (cols > 1 or rows > 1)
    draw_w = mosaic_w if is_mosaic else single_w
    draw_h = mosaic_h if is_mosaic else single_h
    bom_rect = bom_table_rect_mm(config, draw_w, has_exploded=has_exp, draw_h=draw_h)

    # Check if fixed scale + BOM needs a multi-sheet expansion when 1 sheet cannot clear BOM
    if not is_mosaic and config.scale > 0.0 and bom_rect is not None:
        _, ok_fit_bom = _nudge_fixed_layout_around_bom(
            placed, total_w, total_h, draw_w, draw_h, config, bom_rect, allow_unit=True
        )
        if not ok_fit_bom and config.auto_tile:
            c_b, r_b = _compute_tile_grid(total_w, total_h + (bom_rect[3] + 4.0), single_w, single_h, mosaic_w, mosaic_h, config.overlap_mm, title_h)
            c_r, r_r = _compute_tile_grid(total_w + (bom_rect[2] + 4.0), total_h, single_w, single_h, mosaic_w, mosaic_h, config.overlap_mm, title_h)
            cols, rows = min((c_b, r_b), (c_r, r_r), key=lambda cr: (cr[0] * cr[1], cr[0], cr[1]))
            is_mosaic = (cols > 1 or rows > 1)
            draw_w = mosaic_w if is_mosaic else single_w
            draw_h = mosaic_h if is_mosaic else single_h
            bom_rect = bom_table_rect_mm(config, draw_w, has_exploded=has_exp, draw_h=draw_h)

    step_x = draw_w - config.overlap_mm
    step_y = draw_h - config.overlap_mm
    canvas_w = draw_w if cols == 1 else (cols - 1) * step_x + draw_w
    canvas_h = draw_h if rows == 1 else (rows - 1) * step_y + draw_h

    # Always optically center the full drawing inside the assembled poster/sheet (keeping clear of BOM when active)
    usable_h = (canvas_h - title_h) if is_mosaic else canvas_h
    if config.scale <= 0.0 and not is_mosaic:
        shift_x, shift_y, ok_z = _compute_zone_shifts(
            placed, total_w, total_h, canvas_w, usable_h, config, bom_rect, fit_zone
        )
        if not ok_z:
            shift_x = max(0.0, (canvas_w - total_w) * 0.5)
            shift_y = max(0.0, (usable_h - total_h) * 0.5)
    elif bom_rect is not None:
        (shift_x, shift_y), ok_global = _nudge_fixed_layout_around_bom(
            placed, total_w, total_h, canvas_w, usable_h, config, bom_rect, allow_unit=False
        )
    else:
        shift_x = max(0.0, (canvas_w - total_w) * 0.5)
        shift_y = max(0.0, (usable_h - total_h) * 0.5)

    for pv in placed:
        pv.x += shift_x
        pv.y += shift_y
        pv.auto_x = pv.x
        pv.auto_y = pv.y

    if config.scale > 0.0 and bom_rect is not None and _layout_overlaps_bom(placed, config, bom_rect, 0.0, 0.0):
        if not _apply_unit_bom_nudge(placed, canvas_w, usable_h, config, bom_rect):
            # Mosaic fallback: push whole drawing past BOM if single-sheet unit nudge couldn't clear
            clear_rects = [view_clearance_rect(pv, config, None) for pv in placed]
            min_cx = min(r[0] for r in clear_rects)
            min_cy = min(r[1] for r in clear_rects)
            dy_need = (bom_rect[3] + 4.0) - min_cy
            dx_need = (bom_rect[2] + 4.0) - min_cx
            max_cy = max(r[3] for r in clear_rects)
            max_cx = max(r[2] for r in clear_rects)
            if max_cy + dy_need <= usable_h - 1.0:
                for pv in placed:
                    pv.y += dy_need
                    pv.auto_y = pv.y
            elif max_cx + dx_need <= canvas_w - 1.0:
                for pv in placed:
                    pv.x += dx_need
                    pv.auto_x = pv.x

    tiles: List[SheetTile] = []
    idx = 1
    for r in range(rows):
        row_letter = chr(ord("A") + r) if r < 26 else f"R{r+1}"
        for c in range(cols):
            tiles.append(
                SheetTile(
                    col=c,
                    row=r,
                    code=f"{row_letter}{c + 1}",
                    index=idx,
                    origin_x=c * step_x,
                    origin_y=r * step_y,
                    has_left=(c > 0),
                    has_right=(c < cols - 1),
                    has_top=(r > 0),
                    has_bottom=(r < rows - 1),
                )
            )
            idx += 1

    layout_obj = BlueprintLayout(
        placed_views=placed,
        tiles=tiles,
        effective_scale=eff_scale,
        paper_w=pw,
        paper_h=ph,
        orientation_used=orient_used,
        cols=cols,
        rows=rows,
        draw_x=left_margin + frame_band,
        draw_y=margin + frame_band,
        draw_w=draw_w,
        draw_h=draw_h,
        title_h=title_h,
        canvas_w=canvas_w,
        canvas_h=canvas_h,
        model_dims_mm=model_dims_mm,
    )

    if config.view_offsets:
        ok_all, _ = validate_combined_offsets(layout_obj, config, config.view_offsets, config.custom_dims)
        if ok_all:
            for ok_key, off in config.view_offsets.items():
                if not off or len(off) < 2:
                    continue
                dx, dy = float(off[0]), float(off[1])
                targets = (
                    [pv for pv in layout_obj.placed_views if pv.view.name in ORTHO_VIEWS]
                    if ok_key == "__ortho__"
                    else [pv for pv in layout_obj.placed_views if pv.view.name == ok_key]
                )
                for pv in targets:
                    pv.x += dx
                    pv.y += dy
        else:
            ordered_keys = ["__ortho__"] + [k for k in config.view_offsets if k != "__ortho__"]
            for ok_key in ordered_keys:
                off = config.view_offsets.get(ok_key)
                if not off or len(off) < 2:
                    continue
                dx, dy = float(off[0]), float(off[1])
                if abs(dx) < 1e-4 and abs(dy) < 1e-4:
                    continue
                valid, _reason = validate_view_placement(
                    layout_obj, config, ok_key, dx, dy, config.custom_dims
                )
                if valid:
                    targets = (
                        [pv for pv in layout_obj.placed_views if pv.view.name in ORTHO_VIEWS]
                        if ok_key == "__ortho__"
                        else [pv for pv in layout_obj.placed_views if pv.view.name == ok_key]
                    )
                    for pv in targets:
                        pv.x += dx
                        pv.y += dy
                else:
                    layout_obj.invalidated_offsets.append(ok_key)

        # Auto-prune completely empty trailing mosaic rows/columns after manual view compaction
        if layout_obj.is_mosaic and layout_obj.placed_views:
            rects = [view_clearance_rect(pv, config, config.custom_dims) for pv in layout_obj.placed_views]
            used_x = max(r[2] for r in rects)
            used_y = max(r[3] for r in rects)
            if bom_rect is not None:
                used_x = max(used_x, bom_rect[2])
                used_y = max(used_y, bom_rect[3])

            new_cols = cols
            while new_cols > 1:
                cand_w = draw_w if (new_cols - 1) == 1 else (new_cols - 2) * step_x + draw_w
                if used_x + 2.0 <= cand_w:
                    new_cols -= 1
                else:
                    break

            new_rows = rows
            while new_rows > 1:
                cand_h = draw_h if (new_rows - 1) == 1 else (new_rows - 2) * step_y + draw_h
                if used_y + 2.0 <= cand_h:
                    new_rows -= 1
                else:
                    break

            if new_cols < cols or new_rows < rows:
                cand_is_mosaic = (new_cols > 1 or new_rows > 1)
                cand_dw = mosaic_w if cand_is_mosaic else single_w
                cand_dh = mosaic_h if cand_is_mosaic else single_h
                cand_cw = cand_dw if new_cols == 1 else (new_cols - 1) * (cand_dw - config.overlap_mm) + cand_dw
                cand_ch = cand_dh if new_rows == 1 else (new_rows - 1) * (cand_dh - config.overlap_mm) + cand_dh

                can_shrink = True
                if not cand_is_mosaic:
                    if used_x + 1.0 > cand_cw or used_y + 1.0 > cand_ch:
                        can_shrink = False
                else:
                    # Ensure bottom-right mosaic title block stays clear of all views
                    tb_w_chk = min(185.0, cand_dw - (config.overlap_mm * 0.5 + 3.0 if new_cols > 1 else 0.0))
                    tb_x0 = cand_cw - tb_w_chk - 2.0
                    tb_y0 = cand_ch - title_h - 2.0
                    for r0, r1, r2, r3 in rects:
                        if r2 > tb_x0 and r3 > tb_y0:
                            can_shrink = False
                            break

                if can_shrink:
                    sx_n = cand_dw - config.overlap_mm
                    sy_n = cand_dh - config.overlap_mm
                    new_tiles: List[SheetTile] = []
                    t_idx = 1
                    for rr in range(new_rows):
                        rl = chr(ord("A") + rr) if rr < 26 else f"R{rr+1}"
                        for cc in range(new_cols):
                            new_tiles.append(
                                SheetTile(
                                    col=cc,
                                    row=rr,
                                    code=f"{rl}{cc + 1}",
                                    index=t_idx,
                                    origin_x=cc * sx_n,
                                    origin_y=rr * sy_n,
                                    has_left=(cc > 0),
                                    has_right=(cc < new_cols - 1),
                                    has_top=(rr > 0),
                                    has_bottom=(rr < new_rows - 1),
                                )
                            )
                            t_idx += 1
                    layout_obj.cols = new_cols
                    layout_obj.rows = new_rows
                    layout_obj.draw_w = cand_dw
                    layout_obj.draw_h = cand_dh
                    layout_obj.canvas_w = cand_cw
                    layout_obj.canvas_h = cand_ch
                    layout_obj.tiles = new_tiles

    return layout_obj


def build_sheet_configs(
    cfg: BlueprintConfig,
    main_tiles: int = 1,
    model_name: str = "",
) -> Tuple[BlueprintConfig, BlueprintConfig]:
    """Build independent (Sheet 1 main blueprint, Sheet 2 assembly/BOM) BlueprintConfig instances."""
    total_sheets = max(1, int(main_tiles)) + 1

    tb_main = replace(cfg.title_block)
    sn_main = tb_main.sheet_no.strip()
    if not sn_main or sn_main.upper() in ("LÁMINA Nº 1", "LAMINA N° 1", "HOJA 1/1"):
        tb_main.sheet_no = f"LÁMINA 1/{total_sheets}" if tb_main.style == "iram" else f"HOJA 1/{total_sheets}"

    cfg_main = replace(
        cfg,
        exploded_enabled=False,
        show_bom=False,
        show_balloons=False,
        balloon_offsets={},
        custom_dims=[cd for cd in cfg.custom_dims if getattr(cd, "view_name", "") != "exploded"],
        view_offsets={k: v for k, v in cfg.view_offsets.items() if k != "exploded"},
        title_block=tb_main,
    )

    tb_asm = replace(cfg.title_block)
    base_title = tb_asm.title.strip() or (os.path.splitext(model_name)[0] if model_name else "")
    if base_title and "ENSAMBLE" not in base_title.upper():
        tb_asm.title = f"{base_title} — ENSAMBLE"
    tb_asm.sheet_no = f"LÁMINA {total_sheets}/{total_sheets}" if tb_asm.style == "iram" else f"HOJA {total_sheets}/{total_sheets}"

    cfg_asm = replace(
        cfg,
        scale=0.0,
        exploded_enabled=True,
        show_balloons=cfg.show_balloons,
        balloon_offsets=dict(getattr(cfg, "balloon_offsets", {}) or {}),
        show_bom=cfg.show_bom,
        bom_entries=list(cfg.bom_entries),
        section_enabled=False,
        custom_dims=[cd for cd in cfg.custom_dims if getattr(cd, "view_name", "") == "exploded"],
        view_offsets=({"exploded": cfg.view_offsets["exploded"]} if "exploded" in cfg.view_offsets else {}),
        title_block=tb_asm,
    )
    return cfg_main, cfg_asm


def compute_layouts_with_assembly(
    views: Dict[str, ProjectedView],
    config: BlueprintConfig,
    model_dims_mm: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    model_name: str = "",
) -> Tuple[BlueprintLayout, BlueprintConfig, Optional[BlueprintLayout], Optional[BlueprintConfig]]:
    """
    Compute either a single combined layout or two independent layouts:
    Sheet 1 (orthographic/section/3D plan) and Sheet 2 (exploded view + balloons + BOM).
    """
    if getattr(config, "exploded_separate_sheet", False) and "exploded" in views and any(k != "exploded" for k in views):
        main_views = {k: v for k, v in views.items() if k != "exploded"}
        asm_views = {"exploded": views["exploded"]}
        cfg_main, cfg_asm = build_sheet_configs(config, main_tiles=1, model_name=model_name)
        main_layout = compute_layout(main_views, cfg_main, model_dims_mm)
        if len(main_layout.tiles) != 1:
            cfg_main, cfg_asm = build_sheet_configs(config, main_tiles=len(main_layout.tiles), model_name=model_name)
        asm_layout = compute_layout(asm_views, cfg_asm, model_dims_mm)
        return main_layout, cfg_main, asm_layout, cfg_asm
    main_layout = compute_layout(views, config, model_dims_mm)
    return main_layout, config, None, None


def view_clearance_rect(
    pv: PlacedView,
    cfg: BlueprintConfig,
    custom_dims: Optional[List[CustomDimension]] = None,
) -> Tuple[float, float, float, float]:
    """Return full footprint (x0, y0, x1, y1) in canvas mm including label, auto-dims, and anchored custom dims."""
    top_pad = 6.8 if cfg.show_labels else 1.5
    has_auto_dims = bool(cfg.show_dimensions and pv.view.name not in ("iso", "cavalier", "exploded"))
    left_pad = 8.5 if has_auto_dims else 1.5
    bot_pad = 8.5 if has_auto_dims else 1.5
    right_pad = 2.0

    if pv.view.name == "exploded" and getattr(cfg, "show_balloons", True) and getattr(pv.view, "part_anchors", None):
        n_items = len({getattr(a, "item_no", idx) for idx, a in enumerate(pv.view.part_anchors)})
        b_side = 13.5 if n_items <= 10 else 15.5
        b_top = 16.5 if n_items <= 10 else 18.5
        left_pad = max(left_pad, b_side)
        right_pad = max(right_pad, b_side)
        top_pad = max(top_pad, b_top)
        bot_pad = max(bot_pad, b_side)

    # Account for Corte A-A cutting line extension & "A" markers
    if cfg.section_enabled and pv.view.name in ("front", "top", "right", "left"):
        left_pad = max(left_pad, 6.5)
        right_pad = max(right_pad, 6.5)

    x0 = pv.x - left_pad
    y0 = pv.y - top_pad
    x1 = pv.x + pv.w + right_pad
    y1 = pv.y + pv.h + bot_pad

    if custom_dims:
        vname = pv.view.name
        for cd in custom_dims:
            if not getattr(cd, "visible", True) or getattr(cd, "view_name", "") != vname:
                continue
            if getattr(cd, "kind", "linear") == "detail":
                # Detail callout & magnified circle are positioned freely by the user; never distort ortho block bounds
                continue
            x0 = min(x0, cd.x1 - 4.0, cd.x2 - 4.0)
            x1 = max(x1, cd.x1 + 4.0, cd.x2 + 4.0)
            y0 = min(y0, cd.y1 - 4.0, cd.y2 - 4.0)
            y1 = max(y1, cd.y1 + 4.0, cd.y2 + 4.0)
            if getattr(cd, "kind", "linear") == "angle":
                x0 = min(x0, cd.x3 - 4.0)
                x1 = max(x1, cd.x3 + 4.0)
                y0 = min(y0, cd.y3 - 4.0)
                y1 = max(y1, cd.y3 + 4.0)
            off = float(getattr(cd, "offset_mm", 0.0) or 0.0)
            if getattr(cd, "kind", "linear") == "linear" and abs(off) > 0.1:
                dx = cd.x2 - cd.x1
                dy = cd.y2 - cd.y1
                ln = math.hypot(dx, dy)
                if ln > 1e-6:
                    nx, ny = -dy / ln, dx / ln
                    x0 = min(x0, cd.x1 + nx * off - 4.0, cd.x2 + nx * off - 4.0)
                    x1 = max(x1, cd.x1 + nx * off + 4.0, cd.x2 + nx * off + 4.0)
                    y0 = min(y0, cd.y1 + ny * off - 4.0, cd.y2 + ny * off - 4.0)
                    y1 = max(y1, cd.y1 + ny * off + 4.0, cd.y2 + ny * off + 4.0)

    return x0, y0, x1, y1


def validate_view_placement(
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    target_key: str,
    delta_dx: float,
    delta_dy: float,
    custom_dims: Optional[List[CustomDimension]] = None,
) -> Tuple[bool, str]:
    """
    Sims-style real-time collision & margin validator.
    Checks sheet bounds (without creating extra sheets), IRAM title block, 50mm bar, and other views + dims.
    """
    if not layout or not layout.placed_views:
        return False, "Sin vistas activas"

    moved_set = (
        {pv.view.name for pv in layout.placed_views if pv.view.name in ORTHO_VIEWS}
        if target_key == "__ortho__"
        else {target_key}
    )
    moved_views = [pv for pv in layout.placed_views if pv.view.name in moved_set]
    other_views = [pv for pv in layout.placed_views if pv.view.name not in moved_set]
    if not moved_views:
        return False, "Vista no disponible"

    moved_rects = []
    for pv in moved_views:
        x0, y0, x1, y1 = view_clearance_rect(pv, cfg, custom_dims)
        moved_rects.append((x0 + delta_dx, y0 + delta_dy, x1 + delta_dx, y1 + delta_dy))

    # 1) Keep strictly inside assembled drawing area (no extra sheets allowed!)
    for (x0, y0, x1, y1) in moved_rects:
        if y1 > layout.canvas_h - 1.0:
            return False, "Invade el rótulo técnico (IRAM 4508)" if not layout.is_mosaic else "Fuera del margen inferior"
        if x0 < 1.0 or y0 < 1.0 or x1 > layout.canvas_w - 1.0:
            return False, "Fuera de los márgenes de la hoja"
        if layout.is_mosaic:
            tb_w = min(185.0, layout.draw_w)
            tb_x0 = layout.canvas_w - tb_w - 1.0
            tb_y0 = layout.canvas_h - layout.title_h - 1.0
            if x1 > tb_x0 and y1 > tb_y0:
                return False, "Invade el rótulo técnico (IRAM 4508)"

    # 2) Calibration bar & BOM table guard (top-left of sheet A1)
    if cfg.show_calibration:
        cx0, cy0, cx1, cy1 = 2.5, 2.0, 125.0, 7.6
        for (x0, y0, x1, y1) in moved_rects:
            if min(x1, cx1) - max(x0, cx0) > 0.0 and min(y1, cy1) - max(y0, cy0) > 0.0:
                return False, "Pisa la barra de calibración (50 mm)"

    has_exp = any(pv.view.name == "exploded" for pv in layout.placed_views)
    bom_r = bom_table_rect_mm(cfg, layout.draw_w, has_exploded=has_exp, draw_h=layout.draw_h)
    if bom_r is not None:
        bx0, by0, bx1, by1 = bom_r[0] - 1.5, bom_r[1] - 1.5, bom_r[2] + 3.0, bom_r[3] + 3.0
        for (x0, y0, x1, y1) in moved_rects:
            if min(x1, bx1) - max(x0, bx0) > 0.0 and min(y1, by1) - max(y0, by0) > 0.0:
                return False, "Se superpone con la tabla BOM"

    # 3) Collisions against stationary views (including their labels and custom dims)
    gap_guard = 2.0
    for opv in other_views:
        ox0, oy0, ox1, oy1 = view_clearance_rect(opv, cfg, custom_dims)
        for (mx0, my0, mx1, my1) in moved_rects:
            ov_x = min(mx1, ox1) - max(mx0, ox0)
            ov_y = min(my1, oy1) - max(my0, oy0)
            if ov_x > -gap_guard and ov_y > -gap_guard:
                return False, f"Se superpone con {opv.view.label}"

    return True, "Posición válida"


def _unit_key_for_view(view_name: str) -> str:
    return "__ortho__" if view_name in ORTHO_VIEWS else view_name


def _union_rect(rects: List[Tuple[float, float, float, float]]) -> Tuple[float, float, float, float]:
    return (
        min(r[0] for r in rects),
        min(r[1] for r in rects),
        max(r[2] for r in rects),
        max(r[3] for r in rects),
    )


def _check_single_rect_bounds(
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
) -> Tuple[bool, str]:
    if y1 > layout.canvas_h - 1.0:
        return False, "Invade el rótulo técnico (IRAM 4508)" if not layout.is_mosaic else "Fuera del margen inferior"
    if x0 < 1.0 or y0 < 1.0 or x1 > layout.canvas_w - 1.0:
        return False, "Fuera de los márgenes de la hoja"
    if layout.is_mosaic:
        tb_w = min(185.0, layout.draw_w)
        tb_x0 = layout.canvas_w - tb_w - 1.0
        tb_y0 = layout.canvas_h - layout.title_h - 1.0
        if x1 > tb_x0 and y1 > tb_y0:
            return False, "Invade el rótulo técnico (IRAM 4508)"
    if cfg.show_calibration:
        cx0, cy0, cx1, cy1 = 2.5, 2.0, 125.0, 7.6
        if min(x1, cx1) - max(x0, cx0) > 0.0 and min(y1, cy1) - max(y0, cy0) > 0.0:
            return False, "Pisa la barra de calibración (50 mm)"
    has_exp = any(pv.view.name == "exploded" for pv in layout.placed_views)
    bom_r = bom_table_rect_mm(cfg, layout.draw_w, has_exploded=has_exp, draw_h=layout.draw_h)
    if bom_r is not None:
        bx0, by0, bx1, by1 = bom_r[0] - 1.5, bom_r[1] - 1.5, bom_r[2] + 3.0, bom_r[3] + 3.0
        if min(x1, bx1) - max(x0, bx0) > 0.0 and min(y1, by1) - max(y0, by0) > 0.0:
            return False, "Se superpone con la tabla BOM"
    return True, "Posición válida"


def validate_combined_offsets(
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    delta_map: Dict[str, Tuple[float, float]],
    custom_dims: Optional[List[CustomDimension]] = None,
) -> Tuple[bool, str]:
    """Validate simultaneous relative deltas across multiple units ('__ortho__' and secondary views)."""
    if not layout or not layout.placed_views:
        return False, "Sin vistas activas"

    unit_entries: Dict[str, List[Tuple[PlacedView, Tuple[float, float, float, float]]]] = {}
    for pv in layout.placed_views:
        uk = _unit_key_for_view(pv.view.name)
        dx, dy = delta_map.get(uk, (0.0, 0.0))
        rx0, ry0, rx1, ry1 = view_clearance_rect(pv, cfg, custom_dims)
        shifted = (rx0 + dx, ry0 + dy, rx1 + dx, ry1 + dy)
        ok_b, reason_b = _check_single_rect_bounds(layout, cfg, *shifted)
        if not ok_b:
            return False, reason_b
        unit_entries.setdefault(uk, []).append((pv, shifted))

    gap_guard = 1.6
    keys = list(unit_entries.keys())
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            for _pv_a, ra in unit_entries[keys[i]]:
                for pv_b, rb in unit_entries[keys[j]]:
                    ov_x = min(ra[2], rb[2]) - max(ra[0], rb[0])
                    ov_y = min(ra[3], rb[3]) - max(ra[1], rb[1])
                    if ov_x > -gap_guard and ov_y > -gap_guard:
                        return False, f"Se superpone con {pv_b.view.label}"
    return True, "Posición válida"


def _clamp_box_delta(
    box: Tuple[float, float, float, float],
    dx: float,
    dy: float,
    canvas_w: float,
    canvas_h: float,
    cfg: BlueprintConfig,
    margin: float = 1.4,
) -> Tuple[float, float]:
    """Softly clamp (dx, dy) so box stays inside printable sheet bounds and below 50mm bar if touching top."""
    x0, y0, x1, y1 = box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy
    if x0 < margin:
        dx += (margin - x0)
    elif x1 > canvas_w - margin:
        dx -= (x1 - (canvas_w - margin))
    min_y = 8.0 if (cfg.show_calibration and (box[0] + dx) < 125.5) else margin
    if y0 < min_y:
        dy += (min_y - y0)
    elif y1 > canvas_h - margin:
        dy -= (y1 - (canvas_h - margin))
    return round(dx, 2), round(dy, 2)


def solve_view_move(
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    moved_keys: List[str] | Tuple[str, ...] | set,
    raw_dx: float,
    raw_dy: float,
    custom_dims: Optional[List[CustomDimension]] = None,
) -> Tuple[bool, str, Dict[str, Tuple[float, float]]]:
    """
    Sims-style Smart Auto-Reflow solver.
    Supports moving a single unit, multi-selected units together, soft magnetic margin clamping,
    and automatic push/swap of colliding views when free room exists on the sheet.
    Returns (ok, status_reason, relative_delta_map).
    """
    if not layout or not layout.placed_views or not moved_keys:
        return False, "Sin vistas seleccionadas", {}

    moved_set = {k for k in moved_keys}
    base_unit_rects: Dict[str, List[Tuple[float, float, float, float]]] = {}
    for pv in layout.placed_views:
        uk = _unit_key_for_view(pv.view.name)
        base_unit_rects.setdefault(uk, []).append(view_clearance_rect(pv, cfg, custom_dims))

    active_moved = [k for k in moved_set if k in base_unit_rects]
    if not active_moved:
        return False, "Vista no disponible", {}

    moved_union = _union_rect([r for k in active_moved for r in base_unit_rects[k]])
    # Soft magnetic clamp within 34 mm of paper border; farther away intentionally turns Red
    x0_r, y0_r, x1_r, y1_r = (
        moved_union[0] + raw_dx,
        moved_union[1] + raw_dy,
        moved_union[2] + raw_dx,
        moved_union[3] + raw_dy,
    )
    over_out = max(
        1.0 - x0_r,
        x1_r - (layout.canvas_w - 1.0),
        1.0 - y0_r,
        y1_r - (layout.canvas_h - 1.0),
    )
    if over_out > 34.0:
        reason = "Invade el rótulo técnico (IRAM 4508)" if (y1_r > layout.canvas_h - 1.0 and not layout.is_mosaic) else "Fuera de los márgenes de la hoja"
        return False, reason, {}

    mdx, mdy = _clamp_box_delta(moved_union, raw_dx, raw_dy, layout.canvas_w, layout.canvas_h, cfg)
    base_map: Dict[str, Tuple[float, float]] = {k: (mdx, mdy) for k in active_moved}
    ok_direct, reason_direct = validate_combined_offsets(layout, cfg, base_map, custom_dims)
    if ok_direct:
        return True, "Posición válida", base_map

    # Also verify moved_union itself fits on canvas at (mdx, mdy)
    moved_shifted = (
        moved_union[0] + mdx,
        moved_union[1] + mdy,
        moved_union[2] + mdx,
        moved_union[3] + mdy,
    )
    ok_b, reason_b = _check_single_rect_bounds(layout, cfg, *moved_shifted)
    if not ok_b:
        return False, reason_b, {}

    other_keys = [k for k in base_unit_rects if k not in moved_set]
    if not other_keys:
        return False, reason_direct, {}

    best_sol: Optional[Dict[str, Tuple[float, float]]] = None
    best_cost = 1e18

    def _consider(cand_map: Dict[str, Tuple[float, float]]) -> None:
        nonlocal best_sol, best_cost
        ok_c, _ = validate_combined_offsets(layout, cfg, cand_map, custom_dims)
        if not ok_c:
            return
        cost = sum(
            math.hypot(dx, dy)
            for k, (dx, dy) in cand_map.items()
            if k not in moved_set
        )
        if cost < best_cost:
            best_cost = cost
            best_sol = dict(cand_map)

    gap_p = 2.4
    cw, ch = layout.canvas_w, layout.canvas_h

    # Strategy 1: Push ALL non-dragged views together as a coherent block (clean top<->bottom or left<->right swap!)
    other_union = _union_rect([r for k in other_keys for r in base_unit_rects[k]])
    ou_cands = [
        (moved_shifted[0] - gap_p - other_union[2], 0.0),
        (moved_shifted[2] + gap_p - other_union[0], 0.0),
        (0.0, moved_shifted[1] - gap_p - other_union[3]),
        (0.0, moved_shifted[3] + gap_p - other_union[1]),
        # Top/bottom swap preserving center or aligning flush to opposite edge
        (0.0, 8.2 - other_union[1]),
        (0.0, (ch - 1.5) - other_union[3]),
        (1.5 - other_union[0], 0.0),
        ((cw - 1.5) - other_union[2], 0.0),
    ]
    for odx, ody in ou_cands:
        cdx, cdy = _clamp_box_delta(other_union, odx, ody, cw, ch, cfg)
        cmap = dict(base_map)
        for ok_k in other_keys:
            cmap[ok_k] = (cdx, cdy)
        _consider(cmap)

    # Strategy 2: Per-unit cascade reflow + opposite-pocket swap (2 passes, trying secondary-first AND ortho-first)
    sec_first = [k for k in other_keys if k != "__ortho__"] + ([ "__ortho__" ] if "__ortho__" in other_keys else [])
    ort_first = ([ "__ortho__" ] if "__ortho__" in other_keys else []) + [k for k in other_keys if k != "__ortho__"]

    def _unit_candidates_against(
        uk: str,
        obstacles: List[Tuple[float, float, float, float]],
    ) -> List[Tuple[float, float]]:
        ub = _union_rect(base_unit_rects[uk])
        cands: List[Tuple[float, float]] = [(0.0, 0.0)]
        obs_u = _union_rect(obstacles) if obstacles else ub
        sub_rects = list(base_unit_rects[uk])
        # Push each colliding sub-rect (crucial for L-shaped __ortho__!) away from each obstacle
        for r in sub_rects:
            for ob in obstacles:
                for raw_x, raw_y in (
                    (ob[0] - gap_p - r[2], 0.0),
                    (ob[2] + gap_p - r[0], 0.0),
                    (0.0, ob[1] - gap_p - r[3]),
                    (0.0, ob[3] + gap_p - r[1]),
                    (ob[0] - gap_p - r[2], ob[1] - gap_p - r[3]),
                    (ob[2] + gap_p - r[0], ob[1] - gap_p - r[3]),
                    (ob[0] - gap_p - r[2], ob[3] + gap_p - r[1]),
                    (ob[2] + gap_p - r[0], ob[3] + gap_p - r[1]),
                ):
                    cx, cy = _clamp_box_delta(ub, raw_x, raw_y, cw, ch, cfg)
                    cands.append((cx, cy))
        # Union-level & sheet-edge pockets
        for raw_x, raw_y in (
            (obs_u[0] - gap_p - ub[2], 0.0),
            (obs_u[2] + gap_p - ub[0], 0.0),
            (0.0, obs_u[1] - gap_p - ub[3]),
            (0.0, obs_u[3] + gap_p - ub[1]),
            (1.6 - ub[0], 0.0),
            ((cw - 1.6) - ub[2], 0.0),
            (0.0, 8.2 - ub[1]),
            (0.0, (ch - 1.6) - ub[3]),
            (1.6 - ub[0], (ch - 1.6) - ub[3]),
            ((cw - 1.6) - ub[2], (ch - 1.6) - ub[3]),
            (1.6 - ub[0], 8.2 - ub[1]),
            ((cw - 1.6) - ub[2], 12.0 - ub[1]),
        ):
            cx, cy = _clamp_box_delta(ub, raw_x, raw_y, cw, ch, cfg)
            cands.append((cx, cy))
        uniq: List[Tuple[float, float]] = []
        for cx, cy in cands:
            if not any(abs(cx - ux) < 0.4 and abs(cy - uy) < 0.4 for ux, uy in uniq):
                uniq.append((cx, cy))
        uniq.sort(key=lambda t: math.hypot(t[0], t[1]))
        return uniq[:24]

    def _search_reflow(order: List[str], depth: int, cur_map: Dict[str, Tuple[float, float]]) -> None:
        if best_sol is not None and sum(math.hypot(dx, dy) for k, (dx, dy) in cur_map.items() if k not in moved_set) >= best_cost:
            return
        if depth >= len(order):
            _consider(cur_map)
            return
        uk = order[depth]
        # Obstacles are all already-placed units before uk in current tree + base_map
        placed_keys = list(moved_set) + order[:depth]
        obstacles: List[Tuple[float, float, float, float]] = []
        for pk in placed_keys:
            pdx, pdy = cur_map.get(pk, (0.0, 0.0))
            for r in base_unit_rects[pk]:
                obstacles.append((r[0] + pdx, r[1] + pdy, r[2] + pdx, r[3] + pdy))

        for cx, cy in _unit_candidates_against(uk, obstacles):
            ok_u = True
            for r in base_unit_rects[uk]:
                sr = (r[0] + cx, r[1] + cy, r[2] + cx, r[3] + cy)
                ok_b, _ = _check_single_rect_bounds(layout, cfg, *sr)
                if not ok_b:
                    ok_u = False
                    break
                for ob in obstacles:
                    if min(sr[2], ob[2]) - max(sr[0], ob[0]) > -1.6 and min(sr[3], ob[3]) - max(sr[1], ob[1]) > -1.6:
                        ok_u = False
                        break
                if not ok_u:
                    break
            if ok_u:
                nxt = dict(cur_map)
                nxt[uk] = (cx, cy)
                _search_reflow(order, depth + 1, nxt)

    for ord_list in (sec_first, ort_first):
        _search_reflow(ord_list, 0, dict(base_map))

    # Strategy 3: Soft magnetic squeeze (nudge dragged unit slightly toward open margin when pocket is tight)
    if best_sol is None:
        squeeze_offsets = [
            ((cw - 1.5) - moved_shifted[2], 0.0),
            (1.5 - moved_shifted[0], 0.0),
            (0.0, 8.2 - moved_shifted[1]),
            (0.0, (ch - 1.5) - moved_shifted[3]),
            (22.0, 0.0),
            (-22.0, 0.0),
            (0.0, -16.0),
            (0.0, 16.0),
        ]
        for sx, sy in squeeze_offsets:
            if abs(sx) < 0.5 and abs(sy) < 0.5:
                continue
            n_mdx, n_mdy = _clamp_box_delta(moved_union, mdx + sx, mdy + sy, cw, ch, cfg)
            if abs(n_mdx - mdx) < 0.5 and abs(n_mdy - mdy) < 0.5:
                continue
            cand_base = {k: (n_mdx, n_mdy) for k in active_moved}
            if validate_combined_offsets(layout, cfg, cand_base, custom_dims)[0]:
                _consider(cand_base)
                continue
            # Also try pushing other_keys against this nudged moved position
            n_moved_rects = [
                (r[0] + n_mdx, r[1] + n_mdy, r[2] + n_mdx, r[3] + n_mdy)
                for k in active_moved for r in base_unit_rects[k]
            ]
            for uk in sec_first:
                for ux, uy in _unit_candidates_against(uk, n_moved_rects):
                    cmap = dict(cand_base)
                    cmap[uk] = (ux, uy)
                    if len(other_keys) == 1:
                        _consider(cmap)
                    else:
                        # Place remaining secondary units if any
                        ok_partial = True
                        cur_obs = list(n_moved_rects) + [
                            (r[0] + ux, r[1] + uy, r[2] + ux, r[3] + uy)
                            for r in base_unit_rects[uk]
                        ]
                        for rk in [x for x in sec_first if x != uk]:
                            placed_rk = False
                            for rx, ry in _unit_candidates_against(rk, cur_obs):
                                test_m = dict(cmap)
                                test_m[rk] = (rx, ry)
                                if all(
                                    _check_single_rect_bounds(layout, cfg, r[0] + rx, r[1] + ry, r[2] + rx, r[3] + ry)[0]
                                    for r in base_unit_rects[rk]
                                ):
                                    cmap[rk] = (rx, ry)
                                    placed_rk = True
                                    break
                            if not placed_rk:
                                ok_partial = False
                                break
                        if ok_partial:
                            _consider(cmap)
                    if best_sol is not None:
                        break
                if best_sol is not None:
                    break
            if best_sol is not None:
                break

    if best_sol is not None:
        has_push = any(
            k not in moved_set and (abs(dx) > 0.2 or abs(dy) > 0.2)
            for k, (dx, dy) in best_sol.items()
        )
        msg = "Auto-acomodo válido" if has_push else "Posición válida"
        return True, msg, best_sol

    return False, reason_direct, {}

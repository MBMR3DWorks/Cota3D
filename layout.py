"""
layout.py — Technical Orthographic Layout & Seamless Multi-Page Auto-Tiling Engine.

Computes strictly aligned engineering views (ISO First-Angle or ANSI Third-Angle)
in exact physical millimeters, with smart Landscape/Portrait isometric placement,
anti-seam mosaic anchoring, custom IRAM line weights, and editable title block data.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, List, Tuple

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
    kind: str = "linear"     # "linear", "diameter", or "radius"
    radius_mm: float = 0.0   # Circle/arc radius in canvas mm (for "diameter"/"radius")
    unit: str = ""           # "" = inherit global dim_unit, or "mm"/"cm"/"m"/"in"
    view_name: str = ""      # Parent orthographic view name ("front", "top", etc.) so dims reflow with view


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
    show_labels: bool = True
    show_calibration: bool = True
    theme: str = "white"           # "white", "blueprint", "dark"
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
    # Interactive user-stamped measurements
    custom_dims: List[CustomDimension] = field(default_factory=list)
    dim_unit: str = "mm"           # Display unit for all dimensions: "mm", "cm", "m", "in"
    dim_decimals: int = 2          # Precision decimals for displayed dimensions (0..3)


@dataclass
class PlacedView:
    view: ProjectedView
    x: float
    y: float
    w: float
    h: float
    scale: float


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

    @property
    def is_mosaic(self) -> bool:
        return self.cols > 1 or self.rows > 1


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


def _candidate_iso_slots(views: Dict[str, ProjectedView], standard: str) -> List[object]:
    base = _base_grid_slots(standard)
    used = {base[k] for k in views if k in base}
    if standard.upper() == "ANSI":
        cands: List[object] = [(2, 0), "side_right", (2, 2), (0, 0), (0, 2)]
    else:
        cands = [(0, 2), "side_right", (2, 2), (0, 0), (2, 0)]
    return [c for c in cands if c == "side_right" or c not in used] or ["side_right"]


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
) -> Tuple[List[PlacedView], float, float]:
    if not views:
        return [], 0.0, 0.0

    slots = _base_grid_slots(standard)
    iso_side_right = (iso_slot == "side_right" and "iso" in views)
    if "iso" in views and not iso_side_right:
        slots["iso"] = iso_slot if isinstance(iso_slot, tuple) else (0, 2)

    # Place "cavalier" (Caballera IRAM 4540) and "section" (Corte A-A) in unoccupied slots
    if "cavalier" in views:
        used_slots = {slots[k] for k in views if k in slots}
        cav_cands = (
            [(2, 2), (0, 2), (2, 0), (0, 0), (3, 1), (3, 2)]
            if standard.upper() == "ISO"
            else [(0, 2), (2, 2), (0, 0), (2, 0), (3, 1), (3, 0)]
        )
        for cand in cav_cands:
            if cand not in used_slots:
                slots["cavalier"] = cand
                break
        else:
            slots["cavalier"] = (4, 0)

    # Place "section" (Corte A-A) in an unoccupied slot (or next column)
    if "section" in views:
        used_slots = {slots[k] for k in views if k in slots}
        sec_cands = (
            [(0, 2), (2, 2), (2, 0), (0, 0), (3, 1), (3, 2)]
            if standard.upper() == "ISO"
            else [(2, 2), (0, 2), (0, 0), (2, 0), (3, 1), (3, 0)]
        )
        for cand in sec_cands:
            if cand not in used_slots:
                slots["section"] = cand
                break
        else:
            slots["section"] = (4, 1)

    active_items = [(k, v, slots[k]) for k, v in views.items() if k in slots]
    if not active_items and not iso_side_right:
        return [], 0.0, 0.0

    cols = sorted({c for _, _, (c, r) in active_items})
    rows = sorted({r for _, _, (c, r) in active_items})

    col_w: Dict[int, float] = {c: 0.0 for c in cols}
    row_h: Dict[int, float] = {r: 0.0 for r in rows}

    for _, v, (c, r) in active_items:
        col_w[c] = max(col_w[c], v.width * scale)
        row_h[r] = max(row_h[r], v.height * scale)

    col_x: Dict[int, float] = {}
    cur_x = pad_left
    for c in cols:
        col_x[c] = cur_x
        cur_x += col_w[c] + gap_mm
    ortho_right = cur_x - gap_mm if cols else pad_left
    total_w = ortho_right + pad_right

    row_y: Dict[int, float] = {}
    cur_y = pad_top
    for r in rows:
        row_y[r] = cur_y
        cur_y += row_h[r] + gap_mm
    ortho_bottom = cur_y - gap_mm if rows else pad_top
    total_h = ortho_bottom + pad_bottom

    placed: List[PlacedView] = []
    for k, v, (c, r) in active_items:
        vw = v.width * scale
        vh = v.height * scale
        if k in ("iso", "cavalier", "section"):
            px = col_x[c] + (col_w[c] - vw) * 0.5
            py = row_y[r] + (row_h[r] - vh) * 0.5
        else:
            px = col_x[c]
            py = row_y[r] + (row_h[r] - vh)
        placed.append(PlacedView(view=v, x=px, y=py, w=vw, h=vh, scale=scale))

    if iso_side_right:
        v_iso = views["iso"]
        vw = v_iso.width * scale
        vh = v_iso.height * scale
        px = (ortho_right + gap_mm) if cols else pad_left
        ortho_h = max(0.0, ortho_bottom - pad_top)
        py = pad_top + max(0.0, (ortho_h - vh) * 0.5)
        placed.append(PlacedView(view=v_iso, x=px, y=py, w=vw, h=vh, scale=scale))
        total_w = px + vw + pad_right
        total_h = max(total_h, py + vh + pad_bottom)

    return placed, total_w, total_h


def _sheet_metrics(
    paper_size: str,
    orientation: str,
    margin_mm: float,
    reserve_title_h: float,
) -> Tuple[float, float, float, float]:
    pw, ph = PAPER_SIZES_MM.get(paper_size, (210.0, 297.0))
    if orientation == "Landscape":
        pw, ph = max(pw, ph), min(pw, ph)
    else:
        pw, ph = min(pw, ph), max(pw, ph)
    draw_w = pw - 2.0 * margin_mm
    draw_h = ph - 2.0 * margin_mm - reserve_title_h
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
    iso_cands: List[Tuple[int, int] | None] = (
        _candidate_iso_slots(views, config.standard) if "iso" in views else [None]
    )

    best_choice = (orientations[0], iso_cands[0], 1, 1)
    best_score = (999999, 999999.0, 999999.0)

    for ori in orientations:
        _, _, sw, sh = _sheet_metrics(config.paper_size, ori, config.margin_mm, title_h)
        _, _, mw, mh = _sheet_metrics(config.paper_size, ori, config.margin_mm, 0.0)
        for slot_idx, iso_slot in enumerate(iso_cands):
            _, tw, th = _place_views_at_scale(views, scale, config.standard, config.view_gap_mm, iso_slot=iso_slot)
            if config.auto_tile and config.scale > 0.0:
                c, r = _compute_tile_grid(tw, th, sw, sh, mw, mh, config.overlap_mm, title_h)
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


def compute_layout(
    views: Dict[str, ProjectedView],
    config: BlueprintConfig,
    model_dims_mm: Tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> BlueprintLayout:
    title_h = 22.0 if config.title_block.style == "iram" else 14.0
    margin = config.margin_mm
    orientations = ["Portrait", "Landscape"] if config.orientation == "Auto" else [config.orientation]

    if config.scale <= 0.0 and views:
        # Exact binary-search Auto-Fit to 1 sheet (accounts for non-scaling gaps & pads!)
        iso_cands: List[object] = (
            _candidate_iso_slots(views, config.standard) if "iso" in views else [None]
        )
        best_ori = orientations[0]
        best_iso = iso_cands[0]
        best_scale = 0.001
        for ori in orientations:
            _, _, dw, dh = _sheet_metrics(config.paper_size, ori, margin, title_h)
            for iso_slot in iso_cands:
                # Binary search exact maximum s in [0.001, 20.0] where tw <= dw and th <= dh
                lo, hi = 0.001, 20.0
                for _ in range(26):
                    mid = 0.5 * (lo + hi)
                    _, tw, th = _place_views_at_scale(
                        views, mid, config.standard, config.view_gap_mm, iso_slot=iso_slot
                    )
                    if tw <= dw - 1.0 and th <= dh - 1.0:
                        lo = mid
                    else:
                        hi = mid
                if lo > best_scale:
                    best_scale = lo
                    best_ori = ori
                    best_iso = iso_slot
        # Round slightly down to 3 decimals (or 2 if >= 0.2) so it NEVER overflows
        if best_scale >= 0.2:
            eff_scale = max(0.01, math.floor(best_scale * 100.0) / 100.0)
        else:
            eff_scale = max(0.001, math.floor(best_scale * 1000.0) / 1000.0)
        orient_used = best_ori
        chosen_iso = best_iso
        cols, rows = 1, 1
    else:
        eff_scale = max(0.05, config.scale)
        orient_used, chosen_iso, cols, rows = _pick_best_placement(views, eff_scale, config, title_h, orientations)

    pw, ph, single_w, single_h = _sheet_metrics(config.paper_size, orient_used, margin, title_h)
    _, _, mosaic_w, mosaic_h = _sheet_metrics(config.paper_size, orient_used, margin, 0.0)
    placed, total_w, total_h = _place_views_at_scale(
        views, eff_scale, config.standard, config.view_gap_mm, iso_slot=chosen_iso
    )

    is_mosaic = (cols > 1 or rows > 1)
    draw_w = mosaic_w if is_mosaic else single_w
    draw_h = mosaic_h if is_mosaic else single_h

    step_x = draw_w - config.overlap_mm
    step_y = draw_h - config.overlap_mm
    canvas_w = draw_w if cols == 1 else (cols - 1) * step_x + draw_w
    canvas_h = draw_h if rows == 1 else (rows - 1) * step_y + draw_h

    # Always optically center the full drawing inside the assembled poster/sheet
    # (cols/rows are already computed from exact total_w x total_h, so centering never adds extra sheets!)
    usable_h = (canvas_h - title_h) if is_mosaic else canvas_h
    shift_x = max(0.0, (canvas_w - total_w) * 0.5)
    shift_y = max(0.0, (usable_h - total_h) * 0.5)

    for pv in placed:
        pv.x += shift_x
        pv.y += shift_y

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

    return BlueprintLayout(
        placed_views=placed,
        tiles=tiles,
        effective_scale=eff_scale,
        paper_w=pw,
        paper_h=ph,
        orientation_used=orient_used,
        cols=cols,
        rows=rows,
        draw_x=margin,
        draw_y=margin,
        draw_w=draw_w,
        draw_h=draw_h,
        title_h=title_h,
        canvas_w=canvas_w,
        canvas_h=canvas_h,
        model_dims_mm=model_dims_mm,
    )

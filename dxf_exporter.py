"""
dxf_exporter.py — Exact 1:1 Layered DXF Exporter (AutoCAD / LibreCAD / CNC / Laser) via ezdxf.

Layers emitted:
  - CONTORNOS : Visible outlines + exact mathematical CIRCLE/ARC entities (ACI 7, CONTINUOUS)
  - OCULTAS   : Hidden edges + hidden CIRCLE/ARC entities (ACI 8, DASHED)
  - EJES      : Hole centerlines (+), cutting planes, explosion trails (ACI 4, DASHDOT)
  - COTAS     : Automatic & custom dimensions (linear, Ø, R, ∠, leader notes) (ACI 1, CONTINUOUS)
  - ROTULO    : Margins, title block (IRAM 4508 / Compact), labels, balloons, BOM (ACI 5, CONTINUOUS)
"""

from __future__ import annotations

import datetime
import math
import os
from typing import List, Optional, Sequence, Tuple

import ezdxf
from ezdxf.enums import TextEntityAlignment

from layout import (
    BlueprintConfig,
    BlueprintLayout,
    CustomDimension,
    ORTHO_VIEWS,
    PlacedView,
    SheetTile,
    bom_table_metrics,
    format_dim_value,
)
from renderer import (
    bp_i18n,
    compute_exploded_balloons,
    localize_default_header,
    localize_default_sheet_no,
    localize_view_label,
)

_VALID_DXF_LW = (
    0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100, 106, 120, 140, 158, 200, 211,
)

LAYER_CONTORNOS = "CONTORNOS"
LAYER_OCULTAS = "OCULTAS"
LAYER_EJES = "EJES"
LAYER_COTAS = "COTAS"
LAYER_ROTULO = "ROTULO"


def _snap_lw(mm_width: float, default: int = 18) -> int:
    val = int(round(max(0.0, float(mm_width)) * 100.0))
    if val <= 0:
        return default
    return min(_VALID_DXF_LW, key=lambda x: abs(x - val))


def _ensure_linetype(doc, name: str, pattern: List[float], desc: str) -> str:
    if name not in doc.linetypes:
        try:
            doc.linetypes.add(name=name, pattern=pattern, description=desc)
        except Exception:
            return "CONTINUOUS"
    return name


def _setup_layers(doc, cfg: BlueprintConfig) -> None:
    lt_dashed = _ensure_linetype(doc, "DASHED", [5.0, 3.0, -2.0], "Dashed _ _ _")
    lt_dashdot = _ensure_linetype(doc, "DASHDOT", [10.0, 6.0, -2.0, 0.0, -2.0], "Dash dot _ . _ . _")

    specs = [
        (LAYER_CONTORNOS, 7, "CONTINUOUS", _snap_lw(cfg.vis_width_mm, 35)),
        (LAYER_OCULTAS, 8, lt_dashed, _snap_lw(cfg.hid_width_mm, 18)),
        (LAYER_EJES, 4, lt_dashdot, 15),
        (LAYER_COTAS, 1, "CONTINUOUS", _snap_lw(cfg.dim_width_mm, 20)),
        (LAYER_ROTULO, 5, "CONTINUOUS", 25),
    ]
    for lname, aci, lt, lw in specs:
        if lname in doc.layers:
            lyr = doc.layers.get(lname)
            lyr.color = aci
            lyr.dxf.linetype = lt
            lyr.dxf.lineweight = lw
        else:
            doc.layers.add(lname, color=aci, linetype=lt, lineweight=lw)


def _canvas_to_dxf(
    gx: float,
    gy: float,
    layout: BlueprintLayout,
    tile: SheetTile,
) -> Tuple[float, float]:
    sx = layout.draw_x + (gx - tile.origin_x)
    sy = layout.draw_y + (gy - tile.origin_y)
    return (float(sx), float(layout.paper_h - sy))


def _sheet_to_dxf(sx: float, sy: float, paper_h: float) -> Tuple[float, float]:
    return (float(sx), float(paper_h - sy))


def _add_rect(msp, x0: float, y0: float, w: float, h: float, paper_h: float, layer: str) -> None:
    if w <= 0.0 or h <= 0.0:
        return
    pts = [
        _sheet_to_dxf(x0, y0, paper_h),
        _sheet_to_dxf(x0 + w, y0, paper_h),
        _sheet_to_dxf(x0 + w, y0 + h, paper_h),
        _sheet_to_dxf(x0, y0 + h, paper_h),
    ]
    msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})


def _add_text(
    msp,
    x_dxf: float,
    y_dxf: float,
    text: str,
    height_mm: float,
    layer: str,
    rotation: float = 0.0,
    align: TextEntityAlignment = TextEntityAlignment.MIDDLE_CENTER,
    max_width: float = 0.0,
) -> None:
    if not text:
        return
    h = max(0.8, float(height_mm))
    w_scale = 1.0
    if max_width > 2.0:
        est_w = max(0.1, len(text) * h * 0.72)
        if est_w > max_width - 0.8:
            w_scale = max(0.45, (max_width - 0.8) / est_w)
    ent = msp.add_text(
        text,
        height=h,
        dxfattribs={
            "layer": layer,
            "rotation": float(rotation),
            "width": w_scale,
        },
    )
    ent.set_placement((x_dxf, y_dxf), align=align)


def _add_arrow(
    msp,
    tip_x: float,
    tip_y: float,
    bx: float,
    by: float,
    aw: float,
    ah: float,
    layer: str,
) -> None:
    """Draw a filled solid 3-point arrowhead triangle in DXF coords."""
    nx, ny = -by, bx
    p0 = (tip_x, tip_y)
    p1 = (tip_x + bx * aw + nx * ah, tip_y + by * aw + ny * ah)
    p2 = (tip_x + bx * aw - nx * ah, tip_y + by * aw - ny * ah)
    msp.add_solid([p0, p1, p2], dxfattribs={"layer": layer})


def _normalize_dim_angle(dx: float, dy: float) -> float:
    angle_deg = math.degrees(math.atan2(dy, dx))
    if angle_deg >= 89.5:
        angle_deg -= 180.0
    elif angle_deg < -90.5:
        angle_deg += 180.0
    return angle_deg


def _is_polyline_on_circle(
    poly,
    is_hid_poly: bool,
    circles_m: Sequence[Tuple[float, float, float, bool, bool, float, float]],
    view_scale: float,
) -> bool:
    """Return True if polyline traces an already-emitted CIRCLE/ARC so CNC exports avoid duplicates."""
    if len(poly) < 5 or not circles_m:
        return False
    s = max(view_scale, 1e-6)
    two_pi = 2.0 * math.pi
    for cx_m, cy_m, r_m, is_full, is_hid, a_start_m, a_sweep_m in circles_m:
        if bool(is_hid) != bool(is_hid_poly):
            continue
        tol_m = max(0.08, 0.025 * (r_m * s)) / s
        ok = True
        for i in range(len(poly)):
            vx, vy = float(poly[i, 0]), float(poly[i, 1])
            if abs(math.hypot(vx - cx_m, vy - cy_m) - r_m) > tol_m:
                ok = False
                break
            if not is_full:
                ang = (math.atan2(vy - cy_m, vx - cx_m) - a_start_m) % two_pi
                sw = a_sweep_m if a_sweep_m >= 0.0 else (two_pi + a_sweep_m)
                if ang > sw + 0.18 and ang < two_pi - 0.18:
                    ok = False
                    break
            if i + 1 < len(poly):
                mx = 0.5 * (vx + float(poly[i + 1, 0]))
                my = 0.5 * (vy + float(poly[i + 1, 1]))
                if abs(math.hypot(mx - cx_m, my - cy_m) - r_m) > tol_m * 1.35:
                    ok = False
                    break
        if ok:
            return True
    return False


def _quant_pt(pt: Tuple[float, float], tol: float) -> Tuple[int, int]:
    return (int(round(pt[0] / tol)), int(round(pt[1] / tol)))


def _dedup_and_merge_collinear_segments(
    segments: List[Tuple[Tuple[float, float], Tuple[float, float]]],
    tol: float = 0.02,
) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    """Remove duplicate and overlapping collinear segments (prevents laser double-cuts)."""
    if not segments:
        return []
    # Step 1: exact endpoint deduplication (order-independent)
    seen_exact = set()
    unique_segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for p0, p1 in segments:
        if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) < 1e-4:
            continue
        k0 = _quant_pt(p0, tol)
        k1 = _quant_pt(p1, tol)
        if k0 == k1:
            continue
        ekey = (k0, k1) if k0 < k1 else (k1, k0)
        if ekey in seen_exact:
            continue
        seen_exact.add(ekey)
        unique_segs.append((p0, p1))

    # Step 2: merge overlapping collinear segments on the same infinite line
    # Group by quantized line direction (0..pi) and signed normal distance
    ang_step = math.radians(0.15)
    buckets: dict[Tuple[int, int], List[Tuple[float, float, float, float, float, float]]] = {}
    passthrough: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for p0, p1 in unique_segs:
        dx = p1[0] - p0[0]
        dy = p1[1] - p0[1]
        length = math.hypot(dx, dy)
        if length < 0.05:
            passthrough.append((p0, p1))
            continue
        ux, uy = dx / length, dy / length
        # Canonical direction in [0, pi)
        if uy < -1e-9 or (abs(uy) <= 1e-9 and ux < 0.0):
            ux, uy = -ux, -uy
        ang = math.atan2(uy, ux)
        if ang < 0.0:
            ang += math.pi
        if ang >= math.pi - ang_step * 0.5:
            ang = 0.0
            ux, uy = 1.0, 0.0
        nx, ny = -uy, ux
        d_norm = p0[0] * nx + p0[1] * ny
        t0 = p0[0] * ux + p0[1] * uy
        t1 = p1[0] * ux + p1[1] * uy
        if t0 > t1:
            t0, t1 = t1, t0
        a_bin = int(round(ang / ang_step))
        d_bin = int(round(d_norm / (tol * 1.5)))
        buckets.setdefault((a_bin, d_bin), []).append((t0, t1, ux, uy, d_norm, length))

    merged: List[Tuple[Tuple[float, float], Tuple[float, float]]] = list(passthrough)
    for items in buckets.values():
        if len(items) == 1:
            t0, t1, ux, uy, d_norm, _ = items[0]
            nx, ny = -uy, ux
            merged.append(((ux * t0 + nx * d_norm, uy * t0 + ny * d_norm),
                           (ux * t1 + nx * d_norm, uy * t1 + ny * d_norm)))
            continue
        # Check exact collinearity & merge overlapping intervals (gap <= tol * 0.5)
        items.sort(key=lambda it: it[0])
        # Use weighted-by-length average direction/offset within tight tolerance
        clusters: List[List[Tuple[float, float, float, float, float, float]]] = []
        for it in items:
            placed = False
            for cl in clusters:
                ref = cl[0]
                # Parallel check: |cross| < sin(0.2 deg) ~ 0.0035 and |d_norm diff| <= tol
                if abs(it[2] * ref[3] - it[3] * ref[2]) < 0.0035 and abs(it[4] - ref[4]) <= tol:
                    cl.append(it)
                    placed = True
                    break
            if not placed:
                clusters.append([it])
        for cl in clusters:
            cl.sort(key=lambda it: it[0])
            # Pick longest segment's frame as canonical for precision
            best = max(cl, key=lambda it: it[5])
            ux, uy, d_norm = best[2], best[3], best[4]
            nx, ny = -uy, ux
            cur_t0, cur_t1 = cl[0][0], cl[0][1]
            for it in cl[1:]:
                if it[0] <= cur_t1 + tol * 0.5:
                    if it[1] > cur_t1:
                        cur_t1 = it[1]
                else:
                    merged.append(((ux * cur_t0 + nx * d_norm, uy * cur_t0 + ny * d_norm),
                                   (ux * cur_t1 + nx * d_norm, uy * cur_t1 + ny * d_norm)))
                    cur_t0, cur_t1 = it[0], it[1]
            merged.append(((ux * cur_t0 + nx * d_norm, uy * cur_t0 + ny * d_norm),
                           (ux * cur_t1 + nx * d_norm, uy * cur_t1 + ny * d_norm)))
    return merged


def _simplify_collinear_chain(
    pts: List[Tuple[float, float]],
    closed: bool,
    colinear_tol: float = 0.004,
) -> List[Tuple[float, float]]:
    """Remove redundant intermediate vertices lying on a straight segment."""
    if len(pts) < 3:
        return pts

    def _is_collinear(a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> bool:
        abx, aby = b[0] - a[0], b[1] - a[1]
        bcx, bcy = c[0] - b[0], c[1] - b[1]
        acx, acy = c[0] - a[0], c[1] - a[1]
        lac = math.hypot(acx, acy)
        if lac < 1e-6:
            return True
        if abx * bcx + aby * bcy < 0.0:
            return False
        # Perpendicular distance from b to line a-c
        perp = abs(acx * aby - acy * abx) / lac
        return perp <= colinear_tol

    if not closed:
        out = [pts[0]]
        for i in range(1, len(pts) - 1):
            if not _is_collinear(out[-1], pts[i], pts[i + 1]):
                out.append(pts[i])
        out.append(pts[-1])
        return out

    # Closed ring: iteratively prune collinear vertices (keep at least 3)
    ring = list(pts)
    changed = True
    while changed and len(ring) > 3:
        changed = False
        new_ring: List[Tuple[float, float]] = []
        n = len(ring)
        for i in range(n):
            prev_p = new_ring[-1] if new_ring else ring[(i - 1) % n]
            next_p = ring[(i + 1) % n]
            if len(ring) - (i - len(new_ring)) > 3 and _is_collinear(prev_p, ring[i], next_p):
                changed = True
                continue
            new_ring.append(ring[i])
        ring = new_ring
    return ring


def _optimize_dxf_paths(
    raw_polylines: List[List[Tuple[float, float]]],
    tol: float = 0.02,
    colinear_tol: float = 0.004,
) -> List[Tuple[List[Tuple[float, float]], bool]]:
    """Clean laser/CAM geometry pass: deduplicate overlapping edges, merge collinear
    micro-segments, and chain connected segments into continuous/closed LWPOLYLINE loops."""
    raw_segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
    for poly in raw_polylines:
        for i in range(len(poly) - 1):
            p0, p1 = poly[i], poly[i + 1]
            if math.hypot(p1[0] - p0[0], p1[1] - p0[1]) >= 1e-4:
                raw_segs.append((p0, p1))
    if not raw_segs:
        return []

    segs = _dedup_and_merge_collinear_segments(raw_segs, tol=tol)
    if not segs:
        return []

    # Build endpoint adjacency graph
    adj: dict[Tuple[int, int], List[int]] = {}
    seg_keys: List[Tuple[Tuple[int, int], Tuple[int, int]]] = []
    for idx, (p0, p1) in enumerate(segs):
        k0 = _quant_pt(p0, tol)
        k1 = _quant_pt(p1, tol)
        seg_keys.append((k0, k1))
        adj.setdefault(k0, []).append(idx)
        adj.setdefault(k1, []).append(idx)

    used = [False] * len(segs)
    chains: List[Tuple[List[Tuple[float, float]], bool]] = []

    def _trace_from(start_idx: int, start_at_p0: bool) -> Tuple[List[Tuple[float, float]], bool]:
        used[start_idx] = True
        p0, p1 = segs[start_idx]
        k0, k1 = seg_keys[start_idx]
        if start_at_p0:
            pts = [p0, p1]
            head_k, tail_k = k0, k1
        else:
            pts = [p1, p0]
            head_k, tail_k = k1, k0

        # Extend forward from tail_k
        while True:
            if tail_k == head_k:
                break
            cands = [ei for ei in adj.get(tail_k, ()) if not used[ei]]
            if not cands:
                break
            # Prefer smooth continuation (smallest angle change) if multiple edges meet
            if len(cands) > 1:
                vx = pts[-1][0] - pts[-2][0]
                vy = pts[-1][1] - pts[-2][1]
                lv = max(1e-9, math.hypot(vx, vy))
                vx, vy = vx / lv, vy / lv
                best_ei = cands[0]
                best_dot = -2.0
                for ei in cands:
                    ek0, ek1 = seg_keys[ei]
                    ep0, ep1 = segs[ei]
                    nxt = ep1 if ek0 == tail_k else ep0
                    nx = nxt[0] - pts[-1][0]
                    ny = nxt[1] - pts[-1][1]
                    ln = max(1e-9, math.hypot(nx, ny))
                    d = (vx * nx + vy * ny) / ln
                    if d > best_dot:
                        best_dot = d
                        best_ei = ei
                nxt_ei = best_ei
            else:
                nxt_ei = cands[0]
            used[nxt_ei] = True
            ek0, ek1 = seg_keys[nxt_ei]
            ep0, ep1 = segs[nxt_ei]
            if ek0 == tail_k:
                pts.append(ep1)
                tail_k = ek1
            else:
                pts.append(ep0)
                tail_k = ek0

        closed = (tail_k == head_k) and len(pts) >= 4
        if closed:
            pts = pts[:-1]
        pts = _simplify_collinear_chain(pts, closed=closed, colinear_tol=colinear_tol)
        return pts, closed

    # Pass 1: trace open chains starting at odd-degree / degree != 2 vertices
    for node_k, edge_list in adj.items():
        if len(edge_list) == 2:
            continue
        for ei in edge_list:
            if used[ei]:
                continue
            ek0, _ = seg_keys[ei]
            pts, closed = _trace_from(ei, start_at_p0=(ek0 == node_k))
            if len(pts) >= 2:
                chains.append((pts, closed))

    # Pass 2: remaining unused edges belong to pure closed loops (degree 2 everywhere)
    for ei in range(len(segs)):
        if used[ei]:
            continue
        pts, closed = _trace_from(ei, start_at_p0=True)
        if len(pts) >= 2:
            chains.append((pts, closed))

    return chains


def _emit_optimized_layer(
    msp,
    raw_polylines: List[List[Tuple[float, float]]],
    layer: str,
) -> None:
    if not raw_polylines:
        return
    for pts, closed in _optimize_dxf_paths(raw_polylines):
        if closed and len(pts) >= 3:
            msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})
        elif len(pts) == 2:
            msp.add_line(pts[0], pts[1], dxfattribs={"layer": layer})
        elif len(pts) >= 3:
            msp.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer})


def _poly_to_dxf_pts(
    poly,
    pv: PlacedView,
    layout: BlueprintLayout,
    tile: SheetTile,
) -> List[Tuple[float, float]]:
    if len(poly) < 2:
        return []
    v = pv.view
    s = pv.scale
    pts: List[Tuple[float, float]] = []
    for k in range(len(poly)):
        gx = pv.x + (float(poly[k, 0]) - v.xmin) * s
        gy = pv.y + (v.ymax - float(poly[k, 1])) * s
        pts.append(_canvas_to_dxf(gx, gy, layout, tile))
    return pts


def _emit_polyline_view(
    msp,
    poly,
    pv: PlacedView,
    layout: BlueprintLayout,
    tile: SheetTile,
    layer: str,
) -> None:
    pts = _poly_to_dxf_pts(poly, pv, layout, tile)
    if len(pts) < 2:
        return
    if len(pts) == 2:
        msp.add_line(pts[0], pts[1], dxfattribs={"layer": layer})
    else:
        closed = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-4
        if closed and len(pts) > 3:
            msp.add_lwpolyline(pts[:-1], close=True, dxfattribs={"layer": layer})
        else:
            msp.add_lwpolyline(pts, close=False, dxfattribs={"layer": layer})


def _emit_placed_view(
    msp,
    pv: PlacedView,
    cfg: BlueprintConfig,
    layout: BlueprintLayout,
    tile: SheetTile,
    laser_only: bool = False,
) -> None:
    # Skip views completely outside this tile when exporting multi-tile mosaics
    if layout.is_mosaic:
        sx0 = pv.x - tile.origin_x
        sy0 = pv.y - tile.origin_y
        if sx0 + pv.w < -15.0 or sx0 > layout.draw_w + 15.0 or sy0 + pv.h < -15.0 or sy0 > layout.draw_h + 15.0:
            return

    v = pv.view
    s = pv.scale

    if laser_only and v.name in ("iso", "cavalier", "exploded"):
        return

    # Explosion trajectory trails
    if not laser_only and v.name == "exploded" and getattr(v, "trail_lines", None):
        for seg in v.trail_lines:
            if len(seg) >= 2:
                _emit_polyline_view(msp, seg, pv, layout, tile, LAYER_EJES)

    # Emit mathematical CIRCLE / ARC entities for orthographic & section views
    circles_m: List[Tuple[float, float, float, bool, bool, float, float]] = []
    det = getattr(v, "detected_circles", None) or []
    if v.name not in ("iso", "cavalier", "exploded") and det:
        for cx_m, cy_m, r_m, is_full, is_hid, a_start_m, a_sweep_m in det:
            if is_hid and (laser_only or not cfg.show_hidden):
                continue
            r_c = float(r_m) * s
            if r_c < 0.05 or r_c > 5000.0:
                continue
            gx = pv.x + (float(cx_m) - v.xmin) * s
            gy = pv.y + (v.ymax - float(cy_m)) * s
            center_dxf = _canvas_to_dxf(gx, gy, layout, tile)
            lyr = LAYER_OCULTAS if is_hid else LAYER_CONTORNOS
            if is_full:
                msp.add_circle(center_dxf, radius=r_c, dxfattribs={"layer": lyr})
            else:
                a0 = float(a_start_m)
                sw = float(a_sweep_m)
                if sw >= 0.0:
                    start_deg = math.degrees(a0) % 360.0
                    end_deg = math.degrees(a0 + sw) % 360.0
                else:
                    start_deg = math.degrees(a0 + sw) % 360.0
                    end_deg = math.degrees(a0) % 360.0
                if abs(end_deg - start_deg) > 1e-4:
                    msp.add_arc(
                        center_dxf,
                        radius=r_c,
                        start_angle=start_deg,
                        end_angle=end_deg,
                        dxfattribs={"layer": lyr},
                    )
            circles_m.append((float(cx_m), float(cy_m), float(r_m), bool(is_full), bool(is_hid), float(a_start_m), float(a_sweep_m)))

    if not laser_only and cfg.show_hidden:
        hid_polys: List[List[Tuple[float, float]]] = []
        for poly in v.hidden_lines:
            if not _is_polyline_on_circle(poly, True, circles_m, s):
                pts = _poly_to_dxf_pts(poly, pv, layout, tile)
                if len(pts) >= 2:
                    hid_polys.append(pts)
        _emit_optimized_layer(msp, hid_polys, LAYER_OCULTAS)

    vis_polys: List[List[Tuple[float, float]]] = []
    for poly in v.visible_lines:
        if not _is_polyline_on_circle(poly, False, circles_m, s):
            pts = _poly_to_dxf_pts(poly, pv, layout, tile)
            if len(pts) >= 2:
                vis_polys.append(pts)
    _emit_optimized_layer(msp, vis_polys, LAYER_CONTORNOS)

    if laser_only:
        return

    # IRAM 4502 hole centerlines (+) on orthographic views
    if getattr(cfg, "show_centerlines", True) and v.name in ORTHO_VIEWS and det:
        by_center = {}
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
        for ccx, ccy, r_c in by_center.values():
            ext = max(1.8, min(4.5, r_c * 0.25))
            arm = r_c + ext
            msp.add_line(
                _canvas_to_dxf(ccx - arm, ccy, layout, tile),
                _canvas_to_dxf(ccx + arm, ccy, layout, tile),
                dxfattribs={"layer": LAYER_EJES},
            )
            msp.add_line(
                _canvas_to_dxf(ccx, ccy - arm, layout, tile),
                _canvas_to_dxf(ccx, ccy + arm, layout, tile),
                dxfattribs={"layer": LAYER_EJES},
            )

    # Exploded assembly numbered balloons
    drawn_balloons: List[Tuple[float, float, float]] = []
    if v.name == "exploded" and getattr(cfg, "show_balloons", True) and getattr(v, "part_anchors", None):
        for item_no, ax_mm, ay_mm, bx, by, r_b, font_h in compute_exploded_balloons(pv, cfg, layout=layout):
            dx = bx - ax_mm
            dy = by - ay_mm
            dist = math.hypot(dx, dy)
            if dist > r_b + 0.3:
                ux, uy = dx / dist, dy / dist
                lx, ly = bx - ux * r_b, by - uy * r_b
            else:
                lx, ly = bx, by
            msp.add_line(
                _canvas_to_dxf(ax_mm, ay_mm, layout, tile),
                _canvas_to_dxf(lx, ly, layout, tile),
                dxfattribs={"layer": LAYER_ROTULO},
            )
            msp.add_circle(_canvas_to_dxf(ax_mm, ay_mm, layout, tile), radius=0.45, dxfattribs={"layer": LAYER_ROTULO})
            b_dxf = _canvas_to_dxf(bx, by, layout, tile)
            msp.add_circle(b_dxf, radius=r_b, dxfattribs={"layer": LAYER_ROTULO})
            _add_text(msp, b_dxf[0], b_dxf[1], str(item_no), font_h, LAYER_ROTULO)
            drawn_balloons.append((bx, by, r_b))

    # Cutting-plane line A-A on parent ortho view
    if cfg.section_enabled and v.name in ("front", "top", "right", "left"):
        ax = cfg.section_axis.upper()
        r = max(0.01, min(0.99, cfg.section_ratio))
        draw_h = (ax == "Z" and v.name == "front") or (ax == "Y" and v.name == "top")
        draw_v = (ax == "X" and v.name == "front")
        if draw_h or draw_v:
            ext = 4.5
            if draw_h:
                cy = pv.y + pv.h * (1.0 - r)
                msp.add_line(
                    _canvas_to_dxf(pv.x - ext, cy, layout, tile),
                    _canvas_to_dxf(pv.x + pv.w + ext, cy, layout, tile),
                    dxfattribs={"layer": LAYER_EJES},
                )
                for px in (pv.x - ext + 0.5, pv.x + pv.w + ext - 0.5):
                    pt = _canvas_to_dxf(px, cy - 2.3, layout, tile)
                    _add_text(msp, pt[0], pt[1], "A", 2.5, LAYER_COTAS)
            else:
                cx = pv.x + pv.w * r
                msp.add_line(
                    _canvas_to_dxf(cx, pv.y - ext, layout, tile),
                    _canvas_to_dxf(cx, pv.y + pv.h + ext, layout, tile),
                    dxfattribs={"layer": LAYER_EJES},
                )
                for py in (pv.y - ext + 0.5, pv.y + pv.h + ext - 0.5):
                    pt = _canvas_to_dxf(cx + 2.3, py, layout, tile)
                    _add_text(msp, pt[0], pt[1], "A", 2.5, LAYER_COTAS)

    # View label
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
                label_y = max(3.4, min(label_y, min(top_hit_ys) - 3.2))
        lpt = _canvas_to_dxf(pv.x + pv.w * 0.5, label_y, layout, tile)
        _add_text(msp, lpt[0], lpt[1], localize_view_label(v.name, v.label, getattr(cfg, "lang", "es")), 2.5, LAYER_ROTULO)

    # Automatic overall width/height dimensions on orthographic & section views
    if cfg.show_dimensions and v.name not in ("iso", "cavalier", "exploded"):
        aw = max(1.4, 1.8 * (cfg.dim_width_mm / 0.22) ** 0.4)
        ah = aw * 0.25
        dec = getattr(cfg, "dim_decimals", 2)
        if v.width > 0.05:
            y_d = pv.y + pv.h + 5.5
            p1 = _canvas_to_dxf(pv.x, y_d, layout, tile)
            p2 = _canvas_to_dxf(pv.x + pv.w, y_d, layout, tile)
            msp.add_line(p1, p2, dxfattribs={"layer": LAYER_COTAS})
            msp.add_line((p1[0], p1[1] - 1.5), (p1[0], p1[1] + 1.5), dxfattribs={"layer": LAYER_COTAS})
            msp.add_line((p2[0], p2[1] - 1.5), (p2[0], p2[1] + 1.5), dxfattribs={"layer": LAYER_COTAS})
            if abs(p2[0] - p1[0]) > 4.5:
                _add_arrow(msp, p1[0], p1[1], 1.0, 0.0, aw, ah, LAYER_COTAS)
                _add_arrow(msp, p2[0], p2[1], -1.0, 0.0, aw, ah, LAYER_COTAS)
            tpt = _canvas_to_dxf(pv.x + pv.w * 0.5, y_d - cfg.dim_text_mm * 0.85, layout, tile)
            _add_text(msp, tpt[0], tpt[1], format_dim_value(v.width, cfg.dim_unit, decimals=dec), cfg.dim_text_mm, LAYER_COTAS)

        if v.height > 0.05:
            x_d = pv.x - 5.5
            p1 = _canvas_to_dxf(x_d, pv.y, layout, tile)
            p2 = _canvas_to_dxf(x_d, pv.y + pv.h, layout, tile)
            msp.add_line(p1, p2, dxfattribs={"layer": LAYER_COTAS})
            msp.add_line((p1[0] - 1.5, p1[1]), (p1[0] + 1.5, p1[1]), dxfattribs={"layer": LAYER_COTAS})
            msp.add_line((p2[0] - 1.5, p2[1]), (p2[0] + 1.5, p2[1]), dxfattribs={"layer": LAYER_COTAS})
            if abs(p2[1] - p1[1]) > 4.5:
                _add_arrow(msp, p1[0], p1[1], 0.0, -1.0, aw, ah, LAYER_COTAS)
                _add_arrow(msp, p2[0], p2[1], 0.0, 1.0, aw, ah, LAYER_COTAS)
            tpt = _canvas_to_dxf(x_d - cfg.dim_text_mm * 0.92, pv.y + pv.h * 0.5, layout, tile)
            _add_text(
                msp, tpt[0], tpt[1],
                format_dim_value(v.height, cfg.dim_unit, decimals=dec),
                cfg.dim_text_mm, LAYER_COTAS, rotation=90.0,
            )


def _emit_custom_dim(
    msp,
    cd: CustomDimension,
    cfg: BlueprintConfig,
    layout: BlueprintLayout,
    tile: SheetTile,
) -> None:
    if not cd.visible:
        return
    k = getattr(cd, "kind", "linear")
    aw = max(1.6, 2.0 * (cfg.dim_width_mm / 0.22) ** 0.4)
    ah = aw * 0.24
    dec = getattr(cfg, "dim_decimals", 2)
    u = getattr(cd, "unit", "") or cfg.dim_unit

    if k == "pcd":
        cx, cy = float(cd.x1), float(cd.y1)
        lx, ly = float(cd.x2), float(cd.y2)
        r = max(float(getattr(cd, "radius_mm", 0.0)), 0.5)
        n_holes = int(round(float(getattr(cd, "x3", 0.0))))
        c_dxf = _canvas_to_dxf(cx, cy, layout, tile)
        msp.add_circle(c_dxf, r, dxfattribs={"layer": LAYER_EJES})

        dx, dy = lx - cx, ly - cy
        dist_c = math.hypot(dx, dy)
        ux, uy = (dx / dist_c, dy / dist_c) if dist_c >= 1e-4 else (0.7071, -0.7071)
        ext_dist = max(dist_c if dist_c >= 1e-4 else r + 8.0, r + aw * 2.2)
        ex, ey = cx + ux * ext_dist, cy + uy * ext_dist
        rx1, ry1 = cx + ux * r, cy + uy * r

        p_r1 = _canvas_to_dxf(rx1, ry1, layout, tile)
        p_e = _canvas_to_dxf(ex, ey, layout, tile)
        msp.add_line(p_r1, p_e, dxfattribs={"layer": LAYER_COTAS})
        _add_arrow(msp, p_r1[0], p_r1[1], ux, -uy, aw, ah, LAYER_COTAS)

        if cd.label.strip():
            txt = cd.label.strip()
        else:
            base_txt = format_dim_value(cd.dist_mm, u, "PCD Ø ", decimals=dec)
            txt = f"{base_txt} ({n_holes}x)" if n_holes >= 2 else base_txt
        tol = (getattr(cd, "tolerance", "") or "").strip()
        if tol:
            txt = f"{txt} {tol}"
        h_dir = 1.0 if ux >= -0.05 else -1.0
        shelf_len = max(12.0, len(txt) * cfg.dim_text_mm * 0.66 + 3.0)
        p_s = _canvas_to_dxf(ex + h_dir * shelf_len, ey, layout, tile)
        msp.add_line(p_e, p_s, dxfattribs={"layer": LAYER_COTAS})
        tpt = _canvas_to_dxf((ex + ex + h_dir * shelf_len) * 0.5, ey - cfg.dim_text_mm * 0.78, layout, tile)
        _add_text(msp, tpt[0], tpt[1], txt, cfg.dim_text_mm, LAYER_COTAS)
        return

    if k in ("diameter", "radius"):
        cx, cy = cd.x1, cd.y1
        lx, ly = cd.x2, cd.y2
        r = max(float(getattr(cd, "radius_mm", 0.0)), 0.2)
        is_diam = (k == "diameter")
        dx, dy = lx - cx, ly - cy
        dist_c = math.hypot(dx, dy)
        ux, uy = (dx / dist_c, dy / dist_c) if dist_c >= 1e-4 else (0.7071, -0.7071)
        ext_dist = max(dist_c if dist_c >= 1e-4 else r * 1.6, r + aw * 1.8)
        ex, ey = cx + ux * ext_dist, cy + uy * ext_dist
        rx1, ry1 = cx + ux * r, cy + uy * r
        rx2, ry2 = cx - ux * r, cy - uy * r

        p_a = _canvas_to_dxf(rx2 if is_diam and r * 2.0 >= aw * 3.0 else rx1, ry2 if is_diam and r * 2.0 >= aw * 3.0 else ry1, layout, tile)
        p_e = _canvas_to_dxf(ex, ey, layout, tile)
        msp.add_line(p_a, p_e, dxfattribs={"layer": LAYER_COTAS})
        pr1 = _canvas_to_dxf(rx1, ry1, layout, tile)
        if is_diam and r * 2.0 >= aw * 3.0:
            pr2 = _canvas_to_dxf(rx2, ry2, layout, tile)
            _add_arrow(msp, pr1[0], pr1[1], -ux, uy, aw, ah, LAYER_COTAS)
            _add_arrow(msp, pr2[0], pr2[1], ux, -uy, aw, ah, LAYER_COTAS)
        else:
            _add_arrow(msp, pr1[0], pr1[1], ux, -uy, aw, ah, LAYER_COTAS)

        prefix = "Ø " if is_diam else "R "
        txt = cd.label.strip() if cd.label.strip() else format_dim_value(cd.dist_mm, u, prefix, decimals=dec)
        tol = (getattr(cd, "tolerance", "") or "").strip()
        if tol:
            txt = f"{txt} {tol}"
        h_dir = 1.0 if ux >= -0.05 else -1.0
        shelf_len = max(9.0, len(txt) * cfg.dim_text_mm * 0.66 + 2.5)
        p_s = _canvas_to_dxf(ex + h_dir * shelf_len, ey, layout, tile)
        msp.add_line(p_e, p_s, dxfattribs={"layer": LAYER_COTAS})
        tpt = _canvas_to_dxf((ex + ex + h_dir * shelf_len) * 0.5, ey - cfg.dim_text_mm * 0.78, layout, tile)
        _add_text(msp, tpt[0], tpt[1], txt, cfg.dim_text_mm, LAYER_COTAS)
        return

    if k == "angle":
        vx, vy = cd.x1, cd.y1
        dx1, dy1 = cd.x2 - vx, cd.y2 - vy
        dx2, dy2 = cd.x3 - vx, cd.y3 - vy
        l1, l2 = math.hypot(dx1, dy1), math.hypot(dx2, dy2)
        if l1 < 0.2 or l2 < 0.2:
            return
        u1x, u1y = dx1 / l1, dy1 / l1
        u2x, u2y = dx2 / l2, dy2 / l2
        ang_deg = math.degrees(math.acos(max(-1.0, min(1.0, u1x * u2x + u1y * u2y))))
        if ang_deg < 0.2:
            return
        r_arc = max(4.0, float(getattr(cd, "radius_mm", 0.0) or 12.0))
        sgn = -1.0 if float(getattr(cd, "offset_mm", 0.0)) < 0.0 else 1.0
        a1x, a1y = sgn * u1x, sgn * u1y
        a2x, a2y = sgn * u2x, sgn * u2y
        over = 1.8
        v_dxf = _canvas_to_dxf(vx, vy, layout, tile)
        if sgn < 0.0:
            gap = min(1.0, r_arc * 0.2)
            msp.add_line(
                _canvas_to_dxf(vx + a1x * gap, vy + a1y * gap, layout, tile),
                _canvas_to_dxf(vx + a1x * (r_arc + over), vy + a1y * (r_arc + over), layout, tile),
                dxfattribs={"layer": LAYER_COTAS},
            )
            msp.add_line(
                _canvas_to_dxf(vx + a2x * gap, vy + a2y * gap, layout, tile),
                _canvas_to_dxf(vx + a2x * (r_arc + over), vy + a2y * (r_arc + over), layout, tile),
                dxfattribs={"layer": LAYER_COTAS},
            )
        else:
            for ax_u, ay_u, arm_l in ((a1x, a1y, l1), (a2x, a2y, l2)):
                s0 = (arm_l + min(1.0, (r_arc - arm_l) * 0.35)) if r_arc > arm_l + 0.8 else max(1.0, r_arc - 1.5)
                msp.add_line(
                    _canvas_to_dxf(vx + ax_u * s0, vy + ay_u * s0, layout, tile),
                    _canvas_to_dxf(vx + ax_u * (r_arc + over), vy + ay_u * (r_arc + over), layout, tile),
                    dxfattribs={"layer": LAYER_COTAS},
                )
        a1 = math.degrees(math.atan2(-a1y, a1x)) % 360.0
        a2 = math.degrees(math.atan2(-a2y, a2x)) % 360.0
        if (a2 - a1) % 360.0 <= 180.0:
            s_deg, e_deg = a1, a2
        else:
            s_deg, e_deg = a2, a1
        msp.add_arc(v_dxf, radius=r_arc, start_angle=s_deg, end_angle=e_deg, dxfattribs={"layer": LAYER_COTAS})
        mx, my = a1x + a2x, a1y + a2y
        mn = math.hypot(mx, my)
        umx, umy = (mx / mn, my / mn) if mn > 1e-4 else (-a1y, a1x)
        arc_len = r_arc * math.radians(ang_deg)
        extra_tight = cfg.dim_text_mm * 0.65 if arc_len < aw * 3.2 else 0.0
        narrow_push = max(0.0, (60.0 - ang_deg) * 0.075)
        r_txt = max(
            r_arc + cfg.dim_text_mm * 1.95 + extra_tight,
            r_arc + over + cfg.dim_text_mm * 1.15 + narrow_push,
        )
        tpt = _canvas_to_dxf(vx + umx * r_txt, vy + umy * r_txt, layout, tile)
        txt = cd.label.strip() if cd.label.strip() else f"{ang_deg:.1f}°"
        _add_text(msp, tpt[0], tpt[1], txt, cfg.dim_text_mm, LAYER_COTAS)
        return

    if k == "note":
        tx, ty = cd.x1, cd.y1
        ex, ey = cd.x2, cd.y2
        dx, dy = ex - tx, ey - ty
        dist = math.hypot(dx, dy)
        ux, uy = (dx / dist, dy / dist) if dist >= 0.2 else (0.7071, -0.7071)
        if dist < 0.2:
            ex, ey = tx + ux * 8.0, ty + uy * 8.0
        p_t = _canvas_to_dxf(tx, ty, layout, tile)
        p_e = _canvas_to_dxf(ex, ey, layout, tile)
        msp.add_line(p_t, p_e, dxfattribs={"layer": LAYER_COTAS})
        _add_arrow(msp, p_t[0], p_t[1], ux, -uy, aw, ah, LAYER_COTAS)
        txt = cd.label.strip() or "Nota"
        h_dir = 1.0 if (ex - tx) >= -0.05 else -1.0
        shelf_len = max(9.0, len(txt) * cfg.dim_text_mm * 0.66 + 2.5)
        p_s = _canvas_to_dxf(ex + h_dir * shelf_len, ey, layout, tile)
        msp.add_line(p_e, p_s, dxfattribs={"layer": LAYER_COTAS})
        tpt = _canvas_to_dxf((ex + ex + h_dir * shelf_len) * 0.5, ey - cfg.dim_text_mm * 0.78, layout, tile)
        _add_text(msp, tpt[0], tpt[1], txt, cfg.dim_text_mm, LAYER_COTAS)
        return

    if k == "roughness":
        tx, ty = float(cd.x1), float(cd.y1)
        ex, ey = float(cd.x2), float(cd.y2)
        txt = cd.label.strip() or "Ra 1.6"
        h_dir = 1.0 if (ex - tx) >= -0.05 else -1.0
        if math.hypot(ex - tx, ey - ty) > 1.2:
            msp.add_line(_canvas_to_dxf(tx, ty, layout, tile), _canvas_to_dxf(ex, ey, layout, tile), dxfattribs={"layer": LAYER_COTAS})
        h1 = max(2.6, cfg.dim_text_mm * 1.12)
        h2 = h1 * 1.95
        dx1, dx2 = h1 * 0.577, h2 * 0.577
        top_bar = max(8.5, len(txt) * cfg.dim_text_mm * 0.62 + 2.5)
        total_sym_w = dx1 + dx2 + top_bar + 2.5
        shelf_end_x = ex + h_dir * total_sym_w
        msp.add_line(_canvas_to_dxf(ex, ey, layout, tile), _canvas_to_dxf(shelf_end_x, ey, layout, tile), dxfattribs={"layer": LAYER_COTAS})
        sym_x = (ex + dx1 + 1.8) if h_dir > 0 else (shelf_end_x + dx1 + 1.2)
        p_l = _canvas_to_dxf(sym_x - dx1, ey - h1, layout, tile)
        p_r = _canvas_to_dxf(sym_x + dx1, ey - h1, layout, tile)
        p_t = _canvas_to_dxf(sym_x, ey, layout, tile)
        p_top = _canvas_to_dxf(sym_x + dx2, ey - h2, layout, tile)
        p_end = _canvas_to_dxf(sym_x + dx2 + top_bar, ey - h2, layout, tile)
        msp.add_line(p_l, p_t, dxfattribs={"layer": LAYER_COTAS})
        msp.add_line(p_t, p_top, dxfattribs={"layer": LAYER_COTAS})
        msp.add_line(p_l, p_r, dxfattribs={"layer": LAYER_COTAS})
        msp.add_line(p_top, p_end, dxfattribs={"layer": LAYER_COTAS})
        tpt = _canvas_to_dxf(sym_x + dx2 + top_bar * 0.5, ey - h2 - cfg.dim_text_mm * 0.72, layout, tile)
        _add_text(msp, tpt[0], tpt[1], txt, cfg.dim_text_mm * 0.92, LAYER_COTAS)
        return

    if k == "detail":
        sx, sy = float(cd.x1), float(cd.y1)
        dx_d, dy_d = float(cd.x2), float(cd.y2)
        r_src = max(3.5, float(getattr(cd, "radius_mm", 0.0) or 10.0))
        zk = max(1.25, min(6.0, float(getattr(cd, "detail_scale", 2.0) or 2.0)))
        r_dst = r_src * zk
        tag = (cd.label.strip()[:3] or "A").upper()
        msp.add_circle(_canvas_to_dxf(sx, sy, layout, tile), radius=r_src, dxfattribs={"layer": LAYER_EJES})
        msp.add_circle(_canvas_to_dxf(dx_d, dy_d, layout, tile), radius=r_dst, dxfattribs={"layer": LAYER_COTAS})
        t_src = _canvas_to_dxf(sx + r_src * 0.85 + 2.5, sy - r_src * 0.85 - 1.5, layout, tile)
        _add_text(msp, t_src[0], t_src[1], tag, cfg.dim_text_mm, LAYER_COTAS)
        t_dst = _canvas_to_dxf(dx_d, dy_d + r_dst + cfg.dim_text_mm * 1.45, layout, tile)
        _add_text(msp, t_dst[0], t_dst[1], f"DETALLE {tag} ({zk:g}:1)", cfg.dim_text_mm, LAYER_COTAS)
        return

    # Linear dimension
    dx, dy = cd.x2 - cd.x1, cd.y2 - cd.y1
    length = math.hypot(dx, dy)
    if length < 0.2:
        return
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    off = float(getattr(cd, "offset_mm", 0.0))
    ax1, ay1 = cd.x1 + nx * off, cd.y1 + ny * off
    ax2, ay2 = cd.x2 + nx * off, cd.y2 + ny * off

    if abs(off) > 0.8:
        sgn = 1.0 if off > 0.0 else -1.0
        gap = min(1.0, abs(off) * 0.25)
        over = 1.5
        msp.add_line(
            _canvas_to_dxf(cd.x1 + nx * sgn * gap, cd.y1 + ny * sgn * gap, layout, tile),
            _canvas_to_dxf(ax1 + nx * sgn * over, ay1 + ny * sgn * over, layout, tile),
            dxfattribs={"layer": LAYER_COTAS},
        )
        msp.add_line(
            _canvas_to_dxf(cd.x2 + nx * sgn * gap, cd.y2 + ny * sgn * gap, layout, tile),
            _canvas_to_dxf(ax2 + nx * sgn * over, ay2 + ny * sgn * over, layout, tile),
            dxfattribs={"layer": LAYER_COTAS},
        )

    p1 = _canvas_to_dxf(ax1, ay1, layout, tile)
    p2 = _canvas_to_dxf(ax2, ay2, layout, tile)
    msp.add_line(p1, p2, dxfattribs={"layer": LAYER_COTAS})
    if length >= aw * 2.8:
        _add_arrow(msp, p1[0], p1[1], ux, -uy, aw, ah, LAYER_COTAS)
        _add_arrow(msp, p2[0], p2[1], -ux, uy, aw, ah, LAYER_COTAS)
    angle_deg = _normalize_dim_angle(dx, dy)
    mx, my = (ax1 + ax2) * 0.5, (ay1 + ay2) * 0.5
    rad = math.radians(angle_deg)
    txt_off = cfg.dim_text_mm * 0.88
    lx, ly = mx + math.sin(rad) * txt_off, my - math.cos(rad) * txt_off
    tpt = _canvas_to_dxf(lx, ly, layout, tile)
    txt = cd.label.strip() if cd.label.strip() else format_dim_value(cd.dist_mm, u, decimals=dec)
    tol = (getattr(cd, "tolerance", "") or "").strip()
    if tol:
        txt = f"{txt} {tol}"
    _add_text(msp, tpt[0], tpt[1], txt, cfg.dim_text_mm, LAYER_COTAS, rotation=-angle_deg)


def _emit_bom_table(
    msp,
    x: float,
    y: float,
    w: float,
    entries: List[object],
    paper_h: float,
    n_cols: int,
    rows_per_col: int,
    hdr_h: float,
    row_h: float,
    col_gap: float = 2.5,
    tr: Optional[Dict[str, str]] = None,
) -> None:
    if not entries or w <= 5.0:
        return
    if tr is None:
        tr = bp_i18n(None)
    n_cols = max(1, int(n_cols))
    rows_per_col = max(1, int(rows_per_col))
    cap = n_cols * rows_per_col
    extra = max(0, len(entries) - cap)
    col_w = w if n_cols == 1 else (w - col_gap * (n_cols - 1)) / n_cols
    f_hdr = 2.0 if hdr_h >= 5.2 else 1.75
    f_row = 1.9 if row_h >= 4.2 else (1.7 if row_h >= 3.8 else 1.55)
    f_sub = max(1.45, f_row - 0.05)

    max_col_h = 0.0
    for ci in range(n_cols):
        start_i = ci * rows_per_col
        col_entries = entries[start_i : start_i + rows_per_col]
        if not col_entries:
            continue
        cx0 = x + ci * (col_w + col_gap)
        col_h = hdr_h + len(col_entries) * row_h
        max_col_h = max(max_col_h, col_h)
        c1, c2, c3 = cx0 + col_w * 0.12, cx0 + col_w * 0.62, cx0 + col_w * 0.86

        _add_rect(msp, cx0, y, col_w, col_h, paper_h, LAYER_ROTULO)
        msp.add_line(_sheet_to_dxf(cx0, y + hdr_h, paper_h), _sheet_to_dxf(cx0 + col_w, y + hdr_h, paper_h), dxfattribs={"layer": LAYER_ROTULO})
        for cx_v in (c1, c2, c3):
            msp.add_line(_sheet_to_dxf(cx_v, y, paper_h), _sheet_to_dxf(cx_v, y + col_h, paper_h), dxfattribs={"layer": LAYER_ROTULO})

        y_h = paper_h - (y + hdr_h * 0.5)
        _add_text(msp, (cx0 + c1) * 0.5, y_h, tr["bom_no"], f_hdr, LAYER_ROTULO, max_width=(c1 - cx0) - 1.0)
        _add_text(msp, c1 + 1.2, y_h, tr["bom_desc"], f_hdr, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=(c2 - c1) - 2.0)
        _add_text(msp, c2 + 1.2, y_h, tr["bom_mat"], f_hdr, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=(c3 - c2) - 2.0)
        _add_text(msp, (c3 + cx0 + col_w) * 0.5, y_h, tr["bom_qty"], f_hdr, LAYER_ROTULO, max_width=(cx0 + col_w - c3) - 1.0)

        for ri, e in enumerate(col_entries):
            ry = y + hdr_h + ri * row_h
            if ri > 0:
                msp.add_line(_sheet_to_dxf(cx0, ry, paper_h), _sheet_to_dxf(cx0 + col_w, ry, paper_h), dxfattribs={"layer": LAYER_ROTULO})
            y_r = paper_h - (ry + row_h * 0.5)
            _add_text(msp, (cx0 + c1) * 0.5, y_r, str(getattr(e, "item_no", start_i + ri + 1)), f_row, LAYER_ROTULO, max_width=(c1 - cx0) - 1.0)
            _add_text(msp, c1 + 1.2, y_r, str(getattr(e, "name", "") or tr["bom_part_fallback"]), f_row, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=(c2 - c1) - 2.0)
            _add_text(msp, c2 + 1.2, y_r, str(getattr(e, "material", "") or "-"), f_sub, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=(c3 - c2) - 2.0)
            _add_text(msp, (c3 + cx0 + col_w) * 0.5, y_r, str(getattr(e, "quantity", 1)), f_row, LAYER_ROTULO, max_width=(cx0 + col_w - c3) - 1.0)

    if extra > 0:
        fy = y + max_col_h
        _add_rect(msp, x, fy, w, 4.2, paper_h, LAYER_ROTULO)
        _add_text(msp, x + 2.0, paper_h - (fy + 2.1), f"... +{extra} item(s) adicionales", 1.7, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=w - 4.0)


def _emit_title_block(
    msp,
    x: float,
    y: float,
    w: float,
    h: float,
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    model_name: str,
) -> None:
    ph = layout.paper_h
    tb = cfg.title_block
    tr = bp_i18n(cfg)
    lang = getattr(cfg, "lang", "es")
    title_str = tb.title.strip() or os.path.splitext(model_name)[0]
    date_str = tb.date_str.strip() or datetime.date.today().strftime("%d/%m/%Y")
    s_txt = "1:1" if abs(layout.effective_scale - 1.0) < 1e-3 else f"{layout.effective_scale:.2f}:1"
    std_txt = "ISO" if cfg.standard.upper() == "ISO" else "ANSI"
    mx, my, mz = layout.model_dims_mm
    total_sheets = len(layout.tiles)

    _add_rect(msp, x, y, w, h, ph, LAYER_ROTULO)

    if tb.style == "iram":
        banner_h = min(7.2, h * 0.33)
        y_mid = y + banner_h
        msp.add_line(_sheet_to_dxf(x, y_mid, ph), _sheet_to_dxf(x + w, y_mid, ph), dxfattribs={"layer": LAYER_ROTULO})
        header_str = localize_default_header(tb.header, lang)
        _add_text(msp, x + w * 0.5, ph - (y + banner_h * 0.5), header_str, 3.6, LAYER_ROTULO, max_width=w - 6.0)

        rem_h = h - banner_h
        row_h = rem_h / 3.0
        c1 = x + w * 0.36
        c2 = x + w * 0.70
        msp.add_line(_sheet_to_dxf(c1, y_mid, ph), _sheet_to_dxf(c1, y + h, ph), dxfattribs={"layer": LAYER_ROTULO})
        msp.add_line(_sheet_to_dxf(c2, y_mid, ph), _sheet_to_dxf(c2, y + h, ph), dxfattribs={"layer": LAYER_ROTULO})
        for i in (1, 2):
            ry = y_mid + i * row_h
            msp.add_line(_sheet_to_dxf(x, ry, ph), _sheet_to_dxf(c1, ry, ph), dxfattribs={"layer": LAYER_ROTULO})
            msp.add_line(_sheet_to_dxf(c2, ry, ph), _sheet_to_dxf(x + w, ry, ph), dxfattribs={"layer": LAYER_ROTULO})
        cy_split = y_mid + rem_h * 0.56
        msp.add_line(_sheet_to_dxf(c1, cy_split, ph), _sheet_to_dxf(c2, cy_split, ph), dxfattribs={"layer": LAYER_ROTULO})

        l_w = (c1 - x) - 3.6
        _add_text(msp, x + 2.0, ph - (y_mid + row_h * 0.5), f"{tr['author']}: {tb.author.strip()}", 2.0, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=l_w)
        _add_text(msp, x + 2.0, ph - (y_mid + row_h * 1.5), f"{tr['project']}: {tb.project.strip()}", 1.9, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=l_w)
        _add_text(msp, x + 2.0, ph - (y_mid + row_h * 2.5), f"{tr['date']}: {date_str}", 1.9, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=l_w)

        c_w = (c2 - c1) - 3.6
        _add_text(msp, (c1 + c2) * 0.5, ph - (y_mid + (cy_split - y_mid) * 0.5), title_str.upper(), 3.0, LAYER_ROTULO, max_width=c_w)
        _add_text(
            msp, (c1 + c2) * 0.5, ph - (cy_split + (y + h - cy_split) * 0.5),
            f"{tr['scale_short']} {s_txt} ({std_txt}) • {mx:.1f}x{my:.1f}x{mz:.1f} mm",
            1.85, LAYER_ROTULO, max_width=max(20.0, c_w - 4.0),
        )

        r_w = (x + w - c2) - 3.6
        lam_txt = localize_default_sheet_no(tb.sheet_no, lang) or (f"{tr['mosaic']} {layout.cols}x{layout.rows}" if total_sheets > 1 else tr["sheet_default"])
        _add_text(msp, c2 + 2.0, ph - (y_mid + row_h * 0.5), lam_txt, 2.0, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=r_w)
        _add_text(msp, c2 + 2.0, ph - (y_mid + row_h * 1.5), f"{tr['reviewer']}: {tb.reviewer.strip()}", 1.9, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=r_w)
        _add_text(msp, c2 + 2.0, ph - (y_mid + row_h * 2.5), f"{tr['material']}: {tb.material.strip()}", 1.9, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=r_w)
    else:
        c1, c2, c3 = x + w * 0.44, x + w * 0.68, x + w * 0.85
        for cx_v in (c1, c2, c3):
            msp.add_line(_sheet_to_dxf(cx_v, y, ph), _sheet_to_dxf(cx_v, y + h, ph), dxfattribs={"layer": LAYER_ROTULO})
        paper_lbl = "Letter" if (lang == "en" and cfg.paper_size == "Carta") else ("Legal" if (lang == "en" and cfg.paper_size == "Oficio") else ("Tabloid" if (lang == "en" and cfg.paper_size == "Tabloide") else cfg.paper_size))
        _add_text(msp, x + 2.5, ph - (y + 4.5), title_str, 2.7, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=w * 0.41)
        _add_text(msp, x + 2.5, ph - (y + 10.2), f"Dims: {mx:.2f} x {my:.2f} x {mz:.2f} mm", 1.9, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=w * 0.41)
        _add_text(msp, c1 + 2.0, ph - (y + 4.5), f"{tr['scale']}: {s_txt}", 2.3, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=w * 0.20)
        _add_text(msp, c1 + 2.0, ph - (y + 10.2), f"{tr['std_prefix']}: {std_txt}", 1.9, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=w * 0.20)
        _add_text(msp, c2 + 2.0, ph - (y + 4.5), f"{tr['paper']}: {paper_lbl}", 2.2, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=w * 0.15)
        _add_text(msp, c2 + 2.0, ph - (y + 10.2), f"{tr['date_short']}: {date_str}", 1.9, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=w * 0.15)
        sheet_lbl = localize_default_sheet_no(tb.sheet_no, lang)[:14] or (f"{tr['mosaic']} {layout.cols}x{layout.rows}" if total_sheets > 1 else tr["sheet_compact"])
        _add_text(msp, c3 + 2.0, ph - (y + 4.5), sheet_lbl, 2.2, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=w * 0.13)
        _add_text(msp, c3 + 2.0, ph - (y + 10.2), tr["dxf_scale_mm"], 1.85, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT, max_width=w * 0.13)


def _write_single_sheet_dxf(
    out_path: str,
    layout: BlueprintLayout,
    tile: SheetTile,
    cfg: BlueprintConfig,
    model_name: str,
    laser_only: bool = False,
) -> None:
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM
    doc.header["$MEASUREMENT"] = 1
    doc.header["$INSUNITS"] = 4  # Millimeters
    _setup_layers(doc, cfg)
    msp = doc.modelspace()

    if laser_only:
        for pv in layout.placed_views:
            _emit_placed_view(msp, pv, cfg, layout, tile, laser_only=True)
        doc.saveas(out_path)
        return

    pw, ph = layout.paper_w, layout.paper_h
    dx, dy, dw, dh = layout.draw_x, layout.draw_y, layout.draw_w, layout.draw_h

    # Sheet border & margin frame
    _add_rect(msp, 0.0, 0.0, pw, ph, ph, LAYER_ROTULO)
    _add_rect(msp, dx, dy, dw, dh, ph, LAYER_ROTULO)

    for pv in layout.placed_views:
        _emit_placed_view(msp, pv, cfg, layout, tile, laser_only=False)
    for cd in cfg.custom_dims:
        _emit_custom_dim(msp, cd, cfg, layout, tile)

    tr = bp_i18n(cfg)
    if cfg.show_calibration and tile.col == 0 and tile.row == 0:
        bx, by = dx + 3.0, dy + 3.0
        _add_rect(msp, bx, by, 50.0, 2.8, ph, LAYER_ROTULO)
        for i in range(1, 5):
            msp.add_line(_sheet_to_dxf(bx + i * 10.0, by, ph), _sheet_to_dxf(bx + i * 10.0, by + 2.8, ph), dxfattribs={"layer": LAYER_ROTULO})
        s_str = "1:1" if abs(layout.effective_scale - 1.0) < 1e-3 else f"{layout.effective_scale:.2f}:1"
        _add_text(msp, bx + 53.0, ph - (by + 1.4), tr["dxf_cal"].format(scale=s_str), 2.1, LAYER_ROTULO, align=TextEntityAlignment.MIDDLE_LEFT)

    if tile.col == 0 and tile.row == 0 and getattr(cfg, "show_bom", True) and getattr(cfg, "bom_entries", None):
        if getattr(cfg, "exploded_enabled", False) or any(pv.view.name == "exploded" for pv in layout.placed_views):
            bom_w, _bom_h, n_cols, rows_pc, hdr_h, row_h = bom_table_metrics(cfg, dw, draw_h=dh)
            if bom_w > 0.0:
                bom_y = dy + (10.0 if cfg.show_calibration else 3.0)
                _emit_bom_table(msp, dx + 3.0, bom_y, bom_w, cfg.bom_entries, ph, n_cols, rows_pc, hdr_h, row_h, tr=tr)

    if not layout.is_mosaic:
        _emit_title_block(msp, dx, dy + dh, dw, layout.title_h, layout, cfg, model_name)
    elif tile.col == layout.cols - 1 and tile.row == layout.rows - 1:
        safe_left = dx + (cfg.overlap_mm * 0.5 + 3.0 if tile.has_left else 0.0)
        tb_w = min(185.0, (dx + dw) - safe_left)
        _emit_title_block(msp, dx + dw - tb_w, dy + dh - layout.title_h, tb_w, layout.title_h, layout, cfg, model_name)

    doc.saveas(out_path)


def export_dxf(
    filepath: str,
    layout: BlueprintLayout,
    cfg: BlueprintConfig,
    model_name: str,
    extra_sheets: Optional[List[Tuple[BlueprintLayout, BlueprintConfig]]] = None,
    laser_only: bool = False,
) -> List[str]:
    """Export one or more 1:1 layered DXF files and return the list of written paths."""
    base, ext = os.path.splitext(filepath)
    if ext.lower() != ".dxf":
        base = filepath
        filepath = f"{filepath}.dxf"

    sheets: List[Tuple[BlueprintLayout, BlueprintConfig, str]] = []
    if extra_sheets and not laser_only:
        sheets.append((layout, cfg, "Plano"))
        for i, (el, ec) in enumerate(extra_sheets):
            sheets.append((el, ec, "Ensamble" if i == 0 else f"Hoja{i + 2}"))
    else:
        sheets.append((layout, cfg, ""))

    total_tiles = sum(max(1, len(sh_lay.tiles)) for sh_lay, _, _ in sheets)
    saved: List[str] = []
    for sh_lay, sh_cfg, sh_tag in sheets:
        tiles = sh_lay.tiles or [
            SheetTile(col=0, row=0, code="A1", index=1, origin_x=0.0, origin_y=0.0, has_left=False, has_right=False, has_top=False, has_bottom=False)
        ]
        for tile in tiles:
            if total_tiles == 1:
                out_p = filepath
            elif sh_tag and len(tiles) == 1:
                out_p = f"{base}_{sh_tag}.dxf"
            elif sh_tag:
                out_p = f"{base}_{sh_tag}_{tile.code}.dxf"
            else:
                out_p = f"{base}_{tile.code}.dxf"
            _write_single_sheet_dxf(out_p, sh_lay, tile, sh_cfg, model_name, laser_only=laser_only)
            saved.append(out_p)
    return saved

"""
canvas.py — High-FPS interactive blueprint preview canvas, snapping, Sims move-mode, and HUD.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from PySide6.QtCore import QPointF, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QFont,
    QLinearGradient,
    QPainter,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import QMenu, QWidget

from engine import fit_and_validate_circle
from layout import (
    BlueprintConfig,
    BlueprintLayout,
    CustomDimension,
    ORTHO_VIEWS,
    PlacedView,
    SECONDARY_VIEWS,
    format_dim_value,
    solve_view_move,
    validate_view_placement,
    view_clearance_rect,
)
from renderer import compute_exploded_balloons, render_sheet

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
    balloon_offset_committed = Signal(int, float, float)  # (item_no, dx_mm, dy_mm)
    balloon_offset_reset_requested = Signal(int)       # item_no (-1 = reset all)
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
        self.angle_mode: bool = False
        self.note_mode: bool = False
        self.pcd_mode: bool = False
        self.roughness_mode: bool = False
        self.detail_mode: bool = False
        self.move_views_mode: bool = False
        self._pcd_c_canvas: Optional[Tuple[float, float]] = None
        self._pcd_r_canvas: float = 0.0
        self._pcd_n_holes: int = 0
        self._pcd_cur_canvas: Optional[Tuple[float, float]] = None
        self._rough_p1_canvas: Optional[Tuple[float, float]] = None
        self._detail_c_canvas: Optional[Tuple[float, float]] = None
        self._detail_r_canvas: float = 0.0
        self._detail_cur_canvas: Optional[Tuple[float, float]] = None

        # Sims-style interactive view repositioning + multi-select + auto-reflow state
        self._hover_move_key: str = ""
        self._selected_move_keys: List[str] = []
        self._drag_move_keys: List[str] = []
        self._drag_move_start_canvas: Optional[Tuple[float, float]] = None
        self._drag_move_delta: Tuple[float, float] = (0.0, 0.0)
        self._drag_move_valid: bool = True
        self._drag_move_reason: str = ""
        self._drag_move_solution: Dict[str, Tuple[float, float]] = {}
        self._move_snap_guides: List[Tuple[str, float]] = []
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

        # Modern frosted-glass loading overlay state (blocks accidental clicks while loading)
        self._loading_active: bool = False
        self._loading_msg: str = ""
        self._loading_pct: int = -1
        self._loading_angle: float = 0.0
        self._loading_timer = QTimer(self)
        self._loading_timer.setInterval(33)
        self._loading_timer.timeout.connect(self._tick_loading_spinner)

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
        # Direct drag-repositioning of exploded assembly balloons
        self._hover_balloon_item: Optional[int] = None
        self._drag_balloon_item: Optional[int] = None
        self._drag_balloon_start_canvas: Optional[Tuple[float, float]] = None
        self._drag_balloon_orig_offset: Tuple[float, float] = (0.0, 0.0)
        self._drag_balloon_moved: bool = False
        self._snap_pts: Optional[np.ndarray] = None       # (N, 2) edge/vertex snap points in canvas mm
        self._snap_segs: Optional[np.ndarray] = None      # (K, 4) [x1, y1, x2, y2] edge segments in canvas mm
        self._snap_centers: Optional[np.ndarray] = None   # (M, 2) circle/hole center snap points in canvas mm
        self._snap_circles: Optional[np.ndarray] = None   # (C, 7) [cx, cy, r_canvas, is_full, is_hidden, a_start, a_sweep]
        self._hover_circle: Optional[Tuple[float, float, float, bool]] = None
        self._hover_arc: Optional[Tuple[float, float]] = None
        self._radial_active: Optional[Tuple[float, float, float, str]] = None  # (cx, cy, r_canvas, "diameter"|"radius")
        self._radial_cur_canvas: Optional[Tuple[float, float]] = None
        # Interactive 4-click angular dimension & 2-click leader note state
        self._ang_v_canvas: Optional[Tuple[float, float]] = None
        self._ang_p1_canvas: Optional[Tuple[float, float]] = None
        self._ang_p2_canvas: Optional[Tuple[float, float]] = None
        self._ang_cur_canvas: Optional[Tuple[float, float]] = None
        self._note_p1_canvas: Optional[Tuple[float, float]] = None
        self._note_cur_canvas: Optional[Tuple[float, float]] = None
        self._active_snap_screen: Optional[QPointF] = None
        self._active_snap_kind: str = ""                  # "center", "vertex", or "edge"
        self._snap_dirty: bool = False
        self._drop_hover: bool = False

        self._hover_sheet_info: str = "Hoja: —"
        self._hover_global_info: str = "Global: —"
        self._hover_rel_info: str = "Relativa: —"
        # v2.2.0 precision helpers: Alt 5x fine movement + Acotar infinite crosshair + Detalle Ctrl override
        self._alt_fine_anchor_raw: Optional[Tuple[float, float]] = None
        self._alt_fine_anchor_out: Optional[Tuple[float, float]] = None
        self._last_fine_out: Optional[Tuple[float, float]] = None
        self._alt_fine_active: bool = False
        self._meas_hover_screen: Optional[QPointF] = None
        self._bound_snap_v: Optional[Tuple[float, str]] = None
        self._bound_snap_h: Optional[Tuple[float, str]] = None
        self._detail_ctrl_held: bool = False

    def _reset_measure_clicks(self):
        self._meas_p1_canvas = None
        self._meas_p1_screen = None
        self._meas_p2_canvas = None
        self._meas_p2_screen = None
        self._meas_offset_mm = 0.0
        self._meas_cur_canvas = None
        self._meas_cur_screen = None
        self._ang_v_canvas = None
        self._ang_p1_canvas = None
        self._ang_p2_canvas = None
        self._ang_cur_canvas = None
        self._note_p1_canvas = None
        self._note_cur_canvas = None
        self._pcd_c_canvas = None
        self._pcd_r_canvas = 0.0
        self._pcd_n_holes = 0
        self._pcd_cur_canvas = None
        self._rough_p1_canvas = None
        self._detail_c_canvas = None
        self._detail_r_canvas = 0.0
        self._detail_cur_canvas = None
        self._alt_fine_anchor_raw = None
        self._alt_fine_anchor_out = None
        self._alt_fine_active = False
        self._meas_hover_screen = None
        self._bound_snap_v = None
        self._bound_snap_h = None
        self._detail_ctrl_held = False

    def _apply_bound_snap(
        self,
        gx: float,
        gy: float,
        shift_held: bool = False,
        alt_held: bool = False,
        osnap_kind: str = "",
    ) -> Tuple[float, float, Optional[Tuple[float, str]], Optional[Tuple[float, str]]]:
        """Magnetically snap Acotar crosshair to any view's exact outer model bounds (X/Y)."""
        if alt_held or osnap_kind or self.layout_data is None or not self.layout_data.placed_views:
            return gx, gy, None, None

        lock_axis = ""
        if shift_held and self._meas_p1_canvas is not None:
            x1, y1 = self._meas_p1_canvas
            lock_axis = "h" if abs(gx - x1) >= abs(gy - y1) else "v"

        tol_mm = max(1.0, 9.0 / max(self.zoom, 0.25))
        best_v: Optional[Tuple[float, float, str]] = None  # (dist, x_mm, label)
        best_h: Optional[Tuple[float, float, str]] = None  # (dist, y_mm, label)

        for pv in self.layout_data.placed_views:
            if lock_axis != "v":
                for bx, lbl in ((pv.x, "Límite izq."), (pv.x + pv.w, "Límite der.")):
                    d = abs(gx - bx)
                    if d <= tol_mm and (best_v is None or d < best_v[0]):
                        best_v = (d, float(bx), lbl)
            if lock_axis != "h":
                for by, lbl in ((pv.y, "Límite sup."), (pv.y + pv.h, "Límite inf.")):
                    d = abs(gy - by)
                    if d <= tol_mm and (best_h is None or d < best_h[0]):
                        best_h = (d, float(by), lbl)

        out_x = best_v[1] if best_v is not None else gx
        out_y = best_h[1] if best_h is not None else gy
        bv = (best_v[1], best_v[2]) if best_v is not None else None
        bh = (best_h[1], best_h[2]) if best_h is not None else None
        return out_x, out_y, bv, bh

    def _apply_alt_fine(
        self,
        pt: Tuple[float, float],
        alt_held: bool,
        factor: float = 0.20,
    ) -> Tuple[float, float]:
        """Hold Alt for 5x slower micro-precision cursor movement (zero jump on engage)."""
        if alt_held:
            if not self._alt_fine_active or self._alt_fine_anchor_raw is None or self._alt_fine_anchor_out is None:
                self._alt_fine_anchor_raw = (float(pt[0]), float(pt[1]))
                self._alt_fine_anchor_out = (
                    self._last_fine_out if self._last_fine_out is not None else (float(pt[0]), float(pt[1]))
                )
                self._alt_fine_active = True
            rx, ry = self._alt_fine_anchor_raw
            ox, oy = self._alt_fine_anchor_out
            out = (ox + (pt[0] - rx) * factor, oy + (pt[1] - ry) * factor)
            self._last_fine_out = out
            return out
        self._alt_fine_active = False
        self._alt_fine_anchor_raw = None
        self._alt_fine_anchor_out = None
        self._last_fine_out = (float(pt[0]), float(pt[1]))
        return pt

    def _any_draw_mode(self) -> bool:
        return (
            self.measure_mode or self.radial_mode or self.angle_mode
            or self.note_mode or self.pcd_mode or self.roughness_mode or self.detail_mode
        )

    def _clear_balloon_hover_drag(self):
        self._hover_balloon_item = None
        self._drag_balloon_item = None
        self._drag_balloon_start_canvas = None
        self._drag_balloon_moved = False

    def _clear_move_selection(self):
        self.move_views_mode = False
        self._selected_move_keys = []
        self._drag_move_keys = []
        self._drag_move_solution = {}
        self._marquee_start = None
        self._marquee_cur = None
        self._hover_move_key = ""

    def cancel_active_measurement(self) -> bool:
        """Cancel an in-progress linear, Ø/R, angular, or note measurement without exiting the tool."""
        had_active = (
            (self._meas_p1_canvas is not None)
            or (self._radial_active is not None)
            or (self._ang_v_canvas is not None)
            or (self._note_p1_canvas is not None)
            or (self._pcd_c_canvas is not None)
        )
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
            self.angle_mode = False
            self.note_mode = False
            self.pcd_mode = False
            self._clear_move_selection()
            self._radial_active = None
            self._hover_circle = None
            self._hover_arc = None
            self._clear_balloon_hover_drag()
            self._ensure_snap_cache()
        self._reset_measure_clicks()
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if self._any_draw_mode() else Qt.ArrowCursor)
        self.update()

    def set_radial_mode(self, enabled: bool):
        self.radial_mode = enabled
        if enabled:
            self.measure_mode = False
            self.angle_mode = False
            self.note_mode = False
            self.pcd_mode = False
            self._clear_move_selection()
            self._reset_measure_clicks()
            self._clear_balloon_hover_drag()
            self._ensure_snap_cache()
        self._radial_active = None
        self._hover_circle = None
        self._hover_arc = None
        self._radial_cur_canvas = None
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if self._any_draw_mode() else Qt.ArrowCursor)
        self.update()

    def set_angle_mode(self, enabled: bool):
        self.angle_mode = enabled
        if enabled:
            self.measure_mode = False
            self.radial_mode = False
            self.note_mode = False
            self.pcd_mode = False
            self._clear_move_selection()
            self._radial_active = None
            self._hover_circle = None
            self._hover_arc = None
            self._clear_balloon_hover_drag()
            self._ensure_snap_cache()
        self._reset_measure_clicks()
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if self._any_draw_mode() else Qt.ArrowCursor)
        self.update()

    def set_note_mode(self, enabled: bool):
        self.note_mode = enabled
        if enabled:
            self.measure_mode = False
            self.radial_mode = False
            self.angle_mode = False
            self.pcd_mode = False
            self._clear_move_selection()
            self._radial_active = None
            self._hover_circle = None
            self._hover_arc = None
            self._clear_balloon_hover_drag()
            self._ensure_snap_cache()
        self._reset_measure_clicks()
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if self._any_draw_mode() else Qt.ArrowCursor)
        self.update()

    def set_pcd_mode(self, enabled: bool):
        self.pcd_mode = enabled
        if enabled:
            self.measure_mode = False
            self.radial_mode = False
            self.angle_mode = False
            self.note_mode = False
            self.roughness_mode = False
            self.detail_mode = False
            self._clear_move_selection()
            self._radial_active = None
            self._hover_circle = None
            self._hover_arc = None
            self._clear_balloon_hover_drag()
            self._ensure_snap_cache()
        self._reset_measure_clicks()
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if self._any_draw_mode() else Qt.ArrowCursor)
        self.update()

    def set_roughness_mode(self, enabled: bool):
        self.roughness_mode = enabled
        if enabled:
            self.measure_mode = False
            self.radial_mode = False
            self.angle_mode = False
            self.note_mode = False
            self.pcd_mode = False
            self.detail_mode = False
            self._clear_move_selection()
            self._radial_active = None
            self._hover_circle = None
            self._hover_arc = None
            self._clear_balloon_hover_drag()
            self._ensure_snap_cache()
        self._reset_measure_clicks()
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if self._any_draw_mode() else Qt.ArrowCursor)
        self.update()

    def _validate_detail_destination(self, dx: float, dy: float, r_dst: float) -> Tuple[bool, str]:
        """Sims-style validator for Detail View circle placement: keeps clear of margins, 50mm bar, and all views."""
        lay = self.layout_data
        if lay is None:
            return False, "Sin plano activo"
        usable_h = (lay.canvas_h - lay.title_h) if lay.is_mosaic else lay.canvas_h
        if dx - r_dst < 1.5 or dx + r_dst > lay.canvas_w - 1.5 or dy - r_dst < 1.5 or dy + r_dst + 5.5 > usable_h - 1.0:
            return False, "Fuera de los márgenes o invade el rótulo"
        if self.config.show_calibration:
            cx = max(2.5, min(dx, 125.0))
            cy = max(2.0, min(dy, 7.6))
            if math.hypot(dx - cx, dy - cy) < r_dst + 1.0:
                return False, "Pisa la barra de calibración (50 mm)"
        for pv in lay.placed_views:
            rx0, ry0, rx1, ry1 = view_clearance_rect(pv, self.config, self.config.custom_dims)
            cx = max(rx0, min(dx, rx1))
            cy = max(ry0, min(dy, ry1))
            if math.hypot(dx - cx, dy - cy) < r_dst + 1.5:
                return False, f"Se superpone con {pv.view.label}"
        return True, ""

    def set_detail_mode(self, enabled: bool):
        self.detail_mode = enabled
        if enabled:
            self.measure_mode = False
            self.radial_mode = False
            self.angle_mode = False
            self.note_mode = False
            self.pcd_mode = False
            self.roughness_mode = False
            self._clear_move_selection()
            self._radial_active = None
            self._hover_circle = None
            self._hover_arc = None
            self._clear_balloon_hover_drag()
            self._ensure_snap_cache()
        self._reset_measure_clicks()
        self._active_snap_screen = None
        self._active_snap_kind = ""
        self.setCursor(Qt.CrossCursor if self._any_draw_mode() else Qt.ArrowCursor)
        self.update()

    def _count_pcd_holes(self, cx: float, cy: float, r_canvas: float) -> int:
        """Count distinct detected circle centers in the same view lying on radius r_canvas around (cx, cy)."""
        if self.layout_data is None or r_canvas < 0.5:
            return 0
        sc = max(self.layout_data.effective_scale, 1e-6)
        tol = max(0.55 * sc, 0.35)
        found: List[Tuple[float, float]] = []
        for pv in self.layout_data.placed_views:
            if not (pv.x - 10.0 <= cx <= pv.x + pv.w + 10.0 and pv.y - 10.0 <= cy <= pv.y + pv.h + 10.0):
                continue
            v = pv.view
            for item in getattr(v, "detected_circles", []) or []:
                mcx, mcy, _mr = float(item[0]), float(item[1]), float(item[2])
                hx = pv.x + (mcx - v.xmin) * sc
                hy = pv.y + (v.ymax - mcy) * sc
                if abs(math.hypot(hx - cx, hy - cy) - r_canvas) <= tol:
                    if not any(math.hypot(hx - ox, hy - oy) <= tol for ox, oy in found):
                        found.append((hx, hy))
        return len(found)

    def set_move_views_mode(self, enabled: bool):
        self.move_views_mode = enabled
        if enabled:
            self.measure_mode = False
            self.radial_mode = False
            self.angle_mode = False
            self.note_mode = False
            self.pcd_mode = False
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
        self._clear_balloon_hover_drag()
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def cancel_active_move_drag(self) -> bool:
        if self._drag_move_keys or self._marquee_start is not None:
            self._drag_move_keys = []
            self._drag_move_start_canvas = None
            self._drag_move_delta = (0.0, 0.0)
            self._drag_move_solution = {}
            self._move_snap_guides = []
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
            self.setCursor(Qt.CrossCursor if self._any_draw_mode() else Qt.ArrowCursor)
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

    def _screen_to_canvas_mm_any(self, pos: QPointF) -> Optional[Tuple[float, float]]:
        """Map screen pixel coords to virtual poster canvas mm even slightly outside sheet borders."""
        pt = self._screen_to_canvas_mm(pos)
        if pt is not None:
            return pt
        if not self.layout_data or not self.layout_data.tiles:
            return None
        z = max(self.zoom, 1e-6)
        sx = (pos.x() - self.pan_x) / z
        sy = (pos.y() - self.pan_y) / z
        lay = self.layout_data
        if self.mosaic_mode:
            gap = 12.0
            pw, ph = lay.paper_w, lay.paper_h
            col_i = max(0, min(lay.cols - 1, int(sx // (pw + gap))))
            row_i = max(0, min(lay.rows - 1, int(sy // (ph + gap))))
            t_hit = lay.tiles[row_i * lay.cols + col_i]
            return (
                sx - col_i * (pw + gap) - lay.draw_x + t_hit.origin_x,
                sy - row_i * (ph + gap) - lay.draw_y + t_hit.origin_y,
            )
        t_hit = lay.tiles[self.current_page]
        return (sx - lay.draw_x + t_hit.origin_x, sy - lay.draw_y + t_hit.origin_y)

    def _get_exploded_balloons(self) -> List[Tuple[int, float, float, float, float, float, float]]:
        if self.layout_data is None or not getattr(self.config, "show_balloons", True):
            return []
        for pv in self.layout_data.placed_views:
            if pv.view.name == "exploded" and getattr(pv.view, "part_anchors", None):
                return compute_exploded_balloons(pv, self.config, layout=self.layout_data)
        return []

    def _hit_test_balloon(self, pos: QPointF) -> Optional[Tuple[int, float, float, float]]:
        """Return (item_no, bx_mm, by_mm, r_b_mm) if cursor hits an exploded balloon in normal mode."""
        if self.layout_data is None or self.move_views_mode or self._any_draw_mode():
            return None
        balloons = self._get_exploded_balloons()
        if not balloons:
            return None
        best: Optional[Tuple[int, float, float, float]] = None
        best_d2 = 1e18
        for item_no, _ax, _ay, bx, by, r_b, _fh in balloons:
            sp = self._canvas_mm_to_screen(bx, by)
            if sp is None:
                continue
            hit_r = max(11.0, r_b * self.zoom + 3.0)
            d2 = (sp.x() - pos.x()) ** 2 + (sp.y() - pos.y()) ** 2
            if d2 <= hit_r * hit_r and d2 < best_d2:
                best_d2 = d2
                best = (item_no, bx, by, r_b)
        return best

    def _compute_perp_offset(self, x1: float, y1: float, x2: float, y2: float, mx: float, my: float) -> float:
        dx, dy = x2 - x1, y2 - y1
        L = math.hypot(dx, dy)
        if L < 1e-6:
            return 0.0
        nx, ny = -dy / L, dx / L
        return (mx - x1) * nx + (my - y1) * ny

    @staticmethod
    def _compute_angle_deg(vx: float, vy: float, x1: float, y1: float, x2: float, y2: float) -> float:
        dx1, dy1 = x1 - vx, y1 - vy
        dx2, dy2 = x2 - vx, y2 - vy
        l1, l2 = math.hypot(dx1, dy1), math.hypot(dx2, dy2)
        if l1 < 1e-6 or l2 < 1e-6:
            return 0.0
        dot = max(-1.0, min(1.0, (dx1 * dx2 + dy1 * dy2) / (l1 * l2)))
        return math.degrees(math.acos(dot))

    @staticmethod
    def _angle_bisector_sign(
        vx: float, vy: float, p1x: float, p1y: float, p2x: float, p2y: float, mx: float, my: float
    ) -> float:
        dx1, dy1 = p1x - vx, p1y - vy
        dx2, dy2 = p2x - vx, p2y - vy
        l1, l2 = math.hypot(dx1, dy1), math.hypot(dx2, dy2)
        u1x, u1y = (dx1 / l1, dy1 / l1) if l1 > 1e-6 else (1.0, 0.0)
        u2x, u2y = (dx2 / l2, dy2 / l2) if l2 > 1e-6 else (0.0, -1.0)
        bx, by = u1x + u2x, u1y + u2y
        bn = math.hypot(bx, by)
        if bn < 1e-4:
            bx, by = -u1y, u1x
        return -1.0 if ((mx - vx) * bx + (my - vy) * by) < 0.0 else 1.0

    @staticmethod
    def _angle_arc_mid(cd: CustomDimension) -> Tuple[float, float]:
        vx, vy = cd.x1, cd.y1
        dx1, dy1 = cd.x2 - vx, cd.y2 - vy
        dx2, dy2 = cd.x3 - vx, cd.y3 - vy
        l1, l2 = math.hypot(dx1, dy1), math.hypot(dx2, dy2)
        u1x, u1y = (dx1 / l1, dy1 / l1) if l1 > 1e-6 else (1.0, 0.0)
        u2x, u2y = (dx2 / l2, dy2 / l2) if l2 > 1e-6 else (0.0, -1.0)
        sgn = -1.0 if float(getattr(cd, "offset_mm", 0.0)) < 0.0 else 1.0
        mx, my = sgn * (u1x + u2x), sgn * (u1y + u2y)
        mn = math.hypot(mx, my)
        umx, umy = (mx / mn, my / mn) if mn > 1e-4 else (-sgn * u1y, sgn * u1x)
        r = max(4.0, float(getattr(cd, "radius_mm", 0.0) or 12.0))
        return (vx + umx * r, vy + umy * r)

    def _dim_handle_points_canvas(self, cd: CustomDimension) -> Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float]]:
        k = getattr(cd, "kind", "linear")
        if k in ("diameter", "radius", "pcd", "note"):
            return (cd.x1, cd.y1), (cd.x2, cd.y2), (cd.x2, cd.y2)
        if k == "angle":
            return (cd.x1, cd.y1), (cd.x2, cd.y2), self._angle_arc_mid(cd)
        dx, dy = cd.x2 - cd.x1, cd.y2 - cd.y1
        L = math.hypot(dx, dy)
        nx, ny = (-dy / L, dx / L) if L > 1e-6 else (0.0, 0.0)
        off = float(getattr(cd, "offset_mm", 0.0))
        ax1, ay1 = cd.x1 + nx * off, cd.y1 + ny * off
        ax2, ay2 = cd.x2 + nx * off, cd.y2 + ny * off
        return (cd.x1, cd.y1), (cd.x2, cd.y2), (0.5 * (ax1 + ax2), 0.5 * (ay1 + ay2))

    def _dim_handles_list(self, cd: CustomDimension) -> Tuple[Tuple[str, Tuple[float, float]], ...]:
        k = getattr(cd, "kind", "linear")
        p1, p2, pmid = self._dim_handle_points_canvas(cd)
        if k in ("diameter", "radius", "pcd"):
            return (("off", pmid),)
        if k in ("note", "roughness"):
            return (("p1", p1), ("p2", p2))
        if k == "detail":
            r_s = max(3.5, min(35.0, float(getattr(cd, "radius_mm", 0.0) or 10.0)))
            return (("p1", p1), ("p2", p2), ("off", (cd.x1 + r_s, cd.y1)))
        if k == "angle":
            return (("p1", p1), ("p2", p2), ("p3", (cd.x3, cd.y3)), ("off", pmid))
        return (("off", pmid), ("p1", p1), ("p2", p2))

    def _hit_test_dim_handle(self, pos: QPointF) -> Optional[Tuple[int, str]]:
        if not self.layout_data or not self.config.custom_dims:
            return None
        best = None
        best_d2 = 11.0 * 11.0  # 11 px hit radius
        for idx, cd in enumerate(self.config.custom_dims):
            if not cd.visible:
                continue
            for kind, (cx, cy) in self._dim_handles_list(cd):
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

        if self._loading_active:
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

        # Allow dragging existing dimension grips directly when NOT in a drawing tool
        # (so clicking an existing hole center/point while Acotar is active starts a new dim!).
        if (
            event.button() == Qt.LeftButton
            and not self._any_draw_mode()
            and self._meas_p1_canvas is None
            and self._radial_active is None
            and self._ang_v_canvas is None
            and self._note_p1_canvas is None
            and self.layout_data is not None
        ):
            hit = self._hit_test_dim_handle(event.position())
            if hit is not None:
                self._drag_dim_handle = hit
                self._drag_dim_moved = False
                self.measurement_drag_started.emit()
                self.setCursor(Qt.SizeAllCursor)
                return

        if (
            not self.move_views_mode
            and not self._any_draw_mode()
            and self.layout_data is not None
        ):
            bhit = self._hit_test_balloon(event.position())
            if bhit is not None:
                item_no = bhit[0]
                if event.button() == Qt.LeftButton:
                    pt = self._screen_to_canvas_mm_any(event.position())
                    if pt is not None:
                        if self.config.balloon_offsets is None:
                            self.config.balloon_offsets = {}
                        orig = (
                            self.config.balloon_offsets.get(item_no)
                            or self.config.balloon_offsets.get(str(item_no))
                            or (0.0, 0.0)
                        )
                        self._drag_balloon_item = item_no
                        self._drag_balloon_start_canvas = pt
                        self._drag_balloon_orig_offset = (float(orig[0]), float(orig[1]))
                        self._drag_balloon_moved = False
                        self._hover_balloon_item = item_no
                        self.setCursor(Qt.ClosedHandCursor)
                        self.update()
                        return
                elif event.button() == Qt.MiddleButton:
                    self.balloon_offset_reset_requested.emit(item_no)
                    return
                elif event.button() == Qt.RightButton:
                    cur_bo = getattr(self.config, "balloon_offsets", None) or {}
                    menu = QMenu(self)
                    act_one = menu.addAction(f"Restaurar globo Nº {item_no} a automático")
                    act_one.setEnabled((item_no in cur_bo) or (str(item_no) in cur_bo))
                    act_all = menu.addAction("Restaurar TODOS los globos a automático")
                    act_all.setEnabled(bool(cur_bo))
                    chosen = menu.exec(event.globalPosition().toPoint())
                    if chosen == act_one:
                        self.balloon_offset_reset_requested.emit(item_no)
                    elif chosen == act_all:
                        self.balloon_offset_reset_requested.emit(-1)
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
                alt_held = bool(event.modifiers() & Qt.AltModifier)
                pt = self._apply_alt_fine(pt, alt_held)
                shift_held = bool(event.modifiers() & Qt.ShiftModifier)
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)

                if self._meas_p1_canvas is None:
                    # Click 1: pick P1
                    sx, sy, sk = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    sx, sy, _bv, _bh = self._apply_bound_snap(sx, sy, shift_held=False, alt_held=alt_held, osnap_kind=sk)
                    s_scr = self._canvas_mm_to_screen(sx, sy) or event.position()
                    self._meas_p1_canvas = (sx, sy)
                    self._meas_p1_screen = s_scr
                    self._meas_cur_canvas = (sx, sy)
                    self._meas_cur_screen = s_scr
                    self.update()
                elif self._meas_p2_canvas is None:
                    # Click 2: pick P2 (then drag outward for Click 3!)
                    sx, sy, sk = self._apply_osnap(pt[0], pt[1], shift_held=shift_held, ctrl_held=ctrl_held)
                    sx, sy, _bv, _bh = self._apply_bound_snap(sx, sy, shift_held=shift_held, alt_held=alt_held, osnap_kind=sk)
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

        if self.pcd_mode and self.layout_data is not None:
            if event.button() == Qt.RightButton:
                self._reset_measure_clicks()
                self.update()
                return
            if event.button() == Qt.LeftButton:
                pt = self._screen_to_canvas_mm(event.position())
                if pt is None:
                    return
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                if self._pcd_c_canvas is None:
                    sx, sy, _ = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    self._pcd_c_canvas = (sx, sy)
                    self._pcd_r_canvas = 0.0
                    self._pcd_cur_canvas = (sx, sy)
                    self.update()
                elif self._pcd_r_canvas <= 0.0:
                    cx, cy = self._pcd_c_canvas
                    sx, sy, _ = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    r = math.hypot(sx - cx, sy - cy)
                    if r < 0.3:
                        return
                    self._pcd_r_canvas = r
                    self._pcd_n_holes = self._count_pcd_holes(cx, cy, r)
                    self._pcd_cur_canvas = pt
                    self.update()
                else:
                    cx, cy = self._pcd_c_canvas
                    r = self._pcd_r_canvas
                    sc = max(self.layout_data.effective_scale, 1e-6)
                    pcd_real_mm = (2.0 * r) / sc
                    vname = _find_view_for_point(self.layout_data, cx, cy)
                    cd = CustomDimension(
                        x1=cx,
                        y1=cy,
                        x2=pt[0],
                        y2=pt[1],
                        dist_mm=pcd_real_mm,
                        kind="pcd",
                        radius_mm=r,
                        view_name=vname,
                        x3=float(self._pcd_n_holes),
                    )
                    self.measurement_added.emit(cd)
                    self._reset_measure_clicks()
                    self.update()
                return

        if self.angle_mode and self.layout_data is not None:
            if event.button() == Qt.RightButton:
                self._reset_measure_clicks()
                self.update()
                return
            if event.button() == Qt.LeftButton:
                pt = self._screen_to_canvas_mm(event.position())
                if pt is None:
                    return
                alt_held = bool(event.modifiers() & Qt.AltModifier)
                pt = self._apply_alt_fine(pt, alt_held)
                shift_held = bool(event.modifiers() & Qt.ShiftModifier)
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                if self._ang_v_canvas is None:
                    sx, sy, _ = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    self._ang_v_canvas = (sx, sy)
                    self._ang_cur_canvas = (sx, sy)
                    self.update()
                elif self._ang_p1_canvas is None:
                    vx, vy = self._ang_v_canvas
                    self._meas_p1_canvas = (vx, vy)
                    sx, sy, _ = self._apply_osnap(pt[0], pt[1], shift_held=shift_held, ctrl_held=ctrl_held)
                    self._meas_p1_canvas = None
                    if math.hypot(sx - vx, sy - vy) < 0.2:
                        return
                    self._ang_p1_canvas = (sx, sy)
                    self._ang_cur_canvas = (sx, sy)
                    self.update()
                elif self._ang_p2_canvas is None:
                    vx, vy = self._ang_v_canvas
                    p1x, p1y = self._ang_p1_canvas
                    self._meas_p1_canvas = (vx, vy)
                    sx, sy, _ = self._apply_osnap(pt[0], pt[1], shift_held=shift_held, ctrl_held=ctrl_held)
                    self._meas_p1_canvas = None
                    if math.hypot(sx - vx, sy - vy) < 0.2:
                        return
                    ang_deg = self._compute_angle_deg(vx, vy, p1x, p1y, sx, sy)
                    if ang_deg < 0.2:
                        return
                    self._ang_p2_canvas = (sx, sy)
                    self._ang_cur_canvas = pt
                    self.update()
                else:
                    vx, vy = self._ang_v_canvas
                    p1x, p1y = self._ang_p1_canvas
                    p2x, p2y = self._ang_p2_canvas
                    ang_deg = self._compute_angle_deg(vx, vy, p1x, p1y, p2x, p2y)
                    if ang_deg >= 0.2:
                        r_arc = max(4.0, math.hypot(pt[0] - vx, pt[1] - vy))
                        sgn = self._angle_bisector_sign(vx, vy, p1x, p1y, p2x, p2y, pt[0], pt[1])
                        vname = _find_view_for_point(self.layout_data, vx, vy)
                        self.measurement_added.emit(
                            CustomDimension(
                                x1=vx, y1=vy, x2=p1x, y2=p1y,
                                x3=p2x, y3=p2y, dist_mm=ang_deg,
                                offset_mm=sgn, kind="angle", radius_mm=r_arc, view_name=vname,
                            )
                        )
                    self._reset_measure_clicks()
                    self.update()
                return

        if self.note_mode and self.layout_data is not None:
            if event.button() == Qt.RightButton:
                self._reset_measure_clicks()
                self.update()
                return
            if event.button() == Qt.LeftButton:
                pt = self._screen_to_canvas_mm(event.position())
                if pt is None:
                    return
                alt_held = bool(event.modifiers() & Qt.AltModifier)
                pt = self._apply_alt_fine(pt, alt_held)
                shift_held = bool(event.modifiers() & Qt.ShiftModifier)
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                if self._note_p1_canvas is None:
                    sx, sy, _ = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    self._note_p1_canvas = (sx, sy)
                    self._note_cur_canvas = (sx, sy)
                    self.update()
                else:
                    tx, ty = self._note_p1_canvas
                    ex, ey = pt[0], pt[1]
                    if shift_held:
                        if abs(ex - tx) >= abs(ey - ty):
                            ey = ty
                        else:
                            ex = tx
                    if math.hypot(ex - tx, ey - ty) < 0.5:
                        ex, ey = tx + 8.0, ty - 8.0
                    vname = _find_view_for_point(self.layout_data, tx, ty)
                    self._reset_measure_clicks()
                    self.update()
                    self.measurement_added.emit(
                        CustomDimension(
                            x1=tx, y1=ty, x2=ex, y2=ey,
                            dist_mm=0.0, kind="note", view_name=vname,
                        )
                    )
                return

        if self.roughness_mode and self.layout_data is not None:
            if event.button() == Qt.RightButton:
                self._reset_measure_clicks()
                self.update()
                return
            if event.button() == Qt.LeftButton:
                pt = self._screen_to_canvas_mm(event.position())
                if pt is None:
                    return
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                if self._rough_p1_canvas is None:
                    sx, sy, _ = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    self._rough_p1_canvas = (sx, sy)
                    self.update()
                else:
                    tx, ty = self._rough_p1_canvas
                    ex, ey = pt[0], pt[1]
                    vname = _find_view_for_point(self.layout_data, tx, ty)
                    self._reset_measure_clicks()
                    self.update()
                    self.measurement_added.emit(
                        CustomDimension(
                            x1=tx, y1=ty, x2=ex, y2=ey,
                            dist_mm=0.0, kind="roughness", view_name=vname,
                        )
                    )
                return

        if self.detail_mode and self.layout_data is not None:
            if event.button() == Qt.RightButton:
                self._reset_measure_clicks()
                self.update()
                return
            if event.button() == Qt.LeftButton:
                pt = self._screen_to_canvas_mm(event.position())
                if pt is None:
                    return
                if self._detail_c_canvas is None:
                    self._detail_c_canvas = (pt[0], pt[1])
                    self._detail_r_canvas = 0.0
                    self._detail_cur_canvas = (pt[0], pt[1])
                    self.update()
                elif self._detail_r_canvas <= 0.0:
                    cx, cy = self._detail_c_canvas
                    r = min(35.0, max(3.5, math.hypot(pt[0] - cx, pt[1] - cy)))
                    self._detail_r_canvas = r
                    self._detail_cur_canvas = (pt[0], pt[1])
                    self.update()
                else:
                    cx, cy = self._detail_c_canvas
                    r = self._detail_r_canvas
                    dx_d, dy_d = pt[0], pt[1]
                    ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                    max_r_dst = max(18.0, min(self.layout_data.draw_w, self.layout_data.draw_h) * 0.36)
                    r_dst = min(r * 2.0, max_r_dst)
                    if not ctrl_held:
                        ok_det, reason_det = self._validate_detail_destination(dx_d, dy_d, r_dst)
                        if not ok_det:
                            self.move_rejected.emit(reason_det)
                            return
                    vname = _find_view_for_point(self.layout_data, cx, cy)
                    self._reset_measure_clicks()
                    self.update()
                    self.measurement_added.emit(
                        CustomDimension(
                            x1=cx, y1=cy, x2=dx_d, y2=dy_d,
                            dist_mm=0.0, kind="detail", radius_mm=r,
                            detail_scale=2.0, view_name=vname,
                        )
                    )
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

    def _tick_loading_spinner(self):
        self._loading_angle = (self._loading_angle + 9.0) % 360.0
        self.update()

    def set_loading(self, active: bool, message: str = "", pct: int = -1):
        """Show/hide modern frosted-glass loading card over the canvas."""
        was_active = self._loading_active
        self._loading_active = bool(active)
        if active:
            if message:
                self._loading_msg = message
            elif not was_active:
                self._loading_msg = "Cargando modelo 3D..."
            self._loading_pct = int(pct)
            self._drop_hover = False
            self.setCursor(Qt.BusyCursor)
            if not self._loading_timer.isActive():
                self._loading_timer.start()
        else:
            self._loading_timer.stop()
            self._loading_pct = -1
            self.setCursor(Qt.ArrowCursor)
        self.update()

    def _draw_loading_overlay(self, p: QPainter):
        p.save()
        p.resetTransform()
        p.setRenderHint(QPainter.Antialiasing, True)

        # Frosted backdrop scrim
        scrim = QColor(241, 245, 249, 175) if self.light_ui else QColor(11, 16, 26, 150)
        p.fillRect(self.rect(), scrim)

        cw, ch = 350.0, 156.0
        cx = (self.width() - cw) * 0.5
        cy = (self.height() - ch) * 0.5
        card = QRectF(cx, cy, cw, ch)

        # Subtle drop shadow
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 45 if self.light_ui else 110))
        p.drawRoundedRect(card.translated(0.0, 6.0), 14, 14)

        # Card container matching HomeView palette
        card_bg = QColor("#ffffff") if self.light_ui else QColor("#161b24")
        card_bd = QColor("#3b82f6")
        card_bd.setAlpha(150)
        p.setBrush(card_bg)
        p.setPen(QPen(card_bd, 1.3))
        p.drawRoundedRect(card, 14, 14)

        # Rotating 270° spinner arc (34 px diameter)
        sp_d = 34.0
        sp_rect = QRectF(cx + (cw - sp_d) * 0.5, cy + 20.0, sp_d, sp_d)
        track_col = QColor(226, 232, 240) if self.light_ui else QColor("#283347")
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(track_col, 3.2))
        p.drawEllipse(sp_rect)
        pen_arc = QPen(QColor("#3b82f6"), 3.2, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen_arc)
        p.drawArc(sp_rect, int(round(-self._loading_angle * 16.0)), int(round(270.0 * 16.0)))

        # Status text
        fg = QColor("#152033") if self.light_ui else QColor("#e8eef8")
        p.setPen(fg)
        p.setFont(QFont("Segoe UI", 10, QFont.Bold))
        msg = self._loading_msg or "Cargando modelo 3D..."
        if len(msg) > 42:
            msg = msg[:40] + "…"
        p.drawText(QRectF(cx + 16.0, cy + 68.0, cw - 32.0, 22.0), Qt.AlignCenter, msg)

        # Sleek 6 px rounded progress bar
        bw = cw - 64.0
        bx = cx + 32.0
        by = cy + 99.0
        p.setPen(Qt.NoPen)
        p.setBrush(track_col)
        p.drawRoundedRect(QRectF(bx, by, bw, 6.0), 3.0, 3.0)
        p.setBrush(QColor("#3b82f6"))
        if 0 <= self._loading_pct <= 100:
            fw = max(6.0, bw * (self._loading_pct / 100.0))
            p.drawRoundedRect(QRectF(bx, by, fw, 6.0), 3.0, 3.0)
        else:
            pw = bw * 0.34
            t = (self._loading_angle % 360.0) / 360.0
            px = bx + (bw - pw) * (0.5 - 0.5 * math.cos(t * 2.0 * math.pi))
            p.drawRoundedRect(QRectF(px, by, pw, 6.0), 3.0, 3.0)

        # Muted Esc hint
        sub = QColor("#64748b") if self.light_ui else QColor("#8ea0bc")
        p.setPen(sub)
        p.setFont(QFont("Segoe UI", 8))
        p.drawText(QRectF(cx + 16.0, cy + 118.0, cw - 32.0, 18.0), Qt.AlignCenter, "Esc")
        p.restore()

    def mouseMoveEvent(self, event):
        if self._loading_active:
            return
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
            pt = self._screen_to_canvas_mm_any(pos)
            if pt is not None:
                alt_held = bool(event.modifiers() & Qt.AltModifier)
                pt = self._apply_alt_fine(pt, alt_held)
                ddx = pt[0] - self._drag_move_start_canvas[0]
                ddy = pt[1] - self._drag_move_start_canvas[1]
                if event.modifiers() & Qt.ShiftModifier:
                    if abs(ddx) >= abs(ddy):
                        ddy = 0.0
                    else:
                        ddx = 0.0
                if alt_held:
                    ddx = round(ddx, 1)
                    ddy = round(ddy, 1)
                else:
                    ddx = round(ddx * 2.0) * 0.5
                    ddy = round(ddy * 2.0) * 0.5
                # Photoshop-style magnetic centering guides (hold Ctrl to bypass snap)
                snap_guides: List[Tuple[str, float]] = []
                if not (event.modifiers() & Qt.ControlModifier):
                    drag_views = []
                    for uk in self._drag_move_keys:
                        if uk == "__ortho__":
                            drag_views.extend(pv for pv in self.layout_data.placed_views if pv.view.name in ORTHO_VIEWS)
                        else:
                            drag_views.extend(pv for pv in self.layout_data.placed_views if pv.view.name == uk)
                    if drag_views:
                        rects = [view_clearance_rect(pv, self.config, self.config.custom_dims) for pv in drag_views]
                        ux0 = min(r[0] for r in rects)
                        uy0 = min(r[1] for r in rects)
                        ux1 = max(r[2] for r in rects)
                        uy1 = max(r[3] for r in rects)
                        gcx = (ux0 + ux1) * 0.5 + ddx
                        gcy = (uy0 + uy1) * 0.5 + ddy
                        target_cx = self.layout_data.canvas_w * 0.5
                        usable_h = (
                            self.layout_data.canvas_h - self.layout_data.title_h
                            if self.layout_data.is_mosaic
                            else self.layout_data.canvas_h
                        )
                        target_cy = usable_h * 0.5
                        snap_tol = 2.0
                        if abs(ddx) > 2.5 and abs(gcx - target_cx) <= snap_tol:
                            ddx = round((ddx + (target_cx - gcx)) * 2.0) * 0.5
                            snap_guides.append(("v", target_cx))
                        if abs(ddy) > 2.5 and abs(gcy - target_cy) <= snap_tol:
                            ddy = round((ddy + (target_cy - gcy)) * 2.0) * 0.5
                            snap_guides.append(("h", target_cy))
                self._move_snap_guides = snap_guides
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
                alt_held = bool(event.modifiers() & Qt.AltModifier)
                pt = self._apply_alt_fine(pt, alt_held)
                cd = self.config.custom_dims[idx]
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                k = getattr(cd, "kind", "linear")
                if k in ("diameter", "radius", "pcd"):
                    cd.x2, cd.y2 = pt[0], pt[1]
                elif k in ("note", "roughness"):
                    if kind == "p1":
                        sx, sy, snap_k = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                        self._active_snap_kind = snap_k
                        self._active_snap_screen = (self._canvas_mm_to_screen(sx, sy) if snap_k else None)
                        cd.x1, cd.y1 = sx, sy
                    else:
                        cd.x2, cd.y2 = pt[0], pt[1]
                elif k == "detail":
                    if kind == "p1":
                        cd.x1, cd.y1 = pt[0], pt[1]
                    elif kind == "off":
                        new_r = max(3.5, min(35.0, math.hypot(pt[0] - cd.x1, pt[1] - cd.y1)))
                        zk = max(1.25, min(6.0, float(getattr(cd, "detail_scale", 2.0) or 2.0)))
                        max_r_dst = max(18.0, min(self.layout_data.draw_w, self.layout_data.draw_h) * 0.36)
                        r_dst = min(new_r * zk, max_r_dst)
                        ok_d = True if ctrl_held else self._validate_detail_destination(cd.x2, cd.y2, r_dst)[0]
                        if ok_d or new_r < float(getattr(cd, "radius_mm", 10.0)):
                            cd.radius_mm = new_r
                    else:
                        zk = max(1.25, min(6.0, float(getattr(cd, "detail_scale", 2.0) or 2.0)))
                        max_r_dst = max(18.0, min(self.layout_data.draw_w, self.layout_data.draw_h) * 0.36)
                        r_dst = min(max(3.5, min(35.0, float(getattr(cd, "radius_mm", 10.0)))) * zk, max_r_dst)
                        ok_d = True if ctrl_held else self._validate_detail_destination(pt[0], pt[1], r_dst)[0]
                        if ok_d:
                            cd.x2, cd.y2 = pt[0], pt[1]
                elif k == "angle":
                    if kind == "off":
                        cd.radius_mm = max(4.0, math.hypot(pt[0] - cd.x1, pt[1] - cd.y1))
                        cd.offset_mm = self._angle_bisector_sign(cd.x1, cd.y1, cd.x2, cd.y2, cd.x3, cd.y3, pt[0], pt[1])
                    else:
                        sx, sy, snap_k = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                        self._active_snap_kind = snap_k
                        self._active_snap_screen = (self._canvas_mm_to_screen(sx, sy) if snap_k else None)
                        if kind == "p1":
                            cd.x1, cd.y1 = sx, sy
                        elif kind == "p2":
                            cd.x2, cd.y2 = sx, sy
                        else:
                            cd.x3, cd.y3 = sx, sy
                        cd.dist_mm = self._compute_angle_deg(cd.x1, cd.y1, cd.x2, cd.y2, cd.x3, cd.y3)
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
        if self._drag_balloon_item is not None and self.layout_data is not None and self._drag_balloon_start_canvas is not None:
            pt = self._screen_to_canvas_mm_any(pos)
            if pt is not None:
                pt = self._apply_alt_fine(pt, bool(event.modifiers() & Qt.AltModifier))
                ddx = pt[0] - self._drag_balloon_start_canvas[0]
                ddy = pt[1] - self._drag_balloon_start_canvas[1]
                if event.modifiers() & Qt.ShiftModifier:
                    if abs(ddx) >= abs(ddy):
                        ddy = 0.0
                    else:
                        ddx = 0.0
                if self.config.balloon_offsets is None:
                    self.config.balloon_offsets = {}
                ox, oy = self._drag_balloon_orig_offset
                self.config.balloon_offsets[self._drag_balloon_item] = (
                    round(ox + ddx, 2),
                    round(oy + ddy, 2),
                )
                if math.hypot(ddx, ddy) >= 0.25:
                    self._drag_balloon_moved = True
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
        if (
            not self._any_draw_mode()
            and self._meas_p1_canvas is None
            and self._radial_active is None
            and self._ang_v_canvas is None
            and self._note_p1_canvas is None
            and not self.move_views_mode
            and self.layout_data is not None
        ):
            h = self._hit_test_dim_handle(pos)
            bhit = self._hit_test_balloon(pos) if (h is None and not self._any_draw_mode()) else None
            new_hb = bhit[0] if bhit is not None else None
            if h != self._hover_dim_handle or new_hb != self._hover_balloon_item:
                self._hover_dim_handle = h
                self._hover_balloon_item = new_hb
                if h is not None:
                    self.setCursor(Qt.SizeAllCursor)
                elif new_hb is not None:
                    self.setCursor(Qt.OpenHandCursor)
                else:
                    self.setCursor(Qt.CrossCursor if self._any_draw_mode() else Qt.ArrowCursor)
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
                alt_held = bool(event.modifiers() & Qt.AltModifier)
                pt = self._apply_alt_fine(pt, alt_held)
                if self._meas_p2_canvas is not None and self._meas_p1_canvas is not None:
                    # Step 3: dragging outward to place offset dimension line
                    x1, y1 = self._meas_p1_canvas
                    x2, y2 = self._meas_p2_canvas
                    self._meas_offset_mm = self._compute_perp_offset(x1, y1, x2, y2, pt[0], pt[1])
                    self._active_snap_screen = None
                    self._active_snap_kind = ""
                    self._meas_hover_screen = None
                    self._bound_snap_v = None
                    self._bound_snap_h = None
                    need_upd = True
                else:
                    shift_held = bool(event.modifiers() & Qt.ShiftModifier)
                    ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                    sx, sy, kind = self._apply_osnap(pt[0], pt[1], shift_held=shift_held, ctrl_held=ctrl_held)
                    sx, sy, bv, bh = self._apply_bound_snap(sx, sy, shift_held=shift_held, alt_held=alt_held, osnap_kind=kind)
                    self._bound_snap_v = bv
                    self._bound_snap_h = bh
                    s_scr = self._canvas_mm_to_screen(sx, sy) or pos
                    self._active_snap_kind = kind
                    self._active_snap_screen = s_scr if kind else None
                    self._meas_hover_screen = s_scr
                    if self._meas_p1_canvas is not None:
                        self._meas_cur_canvas = (sx, sy)
                        self._meas_cur_screen = s_scr
                    need_upd = True
            elif self._active_snap_screen is not None or self._meas_hover_screen is not None:
                self._active_snap_screen = None
                self._active_snap_kind = ""
                self._meas_hover_screen = None
                self._bound_snap_v = None
                self._bound_snap_h = None
                need_upd = True
        if self.detail_mode and self._detail_c_canvas is not None and self.layout_data is not None:
            pt = self._screen_to_canvas_mm(pos)
            if pt is not None:
                self._detail_cur_canvas = pt
                self._detail_ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                need_upd = True
        if self.pcd_mode and self.layout_data is not None:
            pt = self._screen_to_canvas_mm(pos)
            if pt is not None:
                if self._pcd_r_canvas > 0.0:
                    self._pcd_cur_canvas = pt
                    self._active_snap_screen = None
                    self._active_snap_kind = ""
                    need_upd = True
                else:
                    ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                    sx, sy, kind = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    s_scr = self._canvas_mm_to_screen(sx, sy) or pos
                    self._active_snap_kind = kind
                    self._active_snap_screen = s_scr if kind else None
                    if self._pcd_c_canvas is not None:
                        self._pcd_cur_canvas = (sx, sy)
                    need_upd = True
            elif self._active_snap_screen is not None:
                self._active_snap_screen = None
                self._active_snap_kind = ""
                need_upd = True
        if self.angle_mode and self.layout_data is not None:
            pt = self._screen_to_canvas_mm(pos)
            if pt is not None:
                if self._ang_p2_canvas is not None:
                    # Step 4: glide freely to place arc & text outside the part (or flip exterior)
                    self._ang_cur_canvas = pt
                    self._active_snap_screen = None
                    self._active_snap_kind = ""
                    need_upd = True
                else:
                    shift_held = bool(event.modifiers() & Qt.ShiftModifier)
                    ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                    if self._ang_v_canvas is not None:
                        self._meas_p1_canvas = self._ang_v_canvas
                        sx, sy, kind = self._apply_osnap(pt[0], pt[1], shift_held=shift_held, ctrl_held=ctrl_held)
                        self._meas_p1_canvas = None
                    else:
                        sx, sy, kind = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    s_scr = self._canvas_mm_to_screen(sx, sy) or pos
                    self._active_snap_kind = kind
                    self._active_snap_screen = s_scr if kind else None
                    if self._ang_v_canvas is not None:
                        self._ang_cur_canvas = (sx, sy)
                    need_upd = True
            elif self._active_snap_screen is not None:
                self._active_snap_screen = None
                self._active_snap_kind = ""
                need_upd = True
        if self.note_mode and self.layout_data is not None:
            pt = self._screen_to_canvas_mm(pos)
            if pt is not None:
                shift_held = bool(event.modifiers() & Qt.ShiftModifier)
                ctrl_held = bool(event.modifiers() & Qt.ControlModifier)
                if self._note_p1_canvas is None:
                    sx, sy, kind = self._apply_osnap(pt[0], pt[1], shift_held=False, ctrl_held=ctrl_held)
                    s_scr = self._canvas_mm_to_screen(sx, sy) or pos
                    self._active_snap_kind = kind
                    self._active_snap_screen = s_scr if kind else None
                else:
                    tx, ty = self._note_p1_canvas
                    ex, ey = pt[0], pt[1]
                    if shift_held:
                        if abs(ex - tx) >= abs(ey - ty):
                            ey = ty
                        else:
                            ex = tx
                    self._note_cur_canvas = (ex, ey)
                    self._active_snap_screen = None
                    self._active_snap_kind = ""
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
            self._alt_fine_active = False
            self._alt_fine_anchor_raw = None
            self._alt_fine_anchor_out = None
            sol = dict(self._drag_move_solution)
            valid = self._drag_move_valid
            reason = self._drag_move_reason
            self._drag_move_keys = []
            self._drag_move_start_canvas = None
            self._drag_move_delta = (0.0, 0.0)
            self._drag_move_solution = {}
            self._move_snap_guides = []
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
            self._alt_fine_active = False
            self._alt_fine_anchor_raw = None
            self._alt_fine_anchor_out = None
            moved = self._drag_dim_moved
            self._drag_dim_handle = None
            self._drag_dim_moved = False
            self._active_snap_screen = None
            self._active_snap_kind = ""
            self.setCursor(Qt.CrossCursor if (self.measure_mode or self.radial_mode) else Qt.ArrowCursor)
            if moved:
                self.measurements_changed.emit()
            return
        if self._drag_balloon_item is not None:
            item_no = self._drag_balloon_item
            moved = self._drag_balloon_moved
            self._drag_balloon_item = None
            self._drag_balloon_start_canvas = None
            self._drag_balloon_moved = False
            bhit = self._hit_test_balloon(event.position())
            self._hover_balloon_item = bhit[0] if bhit is not None else None
            self.setCursor(Qt.OpenHandCursor if self._hover_balloon_item is not None else Qt.ArrowCursor)
            self._tile_pixmaps.clear()
            self.update()
            if moved:
                cur_bo = getattr(self.config, "balloon_offsets", None) or {}
                off = cur_bo.get(item_no) or cur_bo.get(str(item_no)) or (0.0, 0.0)
                self.balloon_offset_committed.emit(int(item_no), float(off[0]), float(off[1]))
            return
        self._dragging = False
        self.setCursor(Qt.CrossCursor if self._any_draw_mode() else (Qt.OpenHandCursor if ((self.move_views_mode and self._hover_move_key) or self._hover_balloon_item is not None) else Qt.ArrowCursor))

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
        if self._any_draw_mode():
            event.ignore()
            return
        if not self.move_views_mode and self.layout_data is not None:
            bhit = self._hit_test_balloon(event.position())
            if bhit is not None:
                self.balloon_offset_reset_requested.emit(bhit[0])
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
        if self.ui_language == "pt":
            from i18n_pt_extra import fix_pt
            lines = [fix_pt(s) for s in lines]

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

        desk_col = QColor(238, 242, 247) if self.light_ui else QColor(17, 22, 31)
        p.fillRect(self.rect(), desk_col)

        if self._loading_active and (self.layout_data is None or not self.layout_data.tiles):
            self._draw_loading_overlay(p)
            p.end()
            return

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
            is_pt = (self.ui_language == "pt")
            p.drawText(
                r.adjusted(0, -82, 0, 0),
                Qt.AlignCenter,
                "Drag your 3D model here" if is_en else ("Arraste seu modelo 3D aqui" if is_pt else "Arrastrá acá tu modelo 3D"),
            )

            p.setPen(QColor(37, 99, 235) if self.light_ui else QColor(96, 165, 250))
            p.setFont(QFont("Segoe UI", 11, QFont.DemiBold))
            p.drawText(
                r.adjusted(0, -24, 0, 0),
                Qt.AlignCenter,
                "or click this box to browse for a file" if is_en else ("ou clique nesta área para procurar um arquivo" if is_pt else "o hacé clic en este recuadro para buscar un archivo"),
            )

            p.setFont(QFont("Segoe UI", 10))
            p.setPen(QColor(100, 116, 139))
            p.drawText(
                r.adjusted(0, 56, 0, 0),
                Qt.AlignCenter,
                (
                    "Formats: .STEP / .STL / .OBJ / .3MF / .GLB / .GLTF / .KN5 / .IGES\n\nTrue 1:1 scale  •  Aligned orthographic views  •  Multi-sheet auto-tiling"
                    if is_en
                    else (
                        "Formatos: .STEP / .STL / .OBJ / .3MF / .GLB / .GLTF / .KN5 / .IGES\n\nEscala real 1:1  •  Vistas ortogr\u00e1ficas alinhadas  •  Auto-tiling multifolha"
                        if is_pt
                        else "Formatos: .STEP / .STL / .OBJ / .3MF / .GLB / .GLTF / .KN5 / .IGES\n\nEscala real 1:1  •  Vistas ortográficas alineadas  •  Auto-tiling multi-hoja"
                    )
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
            elif self._meas_p1_canvas is not None and self._meas_cur_canvas is not None:
                sp1 = self._canvas_mm_to_screen(*self._meas_p1_canvas)
                scur = self._canvas_mm_to_screen(*self._meas_cur_canvas)
                if sp1 is not None and scur is not None:
                    p.setPen(QPen(QColor(239, 68, 68), 1.8, Qt.DashLine))
                    p.drawLine(sp1, scur)
                    x1, y1 = self._meas_p1_canvas
                    x2, y2 = self._meas_cur_canvas
                    dist_mm = math.hypot(x2 - x1, y2 - y1) / max(self.layout_data.effective_scale, 1e-6)
                    mid = (sp1 + scur) * 0.5
                    badge = QRectF(mid.x() - 44, mid.y() - 24, 88, 20)
                    p.setBrush(QColor(220, 38, 38, 230))
                    p.setPen(Qt.NoPen)
                    p.drawRoundedRect(badge, 4, 4)
                    p.setPen(QColor(255, 255, 255))
                    p.setFont(QFont("Consolas", 9, QFont.Bold))
                    p.drawText(badge, Qt.AlignCenter, format_dim_value(dist_mm, self.config.dim_unit))
            p.restore()

        # Live interactive 4-click angular preview
        if self.angle_mode and self._ang_v_canvas is not None and self.layout_data is not None:
            p.save()
            p.setRenderHint(QPainter.Antialiasing, True)
            sv = self._canvas_mm_to_screen(*self._ang_v_canvas)
            if self._ang_p1_canvas is not None and self._ang_p2_canvas is not None and self._ang_cur_canvas is not None:
                vx, vy = self._ang_v_canvas
                p1x, p1y = self._ang_p1_canvas
                p2x, p2y = self._ang_p2_canvas
                mx, my = self._ang_cur_canvas
                ang = self._compute_angle_deg(vx, vy, p1x, p1y, p2x, p2y)
                r_arc = max(4.0, math.hypot(mx - vx, my - vy))
                sgn = self._angle_bisector_sign(vx, vy, p1x, p1y, p2x, p2y, mx, my)
                l1 = max(1e-6, math.hypot(p1x - vx, p1y - vy))
                l2 = max(1e-6, math.hypot(p2x - vx, p2y - vy))
                a1x, a1y = sgn * (p1x - vx) / l1, sgn * (p1y - vy) / l1
                a2x, a2y = sgn * (p2x - vx) / l2, sgn * (p2y - vy) / l2
                e1 = self._canvas_mm_to_screen(vx + a1x * (r_arc + 1.8), vy + a1y * (r_arc + 1.8))
                e2 = self._canvas_mm_to_screen(vx + a2x * (r_arc + 1.8), vy + a2y * (r_arc + 1.8))
                if sv and e1 and e2:
                    p.setPen(QPen(QColor(239, 68, 68, 165), 1.3, Qt.DotLine))
                    p.drawLine(sv, e1)
                    p.drawLine(sv, e2)
                    r_px = max(10.0, r_arc * self.zoom)
                    cross = a1x * a2y - a1y * a2x
                    qt_start = math.degrees(math.atan2(-a1y, a1x))
                    qt_span = ang if cross < 0.0 else -ang
                    p.setPen(QPen(QColor(239, 68, 68), 2.0, Qt.SolidLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawArc(QRectF(sv.x() - r_px, sv.y() - r_px, 2.0 * r_px, 2.0 * r_px), int(round(qt_start * 16.0)), int(round(qt_span * 16.0)))
                    bx, by = a1x + a2x, a1y + a2y
                    bn = math.hypot(bx, by)
                    ubx, uby = (bx / bn, by / bn) if bn > 1e-4 else (-a1y, a1x)
                    lbl_pt = self._canvas_mm_to_screen(vx + ubx * (r_arc + 4.5), vy + uby * (r_arc + 4.5))
                    if lbl_pt:
                        badge = QRectF(lbl_pt.x() - 36, lbl_pt.y() - 10, 72, 20)
                        p.setBrush(QColor(220, 38, 38, 235))
                        p.setPen(Qt.NoPen)
                        p.drawRoundedRect(badge, 4, 4)
                        p.setPen(QColor(255, 255, 255))
                        p.setFont(QFont("Consolas", 9, QFont.Bold))
                        p.drawText(badge, Qt.AlignCenter, f"{ang:.1f}°")
            elif self._ang_p1_canvas is not None and self._ang_cur_canvas is not None:
                sp1 = self._canvas_mm_to_screen(*self._ang_p1_canvas)
                sp2 = self._canvas_mm_to_screen(*self._ang_cur_canvas)
                if sv and sp1 and sp2:
                    p.setPen(QPen(QColor(239, 68, 68, 175), 1.4, Qt.DashLine))
                    p.drawLine(sv, sp1)
                    p.drawLine(sv, sp2)
                    vx, vy = self._ang_v_canvas
                    p1x, p1y = self._ang_p1_canvas
                    p2x, p2y = self._ang_cur_canvas
                    ang = self._compute_angle_deg(vx, vy, p1x, p1y, p2x, p2y)
                    r_px = max(18.0, min(math.hypot(sp1.x() - sv.x(), sp1.y() - sv.y()), math.hypot(sp2.x() - sv.x(), sp2.y() - sv.y())) * 0.55)
                    dx1, dy1 = p1x - vx, p1y - vy
                    dx2, dy2 = p2x - vx, p2y - vy
                    cross = dx1 * dy2 - dy1 * dx2
                    qt_start = math.degrees(math.atan2(-dy1, dx1))
                    qt_span = ang if cross < 0.0 else -ang
                    p.setPen(QPen(QColor(239, 68, 68), 2.0, Qt.SolidLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawArc(QRectF(sv.x() - r_px, sv.y() - r_px, 2.0 * r_px, 2.0 * r_px), int(round(qt_start * 16.0)), int(round(qt_span * 16.0)))
                    badge = QRectF(sp2.x() - 36, sp2.y() - 26, 72, 20)
                    p.setBrush(QColor(220, 38, 38, 235))
                    p.setPen(Qt.NoPen)
                    p.drawRoundedRect(badge, 4, 4)
                    p.setPen(QColor(255, 255, 255))
                    p.setFont(QFont("Consolas", 9, QFont.Bold))
                    p.drawText(badge, Qt.AlignCenter, f"{ang:.1f}°")
            elif self._ang_cur_canvas is not None:
                sc = self._canvas_mm_to_screen(*self._ang_cur_canvas)
                if sv and sc:
                    p.setPen(QPen(QColor(239, 68, 68), 1.8, Qt.DashLine))
                    p.drawLine(sv, sc)
            p.restore()

        # Live interactive 2-click leader note preview
        if self.note_mode and self._note_p1_canvas is not None and self._note_cur_canvas is not None and self.layout_data is not None:
            st = self._canvas_mm_to_screen(*self._note_p1_canvas)
            se = self._canvas_mm_to_screen(*self._note_cur_canvas)
            if st and se:
                p.save()
                p.setRenderHint(QPainter.Antialiasing, True)
                p.setPen(QPen(QColor(239, 68, 68), 1.8, Qt.DashLine))
                p.drawLine(st, se)
                h_dir = 1.0 if se.x() >= st.x() else -1.0
                p.drawLine(se, QPointF(se.x() + h_dir * 38.0, se.y()))
                p.restore()

        # Live interactive 3-click Detail View (2:1) preview
        if self.detail_mode and self._detail_c_canvas is not None and self._detail_cur_canvas is not None and self.layout_data is not None:
            cx, cy = self._detail_c_canvas
            sc_c = self._canvas_mm_to_screen(cx, cy)
            sc_cur = self._canvas_mm_to_screen(*self._detail_cur_canvas)
            if sc_c and sc_cur:
                r_src = self._detail_r_canvas if self._detail_r_canvas > 0.0 else min(35.0, max(3.5, math.hypot(self._detail_cur_canvas[0] - cx, self._detail_cur_canvas[1] - cy)))
                sc_e = self._canvas_mm_to_screen(cx + r_src, cy)
                r_src_px = abs(sc_e.x() - sc_c.x()) if sc_e else 0.0
                p.save()
                p.setRenderHint(QPainter.Antialiasing, True)
                p.setPen(QPen(QColor(59, 130, 246), 1.8, Qt.DashDotLine))
                p.setBrush(QColor(59, 130, 246, 22))
                p.drawEllipse(sc_c, r_src_px, r_src_px)
                if self._detail_r_canvas > 0.0:
                    # Step 3: preview zoomed destination circle following cursor (green=valid, red=blocked!)
                    max_r_dst = max(18.0, min(self.layout_data.draw_w, self.layout_data.draw_h) * 0.36)
                    r_dst = min(r_src * 2.0, max_r_dst)
                    sc_d = self._canvas_mm_to_screen(self._detail_cur_canvas[0] + r_dst, self._detail_cur_canvas[1])
                    r_dst_px = abs(sc_d.x() - sc_cur.x()) if sc_d else r_src_px * 2.0
                    ok_det, reason_det = (
                        (True, "")
                        if self._detail_ctrl_held
                        else self._validate_detail_destination(
                            self._detail_cur_canvas[0], self._detail_cur_canvas[1], r_dst
                        )
                    )
                    if ok_det:
                        p.setPen(QPen(QColor(16, 185, 129), 1.8, Qt.DashLine))
                        p.setBrush(QColor(16, 185, 129, 26))
                        lbl = "Clic 3: ubicar libre (Ctrl)" if self._detail_ctrl_held else "Clic 3: ubicar DETALLE (2:1)"
                    else:
                        p.setPen(QPen(QColor(239, 68, 68), 2.0, Qt.SolidLine))
                        p.setBrush(QColor(239, 68, 68, 36))
                        lbl = f"✕ {reason_det} (Ctrl = libre)"
                    p.drawEllipse(sc_cur, r_dst_px, r_dst_px)
                else:
                    lbl = f"Clic 2: radio zona ({r_src:.1f} mm)"
                badge = QRectF(sc_cur.x() + 10.0, sc_cur.y() - 24.0, max(165.0, len(lbl) * 7.2), 20.0)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(15, 23, 42, 230))
                p.drawRoundedRect(badge, 4, 4)
                p.setPen(QColor(255, 255, 255))
                p.setFont(QFont("Consolas", 9, QFont.Bold))
                p.drawText(badge, Qt.AlignCenter, lbl)
                p.restore()

        # Live interactive 3-click PCD / Bolt Circle preview
        if self.pcd_mode and self._pcd_c_canvas is not None and self._pcd_cur_canvas is not None and self.layout_data is not None:
            cx, cy = self._pcd_c_canvas
            sc_c = self._canvas_mm_to_screen(cx, cy)
            sc_cur = self._canvas_mm_to_screen(*self._pcd_cur_canvas)
            if sc_c and sc_cur:
                r_mm = self._pcd_r_canvas if self._pcd_r_canvas > 0.0 else math.hypot(self._pcd_cur_canvas[0] - cx, self._pcd_cur_canvas[1] - cy)
                sc_edge = self._canvas_mm_to_screen(cx + r_mm, cy)
                r_px = abs(sc_edge.x() - sc_c.x()) if sc_edge else 0.0
                p.save()
                p.setRenderHint(QPainter.Antialiasing, True)
                if r_px > 2.0:
                    p.setPen(QPen(QColor(239, 68, 68), 1.6, Qt.DashDotLine))
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(sc_c, r_px, r_px)
                    p.setPen(QPen(QColor(239, 68, 68), 1.4, Qt.DashLine))
                    p.drawLine(sc_c, sc_cur)
                    pcd_real = (2.0 * r_mm) / max(self.layout_data.effective_scale, 1e-6)
                    lbl = f"PCD Ø {pcd_real:.2f} mm" + (f" ({self._pcd_n_holes}×)" if self._pcd_n_holes >= 2 else "")
                    badge = QRectF(sc_cur.x() + 10.0, sc_cur.y() - 22.0, max(120.0, len(lbl) * 7.5), 20.0)
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(15, 23, 42, 225))
                    p.drawRoundedRect(badge, 4, 4)
                    p.setPen(QColor(255, 255, 255))
                    p.setFont(QFont("Consolas", 9, QFont.Bold))
                    p.drawText(badge, Qt.AlignCenter, lbl)
                p.restore()

        # Infinite alignment crosshair guides while Acotar is active (P1 / P2)
        if (
            self.measure_mode
            and self._meas_p2_canvas is None
            and self._meas_hover_screen is not None
            and self.layout_data is not None
        ):
            p.save()
            sp_g = self._active_snap_screen if self._active_snap_screen is not None else self._meas_hover_screen
            # Horizontal line (emerald if magnetically snapped to top/bottom model bound, cyan otherwise)
            if self._bound_snap_h is not None:
                p.setPen(QPen(QColor(16, 185, 129, 220), 1.6, Qt.DashLine))
            else:
                p.setPen(QPen(QColor(6, 182, 212, 130), 1.0, Qt.DashLine))
            p.drawLine(QPointF(0.0, sp_g.y()), QPointF(float(self.width()), sp_g.y()))
            # Vertical line (emerald if magnetically snapped to left/right model bound, cyan otherwise)
            if self._bound_snap_v is not None:
                p.setPen(QPen(QColor(16, 185, 129, 220), 1.6, Qt.DashLine))
            else:
                p.setPen(QPen(QColor(6, 182, 212, 130), 1.0, Qt.DashLine))
            p.drawLine(QPointF(sp_g.x(), 0.0), QPointF(sp_g.x(), float(self.height())))

            # Optional compact pill for magnetic bound snap or Alt fine mode
            tags: List[str] = []
            if self._bound_snap_v is not None:
                tags.append(self._bound_snap_v[1])
            if self._bound_snap_h is not None:
                tags.append(self._bound_snap_h[1])
            if self._alt_fine_active:
                tags.append("ALT · Fino 5×")
            if tags:
                lbl_tag = " · ".join(tags)
                pw_t = max(86.0, len(lbl_tag) * 6.8 + 14.0)
                pill = QRectF(sp_g.x() + 12.0, sp_g.y() + 12.0, pw_t, 18.0)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(5, 150, 105, 230) if (self._bound_snap_v or self._bound_snap_h) else QColor(14, 116, 144, 225))
                p.drawRoundedRect(pill, 4, 4)
                p.setPen(QColor(255, 255, 255))
                p.setFont(QFont("Consolas", 8, QFont.Bold))
                p.drawText(pill, Qt.AlignCenter, lbl_tag)
            p.restore()

        # CAD OSNAP reticle (green circle = hole center, amber square = vertex/edge)
        if (self.measure_mode or self.angle_mode or self.note_mode or self.pcd_mode) and self._active_snap_screen is not None:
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

        # Draw interactive grip handles on custom dimensions (when hovering or in measure/radial/angle/note mode)
        if self.layout_data is not None and self.config.custom_dims and (self._any_draw_mode() or self._hover_dim_handle is not None or self._drag_dim_handle is not None):
            p.save()
            p.setRenderHint(QPainter.Antialiasing, True)
            for idx, cd in enumerate(self.config.custom_dims):
                if not cd.visible:
                    continue
                for kind, (cx, cy) in self._dim_handles_list(cd):
                    sp = self._canvas_mm_to_screen(cx, cy)
                    if sp is None:
                        continue
                    is_hot = (self._hover_dim_handle == (idx, kind) or self._drag_dim_handle == (idx, kind))
                    r = 5.5 if is_hot else 4.0
                    p.setBrush(QColor(37, 99, 235) if kind != "off" else QColor(16, 185, 129))
                    p.setPen(QPen(QColor(255, 255, 255), 1.4))
                    p.drawEllipse(sp, r, r)
            p.restore()

        # Draw highlight halo around hovered or dragged exploded balloon
        if (
            self.layout_data is not None
            and not self.move_views_mode
            and not self._any_draw_mode()
            and (self._hover_balloon_item is not None or self._drag_balloon_item is not None)
        ):
            active_b = self._drag_balloon_item if self._drag_balloon_item is not None else self._hover_balloon_item
            for b_item, _ax, _ay, bx, by, r_b, _fh in self._get_exploded_balloons():
                if b_item == active_b:
                    sp = self._canvas_mm_to_screen(bx, by)
                    if sp is not None:
                        p.save()
                        p.setRenderHint(QPainter.Antialiasing, True)
                        r_px = max(8.0, r_b * self.zoom) + 2.5
                        p.setPen(QPen(QColor(56, 189, 248), 2.2, Qt.SolidLine))
                        p.setBrush(QColor(56, 189, 248, 35))
                        p.drawEllipse(sp, r_px, r_px)
                        p.restore()
                    break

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
                # Photoshop-style magnetic centering guides across the drawing area
                usable_h = (
                    self.layout_data.canvas_h - self.layout_data.title_h
                    if self.layout_data.is_mosaic
                    else self.layout_data.canvas_h
                )
                sheet_sr = _canvas_rect_to_screen(0.0, 0.0, self.layout_data.canvas_w, usable_h)
                cx_scr = _canvas_rect_to_screen(
                    self.layout_data.canvas_w * 0.5, 0.0,
                    self.layout_data.canvas_w * 0.5, usable_h,
                )
                cy_scr = _canvas_rect_to_screen(
                    0.0, usable_h * 0.5,
                    self.layout_data.canvas_w, usable_h * 0.5,
                )
                # Subtle reference centerlines while dragging
                p.setPen(QPen(QColor(236, 72, 153, 55), 1.0, Qt.DotLine))
                p.drawLine(QPointF(cx_scr.left(), sheet_sr.top()), QPointF(cx_scr.left(), sheet_sr.bottom()))
                p.drawLine(QPointF(sheet_sr.left(), cy_scr.top()), QPointF(sheet_sr.right(), cy_scr.top()))
                # Active snapped guide(s) in crisp Photoshop magenta
                snapped_v = any(axis == "v" for axis, _ in self._move_snap_guides)
                snapped_h = any(axis == "h" for axis, _ in self._move_snap_guides)
                if snapped_v or snapped_h:
                    p.setPen(QPen(QColor(236, 72, 153, 235), 1.6, Qt.DashLine))
                    if snapped_v:
                        p.drawLine(QPointF(cx_scr.left(), sheet_sr.top()), QPointF(cx_scr.left(), sheet_sr.bottom()))
                    if snapped_h:
                        p.drawLine(QPointF(sheet_sr.left(), cy_scr.top()), QPointF(sheet_sr.right(), cy_scr.top()))
                    if snapped_v and snapped_h:
                        cpt = QPointF(cx_scr.left(), cy_scr.top())
                        p.setPen(QPen(QColor(255, 255, 255), 1.5))
                        p.setBrush(QColor(236, 72, 153, 240))
                        p.drawEllipse(cpt, 4.5, 4.5)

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
        if self._loading_active:
            self._draw_loading_overlay(p)
        p.end()



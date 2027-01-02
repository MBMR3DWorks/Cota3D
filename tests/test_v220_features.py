"""Unit tests for Cota3D v2.2.0 polish & precision features."""

from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter
from PySide6.QtWidgets import QApplication

import app as app_mod
from canvas import BlueprintCanvas
from home_view import _ExpandableBrandButton
from layout import BlueprintConfig, BlueprintLayout, CustomDimension, compute_layout
from renderer import _draw_title_block_iram
from theme import APP_VERSION


def _ensure_qapp():
    inst = QApplication.instance()
    return inst if inst is not None else QApplication([])


class TestV220Features(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = _ensure_qapp()

    def test_version_is_300(self):
        self.assertEqual(APP_VERSION, "3.0.0")

    def test_title_block_columns_symmetric_on_large_sheets(self):
        """#1: Lower 3 columns in IRAM title block must center middle column at 50% (0.33/0.67)."""
        import inspect

        src = inspect.getsource(_draw_title_block_iram)
        self.assertIn("w * 0.33", src)
        self.assertIn("w * 0.67", src)
        self.assertNotIn("w * 0.36", src)
        self.assertNotIn("w * 0.70", src)

    def test_alt_fine_precision_scaling_5x(self):
        """#4: Holding Alt scales cursor delta by 0.20 (5x precision) with zero jump."""
        c = BlueprintCanvas()
        p0 = c._apply_alt_fine((100.0, 50.0), alt_held=False)
        self.assertEqual(p0, (100.0, 50.0))
        # Engage Alt at (100, 50) -> zero jump
        p1 = c._apply_alt_fine((100.0, 50.0), alt_held=True)
        self.assertEqual(p1, (100.0, 50.0))
        # Move raw cursor +10 mm X, -5 mm Y -> output moves +2.0 mm X, -1.0 mm Y
        p2 = c._apply_alt_fine((110.0, 45.0), alt_held=True)
        self.assertAlmostEqual(p2[0], 102.0, places=5)
        self.assertAlmostEqual(p2[1], 49.0, places=5)
        # Release Alt -> back to raw 1:1
        p3 = c._apply_alt_fine((120.0, 40.0), alt_held=False)
        self.assertEqual(p3, (120.0, 40.0))
        self.assertFalse(c._alt_fine_active)

    def test_same_center_dim_allowed_in_measure_mode(self):
        """#2: In measure_mode, existing dim grip check must be skipped so same-center dims work."""
        import inspect

        src = inspect.getsource(BlueprintCanvas.mousePressEvent)
        self.assertIn("and not self._any_draw_mode()", src)

    def test_expandable_brand_button_has_smooth_animation(self):
        """#6: Bottom-left MBMR brand button animates maximumWidth smoothly."""
        btn = _ExpandableBrandButton(QIcon(), "MBMR 3D Works • Web")
        self.assertTrue(hasattr(btn, "_anim"))
        self.assertEqual(btn._collapsed_w, 44)
        self.assertEqual(btn._expanded_w, 192)
        self.assertEqual(btn._anim.duration(), 190)
        btn.enterEvent(None)
        self.assertEqual(btn._anim.endValue(), 192)
        btn.leaveEvent(None)
        self.assertEqual(btn._anim.endValue(), 44)

    def test_confirm_save_dirty_tab_safe_offscreen(self):
        """#8: Unsaved-changes guard exists and safely returns True in offscreen tests."""
        self.assertTrue(hasattr(app_mod.MainWindow, "_confirm_save_dirty_tab"))
        win = app_mod.MainWindow.__new__(app_mod.MainWindow)
        # Dummy dirty tab
        class _DummyTab:
            project_dirty = True
            model_name = "test.step"
            model = object()
            project_path = ""

        self.assertTrue(win._confirm_save_dirty_tab(_DummyTab()))

    def test_cota3d_open_does_not_duplicate_3d_model_in_recents(self):
        """#9: open_file must gate _record_recent_file on project_payload is None."""
        import inspect

        src = inspect.getsource(app_mod.MainWindow.open_file)
        self.assertIn("if project_payload is None:", src)
        src_thumb = inspect.getsource(app_mod.MainWindow._capture_recent_thumbnail)
        self.assertIn("cur_tab.project_path", src_thumb)

    def test_magnetic_bound_snap_hits_view_outer_edges(self):
        """#3b: Acotar crosshair snaps magnetically to view outer model bounds (pv.x, pv.x+pv.w, etc.)."""
        c = BlueprintCanvas()
        c.zoom = 2.0  # tol_mm = 4.5 mm

        class _PV:
            x, y, w, h = 20.0, 30.0, 100.0, 50.0

        class _Lay:
            placed_views = [_PV()]

        c.layout_data = _Lay()
        # Cursor 2 mm from right bound (120.0) at wheel-center height (55.0)
        sx, sy, bv, bh = c._apply_bound_snap(118.0, 55.0, shift_held=False, alt_held=False, osnap_kind="")
        self.assertAlmostEqual(sx, 120.0, places=5)
        self.assertAlmostEqual(sy, 55.0, places=5)
        self.assertIsNotNone(bv)
        self.assertEqual(bv[1], "Límite der.")
        self.assertIsNone(bh)
        # Holding Alt bypasses bound snap for free micro-precision
        sx2, sy2, bv2, bh2 = c._apply_bound_snap(118.0, 55.0, shift_held=False, alt_held=True, osnap_kind="")
        self.assertAlmostEqual(sx2, 118.0, places=5)
        self.assertIsNone(bv2)

    def test_prepare_target_tab_for_open_exists(self):
        """Opening a new model when a tab is already loaded asks New Tab / Replace / Cancel."""
        self.assertTrue(hasattr(app_mod.MainWindow, "_prepare_target_tab_for_open"))
        win = app_mod.MainWindow.__new__(app_mod.MainWindow)
        win.model = object()
        self.assertTrue(win._prepare_target_tab_for_open("foo.step"))

    def test_v300_workspace_pills_and_zoom_fix(self):
        """v3.0.0: CAD Exchanger pill dock, Properties toggle pill, and real-time measure zoom projection."""
        import inspect

        src_ui = inspect.getsource(app_mod.MainWindow._build_ui)
        self.assertIn("cadPillDock", src_ui)
        self.assertIn("btn_props_pill", src_ui)
        src_paint = inspect.getsource(BlueprintCanvas.paintEvent)
        self.assertIn("sp1 = self._canvas_mm_to_screen(*self._meas_p1_canvas)", src_paint)
        self.assertIn("scur = self._canvas_mm_to_screen(*self._meas_cur_canvas)", src_paint)


if __name__ == "__main__":
    unittest.main()

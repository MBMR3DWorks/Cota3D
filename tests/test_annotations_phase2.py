import dataclasses
import os
import sys
import tempfile
import unittest

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

import app as app_mod
from canvas import BlueprintCanvas
from engine import ProjectedView
from layout import BlueprintConfig, CustomDimension, PlacedView
from renderer import THEMES, _draw_custom_dim, _draw_placed_view


class TestAnnotationsPhase2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication(sys.argv)

    def test_centerlines_and_custom_angle_note_rendering(self):
        pv_view = ProjectedView(
            name="front",
            label="FRENTE",
            visible_lines=[np.array([[0.0, 0.0], [40.0, 0.0], [40.0, 30.0], [0.0, 30.0], [0.0, 0.0]], dtype=np.float64)],
            hidden_lines=[],
            xmin=0.0,
            xmax=40.0,
            ymin=0.0,
            ymax=30.0,
            detected_circles=[
                (12.0, 15.0, 4.0, True, False, 0.0, 6.283185),
                (28.0, 15.0, 3.0, True, True, 0.0, 6.283185),
            ],
        )
        pv = PlacedView(view=pv_view, x=20.0, y=20.0, w=40.0, h=30.0, scale=1.0)
        cfg_on = BlueprintConfig(show_centerlines=True)
        cfg_off = BlueprintConfig(show_centerlines=False)

        img_on = QImage(300, 300, QImage.Format_RGB32)
        img_on.fill(THEMES["white"]["bg"])
        p1 = QPainter(img_on)
        _draw_placed_view(p1, pv, cfg_on, THEMES["white"])
        p1.end()

        img_off = QImage(300, 300, QImage.Format_RGB32)
        img_off.fill(THEMES["white"]["bg"])
        p2 = QPainter(img_off)
        _draw_placed_view(p2, pv, cfg_off, THEMES["white"])
        p2.end()

        # Centerline pixels must visibly change the rendered image
        self.assertNotEqual(img_on.bits().tobytes(), img_off.bits().tobytes())

        # Render angular dimensions (45°, 90° exterior, 135°) and leader note
        cd_ang_45 = CustomDimension(x1=30.0, y1=60.0, x2=70.0, y2=60.0, x3=58.0, y3=32.0, dist_mm=45.0, offset_mm=1.0, kind="angle", radius_mm=15.0)
        cd_ang_90 = CustomDimension(x1=90.0, y1=60.0, x2=120.0, y2=60.0, x3=90.0, y3=30.0, dist_mm=90.0, offset_mm=-1.0, kind="angle", radius_mm=14.0)
        cd_ang_135 = CustomDimension(x1=150.0, y1=60.0, x2=180.0, y2=60.0, x3=128.0, y3=38.0, dist_mm=135.0, offset_mm=1.0, kind="angle", radius_mm=12.0)
        cd_note = CustomDimension(x1=45.0, y1=90.0, x2=65.0, y2=75.0, dist_mm=0.0, label="M3×0.5", kind="note")

        img_d = QImage(400, 400, QImage.Format_RGB32)
        img_d.fill(THEMES["white"]["bg"])
        pd = QPainter(img_d)
        for cd in (cd_ang_45, cd_ang_90, cd_ang_135, cd_note):
            _draw_custom_dim(pd, cd, cfg_on, THEMES["white"]["dim"])
        pd.end()

        # Angle computation, exterior sign flipping, and serialization round-trip
        self.assertAlmostEqual(BlueprintCanvas._compute_angle_deg(0.0, 0.0, 10.0, 0.0, 0.0, -10.0), 90.0, places=4)
        self.assertAlmostEqual(BlueprintCanvas._compute_angle_deg(0.0, 0.0, 10.0, 0.0, 10.0, -10.0), 45.0, places=4)
        self.assertEqual(BlueprintCanvas._angle_bisector_sign(0.0, 0.0, 10.0, 0.0, 0.0, -10.0, 5.0, -5.0), 1.0)
        self.assertEqual(BlueprintCanvas._angle_bisector_sign(0.0, 0.0, 10.0, 0.0, 0.0, -10.0, -5.0, 5.0), -1.0)
        mid_ext = BlueprintCanvas._angle_arc_mid(cd_ang_90)
        self.assertLess(mid_ext[0], cd_ang_90.x1)
        self.assertGreater(mid_ext[1], cd_ang_90.y1)
        d_raw = dataclasses.asdict(cd_ang_45)
        valid_k = {f.name for f in dataclasses.fields(CustomDimension)}
        cd_rt = CustomDimension(**{k: v for k, v in d_raw.items() if k in valid_k})
        self.assertEqual(cd_rt.x3, cd_ang_45.x3)
        self.assertEqual(cd_rt.y3, cd_ang_45.y3)

    def test_mainwindow_phase2_tools_and_centerlines(self):
        with tempfile.TemporaryDirectory() as tmpd:
            app_mod.CONFIG_PATH = os.path.join(tmpd, "config.json")
            app_mod.LOG_DIR = os.path.join(tmpd, "logs")
            app_mod.LOG_PATH = os.path.join(tmpd, "logs", "cota3d.log")
            app_mod.AUTOSAVE_DIR = os.path.join(tmpd, "autosave")

            win = app_mod.MainWindow()
            self.assertTrue(win.chk_centerlines.isChecked())
            self.assertTrue(win._read_config().show_centerlines)
            win.chk_centerlines.setChecked(False)
            self.assertFalse(win._read_config().show_centerlines)

            cd_a = CustomDimension(x1=0.0, y1=0.0, x2=10.0, y2=0.0, x3=0.0, y3=10.0, dist_mm=90.0, kind="angle")
            cd_n = CustomDimension(x1=0.0, y1=0.0, x2=10.0, y2=10.0, dist_mm=0.0, label="Chaflán 1×45°", kind="note")
            self.assertEqual(win._dim_default_text(cd_a), "∠ 90.0°")
            self.assertEqual(win._dim_default_text(cd_n), "Chaflán 1×45°")

            # Mutually exclusive tool buttons
            win.btn_angle.setChecked(True)
            self.assertTrue(win.canvas.angle_mode)
            win.btn_note.setChecked(True)
            self.assertFalse(win.btn_angle.isChecked())
            self.assertFalse(win.canvas.angle_mode)
            self.assertTrue(win.canvas.note_mode)
            win._on_escape_pressed()
            self.assertFalse(win.btn_note.isChecked())
            self.assertFalse(win.canvas.note_mode)
            win.close()


if __name__ == "__main__":
    unittest.main()

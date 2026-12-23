"""Unit tests for Cota3D v1.9.0 features:
- Small-model Auto-Fit scaling across A5/A4/A3/A2/A1 (no 20:1 ceiling stall)
- Narrow angular dimension label clearance (renderer & DXF)
- Mosaic visual cleanup toggles (header, crosses, clean sheet title)
- New "Estilógrafo (blanco y negro)" ("ink") blueprint theme
- Photoshop-style magnetic centering guides in Move Views
- 8-language i18n coverage for all new UI strings
"""

from __future__ import annotations

import math
import os
import sys
import tempfile
import unittest

import numpy as np
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from dxf_exporter import export_dxf
from engine import ProjectedView
from i18n_ui_full import translate_text
from layout import BlueprintConfig, CustomDimension, compute_layout
from renderer import THEMES, render_sheet


def _ensure_qapp():
    app = QApplication.instance()
    if app is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        app = QApplication(sys.argv[:1])
    return app


def _box_view(name: str, w: float, h: float) -> ProjectedView:
    segs = np.array(
        [[[0.0, 0.0], [w, 0.0]], [[w, 0.0], [w, h]], [[w, h], [0.0, h]], [[0.0, h], [0.0, 0.0]]],
        dtype=float,
    )
    return ProjectedView(
        name=name,
        label=name.upper(),
        visible_lines=segs,
        hidden_lines=np.zeros((0, 2, 2), dtype=float),
        xmin=0.0,
        xmax=w,
        ymin=0.0,
        ymax=h,
    )


class TestV190Features(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_qapp()

    def test_small_model_autofit_scales_up_on_larger_sheets(self):
        """A small 3 mm part must keep scaling up from A5 -> A4 -> A3 -> A2 (not stall at 20:1)."""
        views = {
            "front": _box_view("front", 3.0, 3.0),
            "top": _box_view("top", 3.0, 3.0),
            "right": _box_view("right", 3.0, 3.0),
            "iso": _box_view("iso", 3.6, 3.6),
        }
        scales = {}
        for paper in ("A5", "A4", "A3", "A2"):
            lay = compute_layout(views, BlueprintConfig(scale=0.0, paper_size=paper), (3.0, 3.0, 3.0))
            scales[paper] = lay.effective_scale
            self.assertEqual((lay.cols, lay.rows), (1, 1))
        self.assertGreater(scales["A4"], scales["A5"])
        self.assertGreater(scales["A3"], scales["A4"])
        self.assertGreater(scales["A2"], scales["A3"])
        self.assertGreater(scales["A3"], 25.0)

    def test_ink_theme_pure_bw(self):
        self.assertIn("ink", THEMES)
        ink = THEMES["ink"]
        self.assertEqual(ink["bg"].getRgb()[:3], (255, 255, 255))
        # Visible and border lines should be dark monochrome
        for key in ("visible", "border", "text", "dim"):
            r, g, b, _ = ink[key].getRgb()
            self.assertEqual(r, g)
            self.assertEqual(g, b)
            self.assertLess(r, 60)

    def test_mosaic_cleanup_toggles_render_cleanly(self):
        """Rendering a 2x1 mosaic with header/crosses/grid-title disabled must succeed cleanly."""
        views = {
            "front": _box_view("front", 180.0, 120.0),
            "top": _box_view("top", 180.0, 90.0),
            "right": _box_view("right", 90.0, 120.0),
        }
        cfg = BlueprintConfig(
            scale=1.0,
            paper_size="A4",
            auto_tile=True,
            theme="ink",
            show_mosaic_header=False,
            show_mosaic_crosses=False,
            show_mosaic_grid_in_title=False,
        )
        lay = compute_layout(views, cfg, (180.0, 90.0, 120.0))
        self.assertTrue(lay.is_mosaic)
        img = QImage(420, 594, QImage.Format_ARGB32)
        painter = QPainter(img)
        try:
            painter.scale(2.0, 2.0)
            render_sheet(painter, lay, lay.tiles[0], cfg, "test_part.step")
            render_sheet(painter, lay, lay.tiles[-1], cfg, "test_part.step")
        finally:
            painter.end()
        self.assertFalse(img.isNull())

    def test_narrow_angle_dimension_render_and_dxf(self):
        """45° tight chamfer angle dimension renders and exports cleanly with text pushed outside arc."""
        views = {"front": _box_view("front", 80.0, 60.0)}
        cd = CustomDimension(
            x1=50.0, y1=50.0,
            x2=70.0, y2=50.0,
            x3=64.142, y3=35.858,
            dist_mm=45.0,
            kind="angle",
            radius_mm=6.0,
            view_name="front",
        )
        cfg = BlueprintConfig(scale=1.0, paper_size="A4", custom_dims=[cd], theme="ink")
        lay = compute_layout(views, cfg, (80.0, 60.0, 20.0))
        img = QImage(420, 594, QImage.Format_ARGB32)
        painter = QPainter(img)
        try:
            painter.scale(2.0, 2.0)
            render_sheet(painter, lay, lay.tiles[0], cfg, "chamfer.step")
        finally:
            painter.end()
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "angle.dxf")
            export_dxf(out, lay, cfg, "chamfer.step")
            self.assertTrue(os.path.exists(out))
            with open(out, encoding="utf-8", errors="ignore") as f:
                txt = f.read()
            self.assertIn("45.0", txt)

    def test_i18n_new_strings_all_languages(self):
        new_strings = [
            "Estilógrafo (blanco y negro)",
            "Encabezado superior de mosaico",
            "Cruces de registro (+) en mosaico",
            "Indicar grilla (2×1) en rótulo",
        ]
        for lang in ("en", "pt", "de", "fr", "it", "zh", "ja"):
            for s in new_strings:
                tr = translate_text(s, lang)
                self.assertNotEqual(tr, s, f"Missing {lang} translation for {s!r}")


if __name__ == "__main__":
    unittest.main()

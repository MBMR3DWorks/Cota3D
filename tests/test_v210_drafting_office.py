"""Unit tests for Cota3D v2.1.0 Drafting Office Edition:
- 3D volume calculation (B-Rep CAD & Mesh) + estimated mass & ISO 2768-m in title block
- ISO 5457 / IRAM 4504 reference zone frame + 25 mm left binding margin
- Stacked dimensional tolerances (±0.10, +0.05/-0.02, H7) in renderer & DXF
- Surface roughness symbol (Ra ISO 1302) & circular Detail View (DETALLE A 2:1)
- 8-language translations for all new Drafting Office controls
"""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile
import unittest

import numpy as np
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from dxf_exporter import export_dxf
from engine import ProjectedView, load_model
from i18n_ui_full import translate_text
from layout import BlueprintConfig, CustomDimension, TitleBlockData, compute_layout
from renderer import render_sheet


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


class TestV210DraftingOffice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_qapp()

    def test_cad_step_volume_cm3(self):
        sdir = pathlib.Path(__file__).resolve().parent.parent / "assets" / "samples"
        m = load_model(str(sdir / "01_Soporte_L.step"))
        vol = m.volume_cm3()
        self.assertGreater(vol, 30.0)
        self.assertLess(vol, 120.0)

    def test_iso5457_frame_and_25mm_binding_margin(self):
        views = {"front": _box_view("front", 80.0, 50.0)}
        cfg_plain = BlueprintConfig(scale=1.0, paper_size="A4", orientation="Landscape")
        cfg_iso = BlueprintConfig(
            scale=1.0,
            paper_size="A4",
            orientation="Landscape",
            show_iso_frame=True,
            binding_margin=True,
            theme="ink",
            model_volume_cm3=55.0,
            title_block=TitleBlockData(style="iram", material="PLA", general_tolerance="ISO 2768-m", material_density=1.24),
        )
        lay_plain = compute_layout(views, cfg_plain, (80.0, 50.0, 20.0))
        lay_iso = compute_layout(views, cfg_iso, (80.0, 50.0, 20.0))
        # Binding margin (25 mm) + 5 mm reference band -> draw_x == 30.0 mm
        self.assertAlmostEqual(lay_iso.draw_x, 30.0, places=2)
        self.assertLess(lay_iso.draw_w, lay_plain.draw_w)

        img = QImage(594, 420, QImage.Format_ARGB32)
        p = QPainter(img)
        try:
            p.scale(2.0, 2.0)
            render_sheet(p, lay_iso, lay_iso.tiles[0], cfg_iso, "soporte.step")
        finally:
            p.end()
        self.assertFalse(img.isNull())

    def test_tolerances_roughness_and_detail_view_render_and_dxf(self):
        views = {"front": _box_view("front", 80.0, 50.0)}
        dims = [
            CustomDimension(x1=40.0, y1=60.0, x2=120.0, y2=60.0, dist_mm=80.0, offset_mm=-10.0, tolerance="+0.05/-0.02"),
            CustomDimension(x1=60.0, y1=60.0, x2=68.0, y2=48.0, dist_mm=0.0, kind="roughness", label="Ra 1.6"),
            CustomDimension(x1=115.0, y1=65.0, x2=210.0, y2=95.0, dist_mm=0.0, kind="detail", radius_mm=8.0, detail_scale=2.0, label="A"),
        ]
        cfg = BlueprintConfig(scale=1.0, paper_size="A4", orientation="Landscape", custom_dims=dims, theme="ink")
        lay = compute_layout(views, cfg, (80.0, 50.0, 20.0))
        img = QImage(594, 420, QImage.Format_ARGB32)
        p = QPainter(img)
        try:
            p.scale(2.0, 2.0)
            render_sheet(p, lay, lay.tiles[0], cfg, "detail_test.step")
        finally:
            p.end()
        with tempfile.TemporaryDirectory() as td:
            out = os.path.join(td, "drafting.dxf")
            export_dxf(out, lay, cfg, "detail_test.step")
            with open(out, encoding="utf-8", errors="ignore") as f:
                txt = f.read()
            self.assertIn("+0.05/-0.02", txt)
            self.assertIn("Ra 1.6", txt)
            self.assertIn("DETALLE A (2:1)", txt)

    def test_v210_i18n_all_languages(self):
        keys = [
            "Marco con coordenadas (ISO 5457 / IRAM 4504)",
            "Margen de archivado (25 mm izq.)",
            "Tolerancia general:",
            "Masa estimada (material):",
            "Detalle",
            "Tolerancia (±)...",
        ]
        for lang in ("en", "pt", "de", "fr", "it", "zh", "ja"):
            for k in keys:
                self.assertNotEqual(translate_text(k, lang), k, f"Missing {lang} translation for {k!r}")


if __name__ == "__main__":
    unittest.main()

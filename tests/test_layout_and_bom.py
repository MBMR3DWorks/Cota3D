import os
import re
import sys
import tempfile
import unittest

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from engine import BomEntry, PartAnchor2D, ProjectedView
from layout import (
    BlueprintConfig,
    ORTHO_VIEWS,
    TitleBlockData,
    bom_table_metrics,
    compute_layout,
    compute_layouts_with_assembly,
)
from renderer import THEMES, _draw_bom_table, export_pdf, export_pngs


def _make_view(name: str, label: str, w: float, h: float, is_exp: bool = False) -> ProjectedView:
    lines = [np.array([[0.0, 0.0], [w, 0.0], [w, h], [0.0, h], [0.0, 0.0]], dtype=np.float64)]
    anchors = []
    if is_exp:
        anchors = [
            PartAnchor2D(1, 0, "Base", (w * 0.3, h * 0.3), (0.0, w * 0.5, 0.0, h * 0.5)),
            PartAnchor2D(2, 1, "Tapa", (w * 0.7, h * 0.7), (w * 0.5, w, h * 0.5, h)),
        ]
    return ProjectedView(
        name=name,
        label=label,
        visible_lines=lines,
        hidden_lines=[],
        xmin=0.0,
        xmax=w,
        ymin=0.0,
        ymax=h,
        part_anchors=anchors,
    )


class TestLayoutAndBom(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication(sys.argv)

    def test_phase1_ortho_invariance(self):
        base_views = {
            "front": _make_view("front", "Frente", 50.0, 35.0),
            "top": _make_view("top", "Planta", 50.0, 30.0),
            "right": _make_view("right", "Perfil Der.", 30.0, 35.0),
        }
        with_sec = dict(base_views)
        with_sec["iso"] = _make_view("iso", "Isométrica", 70.0, 65.0)
        with_sec["cavalier"] = _make_view("cavalier", "Caballera", 80.0, 60.0)

        cfg = BlueprintConfig(scale=1.0, paper_size="A3", orientation="Landscape")
        lay1 = compute_layout(base_views, cfg)
        lay2 = compute_layout(with_sec, cfg)

        p1 = {pv.view.name: pv for pv in lay1.placed_views if pv.view.name in ORTHO_VIEWS}
        p2 = {pv.view.name: pv for pv in lay2.placed_views if pv.view.name in ORTHO_VIEWS}
        # Relative spacing between ortho views must stay identical regardless of huge secondary views
        dx1 = p1["front"].x - p1["right"].x
        dx2 = p2["front"].x - p2["right"].x
        dy1 = p1["top"].y - p1["front"].y
        dy2 = p2["top"].y - p2["front"].y
        self.assertAlmostEqual(dx1, dx2, places=3)
        self.assertAlmostEqual(dy1, dy2, places=3)

    def test_bom_adaptive_full_items_and_2col(self):
        for n_items, dw, dh, exp_cols in (
            (5, 277.0, 155.0, 1),
            (18, 277.0, 155.0, 1),
            (21, 277.0, 155.0, 1),
            (40, 277.0, 155.0, 2),
            (65, 190.0, 255.0, 1),
            (75, 190.0, 255.0, 2),
            (40, 128.0, 168.0, 1),  # Narrow A5 falls back gracefully to 1 column
        ):
            entries = [BomEntry(item_no=i, name=f"Pieza {i}", material="Al", quantity=1) for i in range(1, n_items + 1)]
            cfg = BlueprintConfig(show_bom=True, exploded_enabled=True, bom_entries=entries)
            w, h, n_cols, rows_pc, hdr_h, row_h = bom_table_metrics(cfg, dw, draw_h=dh)
            self.assertEqual(n_cols, exp_cols, f"Failed cols for n={n_items}, dw={dw}")
            self.assertGreater(w, 0.0)
            self.assertGreater(h, 0.0)
            if n_items in (5, 18, 21, 40) and dw >= 190.0:
                self.assertGreaterEqual(n_cols * rows_pc, n_items)

            img = QImage(600, 600, QImage.Format_RGB32)
            p = QPainter(img)
            _draw_bom_table(p, 5.0, 10.0, w, entries, THEMES["white"], n_cols=n_cols, rows_per_col=rows_pc, hdr_h=hdr_h, row_h=row_h)
            p.end()

    def test_separate_assembly_sheet_and_multisheet_export(self):
        views = {
            "front": _make_view("front", "Frente", 60.0, 40.0),
            "top": _make_view("top", "Planta", 60.0, 35.0),
            "exploded": _make_view("exploded", "Explotada", 80.0, 65.0, is_exp=True),
        }
        bom = [BomEntry(item_no=1, name="Base", quantity=1), BomEntry(item_no=2, name="Tapa", quantity=1)]
        cfg = BlueprintConfig(
            scale=1.0,
            paper_size="A4",
            orientation="Portrait",
            exploded_enabled=True,
            exploded_separate_sheet=True,
            show_balloons=True,
            show_bom=True,
            bom_entries=bom,
            title_block=TitleBlockData(style="compact"),
        )
        m_lay, m_cfg, a_lay, a_cfg = compute_layouts_with_assembly(views, cfg, (60.0, 35.0, 40.0), model_name="Caja.step")
        self.assertIsNotNone(a_lay)
        self.assertIsNotNone(a_cfg)
        self.assertTrue(all(pv.view.name != "exploded" for pv in m_lay.placed_views))
        self.assertEqual([pv.view.name for pv in a_lay.placed_views], ["exploded"])
        self.assertFalse(m_cfg.show_bom)
        self.assertTrue(a_cfg.show_bom)

        m_lay.paper_w, m_lay.paper_h = 210.0, 297.0
        a_lay.paper_w, a_lay.paper_h = 297.0, 210.0
        with tempfile.TemporaryDirectory() as tmpd:
            pdf_path = os.path.join(tmpd, "multi.pdf")
            export_pdf(pdf_path, m_lay, m_cfg, "Caja.step", extra_sheets=[(a_lay, a_cfg)])
            with open(pdf_path, "rb") as fh:
                n_pages = len(re.findall(rb"/Type\s*/Page\b", fh.read()))
            self.assertEqual(n_pages, 2)

            pngs = export_pngs(os.path.join(tmpd, "multi.png"), m_lay, m_cfg, "Caja.step", dpi=120, extra_sheets=[(a_lay, a_cfg)])
            self.assertEqual(len(pngs), 2)
            self.assertTrue(any(p.endswith("_Plano.png") for p in pngs))
            self.assertTrue(any(p.endswith("_Ensamble.png") for p in pngs))


if __name__ == "__main__":
    unittest.main()

import math
import os
import sys
import tempfile
import unittest

import ezdxf
import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import app as app_mod
from dxf_exporter import (
    LAYER_CONTORNOS,
    LAYER_COTAS,
    LAYER_EJES,
    LAYER_OCULTAS,
    LAYER_ROTULO,
    export_dxf,
)
from engine import BomEntry, PartAnchor2D, ProjectedView
from layout import BlueprintConfig, BlueprintLayout, CustomDimension, PlacedView, SheetTile
from renderer import ensure_technical_fonts_loaded, resolve_blueprint_font_family, resolve_blueprint_font_style


class TestDxfAndFontPhase4(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication(sys.argv)

    def test_font_loader_and_selector_fallback(self):
        with tempfile.TemporaryDirectory() as empty_dir:
            self.assertIsNone(ensure_technical_fonts_loaded(empty_dir))

        fam_mono = resolve_blueprint_font_family("mono")
        expected_mono = "Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono"
        self.assertEqual(fam_mono, expected_mono)

        fam_tech = resolve_blueprint_font_family("tecnico")
        self.assertIn("tecnico", fam_tech.lower())
        self.assertEqual(resolve_blueprint_font_style("tecnico", False)[1:], (False, False))
        self.assertEqual(resolve_blueprint_font_style("tecnico_italic", False)[1:], (False, True))
        self.assertEqual(resolve_blueprint_font_style("tecnico_bold", False)[1:], (True, False))
        self.assertEqual(resolve_blueprint_font_style("tecnico_bold_italic", False)[1:], (True, True))

    def test_mainwindow_font_selector(self):
        with tempfile.TemporaryDirectory() as tmpd:
            app_mod.CONFIG_PATH = os.path.join(tmpd, "config.json")
            app_mod.LOG_DIR = os.path.join(tmpd, "logs")
            app_mod.LOG_PATH = os.path.join(tmpd, "logs", "cota3d.log")
            app_mod.AUTOSAVE_DIR = os.path.join(tmpd, "autosave")

            win = app_mod.MainWindow()
            self.assertEqual(win.cmb_font.count(), 5)
            expected = ["tecnico", "tecnico_italic", "tecnico_bold", "tecnico_bold_italic", "mono"]
            for idx, exp in enumerate(expected):
                win.cmb_font.setCurrentIndex(idx)
                self.assertEqual(win._read_config().blueprint_font, exp)
            win.close()

    def test_export_dxf_layers_circles_arcs_dims_and_no_duplicates(self):
        thetas = np.linspace(0.0, 2.0 * math.pi, 33, dtype=np.float64)
        full_circle_poly = np.column_stack([20.0 + 6.0 * np.cos(thetas), 15.0 + 6.0 * np.sin(thetas)])
        arc_thetas = np.linspace(0.0, 0.5 * math.pi, 17, dtype=np.float64)
        arc_poly = np.column_stack([35.0 + 4.0 * np.cos(arc_thetas), 10.0 + 4.0 * np.sin(arc_thetas)])
        outer_rect = np.array([[0.0, 0.0], [50.0, 0.0], [50.0, 30.0], [0.0, 30.0], [0.0, 0.0]], dtype=np.float64)

        pv_view = ProjectedView(
            name="front",
            label="FRENTE (FRONT)",
            visible_lines=[outer_rect, full_circle_poly, arc_poly],
            hidden_lines=[np.array([[10.0, 0.0], [10.0, 30.0]], dtype=np.float64)],
            xmin=0.0,
            xmax=50.0,
            ymin=0.0,
            ymax=30.0,
            detected_circles=[
                (20.0, 15.0, 6.0, True, False, 0.0, 2.0 * math.pi),
                (35.0, 10.0, 4.0, False, False, 0.0, 0.5 * math.pi),
                (42.0, 22.0, 2.0, True, True, 0.0, 2.0 * math.pi),
            ],
        )
        pv = PlacedView(view=pv_view, x=30.0, y=40.0, w=50.0, h=30.0, scale=1.0)
        tile = SheetTile(col=0, row=0, code="A1", index=1, origin_x=0.0, origin_y=0.0, has_left=False, has_right=False, has_top=False, has_bottom=False)
        lay = BlueprintLayout(
            placed_views=[pv],
            tiles=[tile],
            effective_scale=1.0,
            paper_w=210.0,
            paper_h=297.0,
            draw_x=10.0,
            draw_y=10.0,
            draw_w=190.0,
            draw_h=263.0,
            title_h=14.0,
            canvas_w=190.0,
            canvas_h=263.0,
            model_dims_mm=(50.0, 30.0, 10.0),
        )
        cfg = BlueprintConfig(
            show_hidden=True,
            show_dimensions=True,
            show_centerlines=True,
            custom_dims=[
                CustomDimension(x1=30.0, y1=40.0, x2=80.0, y2=40.0, dist_mm=50.0, offset_mm=-6.0, kind="linear"),
                CustomDimension(x1=30.0, y1=70.0, x2=50.0, y2=70.0, x3=30.0, y3=50.0, dist_mm=90.0, kind="angle", radius_mm=10.0),
                CustomDimension(x1=50.0, y1=55.0, x2=70.0, y2=35.0, dist_mm=0.0, label="Ø12 Pasante", kind="note"),
            ],
        )

        with tempfile.TemporaryDirectory() as tmpd:
            dxf_path = os.path.join(tmpd, "pieza.dxf")
            written = export_dxf(dxf_path, lay, cfg, "pieza.step")
            self.assertEqual(written, [dxf_path])
            self.assertTrue(os.path.isfile(dxf_path))

            doc = ezdxf.readfile(dxf_path)
            self.assertEqual(doc.units, ezdxf.units.MM)
            for lyr in (LAYER_CONTORNOS, LAYER_OCULTAS, LAYER_EJES, LAYER_COTAS, LAYER_ROTULO):
                self.assertIn(lyr, doc.layers)

            msp = doc.modelspace()
            circles = [e for e in msp if e.dxftype() == "CIRCLE"]
            arcs = [e for e in msp if e.dxftype() == "ARC"]
            vis_polys = [e for e in msp if e.dxftype() == "LWPOLYLINE" and e.dxf.layer == LAYER_CONTORNOS]
            hid_lines = [e for e in msp if e.dxf.layer == LAYER_OCULTAS]
            ejes_lines = [e for e in msp if e.dxf.layer == LAYER_EJES]
            cotas_ents = [e for e in msp if e.dxf.layer == LAYER_COTAS]

            # 1 visible full circle + 1 hidden full circle (all exact CIRCLE entities)
            self.assertEqual(len(circles), 2)
            # 1 geometry ARC (CONTORNOS) + 1 angular dim ARC (COTAS)
            self.assertEqual(len([a for a in arcs if a.dxf.layer == LAYER_CONTORNOS]), 1)
            self.assertEqual(len([a for a in arcs if a.dxf.layer == LAYER_COTAS]), 1)
            # Only outer_rect stays on CONTORNOS as LWPOLYLINE (segmented circle/arc polylines were deduplicated!)
            self.assertEqual(len(vis_polys), 1)
            # Hidden line + hidden circle present on OCULTAS
            self.assertTrue(len(hid_lines) >= 2)
            # Centerlines present on EJES
            self.assertTrue(len(ejes_lines) >= 2)
            # Auto dims + custom dims present on COTAS
            self.assertTrue(any(e.dxftype() == "TEXT" for e in cotas_ents))

    def test_export_dxf_multisheet_main_plus_assembly_bom(self):
        tile = SheetTile(col=0, row=0, code="A1", index=1, origin_x=0.0, origin_y=0.0, has_left=False, has_right=False, has_top=False, has_bottom=False)
        v_main = ProjectedView(
            name="front", label="FRENTE",
            visible_lines=[np.array([[0.0, 0.0], [20.0, 0.0], [20.0, 20.0], [0.0, 20.0], [0.0, 0.0]], dtype=np.float64)],
            xmin=0.0, xmax=20.0, ymin=0.0, ymax=20.0,
        )
        lay_main = BlueprintLayout(
            placed_views=[PlacedView(view=v_main, x=40.0, y=50.0, w=20.0, h=20.0, scale=1.0)],
            tiles=[tile], effective_scale=1.0, paper_w=210.0, paper_h=297.0,
            draw_x=10.0, draw_y=10.0, draw_w=190.0, draw_h=263.0, title_h=14.0, canvas_w=190.0, canvas_h=263.0,
        )
        v_exp = ProjectedView(
            name="exploded", label="VISTA EXPLOTADA",
            visible_lines=[np.array([[10.0, 10.0], [30.0, 10.0], [30.0, 30.0], [10.0, 30.0], [10.0, 10.0]], dtype=np.float64)],
            trail_lines=[np.array([[20.0, 20.0], [20.0, 45.0]], dtype=np.float64)],
            part_anchors=[PartAnchor2D(item_no=1, part_index=0, definition_name="Cuerpo", anchor_xy=(20.0, 20.0), bbox_2d=(10.0, 30.0, 10.0, 30.0))],
            xmin=0.0, xmax=40.0, ymin=0.0, ymax=40.0,
        )
        lay_asm = BlueprintLayout(
            placed_views=[PlacedView(view=v_exp, x=60.0, y=70.0, w=40.0, h=40.0, scale=1.0)],
            tiles=[tile], effective_scale=1.0, paper_w=210.0, paper_h=297.0,
            draw_x=10.0, draw_y=10.0, draw_w=190.0, draw_h=263.0, title_h=14.0, canvas_w=190.0, canvas_h=263.0,
        )
        cfg_main = BlueprintConfig(show_bom=False, show_balloons=False)
        cfg_asm = BlueprintConfig(
            exploded_enabled=True, show_bom=True, show_balloons=True,
            bom_entries=[BomEntry(item_no=1, name="Cuerpo", material="PLA", quantity=1)],
        )

        with tempfile.TemporaryDirectory() as tmpd:
            base_dxf = os.path.join(tmpd, "ensamble.dxf")
            written = export_dxf(base_dxf, lay_main, cfg_main, "ensamble.step", extra_sheets=[(lay_asm, cfg_asm)])
            self.assertEqual(
                written,
                [os.path.join(tmpd, "ensamble_Plano.dxf"), os.path.join(tmpd, "ensamble_Ensamble.dxf")],
            )
            doc_asm = ezdxf.readfile(written[1])
            msp_asm = doc_asm.modelspace()
            self.assertTrue(any(e.dxftype() == "CIRCLE" and e.dxf.layer == LAYER_ROTULO for e in msp_asm))
            self.assertTrue(any(e.dxftype() == "TEXT" and "Cuerpo" in e.dxf.text for e in msp_asm))
            self.assertTrue(any(e.dxftype() == "LINE" and e.dxf.layer == LAYER_EJES for e in msp_asm))


if __name__ == "__main__":
    unittest.main()

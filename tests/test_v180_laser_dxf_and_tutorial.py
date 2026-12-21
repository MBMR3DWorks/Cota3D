import os
import tempfile
import unittest

import ezdxf
import numpy as np
from PySide6.QtWidgets import QApplication

from dialogs import QuickStartDialog, _QUICKSTART_I18N
from dxf_exporter import LAYER_CONTORNOS, _optimize_dxf_paths, export_dxf
from engine import ProjectedView
from i18n_ui_full import translate_text
from layout import BlueprintConfig, compute_layout


class TestV180LaserDxfAndTutorial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication([])

    def test_optimize_dxf_paths_dedup_collinear_and_close_loop(self):
        raw_polys = [
            [(0.0, 0.0), (5.0, 0.0)],
            [(5.0, 0.0), (10.0, 0.0)],
            [(2.0, 0.0), (8.0, 0.0)],      # overlapping duplicate on bottom edge
            [(10.0, 0.0), (10.0, 10.0)],
            [(10.0, 10.0), (10.0, 0.0)],   # reversed exact duplicate
            [(10.0, 10.0), (0.0, 10.0)],
            [(0.0, 10.0), (0.0, 5.0)],
            [(0.0, 5.0), (0.0, 0.0)],
        ]
        chains = _optimize_dxf_paths(raw_polys)
        self.assertEqual(len(chains), 1)
        pts, closed = chains[0]
        self.assertTrue(closed)
        self.assertEqual(len(pts), 4)

    def test_laser_only_dxf_emits_only_closed_contornos_and_circles(self):
        v_front = ProjectedView(
            name="front",
            label="FRENTE",
            visible_lines=[
                np.array([[0.0, 0.0], [10.0, 0.0]], dtype=float),
                np.array([[10.0, 0.0], [20.0, 0.0]], dtype=float),
                np.array([[20.0, 0.0], [20.0, 10.0]], dtype=float),
                np.array([[20.0, 10.0], [0.0, 10.0]], dtype=float),
                np.array([[0.0, 10.0], [0.0, 0.0]], dtype=float),
            ],
            hidden_lines=[np.array([[5.0, 0.0], [5.0, 10.0]], dtype=float)],
            xmin=0.0,
            xmax=20.0,
            ymin=0.0,
            ymax=10.0,
            detected_circles=[(10.0, 5.0, 2.5, True, False, 0.0, 6.283185)],
        )
        cfg = BlueprintConfig(scale=1.0, show_hidden=True, show_dimensions=True)
        lay = compute_layout({"front": v_front}, cfg, (20.0, 10.0, 10.0))
        with tempfile.TemporaryDirectory() as td:
            p_laser = os.path.join(td, "plate_laser.dxf")
            export_dxf(p_laser, lay, cfg, "plate.step", laser_only=True)
            doc = ezdxf.readfile(p_laser)
            ents = list(doc.modelspace())
            layers = {e.dxf.layer for e in ents}
            types = sorted(e.dxftype() for e in ents)
            self.assertEqual(layers, {LAYER_CONTORNOS})
            self.assertEqual(types, ["CIRCLE", "LWPOLYLINE"])
            lw = [e for e in ents if e.dxftype() == "LWPOLYLINE"][0]
            self.assertTrue(lw.closed)
            self.assertEqual(len(list(lw.get_points())), 4)

    def test_quickstart_dialog_and_new_i18n_all_8_languages(self):
        for lang in ("es", "en", "pt", "de", "fr", "it", "zh", "ja"):
            self.assertIn(lang, _QUICKSTART_I18N)
            dlg = QuickStartDialog(parent=None, show_dont_show=True)
            dlg._lang = lang
            dlg._tr = _QUICKSTART_I18N[lang]
            for pg in range(3):
                dlg._page_idx = pg
                dlg._refresh_page()
                self.assertGreater(len(dlg.lbl_page_title.text()), 4)
                self.assertGreater(len(dlg.lbl_bullets.text()), 20)
            dlg.anim._timer.stop()
            dlg.close()

            t_laser = translate_text("DXF Láser / CAM (solo contornos 1:1)", lang)
            t_tut = translate_text("🎓 Tutorial rápido", lang)
            self.assertTrue(len(t_tut) > 5)
            if lang != "es":
                self.assertNotEqual(t_laser, "DXF Láser / CAM (solo contornos 1:1)")


if __name__ == "__main__":
    unittest.main()

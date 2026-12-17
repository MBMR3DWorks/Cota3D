import json
import os
import sys
import tempfile
import unittest

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import app as app_mod
from canvas import BlueprintCanvas
from engine import LoadedModel, ModelPart, PartAnchor2D, ProjectedView
from layout import BlueprintConfig, BlueprintLayout, PlacedView, build_sheet_configs
from renderer import compute_exploded_balloons


class TestBalloonsPhase3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._app = QApplication.instance() or QApplication(sys.argv)

    @staticmethod
    def _sample_exploded_pv() -> tuple[PlacedView, BlueprintLayout]:
        anc1 = PartAnchor2D(item_no=1, part_index=0, definition_name="Base", anchor_xy=(15.0, 15.0), bbox_2d=(10.0, 20.0, 10.0, 20.0))
        anc2 = PartAnchor2D(item_no=2, part_index=1, definition_name="Tapa", anchor_xy=(45.0, 15.0), bbox_2d=(40.0, 50.0, 10.0, 20.0))
        pv_view = ProjectedView(
            name="exploded",
            label="VISTA EXPLOTADA",
            visible_lines=[
                np.array([[10.0, 10.0], [20.0, 10.0], [20.0, 20.0], [10.0, 20.0], [10.0, 10.0]], dtype=np.float64),
                np.array([[40.0, 10.0], [50.0, 10.0], [50.0, 20.0], [40.0, 20.0], [40.0, 10.0]], dtype=np.float64),
            ],
            hidden_lines=[],
            xmin=0.0,
            xmax=60.0,
            ymin=0.0,
            ymax=30.0,
            part_anchors=[anc1, anc2],
        )
        pv = PlacedView(view=pv_view, x=55.0, y=55.0, w=60.0, h=30.0, scale=1.0)
        lay = BlueprintLayout(
            placed_views=[pv],
            paper_w=210.0,
            paper_h=297.0,
            draw_x=10.0,
            draw_y=10.0,
            draw_w=190.0,
            draw_h=263.0,
            title_h=14.0,
            canvas_w=190.0,
            canvas_h=263.0,
        )
        return pv, lay

    def test_compute_exploded_balloons_offsets_clamp_and_reanchor(self):
        pv, lay = self._sample_exploded_pv()
        cfg_auto = BlueprintConfig(show_balloons=True, show_calibration=False)
        auto_list = {b[0]: b for b in compute_exploded_balloons(pv, cfg_auto, layout=lay)}
        self.assertIn(1, auto_list)
        _, _ax1, _ay1, bx1_auto, by1_auto, r_b, _ = auto_list[1]

        # Shift balloon 1 cleanly to the right side (+25, +5) and balloon 2 way outside sheet bounds
        cfg_man = BlueprintConfig(
            show_balloons=True,
            show_calibration=False,
            balloon_offsets={1: (25.0, 5.0), 2: (-500.0, -500.0)},
        )
        man_list = {b[0]: b for b in compute_exploded_balloons(pv, cfg_man, layout=lay)}

        item1 = man_list[1]
        self.assertAlmostEqual(item1[3], bx1_auto + 25.0, places=3)
        self.assertAlmostEqual(item1[4], by1_auto + 5.0, places=3)
        # Re-anchored leader point must lie inside/on part 1 bbox [rx0..rx1] = [65.0..75.0]
        # and face the moved balloon position (right of part center 70.0)
        rx_center_1 = 55.0 + (15.0 - 0.0) * 1.0
        if item1[3] > rx_center_1 + 1.0:
            self.assertGreater(item1[1], rx_center_1)

        # Balloon 2 clamped strictly inside drawable sheet margins
        item2 = man_list[2]
        sheet_x0 = r_b + 1.5
        sheet_y0 = r_b + 1.5
        self.assertAlmostEqual(item2[3], sheet_x0, places=3)
        self.assertAlmostEqual(item2[4], sheet_y0, places=3)

    def test_build_sheet_configs_preserves_balloon_offsets_on_assembly_sheet(self):
        cfg = BlueprintConfig(
            exploded_enabled=True,
            exploded_separate_sheet=True,
            balloon_offsets={1: (12.5, -4.0), 3: (-6.0, 9.5)},
        )
        cfg_main, cfg_asm = build_sheet_configs(cfg, main_tiles=1, model_name="ensamble.step")
        self.assertEqual(cfg_main.balloon_offsets, {})
        self.assertEqual(cfg_asm.balloon_offsets, {1: (12.5, -4.0), 3: (-6.0, 9.5)})

    def test_canvas_hit_test_balloon(self):
        from layout import SheetTile
        pv, lay = self._sample_exploded_pv()
        lay.tiles = [SheetTile(col=0, row=0, code="A1", index=1, origin_x=0.0, origin_y=0.0, has_left=False, has_right=False, has_top=False, has_bottom=False)]
        cfg = BlueprintConfig(show_balloons=True, show_calibration=False, balloon_offsets={1: (20.0, 10.0)})
        canvas = BlueprintCanvas()
        canvas.resize(800, 1000)
        canvas.set_blueprint(lay, cfg, "ensamble.step", reset_view=True)

        balloons = compute_exploded_balloons(pv, cfg, layout=lay)
        b1 = [b for b in balloons if b[0] == 1][0]
        sp = canvas._canvas_mm_to_screen(b1[3], b1[4])
        self.assertIsNotNone(sp)
        hit = canvas._hit_test_balloon(sp)
        self.assertIsNotNone(hit)
        self.assertEqual(hit[0], 1)

        # Tool modes suppress direct balloon dragging
        canvas.set_measure_mode(True)
        self.assertIsNone(canvas._hit_test_balloon(sp))

    def test_mainwindow_balloon_commit_reset_undo_and_serialize(self):
        with tempfile.TemporaryDirectory() as tmpd:
            app_mod.CONFIG_PATH = os.path.join(tmpd, "config.json")
            app_mod.LOG_DIR = os.path.join(tmpd, "logs")
            app_mod.LOG_PATH = os.path.join(tmpd, "logs", "cota3d.log")
            app_mod.AUTOSAVE_DIR = os.path.join(tmpd, "autosave")

            win = app_mod.MainWindow()
            win.model = LoadedModel(
                filepath=os.path.join(tmpd, "ensamble.step"),
                filename="ensamble.step",
                kind="cad",
                parts=[ModelPart(name="Base", kind="cad", shape=None, enabled=True)],
            )
            win._reset_undo_history()

            win._on_balloon_offset_committed(1, 10.25, -5.5)
            win._on_balloon_offset_committed(2, -4.0, 8.0)
            self.assertEqual(win.balloon_offsets, {1: (10.25, -5.5), 2: (-4.0, 8.0)})
            self.assertEqual(win.canvas.config.balloon_offsets, {1: (10.25, -5.5), 2: (-4.0, 8.0)})

            # Single balloon reset + Undo/Redo check
            win._on_balloon_offset_reset(1)
            self.assertEqual(win.balloon_offsets, {2: (-4.0, 8.0)})

            win._on_undo_dim()
            self.assertEqual(win.balloon_offsets, {1: (10.25, -5.5), 2: (-4.0, 8.0)})

            win._on_redo_dim()
            self.assertEqual(win.balloon_offsets, {2: (-4.0, 8.0)})

            # Reset all balloons
            win._on_balloon_offset_reset(-1)
            self.assertEqual(win.balloon_offsets, {})
            win._on_undo_dim()
            self.assertEqual(win.balloon_offsets, {2: (-4.0, 8.0)})

            # .cota3d serialization round-trip (str keys -> int keys)
            win._save_active_tab_state()
            tab = win._active_tab()
            proj_path = os.path.join(tmpd, "ensamble.cota3d")
            payload = win._serialize_tab_project(tab, proj_path)
            raw_json = json.loads(json.dumps(payload))
            self.assertEqual(raw_json["balloon_offsets"], {"2": [-4.0, 8.0]})

            parsed = {
                int(k): (float(v[0]), float(v[1]))
                for k, v in raw_json["balloon_offsets"].items()
            }
            self.assertEqual(parsed, {2: (-4.0, 8.0)})
            win.close()


if __name__ == "__main__":
    unittest.main()

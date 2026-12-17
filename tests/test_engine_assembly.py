import unittest

import numpy as np

from engine import (
    LoadedModel,
    ModelPart,
    _build_named_cad_solids,
    _extract_step_solid_names_from_text,
    _project_mesh_view,
    compute_explosion_offsets,
)


def _box_mesh(x0, x1, y0, y1, z0, z1):
    v = np.array(
        [
            [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
            [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
        ],
        dtype=np.float64,
    )
    f = np.array(
        [
            [0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
            [0, 1, 5], [0, 5, 4], [1, 2, 6], [1, 6, 5],
            [2, 3, 7], [2, 7, 6], [3, 0, 4], [3, 4, 7],
        ],
        dtype=np.int32,
    )
    return v, f


class TestEngineAssembly(unittest.TestCase):
    def test_extract_step_solid_names_and_grouping(self):
        step_txt = (
            "#10 = MANIFOLD_SOLID_BREP('Carcasa_Base',#11);\n"
            "#20 = MANIFOLD_SOLID_BREP('Tornillo M3''s',#21);\n"
            "#30 = MANIFOLD_SOLID_BREP('Tornillo M3''s',#31);\n"
            "#40 = BREP_WITH_VOIDS('',#41,(#42));\n"
        )
        names = _extract_step_solid_names_from_text(step_txt)
        self.assertEqual(names, ["Carcasa_Base", "Tornillo M3's", "Tornillo M3's", ""])

        parts = _build_named_cad_solids([object()] * 4, names)
        self.assertEqual([p.definition_name for p in parts], ["Carcasa_Base", "Tornillo M3's", "Tornillo M3's", "Sólido 4"])
        self.assertEqual([p.name for p in parts], ["Carcasa_Base", "Tornillo M3's", "Tornillo M3's #2", "Sólido 4"])

    def test_smart_explode_perpendicular_lid_and_cavalier_mesh(self):
        v_base, f_base = _box_mesh(0.0, 120.0, 0.0, 50.0, 0.0, 15.0)
        v_lid, f_lid = _box_mesh(2.0, 118.0, 2.0, 48.0, 15.0, 19.0)
        v_lcap, f_lcap = _box_mesh(-8.0, 0.0, 2.0, 48.0, 0.0, 19.0)
        v_rcap, f_rcap = _box_mesh(120.0, 128.0, 2.0, 48.0, 0.0, 19.0)

        m = LoadedModel(
            filepath="XboxSlim.step",
            filename="XboxSlim.step",
            kind="mesh",
            parts=[
                ModelPart(name="Base", kind="mesh", vertices=v_base, faces=f_base),
                ModelPart(name="Lid", kind="mesh", vertices=v_lid, faces=f_lid),
                ModelPart(name="LeftCap", kind="mesh", vertices=v_lcap, faces=f_lcap),
                ModelPart(name="RightCap", kind="mesh", vertices=v_rcap, faces=f_rcap),
            ],
        )
        offs, trails = compute_explosion_offsets(m, explode_factor=1.0, explode_mode="auto")
        self.assertEqual(len(offs), 4)
        self.assertGreater(offs[1][2], 20.0)
        self.assertLess(abs(offs[1][0]), 1.0)
        self.assertLess(offs[2][0], -20.0)
        self.assertGreater(offs[3][0], 20.0)
        self.assertEqual(len(trails), 3)

        pv_cav = _project_mesh_view([(v_base, f_base)], "cavalier", crease_angle_deg=26.0, include_hidden=False)
        self.assertGreater(len(pv_cav.visible_lines), 0)
        self.assertEqual(len(pv_cav.hidden_lines), 0)


if __name__ == "__main__":
    unittest.main()

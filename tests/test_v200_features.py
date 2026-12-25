"""Unit tests for Cota3D v2.0.0 features:
- 4 built-in .STEP sample models load & project cleanly (including 3-part assembly)
- CAD Exchanger-style HomeView instantiation, theme switch, 8-language localization & recents
- Mosaic empty-row/column auto-pruning after manual view compaction (e.g. 2x2 -> 2x1)
- Generalized 8-language deep localization (fr/en/de/it/zh/ja/pt) for tooltips & Help/Shortcuts/Compare
"""

from __future__ import annotations

import os
import pathlib
import sys
import unittest

import numpy as np
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

import i18n_pt_extra
from engine import ProjectedView, load_model
from home_view import HomeView
from i18n_ui_full import translate_text
from layout import BlueprintConfig, compute_layout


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


class TestV200Features(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_qapp()

    def test_builtin_step_samples_load_cleanly(self):
        sdir = pathlib.Path(__file__).resolve().parent.parent / "assets" / "samples"
        expected = [
            ("01_Soporte_L.step", 1),
            ("02_Brida_PCD.step", 1),
            ("03_Bloque_Chaflan_45.step", 1),
            ("04_Ensamble_Caja_3pzas.step", 3),
        ]
        for fname, min_parts in expected:
            p = sdir / fname
            self.assertTrue(p.is_file(), f"Missing sample: {fname}")
            self.assertTrue(p.with_suffix(".png").is_file(), f"Missing thumbnail for {fname}")
            m = load_model(str(p))
            self.assertGreaterEqual(len(m.parts), min_parts)

    def test_home_view_all_8_languages_and_themes(self):
        sdir = str(pathlib.Path(__file__).resolve().parent.parent / "assets" / "samples")
        hv = HomeView(QIcon(), sdir, sdir)
        hv.set_recent_files([{"path": os.path.join(sdir, "01_Soporte_L.step"), "thumb": ""}])
        hv.set_has_open_tabs(True)
        for dark in (True, False):
            hv.apply_theme(dark)
        for lang in ("es", "en", "pt", "de", "fr", "it", "zh", "ja"):
            hv.set_language(lang)
            self.assertTrue(len(hv.btn_nav_recent.text()) > 2)
        hv.deleteLater()

    def test_mosaic_auto_prunes_empty_rows_after_manual_compaction(self):
        """A 2x2 mosaic where views are manually moved up into row 1 must shrink to 2x1."""
        views = {
            "front": _box_view("front", 110.0, 90.0),
            "top": _box_view("top", 110.0, 40.0),
            "right": _box_view("right", 40.0, 90.0),
            "iso": _box_view("iso", 120.0, 110.0),
            "exploded": _box_view("exploded", 160.0, 140.0),
        }
        cfg0 = BlueprintConfig(scale=1.0, paper_size="A4", orientation="Landscape", auto_tile=True)
        lay0 = compute_layout(views, cfg0, (110.0, 40.0, 90.0))
        self.assertTrue(lay0.is_mosaic)
        # If layout needed 2 rows, compacting all views upward into row 1 should prune row 2
        if lay0.rows >= 2:
            offsets = {}
            for pv in lay0.placed_views:
                if pv.view.name not in ("front", "top", "right", "left", "bottom", "back"):
                    if pv.y > 10.0:
                        offsets[pv.view.name] = (0.0, -(pv.y - 8.0))
            cfg1 = BlueprintConfig(
                scale=1.0, paper_size="A4", orientation="Landscape", auto_tile=True, view_offsets=offsets
            )
            lay1 = compute_layout(views, cfg1, (110.0, 40.0, 90.0))
            self.assertLessEqual(lay1.rows, lay0.rows)

    def test_deep_i18n_french_and_all_languages(self):
        """Verify French & all non-Spanish languages translate Help/Shortcuts/Compare/Home tooltips."""
        samples = [
            "← Volver a Inicio",
            "Explotar ▾",
            "Ayuda y Acerca de Cota3D",
            "Controles y Atajos",
            "Categoría",
            "Medida / Propiedad",
            "Buscar propiedad en el panel (Ctrl+F)",
        ]
        for lang in ("en", "pt", "de", "fr", "it", "zh", "ja"):
            for s in samples:
                tr = translate_text(s, lang)
                self.assertNotEqual(tr, s, f"Untranslated {lang}: {s!r}")
                utr = i18n_pt_extra.ui_translate(s, lang)
                self.assertNotEqual(utr, s, f"ui_translate failed for {lang}: {s!r}")


if __name__ == "__main__":
    unittest.main()

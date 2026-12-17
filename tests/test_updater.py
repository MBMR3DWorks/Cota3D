import os
import tempfile
import unittest
import zipfile

from app import _global_title_block_defaults
from layout import TitleBlockData
from updater import is_newer_version, parse_version, prepare_and_launch_install


class TestUpdaterAndTitleDefaults(unittest.TestCase):
    def test_version_comparison(self):
        self.assertEqual(parse_version("v1.4.0"), (1, 4, 0))
        self.assertTrue(is_newer_version("1.5.0", "1.4.0"))
        self.assertFalse(is_newer_version("1.4.0", "1.4.0"))
        self.assertFalse(is_newer_version("1.3.9", "1.4.0"))

    def test_windows_ps1_and_linux_sh_scripts(self):
        with tempfile.TemporaryDirectory() as tmpd:
            fake_exe = os.path.join(tmpd, "app", "Cota3D.exe")
            os.makedirs(os.path.dirname(fake_exe), exist_ok=True)
            fake_inst = os.path.join(tmpd, "Instalar_Cota3D.exe")
            with open(fake_inst, "wb") as fh:
                fh.write(b"MZ")

            sc, _, ps1_inst = prepare_and_launch_install(fake_inst, "win_installer", exe_path=fake_exe, pid=12345, launch=False)
            self.assertTrue(sc)
            self.assertTrue(ps1_inst.endswith(".ps1"))
            with open(ps1_inst, "r", encoding="utf-8-sig") as fh:
                txt = fh.read()
            self.assertIn("Get-Process -Id $oldPid", txt)
            self.assertNotIn("tasklist", txt)
            self.assertNotIn("find /I", txt)
            os.remove(ps1_inst)

            zip_path = os.path.join(tmpd, "Cota3D_Portable.zip")
            with zipfile.ZipFile(zip_path, "w") as zf:
                zf.writestr("Cota3D/Cota3D.exe", b"MZ")
            sc2, _, ps1_port = prepare_and_launch_install(zip_path, "win_portable", exe_path=fake_exe, pid=12346, launch=False)
            self.assertTrue(sc2)
            self.assertTrue(ps1_port.endswith(".ps1"))
            with open(ps1_port, "r", encoding="utf-8-sig") as fh:
                txt2 = fh.read()
            self.assertIn("robocopy", txt2)
            self.assertNotIn("tasklist", txt2)
            os.remove(ps1_port)

    def test_global_title_block_defaults_clears_per_doc_fields(self):
        tb = TitleBlockData(
            style="iram",
            header="MI ESTUDIO",
            author="Rodrigo Gelso",
            project="TOYOTA CRESSIDA",
            title="TOYOTA CRESSIDA RX60 '81",
            sheet_no="LÁMINA Nº 3",
            reviewer="J. Pérez",
            material="PLA+",
            date_str="01/12/2026",
        )
        g = _global_title_block_defaults(tb)
        self.assertEqual(g.style, "iram")
        self.assertEqual(g.header, "MI ESTUDIO")
        self.assertEqual(g.author, "Rodrigo Gelso")
        self.assertEqual(g.reviewer, "J. Pérez")
        self.assertEqual(g.title, "")
        self.assertEqual(g.project, "")
        self.assertEqual(g.material, "")
        self.assertEqual(g.date_str, "")
        self.assertEqual(g.sheet_no, "LÁMINA Nº 1")


if __name__ == "__main__":
    unittest.main()

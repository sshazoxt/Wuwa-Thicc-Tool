import sys
from pathlib import Path
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
from mod_library_sources import has_recursive_geometry_source


class LibrarySources(unittest.TestCase):
    def test_nested_named_ini_and_hidden_draw(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p = root / 'UL' / '2.ini'
            p.parent.mkdir()
            p.write_text('[TextureOverrideComponent7]\n; drawindexed = 3, 0, 0\n')
            self.assertTrue(has_recursive_geometry_source(root))

    def test_overlay_and_disabled_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'help.ini').write_text('[CustomShaderDraw]\nDraw = 4,0\n')
            p = root / 'DISABLED_variant' / 'mod.ini'
            p.parent.mkdir()
            p.write_text('drawindexed = 3,0,0\n')
            (root / 'DISABLED_mod.ini').write_text('drawindexed = 3,0,0\n')
            self.assertFalse(has_recursive_geometry_source(root))

    def test_missing_and_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(has_recursive_geometry_source(tmp))
            self.assertFalse(has_recursive_geometry_source(Path(tmp) / 'missing'))

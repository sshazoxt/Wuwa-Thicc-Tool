"""Body input boundary: unchanged standard path, isolated complex snapshots."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
from test_body_discovery_02c import mesh, block
from wwmi_body_discovery import discover_bodies
from wwmi_body_input import body_input, select_body, export_body, copy_canonical_input
from cache_storage import is_private
from thicc_edit import parse_draws, load_bones


class BodyInputTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        self.root = self.workspace/'source'; self.root.mkdir()

    def snapshot(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_standard_passthrough(self):
        mesh(self.root, 'Meshes')
        (self.root/'mod.ini').write_text(block('Main','Meshes'))
        inventory,reports = discover_bodies(self.root)
        before = self.snapshot()
        with patch('wwmi_body_input.export_body', side_effect=AssertionError('Unexpected canonical copy')):
            with body_input(self.root,inventory,reports,inventory['bodies'][0]['body_key']) as (model,body,route):
                self.assertEqual(model,self.root)
                self.assertEqual(route,'direct')
                self.assertFalse(is_private(model))
        self.assertEqual(before,self.snapshot())

    def test_two_bodies_private_local_bones_and_hidden_draws(self):
        for i,folder in enumerate(('A','B')):
            mesh(self.root,folder+'/Meshes')
            (self.root/folder/'mod.ini').write_text(block('Main','Meshes',hidden=bool(i)))
        inventory,reports=discover_bodies(self.root)
        before=self.snapshot()
        a,b=inventory['bodies']
        with body_input(self.root,inventory,reports,a['body_key'],workspace=self.workspace) as (ma,ba,route):
            self.assertEqual(route,'canonical')
            self.assertTrue(is_private(ma))
            self.assertEqual(ba['detector_input'],'local_only_canonical')
            self.assertFalse((ma/'Meshes'/'BlendRemapVertexVG.buf').exists())
            with body_input(self.root,inventory,reports,b['body_key'],workspace=self.workspace) as (mb,bb,_):
                self.assertNotEqual(ma,mb)
                self.assertNotEqual(ba['body_key'],bb['body_key'])
                self.assertEqual(len(parse_draws(str(mb/'mod.ini'))),1)
                self.assertIn('; drawindexed', (mb/'mod.ini').read_text())
                self.assertNotIn('detector_input', b)
                self.assertEqual(load_bones(str(mb/'Meshes'),3)[0].shape,(3,8))
            self.assertFalse(mb.exists())
            self.assertTrue(ma.exists())
        self.assertFalse(ma.exists())
        self.assertEqual(before,self.snapshot())

    def test_reject_wrong_identity_and_source_workspace(self):
        mesh(self.root,'Meshes'); (self.root/'mod.ini').write_text(block('Main','Meshes'))
        inventory,reports=discover_bodies(self.root); b=inventory['bodies'][0]
        with self.assertRaises(ValueError): select_body(inventory,b['id'])
        with self.assertRaises(ValueError):
            with body_input(self.root,inventory,reports,b['body_key'],workspace=self.root,allow_direct=False): pass
        with self.assertRaises(ValueError): export_body(self.root,b,reports[b['id']],self.root/'output')
        self.assertFalse((self.root/'output').exists())

    def test_experiment_copy_isolated_and_validated(self):
        mesh(self.root,'Meshes'); (self.root/'mod.ini').write_text(block('Main','Meshes'))
        inventory,reports=discover_bodies(self.root); b=inventory['bodies'][0]
        canonical=self.workspace/'canonical'
        export_body(self.root,b,reports[b['id']],canonical)
        destination=self.workspace/'private'
        model=copy_canonical_input(canonical,destination,b)
        self.assertTrue(is_private(model))
        self.assertEqual(parse_draws(str(model/'mod.ini')),parse_draws(str(canonical/'mod.ini')))
        original=(canonical/'Meshes'/'Position.buf').read_bytes()
        (model/'Meshes'/'Position.buf').write_bytes(b'changed')
        self.assertEqual(original,(canonical/'Meshes'/'Position.buf').read_bytes())
        with self.assertRaises(ValueError): copy_canonical_input(canonical,destination,b)

    def test_failed_body_does_not_hide_inventory(self):
        mesh(self.root,'Meshes'); (self.root/'mod.ini').write_text(block('Main','Meshes').replace('3, 0, 0','3, 99, 0'))
        inventory,reports=discover_bodies(self.root); b=inventory['bodies'][0]
        self.assertEqual(len(b['draws']),1)
        with self.assertRaises(ValueError):
            with body_input(self.root,inventory,reports,b['body_key']): pass

if __name__=='__main__': unittest.main()

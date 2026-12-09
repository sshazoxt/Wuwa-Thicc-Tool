"""Universal resource discovery, without changing ordinary analysis readers."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
from wwmi_body_discovery import discover_bodies
from wwmi_multibuffer import resource_report, analysis_inputs, geometry_signature
from mod_library_sources import has_recursive_geometry_source


def mesh(root, name):
    folder = root / name
    folder.mkdir(parents=True, exist_ok=True)
    np.array([[0, 0, 0], [1, 0, 1], [0, 1, 2]], dtype='<f4').tofile(folder/'Position.buf')
    np.zeros((3,8), dtype='i1').tofile(folder/'Vector.buf')
    np.arange(3, dtype='<u4').tofile(folder/'Index.buf')
    blend = np.zeros((3,16), dtype='u1'); blend[:,8] = 255
    blend.tofile(folder/'Blend.buf')
    return folder


def block(prefix, folder, component=3, obj='abc12345', hidden=False):
    lines = []
    for name, stride, fmt in [('Position',12,'R32G32B32_FLOAT'), ('Vector',8,'R8G8B8A8_SNORM'), ('Index',None,'R32_UINT'), ('Blend',16,'R8_UINT')]:
        lines.extend([f'[Resource{prefix}{name}]', f'filename = {folder}/{name}.buf', f'format = DXGI_FORMAT_{fmt}'])
        if stride: lines.append(f'stride = {stride}')
    lines.extend([f'[TextureOverrideComponent{component}]', f'hash = {obj}',
                  f'vb0 = Resource{prefix}Position', f'vb1 = Resource{prefix}Vector',
                  f'vb4 = Resource{prefix}Blend', f'ib = Resource{prefix}Index',
                  '; Draw Body', ('; ' if hidden else '')+'drawindexed = 3, 0, 0'])
    return '\n'.join(lines)+'\n'


class BodyDiscoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'mod'; self.root.mkdir()

    def discover(self):
        result, reports = discover_bodies(self.root)
        json.dumps(result, allow_nan=False)
        return result, reports

    def test_standard_reader_and_signature_unchanged(self):
        mesh(self.root, 'Meshes')
        ini = self.root/'mod.ini'; ini.write_text(block('Main','Meshes'))
        report = resource_report(ini)
        signature = geometry_signature(analysis_inputs(ini))
        snapshot = {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result, reports = self.discover()
        self.assertEqual(len(result['bodies']), 1)
        self.assertEqual(len(result['morphology_groups']), 1)
        self.assertFalse(result['morphology_groups'][0]['linked'])
        self.assertEqual([dict(d, validation='size_validated') for d in reports['body_001']['draws']], report['draws'])
        self.assertIs(resource_report(ini), report)
        self.assertEqual(geometry_signature(analysis_inputs(ini)), signature)
        self.assertEqual(snapshot, {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_same_hash_separate_stable_keys_and_relocation(self):
        for folder in ('normal','other'):
            mesh(self.root, folder+'/Meshes')
            (self.root/folder/'mod.ini').write_text(block('Main','Meshes'))
        result, _ = self.discover()
        self.assertEqual(len(result['bodies']),2)
        keys = {b['ini']:b['body_key'] for b in result['bodies']}
        self.assertEqual(len(set(keys.values())),2)
        self.assertEqual(result['shared_physical_buffers'],{})
        mesh(self.root,'a_new/Meshes')
        (self.root/'a_new'/'mod.ini').write_text(block('Main','Meshes'))
        new,_ = self.discover()
        self.assertEqual(keys,{b['ini']:b['body_key'] for b in new['bodies'] if b['ini'] in keys})
        target = self.root.parent/'moved'; shutil.copytree(self.root,target)
        moved,_ = discover_bodies(target)
        self.assertEqual([b['body_key'] for b in new['bodies']], [b['body_key'] for b in moved['bodies']])

    def test_transitive_sharing_with_independent_fourth_body(self):
        for name in ('shared1','shared2','private'):
            mesh(self.root,name)
        for name in ('A','B','C','D'):
            (self.root/name).mkdir()
        (self.root/'A'/'mod.ini').write_text(block('One','../shared1'))
        (self.root/'B'/'mod.ini').write_text(block('One','../shared1')+block('Two','../shared2',4))
        (self.root/'C'/'mod.ini').write_text(block('Two','../shared2'))
        (self.root/'D'/'mod.ini').write_text(block('Three','../private'))
        result,_ = self.discover()
        self.assertEqual([len(g['members']) for g in result['morphology_groups']],[3,1])
        self.assertEqual(len(result['shared_physical_buffers']),4)
        self.assertNotIn('shared1/Index.buf',result['shared_physical_buffers'])

    def test_overlay_disabled_include_and_hidden(self):
        mesh(self.root,'Meshes')
        (self.root/'parts').mkdir()
        (self.root/'parts'/'body.ini').write_text(block('Main','../Meshes',hidden=True))
        (self.root/'mod.ini').write_text('[Include]\ninclude_recursive = parts\n[Constants]\nglobal $one=1\n[Constants]\nglobal $two=2\n[Present]\n[Present]\n')
        (self.root/'help.ini').write_text('[CustomShaderDraw]\ntopology=triangle_strip\nDraw=4,0\n')
        (self.root/'disabled_mod.ini').write_text(block('Main','Meshes'))
        result,_ = self.discover()
        self.assertTrue(result['inventory_complete'], result['issues'])
        self.assertEqual(len(result['bodies']),1)
        self.assertEqual(len(result['bodies'][0]['draws']),1)
        self.assertFalse(result['bodies'][0]['draws'][0]['visible'])
        kinds = {i['ini']:i['classification'] for i in result['inis']}
        self.assertEqual(kinds,{'help.ini':'auxiliary','mod.ini':'geometry_candidate','parts/body.ini':'included_dependency'})
        self.assertTrue(has_recursive_geometry_source(self.root))

    def test_separate_hashes_in_same_ini(self):
        mesh(self.root,'Meshes')
        (self.root/'mod.ini').write_text(block('Main','Meshes',0,obj='abc')+block('Alt','Meshes',1,obj='def'))
        result,_ = self.discover()
        self.assertEqual(len(result['bodies']),2)
        self.assertEqual([b['draws'][0]['component'] for b in result['bodies']],[0,1])
        self.assertTrue(result['morphology_groups'][0]['linked'])

    def test_failed_candidate_keeps_draws_and_possible_shared_destinations(self):
        mesh(self.root,'Meshes')
        (self.root/'a.ini').write_text(block('Main','Meshes'))
        (self.root/'b.ini').write_text(block('Main','Meshes').replace('drawindexed = 3, 0, 0','drawindexed = 3, 99, 0'))
        result,_ = self.discover()
        self.assertFalse(result['inventory_complete'])
        self.assertEqual(len(result['bodies'][1]['draws']),1)
        self.assertTrue(result['bodies'][1]['errors'])
        self.assertEqual(len(result['shared_physical_buffers']),2)
        self.assertFalse(result['morphology_groups'][0]['inventory_complete'])

    def test_duplicate_resource_not_silently_merged(self):
        mesh(self.root,'Meshes')
        (self.root/'mod.ini').write_text(block('Main','Meshes')+'[ResourceMainPosition]\nfilename = other.buf\n')
        result,_ = self.discover()
        self.assertFalse(result['inventory_complete'])
        self.assertFalse(result['bodies'])
        self.assertEqual(result['inis'][0]['classification'],'unresolved')

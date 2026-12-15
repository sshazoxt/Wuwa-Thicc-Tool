"""02J-I-D: actual independent producer, accepted consumer and provenance tests."""
import importlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import shutil
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'thicc_tool'))


def make_model(root):
    """Disposable old-format body with separate leg surfaces and torso rings."""
    from wwmi_ini import parse_draws
    from test_body_discovery_02c import block
    import cache_storage as storage
    root = Path(root)
    mesh = root / 'Meshes'
    mesh.mkdir(parents=True)
    points, triangles = [], []
    n = 40
    theta = np.arange(n) * (2 * np.pi / n)

    def rings(zs, x, rx, ry, y):
        start = len(points)
        for z in zs:
            points.extend(np.column_stack((x(z) + rx(z) * np.cos(theta),
                                           y(z) + ry(z) * np.sin(theta), np.full(n, z))))
        for i in range(len(zs) - 1):
            for j in range(n):
                a = start + i*n + j
                b = start + i*n + (j+1) % n
                triangles.extend(((a, b, a+n), (b, b+n, a+n)))

    for sign in (-1, 1):
        rings(np.arange(2., 75.),
              lambda z: sign*np.interp(z, [2,45,74], [9,9,9.5]),
              lambda z: np.interp(z, [2,15,32,46,65,74], [4,3,5.5,4,6.5,8]),
              lambda z: np.interp(z, [2,15,46,65,74], [4,3,4,6,7]), lambda z: 0.)
    rings(np.arange(74.,146.), lambda z: 0.,
          lambda z: np.interp(z,[74,82,95,108,126,145],[14,18,14,9,15,7]),
          lambda z: np.interp(z,[74,85,108,126,145],[8,11,5,8,5]),
          lambda z: np.interp(z,[74,85,108,145],[-1,-3,0,0]))
    P, T = np.asarray(points, dtype='<f4'), np.asarray(triangles, dtype='<u4')
    P.tofile(mesh/'Position.buf'); T.tofile(mesh/'Index.buf')
    V = np.zeros((len(P), 8), dtype='i1'); V[:,0] = V[:,5] = 127
    V.tofile(mesh/'Vector.buf')
    B = np.zeros((len(P),16), dtype='u1'); B[:,8] = 255
    B.tofile(mesh/'Blend.buf')
    ini = root/'mod.ini'
    ini.write_text(block('Main','Meshes').replace('drawindexed = 3, 0, 0', f'drawindexed = {T.size}, 0, 0'))
    name = next(iter(parse_draws(str(ini))))
    cfg = dict(skin=[name], anatomy=[name], move=[], freeze=[], virtual_subparts={}, landmarks={},
               amounts=dict(hips=.1, thighs=.1, butt=.1, calves=.1), surface_rounding=False,
               legacy_hip_repair=False)
    storage.write_section(root, 'thicc.json', cfg)
    return root, cfg


# A fresh process is necessary: sys.modules in the main suite may already
# contain ADS/Legacy. Block every actual engine import, not just its calls.
BLOCKER = '''
import importlib.abc, sys
class BlockMorphology(importlib.abc.MetaPathFinder):
    forbidden = {'thicc_edit','morphology_pipeline','morphology','wwmi_body_output','wwmi_unified_body',
                 'live_preview','morphology_library','generated_buffers','morphology_history'}
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in self.forbidden:
            raise AssertionError('Unexpected morphology import: '+fullname)
blocker = BlockMorphology()
sys.meta_path.insert(0, blocker)
'''


class IndependentDetectionTests(unittest.TestCase):
    def run_isolated(self, body):
        env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT/'thicc_tool'), str(ROOT/'tests'))))
        env.pop('THICC_SESSION_SOURCE_HASH', None)
        proc = subprocess.run([sys.executable, '-c', BLOCKER + body], cwd=ROOT,
                              env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
        self.assertEqual(proc.returncode, 0, proc.stdout+'\n'+proc.stderr)
        self.assertIn('02J-I-D TEST COMPLETED', proc.stdout)

    def test_real_worker_on_direct_and_prepared_bodies_without_engines(self):
        self.run_isolated('''
from pathlib import Path
import runpy, pickle, tempfile
import cache_storage as storage
from test_architecture_02ji_d import make_model
from wwmi_body_analysis import catalog, prepare_body
from wwmi_ini import find_ini, parse_draws
from accepted_context import read_accepted, read_settings
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp); storage.CACHE_ROOT = root/'cache'
    direct, cfg = make_model(root/'direct')
    source = root/'complex'
    make_model(source/'A'); make_model(source/'B')
    data = catalog(source)
    assert not data['direct'] and len(data['inventory']['bodies']) == 2
    models = [str(direct)]
    for row in data['inventory']['bodies']:
        model, _ = prepare_body(data, row['body_key'])
        name = next(iter(parse_draws(find_ini(model))))
        storage.write_section(model, 'thicc.json', dict(skin=[name], anatomy=[name]))
        models.append(model)
    for model in models:
        originals = {p.name:p.read_bytes() for p in (Path(model)/'Meshes').glob('*.buf')}
        for force in (True, False):
            out = root/'result.pkl'
            sys.argv = ['analysis_worker.py', model, str(out), 'diagnose'] + (['--force','--wardrobe','preserve'] if force else [])
            runpy.run_path('thicc_tool/analysis_worker.py', run_name='__main__')
            result = pickle.loads(out.read_bytes())
            assert result['ready'], result['warnings']
            assert result['_cache']['source'] == ('real' if force else 'full_cache')
            assert read_accepted(model, read_settings(model))['result']['ready']
            assert originals == {p.name:p.read_bytes() for p in (Path(model)/'Meshes').glob('*.buf')}
    assert not blocker.forbidden.intersection(sys.modules)
print('02J-I-D TEST COMPLETED')
''')

    def test_automatic_approval_and_explicit_proposal(self):
        self.run_isolated('''
from pathlib import Path
import tempfile
import cache_storage as storage
from test_architecture_02ji_d import make_model
from detection_pipeline import run_detection
from detection_cache import diagnose, accept_proposal
from wwmi_ini import find_ini
from accepted_context import read_accepted, read_settings
with tempfile.TemporaryDirectory() as tmp:
    storage.CACHE_ROOT = Path(tmp)/'cache'
    model, cfg = make_model(Path(tmp)/'mod')
    storage.write_section(model, 'thicc.json', {})
    result = diagnose(str(model), run_detection, find_ini)
    assert result['ready'] and read_accepted(model, read_settings(model))
    cfg = read_settings(model)
    result = diagnose(str(model), run_detection, find_ini, force=True)
    assert result['ready'] and result['_proposal']['cacheable']
    assert read_settings(model) == cfg
    accept_proposal(model, result, find_ini)
    assert read_accepted(model, read_settings(model))
    try: run_detection(str(model), 'dry')
    except ValueError: pass
    else: raise AssertionError('Detection accepted a deformation operation')
    assert not blocker.forbidden.intersection(sys.modules)
print('02J-I-D TEST COMPLETED')
''')

    def test_analysis_hash_does_not_depend_on_morphology_entry(self):
        import source_versions as versions
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)/'source'
            shutil.copytree(ROOT/'thicc_tool', folder, ignore=shutil.ignore_patterns('__pycache__','venv','cache'))
            before, _ = versions.inventory(folder)
            path = folder/'morphology_pipeline.py'
            path.write_text(path.read_text(encoding='utf-8')+'\nINDEPENDENT_TEST_CONSTANT = 123\n', encoding='utf-8')
            after, _ = versions.inventory(folder)
            for key in ('detection_hash','classification_hash','anatomy_hash','measurements_hash','analysis_hash'):
                self.assertEqual(before[key],after[key],key)
            self.assertNotEqual(before['ads_hash'],after['ads_hash'])
            self.assertNotEqual(before['legacy_hash'],after['legacy_hash'])

    def test_current_experiment_source_clones_compile(self):
        import thicc_edit as te
        import detection_pipeline as producer
        sys.path.insert(0, str(ROOT/'experiments'))
        try:
            variant = importlib.import_module('83_blend_centroid_midline')
            old = producer.build_anatomy
            self.assertTrue(callable(variant.production_variant(te)))
            self.assertIs(producer.build_anatomy, old)
            from _morph_ab import patched_run
            with patched_run([('    anatomy_v = context.union(anatomy_names)', '    anatomy_v = context.union(anatomy_names)')]):
                self.assertIsNot(producer.build_anatomy, old)
            self.assertIs(producer.build_anatomy, old)
        finally:
            sys.path.remove(str(ROOT/'experiments'))


if __name__ == '__main__':
    unittest.main()

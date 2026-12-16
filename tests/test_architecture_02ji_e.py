"""02J-I-E: production consumption without importing the anatomical producer."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

# Fresh interpreter: blocking calls on already-imported detector modules is
# insufficient to establish independence of the actual production entry.
BLOCK = '''
import importlib.abc, sys
class BlockDetection(importlib.abc.MetaPathFinder):
    forbidden = {'thicc_edit', 'detection_pipeline', 'detection_cache', 'detection002',
                 'wwmi_body_analysis', 'anatomical_reconstruction', 'skeleton',
                 'shape_recognition', 'surface_classifier', 'surface_evidence'}
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in self.forbidden:
            raise AssertionError('Unexpected Detection/legacy import: '+fullname)
blocker=BlockDetection()
sys.meta_path.insert(0, blocker)
'''

CREATE = '''
from pathlib import Path
import sys, pickle, shutil
import cache_storage as storage
from test_architecture_02ji_d import make_model
from test_body_discovery_02c import block
from detection_pipeline import run_detection
from detection_cache import diagnose
from wwmi_ini import find_ini, parse_draws
from wwmi_body_analysis import catalog, prepare_body
root=Path(sys.argv[1]); storage.CACHE_ROOT=root/'cache'
mod,cfg=make_model(root/'direct')
assert diagnose(str(mod),run_detection,find_ini,force=True,automatic_proposal=False)['ready']
# Two independently approved bodies referencing one shared physical pair.
source=root/'group'; source.mkdir()
shutil.copytree(mod/'Meshes',source/'Shared')
for name in ('Normal','Ultimate'):
    (source/name).mkdir()
    txt=(mod/'mod.ini').read_text().replace('Meshes/','../Shared/')
    (source/name/'mod.ini').write_text(txt)
data=catalog(source)
assert not data['direct'] and len(data['inventory']['bodies'])==2
for row in data['inventory']['bodies']:
    model,_=prepare_body(data,row['body_key'])
    part=next(iter(parse_draws(find_ini(model))))
    storage.write_section(model,'thicc.json',dict(cfg,skin=[part],anatomy=[part]))
    result=diagnose(str(model),run_detection,find_ini,force=True,automatic_proposal=False)
    assert result['ready'],result['warnings']
(root/'catalog.pkl').write_bytes(pickle.dumps(data))
print('CONTEXTS PUBLISHED')
'''

DIRECT = '''
from pathlib import Path
import sys, json, pickle, runpy
import numpy as np
import cache_storage as storage
from accepted_context import read_settings
from morphology_pipeline import run_morphology
from live_preview import run as live
root=Path(sys.argv[1]); storage.CACHE_ROOT=root/'cache'; mod=root/'direct'; mesh=mod/'Meshes'
original={p.name:p.read_bytes() for p in mesh.glob('*.buf')}
for engine in ('Legacy','Direct Section'):
    cfg=dict(read_settings(mod),morphology_engine=engine)
    storage.write_section(mod,'thicc.json',cfg)
    output=root/'result.pkl'
    sys.argv=['morphology_worker.py',str(mod),str(output),'dry']
    runpy.run_path('thicc_tool/morphology_worker.py',run_name='__main__')
    result=pickle.loads(output.read_bytes())
    assert np.isfinite(result['preview_positions']).all()
    assert result['preview_positions'].tobytes()!=original['Position.buf']
    assert {p.name:p.read_bytes() for p in mesh.glob('*.buf')}==original
    run_morphology(str(mod),'write')
    assert (mesh/'Position.buf').read_bytes()==result['preview_positions'].tobytes()
    assert (mesh/'Vector.buf').read_bytes()==result['generated_vectors'].tobytes()
    run_morphology(str(mod),'restore')
    assert {p.name:p.read_bytes() for p in mesh.glob('*.buf')}==original
work=root/'live';work.mkdir();(work/'request.json').write_text(json.dumps(read_settings(mod)))
live(str(mod),str(work))
assert np.load(work/'positions.npy').shape==result['preview_positions'].shape
assert {p.name:p.read_bytes() for p in mesh.glob('*.buf')}==original
assert not blocker.forbidden.intersection(sys.modules)
print('02J-I-E DIRECT COMPLETED')
'''

GROUP = '''
from pathlib import Path
import sys, pickle
import numpy as np
import cache_storage as storage
from wwmi_body_output import run, readiness
from morphology_library import _SESSION_RESULTS
from morphology_groups import load
from wwmi_body_resources import body_directory
root=Path(sys.argv[1]); storage.CACHE_ROOT=root/'cache'; source=root/'group'
data=pickle.loads((root/'catalog.pkl').read_bytes()); inv=data['inventory']
keys=[b['body_key'] for b in inv['bodies']]
assert all(ok for ok,_ in readiness(data).values()),readiness(data)
model=str(body_directory(source,keys[0])/'model')
from accepted_context import read_settings
params=load(source,inv,keys[0],model,read_settings(model))['parameters']
original={p.name:p.read_bytes() for p in (source/'Shared').glob('*.buf')}
preview=run(source,keys[0],'dry',params,known_catalog=data)
assert preview['bodies']==2 and not preview['provisional']
assert preview['positions'].tobytes()!=original['Position.buf']
assert {p.name:p.read_bytes() for p in (source/'Shared').glob('*.buf')}==original
applied=run(source,keys[1],'write',params,known_catalog=data)
assert applied['changed']>=1
assert (source/'Shared'/'Position.buf').read_bytes()==preview['positions'].tobytes()
run(source,keys[1],'restore',{},known_catalog=data)
assert {p.name:p.read_bytes() for p in (source/'Shared').glob('*.buf')}==original
assert not blocker.forbidden.intersection(sys.modules)
print('02J-I-E GROUP COMPLETED')
'''


class IndependentMorphologyTests(unittest.TestCase):
    def execute(self, code, root, marker):
        env=dict(os.environ, PYTHONPATH=os.pathsep.join((str(ROOT/'thicc_tool'),str(ROOT/'tests'))))
        env.pop('THICC_SESSION_SOURCE_HASH',None)
        p=subprocess.run([sys.executable,'-c',code,str(root)],cwd=ROOT,env=env,
                         capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120)
        self.assertEqual(p.returncode,0,p.stdout+'\n'+p.stderr)
        self.assertIn(marker,p.stdout)
        return p.stdout

    def test_actual_worker_direct_and_live_without_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.execute(CREATE,tmp,'CONTEXTS PUBLISHED')
            self.execute(BLOCK+DIRECT,tmp,'02J-I-E DIRECT COMPLETED')

    def test_real_unified_preview_apply_restore_without_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.execute(CREATE,tmp,'CONTEXTS PUBLISHED')
            output=self.execute(BLOCK+GROUP,tmp,'02J-I-E GROUP COMPLETED')
            self.assertEqual(output.count('Independent Morphology Pipeline completed | mode=dry'),1)
            self.assertIn('Unified session HIT | no engine execution',output)

    def test_consumer_rejects_missing_context_without_importing_producer(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.execute(BLOCK+'''
from pathlib import Path
import sys
import cache_storage as storage
from test_architecture_02ji_d import make_model
from morphology_pipeline import run_morphology
root=Path(sys.argv[1]);storage.CACHE_ROOT=root/'cache';mod,_=make_model(root/'unapproved')
original={p.name:p.read_bytes() for p in (mod/'Meshes').glob('*.buf')}
for mode in ('dry','write'):
    try: run_morphology(str(mod),mode)
    except ValueError as e: assert 'Accepted morphology context' in str(e),str(e)
    else: raise AssertionError('Unapproved context used')
assert original=={p.name:p.read_bytes() for p in (mod/'Meshes').glob('*.buf')}
assert not blocker.forbidden.intersection(sys.modules)
print('02J-I-E MISSING COMPLETED')
''',tmp,'02J-I-E MISSING COMPLETED')

if __name__=='__main__': unittest.main()

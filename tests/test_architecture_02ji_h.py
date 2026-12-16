"""02J-I-H: integrated boundaries, accepted-cache ownership and headless Viewer."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_architecture_02ji_e import ROOT, BLOCK, CREATE


# The Viewer may use neutral resource parsing, validated face memberships and
# exact welded topology, but neither producer nor deformation is available.
VIEWER = BLOCK + '''
blocker.forbidden.update({'morphology_pipeline', 'morphology', 'wwmi_body_output',
                          'wwmi_unified_body', 'live_preview', 'generated_buffers',
                          'morphology_library', 'morphology_history',
                          'analysis_worker', 'morphology_worker'})
from pathlib import Path
import sys, shutil, pickle
import numpy as np
import cache_storage as storage
from viewer_request import ViewerRequest, resolve_selection
from wwmi_ini import FULL_BODY, find_ini, parse_draws
from wwmi_body_resources import body_directory
from virtual_subparts import islands, identity, tolerance
root=Path(sys.argv[1]); storage.CACHE_ROOT=root/'cache'
# An unapproved raw input, not a prepared anatomical result.
model=root/'unapproved'; shutil.copytree(root/'direct', model)
mesh=model/'Meshes'; ini=find_ini(model)
for name in ('Position.buf','Vector.buf'):
    shutil.copyfile(mesh/name,mesh/(name+'.orig'))
P=np.fromfile(mesh/'Position.buf',dtype='<f4').reshape(-1,3)
faces=np.fromfile(mesh/'Index.buf',dtype='<u4').reshape(-1,3)
name=next(iter(parse_draws(ini)))
child=identity(name,1,P.astype('f8'),islands(P.astype('f8'),faces,tolerance(P))[0])
mult=root/'raw-multi'/'mod.ini'
# No cache initialization, repair, publication, or detection from Viewer.
paths={p:p.read_bytes() for p in (root/'cache').rglob('*') if p.is_file() and not p.name.endswith('.lock')}
def forbidden(*a,**k): raise AssertionError('Viewer attempted cache initialization')
storage.mod_cache_dir=forbidden
names,_,_,_=resolve_selection(ini,(FULL_BODY,))
assert name in names, names
for mode in ('Original','Current','Preview','Comparison','Displacement'):
    preview=P+.125 if mode in ('Preview','Comparison','Displacement') else None
    rows=ViewerRequest(str(model),ini,tuple(names),mode,False,preview).geometry()
    assert rows
    for _,p,t,o,ids in rows:
        np.testing.assert_array_equal(p,(P if preview is None else preview)[ids])
        assert t.min()>=0 and t.max()<len(p)
        if mode in ('Original','Comparison','Displacement'): np.testing.assert_array_equal(o,P[ids])
row=ViewerRequest(str(model),ini,(child,), 'Current').geometry()[0]
assert row[0]==child and len(row[2])<len(faces)
# Accepted prepared bodies use physical Current and immutable Original, not
# the selected Wardrobe row, or the state of the engine.
data=pickle.loads((root/'catalog.pkl').read_bytes())
for body in data['inventory']['bodies']:
    prepared=body_directory(root/'group',body['body_key'])/'model'
    ini=find_ini(prepared); name=next(iter(parse_draws(ini)))
    row=ViewerRequest(str(prepared),ini,(name,), 'Comparison').geometry()[0]
    np.testing.assert_array_equal(row[1],row[3])
# Authored multibuffer raw geometry, no accepted anatomy.
from wwmi_multibuffer import _viewer_layout
from wwmi_geometry import load
layout=_viewer_layout(load(mult,original=False)); names=tuple(layout['faces'])
rows=ViewerRequest(str(mult.parent),str(mult),names,'Current',layout=layout).geometry()
assert sum(len(r[2]) for r in rows)>0
assert paths=={p:p.read_bytes() for p in paths}
assert not blocker.forbidden.intersection(sys.modules)
print('02J-I-H VIEWER COMPLETED')
'''

# Fresh worker process with the same G1 context. No mod_cache_dir (producer
# initialization/migration), even for result registration or settings checks.
GROUP_NO_INIT = BLOCK + '''
from pathlib import Path
import sys, pickle
import cache_storage as storage
from wwmi_body_output import run
from morphology_groups import load
from wwmi_body_resources import body_directory
from accepted_context import read_settings
root=Path(sys.argv[1]); storage.CACHE_ROOT=root/'cache'; source=root/'group'
data=pickle.loads((root/'catalog.pkl').read_bytes()); inv=data['inventory']
keys=[b['body_key'] for b in inv['bodies']]; key=keys[0]
model=body_directory(source,key)/'model'
params=load(source,inv,key,model,read_settings(model))['parameters']
original={p:p.read_bytes() for p in (source/'Shared').glob('*.buf')}
indexes={}
for k in keys:
    directory=storage.existing_cache_dir(body_directory(source,k)/'model')
    indexes[directory/'cache.json']=(directory/'cache.json').read_bytes()
registry=(storage.CACHE_ROOT/'registry.json').read_bytes()
def forbidden(*a,**kw): raise AssertionError('Morphology attempted cache initialization/migration')
storage.mod_cache_dir=forbidden
storage._initial_instance=forbidden
storage._publish_shared_index=forbidden
storage._import_shared_peers=forbidden
preview=run(source,key,'dry',params,known_catalog=data)
assert preview['bodies']==2 and not preview['provisional']
assert original=={p:p.read_bytes() for p in original}
assert run(source,keys[1],'write',params,known_catalog=data)['changed']>=1
assert (source/'Shared'/'Position.buf').read_bytes()==preview['positions'].tobytes()
run(source,keys[1],'restore',{},known_catalog=data)
assert original=={p:p.read_bytes() for p in original}
assert indexes=={p:p.read_bytes() for p in indexes}
assert (storage.CACHE_ROOT/'registry.json').read_bytes()==registry
assert not blocker.forbidden.intersection(sys.modules)
print('02J-I-H GROUP COMPLETED')
'''

class FinalBoundaries(unittest.TestCase):
    def execute(self, code, root, marker):
        env=dict(os.environ,PYTHONPATH=os.pathsep.join((str(ROOT/'thicc_tool'),str(ROOT/'tests'))))
        env.pop('THICC_SESSION_SOURCE_HASH',None)
        p=subprocess.run([sys.executable,'-c',code,str(root)],cwd=ROOT,env=env,
                         capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=150)
        self.assertEqual(p.returncode,0,p.stdout+'\n'+p.stderr)
        self.assertIn(marker,p.stdout)
        return p.stdout

    def test_viewer_geometry_without_either_pipeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.execute(CREATE+"\nfrom test_semantic_resources_02b import fixture\nfixture(root/'raw-multi')\n",tmp,'CONTEXTS PUBLISHED')
            self.execute(VIEWER,tmp,'02J-I-H VIEWER COMPLETED')

    def test_group_generation_never_initializes_or_publishes_anatomy(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.execute(CREATE,tmp,'CONTEXTS PUBLISHED')
            out=self.execute(GROUP_NO_INIT,tmp,'02J-I-H GROUP COMPLETED')
            self.assertEqual(out.count('Independent Morphology Pipeline completed | mode=dry'),1)
            self.assertIn('Unified session HIT | no engine execution',out)
            self.assertNotIn('UID-Based Cache Relocation completed',out)

if __name__=='__main__': unittest.main()

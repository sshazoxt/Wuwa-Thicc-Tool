import os
import subprocess
import sys
from pathlib import Path
from threading import Event
import json
import numpy as np
import pytest

PROJECT=Path(__file__).resolve().parents[1]
EXPERIMENTS=PROJECT/'experiments'
sys.path[:0]=[str(EXPERIMENTS),str(PROJECT/'thicc_tool')]
from _progressive_wardrobe import Session,Cancelled
from experiment_runner import experiment_details,invocation
P=np.array([[0.25,0.5,1],[1.25,0.5,1],[0.25,1.5,1],[5,5,5],[6,5,5],[5,6,5],[9,9,9]],dtype='<f4')

def mesh(root,prefix='',dtype='<u4',tri=(0,1,2,3,4,5)):
    root.mkdir(parents=True,exist_ok=True)
    P.tofile(root/(prefix+'Position.buf'));np.array(tri,dtype=dtype).tofile(root/(prefix+'Index.ib'))

def h32(s,path='Index.ib'):
    return next(h for h,r in s.viable.items() if r['index']==path and r['index_width_bytes']==4)

def test_mapping_selection_and_cache(tmp_path):
    root=tmp_path/'mod';mesh(root);s=Session(root,tmp_path/'out');h=h32(s)
    assert s.islands(h)==[(0,3,1),(3,3,1)]
    d=s.mesh(h,(3,));assert np.array_equal(d[0],P[3:6]);assert d[2].tolist()==[3,4,5];assert d[3].tolist()==[1]
    assert np.array_equal(d[2][d[1]],[[3,4,5]])
    assert s.mesh(h,(3,)) is d and s.cache_hits==1 and s.compactions==1
    both=s.mesh(h,(3,0));assert s.mesh(h,(0,3)) is both
    with pytest.raises(ValueError):s.mesh(h,(999,))
    with pytest.raises(ValueError):s.mesh(h,())
    assert s.verify()['passed']

def test_explicit_confirmation_and_roles(tmp_path):
    root=tmp_path/'mod';mesh(root,tri=(1,2,3,4,5,6));s=Session(root,tmp_path/'out');h=h32(s)
    assert len(s.viable)>=2
    with pytest.raises(ValueError):s.assign(h,None,'skin')
    s.confirm(h);s.assign(h,None,'skin');s.assign(h,None,anatomy=True)
    assert all(v==('skin',True) for v in s.assignments.values())
    alt=next(k for k,r in s.viable.items() if r['index']=='Index.ib' and k!=h)
    with pytest.raises(ValueError):s.confirm(alt)
    d=s.save();assert d['inspection_only'] and not d['transferable_to_production'] and not d['anatomy_published']
    assert len(d['assignments'])==len(s.islands(h));assert not d['conflicts'];assert d['verification']['passed']
    s.clear(h);s.confirm(alt);assert s.confirmed['Index.ib']==alt and not s.assignments

def test_role_conflict_same_physical_vertices(tmp_path):
    root=tmp_path/'mod';mesh(root);np.array([0,1,2],dtype='<u4').tofile(root/'RepairIndex.ib')
    s=Session(root,tmp_path/'out');h=h32(s);j=h32(s,'RepairIndex.ib')
    s.confirm(h);s.confirm(j);s.assign(h,(0,),'skin');s.assign(j,None,'garment')
    assert s.conflicts()[0]['conflicting_vertices']==3
    s.assign(j,None,'skin');assert not s.conflicts()

def test_cloud_and_cancel(tmp_path):
    root=tmp_path/'mod';root.mkdir();P.tofile(root/'Position.buf');s=Session(root,tmp_path/'out')
    assert 'Position.buf' in s.point_paths
    assert len(s.cloud('Position.buf'))==1
    with pytest.raises(ValueError):s.cloud('other')
    e=Event();e.set()
    with pytest.raises(Cancelled):s.render_data([('cloud','Position.buf',None)],e)

def test_source_change_refused_even_cache(tmp_path):
    root=tmp_path/'mod';mesh(root);s=Session(root,tmp_path/'out');h=h32(s);s.mesh(h)
    with (root/'Position.buf').open('ab') as f:f.write(b'abc')
    with pytest.raises(OSError):s.mesh(h)
    assert not s.save()['verification']['passed']

@pytest.mark.parametrize('kind',['standard','multibuffer','multibody'])
def test_no_ini_dependency(tmp_path,kind):
    root=tmp_path/'mod';mesh(root/'Meshes')
    if kind=='multibuffer':mesh(root/'Meshes','Extra',dtype='<u2')
    if kind=='multibody':mesh(root/'Normal');mesh(root/'Transform');mesh(root/'Shared')
    (root/'mod.ini').write_text('invalid [')
    a=Session(root,tmp_path/'a');(root/'mod.ini').unlink();b=Session(root,tmp_path/'b')
    assert set(a.viable)==set(b.viable) and a.groups==b.groups
    for h in a.viable:
        assert all(np.array_equal(x,y) for x,y in zip(a.mesh(h),b.mesh(h)))
    assert b.verify()['passed']

def test_director_invocation_forbidden_modules(tmp_path):
    root=tmp_path/'mod';mesh(root);out=tmp_path/'out';script=EXPERIMENTS/'113_progressive_wardrobe.py'
    cmd,env=invocation(script,EXPERIMENTS,PROJECT/'thicc_tool',str(root),'')
    blocker=tmp_path/'sitecustomize.py';blocker.write_text('import sys\nclass Block:\n def find_spec(self, fullname, *args):\n  if fullname.startswith(("wwmi_ini", "wwmi_body_discovery", "detection_", "morphology_", "cache_storage", "accepted_context", "engine_input")): raise ImportError("Forbidden: "+fullname)\nsys.meta_path.insert(0,Block())\n')
    env['PYTHONPATH']=str(tmp_path)+os.pathsep+env['PYTHONPATH'];env['THICC_EXPERIMENT_OUTPUT']=str(out);env['THICC_EXPERIMENT_SOURCE_MOD']=str(root)
    r=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=30);assert r.returncode==0,r.stdout+r.stderr
    report=json.loads((out/'113_progressive_wardrobe'/'113_summary.json').read_text());assert report['cache_hits']>=1 and report['verification']['passed']
    assert '[Experiment 113 - Progressive Wardrobe & Manual Selection (data)] completed.' in r.stdout
    for path,batch in [(script,True),(EXPERIMENTS/'113A_progressive_wardrobe_viewer.py',False)]:
        info=experiment_details(path);assert info['batch'] is batch and info['source_only'] and not info['writes'] and info['parameter_source']=='protocol'


def test_restore_exact_identity(tmp_path):
    root=tmp_path/'mod';mesh(root);a=Session(root,tmp_path/'a');h=h32(a);a.confirm(h);a.assign(h,(3,),'frozen',False);a.save()
    b=Session(root,tmp_path/'b');assert b.restore(a.output/'113_manual_draft.json')==1;assert b.assignments==a.assignments and b.confirmed==a.confirmed
    other=tmp_path/'other';mesh(other);c=Session(other,tmp_path/'c')
    with pytest.raises(ValueError):c.restore(a.output/'113_manual_draft.json')
    assert not c.assignments

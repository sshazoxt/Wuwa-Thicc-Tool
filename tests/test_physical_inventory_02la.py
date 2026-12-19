"""Production API regressions: no UI or anatomical input required."""
import ast
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'thicc_tool'),str(ROOT/'experiments')]
import physical_inventory as api
import physical_mesh_association as core
import physical_buffer_discovery as discovery
from experiment_runner import invocation, experiment_details

P=np.array([[.25,.5,1],[1.25,.5,1],[.25,1.5,1],[5,5,5],[6,5,5],[5,6,5],[9,9,9]],dtype='<f4')

def write_mesh(root,prefix='',width=4,indices=(0,1,2,3,4,5)):
    root.mkdir(parents=True,exist_ok=True)
    P.tofile(root/(prefix+'Position.buf'))
    np.array(indices,dtype='<u2' if width==2 else '<u4').tofile(root/(prefix+'Index.buf'))


def viable(inv): return [r for r in inv.records if r['result']=='viable_hypothesis']


@pytest.mark.parametrize('mode',['standard','multibuffer','multibody'])
def test_production_no_ini_and_parity(tmp_path,monkeypatch,mode):
    root=tmp_path/'mod'; write_mesh(root/'Meshes')
    if mode=='multibuffer': write_mesh(root/'Meshes','Alt',2)
    if mode=='multibody':
        write_mesh(root/'Normal'/'Meshes'); write_mesh(root/'Transform'/'Meshes',width=2)
        write_mesh(root/'Shared'/'Deep'/'Meshes')
    (root/'mod.ini').write_bytes(b'\xff\x00invalid ini')
    before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    old=discovery.open_checked
    def check(r,rel,expected):
        assert not rel.endswith('.ini')
        return old(r,rel,expected)
    monkeypatch.setattr(discovery,'open_checked',check); monkeypatch.setattr(core,'open_checked',check)
    inv=api.load_physical_inventory(root)
    assert inv.summary['verification']['passed'] and not inv.summary['ini_parsed']
    assert not inv.summary['anatomy_published']
    s,rows,pos,groups,records=core.inspect(root,tmp_path/'historical')
    assert inv.resources==rows and inv.positions==pos and inv.groups==groups
    def normalize(rows): return [{k:v for k,v in r.items() if k not in ('mapping','mapping_bytes','elapsed_seconds')} for r in rows]
    assert normalize(inv.records)==normalize(records)
    for r in viable(inv):
        mesh=inv.mesh(r['id']); dtype='<u2' if r['index_width_bytes']==2 else '<u4'
        f=np.fromfile(root/r['index'],dtype=dtype).reshape(-1,3)
        np.testing.assert_array_equal(mesh.vertex_indices[mesh.triangles],f[mesh.triangle_indices])
        np.testing.assert_array_equal(mesh.positions,P[mesh.vertex_indices])
        assert not mesh.positions.flags.writeable
    assert before=={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_ambiguity_not_confirmed_and_island_selection(tmp_path):
    root=tmp_path/'mod'; write_mesh(root,indices=(1,2,3,4,5,6))
    inv=api.load_physical_inventory(root); rows=viable(inv)
    assert len(rows)==2 and inv.groups[0]['status']=='ambiguous_prefer_r32_diagnostic'
    r=next(r for r in rows if r['index_width_bytes']==4)
    assert inv.islands(r['id'])==[(1,3,1),(4,3,1)]
    m=inv.mesh(r['id'],[4]); assert m.vertex_indices.tolist()==[4,5,6] and m.triangle_indices.tolist()==[1]
    with pytest.raises(ValueError): inv.mesh(r['id'],[999])
    with pytest.raises(ValueError): inv.mesh(r['id'],[])
    with pytest.raises(ValueError): inv.mesh('unknown')
    inv.records[0]['result']='changed'; assert inv.records[0]['result']!='changed'


def test_bounded_retention_and_recompute(tmp_path,monkeypatch):
    root=tmp_path/'mod'; write_mesh(root)
    monkeypatch.setattr(api,'MAPPING_BUDGET',0)
    inv=api.load_physical_inventory(root); r=viable(inv)[0]
    assert inv.summary['retained_mapping_bytes']==0 and inv.summary['mapping_count']>0
    m=inv.mesh(r['id']); assert len(m.triangles)==r['metrics']['nondegenerate_triangles']
    assert len(inv.islands(r['id']))==r['metrics']['islands']


def test_stale_source_rejected(tmp_path):
    root=tmp_path/'mod'; write_mesh(root)
    inv=api.load_physical_inventory(root); r=viable(inv)[0]
    (root/r['position']).write_bytes(P.tobytes()+b'changed')
    with pytest.raises(OSError): inv.mesh(r['id'])
    with pytest.raises(OSError): inv.islands(r['id'])


def test_unpaired_and_invalid_are_not_meshes(tmp_path):
    root=tmp_path/'mod'; root.mkdir(); P.tofile(root/'Position.buf')
    inv=api.load_physical_inventory(root)
    assert not inv.records
    np.testing.assert_array_equal(inv.cloud('Position.buf'),P)
    with pytest.raises(ValueError): inv.cloud('../external.buf')
    np.array([999,999,999],dtype='<u4').tofile(root/'Index.buf')
    inv=api.load_physical_inventory(root)
    assert not viable(inv)
    assert all(not r['mapping'] for r in inv.records)


def test_changed_during_scan_rejected(tmp_path,monkeypatch):
    root=tmp_path/'mod'; write_mesh(root)
    old=core.topology; done=False
    def changed(*a,**k):
        nonlocal done
        result=old(*a,**k)
        if not done:
            done=True; (root/'Position.buf').write_bytes(P.tobytes()+b'changed')
        return result
    monkeypatch.setattr(core,'topology',changed)
    with pytest.raises(ValueError,match='Physical inventory incomplete'): api.load_physical_inventory(root)


def test_director_production_boundary(tmp_path):
    script=ROOT/'experiments'/'116_physical_inventory_integration.py'
    info=experiment_details(script); assert info['source_only'] and info['batch'] and not info['writes']
    root=tmp_path/'mod'; write_mesh(root)
    (root/'mod.ini').write_bytes(b'bad')
    guard=tmp_path/'guard'; guard.mkdir()
    (guard/'sitecustomize.py').write_text('''import sys
class Guard:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(('wwmi_', 'detection', 'morphology', 'cache_storage', 'accepted_context', 'engine_input', 'analysis_context', 'experiment_worker', 'viewer', 'wardrobe')):
            raise AssertionError('Forbidden import: '+fullname)
        return None
sys.meta_path.insert(0,Guard())
''')
    cmd,env=invocation(script,ROOT/'experiments',ROOT/'thicc_tool',str(root),'')
    env['PYTHONPATH']=str(guard)+os.pathsep+env['PYTHONPATH']
    out=tmp_path/'out'; env.update(THICC_EXPERIMENT_SOURCE_MOD=str(root),THICC_EXPERIMENT_OUTPUT=str(out),THICC_PARAMETER_MODE='protocol',THICC_EXPERIMENT_MODE='batch')
    res=subprocess.run(cmd,env=env,cwd=ROOT/'experiments',capture_output=True,text=True,timeout=45)
    assert res.returncode==0,res.stdout+res.stderr
    assert '[Experiment 116 - 02L-A Physical Inventory Integration] completed.' in res.stdout
    assert (out/'116_physical_inventory_integration'/'116_summary.json').exists()
    assert set(p.name for p in root.iterdir())=={'Position.buf','Index.buf','mod.ini'}
    for f in [script,*((ROOT/'thicc_tool').glob('physical_*.py'))]: ast.parse(f.read_text(),feature_version=(3,10))


def test_new_input_modules_do_not_change_consumer_hashes(tmp_path):
    import shutil
    import source_versions as versions
    previous=tmp_path/'prior-input-boundary'
    shutil.copytree(ROOT/'thicc_tool',previous,ignore=shutil.ignore_patterns('__pycache__','cache','logs','temp','venv','env'))
    for name in ('physical_buffer_discovery.py','physical_mesh_association.py','physical_inventory.py'):
        (previous/name).unlink()
    a,_=versions.inventory(previous); b,_=versions.inventory(ROOT/'thicc_tool')
    assert a['application_hash']!=b['application_hash']
    assert all(a[k]==b[k] for k in a if k.endswith('_hash') and k!='application_hash')

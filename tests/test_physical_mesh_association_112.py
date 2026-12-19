import ast
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

PROJECT=Path(__file__).resolve().parents[1]
EXPERIMENTS=PROJECT/'experiments'
sys.path[:0]=[str(EXPERIMENTS),str(PROJECT/'thicc_tool')]
import _physical_mesh_association as lab
import _physical_buffer_discovery as discovery
from experiment_runner import experiment_details, invocation, discover

SCRIPT=EXPERIMENTS/'112_physical_mesh_association.py'
P=np.array([[0.25,0.5,1],[1.25,0.5,1],[0.25,1.5,1],[5,5,5],[6,5,5],[5,6,5],[9,9,9]],dtype='<f4')


def mesh(root,prefix='',dtype='<u4',tri=None,positions=P):
    root.mkdir(parents=True,exist_ok=True)
    positions.tofile(root/(prefix+'Position.buf'))
    np.array([0,1,2,3,4,5] if tri is None else tri,dtype=dtype).tofile(root/(prefix+'Index.ib'))


def run(root,out):
    s,resources,positions,groups,records=lab.inspect(root,out)
    assert s['verification']['passed'],s['verification']
    assert not s['ini_parsed'] and s['confirmed_semantic_meshes']==0
    return s,positions,groups,records


@pytest.mark.parametrize('dtype',['<u2','<u4'])
def test_full_topology_and_mapping(tmp_path,dtype):
    root=tmp_path/'mod'; mesh(root,dtype=dtype)
    out=tmp_path/'results'; s,_,groups,records=run(root,out)
    width=np.dtype(dtype).itemsize
    r=next(r for r in records if r['index_width_bytes']==width)
    assert r['result']=='viable_hypothesis'
    assert r['metrics']['islands']==2 and r['metrics']['nondegenerate_triangles']==2
    with np.load(out/r['mapping'],allow_pickle=False) as m:
        assert m['vertex_island_id'].tolist()==[0,0,0,3,3,3,-1]
        assert m['triangle_island_id'].tolist()==[0,3]
    assert groups[0]['preferred_hypothesis']==r['id']
    assert s['verification']['hash_verified_files']==2
    # Physical array reconstruction uses exact original index bytes.
    original=np.fromfile(root/r['index'],dtype=dtype).reshape(-1,3)
    assert np.array_equal(P[original],P[[[0,1,2],[3,4,5]]])


def test_keep_two_viable_widths(tmp_path):
    root=tmp_path/'mod'; mesh(root,tri=[1,2,3,4,5,6]); out=tmp_path/'out'
    _,_,g,r=run(root,out)
    assert sum(x['result']=='viable_hypothesis' for x in r)==2
    assert g[0]['status']=='ambiguous_prefer_r32_diagnostic'
    assert all((out/x['mapping']).exists() for x in r)


def test_degenerate_duplicates_and_no_welding():
    pos=np.concatenate([P,P[:3]])
    i=np.array([0,1,2,2,1,0,7,8,9,0,0,1,0,1,7],dtype='<u4')
    status,m,maps=lab.topology(pos,i)
    assert status=='viable_hypothesis'
    assert m['islands']==2 and m['duplicate_nondegenerate_triangles']==1
    assert m['repeated_index_triangles']==1 and m['zero_area_distinct_index_triangles']==1
    assert maps[1].tolist()==[0,0,7,-1,-1]
    assert maps[0][0]!=maps[0][7] # coincident coordinates not welded


def test_full_validation_not_sample_only():
    p=P.copy(); p[5,2]=np.nan
    s,m,_=lab.topology(p,np.array([0,1,2],dtype='<u4'))
    assert s=='invalid_range_or_positions' and m['nonfinite_position_values']==1
    s,m,_=lab.topology(P,np.array([0,1,2,0,1,999],dtype='<u4'))
    assert s=='invalid_range_or_positions' and m['out_of_range_indices']==1
    s,m,_=lab.topology(P,np.array([1,1,2],dtype='<u4'))
    assert s=='all_triangles_degenerate'


def test_fallback_multi_pair_and_budget(tmp_path,monkeypatch):
    root=tmp_path/'mod'; root.mkdir()
    P.tofile(root/'APosition.buf'); P.tofile(root/'BPosition.buf')
    np.array([0,1,2,3,4,5],dtype='<u2').tofile(root/'RepairSurfaceIndex.buf')
    s,p,g,r=run(root,tmp_path/'out'); assert g[0]['tier']=='same_directory_fallback'
    assert g[0]['status']=='ambiguous' and g[0]['preferred_hypothesis'] is None
    assert len({x['id'] for x in r})==4
    monkeypatch.setattr(lab,'MAX_PAIRS_PER_INDEX',1)
    _,_,g2,_=run(root,tmp_path/'out2'); assert g2[0]['status']=='incomplete_budget'
    assert len(g2[0]['omitted_due_to_budget'])==1


@pytest.mark.parametrize('kind',['standard','multibuffer','multibody'])
def test_families_ini_independence(tmp_path,monkeypatch,kind):
    root=tmp_path/'mod'; mesh(root/'Meshes')
    if kind=='multibuffer': mesh(root/'Meshes','B',dtype='<u2')
    if kind=='multibody':
        mesh(root/'Normal'/'Meshes'); mesh(root/'Transform'/'Meshes'); mesh(root/'Shared'/'Nested')
    original={p.relative_to(root):p.read_bytes() for p in root.rglob('*') if p.is_file()}
    old=discovery.open_checked
    def checked(root,rel,expected):
        assert not rel.endswith('.ini')
        return old(root,rel,expected)
    monkeypatch.setattr(discovery,'open_checked',checked); monkeypatch.setattr(lab,'open_checked',checked)
    def evidence(out):
        _,p,g,r=run(root,out)
        return p,g,[{k:v for k,v in x.items() if k!='elapsed_seconds'} for x in r]
    a=evidence(tmp_path/'out0')
    (root/'mod.ini').write_text('[Resource]\nfilename=bad')
    b=evidence(tmp_path/'out1')
    (root/'mod.ini').write_bytes(b'\xff\x00bad')
    c=evidence(tmp_path/'out2')
    assert a==b==c
    assert all((root/name).read_bytes()==data for name,data in original.items())
    assert len({x['id'] for x in a[2]})==len(a[2])


def test_unidentified_and_backup(tmp_path):
    root=tmp_path/'mod'; root.mkdir()
    P.tofile(root/'strange.asset'); P.tofile(root/'LonelyPosition.buf')
    (root/'LonelyPosition.buf.orig').write_bytes(P.tobytes())
    s,p,g,r=run(root,tmp_path/'out')
    assert any(x['path']=='strange.asset' for x in p)
    assert all(not x['path'].endswith('.orig') for x in p)
    assert all(x['status']!='supported_hypothesis' for x in p)


def test_mutation_detected_after_topology(tmp_path,monkeypatch):
    root=tmp_path/'mod'; mesh(root)
    old=lab.topology; changed=False
    def mutate(*args):
        nonlocal changed
        result=old(*args)
        if not changed:
            changed=True; (root/'Position.buf').write_bytes(P.tobytes()+b'bad')
        return result
    monkeypatch.setattr(lab,'topology',mutate)
    s,*_=lab.inspect(root,tmp_path/'out')
    assert not s['verification']['passed'] and 'Position.buf' in s['verification']['changed_paths']


def test_director_source_only(tmp_path):
    info=experiment_details(SCRIPT); assert info['source_only'] and info['batch'] and not info['writes'] and 'analysis' not in info
    assert SCRIPT in discover(EXPERIMENTS) and EXPERIMENTS/'_physical_mesh_association.py' not in discover(EXPERIMENTS)
    root=tmp_path/'mod'; mesh(root); (root/'mod.ini').write_bytes(b'bad')
    guard=tmp_path/'guard'; guard.mkdir()
    (guard/'sitecustomize.py').write_text('''import sys
class Guard:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.startswith(('wwmi_', 'detection', 'morphology', 'cache_storage', 'accepted_context', 'engine_input', 'analysis_context', 'experiment_worker')):
            raise AssertionError('Forbidden import: '+fullname)
        return None
sys.meta_path.insert(0,Guard())
''')
    cmd,env=invocation(SCRIPT,EXPERIMENTS,PROJECT/'thicc_tool',str(root),'')
    env['PYTHONPATH']=str(guard)+os.pathsep+env['PYTHONPATH']
    out=tmp_path/'out'; env.update(THICC_EXPERIMENT_SOURCE_MOD=str(root),THICC_EXPERIMENT_OUTPUT=str(out),THICC_PARAMETER_MODE='protocol',THICC_EXPERIMENT_MODE='batch')
    result=subprocess.run(cmd,env=env,cwd=EXPERIMENTS,capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stdout+result.stderr
    assert '[Experiment 112 - Physical Mesh Association & Island Inventory] completed.' in result.stdout
    assert json.loads((out/'112_physical_mesh_association'/'112_summary.json').read_text())['verification']['passed']
    with pytest.raises(ValueError): lab.inspect(root,root/'bad')
    assert not (root/'bad').exists()
    for path in (SCRIPT,EXPERIMENTS/'_physical_mesh_association.py'):
        ast.parse(path.read_text(encoding='utf-8'),feature_version=(3,10))


def test_unpaired_full_position_evidence(tmp_path):
    root=tmp_path/'mod'; root.mkdir(); P.tofile(root/'Position.buf')
    bad=P.copy(); bad[-1,0]=np.nan; bad.tofile(root/'BadPosition.buf')
    s,p,g,r=run(root,tmp_path/'out')
    by={x['path']:x for x in p}
    assert by['Position.buf']['point_cloud_candidate_only']
    assert by['Position.buf']['xyz_evidence']['status']=='finite_varying_xyz'
    assert not by['BadPosition.buf']['point_cloud_candidate_only']
    assert by['BadPosition.buf']['xyz_evidence']['nonfinite_values']==1
    assert not g and not r


def test_aggregate_budget_keeps_alternative_unresolved(tmp_path,monkeypatch):
    root=tmp_path/'mod'; mesh(root,tri=[1,2,3,4,5,6])
    monkeypatch.setattr(lab,'MAX_TRIANGLE_EVALUATIONS',4)
    _,_,g,r=run(root,tmp_path/'out')
    assert g[0]['status']=='incomplete_budget' and g[0]['preferred_hypothesis'] is None
    assert any(x['result']=='not_tested_budget' for x in r)


def test_unnamed_streams_never_automatically_supported(tmp_path):
    root=tmp_path/'mod'; root.mkdir()
    P.tofile(root/'blob.asset'); np.array([0,1,2,3,4,5],dtype='<u2').tofile(root/'faces.asset')
    _,p,g,r=run(root,tmp_path/'out')
    assert any(x['position']=='blob.asset' and x['index']=='faces.asset' and x['result']=='viable_hypothesis' for x in r)
    assert all(x['status']!='supported_whole_stream_hypothesis' for x in g)

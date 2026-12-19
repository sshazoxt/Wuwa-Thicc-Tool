"""115 real producer and real 067 round trip; all model fixtures synthetic."""
import json
import os
from pathlib import Path
import subprocess
import sys
from copy import deepcopy
import numpy as np
import pytest
from test_ini_enrichment_114 import PROJECT, setup, hyp, Session, mesh, block
from test_independent_geometry_114a import source as conditional_source
from _manual_anatomy_115 import (run, manual_config, draft_config, Blocked,
    validate_input, check_conflicts, check_effective_conflicts, equal_context,
    global_namespace_declared, make_producer, verify_manual_result)
import cache_storage as storage


def complete_fixture(root, folder='Meshes'):
    # A synthetic legacy geometry fixture, not a reconstructed real character.
    # No skeleton/landmark mocks: use the actual production measure routine.
    m=root/folder;m.mkdir(parents=True)
    P=[];F=[];nt=32;angles=np.arange(nt)*2*np.pi/nt
    def tube(zs,center,rx,ry):
        start=len(P)
        for z in zs:P.extend(zip(center+rx(z)*np.cos(angles),ry(z)*np.sin(angles),np.full(nt,z)))
        for j in range(len(zs)-1):
            for i in range(nt):
                a=start+j*nt+i;b=start+j*nt+(i+1)%nt;c=a+nt;d=b+nt;F.extend([(a,b,c),(b,d,c)])
        return start+(len(zs)-1)*nt,start
    r=lambda z:np.interp(z,[0,7,17,29,40,49],[2.6,2.2,3.4,2.5,4.1,4.5])
    a,_=tube(range(0,50),-6,r,lambda z:r(z)*.9);b,_=tube(range(0,50),6,r,lambda z:r(z)*.9)
    _,c=tube(range(50,101),0,lambda z:np.interp(z,[50,58,76,88,100],[10.5,12,7.5,9,5]),lambda z:np.interp(z,[50,58,76,88,100],[5,8,4,5,3]))
    F.extend([(a+8,a+9,c+8),(b+8,b+9,c+9)])
    p=np.array(P,dtype='<f4');f=np.array(F,dtype='<u4')
    p.tofile(m/'Position.buf');f.tofile(m/'Index.buf');np.zeros((len(p),8),np.int8).tofile(m/'Vector.buf')
    blend=np.zeros((len(p),16),np.uint8);blend[:,8]=255;blend.tofile(m/'Blend.buf')
    return f.size


def model(tmp_path):
    root=tmp_path/'mod';root.mkdir();n=complete_fixture(root)
    (root/'mod.ini').write_text(block('Main','Meshes').replace('drawindexed = 3, 0, 0',f'drawindexed = {n}, 0, 0'))
    return root


def draft(root,tmp_path):
    s=Session(root,tmp_path/'draft');h=hyp(s);s.confirm(h);s.assign(h,None,'skin',True);s.save();return s.output/'113_manual_draft.json'


def snapshot(root):return {p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_real_manual_roundtrip(tmp_path,monkeypatch):
    root=model(tmp_path);d=draft(root,tmp_path);old=snapshot(root)
    production=tmp_path/'production-cache';production.mkdir();(production/'sentinel').write_text('unchanged');monkeypatch.setattr(storage,'CACHE_ROOT',production)
    r=run(root,tmp_path/'out',d);b=r['bodies_results'][0]
    assert b['status']=='pass',b
    assert b['selection_origin']=='113A_manual_draft' and b['forced_failure_control']
    assert b['manual_classifier_calls']==b['manual_arf_calls']==0
    assert b['comparison']=={'metadata_equal':True,'array_inventory_equal':True,'different_metadata':[],'different_arrays':[]}
    assert b['accepted_readback'] and b['changed_anatomy_rejected'] and b['contract_067_validated']
    assert b['isolated_active_records']==1 and b['manual_diagnostic']['skeleton_status']=='old_format'
    assert r['source_verification']['passed'] and not r['production_published'] and snapshot(root)==old
    assert snapshot(production)=={'sentinel':b'unchanged'}
    assert not list((tmp_path/'out').glob('115-private-*')) and not list((tmp_path/'out').rglob('115_candidate_context.npz'))
    assert b['mapping']['verified_draws']==1


def test_real_control_through_director(tmp_path):
    from experiment_runner import invocation,experiment_details
    root=model(tmp_path);script=PROJECT/'experiments/115_manual_anatomy_producer.py';info=experiment_details(script)
    assert info['source_only'] and info['batch'] and not info['writes'] and info['parameter_source']=='protocol'
    cmd,env=invocation(script,PROJECT/'experiments',PROJECT/'thicc_tool',str(root),'')
    # The actual numerical context module is allowed; deformation entry points are not.
    blocker=tmp_path/'sitecustomize.py';blocker.write_text('import sys\nclass Block:\n def find_spec(self,fullname,*args):\n  if fullname in ("morphology_pipeline", "morphology_worker", "thicc_edit") or fullname.startswith("morphology."): raise ImportError("Forbidden: "+fullname)\nsys.meta_path.insert(0,Block())\n')
    env['PYTHONPATH']=str(tmp_path)+os.pathsep+env['PYTHONPATH'];env['THICC_EXPERIMENT_OUTPUT']=str(tmp_path/'out');env['THICC_EXPERIMENT_SOURCE_MOD']=str(root)
    before=snapshot(root);p=subprocess.run(cmd,env=env,cwd=PROJECT/'experiments',capture_output=True,text=True,timeout=60)
    assert p.returncode==0,p.stdout+p.stderr
    r=json.loads((tmp_path/'out/115_manual_anatomy_producer/115_summary.json').read_text());b=r['bodies_results'][0]
    assert b['status']=='pass',b
    assert b['selection_origin']=='automatic_control_replayed_not_user_manual' and b['accepted_readback']
    assert 'Experiment 115 - Manual Anatomy Producer Compatibility] completed.' in p.stdout
    assert snapshot(root)==before


def test_shared_multibody_manual(tmp_path):
    root=tmp_path/'mod';root.mkdir();n=complete_fixture(root)
    for folder in ('Normal','Transform'):
        (root/folder).mkdir();(root/folder/'mod.ini').write_text(block('Main','../Meshes').replace('drawindexed = 3, 0, 0',f'drawindexed = {n}, 0, 0'))
    d=draft(root,tmp_path);r=run(root,tmp_path/'out',d)
    assert r['status_counts']=={'pass':2},r['bodies_results']
    assert r['inspection_summary']['shared_authored_physical_ranges']==1
    assert r['isolated_accepted_readbacks']==2 and r['source_verification']['passed']


def test_runtime_geometry_not_anatomy(tmp_path):
    root=conditional_source(tmp_path);before=snapshot(root);r=run(root,tmp_path/'out');b=r['bodies_results'][0]
    assert b['status']=='blocked' and not b['isolated_publication']
    assert r['inspection_summary']['recovered_local_geometry']==1
    assert b['dependency_blockers'][0]['dependencies']['vb4']['state']=='multiple_or_conditional'
    assert r['source_verification']['passed'] and snapshot(root)==before


@pytest.mark.parametrize('kind',['vector_missing','blend_missing','zero_weights','remap_invalid'])
def test_dependencies_fail_closed(tmp_path,kind):
    root=setup(tmp_path,'drawindexed=3,0,0\n');m=root/'Meshes'
    if kind=='vector_missing':(m/'Vector.buf').unlink()
    if kind=='blend_missing':(m/'Blend.buf').unlink()
    if kind=='zero_weights':(m/'Blend.buf').write_bytes(bytes(48))
    if kind=='remap_invalid':
        (m/'BlendRemapVertexVG.buf').write_bytes(b'\0\0')
        with (root/'mod.ini').open('a') as f:f.write('\n[ResourceBlendRemapVertexVGBuffer]\ntype=Buffer\nformat=DXGI_FORMAT_R16_UINT\nfilename=Meshes/BlendRemapVertexVG.buf\n')
    before=snapshot(root);r=run(root,tmp_path/'out');assert not r['isolated_accepted_readbacks']
    assert r['source_verification']['passed'] and snapshot(root)==before
    assert r['status_counts']=={'blocked':1},r
    assert not r['bodies_results'][0]['isolated_publication']


def test_missing_ini_inspection(tmp_path):
    root=setup(tmp_path);mesh(root,'Meshes');r=run(root,tmp_path/'out')
    assert r['bodies']==0 and r['inspection_preserved'] and r['source_verification']['passed']
    assert r['inspection_summary']['unique_validated_ranges']==0 and not r['production_published']


def test_current_original_draft_conflict(tmp_path):
    root=model(tmp_path);m=root/'Meshes';p=np.fromfile(m/'Position.buf','<f4');p[0]+=1;p.tofile(m/'Position.buf.orig')
    (m/'Vector.buf.orig').write_bytes((m/'Vector.buf').read_bytes())
    d=draft(root,tmp_path);r=run(root,tmp_path/'out',d);b=r['bodies_results'][0]
    assert b['status']=='blocked' and 'Current geometry differs' in b['reason'] and not b['isolated_publication']


def test_incomplete_anatomy_not_published(tmp_path):
    root=setup(tmp_path,'drawindexed=3,0,0\n');d=draft(root,tmp_path);r=run(root,tmp_path/'out',d);b=r['bodies_results'][0]
    assert b['status']=='blocked' and not b['isolated_publication'] and b['isolated_active_records']==0
    assert b['forced_failure_control'] and b['manual_classifier_calls']==0


@pytest.mark.parametrize('cfg',[{'skin':['A'],'anatomy':['A']},{'skin':['A'],'move':['A','B'],'anatomy':['A']},{'skin':['A'],'freeze':['B'],'anatomy':[]},{'skin':['A'],'freeze':['B'],'anatomy':['Z']},{'skin':['A','A'],'freeze':['B'],'anatomy':['A']}])
def test_roles_reject_incomplete_or_conflict(cfg):
    with pytest.raises(Blocked):manual_config(cfg,['A','B'])


def test_shared_vertex_conflicts():
    d={'DRAWS':{'A':None,'B':None},'N':5,'verts':lambda n:np.array([0,1,2] if n=='A' else [2,3,4])}
    with pytest.raises(Blocked,match='shared physical'):check_conflicts(d,{'skin':['A'],'move':['B'],'anatomy':['A']})
    with pytest.raises(Blocked,match='shared physical'):check_conflicts(d,{'skin':['A','B'],'anatomy':['A']})
    check_conflicts(d,{'skin':['A','B'],'anatomy':['A','B']})


def test_draft_no_invented_assignment():
    rows=[{'name':'A','inspection_range_id':'a'},{'name':'B','inspection_range_id':'b'}]
    r={'roles':{'range_role_evidence':{'a':{'status':'uniform_full_draw_coverage','role':'skin','anatomy':True}},'original_draft_conflicts':[],'disputed_hypotheses':[]}}
    with pytest.raises(Blocked,match='Incomplete'):draft_config(rows,r)
    r['roles']['range_role_evidence']['b']={'status':'uniform_full_draw_coverage','role':'frozen','anatomy':False}
    assert draft_config(rows,r)=={'skin':['A'],'move':[],'freeze':['B'],'anatomy':['A']}
    r['roles']['original_draft_conflicts']=['conflict']
    with pytest.raises(Blocked,match='Conflicting'):draft_config(rows,r)


def test_producer_no_code_change():
    import inspect, ast
    import detection_pipeline as dp
    if 'manual_roles' in inspect.signature(dp.build_anatomy).parameters:
        source=inspect.getsource(dp.build_anatomy)
        branch=next(n for n in ast.parse(source).body[0].body if isinstance(n,ast.If) and isinstance(n.test,ast.Name) and n.test.id=='manual_roles')
        calls={n.func.id for b in branch.body for n in ast.walk(b) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)}
        assert not calls & {'detection','arf_diagnose'}
        assert 'skeleton.label_bones(' in source and 'measure(P0, skin_core' in source
        return
    source,code,namespace=make_producer()
    assert 'automatic_evidence = detection(' in source and 'automatic_evidence = detection(' not in code
    assert 'candidates = arf_diagnose(' not in code and 'skeleton.label_bones(' in code and 'measure(P0, skin_core' in code
    assert 'def role_for(n):' in code


def test_manual_without_available_automatic_control(tmp_path,monkeypatch):
    import detection_cache as dc
    root=model(tmp_path);d=draft(root,tmp_path)
    def failed(*a,**kw):raise RuntimeError('synthetic classifier failure')
    monkeypatch.setattr(dc,'detection',failed)
    r=run(root,tmp_path/'out',d);b=r['bodies_results'][0]
    assert b['status']=='pass',b
    assert b['conventional_control']['error']=='synthetic classifier failure'
    assert not b['comparison']['available'] and b['forced_failure_control'] and b['accepted_readback']


def test_multibuffer_unverified_namespace_blocked(tmp_path):
    from test_conditional_bindings_02kd import fixture,bind
    root=setup(tmp_path)
    fixture(root,bind('A')+'drawindexed=3,0,0\n'+bind('B')+'drawindexed=3,0,0\n',prefixes=('A','B'),folders={'A':'Meshes','B':'Other'})
    before=snapshot(root);r=run(root,tmp_path/'out');b=r['bodies_results'][0]
    assert b['status']=='blocked' and not b['isolated_publication'],b
    assert b['detector_input']=='not_ready_unverified_bone_namespace' and r['inspection_summary']['unique_validated_ranges']==2
    assert snapshot(root)==before


def test_multibuffer_verified_mapping_but_incomplete_skeleton(tmp_path):
    from test_conditional_bindings_02kd import fixture,bind
    root=setup(tmp_path)
    fixture(root,bind('A')+'drawindexed=3,0,0\n'+bind('B')+'drawindexed=3,0,0\n',prefixes=('A','B'),folders={'A':'Meshes','B':'Other'})
    # Global IDs are explicit *synthetic fixture* data, not invented by 115.
    with (root/'mod.ini').open('a') as f:
        for i,folder in enumerate(('Meshes','Other')):
            np.zeros((3,8),dtype='<u2').tofile(root/folder/'BlendRemapVertexVG.buf')
            f.write(f'\n[ResourceExplicitRemap{i}]\ntype=Buffer\nformat=DXGI_FORMAT_R16_UINT\nfilename={folder}/BlendRemapVertexVG.buf\n')
    before=snapshot(root);r=run(root,tmp_path/'out');b=r['bodies_results'][0]
    assert b['detector_input']=='verified_canonical',b
    assert b['mapping']['verified_draws']==2 and len(b['mapping']['physical_blocks'])==2
    assert not b['isolated_publication'] and b['status']=='blocked' and b['isolated_active_records']==0
    assert snapshot(root)==before


def test_local_component_bone_namespace_overlap(tmp_path):
    from _manual_anatomy_115 import validate_input
    m=mesh(tmp_path,'Meshes');d={'M':str(m),'N':3,'P0':np.zeros((3,3)),
        'DRAWS':{'A':None,'B':None},'COMP':{'A':3,'B':4},'verts':lambda n:np.arange(3),
        'faces':{'A':np.array([[0,1,2]]),'B':np.array([[0,1,2]])}}
    with pytest.raises(Blocked,match='local component bone namespaces'):validate_input(d)

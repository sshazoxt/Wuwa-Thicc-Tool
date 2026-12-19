"""114A: exercise the real reader's runtime ambiguity and independent byte checks."""
import json
import os
import subprocess
from pathlib import Path
import numpy as np
import pytest
from test_ini_enrichment_114 import (PROJECT, setup, session, hyp, fixture, bind,
                                    enrich, Session, mesh, block)
from _independent_geometry import validate_independently, eligibility
from wwmi_draw_resources import analyze

# Same vb0/ib across runtime-conditional branches; the Blend is not resolved.
BLEND_BRANCH = ('if ResourceMergedSkeleton !== null\n'
                'vb4 = ResourceABlend\nelse\nvb4 = ResourceBBlend\nendif\n'
                '$other = 1\n')
DRAW = 'drawindexed = 3,0,0\n'


def source(tmp_path, commands=None):
    root=setup(tmp_path)
    fixture(root, commands if commands is not None else bind('A')+BLEND_BRANCH+DRAW,
            prefixes=('A','B'),folders={'A':'Meshes','B':'Other'})
    return root


def check_original(s, result):
    original=json.loads((s.output/'114_enrichment.json').read_text())
    for a,b in zip(original['draws'],result['draws']):
        assert all(b[k]==v for k,v in a.items())
    ranges={r['id']:r for r in result['ranges']}
    for r in original['ranges']:assert ranges[r['id']]==r
    assert not original['anatomy_published'] and not result['anatomy_published']
    return original


def test_runtime_blend_independent_geometry(tmp_path):
    root=source(tmp_path);s=session(root,tmp_path);h=hyp(s);s.confirm(h);s.assign(h,None,'skin',True)
    before=(dict(s.confirmed),dict(s.assignments))
    raw=analyze(root/'mod.ini',validate=False)['draws'][0]
    assert raw['validation']=='ambiguous_binding' and eligibility(raw)=='eligible'
    summary,r=validate_independently(s);d=r['draws'][0];check_original(s,r)
    assert d['status']=='unresolved' and d['validation']=='ambiguous_binding' and d['range_id'] is None
    assert d['inspection_status']=='local_geometry_runtime_unverified' and d['inspection_range_id']
    assert d['dependency_evidence']['vb4']['state']=='multiple_or_conditional'
    assert d['anatomy_readiness']=='not_evaluated' and not r['runtime_executed']
    g=r['ranges'][0];assert g['triangles']==1 and g['degenerate_triangles']==0
    assert d['inspection_hypotheses']==[h] and r['range_island_links'][g['id']][0]['islands']==[{'id':0,'triangles_in_draw':1}]
    assert r['roles']['range_role_evidence'][g['id']]['status']=='uniform_full_draw_coverage'
    assert r['roles']['published'] is False and before==(s.confirmed,s.assignments)
    assert summary['recovered_local_geometry']==1 and summary['verification']['passed']


def test_baseline_priority_and_range_dedup(tmp_path):
    root=source(tmp_path,bind('A')+DRAW+BLEND_BRANCH+DRAW)
    s=session(root,tmp_path);summary,r=validate_independently(s);old=check_original(s,r)
    assert summary['original_local_geometry_retained']==summary['original_local_geometry_expected']==1
    assert summary['recovered_local_geometry']==1 and len(r['ranges'])==1 and summary['additional_unique_ranges']==0
    assert old['draws'][0]['range_id']==r['draws'][1]['inspection_range_id']
    # Standard 114 entry point still returns original results without extension fields.
    _,prior=enrich(Session(root,tmp_path/'original'))
    for field in ('draws','ranges','group_reconciliation','range_island_links','roles'):
        assert json.loads(json.dumps(prior[field]))==old[field]


@pytest.mark.parametrize('kind',['out_of_range','nonfinite','degenerate'])
def test_validate_actual_referenced_bytes(tmp_path,kind):
    root=source(tmp_path)
    if kind=='out_of_range':np.array([0,1,99],dtype='<u4').tofile(root/'Meshes/Index.buf')
    elif kind=='nonfinite':np.array([[0,0,0],[1,0,0],[0,np.nan,0]],dtype='<f4').tofile(root/'Meshes/Position.buf')
    else:np.array([0,0,1],dtype='<u4').tofile(root/'Meshes/Index.buf')
    summary,r=validate_independently(session(root,tmp_path));d=r['draws'][0]
    assert d['recovery_gate']=='eligible' and summary['recovered_local_geometry']==0
    assert d['inspection_status']==('degenerate_only' if kind=='degenerate' else 'invalid_geometry')
    assert d['validation']=='ambiguous_binding' and d['status']=='unresolved'


@pytest.mark.parametrize('slot,resource',[('vb0','Position'),('ib','Index')])
def test_true_pair_ambiguity_not_recovered(tmp_path,slot,resource):
    commands=bind('A')+f'if ResourceMergedSkeleton !== null\n{slot} = ResourceA{resource}\nelse\n{slot} = ResourceB{resource}\nendif\n$other = 1\n'+DRAW
    root=source(tmp_path,commands);summary,r=validate_independently(session(root,tmp_path))
    assert summary['recovered_local_geometry']==0 and not r['ranges']
    assert r['draws'][0]['inspection_status']=='unresolved'


def test_incoming_not_recovered(tmp_path):
    root=source(tmp_path,BLEND_BRANCH+DRAW);summary,r=validate_independently(session(root,tmp_path))
    assert summary['recovered_local_geometry']==0 and not r['ranges']


def test_proven_unreachable_not_recovered(tmp_path):
    from test_conditional_reachability_02kd1 import CHOICES, DEAD
    root=source(tmp_path,CHOICES+DEAD+bind('A')+DRAW);summary,r=validate_independently(session(root,tmp_path))
    assert summary['inspection_status_counts']=={'local_geometry':1,'unreachable':1}
    assert summary['recovered_local_geometry']==0


def test_r16_nonzero_base_subrange_no_invented_island(tmp_path):
    root=source(tmp_path,bind('A')+BLEND_BRANCH+'drawindexed = 3,1,3\n')
    p=np.array([[0,0,0],[1,0,0],[0,1,0],[2,0,0],[3,0,0],[2,1,0]],dtype='<f4');p.tofile(root/'Meshes/Position.buf')
    np.array([65535,0,1,2],dtype='<u2').tofile(root/'Meshes/Index.buf')
    ini=root/'mod.ini';ini.write_text(ini.read_text().replace('DXGI_FORMAT_R32_UINT','R16_UINT'))
    summary,r=validate_independently(session(root,tmp_path));g=r['ranges'][0]
    assert summary['recovered_association_counts']=={'new_or_subrange_only':1}
    assert (g['index_width_bytes'],g['start'],g['base_vertex'])==(2,1,3)
    assert g['referenced_vertices']==3 and not r['range_island_links']


def test_external_reference_not_recovered(tmp_path):
    root=source(tmp_path);external=tmp_path/'ext.buf';external.write_bytes((root/'Meshes/Position.buf').read_bytes())
    ini=root/'mod.ini';ini.write_text(ini.read_text().replace('Meshes/Position.buf','../ext.buf'))
    summary,r=validate_independently(session(root,tmp_path));assert not summary['recovered_local_geometry'] and r['blocked_references']


def test_budget_keeps_baseline(tmp_path,monkeypatch):
    import _ini_enrichment
    root=source(tmp_path,bind('A')+DRAW+BLEND_BRANCH+'drawindexed = 3,3,0\n')
    np.array([0,1,2,0,2,1],dtype='<u4').tofile(root/'Meshes/Index.buf')
    monkeypatch.setattr(_ini_enrichment,'TOTAL_TRIANGLE_BUDGET',1)
    summary,r=validate_independently(session(root,tmp_path))
    assert summary['original_local_geometry_retained']==1 and summary['inspection_status_counts']=={'local_geometry':1,'pending_budget':1}


def test_multibody_physical_ownership_not_runtime(tmp_path):
    root=setup(tmp_path);mesh(root,'Shared');mesh(root,'Other')
    for name in ('Normal','Transform'):
        (root/name).mkdir()
        fixture(root/name,bind('A')+BLEND_BRANCH+DRAW,prefixes=('A','B'),folders={'A':'../Shared','B':'../Other'})
    summary,r=validate_independently(session(root,tmp_path))
    assert summary['recovered_local_geometry']==2 and len(r['ranges'])==1
    assert summary['shared_authored_physical_ranges']==1 and summary['shared_authored_physical_resources']==2
    assert not r['runtime_executed']


def test_source_change_after_baseline_fails(tmp_path,monkeypatch):
    from _ini_enrichment import LocalSource
    root=source(tmp_path);s=session(root,tmp_path);original=LocalSource.verify;calls=[]
    def verify(self):
        calls.append(1)
        if len(calls)==2:
            p=root/'Meshes/Position.buf';p.write_bytes(b'\x00'*p.stat().st_size)
        return original(self)
    monkeypatch.setattr(LocalSource,'verify',verify)
    with pytest.raises(RuntimeError,match='Source verification failed'):validate_independently(s)
    assert len(calls)==2


def test_director_source_only(tmp_path):
    from experiment_runner import invocation,experiment_details
    root=source(tmp_path);script=PROJECT/'experiments/114A_independent_geometry_validation.py';info=experiment_details(script)
    assert info['source_only'] and info['batch'] and not info['writes'] and info['parameter_source']=='protocol'
    cmd,env=invocation(script,PROJECT/'experiments',PROJECT/'thicc_tool',str(root),'')
    (tmp_path/'sitecustomize.py').write_text('import sys\nclass Block:\n def find_spec(self,fullname,*args):\n  if fullname.startswith(("detection_", "morphology", "cache_storage", "accepted_context", "engine_input", "wwmi_body_analysis", "wwmi_body_input")): raise ImportError("Forbidden: "+fullname)\nsys.meta_path.insert(0,Block())\n')
    env['PYTHONPATH']=str(tmp_path)+os.pathsep+env['PYTHONPATH'];env['THICC_EXPERIMENT_OUTPUT']=str(tmp_path/'out');env['THICC_EXPERIMENT_SOURCE_MOD']=str(root)
    proc=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=30)
    assert proc.returncode==0,proc.stdout+proc.stderr
    assert '[Experiment 114A - Independent Geometry & Runtime Validation] completed.' in proc.stdout
    report=json.loads((tmp_path/'out/114A_independent_geometry_validation/114A_summary.json').read_text())
    assert report['recovered_local_geometry']==1 and report['verification']['passed']


def test_manual_dispute_with_recovered_pair(tmp_path):
    root=source(tmp_path)
    np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,0]],dtype='<f4').tofile(root/'Meshes/Position.buf')
    np.array([1,2,3,1,3,2],dtype='<u4').tofile(root/'Meshes/Index.buf')
    ini=root/'mod.ini';ini.write_text(ini.read_text().replace('3,0,0','6,0,0'))
    s=session(root,tmp_path);h=hyp(s,2);s.confirm(h);s.assign(h,None,'skin',True);before=dict(s.assignments)
    summary,r=validate_independently(s);assert summary['recovered_local_geometry']==1
    assert summary['disputed_manual_hypotheses']==1 and not r['roles']['range_role_evidence']
    assert s.assignments==before and s.confirmed['Meshes/Index.buf']==h


def test_failed_ini_retains_manual_and_inventory(tmp_path):
    root=setup(tmp_path);mesh(root,'Meshes');s=session(root,tmp_path);h=hyp(s);s.confirm(h);s.assign(h,None,'frozen');a=s.mesh(h)
    summary,r=validate_independently(s);assert not r['draws'] and not r['ranges'] and summary['verification']['passed']
    assert s.mesh(h) is a and s.assignments and r['physical_inventory_preserved']


def test_non_runtime_ambiguity_out_of_scope(tmp_path):
    from test_conditional_reachability_02kd1 import CHOICES, DEAD
    root=source(tmp_path,CHOICES+DEAD.replace('drawindexed','; drawindexed'))
    summary,r=validate_independently(session(root,tmp_path));assert not summary['recovered_local_geometry']
    assert not r['runtime_executed']


def test_unsupported_declared_layout_never_recovered(tmp_path):
    root=source(tmp_path);ini=root/'mod.ini';ini.write_text(ini.read_text().replace('DXGI_FORMAT_R32_UINT','R32_FLOAT'))
    summary,r=validate_independently(session(root,tmp_path));assert not summary['recovered_local_geometry'] and not r['ranges']

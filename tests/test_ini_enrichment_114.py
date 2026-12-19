"""114: experimental overlay, exact addresses, failure isolation."""
import os, sys, subprocess, json
from pathlib import Path
import numpy as np
import pytest
PROJECT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(PROJECT/'experiments'),str(PROJECT/'thicc_tool')]
from _progressive_wardrobe import Session
from _ini_enrichment import enrich
from test_conditional_bindings_02kd import fixture,bind
from test_body_discovery_02c import mesh,block
from test_conditional_reachability_02kd1 import uv_fixture

def setup(tmp_path,commands=None):
    root=tmp_path/'mod';root.mkdir()
    if commands is not None:fixture(root,bind('A')+commands,prefixes=('A',),folders={'A':'Meshes'})
    return root

def session(root,tmp):return Session(root,tmp/'out')
def hyp(s,width=4):return next(h for h,r in s.viable.items() if r['position']=='Meshes/Position.buf' and r['index']=='Meshes/Index.buf' and r['index_width_bytes']==width)

def test_standard_ranges_roles(tmp_path):
    root=setup(tmp_path,'; Draw first\ndrawindexed=3,0,0\n; Draw duplicate\ndrawindexed=3,0,0\n')
    s=session(root,tmp_path);h=hyp(s);s.confirm(h);s.assign(h,None,'skin',True);before=dict(s.assignments)
    summary,r=enrich(s);assert summary['draw_status_counts']=={'local_geometry':2}
    g=r['ranges'][0];assert len(r['ranges'])==1 and all(d['range_id']==g['id'] for d in r['draws'])
    assert all(d['whole_stream_compatible_hypotheses']==[h] for d in r['draws'])
    assert r['range_island_links'][g['id']][0]['islands']==[{'id':0,'triangles_in_draw':1}]
    role=r['roles']['range_role_evidence'][g['id']];assert role['role']=='skin' and role['exact_full_assigned_position_set']
    assert summary['verification']['passed'] and s.assignments==before and not r['anatomy_published']
    assert s.mesh(h)[2].tolist()==[0,1,2]

def test_subrange_new_pair_base_and_r16(tmp_path):
    root=setup(tmp_path,'drawindexed=3,1,3\n');ini=root/'mod.ini'
    p=np.array([[0,0,0],[1,0,0],[0,1,0],[2,0,0],[3,0,0],[2,1,0]],dtype='<f4')
    (root/'Meshes/Position.buf').unlink();p.tofile(root/'Meshes/xyz.custom')
    (root/'Meshes/Index.buf').unlink();np.array([65535,0,1,2],dtype='<u2').tofile(root/'Meshes/tri.custom')
    ini.write_text(ini.read_text().replace('Position.buf','xyz.custom').replace('Index.buf','tri.custom').replace('DXGI_FORMAT_R32_UINT','R16_UINT'))
    summary,r=enrich(session(root,tmp_path));d=r['draws'][0];g=r['ranges'][0]
    assert d['status']=='local_geometry' and d['association_evidence']=='new_or_subrange_only'
    assert (g['start'],g['count'],g['base_vertex'],g['index_width_bytes'])==(1,3,3,2)
    assert g['referenced_vertices']==3 and not d['whole_stream_compatible_hypotheses']

@pytest.mark.parametrize('kind',['missing','invalid','unresolved'])
def test_failed_ini_keeps_inspection(tmp_path,kind):
    root=setup(tmp_path);mesh(root,'Meshes')
    if kind=='invalid':(root/'mod.ini').write_text('[TextureOverrideComponent3]\ndrawindexed=3,0,0\n[TextureOverrideComponent3]\ndrawindexed=3,0,0\n')
    if kind=='unresolved':(root/'mod.ini').write_text('[TextureOverrideComponent3]\nhash=abc12345\ndrawindexed=3,0,0\n')
    s=session(root,tmp_path);h=hyp(s);s.confirm(h);s.assign(h,None,'frozen');a=s.mesh(h)
    summary,r=enrich(s);assert not summary['draw_status_counts'].get('local_geometry') and r['physical_inventory_preserved']
    assert s.mesh(h) is a and s.assignments and summary['verification']['passed']

def test_multibody_sharing_not_content_alias(tmp_path):
    root=setup(tmp_path);mesh(root,'Shared');mesh(root,'Copy')
    for name in ('Normal','Transform','Other'):
        (root/name).mkdir();(root/name/'mod.ini').write_text(block('Main','../'+('Copy' if name=='Other' else 'Shared')))
    summary,r=enrich(session(root,tmp_path));assert summary['bodies']==3 and summary['shared_validated_ranges']==1
    assert len(r['ranges'])==2 and len({g['position_sha256'] for g in r['ranges']})==1
    assert {g['position'] for g in r['ranges']}=={'Shared/Position.buf','Copy/Position.buf'}
    assert sorted(len(v) for v in r['range_owners'].values())==[1,2] and summary['shared_position_vector_candidates']==2

def test_conditional_multibuffer_and_incoming_draw(tmp_path):
    root=setup(tmp_path);fixture(root,'; Draw incoming\ndrawindexed=3,0,0\nif $choice == 0\n'+bind('A')+'else\n'+bind('B')+'endif\n; Draw variant\ndrawindexed=3,0,0\n',prefixes=('A','B'))
    summary,r=enrich(session(root,tmp_path));assert summary['draw_status_counts']=={'unresolved':1,'local_geometry':2}
    assert len(r['ranges'])==2 and all(d['conditions'] for d in r['draws'] if d['status']=='local_geometry')

def test_external_include_and_resource_never_read(tmp_path,monkeypatch):
    root=setup(tmp_path,'drawindexed=3,0,0\n');ext=tmp_path/'outside';ext.mkdir();mesh(ext,'Meshes');(ext/'evil.ini').write_text(block('Ext','Meshes'))
    ini=root/'mod.ini';ini.write_text(ini.read_text().replace('Meshes/Position.buf','../outside/Meshes/Position.buf')+'\n[Include]\ninclude = ../outside/evil.ini\ninclude_recursive = ../outside\n')
    s=session(root,tmp_path)
    def guard(fn):
        def wrapped(p,*a,**k):
            assert not p.resolve().is_relative_to(ext),p
            return fn(p,*a,**k)
        return wrapped
    monkeypatch.setattr(Path,'read_text',guard(Path.read_text));monkeypatch.setattr(Path,'read_bytes',guard(Path.read_bytes))
    summary,r=enrich(s);assert summary['blocked_references']>=3 and not summary['draw_status_counts'].get('local_geometry')
    assert s.mesh(hyp(s))[0].shape==(3,3)

def test_explicit_disabled_dependency(tmp_path):
    root=setup(tmp_path);mesh(root,'Meshes');(root/'DISABLED_R6Runtime.ini').write_text(block('Main','Meshes'));(root/'mod.ini').write_text('[Include]\ninclude = DISABLED_R6Runtime.ini\n')
    summary,r=enrich(session(root,tmp_path));assert summary['bodies']==1 and summary['draw_status_counts']=={'local_geometry':1}
    assert 'DISABLED_R6Runtime.ini' in summary['verification']['extra_hash_files']

def test_uv_variants(tmp_path):
    root=setup(tmp_path);uv_fixture(root);summary,r=enrich(session(root,tmp_path));assert summary['draw_status_counts']=={'local_geometry':1}
    d=r['draws'][0];assert d['per_draw_uv']['runtime_selection_unknown'] and len(d['binding_resources']['vb2'])==2

def test_manual_width_dispute(tmp_path):
    root=setup(tmp_path,'drawindexed=6,0,0\n');np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,0]],dtype='<f4').tofile(root/'Meshes/Position.buf');np.array([1,2,3,1,3,2],dtype='<u4').tofile(root/'Meshes/Index.buf')
    s=session(root,tmp_path);h=hyp(s,2);s.confirm(h);s.assign(h,None,'skin',True);before=dict(s.assignments)
    summary,r=enrich(s);assert summary['disputed_manual_hypotheses']==1 and not r['roles']['range_role_evidence'];assert s.assignments==before and s.confirmed['Meshes/Index.buf']==h

def test_partial_role_not_promoted(tmp_path):
    root=setup(tmp_path,'drawindexed=6,0,0\n');np.array([[0,0,0],[1,0,0],[0,1,0],[2,0,0],[3,0,0],[2,1,0]],dtype='<f4').tofile(root/'Meshes/Position.buf');np.arange(6,dtype='<u4').tofile(root/'Meshes/Index.buf')
    s=session(root,tmp_path);h=hyp(s);s.confirm(h);s.assign(h,(0,),'skin');summary,r=enrich(s)
    assert r['roles']['range_role_evidence'][r['ranges'][0]['id']]['status']=='partial'

def test_director_invocation(tmp_path):
    from experiment_runner import invocation,experiment_details
    root=setup(tmp_path,'drawindexed=3,0,0\n');script=PROJECT/'experiments/114_ini_enrichment.py';info=experiment_details(script)
    assert info['source_only'] and info['batch'] and not info['writes'] and info['parameter_source']=='protocol'
    cmd,env=invocation(script,PROJECT/'experiments',PROJECT/'thicc_tool',str(root),'')
    blocker=tmp_path/'sitecustomize.py';blocker.write_text('import sys\nclass Block:\n def find_spec(self,fullname,*args):\n  if fullname.startswith(("detection_", "morphology", "cache_storage", "accepted_context", "engine_input", "wwmi_body_analysis", "wwmi_body_input")): raise ImportError("Forbidden: "+fullname)\nsys.meta_path.insert(0,Block())\n')
    env['PYTHONPATH']=str(tmp_path)+os.pathsep+env['PYTHONPATH'];env['THICC_EXPERIMENT_OUTPUT']=str(tmp_path/'out');env['THICC_EXPERIMENT_SOURCE_MOD']=str(root)
    r=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=30);assert r.returncode==0,r.stdout+r.stderr
    assert '[Experiment 114 - INI Enrichment & Multi-body Reconciliation] completed.' in r.stdout
    report=json.loads((tmp_path/'out/114_ini_enrichment/114_summary.json').read_text());assert report['draw_status_counts']=={'local_geometry':1}


def test_manual_conflict_shared_vertices(tmp_path):
    root=setup(tmp_path,'drawindexed=3,0,0\n')
    np.array([0,1,2],dtype='<u4').tofile(root/'Meshes/RepairIndex.buf')
    s=session(root,tmp_path);h=hyp(s);j=next(h for h,r in s.viable.items() if r['index']=='Meshes/RepairIndex.buf' and r['position']=='Meshes/Position.buf' and r['index_width_bytes']==4)
    s.confirm(h);s.confirm(j);s.assign(h,None,'skin');s.assign(j,None,'garment');before=dict(s.assignments)
    summary,r=enrich(s);role=r['roles']['range_role_evidence'][r['ranges'][0]['id']]
    assert role['status']=='conflict' and role['conflicting_vertices']==3
    assert r['roles']['original_draft_conflicts'] and s.assignments==before


def test_split_draws_same_island(tmp_path):
    root=setup(tmp_path,'drawindexed=3,0,0\ndrawindexed=3,3,0\n')
    np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,0]],dtype='<f4').tofile(root/'Meshes/Position.buf')
    np.array([0,1,2,1,2,3],dtype='<u4').tofile(root/'Meshes/Index.buf')
    s=session(root,tmp_path);h=hyp(s);s.confirm(h);s.assign(h,None,'skin',True);summary,r=enrich(s)
    assert len(r['ranges'])==2 and summary['ranges_with_prior_island_links']==2
    for row in r['ranges']:
        assert r['range_island_links'][row['id']][0]['islands']==[{'id':0,'triangles_in_draw':1}]
        e=r['roles']['range_role_evidence'][row['id']];assert e['status']=='uniform_full_draw_coverage' and not e['exact_full_assigned_position_set']


def test_draft_reuse_and_original_state(tmp_path):
    root=setup(tmp_path,'drawindexed=3,0,0\n');p=root/'Meshes/Position.buf';Path(str(p)+'.orig').write_bytes(np.zeros((3,3),dtype='<f4').tobytes())
    a=Session(root,tmp_path/'a');h=hyp(a);a.confirm(h);a.assign(h,None,'skin',True);a.save()
    b=Session(root,tmp_path/'b');assert b.restore(a.output/'113_manual_draft.json')==1
    summary,r=enrich(b);assert summary['draw_status_counts']=={'local_geometry':1} and r['source_state']=='Current'
    assert b.assignments==a.assignments and b.confirmed==a.confirmed


def test_external_link_resource_never_used(tmp_path):
    root=setup(tmp_path,'drawindexed=3,0,0\n');ext=tmp_path/'external.buf';ext.write_bytes((root/'Meshes/Position.buf').read_bytes());p=root/'Meshes/Position.buf';p.unlink()
    try:p.symlink_to(ext)
    except OSError:pytest.skip('symlinks unavailable')
    summary,r=enrich(session(root,tmp_path));assert summary['blocked_references']>=1 and not summary['draw_status_counts'].get('local_geometry')
    assert summary['verification']['passed']


def test_declared_range_matches_existing_geometry_reader(tmp_path):
    from wwmi_geometry_inventory import load_geometry_inventory
    root=setup(tmp_path,'; Draw a\ndrawindexed=3,0,0\n; Draw b\ndrawindexed=3,3,0\n')
    np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,0]],dtype='<f4').tofile(root/'Meshes/Position.buf')
    np.array([0,1,2,1,2,3],dtype='<u4').tofile(root/'Meshes/Index.buf')
    s=session(root,tmp_path);summary,r=enrich(s);b=r['inventory']['bodies'][0]
    v=load_geometry_inventory(root,b['body_key'],original=False);ranges={x['id']:x for x in r['ranges']}
    for d in r['draws']:
        row=ranges[d['range_id']];p=np.fromfile(root/row['position'],dtype='<f4').reshape(-1,3)
        idx=np.fromfile(root/row['index'],dtype='<u4')[row['start']:row['start']+row['count']].astype(np.int64)+row['base_vertex']
        assert np.array_equal(p[idx].reshape(-1,3,3),v.positions[v.faces[d['name']]])


def test_bad_range_does_not_hide_other_draw(tmp_path):
    root=setup(tmp_path,'drawindexed=3,0,0\ndrawindexed=3,3,0\n');np.array([0,1,2,0,1,99],dtype='<u4').tofile(root/'Meshes/Index.buf')
    summary,r=enrich(session(root,tmp_path));assert summary['draw_status_counts']=={'local_geometry':1,'invalid_geometry':1}
    assert summary['association_counts']=={'new_or_subrange_only':1} and len(r['ranges'])==1


def test_new_declared_index_not_in_prior_groups(tmp_path):
    root=setup(tmp_path,'drawindexed=3,0,0\n');ini=root/'mod.ini';(root/'Meshes/Index.buf').rename(root/'Meshes/raw.dat.txt')
    ini.write_text(ini.read_text().replace('Index.buf','raw.dat.txt'))
    summary,r=enrich(session(root,tmp_path));assert summary['draw_status_counts']=={'local_geometry':1}
    assert any(g['index']=='Meshes/raw.dat.txt' and g['status']=='ini_discovered_index_ranges' for g in r['group_reconciliation'])
    assert 'Meshes/raw.dat.txt' in summary['verification']['extra_hash_files']

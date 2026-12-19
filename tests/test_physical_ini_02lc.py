"""02L-C: one physical inventory + exact authored inspection overlay."""
import os
import json
import subprocess
from pathlib import Path
from unittest.mock import Mock
import numpy as np
import pytest
from test_ini_enrichment_114 import PROJECT, setup, session, fixture, bind, mesh, block
from test_independent_geometry_114a import source, BLEND_BRANCH, DRAW, validate_independently
from test_physical_wardrobe_02lb import method
from physical_inventory import load_physical_inventory
from physical_ini_enrichment import IniEnrichment
from physical_wardrobe import PhysicalWardrobe, OVERVIEW


def compare(root, tmp_path):
    inv=load_physical_inventory(root); before=(inv.records,inv.groups,inv.positions,inv.resources)
    e=IniEnrichment(inv)
    _,old=validate_independently(session(root,tmp_path)); report=e.report()
    assert [b['body_key'] for b in e.bodies]==list(dict.fromkeys(d['body_key'] for d in old['draws']))
    assert len(report['draws'])==len(old['draws'])
    fields=('body_key','body_id','name','component','source_file','source_line','source_section','label','count','start','base_vertex','conditions','visible','validation','bindings','binding_resources','status','range_id','inspection_status','inspection_range_id','inspection_hypotheses')
    for a,b in zip(report['draws'],old['draws']):
        assert {k:a[k] for k in fields}=={k:b[k] for k in fields}
    assert {r['id']:r for r in report['ranges']}=={r['id']:r for r in old['ranges']}
    assert report['range_island_links']==old['range_island_links']
    for k in ('authored_physical_range_owners','authored_physical_resource_owners'):assert report[k]==old[k]
    assert before==(inv.records,inv.groups,inv.positions,inv.resources)
    return inv,e


def test_114a_exact_range_and_original_status(tmp_path):
    root=source(tmp_path,bind('A')+'; Draw first\n'+DRAW+BLEND_BRANCH+'; Draw second\n'+DRAW)
    inv,e=compare(root,tmp_path)
    assert e.summary()['inspection_status_counts']=={'local_geometry':1,'local_geometry_runtime_unverified':1}
    d=list(e.draws.values())[1]; assert d['status']=='unresolved' and d['validation']=='ambiguous_binding' and d['range_id'] is None
    assert e.summary()['unique_validated_ranges']==1
    view=PhysicalWardrobe(inv); req=view.requests((OVERVIEW,)); before=view.selected
    view.adopt_enrichment(e); assert view.selected==before and view.requests((OVERVIEW,))==req
    key=next(k for k,(g,_,_) in view.groups.items() if g['index']=='Meshes/Index.buf')
    view.toggle_expanded(key,inv.islands(view.expand_request(key)) if view.expand_request(key) else None)
    rows=[r for r in view.rows() if r.key.startswith('@physical:draw:')]
    assert len(rows)==2 and {r.state for r in rows}=={'Authored range','Runtime unverified'}
    assert 'second' in rows[1].name
    scene,clouds=view.scene(view.requests(tuple(r.key for r in rows))); assert len(scene)==1 and not clouds
    m=e.mesh(d['inspection_range_id']); assert m.index_offsets.tolist()==[0]
    np.testing.assert_array_equal(m.positions[m.triangles],np.fromfile(root/'Meshes/Position.buf',dtype='<f4').reshape(-1,3)[[[0,1,2]]])
    with pytest.raises(ValueError,match='separately'):view.requests((rows[0].key,key))


def test_multibody_owners_exact_not_identical_content(tmp_path):
    root=setup(tmp_path);mesh(root,'Shared');mesh(root,'Copy')
    for name in ('Normal','Transform','Other'):
        (root/name).mkdir();(root/name/'mod.ini').write_text(block('Main','../'+('Copy' if name=='Other' else 'Shared')))
    inv,e=compare(root,tmp_path); assert len(e.bodies)==3 and len(e.ranges)==2
    assert e.summary()['shared_authored_physical_ranges']==1 and e.summary()['shared_authored_physical_resources']==2
    view=PhysicalWardrobe(inv);view.adopt_enrichment(e);view.set_scope(None)
    for key in view.groups:
        h=view.expand_request(key);view.toggle_expanded(key,inv.islands(h) if h else None)
    b=e.bodies[0]['body_key'];view.set_authored_body(b)
    rows=[r for r in view.rows() if r.key.startswith('@physical:draw:')];assert len(rows)==1
    assert len(view.groups)>1
    assert view.requests((rows[0].key,))[0]
    other=next(d for d in e.draws.values() if d['body_key']!=b)
    with pytest.raises(ValueError,match='outside authored'):view.requests((view.draw_key(other['id']),))


def test_r16_unaligned_base_new_index_range(tmp_path):
    root=setup(tmp_path,'drawindexed=3,1,3\n');ini=root/'mod.ini'
    p=np.array([[0,0,0],[1,0,0],[0,1,0],[2,0,0],[3,0,0],[2,1,0]],dtype='<f4')
    (root/'Meshes/Position.buf').unlink();p.tofile(root/'Meshes/xyz.custom')
    (root/'Meshes/Index.buf').unlink();np.array([65535,0,1,2],dtype='<u2').tofile(root/'Meshes/tri.custom')
    ini.write_text(ini.read_text().replace('Position.buf','xyz.custom').replace('Index.buf','tri.custom').replace('DXGI_FORMAT_R32_UINT','R16_UINT'))
    inv,e=compare(root,tmp_path);r=next(iter(e.ranges.values()));assert r['start']==1 and r['base_vertex']==3 and not e.links
    m=e.mesh(r['id']);assert m.index_offsets.tolist()==[1];assert m.vertex_indices.tolist()==[3,4,5]
    np.testing.assert_array_equal(m.positions[m.triangles],p[[[3,4,5]]])
    view=PhysicalWardrobe(inv);view.adopt_enrichment(e);view.set_scope('Meshes')
    key='@physical:authored-extra';assert any(r.key==key for r in view.rows());view.toggle_expanded(key)
    row=next(r for r in view.rows() if r.key.startswith('@physical:draw:'));assert view.scene(view.requests((row.key,)))[0]


@pytest.mark.parametrize('kind',['missing','invalid','unresolved'])
def test_bad_ini_never_discards_inventory(tmp_path,kind):
    root=setup(tmp_path);mesh(root,'Meshes')
    if kind=='invalid':(root/'mod.ini').write_text('[TextureOverrideComponent3]\ndrawindexed=3,0,0\n[TextureOverrideComponent3]\ndrawindexed=3,0,0\n')
    if kind=='unresolved':(root/'mod.ini').write_text('[TextureOverrideComponent3]\nhash=abc12345\ndrawindexed=3,0,0\n')
    inv=load_physical_inventory(root);view=PhysicalWardrobe(inv);req=view.requests((OVERVIEW,))
    e=IniEnrichment(inv);view.adopt_enrichment(e)
    assert view.requests((OVERVIEW,))==req and not e.ranges and view.scene(req)[0]
    if kind=='unresolved':
        view.toggle_expanded('@physical:authored-unresolved');row=next(r for r in view.rows() if r.key.startswith('@physical:draw:'))
        with pytest.raises(ValueError,match='no verified'):view.requests((row.key,))


@pytest.mark.parametrize('slot,res',[('vb0','Position'),('ib','Index')])
def test_genuine_ambiguity_kept(tmp_path,slot,res):
    root=source(tmp_path,bind('A')+f'if ResourceMergedSkeleton !== null\n{slot} = ResourceA{res}\nelse\n{slot} = ResourceB{res}\nendif\n$other = 1\n'+DRAW)
    inv,e=compare(root,tmp_path);assert not e.ranges and e.summary()['inspection_status_counts']=={'unresolved':1}


def test_external_include_and_resource_not_read(tmp_path,monkeypatch):
    root=setup(tmp_path,DRAW);ext=tmp_path/'outside';ext.mkdir();mesh(ext,'Meshes');(ext/'evil.ini').write_text(block('Ext','Meshes'))
    ini=root/'mod.ini';ini.write_text(ini.read_text().replace('Meshes/Position.buf','../outside/Meshes/Position.buf')+'\n[Include]\ninclude = ../outside/evil.ini\ninclude_recursive = ../outside\n')
    inv=load_physical_inventory(root)
    def guard(fn):
        def wrapped(p,*a,**k):
            assert not p.resolve().is_relative_to(ext),p
            return fn(p,*a,**k)
        return wrapped
    monkeypatch.setattr(Path,'read_text',guard(Path.read_text));monkeypatch.setattr(Path,'read_bytes',guard(Path.read_bytes))
    e=IniEnrichment(inv); assert len(e.blocked_references)>=3 and not e.ranges


def test_disabled_explicit_dependency(tmp_path):
    root=setup(tmp_path);mesh(root,'Meshes');(root/'DISABLED_R6Runtime.ini').write_text(block('Main','Meshes'));(root/'mod.ini').write_text('[Include]\ninclude = DISABLED_R6Runtime.ini\n')
    inv,e=compare(root,tmp_path);assert len(e.bodies)==1 and len(e.ranges)==1
    assert 'DISABLED_R6Runtime.ini' in e.bodies[0]['source_files']


def test_uv_binding_metadata_same_as_114a(tmp_path):
    from test_conditional_reachability_02kd1 import uv_fixture
    root=setup(tmp_path);uv_fixture(root);inv,e=compare(root,tmp_path)
    d=next(iter(e.draws.values()));assert d['per_draw_uv']['runtime_selection_unknown']


def test_stale_ini_and_geometry_rejected(tmp_path):
    root=setup(tmp_path,DRAW);inv=load_physical_inventory(root);e=IniEnrichment(inv);rid=next(iter(e.ranges))
    ini=root/'mod.ini';ini.write_text(ini.read_text()+'\n; changed\n')
    with pytest.raises((ValueError,OSError)):e.mesh(rid)
    inv=load_physical_inventory(root);e=IniEnrichment(inv);rid=next(iter(e.ranges));p=root/'Meshes/Position.buf';p.write_bytes(p.read_bytes()+b'bad')
    with pytest.raises((ValueError,OSError)):e.mesh(rid)


def test_no_scan_and_no_canonical_preparation(tmp_path,monkeypatch):
    root=setup(tmp_path,DRAW);inv=load_physical_inventory(root);before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    def forbidden(*a,**k):raise AssertionError('Unexpected scan/preparation')
    import physical_inventory, physical_mesh_association, wwmi_body_discovery, wwmi_geometry
    monkeypatch.setattr(physical_inventory,'scan',forbidden);monkeypatch.setattr(physical_mesh_association,'enumerate_tree',forbidden);monkeypatch.setattr(os,'walk',forbidden)
    monkeypatch.setattr(wwmi_body_discovery,'discover_bodies',forbidden);monkeypatch.setattr(wwmi_geometry,'load',forbidden)
    e=IniEnrichment(inv);assert len(e.ranges)==1
    assert before=={p:p.read_bytes() for p in before}


def test_adoption_guards_and_gui_failure_retention(tmp_path):
    root=setup(tmp_path,DRAW);v=PhysicalWardrobe(load_physical_inventory(root)); e=IniEnrichment(v.inventory)
    other=PhysicalWardrobe(load_physical_inventory(root))
    with pytest.raises(ValueError,match='another inventory'):other.adopt_enrichment(e)
    app=Mock();app.busy=False;app._active_physical_view.return_value=v;app.body_notice.text.return_value='Physical geometry ready.'
    f=method('_start_ini_enrichment');f(app,v)
    assert app._operation_preflight.call_count==1 and v.enrichment_attempted
    _,work,complete,fail=app._operation_preflight.call_args.args
    assert work().inventory is v.inventory
    fail('bad ini'); app._physical_read_failed.assert_not_called();app.plot.clear.assert_not_called()
    f(app,v);assert app._operation_preflight.call_count==1
    app._active_physical_view.return_value=other;complete(e);assert v.enrichment is None
    app._active_physical_view.return_value=v;complete(e);assert v.enrichment is e
    app._start_physical_inventory.assert_not_called();app.analyze.assert_not_called()


def test_invalid_draw_preserves_view(tmp_path):
    root=setup(tmp_path,'drawindexed=3,0,0\ndrawindexed=3,3,0\n');np.array([0,1,2,0,1,99],dtype='<u4').tofile(root/'Meshes/Index.buf')
    inv,e=compare(root,tmp_path);view=PhysicalWardrobe(inv);view.adopt_enrichment(e)
    assert len(e.ranges)==1 and e.summary()['inspection_status_counts']=={'local_geometry':1,'invalid_geometry':1}
    app=Mock();app.busy=False;app._active_physical_view.return_value=view
    bad=next(d for d in e.draws.values() if d['inspection_status']=='invalid_geometry')
    method('_physical_show')(app,view,(view.draw_key(bad['id']),));app.plot.clear.assert_not_called();app._operation_preflight.assert_not_called()


def test_director_entry_118_without_detection_or_morphology(tmp_path):
    from experiment_runner import invocation,experiment_details
    root=source(tmp_path);script=PROJECT/'experiments'/'118_ini_enrichment_integration.py'
    info=experiment_details(script);assert info['source_only'] and info['batch'] and not info['writes'] and info['parameter_source']=='protocol'
    before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    guard=tmp_path/'guard';guard.mkdir();(guard/'sitecustomize.py').write_text('''import sys
class Guard:
    def find_spec(self,fullname,*args):
        if fullname.startswith(('detection','morphology','cache_storage','accepted_context','engine_input','analysis_context','wwmi_body_analysis','wwmi_body_input','PySide6','pyvista','vtk')):
            raise AssertionError('Forbidden import: '+fullname)
        return None
sys.meta_path.insert(0,Guard())
''')
    cmd,env=invocation(script,PROJECT/'experiments',PROJECT/'thicc_tool',str(root),'')
    env['PYTHONPATH']=str(guard)+os.pathsep+env['PYTHONPATH'];out=tmp_path/'out';env.update(THICC_EXPERIMENT_SOURCE_MOD=str(root),THICC_EXPERIMENT_OUTPUT=str(out),THICC_PARAMETER_MODE='protocol',THICC_EXPERIMENT_MODE='batch')
    result=subprocess.run(cmd,env=env,cwd=PROJECT/'experiments',capture_output=True,text=True,timeout=45)
    assert result.returncode==0,result.stdout+result.stderr
    assert '[Experiment 118 - 02L-C INI Enrichment Integration] completed.' in result.stdout
    report=json.loads((out/'118_ini_enrichment_integration'/'118_summary.json').read_text())
    assert report['physical_inventory_preserved'] and report['inspection_status_counts']=={'local_geometry_runtime_unverified':1}
    assert report['sampled_ranges']==1 and not report['anatomy_published']
    assert before=={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_prior_mapping_budget_and_aligned_subrange(tmp_path,monkeypatch):
    import physical_inventory
    root=setup(tmp_path,'drawindexed=3,0,0\ndrawindexed=3,3,0\n')
    np.array([[0,0,0],[1,0,0],[0,1,0],[1,1,0]],dtype='<f4').tofile(root/'Meshes/Position.buf')
    np.array([0,1,2,1,2,3],dtype='<u4').tofile(root/'Meshes/Index.buf')
    monkeypatch.setattr(physical_inventory,'MAPPING_BUDGET',0)
    inv=load_physical_inventory(root);assert not inv.summary['retained_mappings']
    e=IniEnrichment(inv);assert len(e.ranges)==2 and len(e.links)==2
    for rid,links in e.links.items():assert links[0]['islands']==[{'id':0,'triangles_in_draw':1}]


def test_118_runtime_guard_budget_preserves_baseline(tmp_path,monkeypatch):
    import physical_ini_ranges
    root=source(tmp_path,bind('A')+DRAW+BLEND_BRANCH+'drawindexed = 3,3,0\n')
    np.array([0,1,2,0,2,1],dtype='<u4').tofile(root/'Meshes/Index.buf')
    monkeypatch.setattr(physical_ini_ranges,'TOTAL_TRIANGLE_BUDGET',1)
    e=IniEnrichment(load_physical_inventory(root));assert e.summary()['inspection_status_counts']=={'local_geometry':1,'pending_budget':1}

"""02L-B production presentation, lifecycle, and isolation (no native Qt)."""
import ast
from pathlib import Path
import os
import sys
import time
from unittest.mock import Mock
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'thicc_tool'),str(ROOT/'experiments')]
from physical_inventory import load_physical_inventory
from physical_wardrobe import PhysicalWardrobe, OVERVIEW
from test_physical_inventory_02la import write_mesh, P


def fixture(root):
    write_mesh(root/'Normal'/'Meshes',indices=(1,2,3,4,5,6))
    write_mesh(root/'Transform'/'Meshes',indices=(1,2,3,4,5,6))
    (root/'Normal'/'Meshes'/'UnpairedPosition.buf').write_bytes(P.tobytes())
    (root/'Normal'/'Meshes'/'BadIndex.buf').write_bytes(np.array([65535,65535,65535],dtype='<u2').tobytes())
    (root/'mod.ini').write_bytes(b'not a valid ini')
    return PhysicalWardrobe(load_physical_inventory(root))


def test_folder_scope_overview_only_preferred(tmp_path):
    view=fixture(tmp_path)
    assert view.scope=='Normal/Meshes'
    rows=list(view.rows()); assert rows[0].key==OVERVIEW
    assert not any('BadIndex' in r.name for r in rows)
    assert not any(r.key.startswith('@physical:mesh:') for r in rows)
    req=view.requests((OVERVIEW,)); assert len(req[0])==1
    h=req[0][0][0]; assert view.records[h]['index_width_bytes']==4
    assert view.records[h]['position'].startswith('Normal/')
    view.set_scope('Transform/Meshes'); assert view.selected==(OVERVIEW,)
    assert len(view.overview())==1 and view.records[view.overview()[0]]['position'].startswith('Transform/')
    view.set_scope(None); assert len(view.overview())==2
    assert len({view.records[h]['index'] for h in view.overview()})==2
    assert view.inventory.summary['confirmed_semantic_meshes']==0


def test_alternatives_lazy_islands_and_identity(tmp_path):
    write_mesh(tmp_path,indices=(1,2,3,4,5,6)); view=PhysicalWardrobe(load_physical_inventory(tmp_path))
    key=next(iter(view.groups)); _,candidates,preferred=view.groups[key]
    assert len(candidates)==2 and preferred
    assert view.expand_request(key) is None; view.toggle_expanded(key)
    hk=view.hypothesis_key(preferred); assert view.expand_request(hk)==preferred
    view.toggle_expanded(hk,view.inventory.islands(preferred))
    islands=[r for r in view.rows() if r.key.startswith('@physical:island:')]
    assert len(islands)==2
    req=view.requests([r.key for r in islands]); assert req==(((preferred,(1,4)),),())
    scene,clouds=view.scene(view.requests((islands[1].key,)))
    assert not clouds and scene[0][0]==islands[1].key
    np.testing.assert_array_equal(scene[0][1],P[[4,5,6]])
    assert view.requests((key,hk,islands[1].key))==(((preferred,None),),())
    with pytest.raises(ValueError,match='one alternative'): view.requests(tuple(view.hypothesis_key(h) for h in candidates))
    view.toggle_expanded(hk); assert view.expand_request(hk) is None
    view.toggle_expanded(hk); assert [r.key for r in view.rows() if r.key.startswith('@physical:island:')]==[r.key for r in islands]


def test_ambiguous_no_preference_never_guessed(tmp_path):
    # A valid small R16 stream with two plausible positions (different families).
    write_mesh(tmp_path,'A',2); (tmp_path/'AIndex.buf').rename(tmp_path/'OtherIndex.buf')
    P.tofile(tmp_path/'BPosition.buf')
    view=PhysicalWardrobe(load_physical_inventory(tmp_path)); key=next(k for k,(g,_,_) in view.groups.items() if g['index']=='OtherIndex.buf')
    assert view.groups[key][2] is None and not view.overview()
    with pytest.raises(ValueError,match='Expand'):view.requests((key,))
    view.toggle_expanded(key); h=view.groups[key][1][0]; m,_=view.scene(view.requests((view.hypothesis_key(h),)))
    assert len(m)==1


def test_point_only_and_stale_reads(tmp_path):
    (tmp_path/'Position.buf').write_bytes(P.tobytes()); view=PhysicalWardrobe(load_physical_inventory(tmp_path))
    assert not view.groups and not view.overview()
    key=view.cloud_key('Position.buf'); meshes,clouds=view.scene(view.requests((key,)))
    assert not meshes and len(clouds)==1
    np.testing.assert_array_equal(clouds[0][1],P)
    (tmp_path/'Position.buf').write_bytes(P.tobytes()+b'bad')
    with pytest.raises((OSError,ValueError)):view.scene(view.requests((key,)))


def test_single_layout_group_direct_island_expansion(tmp_path):
    # R16 size not divisible by 12: exactly one complete 3-index triangle.
    write_mesh(tmp_path,width=2,indices=(1,2,3));view=PhysicalWardrobe(load_physical_inventory(tmp_path))
    key=next(iter(view.groups)); _,candidates,p=view.groups[key]
    assert len(candidates)==1 and p
    h=view.expand_request(key); assert h==p
    view.toggle_expanded(key,view.inventory.islands(h)); rows=list(view.rows())
    assert any(r.depth==1 and r.key.startswith('@physical:island:') for r in rows)


GUI=ast.parse((ROOT/'thicc_tool'/'thicc_tool_gui.pyw').read_text())
METHODS={n.name:n for n in next(n for n in GUI.body if isinstance(n,ast.ClassDef) and n.name=='App').body if isinstance(n,ast.FunctionDef)}
def method(name,**values):
    ns={'Path':Path,'os':os,'time':time,**values}
    exec(compile(ast.Module(body=[METHODS[name]],type_ignores=[]),'gui','exec'),ns)
    return ns[name]


def test_open_before_analyze_and_reopen_reuses(tmp_path):
    app=Mock(); app.busy=False; app.batch=None; app.analysis=None; app._active_physical_view.return_value=None
    f=method('load_mod_folder',messagebox=Mock()); assert f(app,str(tmp_path))
    app._start_physical_inventory.assert_called_once_with(str(tmp_path.resolve()))
    app.analyze.assert_not_called(); app._discover_for_analysis.assert_not_called(); app.write_cfg.assert_not_called()
    app._physical_view=Mock(source=str(tmp_path.resolve())); app._active_physical_view.return_value=app._physical_view
    assert f(app,str(tmp_path)); assert app._start_physical_inventory.call_count==1
    assert f(app,str(tmp_path),refresh=True); assert app._start_physical_inventory.call_count==2


def test_dirty_wardrobe_not_silently_written(tmp_path):
    app=Mock();app.busy=False;app.batch=None;app.analysis={'ready':False};app.analyzed_mod='prior';app._wardrobe_dirty=True;app._active_physical_view.return_value=None
    msg=Mock();msg.askyesno.return_value=False
    assert not method('load_mod_folder',messagebox=msg)(app,str(tmp_path))
    app.write_cfg.assert_not_called();app._clear_body_view.assert_not_called();app._start_physical_inventory.assert_not_called()


def test_physical_failure_keeps_inventory_no_second_scan(tmp_path):
    view=fixture(tmp_path); app=Mock(); app.batch=None; app._physical_view=view;app._physical_source_matches.return_value=True;app._active_physical_view.return_value=view;app._viewer_has_geometry=True
    body={'body_key':'b'};assert method('_restore_physical_view')(app,'failed',body)
    assert app._physical_failed_body==(body,'failed')
    app._start_physical_inventory.assert_not_called();app._physical_show.assert_not_called();app._physical_rows.assert_called_once_with(view)
    app._physical_source_matches.return_value=False
    assert not method('_restore_physical_view')(app,'failed',body)


def test_physical_source_guard(tmp_path):
    app=Mock(); app._closing=False; app._physical_presented=True; app._physical_view=Mock(source=str(tmp_path));app._physical_source_matches.return_value=True
    assert method('_active_physical_view')(app) is app._physical_view
    app._physical_source_matches.return_value=False;assert method('_active_physical_view')(app) is None
    app._physical_presented=False;app._physical_source_matches.return_value=True;assert method('_active_physical_view')(app) is None


@pytest.mark.parametrize('name,args',[('set_role',('skin',)),('set_anatomy',(True,)),('save_anatomy',()),('reset_auto',()),('toggle_visibility',()),('edit_label',(1,1))])
def test_physical_rows_never_write_roles_or_ini(name,args):
    app=Mock();app._physical_presented=True
    method(name)(app,*args)
    app.write_cfg.assert_not_called();app.read_cfg.assert_not_called();app.analyze_saved.assert_not_called()
    app._active_geometry_inspection.assert_not_called()


def test_director_and_readonly_presentation(tmp_path):
    from experiment_runner import invocation,experiment_details
    import subprocess
    root=tmp_path/'mod';root.mkdir();fixture(root)
    before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    script=ROOT/'experiments'/'117_physical_wardrobe_integration.py'
    info=experiment_details(script);assert info['source_only'] and info['batch'] and not info['writes']
    guard=tmp_path/'guard';guard.mkdir();(guard/'sitecustomize.py').write_text('''import sys
class Guard:
    def find_spec(self,fullname,path=None,target=None):
        if fullname.startswith(('wwmi_','detection','morphology','cache_storage','accepted_context','engine_input','analysis_context','experiment_worker','PySide6','pyvista','vtk')):
            raise AssertionError('Forbidden import: '+fullname)
        return None
sys.meta_path.insert(0,Guard())
''')
    cmd,env=invocation(script,ROOT/'experiments',ROOT/'thicc_tool',str(root),'')
    env['PYTHONPATH']=str(guard)+os.pathsep+env['PYTHONPATH'];out=tmp_path/'out';env.update(THICC_EXPERIMENT_SOURCE_MOD=str(root),THICC_EXPERIMENT_OUTPUT=str(out),THICC_PARAMETER_MODE='protocol',THICC_EXPERIMENT_MODE='batch')
    result=subprocess.run(cmd,env=env,cwd=ROOT/'experiments',capture_output=True,text=True,timeout=45)
    assert result.returncode==0,result.stdout+result.stderr
    assert '[Experiment 117 - 02L-B Physical Wardrobe Integration] completed.' in result.stdout
    assert (out/'117_physical_wardrobe_integration'/'117_summary.json').exists()
    assert before=={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_same_position_provisional_preview_uses_existing_topology_evidence(tmp_path):
    from types import SimpleNamespace
    from copy import deepcopy
    write_mesh(tmp_path,indices=(1,2,3,4,5,6)); inv=load_physical_inventory(tmp_path)
    records=inv.records; groups=inv.groups
    g=next(g for g in groups if g['named_index']); g['status']='ambiguous';g['preferred_hypothesis']=None
    # Real 116 reports have viable R16 and R32 layouts with differing
    # degeneracy but no diagnostic preference (nonzero high words).
    inventory=SimpleNamespace(records=records,groups=groups,positions=inv.positions,source=inv.source,mesh=inv.mesh,islands=inv.islands)
    before=deepcopy(groups); v=PhysicalWardrobe(inventory); k=next(k for k,(g,_,_) in v.groups.items() if g['named_index'])
    assert v.groups[k][2] is None and v.groups[k][0]['status']=='ambiguous'
    h=v.previews[k]; assert v.records[h]['index_width_bytes']==4
    assert v.requests((OVERVIEW,))==(((h,None),),())
    assert v.requests((k,))==(((h,None),),())
    assert 'provisional preview' in next(r.detail for r in v.rows() if r.key==k)
    assert len(v.scene(v.requests((k,)))[0])==1 and groups==before
    # Equal evidence: do not invent an ordering by index width.
    for r in records:
        if r['id'] in g['hypotheses'] and r['result']=='viable_hypothesis': r['metrics']['degenerate_fraction']=0.
    v=PhysicalWardrobe(inventory); assert k not in v.previews


def test_worker_returns_one_inventory_and_starts_overview(tmp_path):
    import physical_inventory
    from unittest.mock import patch
    v=fixture(tmp_path); app=Mock();app._closing=False;app._physical_source_matches.return_value=True
    pending=[]
    app._operation_preflight.side_effect=lambda label,work,complete,failed: pending.append((work,complete,failed))
    with patch.object(physical_inventory,'load_physical_inventory',return_value=v.inventory) as load:
        method('_start_physical_inventory')(app,str(tmp_path))
        assert len(pending)==1 and not load.called
        work,complete,_=pending[0]; result=work(); complete(result)
        load.assert_called_once_with(str(tmp_path))
    assert app._physical_view is result;app._present_physical_view.assert_called_once_with(result)
    app._physical_show.assert_called_once_with(result,(OVERVIEW,));app.analyze.assert_not_called()
    app._physical_source_matches.return_value=False; app._present_physical_view.reset_mock()
    complete(result);app._present_physical_view.assert_not_called()


def test_startup_opens_physical_not_analyze(tmp_path):
    app=Mock();app._closing=False;app.busy=False;app.analysis=None;app.mod.get.return_value=str(tmp_path)
    method('startup_auto_analysis')(app)
    app.load_mod_folder.assert_called_once_with(str(tmp_path));app.analyze.assert_not_called()


def test_source_change_releases_inventory_without_morphology(tmp_path):
    app=Mock();app._physical_view=Mock(source=str(tmp_path));app._physical_source_matches.return_value=False;app._physical_presented=True;app.plot=None
    method('_physical_path_changed')(app)
    assert app._physical_view is None and app._physical_failed_body is None
    app._physical_mode.assert_called_once_with(False);app.tree.setRowCount.assert_called_once_with(0)
    app.analyze.assert_not_called();app._load_morphology_context.assert_not_called()

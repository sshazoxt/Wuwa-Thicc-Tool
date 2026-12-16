import ast
from pathlib import Path
from unittest.mock import Mock
import sys
import time
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
from test_conditional_bindings_02kd import fixture, bind
from wwmi_body_discovery import discover_bodies
from wwmi_ini import FULL_BODY
from wardrobe_geometry import open_wardrobe, GeometryWardrobe


def session(root):
    inv,_=discover_bodies(root,validate=False)
    return open_wardrobe(root,inv['bodies'][0]['body_key'])


def partial(root):
    fixture(root,'drawindexed = 3,0,0\n'+bind('A')+'; Draw local\ndrawindexed = 3,0,0\n; Draw duplicate\ndrawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    return session(root)


def test_local_assignments_and_duplicates(tmp_path):
    v=partial(tmp_path); assert v.counts=={'available':2,'unavailable':1}
    names=list(v.inventory.draws); bad=next(n for n in v.records if not v.editable(n))
    v.assign([names[0],bad,FULL_BODY],'skin');v.include([names[0],bad,FULL_BODY],True)
    assert v.roles=={names[0]:'skin'} and v.anatomy=={names[0]}
    assert len(v.meshes((FULL_BODY,)))==1 and len(v.meshes(names))==1
    n,p,t,ids=v.meshes((names[0],))[0]
    assert n==names[0];np.testing.assert_array_equal(p,v.inventory.positions[ids]);np.testing.assert_array_equal(ids[t],v.inventory.faces[n]); assert not v.meshes((bad,))
    v.toggle(names);assert not v.meshes((FULL_BODY,));assert v.meshes((names[0],)) # explicit inspection of hidden
    v.toggle(names);assert v.meshes((FULL_BODY,))


def test_draft_isolated_and_exact(tmp_path):
    root=tmp_path/'mod';root.mkdir();v=partial(root);n=next(iter(v.inventory.draws))
    before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    v.assign([n],'garment');v.include([n],True);v.labels[n]='manual'
    path=v.save(tmp_path/'cache');assert path.name=='draft.json'
    assert set(p.name for p in (tmp_path/'cache').rglob('*.json'))=={'draft.json'}
    other=session(root);assert other.load(tmp_path/'cache') and other.draft()==v.draft()
    assert before=={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    p=root/'Meshes/Position.buf'; arr=np.fromfile(p,dtype='<f4');arr[0]+=1;arr.tofile(p)
    with pytest.raises(ValueError,match='does not match'):session(root).load(tmp_path/'cache')


def test_draft_invalid_role_and_unavailable(tmp_path):
    v=partial(tmp_path); bad=next(n for n in v.records if not v.editable(n));n=next(iter(v.inventory.draws))
    for roles in ({bad:'skin'},{n:['skin']},{n:'invalid'}):
        with pytest.raises(ValueError):v.restore({**v.draft(),'roles':roles})
    assert not v.roles


def test_empty_local_inventory(tmp_path):
    fixture(tmp_path,'drawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    v=session(tmp_path); assert not v.inventory.draws and not v.meshes((FULL_BODY,))


def test_independent_body_draft(tmp_path):
    for d in ('Normal','Transform'):
        (tmp_path/d).mkdir();fixture(tmp_path/d,bind('A')+'drawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    inv,_=discover_bodies(tmp_path,validate=False)
    a,b=[open_wardrobe(tmp_path,r['body_key']) for r in inv['bodies']]
    assert a.draft_path(tmp_path/'cache')!=b.draft_path(tmp_path/'cache')
    with pytest.raises(ValueError):b.restore(a.draft())

GUI=ast.parse((Path(__file__).resolve().parents[1]/'thicc_tool/thicc_tool_gui.pyw').read_text())
METHODS={n.name:n for n in next(n for n in GUI.body if isinstance(n,ast.ClassDef) and n.name=='App').body if isinstance(n,ast.FunctionDef)}
def method(name,**values):
    ns={'Path':Path,'FULL_BODY':FULL_BODY,'time':time,**values}
    exec(compile(ast.Module(body=[METHODS[name]],type_ignores=[]),'gui','exec'),ns)
    return ns[name]


def test_preparation_failure_opens_geometry_not_analysis():
    app=Mock();app.batch=None;body={'draws':[]}
    method('_body_prepare_failed')(app,'failure',body)
    app._open_geometry_inspection.assert_called_once_with(body,'failure');assert app._body_model is None
    app._analyze_model.assert_not_called()


def test_manual_gui_callbacks_do_not_analyze(tmp_path,monkeypatch):
    v=partial(tmp_path);n=next(iter(v.inventory.draws));app=Mock();app.busy=False;app._active_geometry_inspection.return_value=v;app.tree.selection.return_value=[1];app.tree.item.return_value=n
    method('set_role')(app,'skin');method('set_anatomy')(app,True)
    import cache_storage;monkeypatch.setattr(cache_storage,'CACHE_ROOT',tmp_path.parent/'isolated_drafts')
    method('save_anatomy')(app);assert v.roles=={n:'skin'} and v.anatomy=={n}
    assert v.draft_path(cache_storage.CACHE_ROOT).exists();app.analyze_saved.assert_not_called();app.write_cfg.assert_not_called()
    msg=Mock();assert method('_check_mod',messagebox=msg)(app) is None;app._check_source.assert_not_called()


def test_viewer_routes_before_analysis_check():
    app=Mock();app.busy=False;app.analysis=None;view=object();app._active_geometry_inspection.return_value=view
    method('_render_view')(app,names=('part',))
    app._render_geometry_inspection.assert_called_once_with(view,('part',))


def test_accepted_viewer_not_overridden():
    app=Mock();app.busy=False;app.analysis=None;app._active_geometry_inspection.return_value=None
    msg=Mock();method('_render_view',messagebox=msg)(app,names=('part',))
    app._render_geometry_inspection.assert_not_called();msg.showinfo.assert_called_once()


def test_active_source_and_body_guard(tmp_path):
    v=partial(tmp_path);app=Mock();app._closing=False;app._geometry_inspection=v;app.mod.get.return_value=str(tmp_path);app._body_key=v.inventory.body_key
    fn=method('_active_geometry_inspection');assert fn(app) is v
    app._body_key='other';assert fn(app) is None
    app._body_key=v.inventory.body_key;app.mod.get.return_value=str(tmp_path/'other');assert fn(app) is None

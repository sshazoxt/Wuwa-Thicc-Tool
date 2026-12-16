"""02K-D3 production reader, private canonical input and viewer UV addressing."""
from pathlib import Path
import sys
import json
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
from test_conditional_reachability_02kd1 import uv_fixture
from test_conditional_bindings_02kd import fixture, bind
from wwmi_draw_resources import analyze
from wwmi_geometry import load
from wwmi_body_discovery import discover_bodies
from wwmi_body_input import export_body,copy_canonical_input
from wwmi_body_resources import _canonical_stamps,catalog
from wwmi_draw_uv import read_canonical_uv,viewer_coords
from wwmi_ini import parse_draws


def runtime(root, *, stable=False, **kwargs):
    root.mkdir();ini=uv_fixture(root,**kwargs)
    if stable:
        ini.write_text(ini.read_text().replace('$other = 1\ndrawindexed','drawindexed'))
    return ini

@pytest.mark.parametrize('stable',[False,True])
def test_one_geometry_one_draw_multiple_uv(tmp_path,stable):
    root=tmp_path/'mod';ini=runtime(root,stable=stable)
    r=analyze(ini); assert len(r['draws'])==1
    d=r['draws'][0]; assert d['validation']=='valid' and d['per_draw_uv']['runtime_selection_unknown']
    g=load(ini,report=r); assert len(g.positions)==len(g.indices)==3 and len(g.origins)==len(g.draws)==1
    assert g.texcoords is None
    name=next(iter(g.draws)); ids=np.array([2,0])
    assert np.array_equal(g.uv_bank.coords(name,ids,resource='resourceuv1'),np.zeros((2,2)))
    assert np.array_equal(g.uv_bank.coords(name,ids,resource='resourceuv2'),np.ones((2,2)))
    with pytest.raises(ValueError,match='left solid'): viewer_coords(g.uv_bank,name,ids)
    for path,arr in g.split(g.positions,g.vectors).items(): assert path.read_bytes()==arr.tobytes()
    assert not catalog(root)['direct']


def test_canonical_roundtrip_private_copy_and_stamps(tmp_path):
    root=tmp_path/'mod';ini=runtime(root)
    inv,reports=discover_bodies(root);b=inv['bodies'][0];assert not b['errors']
    out=tmp_path/'model';export_body(root,b,reports[b['id']],out)
    assert b['detector_input']=='local_only_canonical'
    assert not (out/'Meshes'/'TexCoord.buf').exists()
    assert 'vb2 =' not in (out/'mod.ini').read_text()
    name=next(iter(b['draw_ranges']))
    bank=read_canonical_uv(out,parse_draws(str(out/'mod.ini')),b['vertices'])
    private=copy_canonical_input(out,tmp_path/'private',b)
    restored=read_canonical_uv(private,b['draw_ranges'],b['vertices'])
    assert restored.manifest()==bank.manifest()
    assert np.array_equal(restored.coords(name,np.array([0]),resource='resourceuv2'),np.ones((1,2)))
    before=_canonical_stamps(out); path=out/'uv_manifest.json'; path.write_text(path.read_text()+' ')
    assert _canonical_stamps(out)!=before
    (out/'uv0_streams.npz').unlink()
    with pytest.raises(ValueError,match='Incomplete per-draw UV'): copy_canonical_input(out,tmp_path/'invalid',b)


def test_static_distinct_uv_same_geometry_and_viewer(tmp_path):
    root=tmp_path/'mod';root.mkdir()
    commands=bind('A')+'vb2 = ResourceUV1\n; Draw First\ndrawindexed = 3,0,0\nvb2 = ResourceUV2\n; Draw Second\ndrawindexed = 3,0,0\n'
    tail=''.join(f'[ResourceUV{i}]\ntype = Buffer\nformat = R32G32_FLOAT\nstride = 8\nfilename = uv{i}.bin\n' for i in (1,2))
    ini=fixture(root,commands,prefixes=('A',),folders={'A':'Meshes'},tail=tail)
    np.zeros((3,2),dtype='<f4').tofile(root/'uv1.bin');np.ones((3,2),dtype='<f4').tofile(root/'uv2.bin')
    from wwmi_multibuffer import find_multibuffer_ini
    assert find_multibuffer_ini(root)==ini and not catalog(root)['direct']
    g=load(ini);a,b=g.draws;assert g.draws[a]==g.draws[b] and len(g.indices)==3
    assert np.array_equal(viewer_coords(g.uv_bank,a,np.array([0,1])),np.zeros((2,2)))
    assert np.array_equal(viewer_coords(g.uv_bank,b+' :: Island 001',np.array([0,1])),np.ones((2,2)))
    import viewer3d as v
    from unittest.mock import patch
    from types import SimpleNamespace
    from test_textured_viewer_050b import Actor
    actors=[Actor(),Actor()]; meshes=[SimpleNamespace(),SimpleNamespace()]; logs=[]
    report={'parts':{a:{'status':'resolved','path':'a.dds'},b:{'status':'resolved','path':'b.dds'}},'warnings':[]}
    pv=SimpleNamespace(Color=lambda c:SimpleNamespace(float_rgb=(.5,.6,.7)))
    with patch.dict(sys.modules,{'pyvista':pv}),patch.object(v,'_texture_geometry',return_value=(ini,g)),patch.object(v,'resolve_textures',return_value=report):
        assert v.apply_view_textures(root,ini,[(name,np.array([0,1]),m,actor,'#fff') for name,m,actor in zip((a,b),meshes,actors)],SimpleNamespace(get=lambda p:object()),logs.append)==2
    assert np.array_equal(meshes[0].active_texture_coordinates,[[0,1],[0,1]])
    assert np.array_equal(meshes[1].active_texture_coordinates,[[1,0],[1,0]])

@pytest.mark.parametrize('kwargs',[{'bad':True},{'other_stream':True}])
def test_no_promotion_for_invalid_or_non_uv(tmp_path,kwargs):
    ini=runtime(tmp_path/'mod',**kwargs);assert analyze(ini)['draws'][0]['validation']=='ambiguous_binding'
    with pytest.raises(ValueError,match='Unresolved or invalid'): load(ini)


def test_runtime_uv_corruption_invalidates_cached_resource_report(tmp_path):
    from wwmi_multibuffer import resource_report
    root=tmp_path/'mod';ini=runtime(root);r=resource_report(ini)
    assert r['draws'][0]['validation']=='size_validated'
    np.full((3,2),np.nan,dtype='<f2').tofile(root/'uv2.bin')
    r2=resource_report(ini); assert r2 is not r and r2['draws'][0]['validation']=='ambiguous_binding'


def test_prepared_cache_reuse_and_uv_source_validation(tmp_path,monkeypatch):
    import cache_storage as storage
    from wwmi_body_analysis import prepare_body
    from wwmi_body_resources import assert_current
    from unittest.mock import patch
    root=tmp_path/'source';ini=runtime(root)
    monkeypatch.setattr(storage,'CACHE_ROOT',tmp_path/'cache')
    data=catalog(root);key=data['inventory']['bodies'][0]['body_key']
    uid=storage.source_scope_key(root)
    model,b=prepare_body(data,key); model=Path(model)
    assert_current(model)
    assert read_canonical_uv(model,b['draw_ranges'],b['vertices']) is not None
    with patch('wwmi_body_analysis.export_body',side_effect=AssertionError('Unnecessary rebuild')):
        assert prepare_body(catalog(root),key)[0]==str(model)
    np.full((3,2),.25,dtype='<f2').tofile(root/'uv2.bin')
    assert storage.source_scope_key(root)!=uid
    with pytest.raises(ValueError,match='changed'): assert_current(model)
    model2,b2=prepare_body(catalog(root),key)
    assert model2==str(model)
    bank=read_canonical_uv(model,b2['draw_ranges'],b2['vertices'])
    name=next(iter(b2['draw_ranges']))
    assert np.array_equal(bank.coords(name,np.array([0]),resource='resourceuv2'),np.full((1,2),.25))


def test_prepared_viewer_never_selects_runtime_uv(tmp_path,monkeypatch):
    import cache_storage as storage
    import viewer3d as v
    from wwmi_body_analysis import prepare_body
    from types import SimpleNamespace
    from unittest.mock import patch
    from test_textured_viewer_050b import Actor
    root=tmp_path/'source';ini=runtime(root)
    monkeypatch.setattr(storage,'CACHE_ROOT',tmp_path/'cache')
    data=catalog(root);model,b=prepare_body(data,data['inventory']['bodies'][0]['body_key'])
    name=next(iter(b['draw_ranges'])); actor=Actor(); logs=[]
    report={'parts':{name:{'status':'resolved','path':'a.dds'}},'warnings':[]}
    pv=SimpleNamespace(Color=lambda c:SimpleNamespace(float_rgb=(.5,.6,.7)))
    with patch.dict(sys.modules,{'pyvista':pv}),patch.object(v,'resolve_textures',return_value=report) as resolve:
        assert v.apply_view_textures(model,str(Path(model)/'mod.ini'),[(name,np.array([0,1]),SimpleNamespace(),actor,'#fff')],None,logs.append)==0
        assert resolve.call_args.args[:2]==(root,ini)
    assert actor.texture is None and any('Runtime UV/texture selection unknown' in s for s in logs)

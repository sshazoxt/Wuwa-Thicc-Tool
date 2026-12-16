from pathlib import Path
import sys
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
from test_conditional_bindings_02kd import fixture, bind
from wwmi_body_discovery import discover_bodies
from wwmi_body_input import export_body
from wwmi_geometry import load, named_draws
from wwmi_geometry_inventory import load_geometry_inventory


def open_view(root):
    inv,reports=discover_bodies(root,validate=False)
    b=inv['bodies'][0]
    return load_geometry_inventory(root,b['body_key']),b,reports[b['id']]


def test_partial_inventory(tmp_path):
    root=tmp_path/'mod'; root.mkdir()
    fixture(root,'; Draw incoming\ndrawindexed = 3,0,0\n'+bind('A')+'; Draw body\ndrawindexed = 3,0,0\n; Draw duplicate\ndrawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    v,b,r=open_view(root)
    assert [d['name'] for d in v.records]==[n for n,_ in named_draws(r)]
    assert [d['geometry_status'] for d in v.records]==['unavailable','available','available']
    assert v.records[0]['geometry_range'] is None and v.records[0]['physical_block'] is None
    assert len(v.positions)==len(v.indices)==3 and len(v.blocks)==1 and len(v.faces)==2
    assert v.records[1]['geometry_range']==v.records[2]['geometry_range']
    assert not v.positions.flags.writeable and not v.indices.flags.writeable
    assert all(not f.flags.writeable for f in v.faces.values())
    assert b['errors'] and v.preparation_errors
    with pytest.raises(ValueError,match='unresolved body'): export_body(root,b,r,tmp_path/'model')
    assert not (tmp_path/'model').exists()
    assert before=={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_conventional_equivalence(tmp_path):
    ini=fixture(tmp_path,bind('A')+'drawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    v,b,r=open_view(tmp_path); g=load(ini,report=r,original=True)
    assert not b['errors'] and v.draws==g.draws and v.blocks==g.origins
    assert np.array_equal(v.positions,g.positions) and np.array_equal(v.indices,g.indices)


def test_bad_index_only_blocks_affected_draw(tmp_path):
    fixture(tmp_path,bind('A')+'drawindexed = 3,0,0\n'+bind('B')+'drawindexed = 3,0,0\n',prefixes=('A','B'))
    np.array([0,1,99],dtype='<u4').tofile(tmp_path/'Meshes/B/Index.buf')
    v,_,_=open_view(tmp_path)
    assert len(v.draws)==1 and len(v.positions)==3
    assert v.records[1]['geometry_status']=='unavailable' and 'vertex reference' in v.records[1]['reason']
    assert 'Meshes/B/Position.buf' in v.unassigned_position_resources


def test_missing_vector_and_blend(tmp_path):
    fixture(tmp_path,bind('A')+'drawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    (tmp_path/'Meshes/Vector.buf').unlink(); (tmp_path/'Meshes/Blend.buf').unlink()
    v,b,r=open_view(tmp_path)
    assert len(v.draws)==1 and len(v.positions)==3
    assert not v.records[0]['vector_available'] and v.records[0]['vector_reason']
    assert b['errors']


def test_bad_positions_isolated(tmp_path):
    fixture(tmp_path,bind('A')+'drawindexed = 3,0,0\n'+bind('B')+'drawindexed = 3,0,0\n',prefixes=('A','B'))
    np.full((3,3),np.nan,dtype='<f4').tofile(tmp_path/'Meshes/A/Position.buf')
    v,_,_=open_view(tmp_path)
    assert len(v.draws)==1 and 'Non-finite' in v.records[0]['reason']


def test_original_positions(tmp_path):
    fixture(tmp_path,bind('A')+'drawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    p=tmp_path/'Meshes/Position.buf'; original=p.read_bytes(); Path(str(p)+'.orig').write_bytes(original)
    np.ones((3,3),dtype='<f4').tofile(p)
    v,b,_=open_view(tmp_path)
    live=load_geometry_inventory(tmp_path,b['body_key'],original=False)
    assert v.positions.astype('<f4').tobytes()==original and np.all(live.positions==1)
    assert p.read_bytes()!=original


def test_unreachable_kept(tmp_path):
    from test_conditional_reachability_02kd1 import CHOICES, DEAD
    fixture(tmp_path,CHOICES+DEAD+bind('A')+'drawindexed = 3,0,0\n',prefixes=('A','B'))
    v,_,_=open_view(tmp_path)
    assert len(v.draws)==1 and len(v.records)==2
    assert v.records[-1]['geometry_status']=='unreachable' and v.records[-1]['geometry_range'] is None


def test_two_bodies_selected_independently(tmp_path):
    for folder in ('Normal','Transform'):
        root=tmp_path/folder; root.mkdir()
        fixture(root,bind('A')+'drawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    np.full((3,3),7,dtype='<f4').tofile(tmp_path/'Transform/Meshes/Position.buf')
    inv,_=discover_bodies(tmp_path,validate=False)
    views={b['ini']:load_geometry_inventory(tmp_path,b['body_key']) for b in inv['bodies']}
    assert len(views)==2 and np.all(views['Transform/mod.ini'].positions==7)
    assert not np.all(views['Normal/mod.ini'].positions==7)
    assert views['Normal/mod.ini'].body_key!=views['Transform/mod.ini'].body_key


def test_anatomical_loader_not_invoked(tmp_path,monkeypatch):
    fixture(tmp_path,bind('A')+'drawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    import wwmi_geometry
    def forbidden(*a,**k):
        raise AssertionError('Anatomical loading is not needed')
    monkeypatch.setattr(wwmi_geometry,'load',forbidden)
    monkeypatch.setattr(wwmi_geometry,'_palettes',forbidden)
    v,_,_=open_view(tmp_path)
    assert len(v.draws)==1


def test_index16_alternative_extension(tmp_path):
    ini=fixture(tmp_path,bind('A')+'drawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'})
    ini.write_text(ini.read_text().replace('DXGI_FORMAT_R32_UINT','R16_UINT').replace('Index.buf','Index.ib'))
    (tmp_path/'Meshes/Index.buf').unlink()
    np.arange(3,dtype='<u2').tofile(tmp_path/'Meshes/Index.ib')
    v,_,_=open_view(tmp_path)
    assert np.array_equal(v.indices,np.arange(3))

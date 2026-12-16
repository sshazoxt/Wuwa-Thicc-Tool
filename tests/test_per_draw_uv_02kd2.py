"""02K-D2 experiment boundary: one draw, multiple UV streams, no mod writes."""
from pathlib import Path
from importlib import import_module
import json
import sys
import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'experiments'))
from test_conditional_bindings_02kd import fixture, bind
from test_conditional_reachability_02kd1 import uv_fixture
from wwmi_draw_resources import analyze
from wwmi_geometry import load
from _per_draw_uv_resolution import DrawUVBank
exp = import_module('105_per_draw_uv_resolution')


def contents(root):
    return {p.relative_to(root):p.read_bytes() for p in root.rglob('*') if p.is_file()}


def test_runtime_uv_one_draw_and_no_duplicate_physical_vertices(tmp_path):
    root=tmp_path/'mod';root.mkdir();ini=uv_fixture(root)
    original=contents(root)
    out=tmp_path/'out'; row=exp.run(root,out)[0]
    assert row['runtime_candidates']==row['runtime_uv_verified']==1
    assert row['canonical_draws']==row['physical_blocks_after']==1
    assert row['vertices_after']==3 and row['canonical_indices']==3
    assert row['unique_uv_streams']==2 and row['uv_errors']==0
    assert row['physical_split_files']==2
    bank=DrawUVBank.restore(out/'body_001',root)
    name=next(iter(bank.draws)); ids=np.array([2,0])
    np.testing.assert_array_equal(bank.coords(name,ids,resource='resourceuv1'),np.zeros((2,2)))
    np.testing.assert_array_equal(bank.coords(name,ids,resource='resourceuv2'),np.ones((2,2)))
    with pytest.raises(ValueError,match='runtime selection unknown'): bank.coords(name,ids)
    with pytest.raises(ValueError,match='outside draw'): bank.coords(name,np.array([3]))
    with pytest.raises(ValueError,match='No explicit UV'): bank.coords(name,ids,resource='unavailable')
    assert analyze(ini)['draws'][0]['validation']=='valid'
    assert contents(root)==original


def test_static_draws_use_distinct_uv_on_same_block_and_range(tmp_path):
    root=tmp_path/'mod';root.mkdir()
    commands=bind('A')+'vb2 = ResourceUV1\n; Draw First\ndrawindexed = 3,0,0\nvb2 = ResourceUV2\n; Draw Second\ndrawindexed = 3,0,0\n'
    tail=''.join(f'[ResourceUV{i}]\ntype = Buffer\nformat = R32G32_FLOAT\nstride = 8\nfilename = uv{i}.bin\n' for i in (1,2))
    ini=fixture(root,commands,prefixes=('A',),tail=tail)
    np.zeros((3,2),dtype='<f4').tofile(root/'uv1.bin')
    np.ones((3,2),dtype='<f4').tofile(root/'uv2.bin')
    assert load(ini).texcoords is None
    out=tmp_path/'out';row=exp.run(root,out)[0]
    assert row['original_valid']==2 and row['runtime_uv_verified']==0
    assert row['vertices_before']==row['vertices_after']==3
    assert row['physical_blocks_before']==row['physical_blocks_after']==1
    assert row['canonical_indices']==3 and row['canonical_draws']==2
    bank=DrawUVBank.restore(out/'body_001',root)
    first,second=bank.draws
    assert bank.draws[first]['index_range']==bank.draws[second]['index_range']
    np.testing.assert_array_equal(bank.coords(first,np.array([0,2])),np.zeros((2,2)))
    np.testing.assert_array_equal(bank.coords(second,np.array([0,2])),np.ones((2,2)))


@pytest.mark.parametrize('bad,other_stream',[(True,False),(False,True)])
def test_invalid_or_non_uv_runtime_binding_stays_pending(tmp_path,bad,other_stream):
    root=tmp_path/'mod';root.mkdir();ini=uv_fixture(root,bad,other_stream)
    out=tmp_path/'out';row=exp.run(root,out)[0]
    assert row['status']=='no_valid_geometry' and row['pending_non_uv_or_other']==1
    evidence=json.loads((out/'body_001'/'evidence.json').read_text())
    assert len(evidence['pending'])==1
    assert evidence['pending'][0]['draw']['validation']=='ambiguous_binding'
    assert analyze(ini)['draws'][0]['validation']=='ambiguous_binding'


def test_uv_bank_rejects_corrupt_roundtrip(tmp_path):
    root=tmp_path/'mod';root.mkdir();uv_fixture(root)
    out=tmp_path/'out';exp.run(root,out)
    folder=out/'body_001';bank=DrawUVBank.restore(folder,root)
    arrays={k:v.copy() for k,v in bank.arrays.items()}
    next(iter(arrays.values()))[0,0]=0.7
    np.savez_compressed(folder/'uv0_streams.npz',**arrays)
    with pytest.raises(ValueError,match='failed verification'): DrawUVBank.restore(folder,root)


def test_no_uv_source_is_not_all_zero_uv(tmp_path):
    root=tmp_path/'mod';root.mkdir();fixture(root,bind('A')+'drawindexed = 3,0,0\n',prefixes=('A',))
    out=tmp_path/'out';row=exp.run(root,out)[0]
    assert row['draw_uv_records']==1 and row['unique_uv_streams']==0
    bank=DrawUVBank.restore(out/'body_001',root)
    with pytest.raises(ValueError,match='No explicit UV'): bank.coords(next(iter(bank.draws)),np.array([0]))


def test_same_uv_stream_is_stored_once(tmp_path):
    root=tmp_path/'mod';root.mkdir();ini=uv_fixture(root)
    # Two resource names alias one physical stream. No additional storage or
    # artificial anatomy is needed even if runtime selects a resource alias.
    ini.write_text(ini.read_text().replace('filename = uv2.bin','filename = uv1.bin'))
    out=tmp_path/'out';row=exp.run(root,out)[0]
    assert row['runtime_uv_verified']==1 and row['unique_uv_streams']==1
    bank=DrawUVBank.restore(out/'body_001',root)
    np.testing.assert_array_equal(bank.coords(next(iter(bank.draws)),np.array([0,1,2])),np.zeros((3,2)))

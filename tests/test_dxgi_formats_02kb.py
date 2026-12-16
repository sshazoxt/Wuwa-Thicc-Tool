"""02K-B: DXGI spelling aliases at the input boundary, not new layouts."""
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
from test_body_discovery_02c import mesh, block
from wwmi_draw_resources import analyze
from wwmi_geometry import load
from wwmi_body_discovery import discover_bodies
from wwmi_multibuffer import has_resource_candidates, resource_report


def authored(root, bits=32, uv_bits=32):
    mesh(root, 'Meshes')
    folder = root / 'Meshes'
    np.arange(3, dtype=f'<u{bits//8}').tofile(folder / 'Index.buf')
    np.array([[0, 0], [.5, .25], [1, 1]], dtype=f'<f{uv_bits//8}').tofile(folder / 'TexCoord.buf')
    text = block('Main', 'Meshes').replace('DXGI_FORMAT_R32_UINT', f'DXGI_FORMAT_R{bits}_UINT')
    text = text.replace('ib = ResourceMainIndex', 'ib = ResourceMainIndex\nvb2 = ResourceUV')
    text += f'[ResourceUV]\nfilename = Meshes/TexCoord.buf\nformat = DXGI_FORMAT_R{uv_bits}G{uv_bits}_FLOAT\nstride = {uv_bits//4}\n'
    ini = root / 'mod.ini'; ini.write_text(text)
    return ini, text


@pytest.mark.parametrize('bits', [16, 32])
@pytest.mark.parametrize('uv_bits', [16, 32])
def test_aliases_preserve_numeric_geometry(tmp_path, bits, uv_bits):
    ini, text = authored(tmp_path, bits, uv_bits)
    old = load(ini)
    short = text.replace('DXGI_FORMAT_', '').replace(f'R{bits}_UINT', f'r{bits}_uint')
    ini.write_text(short)
    for validate in (False, True):
        report = analyze(ini, validate=validate)
        assert report['draws'][0]['validation'] == ('valid' if validate else 'size_validated')
        assert report['resources']['resourcemainindex']['format'] == f'r{bits}_uint'
        current = load(ini, report=report)
        for field in ('positions','vectors','indices','texcoords','local_ids','bone_ids','bone_weights'):
            assert getattr(current, field).tobytes() == getattr(old, field).tobytes(), field
        assert current.origins == old.origins and current.draws == old.draws
    inventory, reports = discover_bodies(tmp_path)
    assert inventory['inventory_complete'], inventory['issues']
    assert len(reports) == 1
    assert ini.read_text() == short


def test_mixed_aliases_same_file_not_ambiguous(tmp_path):
    ini, text = authored(tmp_path)
    text += '[ResourceIndexAlias]\nfilename = Meshes/Index.buf\nformat = R32_UINT\n'
    text += '[ResourceUVAlias]\nfilename = Meshes/TexCoord.buf\nformat = r32g32_float\nstride = 8\n'
    ini.write_text(text)
    geometry = load(ini)
    assert geometry.indices.tolist() == [0,1,2]
    assert geometry.texcoords[1].tolist() == [.5,.25]
    ini.write_text(text.replace('format = R32_UINT\n', 'format = R16_UINT\n'))
    with pytest.raises(ValueError, match='Ambiguous index format'):
        load(ini)


def test_unformatted_uv_inherits_short_declared_layout(tmp_path):
    ini, text = authored(tmp_path, uv_bits=16)
    folder = tmp_path/'Meshes'
    (folder/'OtherUV.buf').write_bytes((folder/'TexCoord.buf').read_bytes())
    text = text.replace('vb2 = ResourceUV', 'vb2 = ResourceOtherUV').replace('DXGI_FORMAT_R16G16_FLOAT','R16G16_FLOAT')
    text += '[ResourceOtherUV]\nfilename = Meshes/OtherUV.buf\nstride = 4\n'
    ini.write_text(text)
    assert load(ini).texcoords[1].tolist() == [.5,.25]


@pytest.mark.parametrize('fmt', ['R32_FLOAT','R8_UINT','UNKNOWN','DXGI_FORMAT_DXGI_FORMAT_R32_UINT',''])
def test_unsupported_index_layout_still_rejected(tmp_path, fmt):
    ini, text = authored(tmp_path)
    ini.write_text(text.replace('DXGI_FORMAT_R32_UINT',fmt))
    assert analyze(ini)['draws'][0]['validation'] == 'unsupported_layout'
    with pytest.raises(ValueError, match='Unresolved or invalid'):
        load(ini)


def test_short_format_still_checks_index_range_and_vertices(tmp_path):
    ini, text = authored(tmp_path, bits=16)
    text = text.replace('DXGI_FORMAT_R16_UINT','R16_UINT')
    ini.write_text(text.replace('drawindexed = 3, 0, 0','drawindexed = 3, 1, 0'))
    assert analyze(ini)['draws'][0]['validation'] == 'invalid_range'
    ini.write_text(text)
    np.array([0,1,99],dtype='<u2').tofile(tmp_path/'Meshes'/'Index.buf')
    assert analyze(ini)['draws'][0]['validation'] == 'invalid_vertex_reference'
    with pytest.raises(ValueError, match='Invalid DrawIndexed range'):
        load(ini, report=resource_report(ini))


@pytest.mark.parametrize('fmt', ['R16_UINT','r32_uint','DXGI_FORMAT_R32_UINT'])
def test_preliminary_nonstandard_index_candidate(tmp_path, fmt):
    # No nonstandard Position or Include to mask the index-only predicate.
    ini = tmp_path/'mod.ini'
    ini.write_text(f'[ResourceIndex]\nfilename = Meshes/Alternate.buf\nformat = {fmt} ; comment\n')
    assert has_resource_candidates(tmp_path)

"""02K-C: declared file-backed resources, portable UIDs, unchanged legacy keys."""
from pathlib import Path
import shutil
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
import cache_storage as storage
from wwmi_body_discovery import discover_bodies, source_buffer_declarations
from wwmi_draw_resources import report_buffer_paths
from wwmi_multibuffer import analysis_inputs, geometry_signature, has_resource_candidates, legacy_geometry_signature
from wwmi_geometry import load
from test_body_discovery_02c import mesh, block


def test_conventional_manifest_unchanged(tmp_path):
    folder = mesh(tmp_path, 'Meshes')
    (tmp_path/'mod.ini').write_text(block('Main','Meshes'))
    # Legacy orphan .buf files were part of the UID and must stay so.
    (folder/'Extra.buf').write_bytes(b'legacy')
    manifest = {'schema':storage.IDENTITY_SCHEMA, 'buffers': {
        p.name.casefold(): storage._identity_record(p) for p in folder.glob('*.buf')}}
    assert storage.mod_identity(tmp_path)['manifest'] == manifest
    assert storage.source_scope_key(tmp_path) == storage._digest(manifest)


def test_any_extension_is_geometry_and_uid_dependency(tmp_path):
    root = tmp_path/'mod'; root.mkdir(); folder = mesh(root,'Meshes')
    text = block('Main','Meshes')
    for old, new in [('Position.buf','Positions'),('Vector.buf','vectors.xyz'),
                     ('Index.buf','indices.ib'),('Blend.buf','weights.binary')]:
        (folder/old).rename(folder/new)
        text = text.replace(old,new)
    ini = root/'mod.ini'; ini.write_text(text)
    assert has_resource_candidates(root)
    inventory, reports = discover_bodies(root)
    assert inventory['inventory_complete'], inventory['issues']
    report = reports['body_001']
    expected = set(folder.iterdir())
    assert report_buffer_paths(report) == expected
    assert analysis_inputs(ini)[1] == expected
    assert load(ini,report=report).indices.tolist() == [0,1,2]
    before = storage.source_content_identity(root)
    assert set(before['manifest']['buffers']) == {'meshes/'+p.name.casefold() for p in expected}
    sig = geometry_signature(analysis_inputs(ini))
    moved = tmp_path/'renamed'; root.rename(moved)
    assert storage.source_content_identity(moved) == before
    assert geometry_signature(analysis_inputs(moved/'mod.ini')) == sig
    research = legacy_geometry_signature(analysis_inputs(moved/'mod.ini'), experiment=True)
    historical = legacy_geometry_signature(analysis_inputs(moved/'mod.ini'))
    np.array([0,2,1],dtype='<u4').tofile(moved/'Meshes'/'indices.ib')
    assert legacy_geometry_signature(analysis_inputs(moved/'mod.ini'), experiment=True) != research
    assert legacy_geometry_signature(analysis_inputs(moved/'mod.ini')) == historical
    assert storage.source_scope_key(moved) != before['uid']
    assert geometry_signature(analysis_inputs(moved/'mod.ini')) != sig


def test_direct_manifest_includes_declared_extra_buffer(tmp_path):
    folder = mesh(tmp_path,'Meshes')
    ini = tmp_path/'mod.ini'; ini.write_text(block('Main','Meshes'))
    before = storage.mod_identity(tmp_path)['uid']
    extra = folder/'table.opaque'; extra.write_bytes(b'1234')
    with ini.open('a') as f:
        f.write('[ResourceExtra]\ntype = StructuredBuffer\nfilename = Meshes/table.opaque\nstride = 4\n')
    after = storage.mod_identity(tmp_path)
    assert after['uid'] != before
    assert 'table.opaque' in after['manifest']['buffers']
    assert storage.source_scope_key(tmp_path) == after['uid']
    extra.write_bytes(b'5678')
    assert storage.mod_identity(tmp_path)['uid'] != after['uid']


def test_textures_and_unreferenced_other_extensions_do_not_affect_uid(tmp_path):
    folder = mesh(tmp_path,'Meshes')
    ini = tmp_path/'mod.ini'; ini.write_text(block('Main','Meshes'))
    before = storage.source_scope_key(tmp_path)
    for name in ('image.dds','explicit_texture.buf','unreferenced.ib','shader.hlsl'):
        (folder/name).write_bytes(b'example')
    with ini.open('a') as f:
        f.write('[ResourceTexture]\nfilename = Meshes/image.dds\n'
                '[ResourceTexture2]\ntype = Texture2D\nfilename = Meshes/explicit_texture.buf\n'
                'format = R32_UINT\n[ResourceShader]\nfilename = Meshes/shader.hlsl\n')
    assert storage.source_scope_key(tmp_path) == before
    assert analysis_inputs(ini)[1] == {folder/x for x in ('Position.buf','Vector.buf','Index.buf','Blend.buf')}
    for name in ('image.dds','explicit_texture.buf','unreferenced.ib','shader.hlsl'):
        (folder/name).write_bytes(b'changed')
    assert storage.source_scope_key(tmp_path) == before


def test_explicit_disabled_includes_and_multiple_directives(tmp_path):
    folder = mesh(tmp_path,'Meshes')
    ini = tmp_path/'mod.ini'; ini.write_text(block('Main','Meshes')+'[Include]\ninclude = DISABLED_A.ini\ninclude = DISABLED_B.ini\n')
    for name in ('A','B','C'):
        (folder/name).write_bytes(name.encode())
        (tmp_path/f'DISABLED_{name}.ini').write_text(f'[Resource{name}]\ntype = Buffer\nfilename = Meshes/{name}\n')
    positive,_ = source_buffer_declarations(tmp_path)
    assert {folder/'A',folder/'B'} <= positive
    assert folder/'C' not in positive
    records = storage.source_content_identity(tmp_path)['manifest']['buffers']
    assert 'a' in records and 'b' in records and 'c' not in records


def test_alternate_mutable_backup_keeps_original_uid(tmp_path):
    folder = mesh(tmp_path,'Meshes')
    old=folder/'Position.buf'; alt=folder/'position.binary'; old.rename(alt)
    (tmp_path/'mod.ini').write_text(block('Main','Meshes').replace('Position.buf','position.binary'))
    before=storage.source_content_identity(tmp_path)
    shutil.copy2(alt, Path(str(alt)+'.orig'))
    data=np.fromfile(alt,dtype='<f4'); data[0]+=2; data.tofile(alt)
    assert storage.source_content_identity(tmp_path) == before


def test_index_only_candidate_has_no_suffix_requirement(tmp_path):
    (tmp_path/'mod.ini').write_text('[ResourceIndex]\ntype = Buffer\nfilename = arbitrary\nformat = R32_UINT\n')
    assert has_resource_candidates(tmp_path)


def test_arbitrary_names_use_canonical_preparation(tmp_path, monkeypatch):
    from wwmi_body_analysis import catalog, prepare_body
    root = tmp_path/'mod'; root.mkdir(); folder = mesh(root,'Meshes')
    text = block('Main','Meshes')
    for old, new in [('Position.buf','positions.raw'),('Vector.buf','vectors'),('Index.buf','index.ib')]:
        (folder/old).rename(folder/new)
        text = text.replace(old,new)
    (root/'mod.ini').write_text(text)
    monkeypatch.setattr(storage,'CACHE_ROOT',tmp_path/'cache')
    data = catalog(root)
    assert not data['direct']
    model, body = prepare_body(data,data['inventory']['bodies'][0]['body_key'])
    assert Path(model) != root
    assert (Path(model)/'Meshes'/'Position.buf').is_file()
    assert body['vertices'] == 3
    assert storage.mod_cache_dir(model).is_dir()

"""An enabled INI may explicitly reference a disabled INI dependency."""
from test_body_discovery_02c import block, mesh
from wwmi_body_discovery import discover_bodies, files, sections


def test_direct_include_discovery_and_provenance(tmp_path):
    mesh(tmp_path, 'Meshes')
    runtime = tmp_path / 'parts' / 'DiSaBlEd_runtime.INI'
    runtime.parent.mkdir()
    runtime.write_text(block('Main', '../Meshes'))
    entry = tmp_path / 'mod.ini'
    entry.write_text('[Include]\nInClUdE = "parts\\DiSaBlEd_runtime.INI"\n')
    assert files(tmp_path) == [entry]
    result, reports = discover_bodies(tmp_path)
    assert result['inventory_complete'], result['issues']
    assert len(result['bodies']) == 1
    body = result['bodies'][0]
    assert body['ini'] == 'mod.ini'
    assert body['source_files'] == ['mod.ini', 'parts/DiSaBlEd_runtime.INI']
    assert body['draws'][0]['source_file'] == 'parts/DiSaBlEd_runtime.INI'
    assert body['draws'][0]['validation'] == 'valid'
    assert str(runtime) in reports[body['id']]['included_files']


def test_recursive_include_does_not_enable_disabled_files(tmp_path):
    mesh(tmp_path, 'Meshes')
    folder = tmp_path / 'parts'; folder.mkdir()
    (folder / 'body.ini').write_text(block('Main', '../Meshes'))
    (folder / 'DISABLED_extra.ini').write_text(block('Extra', '../Meshes', 4))
    entry = tmp_path / 'mod.ini'
    entry.write_text('[Include]\ninclude_recursive = parts\n')
    result, _ = discover_bodies(tmp_path)
    assert result['inventory_complete'], result['issues']
    assert len(result['bodies']) == 1
    assert result['bodies'][0]['hooks'] == ['textureoverridecomponent3']


def test_disabled_parent_cannot_explicitly_enable_disabled_child(tmp_path):
    entry = tmp_path / 'mod.ini'
    entry.write_text('[Include]\ninclude = DISABLED_first.ini\n')
    (tmp_path / 'DISABLED_first.ini').write_text('[Include]\ninclude = DISABLED_second.ini\n[Constants]\nglobal $first = 1\n')
    (tmp_path / 'DISABLED_second.ini').write_text('[ResourceSecond]\nfilename = second.buf\n')
    seen = set()
    result = sections(entry, seen, root=tmp_path)
    assert 'constants' in result
    assert 'resourcesecond' not in result
    assert seen == {entry, tmp_path / 'DISABLED_first.ini'}


def test_disabled_directory_remains_excluded_and_comment_is_inert(tmp_path):
    folder = tmp_path / 'DISABLED_folder'; folder.mkdir()
    (folder / 'DISABLED_runtime.ini').write_text('[ResourceInside]\nfilename = inside.buf\n')
    (tmp_path / 'DISABLED_commented.ini').write_text('[ResourceCommented]\nfilename = commented.buf\n')
    entry = tmp_path / 'mod.ini'
    entry.write_text('[Include]\ninclude = DISABLED_folder/DISABLED_runtime.ini\n; include = DISABLED_commented.ini\n')
    seen = set()
    assert sections(entry, seen, root=tmp_path) == {}
    assert seen == {entry}
    assert files(tmp_path) == [entry]

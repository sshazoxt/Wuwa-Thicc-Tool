"""115A1: regression for native path aliases and Windows-style manifest keys.

On Windows the backslash cases exercise native pathlib. On POSIX only the
native-path translation at the LocalSource.path boundary is emulated; the real
manifest, reader, hash checks, canonical exporter and round-trip run unchanged.
"""
import json
import os
import subprocess
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from test_manual_input_115a import PROJECT, direct_remap_fixture, snapshot
from _progressive_wardrobe import Session
from _ini_enrichment import LocalSource
import _manual_input_115a as manual


def nested_fixture(tmp_path):
    root = direct_remap_fixture(tmp_path)
    variant = root / 'Variant'
    variant.mkdir()
    for name in ('Meshes', 'mod.ini'):
        (root / name).rename(variant / name)
    return root


def emulate_windows_separators(src, monkeypatch):
    if os.name != 'nt':
        original = src.path
        def native_path(path, kind='file'):
            return original(Path(str(path).replace('\\', '/')), kind)
        monkeypatch.setattr(src, 'path', native_path)


@pytest.mark.parametrize('alias', [
    'Variant/Meshes/../Meshes/BlendRemapVertexVG.buf',
    r'Variant\Meshes\BlendRemapVertexVG.buf',
    r'Variant\Meshes/BlendRemapVertexVG.buf',
])
def test_manifest_key_and_array_cache(tmp_path, monkeypatch, alias):
    root = nested_fixture(tmp_path)
    src = LocalSource(Session(root, tmp_path / 'out'))
    canonical = 'Variant/Meshes/BlendRemapVertexVG.buf'
    emulate_windows_separators(src, monkeypatch)
    expected = np.fromfile(root / canonical, '<u2')
    first = src.array(alias, '<u2')
    assert np.array_equal(first, expected)
    assert src.array(canonical, '<u2') is first
    assert src.loads == 1 and src.hits == 1
    assert list(src.cache) == [(canonical, '<u2')]
    assert src.verify()['passed']


def test_alias_never_bypasses_validation(tmp_path, monkeypatch):
    root = nested_fixture(tmp_path)
    outside = tmp_path / 'outside.buf'
    outside.write_bytes(b'\x01\x00')
    src = LocalSource(Session(root, tmp_path / 'out'))
    emulate_windows_separators(src, monkeypatch)
    canonical = 'Variant/Meshes/BlendRemapVertexVG.buf'
    src.array(canonical, '<u2')
    for alias in (r'..\outside.buf', r'Variant\Meshes\missing.buf', str(outside)):
        with pytest.raises((ValueError, OSError)):
            src.array(alias, '<u2')
    # Validate even on a warm cache lookup (the original file stamp changed).
    p = root / canonical
    p.write_bytes(p.read_bytes() + b'\x00\x00')
    with pytest.raises((ValueError, OSError)):
        src.array(canonical.replace('/', '\\'), '<u2')
    assert not src.verify()['passed']


def test_nested_remap_windows_roundtrip(tmp_path, monkeypatch):
    root = nested_fixture(tmp_path)
    before = snapshot(root)
    original = manual.verify_direct_remap_roundtrip
    checked = []
    def legacy_spelling(src, model, mapping, rows, ranges, evidence):
        legacy = deepcopy(evidence)
        for e in legacy:
            if e.get('offline_bone_route') == 'authored_direct_vertex_remap':
                d = e['remap']['direct_remap']
                assert d['path'] == 'Variant/Meshes/BlendRemapVertexVG.buf'
                d['path'] = d['path'].replace('/', '\\')
                d['companion'] = d['companion'].replace('/', '\\')
        with monkeypatch.context() as mp:
            emulate_windows_separators(src, mp)
            result = original(src, model, mapping, rows, ranges, legacy)
        checked.append(result)
        return result
    monkeypatch.setattr(manual, 'verify_direct_remap_roundtrip', legacy_spelling)
    result = manual.run(root, tmp_path / 'out')
    body = result['bodies_results'][0]
    assert checked == [1] and body['direct_remap_roundtrip_draws'] == 1
    assert body['preparation_status'] == 'pass' and body['detector_input'] == 'verified_canonical'
    assert result['source_verification']['passed'] and snapshot(root) == before
    assert not result['production_published'] and not result['runtime_certified']


def test_115a1_director_entrypoint(tmp_path):
    from experiment_runner import invocation, experiment_details
    root = nested_fixture(tmp_path)
    script = PROJECT / 'experiments/115A1_windows_path_normalization.py'
    info = experiment_details(script)
    assert info['source_only'] and info['batch'] and not info['writes'] and info['parameter_source'] == 'protocol'
    cmd, env = invocation(script, PROJECT / 'experiments', PROJECT / 'thicc_tool', str(root), '')
    env['THICC_EXPERIMENT_OUTPUT'] = str(tmp_path / 'out')
    env['THICC_EXPERIMENT_SOURCE_MOD'] = str(root)
    p = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=90)
    assert p.returncode == 0, p.stdout + p.stderr
    assert '[Experiment 115A1 - Windows Path Normalization & Round-trip Validation] completed.' in p.stdout
    out = tmp_path / 'out/115A1_windows_path_normalization'
    r = json.loads((out / '115A1_summary.json').read_text())
    d = json.loads((out / '115A1_dependencies.json').read_text())['draws'][0]
    assert r['direct_remap_roundtrip_draws'] == 1 and r['preparation_status_counts'] == {'pass': 1}
    assert r['source_verification']['passed'] and d['remap']['direct_remap']['path'] == 'Variant/Meshes/BlendRemapVertexVG.buf'
    assert not r['production_published'] and not r['runtime_certified']


@pytest.mark.parametrize('corruption', ['positive_id', 'weight'])
def test_roundtrip_still_rejects_mismatch(tmp_path, monkeypatch, corruption):
    root = nested_fixture(tmp_path)
    before = snapshot(root)
    original = manual.verify_direct_remap_roundtrip
    def corrupt_replica(src, model, mapping, rows, ranges, evidence):
        # Change only the disposable canonical replica, never the original mod.
        mesh = model / 'Meshes'
        n = (mesh / 'Position.buf').stat().st_size // 12
        blend = np.fromfile(mesh / 'Blend.buf', 'u1').reshape(n, -1)
        k = blend.shape[1] // 2
        addr = mapping['draw_addresses'][rows[0]['name']]
        ids = manual.draw_vertices(src, ranges[rows[0]['inspection_range_id']])
        v = int(ids[0]) + addr['canonical_vertex_offset']
        j = int(np.flatnonzero(blend[v, k:])[0])
        if corruption == 'positive_id':
            file = mesh / 'BlendRemapVertexVG.buf'
            remap = np.fromfile(file, '<u2').reshape(n, k)
            remap[v, j] ^= 1
            remap.tofile(file)
        else:
            blend[v, k+j] ^= 1
            blend.tofile(mesh / 'Blend.buf')
        return original(src, model, mapping, rows, ranges, evidence)
    monkeypatch.setattr(manual, 'verify_direct_remap_roundtrip', corrupt_replica)
    r = manual.run(root, tmp_path / 'out')
    b = r['bodies_results'][0]
    assert b['status'] == b['preparation_status'] == 'blocked'
    assert 'do not round-trip' in b['reason'] and not b['accepted_readback']
    assert r['source_verification']['passed'] and snapshot(root) == before
    assert not r['production_published']

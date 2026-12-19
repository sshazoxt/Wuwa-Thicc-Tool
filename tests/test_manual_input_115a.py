"""115A: independent resource checks, real canonical preparation, no GUI draft."""
import json
import os
import subprocess
from pathlib import Path
import numpy as np
import pytest
from test_manual_anatomy_115 import PROJECT, model, snapshot, complete_fixture
from test_independent_geometry_114a import source, BLEND_BRANCH, DRAW
from test_ini_enrichment_114 import setup, block, bind
from _manual_input_115a import run
from wwmi_body_discovery import discover_bodies
import cache_storage as storage


def role_map(root):
    inventory,_=discover_bodies(root,validate=False)
    return {b['body_key']:{'skin':[d['name'] for d in b['draws']], 'move':[], 'freeze':[], 'anatomy':[d['name'] for d in b['draws']]} for b in inventory['bodies']}


def conditional_complete(tmp_path):
    root=model(tmp_path); ini=root/'mod.ini'; m=root/'Meshes'; (m/'AlternativeBlend.buf').write_bytes((m/'Blend.buf').read_bytes())
    text=ini.read_text().replace('[TextureOverrideComponent3]', '[ResourceAlternativeBlend]\nfilename = Meshes/AlternativeBlend.buf\nstride = 16\nformat = DXGI_FORMAT_R8_UINT\n[TextureOverrideComponent3]')
    text=text.replace('; Draw Body','if ResourceMergedSkeleton !== null\nvb4 = ResourceMainBlend\nelse\nvb4 = ResourceAlternativeBlend\nendif\n; Draw Body')
    ini.write_text(text);return root


def test_real_independent_preparation_and_manual_context(tmp_path,monkeypatch):
    root=conditional_complete(tmp_path);before=snapshot(root);roles=role_map(root)
    production=tmp_path/'production';production.mkdir();(production/'sentinel').write_text('unchanged');monkeypatch.setattr(storage,'CACHE_ROOT',production)
    r=run(root,tmp_path/'out',roles);b=r['bodies_results'][0]
    assert b['original_preparation_errors'],b
    assert b['preparation_status']=='pass' and b['preparation_route']=='independent_offline_projection',b
    assert b['status']=='pass' and b['accepted_readback'],b
    assert b['projected_draws']==1 and b['manual_classifier_calls']==b['manual_arf_calls']==0
    assert b['selection_origin']=='explicit_test_roles_not_113A' and b['forced_failure_control']
    assert b['comparison']['metadata_equal'] and not b['comparison']['different_arrays']
    d=json.loads((tmp_path/'out/115A_dependencies.json').read_text())['draws'][0]
    assert d['original_validation']=='ambiguous_binding' and d['blend']['all_declared_alternatives_invariant']
    assert snapshot(root)==before and snapshot(production)=={'sentinel':b'unchanged'}
    assert r['source_verification']['passed'] and not r['production_published']


def test_no_roles_needed_to_prepare_or_control(tmp_path):
    root=conditional_complete(tmp_path);r=run(root,tmp_path/'out');b=r['bodies_results'][0]
    assert b['preparation_status']=='pass' and b['accepted_readback'],b
    assert b['selection_origin']=='automatic_control_replayed_not_user_manual'


def test_different_local_blend_not_collapsed(tmp_path):
    root=conditional_complete(tmp_path);p=root/'Meshes/AlternativeBlend.buf';a=np.fromfile(p,'u1').reshape(-1,16);a[:,0]=3;a.tofile(p)
    r=run(root,tmp_path/'out');b=r['bodies_results'][0];assert b['preparation_status']=='blocked'
    ev=json.loads((tmp_path/'out/115A_dependencies.json').read_text())['draws'][0]
    assert ev['blend']['valid_local_candidates']==2 and not ev['blend']['all_declared_alternatives_invariant']
    assert not b['accepted_readback'] and 'blend_missing_invalid_or_noninvariant' in ev['blockers']


def test_runtime_only_blend_reports_local_candidate(tmp_path):
    root=conditional_complete(tmp_path);p=root/'mod.ini';p.write_text(p.read_text().replace('filename = Meshes/AlternativeBlend.buf\n',''))
    r=run(root,tmp_path/'out');e=json.loads((tmp_path/'out/115A_dependencies.json').read_text())['draws'][0]
    assert e['blend']['valid_local_candidates']==1 and any(x['status']=='missing_or_runtime_resource' for x in e['blend']['candidates'])
    assert r['preparation_status_counts']=={'blocked':1} and r['isolated_accepted_readbacks']==0


@pytest.mark.parametrize('kind',['bad_weights','missing_vector','invalid_remap','global_namespace'])
def test_dependency_failure_is_reported(tmp_path,kind):
    root=conditional_complete(tmp_path);m=root/'Meshes';ini=root/'mod.ini'
    if kind=='bad_weights':(m/'Blend.buf').write_bytes(bytes((m/'Blend.buf').stat().st_size))
    if kind=='missing_vector':(m/'Vector.buf').unlink()
    if kind=='invalid_remap':
        (m/'BlendRemapVertexVG.buf').write_bytes(b'\0\0');ini.write_text(ini.read_text()+'\n[ResourceBlendRemapVertexVGBuffer]\nfilename=Meshes/BlendRemapVertexVG.buf\nformat=R16_UINT\n')
    if kind=='global_namespace':ini.write_text(ini.read_text().replace('[TextureOverrideComponent3]','[ResourceUnknownSkeleton]\ntype=Buffer\n[TextureOverrideComponent3]').replace('; Draw Body','vs-cb3 = ResourceUnknownSkeleton\n; Draw Body'))
    r=run(root,tmp_path/'out');assert r['isolated_accepted_readbacks']==0 and r['preparation_status_counts']=={'blocked':1},r
    assert r['source_verification']['passed']


def test_accessory_geometry_prepared_anatomy_separate(tmp_path):
    root=setup(tmp_path,'drawindexed=3,0,0\n');r=run(root,tmp_path/'out');b=r['bodies_results'][0]
    assert b['preparation_status']=='pass' and b['status']=='blocked' and not b['accepted_readback'],b


def test_invalid_roles_do_not_block_dependency_diagnostics(tmp_path):
    root=conditional_complete(tmp_path);cfg=role_map(root);next(iter(cfg.values()))['skin']=[]
    r=run(root,tmp_path/'out',cfg);b=r['bodies_results'][0]
    assert b['preparation_status']=='pass' and b['status']=='blocked' and 'selection_blocker' in b


def test_director_no_draft(tmp_path):
    from experiment_runner import invocation,experiment_details
    root=conditional_complete(tmp_path);script=PROJECT/'experiments/115A_independent_manual_input.py';info=experiment_details(script)
    assert info['source_only'] and info['batch'] and not info['writes'] and info['parameter_source']=='protocol'
    cmd,env=invocation(script,PROJECT/'experiments',PROJECT/'thicc_tool',str(root),'')
    env['THICC_EXPERIMENT_OUTPUT']=str(tmp_path/'out');env['THICC_EXPERIMENT_SOURCE_MOD']=str(root)
    p=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=60)
    assert p.returncode==0,p.stdout+p.stderr
    r=json.loads((tmp_path/'out/115A_independent_manual_input/115A_summary.json').read_text())
    assert r['isolated_accepted_readbacks']==1 and '115A - Independent Manual Input Preparation] completed.' in p.stdout


def direct_remap_fixture(tmp_path, *, runtime_only=True):
    root=conditional_complete(tmp_path);m=root/'Meshes';ini=root/'mod.ini';text=ini.read_text()
    if runtime_only:text=text.replace('filename = Meshes/AlternativeBlend.buf\n','')
    text=text+ '\n[ResourceExplicitVertexRemap]\ntype=Buffer\nformat=DXGI_FORMAT_R16_UINT\nfilename=Meshes/BlendRemapVertexVG.buf\n'
    # Explicit fixture source IDs. Deliberately not a complete global skeleton.
    n=(m/'Position.buf').stat().st_size//12;g=np.zeros((n,8),dtype='<u2');g[:,0]=np.arange(n)%5+11;g.tofile(m/'BlendRemapVertexVG.buf')
    ini.write_text(text);return root


def test_authored_direct_remap_ignores_runtime_generated_blend_for_offline_input(tmp_path):
    root=direct_remap_fixture(tmp_path);before=snapshot(root)
    r=run(root,tmp_path/'out');b=r['bodies_results'][0]
    e=json.loads((tmp_path/'out/115A_dependencies.json').read_text())['draws'][0]
    assert e['blend']['valid_local_candidates']==1 and not e['blend']['all_declared_alternatives_invariant']
    assert e['offline_bone_route']=='authored_direct_vertex_remap' and e['original_validation']=='ambiguous_binding'
    assert b['preparation_route']=='independent_offline_projection' and b['preparation_status']=='pass',b
    assert b['detector_input']=='verified_canonical' and b['direct_remap_roundtrip_draws']==1
    assert not r['runtime_certified'] and not r['production_published'] and snapshot(root)==before


def test_direct_remap_requires_companion_binding(tmp_path):
    root=direct_remap_fixture(tmp_path,runtime_only=False);ini=root/'mod.ini';text=ini.read_text();text=text.replace('vb4 = ResourceMainBlend','vb4 = ResourceAlternativeBlend');ini.write_text(text)
    r=run(root,tmp_path/'out');e=json.loads((tmp_path/'out/115A_dependencies.json').read_text())['draws'][0]
    assert 'direct_remap_companion_not_bound' in e['blockers'] and r['preparation_status_counts']=={'blocked':1}


def test_direct_remap_corrupt_count_blocks(tmp_path):
    root=direct_remap_fixture(tmp_path);p=root/'Meshes/BlendRemapVertexVG.buf';p.write_bytes(p.read_bytes()[:-2]);r=run(root,tmp_path/'out')
    e=json.loads((tmp_path/'out/115A_dependencies.json').read_text())['draws'][0]
    assert 'direct_remap_invalid' in e['blockers'] and r['isolated_accepted_readbacks']==0


def test_shared_multibody_no_manual_draft(tmp_path):
    root=tmp_path/'mod';root.mkdir();n=complete_fixture(root)
    for folder in ('Normal','Transform'):
        (root/folder).mkdir();(root/folder/'mod.ini').write_text(block('Main','../Meshes').replace('drawindexed = 3, 0, 0',f'drawindexed = {n}, 0, 0'))
    r=run(root,tmp_path/'out',role_map(root));assert r['preparation_status_counts']=={'pass':2} and r['isolated_accepted_readbacks']==2,r['bodies_results']
    assert r['inspection_summary']['shared_authored_physical_ranges']==1


def test_saved_roles_no_113a(tmp_path):
    root=conditional_complete(tmp_path);cfg=next(iter(role_map(root).values()));(root/'thicc.json').write_text(json.dumps(cfg));before=snapshot(root)
    r=run(root,tmp_path/'out');b=r['bodies_results'][0]
    assert b['selection_origin']=='saved_explicit_wardrobe' and b['accepted_readback'],b
    assert snapshot(root)==before


def test_frozen_missing_dependencies_not_silently_dropped(tmp_path):
    root=conditional_complete(tmp_path);ini=root/'mod.ini';ini.write_text(ini.read_text()+'\n[TextureOverrideComponent4]\nhash=abc12345\nvb0=ResourceMainPosition\nvb1=ResourceMainVector\nib=ResourceMainIndex\n; Draw Frozen\ndrawindexed=3,0,0\n')
    roles=role_map(root);cfg=next(iter(roles.values()));f=next(n for n in cfg['skin'] if 'Component 4.' in n);cfg['skin'].remove(f);cfg['anatomy'].remove(f);cfg['freeze']=[f]
    r=run(root,tmp_path/'out',roles);ev=json.loads((tmp_path/'out/115A_dependencies.json').read_text())['draws'];frozen=next(e for e in ev if e['name']==f)
    assert frozen['explicit_role']=='frozen' and frozen['status']=='blocked' and not r['isolated_accepted_readbacks']

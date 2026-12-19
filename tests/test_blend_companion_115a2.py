"""Focused 115A2 tests: numerical evidence, not runtime certification."""
import json
import os
import subprocess
from pathlib import Path
import numpy as np
import pytest
from test_ini_enrichment_114 import PROJECT, setup, mesh, block
from test_manual_anatomy_115 import snapshot
from _blend_companion_115a2 import compare_palette, run


def fixture(tmp_path, mode='generated', *, mismatch=False, missing=False, bad_reverse=False):
    root = setup(tmp_path)
    m = mesh(root, 'Meshes')
    raw = np.zeros((3,16),dtype=np.uint8)
    raw[:,0] = 0
    raw[:,1] = 1
    raw[:,8] = 200
    raw[:,9] = 55
    raw.tofile(m/'Blend.buf')
    direct = np.zeros((3,8), dtype='<u2')
    direct[:,0] = 11
    direct[:,1] = 22
    if mismatch: direct[1,0] = 22
    if missing: direct[2,1] = 99
    direct.tofile(m/'BlendRemapVertexVG.buf')
    forward = np.zeros(1024,dtype='<u2'); forward[:2] = [11,22]
    reverse = np.zeros(1024,dtype='<u2'); reverse[22] = 1
    if bad_reverse: reverse[22] = 0
    forward.tofile(m/'BlendRemapForward.buf'); reverse.tofile(m/'BlendRemapReverse.buf')
    text = block('Main','Meshes').replace('vb4 = ResourceMainBlend',
        'vb4 = ResourcePackBlend\nResourceMergedSkeletonOverride = ResourcePackSkeleton')
    text += '''
[ResourcePackBlend]
type=Buffer
stride=16
[ResourcePackSkeleton]
type=Buffer
[ResourceGenerated]
type=Buffer
[ResourceDestination]
type=Buffer
[ResourceDirect]
filename=Meshes/BlendRemapVertexVG.buf
format=R16_UINT
[ResourceForward]
filename=Meshes/BlendRemapForward.buf
format=R16_UINT
[ResourceReverse]
filename=Meshes/BlendRemapReverse.buf
format=R16_UINT
[CommandListSkeleton]
$\\wwmi\\blend_remap_id = 0
$\\wwmi\\vg_count = 2
cs-t37 = ResourceForward
cs-u5 = ResourceDestination
run = CustomShader\\SkeletonRemapper
ResourcePackSkeleton = copy ResourceDestination
[CommandListPack]
'''
    if mode == 'generated':
        text += 'cs-t0 = ResourceMainBlend\ncs-u0 = ResourceGenerated\nrun = CustomShader\\PackBlend\nResourcePackBlend = copy ResourceGenerated\n'
    elif mode == 'copy':
        text += 'ResourcePackBlend = copy ResourceMainBlend\n'
    elif mode == 'different_weights':
        alt = raw.copy(); alt[:,8:10] = [190,65]; alt.tofile(m/'AltBlend.buf')
        text += 'ResourcePackBlend = ref ResourceAltBlend\n[ResourceAltBlend]\nfilename=Meshes/AltBlend.buf\nstride=16\nformat=R8_UINT\n'
    elif mode == 'bound':
        text = text.replace('vb4 = ResourcePackBlend','vb4 = ResourceMainBlend')
    text += '\n[CommandListUnrelated]\nResourcePackBlendOther = copy ResourceMainBlend\n'
    (root/'mod.ini').write_text(text)
    return root


def reports(tmp_path, root):
    before = snapshot(root)
    final = run(root, tmp_path/'out')
    rows = json.loads((tmp_path/'out/115A2_companion_evidence.json').read_text())['draws']
    baseline = json.loads((tmp_path/'out/114A_geometry_validation.json').read_text())
    assert final['source_verification']['passed'] and snapshot(root) == before
    assert final['preparation_gates_changed'] == 0 and not final['classification_executed']
    assert not final['anatomy_published'] and not final['runtime_certified']
    assert baseline['physical_inventory_preserved'] and len(baseline['draws']) == 1
    assert baseline['draws'][0]['inspection_status']=='local_geometry'
    assert baseline['draws'][0]['anatomy_readiness']=='not_evaluated'
    return final, rows


def test_runtime_only_writer_and_algebraic_equivalence(tmp_path):
    root=fixture(tmp_path); final, rows=reports(tmp_path,root)
    assert final['focused_candidates']==1 and final['verified_palette_comparisons']==1, rows
    r=rows[0]; p=r['palettes'][0]; c=p['authored_companion_comparison']
    assert r['status']=='blocked_runtime_companion_unverified'
    assert 'direct_remap_companion_not_bound' in r['115A1_dependency_evidence']['blockers']
    assert c['companion_local_ids_match_direct_global_ids'] and c['inverse_candidate_representable_in_uint8']
    assert c['positive_influences']==6 and c['vertices']==3
    assert c['inverse_candidate_roundtrip_is_algebraic_only'] and not c['runtime_bytes_compared']
    prov=r['provenance']; assert not prov['runtime_provenance_certified']
    assert len(prov['target_statements'])==1 and prov['target_statements'][0]['target']=='resourcepackblend'
    assert prov['immediate_copy_sources'][0]['resource']=='resourcegenerated'
    assert any(x['kind']=='shader_output_binding' and any('PackBlend' in q['statement'] for q in x['following_statements']) for x in prov['immediate_copy_sources'][0]['immediate_writer_statements'])
    assert p['declared_copy_source_comparisons'][0]['status']=='not_file_backed'


def test_explicit_local_copy_source_is_compared_not_promoted(tmp_path):
    final, rows=reports(tmp_path,fixture(tmp_path,'copy'))
    p=rows[0]['palettes'][0]; c=p['declared_copy_source_comparisons'][0]
    assert c['weights_exact'] and c['slotwise_global_ids_and_weights_exact']
    assert final['copy_source_exact_comparisons']==1
    assert not c['runtime_equivalence_verified'] and rows[0]['status']=='blocked_runtime_companion_unverified'


def test_weight_difference_in_declared_copy_source(tmp_path):
    final, rows=reports(tmp_path,fixture(tmp_path,'different_weights'))
    c=rows[0]['palettes'][0]['declared_copy_source_comparisons'][0]
    assert not c['weights_exact'] and c['different_weight_vertices']==3
    assert not c['slotwise_global_ids_and_weights_exact'] and final['copy_source_exact_comparisons']==0


@pytest.mark.parametrize('flag,field,value',[
    ('mismatch','local_id_mapping_mismatches',1),
    ('missing','positive_influences_missing_from_palette',1),
])
def test_positive_influence_mismatch_and_missing_global_id(tmp_path,flag,field,value):
    final,rows=reports(tmp_path,fixture(tmp_path,**{flag:True}))
    c=rows[0]['palettes'][0]['authored_companion_comparison']
    assert c[field]==value and not c['companion_local_ids_match_direct_global_ids']
    if flag=='missing': assert not c['inverse_candidate_representable_in_uint8'] and c['global_ids_missing_from_palette']==[99]
    else: assert c['inverse_candidate_representable_in_uint8'] and c['inverse_candidate_different_local_slots']==1


def test_invalid_palette_not_reused(tmp_path):
    final, rows=reports(tmp_path,fixture(tmp_path,bad_reverse=True))
    assert final['verified_palette_comparisons']==0 and rows[0]['palettes'][0]['status']=='invalid_or_unverified'
    assert rows[0]['status']=='blocked_runtime_companion_unverified'


def test_normal_bound_companion_skips_focused_scan(tmp_path):
    final,rows=reports(tmp_path,fixture(tmp_path,'bound'))
    assert not rows and final.get('focused_candidates',0)==0 and final['outside_focused_scope']==1


def test_inverse_uint8_limits_and_ignore_zero_weight_slots():
    raw=np.array([[0,255,255,255,255,0,0,0]],dtype='u1')
    direct=np.array([[299,65535,65535,65535]],dtype='<u2')
    p=np.arange(300,dtype=np.int64)
    c=compare_palette(raw,direct,p)
    assert c['positive_influences']==1 and c['positive_influences_exceed_uint8_local_id']==1
    assert c['positive_influences_missing_from_palette']==0 and not c['inverse_candidate_representable_in_uint8']
    direct[0,0]=0
    c=compare_palette(raw,direct,p)
    assert c['companion_local_ids_match_direct_global_ids'] and c['inverse_candidate_representable_in_uint8']


def test_bad_weight_sums_not_accepted():
    raw=np.zeros((1,8),dtype='u1'); direct=np.zeros((1,4),dtype='<u2')
    c=compare_palette(raw,direct,np.arange(1,dtype=np.int64))
    assert c['invalid_weight_vertices']==1 and not c['companion_local_ids_match_direct_global_ids']


def test_external_copy_source_is_not_read(tmp_path):
    root=fixture(tmp_path,'copy')
    ext=tmp_path/'external.buf'; ext.write_bytes((root/'Meshes/Blend.buf').read_bytes())
    p=root/'mod.ini'; p.write_text(p.read_text().replace('ResourcePackBlend = copy ResourceMainBlend','ResourcePackBlend = copy ResourceExternal')+'\n[ResourceExternal]\nfilename=../external.buf\nstride=16\nformat=R8_UINT\n')
    final,rows=reports(tmp_path,root)
    assert rows[0]['palettes'][0]['declared_copy_source_comparisons'][0]['status']=='not_file_backed'
    assert ext.read_bytes()==(root/'Meshes/Blend.buf').read_bytes()


def test_director_invocation_without_detection_or_morphology(tmp_path):
    from experiment_runner import invocation, experiment_details
    root=fixture(tmp_path); script=PROJECT/'experiments/115A2_runtime_blend_companion.py'
    info=experiment_details(script)
    assert info['source_only'] and info['batch'] and not info['writes'] and info['parameter_source']=='protocol'
    cmd,env=invocation(script,PROJECT/'experiments',PROJECT/'thicc_tool',str(root),'')
    blocker=tmp_path/'sitecustomize.py'
    blocker.write_text('import sys\nclass Block:\n def find_spec(self,fullname,*args):\n  if fullname in ("detection_pipeline", "detection_cache", "engine_input", "morphology_pipeline", "morphology_worker", "thicc_edit", "accepted_context"): raise ImportError("Forbidden: "+fullname)\nsys.meta_path.insert(0,Block())\n')
    env['PYTHONPATH']=str(tmp_path)+os.pathsep+env['PYTHONPATH']
    env['THICC_EXPERIMENT_OUTPUT']=str(tmp_path/'out');env['THICC_EXPERIMENT_SOURCE_MOD']=str(root)
    p=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=60)
    assert p.returncode==0,p.stdout+p.stderr
    r=json.loads((tmp_path/'out/115A2_runtime_blend_companion/115A2_summary.json').read_text())
    assert r['focused_candidates']==1 and not r['classification_executed']
    assert '[Experiment 115A2 - Runtime Blend Companion & Palette Verification] completed.' in p.stdout

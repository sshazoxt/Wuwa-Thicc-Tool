"""Exact proof for DDS omissions; no change in geometry or output gates."""
from copy import deepcopy
import importlib
import json
from pathlib import Path
import pytest
from test_detection_integration_02le import nested
from test_manual_input_115a import conditional_complete
from test_manual_anatomy_115 import snapshot
from physical_inventory import load_physical_inventory
from physical_ini_enrichment import IniEnrichment
from wwmi_body_analysis import catalog, reconcile_input_evidence, _matching_enrichment, prepare_body, DetectionReview
from wwmi_body_resources import _source_stamps, scope_for_model
from analysis_worker import diagnose
import cache_storage as storage


def fixture_with_dds(tmp_path, fixture=nested, *, external=False):
    root = fixture(tmp_path)
    ini = next(root.rglob('mod.ini'))
    second = 'Textures/other.dds'
    if external:
        outside = tmp_path/'outside.dds'; outside.write_bytes(b'not a buffer')
        second = outside.as_posix()
    text = ini.read_text().replace('; Draw Body', 'ps-t0 = ResourceSurfaceTexture\n; Draw Body')
    ini.write_text(text+'\n[ResourceSurfaceTexture]\nfilename=Textures/absent.dds\n'
                   '\n[ResourceAnotherTexture]\ntype=Texture2D\nfilename='+second+'\n')
    return root


def setup(tmp_path, monkeypatch, fixture=nested, *, external=False):
    root = fixture_with_dds(tmp_path, fixture, external=external)
    monkeypatch.setattr(storage, 'CACHE_ROOT', tmp_path/'isolated-cache')
    e = IniEnrichment(load_physical_inventory(root)); data = catalog(root); b = data['inventory']['bodies'][0]
    return root, e, data, b, e.preparation_report(b['body_key']), data['reports'][b['id']]


def test_missing_dds_and_stable_output(tmp_path, monkeypatch):
    root,e,data,b,p,a = setup(tmp_path, monkeypatch, external=True)
    before=snapshot(root); report=deepcopy(e.report()); original=deepcopy(a)
    proof=reconcile_input_evidence(p,a,e.blocked_references)
    assert p!=a and not proof['exact_match'] and proof['matches'],proof
    assert proof['raw_differences']['count']==4 and proof['remaining_differences']['count']==0
    assert {d['resource'] for d in proof['excluded_texture_paths']}=={'resourcesurfacetexture','resourceanothertexture'}
    assert _matching_enrichment(data,b,e)==a and a==original
    from wwmi_body_input import export_body
    expected=tmp_path/'expected'; old=export_body(root,deepcopy(b),a,expected)
    model, body=prepare_body(data,b['body_key'],enrichment=e)
    assert body==old
    expected_files=snapshot(expected)
    assert expected_files=={k:v for k,v in snapshot(Path(model)).items() if k in expected_files}
    assert e.report()==report and a==original and snapshot(root)==before
    assert scope_for_model(model)['source_stamps']==_source_stamps(root,data['inventory'],a)
    assert (tmp_path/'outside.dds').read_bytes()==b'not a buffer'


@pytest.mark.parametrize('kind',['no_proof','wrong_target','different_filename','missing_section','texture_format','typed_buffer','stride','uv_format','index_format','non_dds','vertex_binding','compute_binding','skeleton_binding','palette','position','draw_range','conditions','environment','included_files','namespace','source_digest','global_remap_hint','present_path'])
def test_reject_every_other_difference(tmp_path,monkeypatch,kind):
    root,e,data,b,p,a=setup(tmp_path,monkeypatch)
    k='resourcesurfacetexture'; proof=deepcopy(e.blocked_references)
    if kind=='no_proof':proof=[]
    if kind=='wrong_target':
        for q in proof:
            if q['source']==k:q['target']=str(root/'wrong.dds')
    if kind=='different_filename':p['resources'][k]['filename']='another.dds'
    if kind=='missing_section':del p['resources'][k]
    if kind=='texture_format':p['resources'][k]['format']='R8G8B8A8_UNORM'
    if kind in ('typed_buffer','stride','uv_format','index_format'):
        name,value={'typed_buffer':('type','Buffer'),'stride':('stride','8'),'uv_format':('format','R32G32_FLOAT'),'index_format':('format','R32_UINT')}[kind]
        a['resources'][k][name]=p['resources'][k][name]=value
    if kind in ('non_dds','global_remap_hint'):
        target=str(root/('BlendRemapExample.dds' if kind=='global_remap_hint' else 'other.bin'))
        a['resources'][k]['filename']=target;a['resource_paths'][k]=target
        for q in proof:
            if q['source']==k:q['target']=target
    if kind in ('vertex_binding','compute_binding'):
        slot='vb2' if kind=='vertex_binding' else 'cs-t1'
        a['draws'][0]['bindings'][slot]=p['draws'][0]['bindings'][slot]=[k]
    if kind=='skeleton_binding':a['draws'][0]['skeleton_bindings']=p['draws'][0]['skeleton_bindings']=[k]
    if kind=='palette':a['palette_specs']['x']=p['palette_specs']['x']=[(a['resource_paths'][k],0,1)]
    if kind=='position':p['draws'][0]['position']=str(root/'other.buf')
    if kind=='draw_range':p['draws'][0]['count']+=3
    if kind=='conditions':p['draws'][0]['conditions']=['if $changed']
    if kind=='environment':p['default_environment']['$active']=0
    if kind=='included_files':p['included_files'].append(str(root/'different.ini'))
    if kind=='namespace':p['namespace_conflicts'].append('$different')
    if kind=='source_digest':p['ini_sha256']='0'*64
    if kind=='present_path':p['resource_paths'][k]=str(root/'other.dds')
    old=deepcopy((p,a,proof)); result=reconcile_input_evidence(p,a,proof)
    assert not result['matches'],(kind,result)
    assert result['remaining_differences']['count']>0 and (p,a,proof)==old


def test_changed_ini_still_blocks(tmp_path,monkeypatch):
    root,e,data,b,p,a=setup(tmp_path,monkeypatch,conditional_complete)
    ini=root/b['ini'];ini.write_text(ini.read_text()+'\n; changed after catalog\n')
    with pytest.raises(ValueError,match='changed after discovery'):DetectionReview(data,b['body_key'],e,workspace=tmp_path)


def test_existing_blocked_blend_remains_blocked(tmp_path,monkeypatch):
    root=fixture_with_dds(tmp_path,conditional_complete);ini=root/'mod.ini'
    ini.write_text(ini.read_text().replace('filename = Meshes/AlternativeBlend.buf\n',''))
    monkeypatch.setattr(storage,'CACHE_ROOT',tmp_path/'isolated-cache')
    e=IniEnrichment(load_physical_inventory(root));data=catalog(root);b=data['inventory']['bodies'][0]
    assert reconcile_input_evidence(e.preparation_report(b['body_key']),data['reports'][b['id']],e.blocked_references)['matches']
    with pytest.raises(ValueError,match='dependencies'):DetectionReview(data,b['body_key'],e,workspace=tmp_path)


@pytest.mark.parametrize('fixture,route',[(nested,'stable_existing_catalog'),(conditional_complete,'private_offline_review')])
def test_experiment_121_real_routes(tmp_path,monkeypatch,fixture,route):
    root=fixture_with_dds(tmp_path,fixture);before=snapshot(root)
    cache=tmp_path/'production';cache.mkdir();(cache/'sentinel').write_text('unchanged')
    monkeypatch.setattr(storage,'CACHE_ROOT',cache)
    out=tmp_path/'out'; result=importlib.import_module('121_input_evidence_reconciliation').run(root,out)
    row=result['body_results'][0]; assert row['route']==route and row['status'] not in ('blocked','error'),row
    assert result['evidence_status_counts']=={'reconciled_non_input_dds':1}
    evidence=json.loads((out/'121_reconciliation.json').read_text())[0]
    assert evidence['raw_differences']['count']==4 and evidence['remaining_differences']['count']==0
    assert (out/'121_summary.json').is_file() and not result['production_published']
    if route=='private_offline_review':
        assert row['status']=='review_only' and not row['isolated_accepted']
        e=IniEnrichment(load_physical_inventory(root));data=catalog(root);b=data['inventory']['bodies'][0]
        with pytest.raises(ValueError):prepare_body(data,b['body_key'],enrichment=e)
    else:assert row['isolated_accepted'] and row['normal_cache_hit']
    assert snapshot(root)==before and snapshot(cache)=={'sentinel':b'unchanged'}


def test_director_121(tmp_path):
    import subprocess
    from experiment_runner import experiment_details,invocation
    root=fixture_with_dds(tmp_path,conditional_complete);before=snapshot(root)
    project=Path(__file__).resolve().parents[1];script=project/'experiments/121_input_evidence_reconciliation.py'
    info=experiment_details(script);assert info['source_only'] and info['batch'] and not info['writes']
    cmd,env=invocation(script,project/'experiments',project/'thicc_tool',str(root),'')
    env.update(THICC_EXPERIMENT_SOURCE_MOD=str(root),THICC_EXPERIMENT_OUTPUT=str(tmp_path/'out'))
    p=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=60)
    assert p.returncode==0,p.stdout+p.stderr
    assert '[Experiment 121 - 02L-E1 Relevant Input Evidence Reconciliation] completed.' in p.stdout
    assert snapshot(root)==before

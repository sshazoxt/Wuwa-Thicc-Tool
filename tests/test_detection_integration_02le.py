"""02L-E: existing Detection worker and accepted contract, no new classifier."""
from copy import deepcopy
from pathlib import Path
import ast
import shutil
import pytest
from test_manual_anatomy_115 import model, snapshot
from test_manual_input_115a import conditional_complete, direct_remap_fixture
from physical_inventory import load_physical_inventory
from physical_ini_enrichment import IniEnrichment
from physical_wardrobe import PhysicalWardrobe
from wwmi_body_analysis import catalog, prepare_body, DetectionReview
from wwmi_body_resources import assert_current, scope_for_model
from analysis_worker import diagnose
from accepted_context import read_accepted, read_settings
import cache_storage as storage


def nested(tmp_path):
    direct=model(tmp_path);root=tmp_path/'source';root.mkdir();direct.rename(root/'Normal')
    return root


def setup(tmp_path,monkeypatch,fixture=nested):
    root=fixture(tmp_path); monkeypatch.setattr(storage,'CACHE_ROOT',tmp_path/'isolated-cache')
    e=IniEnrichment(load_physical_inventory(root));data=catalog(root)
    b=data['inventory']['bodies'][0]
    return root,e,data,b


def test_real_stable_prepare_and_accepted_readback(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch);before=snapshot(root); assert not data['direct']
    key=b['body_key']; path,body=prepare_body(data,key,enrichment=e)
    assert not storage.is_private(path) and scope_for_model(path)['body_key']==key
    assert_current(path); names=list(body['draw_ranges'])
    assert names==[d['name'] for d in b['draws']]
    storage.write_section(path,'thicc.json',dict(skin=names,anatomy=names,move=[],freeze=[],virtual_subparts={}))
    result=diagnose(path,['--force','--wardrobe','preserve'])
    assert result['ready'],result['warnings']
    assert read_accepted(path,read_settings(path)).get('result',{}).get('ready')
    import physical_input_preparation as prep
    monkeypatch.setattr(prep,'prepare_body',lambda *a,**kw: pytest.fail('Valid canonical cache was re-prepared'))
    same,_=prepare_body(data,key,enrichment=e); assert same==path
    result=diagnose(same,[]); assert result['_cache']['source']=='full_cache',result['_cache']
    assert snapshot(root)==before


def test_canonical_bytes_match_existing_writer(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch);key=b['body_key']
    from wwmi_body_input import export_body
    expected=tmp_path/'expected'; old=export_body(root,deepcopy(b),data['reports'][b['id']],expected)
    dest,new=prepare_body(data,key,enrichment=e)
    assert new==old
    assert {p.relative_to(expected):p.read_bytes() for p in expected.rglob('*') if p.is_file()}=={p.relative_to(expected):(Path(dest)/p.relative_to(expected)).read_bytes() for p in expected.rglob('*') if p.is_file()}


def test_direct_route_unchanged(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch,model); assert data['direct']
    import physical_input_preparation as prep
    monkeypatch.setattr(prep,'prepare_body',lambda *a,**kw: pytest.fail('Direct model was canonicalized'))
    assert prepare_body(data,b['body_key'],enrichment=e)[0]==str(root)


@pytest.mark.parametrize('kind',['stale','wrong_source','layout','invalid_weights'])
def test_bridge_rejects_mismatch_without_stable_model(tmp_path,monkeypatch,kind):
    root,e,data,b=setup(tmp_path,monkeypatch); key=b['body_key']
    if kind=='stale': (root/b['ini']).write_text((root/b['ini']).read_text()+'\n;changed')
    elif kind=='wrong_source': data['source']=str(tmp_path/'wrong')
    elif kind=='layout': b['layout'][0]['offset']+=1
    elif kind=='invalid_weights':
        p=root/'Normal/Meshes/Blend.buf'; p.write_bytes(bytes(p.stat().st_size))
    with pytest.raises((ValueError,OSError)):
        prepare_body(data,key,enrichment=e)
    assert not list((tmp_path/'isolated-cache').rglob('.thicc-body-input.json'))


def test_actual_offline_review_keeps_original_status_and_no_context(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch,conditional_complete); assert b['errors']
    before=snapshot(root); report=deepcopy(e.report()); view=PhysicalWardrobe(e.inventory);view.adopt_enrichment(e)
    lease=DetectionReview(data,b['body_key'],e,workspace=tmp_path)
    path=Path(lease.model)
    try:
        assert storage.is_private(path)
        result=diagnose(str(path),['--force','--wardrobe','automatic'])
        roles=lease.roles(result); view.adopt_detection_review(b['body_key'],roles)
        assert len(view.review_roles)==len(b['draws'])
        assert result.get('_proposal') and data['inventory']['bodies'][0]['errors']
        assert e.report()==report
        with pytest.raises(ValueError):prepare_body(data,b['body_key'],enrichment=e)
    finally:lease.close()
    assert not path.exists() and snapshot(root)==before
    assert not list((tmp_path/'isolated-cache').rglob('.thicc-body-input.json'))
    assert not list((tmp_path/'isolated-cache').rglob('accepted-context.json'))


def test_offline_review_rejects_wrong_draws_stale_and_cleanup(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch,conditional_complete)
    lease=DetectionReview(data,b['body_key'],e,workspace=tmp_path);path=Path(lease.model)
    try:
        with pytest.raises(ValueError,match='inventory'):lease.roles({'_proposal':True,'parts':[('wrong','skin')]})
        with pytest.raises(ValueError,match='proposal'):lease.roles({'parts':[]})
        ini=root/b['ini'];ini.write_text(ini.read_text()+'\n; changed')
        with pytest.raises(ValueError,match='Source changed'):lease.roles({'_proposal':True,'parts':[]})
    finally:lease.close();lease.close()
    assert not path.exists()


def test_review_blocked_companion_has_no_lease(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch,conditional_complete)
    ini=root/b['ini'];ini.write_text(ini.read_text().replace('filename = Meshes/AlternativeBlend.buf\n',''))
    e=IniEnrichment(load_physical_inventory(root));data=catalog(root);b=data['inventory']['bodies'][0]
    with pytest.raises(ValueError,match='dependencies'):DetectionReview(data,b['body_key'],e,workspace=tmp_path)
    assert not list(tmp_path.glob('thicc-02ld-*'))


def test_review_gui_uses_existing_worker_and_no_publication():
    tree=ast.parse((Path(__file__).resolve().parents[1]/'thicc_tool/thicc_tool_gui.pyw').read_text())
    func=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_start_physical_detection_review')
    text=ast.unparse(func);assert 'analysis_worker.py' in text and 'lease.close()' in text
    calls={n.func.attr if isinstance(n.func,ast.Attribute) else n.func.id for n in ast.walk(func) if isinstance(n,ast.Call) and isinstance(n.func,(ast.Attribute,ast.Name))}
    assert not calls & {'accept_proposal','_present_body_analysis','_analyze_model','run_task','launch_morphology','write_section'}


@pytest.mark.parametrize('fixture,route',[ (nested,'stable_existing_catalog'),(conditional_complete,'private_offline_review'),(model,'direct_snapshot') ])
def test_real_experiment_120(tmp_path,monkeypatch,fixture,route):
    import importlib
    root=fixture(tmp_path);before=snapshot(root)
    production=tmp_path/'production';production.mkdir();(production/'sentinel').write_text('unchanged');monkeypatch.setattr(storage,'CACHE_ROOT',production)
    exp=importlib.import_module('120_existing_detection_integration')
    result=exp.run(root,tmp_path/'out');r=result['body_results'][0]
    assert r['route']==route and r['status'] not in ('blocked','error'),r
    assert result['physical_inventory_preserved'] and not result['production_published']
    assert snapshot(production)=={'sentinel':b'unchanged'} and snapshot(root)==before
    if route=='private_offline_review':assert r['status']=='review_only' and not r['isolated_accepted']
    else: assert r['isolated_accepted'] and r['normal_cache_hit'],r


def test_private_review_worker_process(tmp_path,monkeypatch):
    import os,pickle,subprocess,sys
    root,e,data,b=setup(tmp_path,monkeypatch,conditional_complete)
    before=snapshot(root); lease=DetectionReview(data,b['body_key'],e,workspace=tmp_path)
    path=Path(lease.model);out=tmp_path/'result.pkl';log=tmp_path/'worker.txt'
    from worker_process import spawn
    try:
        proc=spawn('analysis_worker.py',lease.model,out,'diagnose',['--force','--wardrobe','automatic'],log)
        assert proc.wait(timeout=60)==0,log.read_text(errors='replace')
        roles=lease.roles(pickle.loads(out.read_bytes())); assert roles
        assert '[Patch 02J-I-F] Independent Workers & GUI Orchestration completed | worker=Detection' in log.read_text(errors='replace')
    finally:lease.close()
    assert not path.exists() and snapshot(root)==before


def test_director_120(tmp_path):
    import subprocess,os
    from experiment_runner import experiment_details,invocation
    root=conditional_complete(tmp_path);before=snapshot(root);project=Path(__file__).resolve().parents[1]
    script=project/'experiments/120_existing_detection_integration.py';info=experiment_details(script)
    assert info['source_only'] and info['batch'] and not info['writes']
    cmd,env=invocation(script,project/'experiments',project/'thicc_tool',str(root),'')
    env.update(THICC_EXPERIMENT_SOURCE_MOD=str(root),THICC_EXPERIMENT_OUTPUT=str(tmp_path/'out'))
    proc=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=60)
    assert proc.returncode==0,proc.stdout+proc.stderr
    assert '[Experiment 120 - 02L-E Existing Detection Integration] completed.' in proc.stdout
    assert snapshot(root)==before

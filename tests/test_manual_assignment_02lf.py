"""F: explicit whole-draw roles, real worker, current contract and safe scope."""
import ast
import importlib
from pathlib import Path
from unittest.mock import patch
import numpy as np
import pytest
from test_detection_integration_02le import setup, nested, conditional_complete, model, snapshot
from physical_wardrobe import PhysicalWardrobe, OVERVIEW
from physical_input_validation import explicit_roles, validate_manual_vertices
from wwmi_body_analysis import prepare_body, DetectionReview
from analysis_worker import diagnose
from accepted_context import read_accepted, read_settings
import cache_storage as storage
import detection_cache, anatomical_reconstruction


def fail(*a,**kw):raise AssertionError('Automatic classifier must not run')


def draft(e,b):
    view=PhysicalWardrobe(e.inventory);view.adopt_enrichment(e);view.set_authored_body(b['body_key'])
    keys=[view.draw_key(d['id']) for d in e.draws.values() if d['body_key']==b['body_key'] and d['status']!='unreachable']
    return view,keys


def assignment(e,b):
    view,keys=draft(e,b);view.assign_manual(keys,'skin');view.include_manual(keys,True);return view.manual_request()


@pytest.mark.parametrize('fixture',[nested,model])
def test_real_explicit_accepted(tmp_path,monkeypatch,fixture):
    root,e,data,b=setup(tmp_path,monkeypatch,fixture);req=assignment(e,b);req.bind(data)
    path,_=prepare_body(data,b['body_key'],enrichment=e);req.install_settings(path)
    before=snapshot(root)
    with patch.object(detection_cache,'detection',fail),patch.object(anatomical_reconstruction,'diagnose',fail):
        result=diagnose(path,['--force','--wardrobe','preserve','--manual-roles'])
    assert result['ready'],result['warnings'];assert not result.get('_proposal');assert result['role_evidence']=={}
    assert read_accepted(path,read_settings(path)).get('result',{}).get('ready')
    assert diagnose(path,[])['_cache']['source']=='full_cache'
    # Direct legacy Analyze may make existing required .orig backups; never
    # change any pre-existing source bytes.
    after=snapshot(root);assert all(after[k]==v for k,v in before.items())


def test_private_review_no_publication(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch,conditional_complete);before=snapshot(root)
    req=assignment(e,b);req.bind(data);lease=DetectionReview(data,b['body_key'],e,workspace=tmp_path)
    try:
        lease.configure_manual(req)
        with patch.object(detection_cache,'detection',fail),patch.object(anatomical_reconstruction,'diagnose',fail):
            result=diagnose(lease.model,['--force','--wardrobe','preserve','--manual-roles'])
        assert result['ready'];assert lease.manual_result(result)=={n:'skin' for n in req.names}
        assert storage.is_private(lease.model)
    finally:lease.close()
    assert not Path(lease.model).exists() and snapshot(root)==before


def test_draft_completes_safe_defaults_and_requires_named_skin(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch);view,keys=draft(e,b);before=snapshot(root)
    with pytest.raises(ValueError):view.assign_manual([OVERVIEW],'skin')
    with pytest.raises(ValueError):view.manual_request()
    view.assign_manual(keys,'skin')
    req=view.manual_request();assert req.cfg['skin'] and req.cfg['anatomy']==req.cfg['skin']
    view.include_manual(keys,True);assert view.manual_request().cfg['skin']
    view.clear_manual()
    with pytest.raises(ValueError):view.manual_request()
    assert snapshot(root)==before


def test_seed_proposals_explicit_confirmation_and_override(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch);view,keys=draft(e,b);name=b['draws'][0]['name']
    view.adopt_detection_review(b['body_key'],{name:'garment'},[])
    view.assign_manual(keys,'skin');view.include_manual(keys,True)
    assert view.manual_request().cfg['skin']==[name]
    assert view.review_roles[keys[0]]=='garment'
    view.adopt_detection_review(b['body_key'],{name:'garment'},[],mixed=True)
    with pytest.raises(ValueError,match='Mixed island'):view.manual_request()


@pytest.mark.parametrize('cfg',[dict(skin=['a'],move=['a'],freeze=['b'],anatomy=['a']),dict(skin=['a'],move=[],freeze=[],anatomy=['a']),dict(skin=['a'],move=['b'],freeze=[],anatomy=[]),dict(skin=['a'],move=['b'],freeze=[],anatomy=['missing'])])
def test_incomplete_unknown_conflicting_roles(cfg):
    with pytest.raises(ValueError):explicit_roles(cfg,['a','b'])


def test_shared_vertices_conflicting_role_or_anatomy():
    v=lambda n:np.array([0,1,2] if n=='a' else [2,3,4])
    with pytest.raises(ValueError,match='shared physical'):validate_manual_vertices(dict(skin=['a'],move=['b'],freeze=[],anatomy=['a']),['a','b'],v,5)
    with pytest.raises(ValueError,match='shared physical'):validate_manual_vertices(dict(skin=['a','b'],move=[],freeze=[],anatomy=['a']),['a','b'],v,5)
    assert validate_manual_vertices(dict(skin=['a','b'],move=[],freeze=[],anatomy=['a','b']),['a','b'],v,5)


def test_wrong_scope_and_stale_ini(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch);req=assignment(e,b);req.bind(data)
    model,_=prepare_body(data,b['body_key'],enrichment=e)
    with pytest.raises(ValueError,match='review scope'):req.install_settings(model,private=True)
    p=root/b['ini'];p.write_text(p.read_text()+'\n;stale')
    with pytest.raises(ValueError):req.bind(data)


def test_existing_island_settings_preserved(tmp_path,monkeypatch):
    root,e,data,b=setup(tmp_path,monkeypatch);req=assignment(e,b);req.bind(data)
    path,_=prepare_body(data,b['body_key'],enrichment=e)
    cfg={'virtual_subparts':{'existing':{'role':'frozen'}}};storage.write_section(path,'thicc.json',cfg)
    with pytest.raises(ValueError,match='Saved island'):req.install_settings(path)
    assert storage.read_section(path,'thicc.json',{})==cfg


@pytest.mark.parametrize('fixture',[nested,conditional_complete,model])
def test_experiment_control(tmp_path,monkeypatch,fixture):
    root=fixture(tmp_path);before=snapshot(root);monkeypatch.setattr(storage,'CACHE_ROOT',tmp_path/'production-cache')
    exp=importlib.import_module('122_manual_assignment_integration');r=exp.run(root,tmp_path/'out')
    assert not r['status_counts'].get('error');assert r['manual_attempts']==1,r
    b=r['body_results'][0];assert b['manual_ready'] and b['explicit_roles_preserved'],b
    assert b['isolated_accepted']==(fixture is not conditional_complete)
    assert snapshot(root)==before and r['source_verification']['passed']


def test_manual_worker_requires_explicit_preserve(tmp_path):
    with pytest.raises(SystemExit):diagnose(tmp_path,['--manual-roles'])
    with pytest.raises(SystemExit):diagnose(tmp_path,['--manual-roles','--force','--wardrobe','automatic'])


def test_worker_entry_subprocess_without_automatic_classifier(tmp_path,monkeypatch):
    import subprocess,sys,os,pickle
    root,e,data,b=setup(tmp_path,monkeypatch);req=assignment(e,b);req.bind(data)
    path,_=prepare_body(data,b['body_key'],enrichment=e);req.install_settings(path)
    output=tmp_path/'result.pkl';project=Path(__file__).resolve().parents[1]
    code='''import sys,runpy
from pathlib import Path
import cache_storage,detection_cache,anatomical_reconstruction
cache_storage.CACHE_ROOT=Path(sys.argv[1])
def fail(*a,**kw):raise AssertionError('automatic classifier invoked')
detection_cache.detection=fail;anatomical_reconstruction.diagnose=fail
sys.argv=['analysis_worker.py',*sys.argv[2:],'diagnose','--force','--wardrobe','preserve','--manual-roles']
runpy.run_path('thicc_tool/analysis_worker.py',run_name='__main__')
assert 'morphology_pipeline' not in sys.modules
'''
    env=dict(os.environ,PYTHONPATH=os.pathsep.join(str(project/p) for p in ('thicc_tool','experiments','tests')))
    env.pop('THICC_SESSION_SOURCE_HASH',None)
    p=subprocess.run([sys.executable,'-c',code,str(storage.CACHE_ROOT),str(path),str(output)],cwd=project,env=env,capture_output=True,text=True,timeout=60)
    assert p.returncode==0,p.stdout+p.stderr
    r=pickle.loads(output.read_bytes());assert r['ready'] and not r['role_evidence']
    assert 'worker=Detection' in p.stdout
    assert read_accepted(path,read_settings(path)).get('result',{}).get('ready')

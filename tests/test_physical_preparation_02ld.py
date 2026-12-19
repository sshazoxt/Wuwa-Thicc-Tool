"""02L-D: verify real canonical input without any classification or publication."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import numpy as np
import pytest
from test_manual_input_115a import PROJECT, conditional_complete, direct_remap_fixture, snapshot, model, complete_fixture
from test_ini_enrichment_114 import setup, mesh, block
from physical_inventory import load_physical_inventory
from physical_ini_enrichment import IniEnrichment
from physical_wardrobe import PhysicalWardrobe, OVERVIEW
from physical_input_preparation import prepare_body
import cache_storage as storage


def overlay(root):return IniEnrichment(load_physical_inventory(root))

@pytest.mark.parametrize('fixture,route,namespace,remaps',[(model,'existing_adapter','local_only_canonical',0),(conditional_complete,'independent_offline_projection','local_only_canonical',0),(direct_remap_fixture,'independent_offline_projection','verified_canonical',1)])
def test_prepare_without_analyze(tmp_path,monkeypatch,fixture,route,namespace,remaps):
    root=fixture(tmp_path);e=overlay(root);before=deepcopy(e.report());files=snapshot(root)
    production=tmp_path/'cache';production.mkdir();(production/'sentinel').write_text('unchanged');monkeypatch.setattr(storage,'CACHE_ROOT',production)
    # No second physical scan or authored discovery after opening.
    import physical_ini_enrichment as pi, physical_mesh_association as pm
    def forbidden(*a,**kw):raise AssertionError('Repeated discovery')
    monkeypatch.setattr(pi,'authored_reports',forbidden);monkeypatch.setattr(pm,'scan',forbidden)
    import wwmi_draw_resources as dr
    monkeypatch.setattr(dr,'analyze',forbidden)
    with prepare_body(e,e.bodies[0]['body_key'],workspace=tmp_path) as r:
        assert r['preparation_status']=='pass',r.get('reason')
        assert r['preparation_route']==route and r['detector_input']==namespace
        assert r['direct_remap_roundtrip_draws']==remaps and r['mapping']['verified_draws']==1
        assert r['source_verification']['passed'] and not r['classification_executed'] and not r['anatomy_published']
        m=r['model'];assert m.is_dir() and storage.is_private(m)
    assert not m.exists() and e.report()==before and snapshot(root)==files
    assert snapshot(production)=={'sentinel':b'unchanged'}

@pytest.mark.parametrize('kind',['invalid_weights','missing_vector','unbound_companion','corrupt_remap','runtime_only','new_backup','changed_ini','missing_original_pair'])
def test_failures_retain_geometry(tmp_path,kind):
    root=direct_remap_fixture(tmp_path,runtime_only=(kind!='unbound_companion')) if kind in ('unbound_companion','corrupt_remap') else conditional_complete(tmp_path)
    m=root/'Meshes';ini=root/'mod.ini'
    if kind=='invalid_weights':(m/'Blend.buf').write_bytes(bytes((m/'Blend.buf').stat().st_size))
    if kind=='missing_vector':(m/'Vector.buf').unlink()
    if kind=='unbound_companion':ini.write_text(ini.read_text().replace('vb4 = ResourceMainBlend','vb4 = ResourceAlternativeBlend'))
    if kind=='corrupt_remap':(m/'BlendRemapVertexVG.buf').write_bytes(b'\0\0')
    if kind=='runtime_only':ini.write_text(ini.read_text().replace('filename = Meshes/AlternativeBlend.buf\n',''))
    if kind=='missing_original_pair':(m/'Position.buf.orig').write_bytes((m/'Position.buf').read_bytes())
    e=overlay(root);v=PhysicalWardrobe(e.inventory);v.adopt_enrichment(e);before=deepcopy(e.report());selection=v.requests((OVERVIEW,))
    if kind=='new_backup':(m/'Position.buf.orig').write_bytes((m/'Position.buf').read_bytes())
    if kind=='changed_ini':ini.write_text(ini.read_text()+'\n; changed\n')
    files=snapshot(root)
    with prepare_body(e,e.bodies[0]['body_key'],workspace=tmp_path) as r:
        assert r['preparation_status']=='blocked' and r['model'] is None,r
        if kind=='changed_ini':assert not r['source_verification']['passed']
        if kind=='unbound_companion':assert 'direct_remap_companion_not_bound' in r['evidence'][0]['blockers']
    assert e.report()==before and v.requests((OVERVIEW,))==selection and snapshot(root)==files


def test_multibody_selector_and_namespace_environment(tmp_path):
    root=tmp_path/'mod';root.mkdir();n=complete_fixture(root)
    (root/'master.ini').write_text('namespace = demo\\master\n[Constants]\nglobal $swapvar = 0\n')
    for i,folder in enumerate(('Normal','Transform'),1):
        (root/folder).mkdir();text=block('Main','../Meshes').replace('drawindexed = 3, 0, 0',f'if $\\demo\\master\\swapvar == {i}\ndrawindexed = {n}, 0, 0\nendif')
        (root/folder/'mod.ini').write_text(text)
    e=overlay(root);assert len(e.bodies)==2
    for i,b in enumerate(e.bodies,1):
        with prepare_body(e,b['body_key'],workspace=tmp_path) as r:
            assert r['preparation_status']=='pass',r.get('reason')
            assert r['body_key']==b['body_key'] and r['body']['virtual_activation']['$\\demo\\master\\swapvar']['selected']==i
    assert e.summary()['shared_authored_physical_ranges']==1
    with pytest.raises(ValueError,match='Unknown'): 
        with prepare_body(e,'body_001',workspace=tmp_path):pass
    with pytest.raises(ValueError,match='outside'):
        with prepare_body(e,e.bodies[0]['body_key'],workspace=root):pass


def test_original_pair_preserved(tmp_path):
    root=model(tmp_path);m=root/'Meshes';original=(m/'Position.buf').read_bytes()
    for name in ('Position','Vector'):(m/(name+'.buf.orig')).write_bytes((m/(name+'.buf')).read_bytes())
    p=np.frombuffer(original,dtype='<f4').copy();p[::3]+=1;p.tofile(m/'Position.buf')
    e=overlay(root)
    with prepare_body(e,e.bodies[0]['body_key'],workspace=tmp_path) as r:
        assert r['preparation_status']=='pass',r.get('reason')
        assert (r['model']/'Meshes/Position.buf').read_bytes()==original


def test_director_source_only(tmp_path):
    from experiment_runner import invocation,experiment_details
    root=direct_remap_fixture(tmp_path);script=PROJECT/'experiments/119_independent_preparation_integration.py';info=experiment_details(script)
    assert info['source_only'] and info['batch'] and not info['writes']
    cmd,env=invocation(script,PROJECT/'experiments',PROJECT/'thicc_tool',str(root),'')
    env['THICC_EXPERIMENT_OUTPUT']=str(tmp_path/'out');env['THICC_EXPERIMENT_SOURCE_MOD']=str(root)
    p=subprocess.run(cmd,env=env,capture_output=True,text=True,timeout=60)
    assert p.returncode==0,p.stdout+p.stderr
    r=json.loads((tmp_path/'out/119_independent_preparation_integration/119_summary.json').read_text())
    assert r['preparation_status_counts']=={'pass':1} and r['direct_remap_roundtrip_draws']==1 and not r['anatomy_published']
    assert '119 - 02L-D Independent Resource Preparation] completed.' in p.stdout


def test_preparation_no_engine_or_context_import(tmp_path,monkeypatch):
    import builtins
    root=direct_remap_fixture(tmp_path);e=overlay(root)
    original=builtins.__import__
    prohibited={'detection_pipeline','detection_cache','engine_input','morphology_context','accepted_context','morphology_pipeline','morphology','detection002'}
    def guarded(name,*args,**kwargs):
        assert name.split('.')[0] not in prohibited,name
        return original(name,*args,**kwargs)
    monkeypatch.setattr(builtins,'__import__',guarded)
    with prepare_body(e,e.bodies[0]['body_key'],workspace=tmp_path) as r:
        assert r['preparation_status']=='pass',r.get('reason')


def test_descriptor_matches_existing_body_metadata(tmp_path):
    from wwmi_body_discovery import discover_bodies
    root=direct_remap_fixture(tmp_path);e=overlay(root)
    old,reports=discover_bodies(root,validate=False);body=old['bodies'][0]
    original=reports[body['id']];new=e.preparation_report(body['body_key'])
    for field in ('draws','source_root','included_files','palette_specs','default_environment','namespace_conflicts'):
        assert new[field]==original[field],field
    new['draws'].clear();assert e.preparation_report(body['body_key'])['draws']

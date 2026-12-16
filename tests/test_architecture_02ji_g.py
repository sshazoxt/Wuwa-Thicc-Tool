"""02J-I-G: source domains, sealed numerical identity, reuse and Live baseline."""
from pathlib import Path
import copy
import json
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'thicc_tool'))
import source_versions as versions
import cache_storage as storage
import morphology_context as context
import context_fingerprint as fingerprint
import generated_buffers as buffers
import morphology_library as library
import live_preview as live
import morphology_pipeline as engine
from accepted_context import read_settings
from detection_pipeline import run_detection
from detection_cache import diagnose
from test_architecture_02ji_d import make_model


class SourceDomains(unittest.TestCase):
    def test_actual_code_mutations(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'src'
            shutil.copytree(versions.ROOT,root,ignore=shutil.ignore_patterns('__pycache__','cache'))
            def keys():
                v,_=versions.inventory(root)
                with patch.object(versions,'session',return_value=v):
                    return dict(application=v['application_hash'], detection=v['detection_hash'],
                                analysis=v['analysis_hash'], ads=versions.morphology_key('Direct Section'),
                                legacy=versions.morphology_key('Legacy'), live=versions.live_key('Legacy'))
            old=keys()
            for name, changes in [
                ('detection_pipeline.py',{'application','analysis'}),
                ('skeleton.py',{'application','detection','analysis'}),
                ('analysis_worker.py',{'application'}),
                ('viewer3d.py',{'application'}),
                ('viewer_full_body.py',{'application'}),
                ('morphology/ads_curves.py',{'application','ads'}),
                ('morphology/legacy_hip_repair.py',{'application','legacy','live'}),
                ('live_preview.py',{'application','live'}),
                ('morphology_worker.py',{'application','ads','legacy','live'}),
                ('morphology_pipeline.py',{'application','ads','legacy','live'}),
            ]:
                with self.subTest(file=name):
                    p=root/name; raw=p.read_bytes()
                    p.write_bytes(raw+b'\nG_TEST_MUTATION = 271828\n')
                    try: self.assertEqual({k for k,v in keys().items() if v!=old[k]},changes)
                    finally: p.write_bytes(raw)


class ActualContext(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        cache=patch.object(storage,'CACHE_ROOT',self.root/'cache'); cache.start(); self.addCleanup(cache.stop)
        self.mod,_=make_model(self.root/'mod')
        self.ini=engine.find_ini(self.mod)
        self.assertTrue(diagnose(str(self.mod),run_detection,engine.find_ini,force=True,automatic_proposal=False)['ready'])
        self.cfg=read_settings(self.mod)
        self.index=storage.mod_cache_dir(self.mod)/'cache.json'
        self.addCleanup(library._SESSION_RESULTS.clear)
    def deps(self,cfg=None):
        return buffers.dependencies(self.mod,self.ini,self.cfg if cfg is None else cfg,engine.DEFAULT_CFG,engine.PRESETS)
    def alter(self,change):
        index=storage.read_json(self.index,{})
        r=index[context.FIELD]; change(r); r['integrity']=context._seal(r)
        storage.atomic_json(self.index,index)
    def test_effective_data_not_provenance_and_corruption(self):
        old=self.deps()
        self.alter(lambda r:r['key'].update(analysis_hash='a'*64))
        self.assertEqual(old['identity'],self.deps()['identity'])
        self.alter(lambda r:r['data'].update(arm_note='diagnostic changed'))
        self.assertEqual(old['key'],self.deps()['key'])
        self.alter(lambda r:r['data'].update(height=r['data']['height']+1.0))
        new=self.deps()
        self.assertNotEqual(old['key'],new['key'])
        self.assertEqual({k for k in old['identity'] if old['identity'][k]!=new['identity'][k]},{'anatomy_content_hash'})
        self.assertNotEqual(buffers.group_dependencies(old,'group-A')['key'],buffers.group_dependencies(new,'group-A')['key'])
        r=storage.read_json(self.index,{})[context.FIELD]
        (self.index.parent/r['file']).write_bytes(b'corrupt')
        with self.assertRaises(ValueError): self.deps()
    def test_session_and_library_provenance(self):
        old=self.deps()
        result=engine.run_morphology(str(self.mod),'dry')
        row,gen,_=buffers.save(self.mod,self.ini,self.cfg,engine.DEFAULT_CFG,engine.PRESETS,old,result,'test','preview',settings_valid=lambda:True)
        expected=copy.deepcopy(old); expected['application_hash']='a'*64; expected['settings_hash']='b'*64
        self.assertIsNotNone(library.temporary_result(self.mod,expected))
        data=buffers._output(result,old)
        entry=dict(tool_version=gen['tool_version'],settings_verified=True,settings_provenance='Verified generation',
                   geometry=library.geometry(self.mod),legacy_generation=gen,legacy_row=row,
                   engine=gen['engine'],engine_hash=gen['identity']['engine_hash'],buffers=gen['buffers'],
                   result_hash=library.digest(gen['buffers']),settings_hash=gen['settings_hash'],parameters=row['parameters'])
        self.assertTrue(library._original_smart_match(entry,expected,'different application version',entry['geometry']))
        legacy=copy.deepcopy(entry); legacy['legacy_generation']['identity'].pop('anatomy_content_hash')
        self.assertFalse(library._original_smart_match(legacy,expected,'different application version',entry['geometry']))
        self.alter(lambda r:r['data'].update(height=r['data']['height']+1.0))
        self.assertIsNone(library.temporary_result(self.mod,self.deps()))
    def test_original_geometry_stable_through_apply_restore(self):
        old=self.deps(); sig=live.signature(self.mod,self.ini,self.cfg.get('morphology_engine','Legacy'),self.cfg)
        engine.run_morphology(str(self.mod),'write')
        self.assertEqual(old['identity'],self.deps()['identity'])
        self.assertEqual(sig,live.signature(self.mod,self.ini,self.cfg.get('morphology_engine','Legacy'),self.cfg))
        engine.run_morphology(str(self.mod),'restore')
        self.assertEqual(old['identity'],self.deps()['identity'])
        self.assertEqual(sig,live.signature(self.mod,self.ini,self.cfg.get('morphology_engine','Legacy'),self.cfg))
        self.assertEqual(live.baseline_key(self.cfg),live.baseline_key(dict(self.cfg,labels={'x':'display'})))
        changed=copy.deepcopy(self.cfg); changed['amounts']['hips']+=.1
        self.assertNotEqual(old['key'],self.deps(changed)['key'])
        self.assertNotEqual(live.baseline_key(self.cfg),live.baseline_key(changed))
    def test_real_live_baseline(self):
        work=self.root/'live'; work.mkdir()
        (work/'request.json').write_text(json.dumps(self.cfg))
        live.run(str(self.mod),str(work))
        q=live.cached_belly(work/'belly_baseline.pkl',self.mod,self.ini,self.cfg)
        self.assertIsNotNone(q)
        np.testing.assert_allclose(q,np.load(work/'positions.npy'),rtol=1e-5,atol=1e-5)

if __name__=='__main__': unittest.main()

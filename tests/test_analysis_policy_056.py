"""Isolated unit tests for the 056 contract; no real mod is required."""
import contextlib
import copy
import io
import pathlib
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'thicc_tool'))
from analysis_context import AnalysisOptions, AnalysisPolicy, analysis_options

class PolicyTests(unittest.TestCase):
    def test_options_scope(self):
        initial=AnalysisOptions()
        opts=AnalysisOptions(debug=True,detection_mode='fast')
        self.assertEqual(opts.analysis_profile,'research')
        self.assertEqual(opts.effective_detection_mode,'full')
        with self.assertRaises(RuntimeError):
            with analysis_options(opts):
                self.assertEqual(AnalysisOptions(),opts)
                raise RuntimeError('test')
        self.assertEqual(AnalysisOptions(),initial)
    def test_policy(self):
        self.assertTrue(AnalysisPolicy(True,False).force)
        self.assertFalse(AnalysisPolicy(True,False).automatic_proposal)
        with self.assertRaises(ValueError): AnalysisPolicy(False,True)
        with self.assertRaises(ValueError): AnalysisOptions(analysis_profile='invalid')
    def test_diagnose_contract(self):
        # Stub only I/O and engine; execute the actual patched diagnose/cache code.
        store={'thicc.json':{'skin':['body'],'anatomy':['body']}}
        def read(m,n,d=None):return copy.deepcopy(store.get(n,d))
        def write(m,n,v):store[n]=copy.deepcopy(v)
        storage=types.ModuleType('cache_storage')
        storage.read_section=read;storage.write_section=write
        storage.write_sections=lambda m,updates,**kw:store.update(copy.deepcopy(updates))
        storage.backup_originals=lambda *a,**k:None
        storage.is_private=lambda m:True
        source=types.ModuleType('source_versions');source.session=lambda **k:None
        source.assert_unchanged=lambda:{'application_hash':'test'}
        morph=types.ModuleType('morphology_context');morph.ANATOMICAL_SETTINGS=('skin','freeze','move','anatomy','virtual_subparts','landmarks')
        engine=types.ModuleType('thicc_edit');engine.DEFAULT_CFG={};engine.normalize_legacy_part_names=lambda *a:None
        fusion=types.ModuleType('detection002.fusion');fusion.DeferredARFEvidence=type('DeferredARFEvidence',(dict,),{})
        names={'cache_storage':storage,'source_versions':source,'morphology_context':morph,'thicc_edit':engine,'detection002.fusion':fusion}
        import importlib.util
        path=pathlib.Path(__file__).resolve().parents[1]/'thicc_tool'/'detection_cache.py'
        spec=importlib.util.spec_from_file_location('_test_dc056',path);dc=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,names), tempfile.TemporaryDirectory() as mod, contextlib.redirect_stdout(io.StringIO()):
            spec.loader.exec_module(dc)
            dc.hashes=lambda *a,**k:{'detectors_hash':AnalysisOptions().analysis_profile,'classifier_hash':'c','analysis_hash':'a','mesh_hash':'m'}
            calls=[]
            def runner(m,mode,automatic_proposal=False):
                calls.append((dc.FORCE,automatic_proposal,AnalysisOptions().analysis_profile))
                return dict(parts=[['body','skin',0,100,100,'torso']],cfg={'skin':['body'],'anatomy':['body']},landmarks={},natural={},draw_meta={},role_evidence={},ready=True,subparts={},split_parents=[],full_body={},ini='mod.ini',warnings=[])
            ini=lambda m:'mod.ini'
            r=dc.diagnose(mod,runner,ini,force=True,automatic_proposal=False)
            self.assertNotIn('_proposal',r);self.assertEqual(calls[-1],(True,False,'production'))
            self.assertFalse(dc.FORCE)
            hit=dc.diagnose(mod,runner,ini);self.assertEqual(hit['_cache']['source'],'full_cache');self.assertEqual(len(calls),1)
            proposal=dc.diagnose(mod,runner,ini,force=True);self.assertIn('_proposal',proposal);self.assertEqual(calls[-1],(True,True,'production'))
            before=copy.deepcopy(store['thicc.json']);self.assertEqual(before,{'skin':['body'],'anatomy':['body']})
            opts=AnalysisOptions(analysis_profile='research')
            proposal=dc.diagnose(mod,runner,ini,force=True,options=opts)
            self.assertEqual(calls[-1],(True,True,'research'))
            dc.accept_proposal(mod,proposal,ini)
            self.assertNotIn('_proposal',proposal)
            self.assertEqual(AnalysisOptions().analysis_profile,'production')
            with patch.object(storage,'is_private',return_value=False):
                with self.assertRaises(ValueError):dc.diagnose(mod,runner,ini,options=opts)
            def fail(*a,**k):raise RuntimeError('failure')
            with self.assertRaises(RuntimeError):dc.diagnose(mod,fail,ini,force=True,automatic_proposal=False)
            self.assertFalse(dc.FORCE)

if __name__=='__main__':unittest.main()

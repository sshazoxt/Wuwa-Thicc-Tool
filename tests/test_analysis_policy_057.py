"""Isolated unit tests for the 057 contract; no real mod is required."""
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
        spec=importlib.util.spec_from_file_location('_test_dc057',path);dc=importlib.util.module_from_spec(spec)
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

            # Normal Analyze after a morphology-only change stays a cache hit.
            store['thicc.json']={'skin':['body'],'anatomy':['body']}
            dc.diagnose(mod,runner,ini,force=True,automatic_proposal=False)
            count=len(calls)
            store['thicc.json']['amounts']={'hips':1.8}
            store['thicc.json']['morphology_engine']='Direct Section'
            store['thicc.json']['labels']={'body':'Body'}
            hit=dc.diagnose(mod,runner,ini)
            self.assertEqual(hit['_cache']['source'],'full_cache')
            self.assertEqual(len(calls),count)
            self.assertEqual(hit['cfg']['amounts'],{'hips':1.8})

            # Each anatomical setting is independently invalidating; normal
            # Analyze must invoke Force + Preserve and retain saved settings.
            for name,value in [('skin',['body','leg']),('freeze',['hair']),
                               ('move',['shirt']),('anatomy',['body','leg']),
                               ('virtual_subparts',{'body':{'island':{'role':'skin','anatomy':True}}}),
                               ('landmarks',{'waist':71.0})]:
                store['thicc.json'][name]=value
                expected=copy.deepcopy(store['thicc.json']); count=len(calls)
                res=dc.diagnose(mod,runner,ini)
                self.assertEqual(len(calls),count+1,name)
                self.assertEqual(calls[-1],(True,False,'production'),name)
                self.assertNotIn('_proposal',res)
                self.assertEqual(store['thicc.json'],expected)
                self.assertEqual(dc.diagnose(mod,runner,ini)['_cache']['source'],'full_cache')
                self.assertEqual(len(calls),count+1)

            # First Analyze / Reset Automatic on a production mod publishes
            # initial roles and keys together; another Analyze is a hit.
            with patch.object(storage,'is_private',return_value=False):
                store.clear()
                res=dc.diagnose(mod,runner,ini)
                self.assertEqual(calls[-1],(True,True,'production'))
                self.assertNotIn('_proposal',res)
                self.assertEqual(store['thicc.json']['skin'],['body'])
                count=len(calls)
                self.assertEqual(dc.diagnose(mod,runner,ini)['_cache']['source'],'full_cache')
                self.assertEqual(len(calls),count)
                # Existing manual settings must survive a missing snapshot.
                store.pop('thicc_analysis_cache.json')
                before=copy.deepcopy(store['thicc.json'])
                res=dc.diagnose(mod,runner,ini)
                self.assertEqual(calls[-1],(True,False,'production'))
                self.assertEqual(store['thicc.json'],before)
                # An explicit Preserve request is never upgraded to Automatic.
                store.clear()
                dc.diagnose(mod,runner,ini,automatic_proposal=False)
                self.assertEqual(calls[-1],(True,False,'production'))
                self.assertNotIn('thicc.json',store)
                # An incomplete initial proposal cannot publish settings.
                store.clear()
                def incomplete(*a,**k):
                    result=runner(*a,**k);result['ready']=False;return result
                res=dc.diagnose(mod,incomplete,ini)
                self.assertFalse(res['ready'])
                self.assertNotIn('_proposal',res)
                self.assertNotIn('thicc.json',store)
                self.assertNotIn('thicc_analysis_cache.json',store)
            self.assertFalse(dc.FORCE)

if __name__=='__main__':unittest.main()

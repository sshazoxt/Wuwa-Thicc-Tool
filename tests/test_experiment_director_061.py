"""061: director routing, scoped options and exact settings restoration."""
import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
import cache_storage as storage
import experiment_cache as ec
import experiment_analysis as da
import experiment_worker as worker
from experiment_runner import experiment_tooltip
from analysis_context import AnalysisOptions


class Director(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name); self.src=self.root/'source'; self.src.mkdir()
        (self.src/'Meshes').mkdir(); (self.src/'Meshes'/'Position.buf').write_bytes(b'original')
        (self.src/'mod.ini').write_text('ini'); (self.src/'thicc.json').write_text('{"skin": ["body"]}\n')
        self._patch_root()
        self.snapshot=self.root/'snapshot'; worker.prepare_snapshot(self.src,self.snapshot)
        self.path=self.snapshot/'thicc.json'; self.before=self.path.read_bytes(); self.calls=[]
        def diagnose(mod,run,find_ini,**kwargs):
            self.calls.append((mod,kwargs,AnalysisOptions(),ec.active(mod)))
            result={'ready':True,'cfg':{'skin':['body']},'_cache':{'source':'real','seconds':0.1}}
            if kwargs['automatic_proposal']: result['_proposal']={'cacheable':True}
            return result
        def accept(mod,result,find_ini):
            storage.write_section(mod,'thicc.json',{'skin':['automatic']});result.pop('_proposal')
        self.dc=types.SimpleNamespace(diagnose=diagnose,accept_proposal=accept)
        self.te=types.SimpleNamespace(run=lambda *a:None,find_ini=lambda m:str(Path(m)/'mod.ini'))
        p=patch.dict(sys.modules,{'detection_cache':self.dc,'thicc_edit':self.te});p.start();self.addCleanup(p.stop)

    def _patch_root(self):
        p=patch.object(storage,'CACHE_ROOT',self.root/'cache');p.start();self.addCleanup(p.stop)

    def test_metadata(self):
        self.assertIsNone(da.policy_from_metadata({}))
        p=da.policy_from_metadata({'analysis':{'debug':True}})
        self.assertEqual((p.options.analysis_profile,p.options.effective_detection_mode),('research','full'))
        for raw in ({'debug':'false'},{'profile':'bad'},{'persistent_cache':1},{'action':'bad'},{'wardrobe_policy':'automatic'},{'extra':1}):
            with self.assertRaises(ValueError):da.policy_from_metadata({'analysis':raw})
        with self.assertRaises(ValueError):da.policy_from_metadata({'analysis':{},'writes':True})

    def test_force_automatic_private_and_restore(self):
        policy=da.ExperimentAnalysis(action='force',wardrobe_policy='automatic',debug=True)
        with da.directed_analysis(self.snapshot,policy):
            self.assertTrue(ec.active(self.snapshot));self.assertEqual(da.current_policy(),policy)
            self.assertEqual(storage.read_section(self.snapshot,'thicc.json'),{'skin':['automatic']})
            self.assertNotIn('_proposal',da.analysis_result());self.assertTrue(self.calls[0][1]['force'])
            self.assertTrue(self.calls[0][1]['automatic_proposal']);self.assertEqual(AnalysisOptions().effective_detection_mode,'full')
        self.assertEqual(self.path.read_bytes(),self.before);self.assertFalse(ec.active(self.snapshot))
        self.assertEqual(AnalysisOptions().analysis_profile,'production');self.assertFalse((storage.CACHE_ROOT/'mods').exists())
        with self.assertRaises(RuntimeError):da.current_policy()

    def test_preserve_without_persistent_and_exception(self):
        p=da.ExperimentAnalysis(profile='research',persistent_cache=False)
        with self.assertRaisesRegex(RuntimeError,'test failure'):
            with da.directed_analysis(self.snapshot,p):
                self.assertFalse(ec.active(self.snapshot));self.assertFalse(self.calls[0][1]['automatic_proposal']);self.assertFalse(self.calls[0][1]['force'])
                storage.write_section(self.snapshot,'thicc.json',{'skin':['temporary']});raise RuntimeError('test failure')
        self.assertEqual(self.path.read_bytes(),self.before)
        with self.assertRaises(ValueError):
            with da.directed_analysis(self.src,p):pass

    def test_worker_real_literal_metadata_and_legacy(self):
        script=self.root/'script.py'; script.write_text("EXPERIMENT_INFO={'analysis':{'profile':'research'},'writes':False}\nfrom experiment_analysis import analysis_result\nfrom analysis_context import AnalysisOptions\nassert analysis_result()['ready']\nassert AnalysisOptions().analysis_profile=='research'\n",encoding='utf8')
        self.assertIn('research / analyze / fast',experiment_tooltip(script))
        with patch.dict(os.environ,{'THICC_EXPERIMENT_MODE':'legacy','THICC_EXPERIMENT_OUTPUT':'','THICC_EXPERIMENT_STEM':''}),patch.object(sys,'argv',list(sys.argv)),patch.object(sys,'path',list(sys.path)):
            worker.execute_script(script,mod=self.snapshot)
            self.assertEqual(len(self.calls),1)
            script.write_text("from analysis_context import AnalysisOptions\nassert AnalysisOptions().analysis_profile=='production'\n",encoding='utf8')
            worker.execute_script(script,mod=self.snapshot)
            self.assertEqual(len(self.calls),1)
        self.assertFalse(ec.active(self.snapshot));self.assertEqual(self.path.read_bytes(),self.before)

    def test_failed_preflight_never_runs_script(self):
        self.dc.diagnose=lambda *a,**kw:{'ready':False,'warnings':['invalid']}
        with self.assertRaisesRegex(RuntimeError,'not ready'):
            with da.directed_analysis(self.snapshot,da.ExperimentAnalysis()):self.fail('Script ran despite failure')
        self.assertFalse(ec.active(self.snapshot));self.assertEqual(self.path.read_bytes(),self.before)

if __name__=='__main__':unittest.main()

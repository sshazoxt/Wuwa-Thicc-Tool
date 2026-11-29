"""Run from repository root: python -m unittest discover -s tests -p test_detection_047A.py"""
import itertools
import sys
import unittest
from unittest.mock import Mock, patch
import numpy as np
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
from detection002.fusion import (classify_part, guaranteed_classification, score_interval, WEIGHTS,
    attach_arf_evidence, deferred_veto, DeferredARFEvidence, topology_veto)
from detection_cache import plain
from analysis_context import AnalysisOptions

class ProgressiveDetection(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(AnalysisOptions(detection_mode='fast').effective_detection_mode,'fast')
        self.assertEqual(AnalysisOptions(detection_mode='full').effective_detection_mode,'full')
        self.assertEqual(AnalysisOptions(debug=True,detection_mode='fast').effective_detection_mode,'full')
        with self.assertRaises(ValueError): AnalysisOptions(detection_mode='invalid')

    def test_77(self):
        e=dict(surface=1,stickman=1,welded=1)
        p=set(WEIGHTS)-set(e)
        self.assertEqual(score_interval(e,p),(65.,93.))
        self.assertEqual(guaranteed_classification(3,e,p),('skin','strong'))

    def test_exhaustive_discrete_votes(self):
        values=dict(surface=[None,-1,0,.25,1],stickman=[None,0,1],welded=[None,-.5,.25,.75,1],shape=[None,-.5,0,.5],height=[0,1],naming=[-1,0,1],topology=[None,-1,0],vertices=[0,1])
        order=['height','naming','vertices','surface','welded','stickman','topology','shape']
        for v in itertools.product(*(values[k] for k in order)):
            complete=dict(zip(order,v)); expected=classify_part(3,complete)
            for i in range(3,len(order)):
                e={k:complete[k] for k in order[:i]}; p=set(order[i:])
                result=guaranteed_classification(3,e,p)
                if result is not None:
                    self.assertEqual(result,(expected['role'],expected['strength']))
                    lo,hi=score_interval(e,p)
                    self.assertLessEqual(lo,expected['score']+1e-9)
                    self.assertGreaterEqual(hi,expected['score']-1e-9)
                    break

class DeferredVetoTests(unittest.TestCase):
    def record(self, **changes):
        r=dict(role='unresolved',early_exit=True,contributions={'naming':5.},raw_skin=True,
               vertices=200,skipped_detectors=['topology','shape'],score=None,
               partial_score=12.,score_bounds=[5.,16.],welded_islands=1,welded_dominant_fraction=.95)
        r.update(changes)
        return r

    def test_no_work_until_arf_reads_veto(self):
        context=Mock(); on_error=Mock(); P=np.zeros((200,3))
        parts={'body':self.record()}
        with patch('detection002.fusion.deferred_veto',return_value=(True,['topology'])) as compute:
            attach_arf_evidence(parts,P,context,on_error)
            r=parts['body']; self.assertIsInstance(r,DeferredARFEvidence)
            self.assertEqual(r['role'],'unresolved')
            self.assertEqual(r.get('contributions')['naming'],5.)
            snapshot=plain(parts); self.assertTrue(snapshot['body']['arf_veto_deferred'])
            compute.assert_not_called(); context.part.assert_not_called()
            self.assertTrue(r.get('veto_auto_skin',False))
            self.assertTrue(r.get('veto_auto_skin',False))
            compute.assert_called_once(); on_error.assert_not_called()
            self.assertEqual(r['arf_deferred_detectors'],['topology'])
            self.assertFalse(r['arf_veto_deferred']); self.assertIsNone(r['score'])
            self.assertEqual(r['skipped_detectors'],['topology','shape'])

    def test_cache_hit_reattaches(self):
        context=Mock(); P=np.zeros((200,3)); on_error=Mock()
        with patch('detection002.fusion.deferred_veto',return_value=(False,['topology'])) as compute:
            parts=attach_arf_evidence({'body':self.record()},P,context,on_error)
            snapshot=plain(parts)
            parts2=attach_arf_evidence(snapshot,P,context,on_error)
            compute.assert_not_called()
            self.assertFalse(parts2['body'].get('veto_auto_skin',False))
            compute.assert_called_once()

    def test_only_eligible_records_are_deferred(self):
        parts={'skin':self.record(role='skin'), 'garment':self.record(role='garment'),
               'not_raw':self.record(raw_skin=False), 'tiny':self.record(vertices=19),
               'not_named':self.record(contributions={'naming':0}),
               'done':self.record(skipped_detectors=['shape'],veto_auto_skin=True)}
        attach_arf_evidence(parts,np.zeros((200,3)),Mock(),Mock())
        self.assertTrue(all(type(x) is dict for x in parts.values()))
        self.assertTrue(parts['done']['veto_auto_skin'])

    def test_deferred_veto_reuses_welded(self):
        part=Mock(); part.triangles=np.zeros((100,3),dtype=int)
        with patch('detection002.fusion._island_evidence',return_value=(12,.3)), \
             patch('detection002.fusion.welded_island_evidence') as weld:
            self.assertEqual(deferred_veto(None,part,'Body',self.record()),(False,['topology']))
            self.assertEqual(deferred_veto(None,part,'Leg',self.record()),(True,['topology']))
            weld.assert_not_called()

    def test_deferred_veto_welds_only_if_fragmented(self):
        part=Mock(); part.triangles=np.zeros((100,3),dtype=int)
        r=self.record(); del r['welded_islands']; del r['welded_dominant_fraction']
        with patch('detection002.fusion._island_evidence',return_value=(1,1.)), \
             patch('detection002.fusion.welded_island_evidence') as weld:
            self.assertEqual(deferred_veto(None,part,'Leg',r),(False,['topology']))
            weld.assert_not_called()
        with patch('detection002.fusion._island_evidence',return_value=(12,.3)), \
             patch('detection002.fusion.welded_island_evidence',return_value=(1,.95)) as weld:
            self.assertEqual(deferred_veto(None,part,'Body',r),(False,['topology','welded']))
            weld.assert_called_once()

    def test_detector_error_is_conservative(self):
        on_error=Mock(); parts={'body':self.record()}
        with patch('detection002.fusion.deferred_veto',side_effect=ValueError('failure')):
            attach_arf_evidence(parts,None,Mock(),on_error)
            self.assertTrue(parts['body'].get('veto_auto_skin',False))
            on_error.assert_called_once()

class GuiEvidencePresentation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import ast
        path=Path(__file__).resolve().parents[1]/'thicc_tool'/'thicc_tool_gui.pyw'
        tree=ast.parse(path.read_text(encoding='utf-8'))
        names={'detection_score_text','detection_proposal_rows'}
        module=ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[])
        cls.helpers={}
        exec(compile(module,str(path),'exec'),cls.helpers)

    def test_fast_skin_score(self):
        ev=dict(role='skin',early_exit=True,score=None,partial_score=89.,score_bounds=[82.,93.],coverage=.89)
        display=self.helpers['detection_score_text'](ev)
        self.assertIn('Early Exit',display)
        self.assertIn('Accumulated: +89.0 / 100',display)
        self.assertIn('Final range: +82.0 to +93.0',display)
        self.assertIn('Coverage: 89%',display)
        self.assertIsNone(ev['score'])

    def test_full_fixed_and_missing_score(self):
        fn=self.helpers['detection_score_text']
        self.assertEqual(fn(dict(score=90.,coverage=1.)), 'Score: +90.0 / 100 | Coverage: 100%')
        self.assertEqual(fn(dict(fixed=True,score=None,coverage=None)), 'Fixed component rule')
        self.assertEqual(fn(dict(score=None,coverage=0.)), 'Score unavailable | Coverage: 0%')

    def test_unchanged_skin_in_proposal(self):
        res=dict(parts=[('Body A','skin'),('Body B','skin'),('Dress','garment')],cfg=dict(anatomy=['Body A','Body B']))
        changes=[('Dress','frozen','garment','No','No','Weighted / automatic'),('Body B','garment','skin','No','Yes','Weighted / automatic')]
        rows=self.helpers['detection_proposal_rows'](changes,res)
        self.assertEqual([r[0] for r in rows],['Body B','Body A','Dress'])
        self.assertEqual([r[-1] for r in rows],['Changed','Unchanged','Changed'])
        self.assertEqual(len(changes),2)
        self.assertEqual(rows[1][1:5],('skin','skin','Yes','Yes'))

if __name__=='__main__': unittest.main()

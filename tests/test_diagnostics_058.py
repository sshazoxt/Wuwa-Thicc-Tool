"""Synthetic equivalence tests for diagnostic-only branches, no mod required."""
import contextlib
import io
import sys
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
from analysis_context import AnalysisOptions, analysis_options
import skeleton
from detection002 import skeleton as detection_skeleton
from detection002 import legacy_geometry

class Diagnostics(unittest.TestCase):
    def evaluate(self, f, profile, *args, **kw):
        log=io.StringIO()
        with analysis_options(AnalysisOptions(analysis_profile=profile)), contextlib.redirect_stdout(log):
            result=f(*args,**kw)
        return result,log.getvalue()
    def test_skeleton_profiles(self):
        centers=np.array([[0,0,55],[10,0,25],[12,0,5],[-10,0,25],[-12,0,5],[0,0,70],[30,0,65],[-30,0,65],[0,0,95]],float)
        edges=[(0,1),(1,2),(0,3),(3,4),(0,5),(5,6),(5,7),(5,8)]
        P=np.array([centers[a]*.5+centers[b]*.5 for a,b in edges for _ in range(20)])
        bi=np.array([[a,b] for a,b in edges for _ in range(20)])
        bw=np.full(bi.shape,.5)
        for module in (skeleton,detection_skeleton):
            a,la=self.evaluate(module.label_bones,'production',P,bi,bw,100.)
            b,lb=self.evaluate(module.label_bones,'research',P,bi,bw,100.)
            self.assertEqual(a[0],b[0]); self.assertTrue(a[0]); self.assertEqual(a[1].keys(),b[1].keys())
            for k in a[1]:
                if isinstance(a[1][k],np.ndarray): np.testing.assert_array_equal(a[1][k],b[1][k])
                else: self.assertEqual(a[1][k],b[1][k])
            for marker in ('MESH SKELETON CONNECTIVITY','HEAD PATH DIAGNOSTIC','CLASSIFICATION PROVENANCE'):
                self.assertNotIn(marker,la); self.assertIn(marker,lb)
    def test_coordinate_report(self):
        # Invalid geometry deliberately reaches the same validation error in both profiles.
        P=np.array([[10,0,40],[11,0,50],[12,1,60]],float); skin=np.arange(3); tri=np.array([[0,1,2]])
        for profile in ('production','research'):
            log=io.StringIO()
            with analysis_options(AnalysisOptions(analysis_profile=profile)),contextlib.redirect_stdout(log):
                with self.assertRaisesRegex(ValueError,'No skin vertices'): legacy_geometry.measure(P,skin,100.,tri)
            self.assertEqual('COORDINATE DIAGNOSTIC' in log.getvalue(),profile=='research')

if __name__=='__main__': unittest.main()

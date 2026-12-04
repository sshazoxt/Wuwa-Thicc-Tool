"""Synthetic partition, selection and fallback tests; no real mod files needed.
Run from root: python -m unittest discover -s tests -p test_island_recovery_070.py
Surface and skeleton outcomes are mocked where noted. This is not an A/B mod test.
"""
import contextlib
import io
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
import island_recovery as ir
import virtual_subparts as vs


def coverage(P, ids, lo, hi):
    # Exact ARF Z-band definition as seen in the 067 base. Kept as a test
    # fixture so these unit tests also run without the rest of the repository.
    out = {}
    h = hi - lo
    for name, a, b in [('feet', 0, .14), ('calves', .14, .32),
                       ('thighs', .32, .49), ('pelvis', .49, .60), ('waist', .60, .72)]:
        pts = P[ids]
        q = pts[(pts[:, 2] >= lo+a*h) & (pts[:, 2] < lo+b*h)] if h > 0 else pts[:0]
        out[name] = bool(len(q) >= 20 and (name not in ('feet', 'calves', 'thighs') or
                                         ((q[:, 0] < 0).sum() >= 10 and (q[:, 0] > 0).sum() >= 10)))
    return out


def fixture(complete=False, ambiguous=False):
    """Independent ring meshes with matched boundary, and distant accessories."""
    points = []
    def tube(zs, x=0., y=0., radius=6.):
        start = len(points)
        angles = (np.arange(32) + .5) * 2*np.pi/32
        for z in zs:
            points.extend(zip(x+radius*np.cos(angles), y+radius*np.sin(angles), np.full(32, z)))
        triangles = []
        for j in range(len(zs)-1):
            for k in range(32):
                a = start+j*32+k; b = start+j*32+(k+1)%32
                c = a+32; d = b+32
                triangles.extend(((a,b,c),(b,d,c)))
        return np.asarray(triangles, dtype=np.int64)
    face = tube([96.,100.], radius=3.)
    lower = tube(np.linspace(0., 73. if complete else 55., 24))
    body = tube(np.linspace(55., 94., 20))
    misc = tube([90.,92.], x=18., radius=1.)
    if ambiguous:
        other = tube(np.linspace(55.,94.,20), radius=6.1)
        body = np.concatenate([body, other])
    faces = {'Component 2.001':face,'Component 4_Legs':lower,
             'Component 3_TopBody':np.concatenate([body,misc])}
    P = np.asarray(points, dtype=np.float64)
    bi = np.zeros((len(P), 1), dtype=np.int64)
    bw = np.ones((len(P), 1), dtype=np.float64)
    comp = {k:int(k.split()[1][0]) for k in faces}
    roles = {k:('frozen' if comp[k]==2 else 'skin' if comp[k]==4 else 'garment') for k in faces}
    anatomy = [k for k in faces if comp[k] in (2,4)]
    return P,faces,comp,roles,anatomy,bi,bw


def measure(P, ids, H, tri):
    return dict(ankle=8., knee=32., crotch=50., waist=68.)


class RecoveryTests(unittest.TestCase):
    def run_plan(self, *, complete=False, ambiguous=False, cfg=None, unified=True,
                 surface=('skin candidate',3.75,0.), bad_bones=False, arm_failure=False):
        P,faces,comp,roles,anatomy,bi,bw=fixture(complete, ambiguous)
        if bad_bones:
            bi[np.unique(faces['Component 3_TopBody'])]=9
        with contextlib.redirect_stdout(io.StringIO()), \
             patch.object(vs,'central_islands',return_value=[]), \
             patch.object(ir,'_coverage',side_effect=coverage), \
             patch.object(ir,'_body_name_allowed',return_value=True), \
             patch.object(ir,'_surface',return_value=surface) as detector, \
             patch.object(ir,'_recover_arms',side_effect=RuntimeError('arm failure') if arm_failure else None,return_value=[]) as arms, \
             patch.object(vs,'partition',wraps=vs.partition) as partition:
            out=vs.plan(P,faces,comp,roles,anatomy,list(faces),cfg or {},bi,bw,unified,measure)
            return out,faces,detector.call_count,arms.call_count,partition.call_count

    def test_unique_core_only(self):
        out,faces,calls,arms,partitions=self.run_plan()
        n='Component 3_TopBody'
        self.assertEqual(calls,1)
        self.assertEqual(partitions,1)
        self.assertEqual(len(out['policies'][n]),2)
        self.assertEqual([s['role'] for s in out['children'][n]],['skin','garment'])
        self.assertTrue(out['children'][n][0]['anatomy'])
        self.assertFalse(out['children'][n][1]['anatomy'])
        self.assertEqual(out['roles']['Component 4_Legs'],'skin')

    def test_partition_exact_triangles(self):
        out,faces,*_=self.run_plan()
        n='Component 3_TopBody'
        actual=np.concatenate([v for k,v in out['faces'].items() if out['parent'][k]==n])
        self.assertEqual(sorted(map(tuple,actual)),sorted(map(tuple,faces[n])))

    def test_complete_skips_expensive_work(self):
        out,_,calls,arms,partitions=self.run_plan(complete=True)
        self.assertFalse(out['policies']);self.assertEqual((calls,arms,partitions),(0,0,1))

    def test_parent_override_protected(self):
        out,_,calls,arms,_=self.run_plan(cfg={'move':['Component 3_TopBody']})
        self.assertFalse(out['policies']);self.assertEqual((calls,arms),(0,0))

    def test_saved_island_override_protected(self):
        P,faces,comp,*_=fixture()
        n='Component 3_TopBody';t=vs.partition(P,faces,comp)[n][0];key=vs.identity(n,1,P,t)
        cfg={'virtual_subparts':{n:{key:dict(role='garment',anatomy=False)}}}
        out,_,calls,arms,_=self.run_plan(cfg=cfg)
        self.assertEqual(out['roles'][key],'garment');self.assertEqual((calls,arms),(0,0))

    def test_local_namespace_never_compared(self):
        out,_,calls,arms,_=self.run_plan(unified=False)
        self.assertFalse(out['policies']);self.assertEqual((calls,arms),(0,0))

    def test_bone_seam_mismatch(self):
        out,_,calls,arms,_=self.run_plan(bad_bones=True)
        self.assertFalse(out['policies']);self.assertEqual((calls,arms),(0,0))

    def test_unresolved_surface_not_promoted(self):
        out,_,calls,arms,_=self.run_plan(surface=('unresolved',.75,0.))
        self.assertFalse(out['policies']);self.assertEqual((calls,arms),(1,0))

    def test_multiple_verified_candidates_no_tie_break(self):
        out,_,calls,arms,_=self.run_plan(ambiguous=True)
        self.assertFalse(out['policies']);self.assertEqual((calls,arms),(2,0))

    def test_optional_arm_failure_does_not_discard_core(self):
        out,_,calls,arms,_=self.run_plan(arm_failure=True)
        self.assertIn('Component 3_TopBody',out['policies']);self.assertEqual((calls,arms),(1,1))

    def test_arm_apply_is_anatomy_only(self):
        P,faces,comp,roles,anatomy,bi,bw=fixture(); n='Component 3_TopBody'
        with contextlib.redirect_stdout(io.StringIO()),patch.object(vs,'central_islands',return_value=[]),patch.object(ir,'recover',side_effect=lambda *a:a[-1]):
            base=vs.plan(P,faces,comp,roles,anatomy,list(faces),{},bi,bw,True,measure)
        new=ir._apply(base,vs.partition(P,faces,comp),{n:{1:'arm'}})
        k=new['children'][n][0]['id']
        self.assertEqual(new['roles'][k],'garment');self.assertIn(k,new['anatomy']);self.assertIn(k,new['arms']);self.assertNotIn(k,new['reference'])
        self.assertIn(n,base['faces']);self.assertFalse(base['policies'])


if __name__=='__main__':
    unittest.main()

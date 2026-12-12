"""02J-C: state union, eligibility, session reuse and actual engine boundary."""
import contextlib
import copy
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
import wwmi_unified_body as u
import wwmi_body_output as output
import morphology_context as mc
import thicc_edit as te
import cache_storage as storage
import morphology_library as lib
import test_body_output_02j as fixtures
from test_minimal_context_059 import fixture


def ctx(n,faces,skin_core=None):
    f=fixture(stickman=False,available=False)
    f.update(N=n,DRAWS={'body':(0,int(faces.size))},tris=lambda name:faces,
             skin_v=np.unique(faces),skin_core=np.unique(faces) if skin_core is None else skin_core,
             skin_tri=faces,armw=np.zeros(n),L=dict(te.REF,hip_z=80.,apex_y=-13.),H=150.,natural={})
    return mc._unpack(*mc._pack(f),n)


def state(mapping,c):
    n=len(mapping)
    return np.array(mapping),c,u._role_mask(c,n),np.zeros((n,8),dtype='<u2'),np.zeros((n,8),dtype='u1')


class UnifiedTests(unittest.TestCase):
    def test_union_deduplicates_shared_and_retains_exclusive(self):
        a=ctx(6,np.array([[0,1,2],[3,4,5]]),np.arange(3)); b=ctx(6,np.array([[2,0,1],[3,4,5]]),np.arange(3))
        p=np.arange(27,dtype='<f4').reshape(9,3)
        states={'a':state(np.arange(6),a),'b':state([0,1,2,6,7,8],b)}
        u._report_shared(states)
        c,faces,used=u._union_context(states,p,'a')
        np.testing.assert_array_equal(faces,[[0,1,2],[3,4,5],[6,7,8]])
        np.testing.assert_array_equal(c['skin_core'],np.arange(3))
        self.assertEqual(len(c['morphology_refs']),1);self.assertTrue(used.all())
        self.assertEqual(len(c['skin']),2)
    def test_accessory_only_shared_and_different_bones_are_not_vetoes(self):
        c=ctx(6,np.array([[0,1,2],[3,4,5]]),np.arange(3))
        p=np.zeros((9,3),dtype='<f4'); a=state(np.arange(6),c)
        b=state([6,7,8,3,4,5],c); b[3][0,0]=1
        u._report_shared({'a':a,'b':b})
        result,faces,_=u._union_context({'a':a,'b':b},p,'a')
        self.assertEqual(len(faces),3)
        np.testing.assert_array_equal(result['skin_core'],[0,1,2,6,7,8])

    def test_different_geometry_and_landmarks_not_vetoes(self):
        a=ctx(6,np.array([[0,1,2],[3,4,5]]));b=copy.deepcopy(a)
        p=np.zeros((9,3),dtype='<f4');p[6:]=100
        b['landmarks']['waist']+=10
        sa,sb=state(np.arange(6),a),state([0,1,2,6,7,8],b)
        result,faces,_=u._union_context({'a':sa,'b':sb},p,'a')
        self.assertEqual(result['landmarks'],a['landmarks'])
        self.assertEqual(len(faces),3)
    def test_private_binding_scoped(self):
        with tempfile.TemporaryDirectory() as tmp:
            model=storage.mark_private(Path(tmp)/'model');c=ctx(3,np.array([[0,1,2]]))
            with mc.virtual_input(model,c):
                self.assertIs(mc.load(model,{},3),c)
                with self.assertRaisesRegex(ValueError,'vertex count'):mc.load(model,{},4)
            self.assertIsNone(mc.load(model,{},3))
    def test_real_engine_without_detector(self):
        with np.load(Path(__file__).parent/'fixtures/morphology_021.npz') as z:
            p=z['P'].astype('<f4');t=z['T']
        c=ctx(len(p),t);v=np.zeros((len(p),8),dtype='i1');v[:,0]=127;v[:,5]=127
        cfg=dict(te.DEFAULT_CFG,amounts=dict(hips=.1,butt=.1,thighs=.1,calves=.1),surface_rounding=False,legacy_hip_repair=False)
        for engine in ('Legacy','Direct Section'):
            with self.subTest(engine=engine),patch('detection_cache.detection',side_effect=AssertionError('detector called')),contextlib.redirect_stdout(io.StringIO()):
                r=u._execute(c,t,p,v,dict(cfg,morphology_engine=engine))
            self.assertEqual(r['preview_positions'].shape,p.shape);self.assertTrue(np.isfinite(r['preview_positions']).all());self.assertTrue(np.any(r['preview_positions']!=p))
            np.testing.assert_array_equal(r['generated_vectors'],v)
    def test_preview_apply_reuse_and_switch_state(self):
        # Reuse existing end-to-end installation fixture, but supply accepted
        # production context + verified bone evidence instead of its local-only data.
        case=fixtures.BodyOutputTests('test_preview_apply_restore');case.setUp();self.addCleanup(case.doCleanups)
        c=ctx(3,np.array([[0,1,2]]))
        def execute(c,t,p,v,cfg):return {'preview_positions':p+.25,'generated_vectors':v.copy()}
        with patch.object(output,'accepted',side_effect=case.accepted),patch.object(u,'_context',return_value=c),patch.object(u,'_execute',side_effect=execute) as engine,patch.object(output,'plan_geometry',side_effect=AssertionError('preflight called')):
            lib._SESSION_RESULTS.clear();self.addCleanup(lib._SESSION_RESULTS.clear)
            p=output.run(case.root,case.keys['A'],'dry',case.params)
            self.assertEqual(engine.call_count,1);self.assertEqual(case.snapshot(),case.before)
            a=output.run(case.root,case.keys['B'],'write',case.params)
            self.assertEqual(engine.call_count,1);self.assertEqual(a['changed'],1)
            np.testing.assert_array_equal(a['positions'],p['positions'])
            self.assertEqual((case.root/'Shared/Position.buf.orig').read_bytes(),case.before['Shared/Position.buf'])
            # Changing accepted numerical context invalidates every group slice.
            c['height']+=1
            output.run(case.root,case.keys['A'],'dry',case.params)
            self.assertEqual(engine.call_count,2)

if __name__=='__main__': unittest.main()

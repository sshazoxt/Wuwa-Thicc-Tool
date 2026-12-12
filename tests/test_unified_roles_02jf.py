"""02J-F: role differences are not anatomical vetoes; frozen masks survive."""
import contextlib
import copy
import io
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from test_unified_body_02jc import ctx, state, u, output, te, lib, fixtures


def partition(n, groups, core, reference='body'):
    """Construct accepted context leaves with independent roles and a core."""
    body=groups[reference][1]
    c=ctx(n,body,np.asarray(core,dtype=np.int64))
    c.update(names=list(groups),faces={},draws={},child_parent={},skin=[],garments=[],frozen=[],auto_frozen=[])
    offset=0
    for name,(role,faces) in groups.items():
        faces=np.asarray(faces,dtype=np.int64).reshape(-1,3)
        c['faces'][name]=faces; c['draws'][name]=[offset,int(faces.size)]; offset+=faces.size
        c['child_parent'][name]=name; c[role].append(name)
    c.update(morphology_refs=[reference],anatomy_names=[reference],effective_anatomy=[reference],skin_v=np.unique(body),skin_tri=body)
    c['reference']['active']=[reference]
    return c


def ids(c,group):
    return set(np.concatenate([c['faces'][n].ravel() for n in c[group]])) if c[group] else set()


class UnifiedRoleTests(unittest.TestCase):
    def pair(self):
        body=np.array([[0,1,2]]); accessory=np.array([[3,4,5]]); layer=np.array([[6,7,8]])
        a=partition(9,{'body':('skin',body),'ornament':('garments',accessory),'layer':('garments',layer)},[0,1,2])
        b=partition(9,{'body':('skin',body),'ornament':('frozen',accessory[:,[1,2,0]]),'layer':('skin',layer)},[0,1,2])
        return a,b,np.arange(27,dtype='<f4').reshape(-1,3)

    def test_role_differences_diagnosed_and_not_vetoed(self):
        a,b,p=self.pair(); sa,sb=state(np.arange(9),a),state(np.arange(9),b)
        with contextlib.redirect_stdout(io.StringIO()) as log: u._report_shared({'a':sa,'b':sb})
        self.assertIn('different roles=6',log.getvalue());self.assertIn('informational only',log.getvalue())
        sb[3][0,0]=1
        u._report_shared({'a':sa,'b':sb})

    def test_duplicate_roles_priority_and_original_context_unchanged(self):
        a,b,p=self.pair(); sig=[u._signature(a),u._signature(b)]
        states={'a':state(np.arange(9),a),'b':state(np.arange(9),b)}
        c,t,used=u._union_context(states,p,'a')
        self.assertEqual(len(t),3); self.assertEqual(ids(c,'frozen'),{3,4,5})
        self.assertEqual(ids(c,'skin'),{0,1,2,6,7,8}); self.assertEqual(ids(c,'garments'),set())
        self.assertTrue(used.all());self.assertEqual([u._signature(a),u._signature(b)],sig)
        np.testing.assert_array_equal(c['skin_core'],a['skin_core'])
        d,dt,_=u._union_context(dict(reversed(list(states.items()))),p,'a')
        self.assertEqual(u._signature(c),u._signature(d));np.testing.assert_array_equal(t,dt)

    def test_partial_duplicate_anchor_leaf_preserves_reference(self):
        body=np.array([[0,1,2],[3,4,5]]); a=partition(6,{'body':('skin',body)},[0,1,2])
        b=partition(6,{'body':('skin',body[:1]),'lock':('frozen',body[1:])},[0,1,2])
        c,t,_=u._union_context({'a':state(np.arange(6),a),'b':state(np.arange(6),b)},np.zeros((6,3)),'a')
        self.assertEqual(ids(c,'frozen'),{3,4,5}); self.assertEqual(len(t),2)
        self.assertEqual(set(c['morphology_refs']),set(c['reference']['active']))
        self.assertEqual(len(c['morphology_refs']),2)
        np.testing.assert_array_equal(c['skin_tri'],body)

    def test_different_triangles_keep_frozen_vertex_union(self):
        body=np.array([[0,1,2]]); a=partition(7,{'body':('skin',body),'layer':('garments',np.array([[2,3,4]]))},[0,1,2])
        b=partition(7,{'body':('skin',body),'lock':('frozen',np.array([[4,5,6]]))},[0,1,2])
        c,t,used=u._union_context({'a':state(np.arange(7),a),'b':state(np.arange(7),b)},np.zeros((7,3)),'a')
        self.assertEqual(ids(c,'frozen'),{4,5,6}); self.assertEqual(ids(c,'garments'),{2,3,4}); self.assertEqual(len(t),3); self.assertTrue(used.all())

    def test_geometry_and_landmark_differences_with_role_difference(self):
        a,b,p=self.pair();b['landmarks']['waist']+=10
        result,faces,_=u._union_context({'a':state(np.arange(9),a),'b':state(np.arange(9),b)},p,'a')
        self.assertEqual(result['landmarks'],a['landmarks']);self.assertEqual(len(faces),3)

    def test_actual_engines_frozen_positions_and_context_immutable(self):
        with np.load(Path(__file__).parent/'fixtures/morphology_021.npz') as z:
            p=z['P'].astype('<f4');t=z['T']
        # Choose a triangle away from the arm, in a region that normally moves.
        pick=int(np.argmin(abs(p[t,2].mean(1)-80.)))
        keep=np.ones(len(t),dtype=bool);keep[pick]=False
        a=ctx(len(p),t); b=partition(len(p),{'body':('skin',t[keep]),'lock':('frozen',t[~keep])},np.unique(t[keep]))
        sig=[u._signature(a),u._signature(b)]
        c,faces,_=u._union_context({'a':state(np.arange(len(p)),a),'b':state(np.arange(len(p)),b)},p,'a')
        v=np.zeros((len(p),8),dtype='i1');v[:,0]=127;v[:,5]=127
        cfg=dict(te.DEFAULT_CFG,amounts=dict(hips=.1,butt=.1,thighs=.1,calves=.1),surface_rounding=False,legacy_hip_repair=False)
        for engine in ('Legacy','Direct Section'):
            with self.subTest(engine=engine),patch('detection_cache.detection',side_effect=AssertionError('detector called')),contextlib.redirect_stdout(io.StringIO()):
                r=u._execute(c,faces,p,v,dict(cfg,morphology_engine=engine))
            pinned=np.unique(t[~keep]);np.testing.assert_array_equal(r['preview_positions'][pinned],p[pinned]);self.assertTrue(np.any(r['preview_positions']!=p));self.assertTrue(np.isfinite(r['preview_positions']).all())
        self.assertEqual([u._signature(a),u._signature(b)],sig)

    def test_preview_apply_reuse_with_role_difference(self):
        case=fixtures.BodyOutputTests('test_preview_apply_restore');case.setUp();self.addCleanup(case.doCleanups)
        f=np.array([[0,1,2]]); a=partition(3,{'body':('skin',f),'overlay':('garments',f)},[0,1,2]); b=ctx(3,f)
        def context(model,cfg,n):return a if cfg['skin']==['A'] else b
        def execute(c,t,p,v,cfg):
            self.assertEqual(len(t),1);self.assertEqual(ids(c,'skin'),{0,1,2});self.assertFalse(c['garments'])
            return {'preview_positions':p+.25,'generated_vectors':v.copy()}
        lib._SESSION_RESULTS.clear();self.addCleanup(lib._SESSION_RESULTS.clear)
        with patch.object(output,'accepted',side_effect=case.accepted),patch.object(u,'_context',side_effect=context),patch.object(u,'_execute',side_effect=execute) as engine,patch.object(output,'plan_geometry',side_effect=AssertionError('separate path called')):
            sig=[u._signature(a),u._signature(b)]
            p=output.run(case.root,case.keys['A'],'dry',case.params)
            self.assertEqual(case.snapshot(),case.before)
            q=output.run(case.root,case.keys['B'],'write',case.params)
            self.assertEqual(engine.call_count,1); self.assertEqual(q['changed'],1);np.testing.assert_array_equal(q['positions'],p['positions'])
            self.assertEqual([u._signature(a),u._signature(b)],sig)

if __name__=='__main__':unittest.main()

"""02J physical coordinator tests: use isolated source buffers, no game writes."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
import cache_storage as storage
import morphology_groups as mg
import wwmi_body_output as output
from wwmi_body_analysis import catalog, prepare_body, scope_for_model
from test_body_discovery_02c import mesh, block


class BodyOutputTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root=Path(tmp.name); self.root=root/'source'; self.root.mkdir()
        cm=patch.object(storage,'CACHE_ROOT',root/'cache'); cm.start(); self.addCleanup(cm.stop)
        mesh(self.root,'Shared'); mesh(self.root,'Private')
        for name,folder in [('A','Shared'),('B','Shared'),('C','Private')]:
            (self.root/name).mkdir(); (self.root/name/'mod.ini').write_text(block('Main','../'+folder))
        self.data=catalog(self.root); self.models={}; self.keys={}
        for b in self.data['inventory']['bodies']:
            name=b['ini'][0]; key=b['body_key']; self.keys[name]=key
            self.models[name]=prepare_body(self.data,key)[0]
            storage.write_section(self.models[name],'thicc.json',{'skin':[name],'amounts':{'hips':1}})
        self.params={'amounts':{'hips':1}}
        mg.load(self.root,self.data['inventory'],self.keys['A'],self.models['A'],{})
        self.before=self.snapshot()
        self.real_mobility=output._mobility
        protection=patch.object(output,'_mobility',side_effect=lambda model,cfg,original:np.ones(len(original)))
        protection.start(); self.addCleanup(protection.stop)
        # This coordinator fixture substitutes the numerical anatomy/engine.
        # Derive the new identity from the same mocked context, not a constant.
        def fingerprint(model,cfg,n):
            from test_unified_body_02jc import ctx,u
            from context_fingerprint import content_hash
            value=u._context(model,cfg,n)
            if value is None:
                tri=np.fromfile(Path(model)/'Meshes'/'Index.buf',dtype='<u4').reshape(-1,3)
                value=ctx(n,tri)
            return content_hash(value)
        fp=patch('context_fingerprint.accepted_fingerprint',side_effect=fingerprint)
        fp.start(); self.addCleanup(fp.stop)
    def snapshot(self):
        return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
    def accepted(self,model):
        return storage.read_section(model,'thicc.json',{})
    def generate(self,model,cfg,valid,retain_models=None):
        self.assertTrue(valid())
        mesh=Path(model)/'Meshes'; p=np.fromfile(mesh/'Position.buf',dtype='<f4'); p+=.25
        return {'Position.buf':p.tobytes(),'Vector.buf':(mesh/'Vector.buf').read_bytes()}
    def test_preview_apply_restore(self):
        from test_unified_body_02jc import ctx, u, lib
        lib._SESSION_RESULTS.clear(); self.addCleanup(lib._SESSION_RESULTS.clear)
        c=ctx(3,np.array([[0,1,2]]))
        def engine(ctx,index,p,v,cfg):return {'preview_positions':p+.25,'generated_vectors':v.copy()}
        with patch.object(output,'accepted',side_effect=self.accepted),patch.object(u,'_context',return_value=c),patch.object(u,'_execute',side_effect=engine) as generator:
            p=output.run(self.root,self.keys['A'],'dry',self.params)
            self.assertEqual(generator.call_count,1); self.assertEqual(p['bodies'],2)
            self.assertFalse(p['provisional']); self.assertEqual(self.snapshot(),self.before)
            a=output.run(self.root,self.keys['A'],'write',self.params)
            self.assertEqual(a['bodies'],2); self.assertEqual(a['physical'],2); self.assertEqual(a['changed'],1); self.assertEqual(a['warnings'],[])
            self.assertEqual(generator.call_count,1)
            self.assertEqual((self.root/'Shared/Position.buf.orig').read_bytes(),self.before['Shared/Position.buf'])
            self.assertEqual((self.root/'Private/Position.buf').read_bytes(),self.before['Private/Position.buf'])
            np.testing.assert_allclose(output.current_positions(self.models['B']),p['positions'])
            r=output.run(self.root,self.keys['B'],'restore',{})
            self.assertEqual(r['changed'],1); self.assertEqual(r['warnings'],[])
            self.assertEqual(generator.call_count,1)
            self.assertEqual((self.root/'Shared/Position.buf').read_bytes(),self.before['Shared/Position.buf'])

    def test_conflict_aborts_before_any_write(self):
        from wwmi_unified_body import UnifiedFailure
        with patch.object(output,'accepted',side_effect=self.accepted),patch('wwmi_unified_body.try_generate',side_effect=UnifiedFailure('cannot unify')),patch.object(output,'generate') as generate:
            result=output.run(self.root,self.keys['A'],'write',self.params)
            self.assertTrue(result['fallback_required']);self.assertEqual({k for k,_ in result['choices']},{self.keys['A'],self.keys['B']})
            generate.assert_not_called()
        self.assertEqual(self.snapshot(),self.before)
    def test_incomplete_sibling_blocks_apply_but_not_preview(self):
        def accepted(model):
            if scope_for_model(model)['body_key']==self.keys['B']:
                raise ValueError('Anatomy incomplete')
            return self.accepted(model)
        with patch.object(output,'accepted',side_effect=accepted),patch.object(output,'generate',side_effect=self.generate) as generator:
            preview=output.run(self.root,self.keys['A'],'dry',self.params)
            self.assertTrue(preview['provisional']); self.assertEqual(preview['bodies'],1)
            with self.assertRaisesRegex(ValueError,'Anatomy incomplete'):
                output.run(self.root,self.keys['A'],'write',self.params)
            self.assertEqual(generator.call_count,1)
            self.assertFalse(output.readiness(self.data)[self.keys['B']][0])
        self.assertEqual(self.snapshot(),self.before)
    def test_independent_body_only(self):
        with patch.object(output,'accepted',side_effect=self.accepted),patch.object(output,'generate',side_effect=self.generate):
            a=output.run(self.root,self.keys['C'],'write',self.params)
            self.assertEqual(a['bodies'],1); self.assertEqual(a['physical'],2)
            self.assertEqual((self.root/'Shared/Position.buf').read_bytes(),self.before['Shared/Position.buf'])
    def test_union_same_from_either_selected_body(self):
        from test_unified_body_02jc import ctx,u,lib
        lib._SESSION_RESULTS.clear();self.addCleanup(lib._SESSION_RESULTS.clear)
        c=ctx(3,np.array([[0,1,2]]))
        def engine(ctx,index,p,v,cfg):return {'preview_positions':p+.25,'generated_vectors':v.copy()}
        with patch.object(output,'accepted',side_effect=self.accepted),patch.object(u,'_context',return_value=c),patch.object(u,'_execute',side_effect=engine) as deform:
            a=output.run(self.root,self.keys['A'],'dry',self.params)
            b=output.run(self.root,self.keys['B'],'dry',self.params)
            self.assertEqual(self.snapshot(),self.before); self.assertEqual(deform.call_count,1)
            np.testing.assert_array_equal(a['positions'],b['positions'])
            output.run(self.root,self.keys['B'],'write',self.params)
            np.testing.assert_array_equal(output.current_positions(self.models['A']),a['positions'])

    def test_preview_apply_reuses_real_session_generation_lookup(self):
        import morphology_pipeline as te
        from morphology_library import _SESSION_RESULTS
        _SESSION_RESULTS.clear(); self.addCleanup(_SESSION_RESULTS.clear)
        def engine(model,mode,config_override):
            self.assertEqual(mode,'dry')
            data=self.generate(model,config_override,lambda:True)
            return {'preview_positions':np.frombuffer(data['Position.buf'],dtype='<f4').reshape(-1,3),
                    'generated_vectors':np.frombuffer(data['Vector.buf'],dtype='i1').reshape(-1,8)}
        with patch.object(output,'accepted',side_effect=self.accepted),patch.object(te,'run_morphology',side_effect=engine) as deform:
            p=output.run(self.root,self.keys['C'],'dry',self.params)
            self.assertEqual(deform.call_count,1)
            output.run(self.root,self.keys['C'],'write',self.params)
            self.assertEqual(deform.call_count,1)
            np.testing.assert_array_equal(output.current_positions(self.models['C']),p['positions'])

    def test_disjoint_actual_draws_ignore_unreferenced_proposals(self):
        n=7; original=np.arange(n*3,dtype='<f4').reshape(n,3)
        vec=np.zeros((n,8),dtype='i1')
        a=original+1; b=original-1
        ma=np.array([True,True,True,False,False,False,False]); mb=np.array([False,False,False,True,True,True,False])
        got,count=output._consensus('Position.buf',original,[(ma,a),(mb,b)])
        self.assertEqual(count,0)
        np.testing.assert_array_equal(got[:3],a[:3]); np.testing.assert_array_equal(got[3:6],b[3:6]); np.testing.assert_array_equal(got[6],original[6])
        # Conflicting soft fields are solved; true protection is separate.
        got,count=output._consensus('Position.buf',original,[(ma,a),(ma,b)])
        np.testing.assert_array_equal(got,original); self.assertEqual(count,3)
        got,count=output._consensus('Position.buf',original,[(ma,a),(ma,original)])
        np.testing.assert_array_equal(got[:3],original[:3]+.5)
        pin=np.zeros(n); free=np.ones(n)
        got,count=output._consensus('Position.buf',original,[(ma,a),(ma,original)],mobility=[free,pin])
        np.testing.assert_array_equal(got,original)
        got,count=output._consensus('Position.buf',original,[(ma,a),(ma,a)],mobility=[free,pin])
        np.testing.assert_array_equal(got,original)
        got,count=output._consensus('Position.buf',original,[(ma,a),(ma,original+.5)],mobility=[free,free*.5])
        np.testing.assert_array_equal(got[:3],original[:3]+.5)
        va=vec.copy(); vb=vec.copy(); va[:,0]=127; vb[:,0]=100; vb[:,1]=50
        va[:,4]=vb[:,4]=127; va[:,3]=vb[:,3]=-127
        merged,changed=output._consensus('Vector.buf',vec,[(ma,va),(ma,vb)],vector=True)
        self.assertEqual(changed,3); self.assertTrue((merged[:3,3]==-127).all())
        self.assertTrue((merged[:3,1]>0).all()); self.assertTrue((merged[3:]==0).all())
        vb[:,3]=127
        with self.assertRaisesRegex(ValueError,'different vector metadata'):
            output._consensus('Vector.buf',vec,[(ma,va),(ma,vb)],vector=True)

    def test_stationary_body_preview_and_apply(self):
        # Old coordinator remains unit-tested but is no longer used for linked groups.
        jobs=[]; prepared=[]
        for n in ('A','B'):
            key=self.keys[n];model=self.models[n];cfg=self.accepted(model)
            body=next(b for b in self.data['inventory']['bodies'] if b['body_key']==key)
            layout=output.layout_for(self.root,body); jobs.append((key,model,layout,cfg))
            data=self.generate(model,cfg,lambda:True)
            if n=='B':data['Position.buf']=(Path(model)/'Meshes/Position.buf').read_bytes()
            prepared.append((key,model,layout,data))
        plan=output.plan_geometry(jobs);_,positions,_=output.coordinate(prepared,plan)
        original=np.frombuffer(self.before['Shared/Position.buf'],dtype='<f4').reshape(-1,3)
        np.testing.assert_array_equal(positions[self.keys['A']],original+.125)
        self.assertEqual(self.snapshot(),self.before)

    def test_preflight_protection_before_generation(self):
        from test_unified_body_02jc import ctx,u,lib
        lib._SESSION_RESULTS.clear();self.addCleanup(lib._SESSION_RESULTS.clear)
        c=ctx(3,np.array([[0,1,2]]))
        def engine(ctx,index,p,v,cfg):return {'preview_positions':p+.25,'generated_vectors':v.copy()}
        with patch.object(output,'accepted',side_effect=self.accepted),patch.object(u,'_context',return_value=c),patch.object(u,'_execute',side_effect=engine) as deform,patch.object(output,'plan_geometry',side_effect=AssertionError('old coordinator')):
            output.run(self.root,self.keys['A'],'dry',self.params)
            self.assertEqual(deform.call_count,1)
        self.assertEqual(self.snapshot(),self.before)

    def test_accepted_protection_uses_frozen_arms_and_seams(self):
        original=np.array([[0,0,0],[0,0,0],[1,0,0],[2,0,0],[3,0,0]],dtype='<f4')
        context={'armw':np.array([0.,0.,.01,.005,0.]),'frozen':['fixed'],
                 'faces':{'fixed':np.array([[0,0,0]])},'central_axis':np.empty((0,3)), 'height':100.}
        with patch('morphology_context.normalized_key',return_value={}),patch('morphology_context.load',return_value=context):
            mobility=self.real_mobility(self.models['A'],{'seam_guard':False},original)
            np.testing.assert_array_equal(mobility[[0,1,2,4]],[0.,1.,0.,1.])
            self.assertTrue(0<mobility[3]<1)
            guarded=self.real_mobility(self.models['A'],{'seam_guard':True},original)
            self.assertEqual(guarded[1],0.)
            self.assertTrue(np.all(guarded<=mobility))

    def test_new_reversal_blocks_shared_field(self):
        original=np.array([[0,0,0],[1,0,0],[0,1,0]],dtype='<f4')
        final=original.copy(); final[2,1]=-1
        with self.assertRaisesRegex(ValueError,'reverse/collapse'):
            output._validate_correction(self.models['A'],np.array([[0,1,2]]),original,original,final)

    def test_missing_protection_context_blocks_before_generation(self):
        with patch.object(output,'accepted',side_effect=self.accepted),patch('wwmi_unified_body._context',return_value=None),patch.object(output,'generate') as generate:
            result=output.run(self.root,self.keys['A'],'write',self.params)
            self.assertTrue(result['fallback_required']);self.assertIn('context unavailable',result['error'])
            generate.assert_not_called()
        self.assertEqual(self.snapshot(),self.before)

    def test_source_change_blocks_apply(self):
        from test_unified_body_02jc import ctx,u,lib
        lib._SESSION_RESULTS.clear();self.addCleanup(lib._SESSION_RESULTS.clear)
        c=ctx(3,np.array([[0,1,2]]))
        def changed(ctx,index,p,v,cfg):
            index_path=self.root/'Shared/Index.buf';index_path.write_bytes(index_path.read_bytes())
            return {'preview_positions':p+.25,'generated_vectors':v.copy()}
        with patch.object(output,'accepted',side_effect=self.accepted),patch.object(u,'_context',return_value=c),patch.object(u,'_execute',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'(?i)changed'):
                output.run(self.root,self.keys['A'],'write',self.params)
        self.assertEqual(self.snapshot(),self.before)

if __name__=='__main__': unittest.main()

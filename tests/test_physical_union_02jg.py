"""02J-G: physical connectivity, user-selected durable fallback, no double engine."""
import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
import numpy as np
from test_unified_body_02jc import ctx, state, u, output, storage, lib, te
from test_body_discovery_02c import mesh, block
from wwmi_body_analysis import catalog, prepare_body, scope_for_model
import morphology_groups as mg

ROOT=Path(__file__).resolve().parents[1]

class PhysicalUnionTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        root=Path(tmp.name);self.root=root/'source';self.root.mkdir()
        cache=patch.object(storage,'CACHE_ROOT',root/'cache');cache.start();self.addCleanup(cache.stop)
        # A-B-C transitively linked, D independent. Valid multi-buffer input.
        for name in ('Shared1','Shared2','OnlyA','OnlyC','Private'):
            folder=mesh(self.root,name);(folder/'BlendRemapVertexVG.buf').write_bytes(bytes(3*8*2))
        for name,folders in [('A',('Shared1','OnlyA')),('B',('Shared1','Shared2')),('C',('Shared2','OnlyC')),('D',('Private',))]:
            (self.root/name).mkdir();(self.root/name/'mod.ini').write_text(''.join(block('P'+str(i),'../'+f,3+i)+'[ResourceP'+str(i)+'Global]\nfilename = ../'+f+'/BlendRemapVertexVG.buf\n' for i,f in enumerate(folders)))
        self.data=catalog(self.root);self.inv=self.data['inventory'];self.models={};self.keys={}
        for b in self.inv['bodies']:
            name=b['ini'][0];k=b['body_key'];self.keys[name]=k;self.models[name]=prepare_body(self.data,k)[0]
            storage.write_section(self.models[name],'thicc.json',{'skin':[name],'landmarks':{'waist':float(ord(name))},'amounts':{'hips':1}})
        self.params={'amounts':{'hips':1}};self.identity=mg.load(self.root,self.inv,self.keys['A'],self.models['A'],{})['identity']
        self.before=self.snapshot();self.configs={n:storage.read_section(m,'thicc.json') for n,m in self.models.items()}
        lib._SESSION_RESULTS.clear();self.addCleanup(lib._SESSION_RESULTS.clear)
        p=patch.object(output,'accepted',side_effect=lambda m:storage.read_section(m,'thicc.json',{}));p.start();self.addCleanup(p.stop)
        # Explicit synthetic context fixture, independent from production seal tests.
        fp=patch('context_fingerprint.accepted_fingerprint',side_effect=lambda m,c,n:u._signature(self.context(m,c,n)))
        fp.start();self.addCleanup(fp.stop)
    def snapshot(self):return {str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
    def context(self,model,cfg,n):
        t=np.fromfile(Path(model)/'Meshes/Index.buf',dtype='<u4').reshape(-1,3)
        c=ctx(n,t);c['landmarks']['waist']=float(ord(cfg['skin'][0]));c['skin_core']=np.unique(t[-1:]);return c
    def engine(self,c,t,p,v,cfg):
        return {'preview_positions':p+.25,'generated_vectors':v.copy()}
    def single(self,model,cfg,valid,retain_models=None):
        self.assertTrue(valid());mesh=Path(model)/'Meshes';p=np.fromfile(mesh/'Position.buf',dtype='<f4')+.25
        return {'Position.buf':p.tobytes(),'Vector.buf':(mesh/'Vector.buf').read_bytes()}
    def op(self,n,mode,**kwargs):return output.run(self.root,self.keys[n],mode,self.params,**kwargs)
    def test_transitive_union_different_landmarks_and_nonshared_cores(self):
        with patch.object(u,'_context',side_effect=self.context),patch.object(u,'_execute',side_effect=self.engine) as engine,patch.object(output,'plan_geometry',side_effect=AssertionError('separate engine')):
            preview=self.op('A','dry');self.assertEqual(preview['bodies'],3);self.assertEqual(engine.call_count,1);self.assertEqual(self.snapshot(),self.before)
            result=self.op('C','write');self.assertEqual(result['bodies'],3);self.assertEqual(engine.call_count,1)
            self.assertEqual(result['physical'],8);self.assertEqual(result['changed'],4)
        self.assertEqual((self.root/'Private/Position.buf').read_bytes(),self.before['Private/Position.buf'])
        self.assertIsNone(mg.fallback_owner(self.identity))
        self.assertEqual(self.configs,{n:storage.read_section(m,'thicc.json') for n,m in self.models.items()})
    def test_failure_no_writes_no_automatic_single_and_cancel_no_lock(self):
        with patch.object(u,'_context',side_effect=self.context),patch.object(u,'_execute',side_effect=RuntimeError('morphology error')) as engine,patch.object(output,'generate') as single:
            result=self.op('A','write')
        self.assertEqual(engine.call_count,1);single.assert_not_called();self.assertTrue(result['fallback_required']);self.assertIn('morphology error',result['error'])
        self.assertEqual({k for k,_ in result['choices']},{self.keys[n] for n in ('A','B','C')});self.assertEqual(self.snapshot(),self.before);self.assertIsNone(mg.fallback_owner(self.identity))
    def test_single_state_persistence_and_restore_whole_group(self):
        with patch.object(u,'_context',side_effect=self.context),patch.object(u,'_execute',side_effect=RuntimeError('failed union')):
            self.assertTrue(self.op('A','write')['fallback_required'])
        with patch.object(output,'generate',side_effect=self.single) as single:
            result=self.op('B','write',fallback_key=self.keys['B']);self.assertEqual(single.call_count,1)
            self.assertEqual(result['bodies'],1);self.assertEqual(result['fallback_owner'],self.keys['B'])
            self.assertEqual(mg.fallback_owner(self.identity),self.keys['B'])
            for n in ('A','C'):
                self.assertFalse(output.readiness(self.data)[self.keys[n]][0])
                with self.assertRaisesRegex(ValueError,'until Restore original'):self.op(n,'dry')
                binding=mg.load(self.root,self.inv,self.keys[n],self.models[n],{})
                with self.assertRaisesRegex(ValueError,'until Restore original'):mg.save(binding,{'amounts':{'hips':3}})
            self.assertEqual(single.call_count,1)
            self.assertEqual(self.op('D','write')['bodies'],1);self.assertEqual(single.call_count,2)
        for f in ('OnlyA','OnlyC'):
            self.assertEqual((self.root/f/'Position.buf').read_bytes(),self.before[f+'/Position.buf'])
        for f in ('Shared1','Shared2'):
            self.assertNotEqual((self.root/f/'Position.buf').read_bytes(),self.before[f+'/Position.buf'])
        # An unchanged choice is loaded from disk, not process memory.
        with patch.object(storage,'_READY',set()):self.assertEqual(mg.fallback_owner(self.identity),self.keys['B'])
        r=self.op('C','restore');self.assertEqual(r['bodies'],3);self.assertTrue(r['fallback_unlocked']);self.assertIsNone(mg.fallback_owner(self.identity))
        for n in ('A','B','C'):self.assertTrue(output.readiness(self.data)[self.keys[n]][0])
        self.assertEqual((self.root/'Private/Position.buf').read_bytes(),np.frombuffer(self.before['Private/Position.buf'],dtype='<f4').__add__(.25).tobytes())
        self.assertEqual(self.configs,{n:storage.read_section(m,'thicc.json') for n,m in self.models.items()})
    def test_preview_choice_no_writes_and_failed_restore_does_not_unlock(self):
        with patch.object(output,'generate',side_effect=self.single):
            r=self.op('A','dry',fallback_key=self.keys['A'])
        self.assertEqual(r['bodies'],1);self.assertEqual(self.snapshot(),self.before)
        with patch.object(output,'_restore_plan',side_effect=ValueError('lost backup')):
            with self.assertRaisesRegex(ValueError,'lost backup'):self.op('B','restore')
        self.assertEqual(mg.fallback_owner(self.identity),self.keys['A'])
        self.assertTrue(self.op('B','restore')['fallback_unlocked'])
    def test_single_engine_failure_keeps_confirmed_choice(self):
        with patch.object(output,'generate',side_effect=ValueError('single failed')):
            with self.assertRaisesRegex(ValueError,'single failed'):self.op('B','write',fallback_key=self.keys['B'])
        self.assertEqual(mg.fallback_owner(self.identity),self.keys['B']);self.assertEqual(self.snapshot(),self.before)
    def test_mixed_regional_weights_accepted(self):
        t=np.array([[0,1,2]]);a=ctx(3,t);b=ctx(3,t)
        a['rw']={'torso':np.ones(3)};a['stickman']=True
        c,_,_=u._union_context({'a':state(np.arange(3),a),'b':state(np.arange(3),b)},np.zeros((3,3)),'a')
        self.assertIsNone(c['rw']);self.assertFalse(c['stickman'])
    def test_fallback_preserves_unreferenced_live_bytes(self):
        # Exercise actual physical output masking by appending a distinct,
        # unreferenced vertex to all corresponding buffers before preparation.
        # Separate fixture: shared buffer has 4 vertices, A references 0,1,2.
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source';root.mkdir();p=mesh(root,'Shared')
            for name,extra in [('Position',np.array([[5,6,7]],dtype='<f4').tobytes()),('Vector',bytes(8)),('Blend',bytes(16))]:
                path=p/(name+'.buf');path.write_bytes(path.read_bytes()+extra)
            for n in ('A','B'):
                (root/n).mkdir();(root/n/'mod.ini').write_text(block('Main','../Shared'))
            data=catalog(root);keys={b['ini'][0]:b['body_key'] for b in data['inventory']['bodies']}
            for k in keys.values():
                m,_=prepare_body(data,k);storage.write_section(m,'thicc.json',{'amounts':{'hips':1}})
            mg.load(root,data['inventory'],keys['A'],str(output.body_directory(root,keys['A'])/'model'),{})
            original=(p/'Position.buf').read_bytes()
            with patch.object(output,'generate',side_effect=self.single):
                output.run(root,keys['A'],'write',self.params,fallback_key=keys['A'])
            self.assertEqual((p/'Position.buf').read_bytes()[-12:],original[-12:])
            self.assertNotEqual((p/'Position.buf').read_bytes()[:36],original[:36])

class GuiFallbackTests(unittest.TestCase):
    def function(self,name,ns):
        tree=ast.parse((ROOT/'thicc_tool/thicc_tool_gui.pyw').read_text());cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='App');fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name==name)
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'callback','exec'),ns);return ns[name]
    def test_cancel_no_operation_and_choice_other_uses_cache_pointer(self):
        import time
        dialog=Mock();app=Mock();app._body_key='A';app._body_label.side_effect=['Normal','Ultimate','Normal','Ultimate'];app.morph_body_selector.findData.return_value=1;app.morph_body_selector.model().item().isEnabled.return_value=True
        callback=self.function('_choose_body_fallback',{'QInputDialog':dialog,'messagebox':Mock(),'time':time})
        result={'choices':[('A','mod.ini'),('B','UL/mod.ini')],'error':'failed','mode':'write'}
        dialog.getItem.return_value=('Normal',False);callback(app,result);app._run_body_output.assert_not_called();app._morph_body_changed.assert_not_called()
        dialog.getItem.return_value=('Ultimate',True);callback(app,result)
        app._morph_body_changed.assert_called_once();args,kwargs=app._morph_body_changed.call_args;self.assertEqual(args,(1,));kwargs['on_selected']()
        self.assertEqual(app._run_body_output.call_args.kwargs,{'fallback_key':'B'});self.assertEqual(app._run_body_output.call_args.args[0],'write');self.assertEqual(app.body_selector.method_calls,[])
    def test_worker_failure_result_routes_only_to_choice(self):
        app=Mock();fn=self.function('_body_output_done',{});result={'mode':'dry','fallback_required':True,'choices':[('A','a'),('B','b')],'error':'failed'}
        fn(app,result,1);app._choose_body_fallback.assert_called_once_with(result);app.show_full_body.assert_not_called();app._discover_for_analysis.assert_not_called()

if __name__=='__main__':unittest.main()

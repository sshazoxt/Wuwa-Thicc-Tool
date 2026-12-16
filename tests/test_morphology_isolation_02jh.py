"""02J-H: production Morphology consumes accepted contexts; no implicit Analyze."""
import ast
import copy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import sys
import numpy as np
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'thicc_tool'))
import cache_storage as storage
import detection_cache as dc
import morphology_context as mc
import morphology_groups as mg
import morphology_library as lib
import thicc_edit as te
import wwmi_body_analysis as ba
import wwmi_body_output as out
import wwmi_unified_body as union
from analysis_context import AnalysisOptions
from morphology_body_selection import load_cached_body
from test_body_discovery_02c import block
import test_direct_restore_02je as restore_fixtures
from test_minimal_context_059 import fixture


class DirectEngineTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        root=Path(tmp.name); self.mod=root/'mod'; self.mesh=self.mod/'Meshes'; self.mesh.mkdir(parents=True)
        p=patch.object(storage,'CACHE_ROOT',root/'cache'); p.start(); self.addCleanup(p.stop)
        with np.load(ROOT/'tests/fixtures/morphology_021.npz') as z:
            self.positions=z['P'].astype('<f4'); self.faces=z['T'].astype('<u4')
        self.n=len(self.positions)
        self.positions.tofile(self.mesh/'Position.buf')
        self.vectors=np.zeros((self.n,8),dtype='i1'); self.vectors[:,0]=127; self.vectors[:,5]=127
        self.vectors.tofile(self.mesh/'Vector.buf'); self.faces.tofile(self.mesh/'Index.buf')
        for name in ('Position.buf','Vector.buf'):
            shutil.copyfile(self.mesh/name,self.mesh/(name+'.orig'))
        self.ini=self.mod/'mod.ini'; self.ini.write_text(block('Main','Meshes').replace('drawindexed = 3, 0, 0',f'drawindexed = {self.faces.size}, 0, 0'))
        self.draws=te.parse_draws(str(self.ini)); self.name=next(iter(self.draws))
        self.cfg=dict(te.DEFAULT_CFG,skin=[self.name],anatomy=[self.name],move=[],freeze=[],virtual_subparts={},landmarks={},
                      amounts=dict(hips=.1,butt=.1,thighs=.1,calves=.1),surface_rounding=False,legacy_hip_repair=False)
        storage.write_section(self.mod,'thicc.json',self.cfg)
    def snapshot(self):
        return {p.name:p.read_bytes() for p in self.mesh.iterdir()}
    def seed_context(self):
        d=fixture(stickman=False,available=False)
        d.update(N=self.n,DRAWS=self.draws,tris=lambda name:self.faces,skin_v=np.unique(self.faces),skin_core=np.unique(self.faces),skin_tri=self.faces,
                 armw=np.zeros(self.n),L=dict(te.REF,hip_z=80.,apex_y=-13.),H=150.,natural=dict(te.REF,hip_z=80.,apex_y=-13.),
                 child_parent={self.name:self.name},SKIN=[self.name],morphology_refs=[self.name],reference={'active':[self.name],'uncertain':[]},
                 anatomy_names=[self.name],cfg=self.cfg,ini=str(self.ini),context_input_cfg=self.cfg)
        expected=mc.normalized_key(self.mod,self.ini,self.cfg,AnalysisOptions())
        self.assertTrue(mc.save(self.mod,expected,d))
    def test_direct_preview_and_apply_missing_context_never_detect(self):
        before=self.snapshot()
        with patch.object(dc,'detection',side_effect=AssertionError('Detection')),patch.object(dc,'diagnose',side_effect=AssertionError('Analyze')):
            for mode in ('dry','write'):
                with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,'Accepted morphology context'):
                    te.run_morphology(str(self.mod),mode)
        self.assertEqual(before,self.snapshot())
    def test_direct_valid_context_drives_both_engines(self):
        self.seed_context()
        before=self.snapshot()
        with patch.object(dc,'detection',side_effect=AssertionError('Detection')),patch.object(dc,'diagnose',side_effect=AssertionError('Analyze')):
            for engine in ('Legacy','Direct Section'):
                with self.subTest(engine=engine):
                    cfg=dict(self.cfg,morphology_engine=engine)
                    storage.write_section(self.mod,'thicc.json',cfg)
                    result=te.run_morphology(str(self.mod),'dry')
                    self.assertTrue(np.isfinite(result['preview_positions']).all())
                    self.assertTrue(np.any(result['preview_positions']!=self.positions))
        self.assertEqual(before,self.snapshot())
    def test_direct_write_restore_uses_accepted_context(self):
        self.seed_context(); before=self.snapshot()
        with patch.object(dc,'detection',side_effect=AssertionError('Detection')),patch.object(dc,'diagnose',side_effect=AssertionError('Analyze')):
            preview=te.run_morphology(str(self.mod),'dry')
            te.run_morphology(str(self.mod),'write')
            np.testing.assert_array_equal(np.fromfile(self.mesh/'Position.buf',dtype='<f4').reshape(-1,3),preview['preview_positions'])
            self.assertEqual((self.mesh/'Position.buf.orig').read_bytes(),before['Position.buf.orig'])
            te.run_morphology(str(self.mod),'restore')
        self.assertEqual(before,self.snapshot())

    def test_live_missing_context_does_not_detect(self):
        import live_preview as live
        import json
        work=self.mod.parent/'live'; work.mkdir(); (work/'request.json').write_text(json.dumps(self.cfg))
        before=self.snapshot()
        with patch.object(dc,'detection',side_effect=AssertionError('Detection')),patch.object(dc,'diagnose',side_effect=AssertionError('Analyze')):
            with self.assertRaisesRegex(ValueError,'Accepted morphology context'):
                live.run(str(self.mod),str(work))
        self.assertFalse((work/'positions.npy').exists()); self.assertEqual(before,self.snapshot())
    def test_live_valid_context_does_not_detect(self):
        import live_preview as live
        import json
        self.seed_context(); work=self.mod.parent/'live'; work.mkdir(); (work/'request.json').write_text(json.dumps(self.cfg)); before=self.snapshot()
        with patch.object(dc,'detection',side_effect=AssertionError('Detection')),patch.object(dc,'diagnose',side_effect=AssertionError('Analyze')):
            live.run(str(self.mod),str(work))
        self.assertEqual(np.load(work/'positions.npy').shape,self.positions.shape); self.assertEqual(before,self.snapshot())
    def test_morphology_entry_has_no_diagnose_mode(self):
        with self.assertRaisesRegex(ValueError,'Invalid morphology operation'):
            te.run_morphology(str(self.mod),'diagnose')


class CachedGroupTests(unittest.TestCase):
    def setUp(self):
        self.case=restore_fixtures.DirectRestoreTests('test_pointer_remains_available_after_restore'); self.case.setUp(); self.addCleanup(self.case.doCleanups)
        self.keys=list(self.case.models); self.data=self.case.data; self.mod=self.case.root
        self.binding=mg.load(self.mod,self.data['inventory'],self.keys[0],self.case.models[self.keys[0]],{})
        self.params=self.binding['parameters']
        lib._SESSION_RESULTS.clear(); self.addCleanup(lib._SESSION_RESULTS.clear)
    def accepted_snapshot(self):
        result={}
        for k,m in self.case.models.items():
            root=Path(m); record=storage.read_json(storage.mod_cache_dir(m)/'cache.json',{})
            result[k]=(copy.deepcopy({x:record.get(x) for x in ('settings','analysis','detection','morphology_context')}),
                       {str(p):(p.read_bytes(),p.stat().st_mtime_ns,p.stat().st_ino) for p in root.rglob('*') if p.is_file()})
        return result
    def test_group_apply_uses_accepted_context_and_no_prepare(self):
        before=self.accepted_snapshot()
        def engine(c,t,p,v,cfg): return {'preview_positions':p+.25,'generated_vectors':v.copy()}
        with patch.object(ba,'prepare_body',side_effect=AssertionError('Prepare')),patch.object(ba,'export_body',side_effect=AssertionError('Export')),patch.object(out,'catalog',side_effect=AssertionError('Discovery')),patch.object(dc,'diagnose',side_effect=AssertionError('Analyze')),patch.object(dc,'detection',side_effect=AssertionError('Detection')),patch.object(union,'_execute',side_effect=engine) as execute:
            a=out.run(self.mod,self.keys[0],'dry',self.params,known_catalog=self.data)
            self.assertEqual(execute.call_count,1)
            b=out.run(self.mod,self.keys[1],'write',self.params,known_catalog=self.data)
            self.assertEqual(execute.call_count,1); self.assertEqual(b['changed'],1)
            self.assertEqual(b['warnings'],[]); np.testing.assert_array_equal(a['positions'],b['positions'])
            for k,m in self.case.models.items():
                ba.assert_current(m); self.assertEqual(load_cached_body(self.mod,self.data['inventory'],k)[0],m)
                np.testing.assert_array_equal(out.current_positions(m),b['positions'])
            self.assertEqual(before,self.accepted_snapshot())
            out.run(self.mod,self.keys[1],'restore',{},known_catalog=self.data)
            self.assertEqual(before,self.accepted_snapshot())
            for k,m in self.case.models.items(): self.assertEqual(load_cached_body(self.mod,self.data['inventory'],k)[0],m)
    def test_missing_body_not_prepared_from_morphology(self):
        # Missing accepted input is not silently regenerated, even for Apply.
        shutil.rmtree(self.case.models[self.keys[1]])
        before=self.case.live.read_bytes()
        with patch.object(ba,'prepare_body',side_effect=AssertionError('Prepare')),patch.object(dc,'diagnose',side_effect=AssertionError('Analyze')),patch.object(out,'install') as install:
            with self.assertRaisesRegex(ValueError,'Accepted body input unavailable'):
                out.run(self.mod,self.keys[0],'write',self.params,known_catalog=self.data)
        install.assert_not_called(); self.assertEqual(self.case.live.read_bytes(),before)
        self.assertFalse(Path(self.case.models[self.keys[1]]).exists())
    def test_changed_ini_no_automatic_discovery_or_prepare(self):
        ini=self.mod/'A/mod.ini'; ini.write_text(ini.read_text()+'\n; external edit')
        with patch.object(out,'catalog',side_effect=AssertionError('Discovery')),patch.object(ba,'prepare_body',side_effect=AssertionError('Prepare')):
            with self.assertRaisesRegex(ValueError,'Mod inventory changed'):
                out.run(self.mod,self.keys[0],'write',self.params,known_catalog=self.data)


class GuiTests(unittest.TestCase):
    def method(self,name):
        tree=ast.parse((ROOT/'thicc_tool/thicc_tool_gui.pyw').read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='App')
        fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name==name)
        ns={}; exec(compile(ast.Module(body=[fn],type_ignores=[]),'callback','exec'),ns)
        return ns[name]
    def test_apply_restore_preview_completion_only_updates_view(self):
        fn=self.method('_body_output_done')
        for mode in ('dry','write','restore'):
            with self.subTest(mode=mode):
                app=Mock(); app.analysis={'ready':True}; app._body_key='A'; app._wardrobe_dirty=False
                result=dict(mode=mode,bodies=2,physical=4,changed=1,warnings=[],positions='preview',fallback_owner='A' if mode=='write' else None)
                fn(app,result,123)
                self.assertEqual(app.analysis,{'ready':True}); self.assertEqual(app._body_key,'A')
                app.viewer_mode.set.assert_called_once_with('Comparison' if mode=='dry' else 'Current')
                app.show_full_body.assert_called_once_with(operation_started=123)
                for name in ('_discover_for_analysis','_analyze_model','start_analysis','analyze','navigate72','_present_body_analysis','_clear_body_view','_body_changed'):
                    getattr(app,name).assert_not_called()
    def test_morphology_settings_do_not_capture_wardrobe_or_measurements(self):
        fn=self.method('_morphology_consumer_config'); app=Mock(); app.engine_profiles={}
        app.morph_engine.get.return_value='Legacy'; app._morphology_values.return_value={'amounts':{'hips':2}}
        original={'skin':['Body'],'anatomy':['Body'],'freeze':['Accessory'],'landmarks':{'waist':100},'virtual_subparts':{}}
        app.read_cfg.return_value=copy.deepcopy(original)
        result=fn(app,'mod')
        self.assertEqual(dc.anatomy_settings(result),dc.anatomy_settings(original));self.assertEqual(result['amounts']['hips'],2)
        app.write_cfg.assert_not_called()
        self.assertFalse(set(mc.ANATOMICAL_SETTINGS)&set(fn(app,'mod',base={})))
    def test_no_preparation_or_analysis_edge_in_body_output(self):
        tree=ast.parse((ROOT/'thicc_tool/wwmi_body_output.py').read_text())
        names={n.id for n in ast.walk(tree) if isinstance(n,ast.Name)}
        self.assertFalse({'prepare_body','refresh_after_write','diagnose','detection'}&names)
        self.assertFalse(any(isinstance(n,ast.FunctionDef) and n.name=='refresh_after_write' for n in tree.body))

if __name__=='__main__': unittest.main()

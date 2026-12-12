"""02J-E: Restore is physical I/O; accepted inputs remain immutable."""
import ast
import copy
import types
import pickle
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'thicc_tool'))
import cache_storage as storage
import detection_cache as dc
import thicc_edit as te
import morphology_context as mc
from analysis_context import AnalysisOptions
from anatomical_reconstruction import reconstruct
import wwmi_body_analysis as ba
import wwmi_body_output as output
from morphology_body_selection import load_cached_body
from test_body_discovery_02c import mesh, block

class DirectRestoreTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'source'; self.root.mkdir()
        cm=patch.object(storage,'CACHE_ROOT',Path(tmp.name)/'cache'); cm.start(); self.addCleanup(cm.stop)
        mesh(self.root,'Shared')
        for n in ('A','B'):
            (self.root/n).mkdir(); (self.root/n/'mod.ini').write_text(block('Main','../Shared'))
        self.live=self.root/'Shared/Position.buf'; self.backup=Path(str(self.live)+'.orig')
        self.original=self.live.read_bytes(); self.backup.write_bytes(self.original)
        self.changed=(np.frombuffer(self.original,dtype='<f4')+1).astype('<f4').tobytes()
        self.live.write_bytes(self.changed)
        self.data=ba.catalog(self.root); self.models={}
        for b in self.data['inventory']['bodies']:
            k=b['body_key']; model,_=ba.prepare_body(self.data,k); self.models[k]=model
            ini=te.find_ini(model); metadata={}; draws=te.parse_draws(ini,{},metadata); names=list(draws)
            cfg={'amounts':{'hips':1.0},'skin':names,'anatomy':names,'virtual_subparts':{}}
            storage.write_section(model,'thicc.json',cfg)
            landmarks={name:float(i+1) for i,name in enumerate(sorted(storage.REQUIRED_LANDMARKS))}
            res=dict(parts=[[n,'skin',0.,1.,3,'torso'] for n in names],cfg=copy.deepcopy(cfg),
                landmarks=landmarks,natural=landmarks,draw_meta=metadata,role_evidence={},ready=True,
                subparts={},split_parents=[],full_body=reconstruct(ini,metadata),ini=ini,warnings=[],
                height=100.,stickman=True,skeleton_status='complete')
            n=len(self.original)//12; indices=np.fromfile(Path(model)/'Meshes/Index.buf',dtype='<u4')
            faces={name:indices[start:start+count].reshape(-1,3) for name,(start,count) in draws.items()}
            d=dict(options=AnalysisOptions(),DRAWS=draws,tris=faces.__getitem__,skin_v=np.arange(n),
                   skin_core=np.arange(n),skin_tri=np.concatenate(list(faces.values())),armw=np.zeros(n),rw={r:np.ones(n) for r in mc.REGIONS},
                   child_parent={x:x for x in names},SKIN=names,GARMENTS=[],freeze=set(),auto_frozen=[],morphology_refs=names,
                   reference={'active':names,'uncertain':[]},H=100.,L=landmarks,natural=landmarks,arm_note='fixture',anatomy_names=names,
                   cfg=cfg,context=types.SimpleNamespace(blend_bone_graph={'stickman_complete':True}),central_axis=np.empty((0,3)),N=n,
                   ini=ini,context_input_cfg=cfg)
            self.assertTrue(mc.save(model,mc.key(model,ini,cfg,AnalysisOptions()),d))
            self.assertTrue(dc.write(model,'thicc_analysis_cache.json',dict(keys=dc.analysis_key(model,te.find_ini,cfg),result=res,console='historical',seconds=9)))
            self.assertTrue(dc.read(model,'thicc_analysis_cache.json'))
        self.key=next(iter(self.models))
    def restore(self):
        return output.run(self.root,self.key,'restore',{},known_catalog=pickle.loads(pickle.dumps(self.data)))
    def snapshot(self):
        return {str(p):(p.read_bytes(),p.stat().st_mtime_ns,p.stat().st_ino)
                for p in storage.CACHE_ROOT.rglob('*') if p.is_file() and not p.name.endswith('.lock')}
    def test_existing_inventory_restore_keeps_all_cache_bytes_and_stamps(self):
        before=self.snapshot()
        with patch.object(output,'catalog',side_effect=AssertionError('discovery')), \
             patch.object(ba,'prepare_body',side_effect=AssertionError('preparation')), \
             patch.object(dc,'diagnose',side_effect=AssertionError('Analyze')):
            result=self.restore()
        self.assertEqual(result['changed'],1); self.assertEqual(self.live.read_bytes(),self.original)
        self.assertEqual(before,self.snapshot())
        for k,model in self.models.items():
            ba.assert_current(model)
            self.assertEqual(output.current_positions(model).tobytes(),self.original)
            self.assertEqual(dc.analysis_key(model,te.find_ini,storage.read_section(model,'thicc.json',{})),dc.read(model,'thicc_analysis_cache.json')['keys'])
        self.assertEqual(before,self.snapshot())
        with patch.object(ba,'export_body',side_effect=AssertionError('rebuild')):
            for k in self.models: ba.prepare_body(self.data,k)
        self.assertEqual(before,self.snapshot())
    def test_pointer_remains_available_after_restore(self):
        self.restore()
        with patch.object(dc,'diagnose',side_effect=AssertionError('Analyze')),patch.object(ba,'export_body',side_effect=AssertionError('rebuild')):
            for k,model in self.models.items():
                self.assertEqual(load_cached_body(self.root,self.data['inventory'],k)[0],model)
    def test_modified_original_rejected_before_write(self):
        self.backup.write_bytes(self.changed)
        with self.assertRaisesRegex(ValueError,'changed'):
            self.restore()
        self.assertEqual(self.live.read_bytes(),self.changed)
    def test_lost_backup_rejected(self):
        self.backup.unlink()
        with self.assertRaisesRegex(ValueError,'changed'):
            self.restore()
        self.assertEqual(self.live.read_bytes(),self.changed)
    def test_immutable_dependency_change_rejected(self):
        index=self.root/'Shared/Index.buf'
        index.write_bytes(index.read_bytes()+bytes(4))
        with self.assertRaisesRegex(ValueError,'changed'):
            self.restore()
        self.assertEqual(self.live.read_bytes(),self.changed)
    def test_ini_change_rejected_without_discovery(self):
        (self.root/'A/mod.ini').write_text(';changed')
        with patch.object(output,'catalog',side_effect=AssertionError('discovery')):
            with self.assertRaisesRegex(ValueError,'inventory changed'):
                self.restore()
    def test_noop_no_refresh(self):
        self.restore(); before=self.snapshot()
        with patch.object(ba,'prepare_body',side_effect=AssertionError('preparation')):
            self.assertEqual(self.restore()['changed'],0)
        self.assertEqual(before,self.snapshot())
    def test_new_backup_must_match_canonical(self):
        # A newly created .orig is valid only if it is the original bytes.
        vector=self.root/'Shared/Vector.buf'; backup=Path(str(vector)+'.orig')
        original=vector.read_bytes(); backup.write_bytes(original)
        vector.write_bytes(bytes([1])+original[1:])
        for model in self.models.values(): ba.assert_current(model)
        backup.write_bytes(bytes([2])+original[1:])
        for model in self.models.values():
            with self.assertRaisesRegex(ValueError,'changed'): ba.assert_current(model)

class CallbackTests(unittest.TestCase):
    def test_restore_does_not_navigate_or_rebuild(self):
        tree=ast.parse((ROOT/'thicc_tool/thicc_tool_gui.pyw').read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='App')
        fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_body_output_done')
        ns={}; exec(compile(ast.Module(body=[fn],type_ignores=[]),'callback','exec'),ns)
        app=Mock(); app.analysis={'ready':True}; app._body_key='A'; app._wardrobe_dirty=False
        ns[fn.name](app,dict(mode='restore',bodies=2,physical=4,changed=1,warnings=[]),123)
        self.assertIsNone(app.preview_positions); self.assertEqual(app.analysis,{'ready':True}); self.assertEqual(app._body_key,'A')
        app.viewer_mode.set.assert_called_once_with('Current'); app.show_full_body.assert_called_once_with(operation_started=123)
        for name in ('_discover_for_analysis','_analyze_model','start_analysis','navigate72','_present_body_analysis','_clear_body_view','_body_changed'):
            getattr(app,name).assert_not_called()

if __name__=='__main__': unittest.main()

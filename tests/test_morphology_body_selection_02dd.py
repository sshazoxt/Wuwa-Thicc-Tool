"""Cache-only Morphology pointer; test real identity and callback without Qt."""
import ast
import copy
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'thicc_tool'))
import cache_storage as storage
import detection_cache as dc
import thicc_edit as te
from morphology_body_selection import load_cached_body
from wwmi_body_analysis import catalog, prepare_body
from test_body_discovery_02c import mesh, block


class CachePointerTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'source'; self.root.mkdir()
        cm=patch.object(storage,'CACHE_ROOT',Path(tmp.name)/'cache'); cm.start(); self.addCleanup(cm.stop)
        for n in ('A','B'):
            mesh(self.root,n+'/Meshes')
            (self.root/n/'mod.ini').write_text(block('Main','Meshes'))
        self.data=catalog(self.root); self.models={}
        for body in self.data['inventory']['bodies']:
            key=body['body_key']; model,_=prepare_body(self.data,key)
            self.models[key]=model
            cfg={'amounts':{'hips':1 if body['ini'].startswith('A') else 2}}
            storage.write_section(model,'thicc.json',cfg)
        self.key=next(iter(self.models)); self.model=self.models[self.key]
        cfg=storage.read_section(self.model,'thicc.json',{})
        names=te.parse_draws(te.find_ini(self.model))
        self.result=dict(parts=[[n,'skin',0,1,3,''] for n in names],cfg=copy.deepcopy(cfg),
                         landmarks={},natural={},draw_meta={},role_evidence={},ready=True,
                         subparts={},split_parents=[],full_body={},ini=te.find_ini(self.model),warnings=[])
        self.result['cfg']['amounts']={'hips':99}
        self.keys=dc.analysis_key(self.model,te.find_ini,cfg)
        self.record=dict(keys=self.keys,result=self.result,console='historical log',seconds=9)
        self.before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_select_accepted_identity_and_current_parameters(self):
        with patch('accepted_context.read_accepted',return_value=copy.deepcopy(self.record)) as read, \
             patch.object(dc,'diagnose',side_effect=AssertionError('Analyze invoked')), \
             patch('wwmi_body_analysis.prepare_body',side_effect=AssertionError('prepare invoked')), \
             patch('wwmi_body_analysis.catalog',side_effect=AssertionError('discovery invoked')):
            model,res,binding,console=load_cached_body(str(self.root),self.data['inventory'],self.key)
        self.assertEqual(model,self.model); self.assertEqual(binding['body_key'],self.key)
        self.assertNotEqual(res['cfg']['amounts']['hips'],99)
        self.assertEqual(binding['parameters']['amounts'],res['cfg']['amounts'])
        self.assertEqual(console,'historical log'); self.assertEqual(res['_cache']['source'],'full_cache')
        self.assertEqual(read.call_count,1)
        self.assertEqual(self.before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_missing_or_incomplete_cache_never_analyzes(self):
        for record in ({},dict(self.record,result=dict(self.result,ready=False)),dict(self.record,keys={} )):
            with self.subTest(record=bool(record)),patch('accepted_context.read_accepted',return_value=record),patch.object(dc,'diagnose',side_effect=AssertionError('Analyze invoked')):
                with self.assertRaisesRegex(ValueError,'missing or stale'):
                    load_cached_body(str(self.root),self.data['inventory'],self.key)

    def test_source_change_rejected_before_read(self):
        body=next(b for b in self.data['inventory']['bodies'] if b['body_key']==self.key)
        with (self.root/body['ini']).open('a') as f:f.write('\n; changed\n')
        with patch('accepted_context.read_accepted') as read:
            with self.assertRaisesRegex(ValueError,'changed'):
                load_cached_body(str(self.root),self.data['inventory'],self.key)
            read.assert_not_called()


class CallbackTests(unittest.TestCase):
    def setUp(self):
        tree=ast.parse((ROOT/'thicc_tool'/'thicc_tool_gui.pyw').read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='App')
        fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='_morph_body_changed')
        self.message=Mock(); ns={'time':time,'messagebox':self.message}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'callback','exec'),ns)
        self.callback=ns[fn.name]
        app=self.app=Mock(); app.busy=False; app._body_key='A'; app._body_model='modelA'; app._body_source='source'; app._body_catalog={'inventory':{}}; app._wardrobe_dirty=False
        app.morph_body_selector.itemData.return_value='B'; app.morph_body_selector.model().item().isEnabled.return_value=True
        app.morph_body_selector.findData.return_value=0; app._body_is_complex.return_value=True
        app._save_body_morphology_safe.return_value=True
        app.body_selector.findData.return_value=1; app.body_selector.blockSignals.side_effect=[False,True]
        app._analysis_display_name.return_value='B'
        app._operation_preflight.side_effect=lambda label,work,complete,failed: complete(work())

    def test_success_no_wardrobe_dispatch_or_analysis(self):
        app=self.app; res={'ready':True}; binding={'body_key':'B'}
        with patch('morphology_body_selection.load_cached_body',return_value=('modelB',res,binding,'log')):
            self.callback(app,1)
        self.assertEqual((app._body_key,app._body_model),('B','modelB'))
        app._adopt_body_context.assert_called_once_with('modelB',res,body_switch=True)
        app._load_morphology_context.assert_called_once_with('modelB',res,binding=binding)
        app._show_current_body.assert_called_once_with()
        self.assertEqual(app.body_selector.method_calls,[])
        self.assertEqual(app.tree.method_calls,[])
        app._present_body_analysis.assert_not_called()
        app._present_wardrobe_context.assert_not_called()
        for n in ('_body_changed','_discover_for_analysis','_analyze_model','analysis_completed','navigate72','start_analysis'):
            getattr(app,n).assert_not_called()

    def test_failed_selection_keeps_previous_body(self):
        app=self.app
        app._operation_preflight.side_effect=lambda label,work,complete,failed: failed('stale')
        self.callback(app,1)
        self.assertEqual((app._body_key,app._body_model),('A','modelA'))
        app._present_body_analysis.assert_not_called(); app._adopt_body_context.assert_not_called(); app.body_selector.setCurrentIndex.assert_not_called()
        app.morph_body_selector.setCurrentIndex.assert_called_once_with(0)

    def test_dirty_wardrobe_not_discarded_or_analyzed(self):
        app=self.app; app._wardrobe_dirty=True
        self.callback(app,1)
        app._operation_preflight.assert_not_called(); app._present_body_analysis.assert_not_called(); app._adopt_body_context.assert_not_called()
        self.message.showwarning.assert_called_once()

if __name__=='__main__': unittest.main()

"""02J-I-A: neutral resources and explicit viewer requests, without Qt."""
import ast
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import Mock, patch
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'thicc_tool'))
import wwmi_ini as ini
import wwmi_body_resources as resources
import anatomical_reconstruction as arf
import thicc_edit as te
import wwmi_body_analysis as analysis
import wwmi_body_output as output
import morphology_context as context
import cache_storage as storage
from viewer_request import ViewerRequest, resolve_selection, visible_parts
import test_direct_restore_02je as restore_fixtures


class ViewerRequestTests(unittest.TestCase):
    def test_neutral_functions_are_shared_not_copies(self):
        self.assertIs(ini.parse_draws,te.parse_draws)
        self.assertIs(ini.expression,arf.expression)
        self.assertIs(ini.UNKNOWN,arf.UNKNOWN)
        self.assertIs(resources.scope_for_model,analysis.scope_for_model)
        self.assertIs(resources.layout_for,output.layout_for)
        self.assertIs(resources.current_positions,output.current_positions)

    def test_virtual_visibility_and_multibuffer_full_body(self):
        groups={'body':['one','two']}; parents={'one':'body','two':'body'}
        self.assertEqual(visible_parts(['body','one','accessory'],groups,parents,{'two'}),('one','accessory'))
        self.assertEqual(visible_parts(['body','one'],groups,parents,set()),('body',))
        names, cache, ref, profile=resolve_selection('not read.ini',[ini.FULL_BODY],default_draws=['body','accessory'],groups=groups,parents=parents,hidden={'two'})
        self.assertEqual(names,('one','accessory'))
        self.assertIsNone(cache); self.assertIsNone(ref); self.assertIsNone(profile)

    def test_explicit_request_forwards_geometry(self):
        positions=np.zeros((3,3)); layout={'stamps':{}}
        r=ViewerRequest('mod','mod.ini',('body',),'Comparison',False,positions,layout,True)
        with patch('viewer3d.geometry',return_value='geometry') as geometry:
            self.assertEqual(r.geometry(),'geometry')
        geometry.assert_called_once_with('mod','mod.ini',('body',),mode='Comparison',preview_positions=positions,include_ids=True,layout=layout)

    def test_full_body_does_not_touch_wardrobe_table(self):
        tree=ast.parse((ROOT/'thicc_tool'/'thicc_tool_gui.pyw').read_text())
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='App')
        fn=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='show_full_body')
        ns={'time':time,'FULL_BODY':ini.FULL_BODY}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'gui','exec'),ns)
        app=Mock(); app.analysis={'ini':'mod.ini'}
        ns['show_full_body'](app,operation_started=123)
        self.assertEqual(app.tree.mock_calls,[])
        self.assertEqual(app._render_view.call_args.kwargs['names'],(ini.FULL_BODY,))
        self.assertEqual(app._render_view.call_args.kwargs['operation_started'],123)


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.case=restore_fixtures.DirectRestoreTests('test_pointer_remains_available_after_restore')
        self.case.setUp(); self.addCleanup(self.case.doCleanups)

    def test_read_only_previous_code_context(self):
        model=self.case.models[self.case.key]
        cfg=storage.read_section(model,'thicc.json',{})
        expected=context.normalized_key(model,te.find_ini(model),cfg,context_key_options())
        directory=storage.mod_cache_dir(model)
        # Simulate an earlier producer version, preserving valid numerical
        # content and the seal. The original accepted record must not be rewritten.
        path=directory/'cache.json'; index=storage.read_json(path,{})
        record=index[context.FIELD]; record['key']=dict(record['key'],analysis_hash='a'*64,detectors_hash='b'*64,classifier_hash='c'*64)
        record['integrity']=context._seal(record); storage.atomic_json(path,index)
        before=path.read_bytes()
        with patch.object(arf,'reconstruct',side_effect=AssertionError('ARF')):
            data=context.load(model,expected,len(self.case.original)//12)
        self.assertIsNotNone(data); self.assertEqual(data['profile'],'production')
        self.assertEqual(path.read_bytes(),before)
        self.assertIsNone(context.load(model,dict(expected,settings_hash='d'*64),len(self.case.original)//12))
        self.assertEqual(path.read_bytes(),before)


def context_key_options():
    from analysis_context import AnalysisOptions
    return AnalysisOptions()


if __name__=='__main__': unittest.main()

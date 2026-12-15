"""02J-I-C: presentation ownership, neutral selection, no Qt required."""
import ast
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'thicc_tool'))
from viewer_request import virtual_part_maps, resolve_selection, FULL_BODY

GUI=ast.parse((ROOT/'thicc_tool/thicc_tool_gui.pyw').read_text())
APP=next(n for n in GUI.body if isinstance(n,ast.ClassDef) and n.name=='App')
METHODS={n.name:n for n in APP.body if isinstance(n,ast.FunctionDef)}


def method(name,**values):
    ns={'os':os,**values}
    exec(compile(ast.Module(body=[METHODS[name]],type_ignores=[]),'callback','exec'),ns)
    return ns[name]


def attrs(name):
    return {n.attr for n in ast.walk(METHODS[name]) if isinstance(n,ast.Attribute) and isinstance(n.value,ast.Name) and n.value.id=='self'}


class PresentationTests(unittest.TestCase):
    def test_adopt_only_data_and_viewer(self):
        app=Mock(); app.plot=None; old={'ready':True}; app._wardrobe_presented=old
        res={'ready':True,'cfg':{'skin':['new']}}
        method('_adopt_body_context')(app,'new',res,body_switch=True)
        self.assertIs(app.analysis,res); self.assertIs(app._wardrobe_presented,old)
        self.assertIsNone(app.preview_positions); self.assertIsNone(app._measurement_draft)
        self.assertEqual(app.tree.method_calls,[]); self.assertEqual(app.body_selector.method_calls,[])
        self.assertEqual(app.lm.method_calls,[])

    def test_wardrobe_materializes_only_on_own_request_and_once(self):
        app=Mock(); res={'ready':True,'_cache':{'source':'full_cache'}}
        app.analysis=res; app._wardrobe_presented={'ready':True}; app.analyzed_mod='new'; app._active_model.return_value='new'
        app._present_wardrobe_context.side_effect=lambda data:setattr(app,'_wardrobe_presented',data)
        fn=method('_ensure_wardrobe_presentation'); fn(app); fn(app)
        app._present_wardrobe_context.assert_called_once_with(res)
        app._load_morphology_context.assert_not_called(); app._analyze_model.assert_not_called()
        app._show_current_body.assert_not_called(); app._stop_live.assert_not_called()

    def test_wardrobe_never_materializes_wrong_model(self):
        app=Mock(); app.analysis={'ready':True}; app.analyzed_mod='old'; app._active_model.return_value='new'
        method('_ensure_wardrobe_presentation')(app)
        app._present_wardrobe_context.assert_not_called()

    def test_explicit_analysis_still_presents_wardrobe(self):
        app=Mock(); app.batch=None; app._body_is_complex.return_value=True; res={'ready':True,'parts':[]}
        self.assertTrue(method('_present_body_analysis')(app,'model',res))
        app._adopt_body_context.assert_called_once_with('model',res)
        app._present_wardrobe_context.assert_called_once_with(res)
        app._load_morphology_context.assert_called_once_with('model',res)
        app._show_current_body.assert_called_once_with()

    def test_geometry_metadata_independent_of_table(self):
        groups,parents=virtual_part_maps({'Body':[{'id':'one'},{'id':'two'}],'Hat':[]})
        names,*_=resolve_selection('unused',(FULL_BODY,),default_draws=('Body','Hat'),groups=groups,parents=parents,hidden={'two'})
        self.assertEqual(names,('one','Hat'))
        bodies=[{'body_key':'A','ini':'mod.ini','errors':[]},{'body_key':'B','ini':'mod.ini','errors':['x']}]
        app=Mock(); app._body_catalog={'inventory':{'bodies':bodies}}
        label=method('_body_label')
        self.assertEqual(label(app,'A'),'mod.ini · Body 1')
        self.assertEqual(label(app,'B'),'mod.ini · Body 2 (unresolved resources)')

    def test_lazy_write_cfg_never_reads_previous_wardrobe(self):
        app=Mock(); app._body_is_complex.return_value=True; app._active_model.return_value='model'; app._morphology_binding=None
        app._morphology_values.return_value={'amounts':{'hips':1}}; app.morph_engine.get.return_value='Legacy'; app.engine_profiles={}
        app.analyzed_mod=os.path.abspath('model'); app._wardrobe_presented={'ready':True}; app.analysis={'cfg':{'skin':['B'],'freeze':['F'],'move':['G'],'anatomy':['B'],'landmarks':{'waist':8},'virtual_subparts':{}}}
        app.tree.get_children.side_effect=AssertionError('stale table read')
        app._wardrobe_landmark_overrides.side_effect=AssertionError('stale measurements read')
        cfg=method('write_cfg')(app,'model',dry=True,base={})
        self.assertEqual(cfg,app.analysis['cfg']); self.assertIsNot(cfg['skin'],app.analysis['cfg']['skin'])

    def test_measurement_signal_preserves_pending_validation(self):
        app=Mock(); app.analysis={'ready':True}; app._wardrobe_presented=app.analysis
        fn=method('_wardrobe_measurements_changed'); app._wardrobe_landmark_overrides.return_value={'waist':8}
        fn(app); self.assertEqual(app._measurement_draft,{'waist':8})
        app._wardrobe_landmark_overrides.side_effect=ValueError('invalid')
        fn(app); self.assertEqual(app._measurement_draft,'invalid')
        app._wardrobe_presented={}; app._wardrobe_landmark_overrides.reset_mock(); fn(app)
        app._wardrobe_landmark_overrides.assert_not_called()

    def test_morphology_path_does_not_read_wardrobe_widgets(self):
        forbidden={'tree','body_selector','lm','auto_lm','write_cfg','_present_body_analysis','_present_wardrobe_context','_ensure_wardrobe_presentation','cache_note'}
        for n in ('_morph_body_changed','_adopt_body_context','_load_morphology_context','_run_body_output','_refresh_morph_body_selector','_choose_body_fallback','_analysis_display_name'):
            with self.subTest(method=n): self.assertFalse(attrs(n)&forbidden)
        self.assertFalse(attrs('_render_view')&{'tree','body_selector','_virtual_groups','_virtual_parent','_ensure_wardrobe_presentation'})


if __name__=='__main__': unittest.main()

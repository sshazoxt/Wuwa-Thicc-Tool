"""Reopen regression: the real open callbacks must hand off to normal Analyze."""
import contextlib
import io
import os
from pathlib import Path
import tempfile
import time
import traceback
import types
import unittest
from unittest.mock import Mock, patch

from test_wardrobe_presentation_02lg import gui_method, snapshot, source
from test_buffer_first_regression_02lh import complete, reg
from physical_wardrobe import OVERVIEW
from analysis_worker import diagnose
from accepted_context import read_settings
import cache_storage as storage


class OpenHarness:
    """Headless Qt boundary. Real physical, INI, catalog, worker and callback
    code; only event delivery, Qt/VTK widgets and worker transport are mocked."""
    def __init__(self, root):
        self.root=str(root.resolve());self.events=[];self.pending=[];self.results=[]
        self.console=io.StringIO();self.app=app=Mock()
        app.busy=False;app.batch=None;app._closing=False;app.analysis=None
        app.analyzed_mod=None;app._wardrobe_dirty=False
        app._physical_view=None;app._physical_presented=False;app._physical_failed_body=None
        app._physical_open_analysis=None;app._physical_scene_key=None
        app._body_source=None;app._body_catalog=None;app._body_key=None;app._body_model=None
        app._save_body_morphology_safe.return_value=True;app.valid_folder.return_value=True
        app.mod.get.return_value=self.root;app.plot._thicc_texture_controller=None
        app.body_notice.text.return_value='Physical geometry ready.'
        app._physical_mode.side_effect=lambda active:setattr(app,'_physical_presented',active)
        app._present_physical_view.side_effect=lambda view:self.events.append('present')
        app.say.side_effect=lambda log:self.console.write(log)
        app._operation_preflight.side_effect=self.schedule
        app._start_worker.side_effect=self.worker
        for name in ('load_mod_folder','startup_auto_analysis','_physical_source_matches','_active_physical_view',
                     '_physical_path_changed','_start_physical_inventory','_start_ini_enrichment',
                     '_physical_show','_physical_scene_finished','_resume_open_analysis',
                     '_discover_for_analysis','_catalog_ready','_prepare_selected_body',
                     '_body_prepared','_analyze_model','_body_is_complex','start_analysis',
                     '_prepare_detection','_start_detection_worker','_detection_worker_done',
                     '_present_body_analysis','_adopt_body_context'):
            setattr(app,name,types.MethodType(gui_method(name,Path=Path,os=os,time=time,
                                                         traceback=traceback,messagebox=Mock()),app))
        app._body_label.return_value='Body'

    def schedule(self,label,work,success,failed=None,progress=None):
        if self.app.busy:raise AssertionError('Overlapping preflight: '+label)
        self.app.busy=True;self.pending.append((label,work,success,failed))

    def worker(self,model,entry,mode,args,label,complete,failed,**kw):
        assert entry=='analysis_worker.py' and mode=='diagnose'
        assert args==[], args  # normal Analyze; never Force or explicit default roles
        assert 'Loading physical geometry…' in self.events
        assert 'Enriching authored INI metadata…' in self.events
        self.events.append('Detection worker')
        with contextlib.redirect_stdout(self.console):
            r=diagnose(model,args)
        self.results.append(r)
        complete({'done':kw['done'],'mod':model},r,time.monotonic())

    def drain(self,fail_labels=()):
        while self.pending:
            label,work,success,failed=self.pending.pop(0);self.events.append(label)
            self.app.busy=False
            if label in fail_labels:
                failed('injected inspection failure')
            else:
                with contextlib.redirect_stdout(self.console):result=work()
                success(result)

    def open(self,refresh=False,fail_labels=()):
        self.app.load_mod_folder(self.root,refresh=refresh)
        with patch('wardrobe_geometry.populate_solid',side_effect=lambda *a,**k:self.events.append('render')):
            self.drain(fail_labels)


class OpenRegression(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name)
        p=patch.object(storage,'CACHE_ROOT',self.base/'isolated-cache');p.start();self.addCleanup(p.stop)
        import morphology_library
        p=patch.object(morphology_library,'_SESSION_RESULTS',{});p.start();self.addCleanup(p.stop)

    def saved_cycle(self,canonical):
        root=self.base/'source';model=complete(root,canonical)
        first=diagnose(model,['--force','--wardrobe','preserve','--manual-roles'])
        self.assertTrue(first['ready'])
        cfg=read_settings(model);cfg.update(amounts={'hips':1.7,'butt':0.3},labels={first['parts'][0][0]:'Saved label'})
        storage.write_section(model,'thicc.json',cfg)
        if not canonical:
            # Reproduce Baizhi's previous session: generate and install real
            # geometry using the existing cache, then reopen without changing it.
            import morphology_pipeline as te
            import generated_buffers as gb
            from morphology_reuse_ui import discover
            with contextlib.redirect_stdout(io.StringIO()):
                preview=te.run_morphology(str(model),'dry',config_override=cfg)
                ini=gb.generation_ini(model,te.find_ini)
                expected=gb.dependencies(model,ini,cfg,te.DEFAULT_CFG,te.PRESETS)
                gb.save(model,ini,cfg,te.DEFAULT_CFG,te.PRESETS,expected,preview,'','preview')
                choices,cached,_=discover(te,model,'write',cfg,expected,ini)
            self.assertFalse(choices)
            self.assertIsNotNone(cached)
            self.assertNotEqual((root/'Meshes/Position.buf').read_bytes(),(root/'Meshes/Position.buf.orig').read_bytes())
        source_before=snapshot(root);context_before=reg.context_signature(model)
        app=OpenHarness(root)
        def forbidden(*a,**kw):raise AssertionError('Detector/reconstructor on a warm open')
        with patch('detection_pipeline.run_detection',forbidden),patch('detection_cache.detection',forbidden),patch('anatomical_reconstruction.diagnose',forbidden):
            app.open()
        self.assertEqual(len(app.results),1)
        r=app.results[0];self.assertEqual(r['_cache']['source'],'full_cache')
        self.assertTrue(r['ready'])
        for k in ('skin','freeze','move','anatomy','labels','amounts'):
            self.assertEqual(r['cfg'][k],cfg[k],k)
        self.assertEqual([tuple(p) for p in r['parts']],[tuple(p) for p in first['parts']])
        self.assertIn('[Cache] Historical analysis report (not recalculated):',app.console.getvalue())
        self.assertIn('[Cache] FULL HIT',app.console.getvalue())
        self.assertLess(app.events.index('render'),app.events.index('Detection worker'))
        self.assertLess(app.events.index('Enriching authored INI metadata…'),app.events.index('Detection worker'))
        self.assertIs(app.app.analysis,r)
        app.app._present_wardrobe_context.assert_called_once_with(r)
        app.app._load_morphology_context.assert_called_once_with(str(model),r)
        app.app._show_current_body.assert_called_once()
        app.app.analysis_completed.assert_called_once_with(r,str(model))
        self.assertEqual(reg.context_signature(model),context_before)
        self.assertEqual(snapshot(root),source_before)
        self.assertIsNone(app.app._physical_open_analysis)
        app.app._resume_open_analysis(str(root));self.assertFalse(app.pending)
        self.assertEqual(len(app.results),1)

    def test_saved_manual_and_morphology_reopen_direct(self):self.saved_cycle(False)
    def test_saved_manual_and_morphology_reopen_canonical(self):self.saved_cycle(True)

    def cold_open(self,canonical):
        root=self.base/'source';model=complete(root,canonical)
        storage.write_section(model,'thicc.json',{})
        app=OpenHarness(root)
        import detection_cache,anatomical_reconstruction
        with patch.object(detection_cache,'detection',wraps=detection_cache.detection) as auto:
            app.open()
        self.assertEqual(len(app.results),1)
        self.assertGreater(auto.call_count,0)
        self.assertIn('Force + Preserve' if canonical else 'Initial Automatic',app.console.getvalue())
        self.assertNotIn('Explicit Wardrobe | automatic classification and ARF skipped',app.console.getvalue())
        self.assertTrue(app.results[0]['parts'])
        self.assertTrue(any(p[1]=='skin' for p in app.results[0]['parts']),app.results[0]['parts'])
        app.app._present_wardrobe_context.assert_called_once_with(app.results[0])

    def test_cold_open_uses_existing_automatic_detector(self):self.cold_open(False)
    def test_cold_canonical_open_uses_existing_detector(self):self.cold_open(True)

    def test_explicit_inspect_is_not_analyze(self):
        root=source(self.base/'source');app=OpenHarness(root);before=snapshot(root)
        app.open(refresh=True)
        self.assertTrue(app.app._physical_view.enrichment)
        self.assertFalse(app.results);self.assertNotIn('Discovering body resources…',app.events)
        self.assertEqual(snapshot(root),before)

    def test_reopen_same_inspected_source_reuses_snapshot(self):
        root=source(self.base/'source');app=OpenHarness(root);app.open(refresh=True)
        v=app.app._physical_view
        dispatch=Mock();app.app._discover_for_analysis=dispatch
        app.app.load_mod_folder(str(root))
        dispatch.assert_called_once_with(str(root),None,None,False)
        self.assertIs(app.app._physical_view,v)
        self.assertEqual(app.events.count('Discovering physical buffers…'),1)
        self.assertFalse(app.pending)

    def test_reopen_does_not_discard_pending_manual_draft(self):
        root=source(self.base/'source');app=OpenHarness(root);app.open(refresh=True)
        v=app.app._physical_view
        draw=next(d for d in v._wardrobe_draws() if d['component']==3)
        v.assign_manual([v.draw_key(draw['id'])],'skin')
        dispatch=Mock();app.app._discover_for_analysis=dispatch
        app.app.load_mod_folder(str(root))
        dispatch.assert_not_called()
        self.assertTrue(v.manual_roles)

    def test_render_failure_still_enriches_then_ordinary_dispatch(self):
        root=source(self.base/'source');app=OpenHarness(root)
        # Stop before the actual analyzer: this case is about the handoff.
        dispatch=Mock();app.app._discover_for_analysis=dispatch
        app.open(fail_labels=('Loading physical geometry…',))
        dispatch.assert_called_once_with(str(root),None,None,False)
        self.assertTrue(app.app._physical_view.enrichment)
        app.app._physical_scene_finished(app.app._physical_view)
        dispatch.assert_called_once()

    def test_failed_enrichment_does_not_prevent_original_analyze(self):
        root=source(self.base/'source');app=OpenHarness(root)
        dispatch=Mock();app.app._discover_for_analysis=dispatch
        app.open(fail_labels=('Enriching authored INI metadata…',))
        dispatch.assert_called_once_with(str(root),None,None,False)
        self.assertEqual(app.app._physical_view.enrichment_error,'injected inspection failure')
        app.app._physical_scene_finished(app.app._physical_view);dispatch.assert_called_once()

    def test_inventory_failure_still_attempts_analyze_once(self):
        root=source(self.base/'source');app=OpenHarness(root)
        dispatch=Mock();app.app._discover_for_analysis=dispatch
        app.open(fail_labels=('Discovering physical buffers…',))
        dispatch.assert_called_once_with(str(root),None,None,False)
        app.app._resume_open_analysis(str(root));dispatch.assert_called_once()

    def test_raw_only_or_invalid_source_no_forced_dialog(self):
        root=source(self.base/'source',missing_ini=True);app=OpenHarness(root)
        app.app.valid_folder.return_value=False
        dispatch=Mock();app.app._discover_for_analysis=dispatch
        app.open()
        self.assertIsNotNone(app.app._physical_view)
        dispatch.assert_not_called()

    def test_source_change_cancels_queued_continuation(self):
        root=source(self.base/'source');app=OpenHarness(root)
        dispatch=Mock();app.app._discover_for_analysis=dispatch
        app.app._physical_open_analysis=str(root);app.app.mod.get.return_value=str(self.base/'other')
        app.app._physical_path_changed()
        app.app._resume_open_analysis(str(root))
        self.assertIsNone(app.app._physical_open_analysis);dispatch.assert_not_called()

    def test_startup_uses_same_pipeline(self):
        root=source(self.base/'source');app=OpenHarness(root)
        dispatch=Mock();app.app._discover_for_analysis=dispatch
        app.app.startup_auto_analysis()
        with patch('wardrobe_geometry.populate_solid'):
            app.drain()
        dispatch.assert_called_once_with(str(root),None,None,False)


if __name__=='__main__':unittest.main()

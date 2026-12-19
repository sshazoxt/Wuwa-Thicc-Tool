"""02L-H2 — normal opens never enter the private forced proposal route."""
import copy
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

from test_buffer_first_open_02lh1 import OpenHarness
from test_buffer_first_regression_02lh import complete
from test_wardrobe_presentation_02lg import gui_method, snapshot, source, enriched
from test_body_discovery_02c import mesh, block
from analysis_worker import diagnose
from accepted_context import read_settings
import cache_storage as storage
import wwmi_body_analysis as wa
import wwmi_body_resources as resources

ERROR = 'Unresolved or invalid DrawIndexed resource bindings'


class ReviewHarness(OpenHarness):
    def __init__(self, root):
        super().__init__(root)
        for name in ('_read_blocked_body_cache','_body_prepare_failed','_restore_physical_view',
                     '_start_physical_detection_review','analyze'):
            setattr(self.app,name,types.MethodType(gui_method(name,Path=Path,os=os,time=time,
                                                             traceback=traceback,messagebox=Mock()),self.app))
        self.app._viewer_has_geometry=True
        self.app._check_source.return_value=self.root
        self.app._active_model.return_value=None
        self.app.tree.selection.return_value=()


def unresolved(root):
    # Genuine unsupported runtime binding. Position/Index remain renderable.
    source(root)
    ini=root/'mod.ini'
    s=ini.read_text().replace('vb4 = ResourceMainBlend',
        'if vs-cb4 == 123\nvb4 = ResourceMainBlend\nelse\nvb4 = ResourceAlternateBlend\nendif')
    ini.write_text('[ResourceAlternateBlend]\nfilename = Meshes/Blend.buf\nformat = DXGI_FORMAT_R8_UINT\nstride = 16\n'+s)
    return root


def gated(data):
    """Simulate changed catalog eligibility with the same verified source.
    The accepted 067 record and validation are real, not mocked."""
    data=copy.deepcopy(data)
    data['direct']=False
    data['inventory']['inventory_complete']=False
    data['inventory']['bodies'][0]['errors']=[ERROR]
    data['inventory']['issues']=[ERROR]
    return data


class RouteTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.base=Path(t.name);self.cache=self.base/'cache'
        p=patch.object(storage,'CACHE_ROOT',self.cache);p.start();self.addCleanup(p.stop)

    def deny(self,*a,**k):
        self.fail('Normal reopen attempted a producer / private review')

    def test_three_real_unresolved_opens_never_force_or_create_cache(self):
        root=unresolved(self.base/'source')
        data=resources.catalog(root)
        self.assertFalse(data['direct']);self.assertEqual(data['inventory']['bodies'][0]['errors'],[ERROR])
        before=snapshot(root);cache_before=snapshot(self.cache)
        with patch.object(wa,'DetectionReview',self.deny),patch.object(wa,'prepare_body',self.deny), \
             patch('detection_pipeline.run_detection',self.deny),patch('detection_cache.detection',self.deny):
            for _ in range(3):
                h=ReviewHarness(root);h.open()
                self.assertIn('Recovering saved Wardrobe…',h.events)
                self.assertIn('No compatible accepted cache',h.console.getvalue())
                self.assertNotIn('Explicit Force + Automatic Proposal',h.console.getvalue())
                self.assertFalse(h.results);h.app._start_worker.assert_not_called()
                self.assertTrue(h.app._physical_presented)
                self.assertFalse(h.app._physical_view.review_saved)
                self.assertIsNone(h.app._body_model)
                self.assertIsNone(h.app.analysis)
                self.assertEqual(h.app._physical_view.enrichment.summary()['inspection_status_counts'],
                                 {'local_geometry_runtime_unverified':7})
        self.assertEqual(snapshot(root),before)
        self.assertEqual(snapshot(self.cache),cache_before)

    def cache_recovery(self, canonical, *, prepare_fails=False):
        root=self.base/'source';model=complete(root,canonical)
        first=diagnose(model,['--force','--wardrobe','preserve','--manual-roles'])
        self.assertTrue(first['ready'])
        cfg=read_settings(model);cfg['labels']={first['parts'][0][0]:'Saved label'}
        storage.write_section(model,'thicc.json',cfg)
        data=resources.catalog(root)
        # Real source and cache; inject only a catalog gate/prepare failure.
        if not prepare_fails:data=gated(data)
        cache_before=snapshot(self.cache);before=snapshot(root)
        prepare_failure=ValueError('Injected preparation failure') if prepare_fails else AssertionError('Unexpected preparation')
        with patch.object(resources,'catalog',return_value=data),patch.object(wa,'prepare_body',side_effect=prepare_failure), \
             patch.object(wa,'DetectionReview',self.deny),patch('detection_pipeline.run_detection',self.deny), \
             patch('detection_cache.detection',self.deny),patch('anatomical_reconstruction.diagnose',self.deny):
            for _ in range(2):
                h=ReviewHarness(root);h.open(fail_labels=('Preparing selected body…',) if prepare_fails else ())
                v=h.app._physical_view;key=data['inventory']['bodies'][0]['body_key']
                self.assertIn(key,v.review_saved)
                d=v._wardrobe_draws()[0]
                self.assertEqual(v.assignment_fields(d)[:3],('skin',True,'saved'))
                self.assertEqual(list(v.wardrobe_rows())[1].label,'Saved label')
                self.assertIn('[02L-H2] Accepted cache HIT',h.console.getvalue())
                self.assertIn('Historical analysis report (not recalculated)',h.console.getvalue())
                self.assertIsNone(h.app.analysis);self.assertIsNone(h.app._body_model)
                h.app._start_worker.assert_not_called()
                h.app._present_wardrobe_context.assert_not_called()
                h.app._load_morphology_context.assert_not_called()
                self.assertTrue(h.app._physical_presented)
            self.assertEqual(snapshot(self.cache),cache_before)
            self.assertEqual(snapshot(root),before)

    def test_blocked_direct_readback(self):self.cache_recovery(False)
    def test_blocked_canonical_readback(self):self.cache_recovery(True)
    def test_preparation_failure_readback(self):self.cache_recovery(True,prepare_fails=True)

    def test_blocked_stale_cache_not_reused(self):
        root=self.base/'source';model=complete(root,False)
        r=diagnose(model,['--force','--wardrobe','preserve','--manual-roles']);self.assertTrue(r['ready'])
        # Alter the immutable index content but keep all physical bounds valid.
        import numpy as np
        i=root/'Meshes'/'Index.buf';a=np.fromfile(i,dtype='<u4');a[:3]=a[:3][::-1];a.tofile(i)
        with patch.object(storage,'bind_direct_body'):
            data=gated(resources.catalog(root))
        v=enriched(root);key=data['inventory']['bodies'][0]['body_key']
        before=snapshot(self.cache)
        result=wa.read_inspection_cache(data,key,v.enrichment)
        self.assertNotIn('roles',result);self.assertIn('reason',result)
        self.assertEqual(snapshot(self.cache),before)

    def test_normal_cold_then_two_warm_direct_and_canonical(self):
        for canonical in (False,True):
            with self.subTest(canonical=canonical):
                root=self.base/('canonical' if canonical else 'direct')
                model=complete(root,canonical)
                storage.write_section(model,'thicc.json',{})
                h=OpenHarness(root);h.open()
                self.assertTrue(h.results[0]['ready'],h.results[0]['warnings'])
                self.assertEqual(h.results[0]['_cache']['source'],'real')
                self.assertIn('[Analysis 057] Analyze MISS',h.console.getvalue())
                with patch('detection_pipeline.run_detection',self.deny),patch('detection_cache.detection',self.deny), \
                     patch('anatomical_reconstruction.diagnose',self.deny):
                    for _ in range(2):
                        warm=OpenHarness(root);warm.open()
                        self.assertEqual(warm.results[0]['_cache']['source'],'full_cache')
                        self.assertIn('[Cache] FULL HIT',warm.console.getvalue())

    def test_explicit_force_still_requests_private_review(self):
        root=unresolved(self.base/'source');h=ReviewHarness(root);h.open()
        # Keep the actual dispatch and finalization code; use a fake lease
        # only to assert the worker args, avoiding a needless detector run.
        lease=Mock();lease.model='/private/model';lease.manual=None
        h.app._start_worker.side_effect=None;h.app._start_worker.reset_mock()
        with patch.object(wa,'DetectionReview',return_value=lease) as factory:
            h.app.analyze(force=True)
            h.drain()
        factory.assert_called_once()
        call=h.app._start_worker.call_args
        self.assertEqual(call.args[3],['--force','--wardrobe','automatic'])
        call.kwargs['finalize']({})
        lease.close.assert_called_once()

    def test_real_multibuffer_and_multibody_blocked_open(self):
        for kind in ('multibuffer','multibody'):
            root=self.base/kind
            if kind=='multibuffer':
                unresolved(root);mesh(root,'Accessory')
                ini=root/'mod.ini'
                ini.write_text(ini.read_text()+block('Aux','Accessory',component=7))
            else:
                unresolved(root/'A');source(root/'B')
            data=resources.catalog(root)
            self.assertFalse(data['direct'])
            self.assertEqual(data['inventory']['bodies'][0]['errors'],[ERROR])
            self.assertEqual(len(data['inventory']['bodies']),1 if kind=='multibuffer' else 2)
            with patch.object(wa,'DetectionReview',self.deny),patch.object(wa,'prepare_body',self.deny):
                h=ReviewHarness(root);h.open()
            self.assertIn('Recovering saved Wardrobe…',h.events)
            h.app._start_worker.assert_not_called()
            self.assertIsNone(h.app._body_model)

    def test_explicit_manual_review_preserves_roles_policy(self):
        root=unresolved(self.base/'source');h=ReviewHarness(root);h.open()
        v=h.app._physical_view
        d=next(d for d in v._wardrobe_draws() if d['component']==3)
        v.assign_manual([v.draw_key(d['id'])],'skin')
        request=v.manual_request()
        lease=Mock();lease.model='/private/model';lease.manual=None
        lease.configure_manual.side_effect=lambda assignment:setattr(lease,'manual',assignment)
        h.app._start_worker.side_effect=None;h.app._start_worker.reset_mock()
        with patch.object(wa,'DetectionReview',return_value=lease) as factory:
            h.app._discover_for_analysis(str(root),request.body_key,request,False)
            h.drain()
        factory.assert_called_once();lease.configure_manual.assert_called_once_with(request)
        call=h.app._start_worker.call_args
        self.assertEqual(call.args[3],['--force','--wardrobe','preserve','--manual-roles'])
        call.kwargs['finalize']({});lease.close.assert_called_once()

    def test_normal_analyze_button_does_not_request_review(self):
        root=unresolved(self.base/'source');h=ReviewHarness(root);h.open()
        h.app._start_worker.reset_mock()
        with patch.object(wa,'DetectionReview',self.deny):
            h.app.analyze(force=False)
            h.drain()
        h.app._start_worker.assert_not_called()
        self.assertEqual(h.events.count('Recovering saved Wardrobe…'),2)

if __name__=='__main__':unittest.main()

"""02J-I-B: real accepted cache consumer with producers unavailable."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'thicc_tool'))
import accepted_context as accepted
import cache_storage as storage
import numpy as np
from analysis_context import AnalysisOptions
import context_keys as keys
import morphology_context as context
from morphology_body_selection import load_cached_body
import wwmi_body_output as output
import test_direct_restore_02je as fixtures


class AcceptedContractTests(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.DirectRestoreTests('test_pointer_remains_available_after_restore')
        self.case.setUp(); self.addCleanup(self.case.doCleanups)
        self.model = self.case.models[self.case.key]
        self.directory = storage.mod_cache_dir(self.model)
        self.path = self.directory / 'cache.json'
        self.cfg = accepted.read_settings(self.model)

    def test_consumer_without_detector_or_recovery(self):
        before = self.case.snapshot()
        with patch.dict(sys.modules, {'detection_cache': None, 'anatomical_reconstruction': None}), \
             patch.object(storage, '_restore_shared_context', side_effect=AssertionError('recovery')), \
             patch.object(storage, '_import_shared_peers', side_effect=AssertionError('peer import')), \
             patch.object(storage, '_read_shared_section', side_effect=AssertionError('producer read')), \
             patch.object(storage, 'mod_cache_dir', side_effect=AssertionError('initialization')):
            payload = accepted.read_accepted(self.model, self.cfg)
            self.assertTrue(payload['result']['ready'])
            self.assertEqual(output.accepted(self.model), self.cfg)
            expected=context.normalized_key(self.model, payload['result']['ini'],self.cfg,AnalysisOptions())
            self.assertIsNotNone(context.load(self.model,expected,len(self.case.original)//12))
        self.assertEqual(before, self.case.snapshot())

    def test_old_provenance_selector_keeps_cache_bytes(self):
        # Initial group settings are a legitimate morphology-owned write.
        # Seed them before asserting selector preserves all existing bytes/stamps.
        load_cached_body(self.case.root, self.case.data['inventory'], self.case.key)
        index = storage.read_json(self.path, {})
        parent = index[context.FIELD]
        parent['key']['analysis_hash'] = 'a'*64
        parent['integrity'] = context._seal(parent)
        record = index['analysis']; record['payload']['keys']['analysis_hash'] = 'b'*64
        record['integrity'] = storage._wrapper_integrity(record['payload'])
        storage.atomic_json(self.path, index)
        before = self.case.snapshot()
        with patch.dict(sys.modules, {'detection_cache': None, 'anatomical_reconstruction': None}):
            result = load_cached_body(self.case.root, self.case.data['inventory'], self.case.key)
        self.assertEqual(result[0], self.model)
        self.assertTrue(result[1]['ready'])
        self.assertEqual(before, self.case.snapshot())

    def test_old_frame_retained_without_republishing_parent(self):
        ini=Path(self.model)/'mod.ini'
        expected=context.normalized_key(self.model,ini,self.cfg,AnalysisOptions())
        axis={sign:(np.array([1.,2.]),np.array([3.,4.]),np.array([5.,6.])) for sign in (-1,1)}
        self.assertTrue(context.save_frame(self.model,expected,axis,None,None))
        index=storage.read_json(self.path,{})
        for field in (context.FIELD,'morphology_frame'):
            record=index[field]
            record['key']['analysis_hash']='c'*64
            record['integrity']=context._seal(record)
        storage.atomic_json(self.path,index)
        before=self.case.snapshot()
        frame=context.load_frame(self.model,expected)
        self.assertIsNotNone(frame)
        np.testing.assert_array_equal(frame['axis'][1][0],axis[1][0])
        self.assertEqual(before,self.case.snapshot())

    def test_incomplete_context_is_not_repaired(self):
        index = storage.read_json(self.path, {})
        index.pop(context.FIELD); storage.atomic_json(self.path, index)
        before = self.case.snapshot()
        with patch.object(storage, '_restore_shared_context', side_effect=AssertionError('recovery')):
            self.assertEqual(accepted.read_accepted(self.model, self.cfg), {})
            with self.assertRaisesRegex(ValueError, 'incomplete or stale'):
                output.accepted(self.model)
        self.assertEqual(before, self.case.snapshot())

    def test_corrupt_context_is_not_repaired(self):
        parent = storage.read_json(self.path, {})[context.FIELD]
        (self.directory / parent['file']).write_bytes(b'bad')
        before = self.case.snapshot()
        self.assertEqual(accepted.read_accepted(self.model, self.cfg), {})
        self.assertEqual(before, self.case.snapshot())

    def test_invalidated_exact_record_is_rejected(self):
        index = storage.read_json(self.path, {})
        index['shared_cache_invalidated'] = {'morphology_context': 9999999999}
        storage.atomic_json(self.path, index)
        before = self.case.snapshot()
        self.assertEqual(accepted.read_accepted(self.model, self.cfg), {})
        self.assertEqual(before, self.case.snapshot())

    def test_anatomy_change_is_not_hidden(self):
        changed = dict(self.cfg, skin=[])
        storage.write_section(self.model, 'thicc.json', changed)
        before = self.case.snapshot()
        self.assertEqual(accepted.read_accepted(self.model, changed), {})
        self.assertEqual(before, self.case.snapshot())


if __name__ == '__main__':
    unittest.main()

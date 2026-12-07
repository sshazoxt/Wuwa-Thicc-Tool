"""Regression: output layout is established from source resources, never output."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
from generated_buffers import _output
from wwmi_geometry import canonical_vertex_count


class CanonicalLayoutTests(unittest.TestCase):
    def test_wrong_vertex_count_rejected_for_both_manifests(self):
        for source in ({'vertex_count': 4}, {'original': {'Position.buf': {'size': 48}}}):
            with self.subTest(source=source):
                for n in (3, 5):
                    result = {'preview_positions': np.zeros((n, 3), dtype='<f4'),
                              'generated_vectors': np.zeros((n, 8), dtype='i1')}
                    with self.assertRaises(ValueError):
                        _output(result, {'source': source})
                result = {'preview_positions': np.zeros((4, 3), dtype='<f4'),
                          'generated_vectors': np.zeros((4, 8), dtype='i1')}
                self.assertEqual(len(_output(result, {'source': source})['Position.buf']), 48)

    def test_shared_blocks_count_once_and_mismatched_vector_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            p1, v1, p2, v2 = [root / name for name in ('p1.buf','v1.buf','p2.buf','v2.buf')]
            for path, size in ((p1, 36), (v1, 24), (p2, 60), (v2, 40)):
                path.write_bytes(bytes(size))
            first = {'position': str(p1), 'bindings': {'vb1': ['v1']}}
            second = {'position': str(p2), 'bindings': {'vb1': ['v2']}}
            report = {'draws': [first, first, second],
                      'resource_paths': {'v1': str(v1), 'v2': str(v2)},
                      'resources': {'v1': {'stride': '8'}, 'v2': {'stride': '8'}}}
            self.assertEqual(canonical_vertex_count(report), 8)
            v2.write_bytes(bytes(32))
            with self.assertRaises(ValueError):
                canonical_vertex_count(report)


if __name__ == '__main__':
    unittest.main()

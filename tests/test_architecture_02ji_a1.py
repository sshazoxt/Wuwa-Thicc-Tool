"""Regression coverage for deferred imports in the 02J-I-A GUI routes."""
import ast
import importlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'thicc_tool'))
GUI = ROOT / 'thicc_tool' / 'thicc_tool_gui.pyw'


def gui_method(name):
    tree = ast.parse(GUI.read_text(encoding='utf-8-sig'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'App')
    fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    ns = {'Path': Path}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(GUI), 'exec'), ns)
    return ns[name]


class DeferredImportsTests(unittest.TestCase):
    def test_all_imports_from_extracted_modules_exist(self):
        modules = {name: importlib.import_module(name) for name in
                   ('wwmi_body_resources', 'wwmi_ini', 'viewer_request', 'morphology_pipeline')}
        for path in (ROOT / 'thicc_tool').rglob('*'):
            if path.suffix not in ('.py', '.pyw'):
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding='utf-8-sig'))):
                if isinstance(node, ast.ImportFrom) and node.module in modules:
                    for alias in node.names:
                        if alias.name == "*":  # wildcard imports do not request an attribute named *
                            continue
                        self.assertTrue(hasattr(modules[node.module], alias.name),
                                        f'{path.name}:{node.lineno}: {node.module}.{alias.name}')

    def test_prepared_analysis_completion_calls_real_imports(self):
        app = Mock()
        app._body_is_complex.return_value = True
        result = {'ready': True}
        gui_method('_analyze_model')(app, 'model')
        done = app.start_analysis.call_args.args[1]
        with patch('wwmi_body_resources.assert_current') as current, \
             patch('wwmi_body_resources.validate_result') as validate:
            self.assertIs(done(result), app._present_body_analysis.return_value)
        current.assert_called_once_with('model')
        validate.assert_called_once_with('model', result)
        app._present_body_analysis.assert_called_once_with('model', result)

    def test_direct_restore_preflight_calls_real_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Mock(); app._body_catalog = None
            catalog = {'direct': True}
            with patch('source_versions.assert_unchanged'), \
                 patch('wwmi_body_resources.scope_for_model', return_value=None), \
                 patch('wwmi_body_resources.catalog', return_value=catalog) as discover:
                self.assertEqual(gui_method('_prepare_operation')(app, directory, 'restore', None, None),
                                 (None, None, None, None))
            discover.assert_called_once_with(directory)
            app.read_cfg.assert_not_called()


if __name__ == '__main__':
    unittest.main()

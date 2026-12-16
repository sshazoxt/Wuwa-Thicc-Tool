"""02J-I-F1: exercise the real startup adapter against current GUI methods."""
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from test_architecture_02ji_c import METHODS, method
import cache_storage as storage
import morphology_reuse_ui as adapter
import source_versions as versions


def current_app():
    # Load actual App method definitions/signatures, not a hand-written fake
    # launch contract. Qt is not needed until the methods' bodies execute.
    names = ('launch_morphology', 'select_historical_generation', '_build', 'say')
    return type('App', (), {name: method(name, say_plain=lambda owner, text: owner.log.append(text))
                            for name in names})


class StartupAdapterTests(unittest.TestCase):
    def test_gui_pin_installs_adapter_before_window_construction(self):
        cls = current_app()
        self.assertNotIn('launch', METHODS)
        main = types.ModuleType('__main__')
        main.__file__ = str(versions.ROOT / 'thicc_tool_gui.pyw')
        main.App = cls
        main.te = Mock()
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(storage, 'CACHE_ROOT', Path(tmp)), \
             patch.object(storage, '_READY', set()), \
             patch.multiple(versions, _SESSION=None, _STAMPS=None), \
             patch.dict(sys.modules, {'__main__': main}), \
             patch.dict(os.environ):
            version = versions.session(publish=True, pin=True)
            self.assertEqual(os.environ[versions.SESSION_ENV], version['application_hash'])
            self.assertEqual(storage.read_json(Path(tmp) / 'registry.json', {})['current_version']['application_hash'],
                             version['application_hash'])
            self.assertTrue(cls._thicc_064e_installed)
            wrapped_build, wrapped_say = cls._build, cls.say
            versions.session(publish=True, pin=True)
            self.assertIs(cls._build, wrapped_build)
            self.assertIs(cls.say, wrapped_say)
            app = cls(); app.log = []
            app.say('[History 049E] Configuration saved: Session only (not saved) | test\n')
            self.assertEqual(app.log, ['[Buffers 064E] Session configuration captured | test\n'])

    def test_invalid_morphology_entry_still_rejected(self):
        cls = current_app()
        cls.launch_morphology = lambda self, m, mode: None
        with self.assertRaisesRegex(RuntimeError, 'launch_morphology'):
            adapter.install(cls, Mock())
        self.assertFalse(hasattr(cls, '_thicc_064e_installed'))

    def test_install_preserves_independent_launch_and_existing_build_wrapper(self):
        cls = current_app()
        original_launch = cls.launch_morphology
        calls = []
        # Simulate only the Qt build and button unification, retaining the
        # production installer and logging wrapper.
        def build(self):
            calls.append('build')
            return 'built'
        cls._build = build
        dialog = types.ModuleType('morphology_history_dialog')
        dialog._unify_buttons = lambda owner: calls.append('unify')
        adapter.install(cls, Mock())
        app = cls(); app.log = []
        with patch.dict(sys.modules, {'morphology_history_dialog': dialog}):
            self.assertEqual(app._build(), 'built')
        self.assertEqual(calls, ['build', 'unify'])
        self.assertIn('[Patch 064E] Smart Buffer Reuse & Force Generation completed.\n', app.log)
        self.assertIs(cls.launch_morphology, original_launch)
        self.assertFalse(hasattr(cls, 'launch'))


if __name__ == '__main__':
    unittest.main()

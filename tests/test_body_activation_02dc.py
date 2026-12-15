"""Virtual body selection: preserve local variants, names and source files."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
from wwmi_canonical import body_default_states, canonical_ini
from wwmi_body_discovery import discover_bodies
from wwmi_body_analysis import catalog, prepare_body, scope_for_model
from anatomical_reconstruction import reconstruct
from thicc_edit import parse_draws
from test_body_discovery_02c import mesh, block
import cache_storage as storage
import detection_cache as dc

KEY = r'$\master\choice'

def metadata(*guards, visible=True):
    return dict(component=3, conditions=list(guards), visible=visible)

class VirtualActivationTests(unittest.TestCase):
    def test_local_switch_and_hidden_draw_preserved(self):
        report = {'ini': 'mod.ini', 'variables': {}, 'palette_specs': {},
                  'default_environment': {KEY:0, '$outfit':0}}
        rows = {'body':metadata(KEY+'==2'),
                'alternative':metadata(KEY+'==2', '$outfit==1'),
                'hidden':metadata(KEY+'==2', visible=False)}
        state, activation = body_default_states(report, rows, Path('.'))
        self.assertEqual(state, {'body':'active','alternative':'inactive','hidden':'active'})
        self.assertEqual(activation, {KEY:{'original':0, 'selected':2}})
        self.assertEqual(report['default_environment'][KEY], 0)
        g = SimpleNamespace(report=report, metadata=rows, draws={n:(i*3,3) for i,n in enumerate(rows)})
        text, _ = canonical_ini(g, Path('.'), selected_body=True)
        self.assertIn(b'; drawindexed = 3, 6, 0', text)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'mod.ini'; p.write_bytes(text)
            meta={}; draws=parse_draws(str(p),{},meta)
            self.assertEqual(set(draws),set(rows))
            self.assertEqual(reconstruct(p,meta)['active'],['body'])

    def test_no_speculative_activation(self):
        cases = [
            ({KEY:0}, {'a':metadata(KEY+'==1'), 'b':metadata(KEY+'==2')}, []),
            ({KEY:0}, {'a':metadata(KEY+'==1')}, [KEY]),
            ({}, {'a':metadata(KEY+'==1')}, []),
            ({'$outfit':0}, {'a':metadata('$outfit==1')}, []),
            ({KEY:0}, {'a':metadata(KEY+'==1', '$unknown')}, []),
            ({KEY:0}, {'a':metadata(KEY+'==1'), 'b':metadata()}, []),
            ({KEY:0, r'$\other\choice':0}, {'a':metadata(KEY+'==1',r'$\other\choice==1')}, []),
        ]
        for env, rows, conflicts in cases:
            with self.subTest(env=env, rows=rows, conflicts=conflicts):
                report={'ini':'mod.ini','variables':{},'palette_specs':{},'default_environment':env,'namespace_conflicts':conflicts}
                self.assertEqual(body_default_states(report,rows,Path('.'))[1],{})

    def test_prepare_migration_and_cache_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'source'; root.mkdir()
            (root/'master.ini').write_text('namespace = master\n[Constants]\nglobal persist $choice = 0\n')
            for i in (1,2):
                mesh(root, f'body{i}/Meshes')
                text=block('Main','Meshes').replace('; Draw Body', f'if {KEY}=={i}\n; Draw Body')+'endif\n'
                (root/f'body{i}'/'mod.ini').write_text(text)
            before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
            with patch.object(storage,'CACHE_ROOT',Path(tmp)/'cache'):
                data=catalog(root)
                for b in data['inventory']['bodies']:
                    model, prepared=prepare_body(data,b['body_key'])
                    model=Path(model)
                    self.assertEqual(list(prepared['default_states'].values()),['active'])
                    marker=scope_for_model(model)
                    self.assertEqual(marker['preparation_revision'],2)
                    ini=model/'mod.ini'; meta={}; parse_draws(str(ini),{},meta)
                    self.assertEqual(len(reconstruct(ini,meta)['active']),1)
                    old=dict(marker); old['body']=dict(marker['body'],virtual_activation={})
                    with patch('wwmi_body_resources.scope_for_model',return_value=old):
                        baseline=dc.hashes(model,ini)['mesh_hash']
                    self.assertNotEqual(baseline,dc.hashes(model,ini)['mesh_hash'])
                    # Simulate pre-02D-C preparation metadata, retaining settings.
                    storage.write_section(model,'thicc.json',{'skin':list(meta),'anatomy':list(meta)})
                    marker.pop('preparation_revision')
                    storage.atomic_json(model/'.thicc-body-input.json',marker)
                    model2, _=prepare_body(data,b['body_key'])
                    self.assertEqual(str(model),model2)
                    self.assertEqual(storage.read_section(model,'thicc.json')['skin'],list(meta))
                    self.assertEqual(scope_for_model(model)['preparation_revision'],2)
            self.assertEqual(before,{p:p.read_bytes() for p in root.rglob('*') if p.is_file()})

if __name__=='__main__': unittest.main()

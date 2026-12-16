"""02E: migrate only the selected logical body, using the 064B index/062 sidecars."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
import cache_storage as storage
import detection_cache as dc
from wwmi_body_analysis import catalog, prepare_body, scope_for_model
from test_body_discovery_02c import mesh, block


class BodyCacheTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)/'source'; self.root.mkdir()
        self.cache = Path(tmp.name)/'cache'
        cm = patch.object(storage, 'CACHE_ROOT', self.cache)
        cm.start(); self.addCleanup(cm.stop)

    def bodies(self):
        # Deliberately identical bytes and object hashes; ownership is not
        # inferred from buffer equality and settings must remain independent.
        for label in ('A','B'):
            mesh(self.root, label+'/Meshes')
            (self.root/label/'mod.ini').write_text(block('Main','Meshes'))
        data = catalog(self.root)
        return [Path(prepare_body(data,b['body_key'])[0]) for b in data['inventory']['bodies']]

    def test_migrate_exact_scope_and_sidecars_once(self):
        models = self.bodies()
        original = {p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        old_indexes=[]; old_hashes=[]
        for i, model in enumerate(models):
            legacy = model.parent/'cache'; (legacy/'context').mkdir(parents=True)
            sidecar = legacy/'context'/'anatomy.npz'
            np.savez(sidecar, values=np.arange(3)+i)
            old_hashes.append(storage.sha256(sidecar))
            cfg={'skin':['body'+str(i)], 'anatomy':['body'+str(i)], 'virtual_subparts':{}}
            index={'settings':cfg,'analysis':{'example':i},'detection':{'example':i},
                   'morphology_context':{'file':'context/anatomy.npz','sha256':old_hashes[-1]},
                   'shared_cache_invalidated':{'morphology_frame':12},'history':['keep'+str(i)]}
            storage.atomic_json(legacy/'cache.json',index)
            old_indexes.append((legacy/'cache.json').read_bytes())
            (legacy/'temp').mkdir(); (legacy/'temp'/'worker.tmp').write_text('not persistent')
        directories=[storage.mod_cache_dir(m) for m in models]
        self.assertNotEqual(*directories)
        self.assertEqual(storage.mod_identity(models[0])['uid'],storage.mod_identity(models[1])['uid'])
        for i,(model,directory) in enumerate(zip(models,directories)):
            self.assertEqual(directory.parent.name,'instances')
            self.assertEqual(directory.parent.parent.parent,self.cache/'mods')
            index=storage.read_json(directory/'cache.json',{})
            self.assertEqual(index['settings']['skin'],['body'+str(i)])
            self.assertEqual(index['analysis'],{'example':i})
            self.assertEqual(index['detection'],{'example':i})
            self.assertEqual(index['history'],['keep'+str(i)])
            self.assertEqual(index['shared_cache_invalidated'],{'morphology_frame':12})
            self.assertEqual(index['index_schema'],storage.INDEX_SCHEMA)
            self.assertEqual(index['body_scope'],storage.body_scope_record(self.root,scope_for_model(model)['body']))
            self.assertEqual(storage.sha256(directory/'context'/'anatomy.npz'),old_hashes[i])
            self.assertFalse((directory/'temp'/'worker.tmp').exists())
            self.assertEqual((model.parent/'cache'/'cache.json').read_bytes(),old_indexes[i])
            self.assertNotIn(str(model),index['mod_path'])
            self.assertEqual(index['mod_path'],str(self.root))
            self.assertFalse((directory.parent.parent/'shared_cache').exists())
        registry=storage.read_json(self.cache/'registry.json',{})
        self.assertEqual(len(registry['body_scopes']),2)
        self.assertFalse(registry.get('identities'))
        storage.write_section(models[0],'thicc.json',{'skin':['changed']})
        # Simulate a new process: the archived index cannot overwrite current settings.
        with patch.object(storage,'_READY',set()):
            self.assertEqual(storage.mod_cache_dir(models[0]),directories[0])
            self.assertEqual(storage.read_section(models[0],'thicc.json'),{'skin':['changed']})
            self.assertEqual(storage.read_section(models[1],'thicc.json')['skin'],['body1'])
        self.assertEqual((models[0].parent/'cache'/'cache.json').read_bytes(),old_indexes[0])
        self.assertEqual(original,{p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_direct_body_keeps_existing_index_and_geometry_key(self):
        mesh(self.root,'Meshes'); ini=self.root/'mod.ini'; ini.write_text(block('Main','Meshes'))
        directory=storage.mod_cache_dir(self.root)
        cfg={'skin':['manual'], 'anatomy':['manual']}
        storage.write_section(self.root,'thicc.json',cfg)
        old=storage.read_json(directory/'cache.json',{}); old['history']=['keep']
        storage.atomic_json(directory/'cache.json',old)
        key=dc.hashes(self.root,ini)['mesh_hash']
        data=catalog(self.root)
        self.assertTrue(data['direct'])
        model,b=prepare_body(data,data['inventory']['bodies'][0]['body_key'])
        self.assertEqual(Path(model),self.root)
        self.assertEqual(storage.mod_cache_dir(model),directory)
        self.assertEqual(dc.hashes(model,ini)['mesh_hash'],key)
        new=storage.read_json(directory/'cache.json',{})
        self.assertEqual(new.pop('body_scope'),storage.body_scope_record(self.root,b))
        self.assertEqual(new,old)
        scope=storage.body_scope_record(self.root,b)
        registry=storage.read_json(self.cache/'registry.json',{})
        locator=registry['body_scopes'][storage._body_storage_identity(scope)['uid']]['instances'][directory.name]
        self.assertEqual(locator['storage_uid'],directory.parent.parent.name)
        self.assertFalse((self.cache/'body_sources').exists())

    def test_changed_geometry_keeps_body_owner_and_settings(self):
        model,_=self.bodies()
        directory=storage.mod_cache_dir(model)
        ini=model/'mod.ini'; before=dc.hashes(model,ini)['mesh_hash']
        storage.write_section(model,'thicc.json',{'skin':['manual']})
        marker=scope_for_model(model); file=self.root/marker['body']['ini']
        pos=file.parent/'Meshes'/'Position.buf'
        P=np.fromfile(pos,dtype='<f4'); P[0]+=0.5; P.tofile(pos)
        data=catalog(self.root)
        fresh,_=prepare_body(data,marker['body_key'])
        self.assertEqual(Path(fresh),model)
        self.assertNotEqual(storage.mod_cache_dir(fresh),directory)
        self.assertTrue((directory/'cache.json').is_file())
        self.assertEqual(storage.read_section(fresh,'thicc.json'),{'skin':['manual']})
        self.assertNotEqual(before,dc.hashes(fresh,ini)['mesh_hash'])

    def test_failed_migration_does_not_publish_index(self):
        model,_=self.bodies(); legacy=model.parent/'cache'; legacy.mkdir()
        storage.atomic_json(legacy/'cache.json',{'index_schema':999,'settings':{'skin':['manual']}})
        before=(legacy/'cache.json').read_bytes()
        with self.assertRaisesRegex(ValueError,'Unsupported legacy body cache schema'):
            storage.mod_cache_dir(model)
        self.assertEqual(before,(legacy/'cache.json').read_bytes())
        self.assertFalse(list((self.cache/'mods').glob('*/instances/*/cache.json')))

    def test_private_isolation_and_library_guard(self):
        import morphology_library
        model,_=self.bodies()
        with self.assertRaisesRegex(ValueError,'coordinated output'):
            morphology_library.locations(model)
        private=storage.mark_private(self.root.parent/'private')
        self.assertEqual(storage.mod_cache_dir(private),private)
        storage.write_section(private,'thicc.json',{'skin':['private']})
        self.assertEqual(storage.read_section(private,'thicc.json'),{'skin':['private']})
        self.assertFalse((self.cache/'mods').exists())

if __name__=='__main__': unittest.main()

"""G1: content identity, migration from path-owned 02E/02H, no Detection on move."""
import copy
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from test_architecture_02ji_d import make_model
import cache_storage as storage
import morphology_groups as groups
from detection_cache import diagnose
from detection_pipeline import run_detection
from accepted_context import read_accepted, read_settings
from wwmi_ini import find_ini, parse_draws
from wwmi_body_analysis import catalog, prepare_body
from wwmi_body_resources import body_directory, MARKER


def forbidden(*args, **kwargs):
    raise AssertionError('Detection must not execute during UID recovery')


class RelocationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        cm = patch.object(storage, 'CACHE_ROOT', self.root/'cache')
        cm.start(); self.addCleanup(cm.stop)

    def model_group(self):
        direct, cfg = make_model(self.root/'template')
        source = self.root/'group'; source.mkdir()
        shutil.copytree(direct/'Meshes', source/'Shared')
        for name in ('Normal', 'Ultimate'):
            (source/name).mkdir()
            (source/name/'mod.ini').write_text((direct/'mod.ini').read_text().replace('Meshes/', '../Shared/'))
        data = catalog(source)
        for i, body in enumerate(data['inventory']['bodies']):
            model, _ = prepare_body(data, body['body_key'])
            part = next(iter(parse_draws(find_ini(model))))
            saved = dict(cfg, skin=[part], anatomy=[part], amounts=dict(cfg['amounts'], hips=.15+i*.1))
            storage.write_section(model, 'thicc.json', saved)
            result = diagnose(str(model), run_detection, find_ini, force=True, automatic_proposal=False)
            self.assertTrue(result['ready'])
        key = data['inventory']['bodies'][0]['body_key']
        model = body_directory(source,key)/'model'
        binding = groups.load(source,data['inventory'],key,model,read_settings(model))
        groups.save(binding,{'amounts':{'hips':.47}})
        groups.restrict_output(binding['identity'],key)
        return source, data, key

    def legacy_storage(self, source, data, key):
        """Reproduce the exact G storage protocol, keeping real sealed 067 payloads."""
        root = storage.CACHE_ROOT
        registry = storage.read_json(root/'registry.json',{})
        old_location = storage.source_location_key(source)
        paths = []
        for body in data['inventory']['bodies']:
            model=body_directory(source,body['body_key'])/'model'
            directory=storage.mod_cache_dir(model)
            uid=directory.parent.parent.name
            index=storage.read_json(directory/'cache.json',{})
            old_scope=dict(index['body_scope'],source_key=old_location)
            manifest={'schema':storage.IDENTITY_SCHEMA,'kind':'logical_body','source_key':old_location,'body_key':body['body_key']}
            old_uid=storage._digest(manifest)
            target=root/'mods'/old_uid/'instances'/directory.name
            storage._copy_cache_tree(directory,target)
            index.update(body_scope=old_scope, universal_mod_id=old_uid,mod_uid=directory.name)
            index.pop('instance_id',None)
            storage.atomic_json(target/'cache.json',index)
            storage.atomic_json(target.parent.parent/'identity.json',{'uid':old_uid,'manifest':manifest})
            entry=registry['body_scopes'].pop(uid)
            entry['manifest']=manifest
            entry['instances'][directory.name].update(body_scope=old_scope,storage_uid=old_uid)
            registry['body_scopes'][old_uid]=entry
            shutil.rmtree(directory.parent.parent)
            marker=storage.read_json(model/MARKER,{})
            marker.pop('source_uid',None); marker.pop('previous_body_uid',None)
            storage.atomic_json(model/MARKER,marker)
            paths.append(target/'cache.json')
            paths.extend(p for p in (target/'context').glob('*.npz'))
        storage.atomic_json(root/'registry.json',registry)
        identity=groups._identity(source,groups.group_for(data['inventory'],key))
        folder=groups._record_path(identity).parent
        old_identity=dict(identity,source_key=old_location)
        target=root/'morphology_groups'/old_location/identity['group_key']
        for name in ('settings.json','fallback.json'):
            rec=storage.read_json(folder/name,{})
            storage.atomic_json(target/name,dict(rec,identity=old_identity)); paths.append(target/name)
        shutil.rmtree(folder)
        storage._READY.clear()
        return {p:storage.sha256(p) for p in paths}

    def assert_accepted(self,source,data):
        for body in data['inventory']['bodies']:
            model=body_directory(source,body['body_key'])/'model'
            cfg=read_settings(model)
            self.assertTrue(read_accepted(model,cfg).get('result',{}).get('ready'),body['ini'])
            result=diagnose(str(model),forbidden,find_ini)
            self.assertEqual(result['_cache']['source'],'full_cache')
            self.assertEqual(result['ini'],find_ini(model))

    def test_legacy_group_move_and_second_move(self):
        source,data,key=self.model_group()
        uid=storage.source_scope_key(source)
        original_keys={b['body_key'] for b in data['inventory']['bodies']}
        archived=self.legacy_storage(source,data,key)
        moved=self.root/'new-name'; source.rename(moved)
        data=catalog(moved)
        self.assertEqual(uid,storage.source_scope_key(moved))
        self.assertEqual(original_keys,{b['body_key'] for b in data['inventory']['bodies']})
        model,_=prepare_body(data,key)
        storage.mod_cache_dir(model)
        self.assert_accepted(moved,data)
        binding=groups.load(moved,data['inventory'],key,model,read_settings(model))
        self.assertEqual(binding['parameters'],{'amounts':{'hips':.47}})
        self.assertEqual(groups.fallback_owner(binding['identity']),key)
        groups.clear_output_restriction(binding['identity'])
        groups.save(binding,{'amounts':{'hips':.81}})
        newer=self.root/'second'/'renamed'; newer.parent.mkdir(); moved.rename(newer)
        data=catalog(newer); model,_=prepare_body(data,key); storage.mod_cache_dir(model)
        self.assert_accepted(newer,data)
        binding=groups.load(newer,data['inventory'],key,model,read_settings(model))
        self.assertEqual(binding['parameters'],{'amounts':{'hips':.81}})
        self.assertIsNone(groups.fallback_owner(binding['identity']))
        self.assertEqual(uid,storage.source_scope_key(newer))
        self.assertEqual(archived,{p:storage.sha256(p) for p in archived})

    def test_direct_move_and_copies_have_same_uid_but_independent_settings(self):
        mod,cfg=make_model(self.root/'direct')
        self.assertTrue(diagnose(str(mod),run_detection,find_ini,force=True,automatic_proposal=False)['ready'])
        uid=storage.mod_identity(mod)['uid']; old=storage.mod_cache_dir(mod)
        twin=self.root/'copy'; shutil.copytree(mod,twin)
        twin_cache=storage.mod_cache_dir(twin)
        self.assertEqual(uid,storage.mod_identity(twin)['uid'])
        self.assertNotEqual(old,twin_cache)
        changed=copy.deepcopy(read_settings(twin)); changed['amounts']['hips']=.7
        storage.write_section(twin,'thicc.json',changed)
        moved=self.root/'moved'; mod.rename(moved)
        directory=storage.mod_cache_dir(moved)
        self.assertEqual(uid,directory.parent.parent.name)
        self.assertEqual(read_settings(moved)['amounts']['hips'],cfg['amounts']['hips'])
        self.assertEqual(read_settings(twin)['amounts']['hips'],.7)
        self.assertEqual(diagnose(str(moved),forbidden,find_ini)['_cache']['source'],'full_cache')
        self.assertEqual(storage.read_json(directory/'cache.json',{})['mod_uid'],uid)

    def test_incomplete_pair_uid_does_not_depend_on_location(self):
        mod,_=make_model(self.root/'incomplete')
        mesh=mod/'Meshes'; shutil.copy2(mesh/'Position.buf',mesh/'Position.buf.orig')
        original=storage.mod_identity(mod)
        moved=self.root/'moved'; mod.rename(moved)
        self.assertEqual(original,storage.mod_identity(moved))
        self.assertTrue(original['manifest']['incomplete_original_pair'])
        self.assertEqual(original['original_pair'],'incomplete')

if __name__=='__main__': unittest.main()

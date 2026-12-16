"""02B: semantic identity, include inventory and migration through the 067 contract."""
import contextlib
import copy
import io
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
import cache_storage as storage
import detection_cache as dc
import generated_buffers as gb
import morphology_context as mc
import morphology_library as library
import wwmi_draw_resources as resolver
import wwmi_multibuffer as multi
from analysis_context import AnalysisOptions
from wwmi_geometry import canonical_resource_layout, named_draws


def fixture(root):
    root.mkdir(parents=True)
    (root / 'parts').mkdir()
    for folder in (root / 'Meshes', root / 'Meshes' / 'second'):
        folder.mkdir(exist_ok=True)
        np.array([[0., 0., 0.], [1., 0., 1.], [0., 1., 2.]], dtype='<f4').tofile(folder/'Position.buf')
        np.zeros((3, 8), dtype='i1').tofile(folder/'Vector.buf')
        np.arange(3, dtype='<u4').tofile(folder/'Index.buf')
        blend = np.zeros((3, 16), dtype='u1'); blend[:, 8] = 255
        blend.tofile(folder/'Blend.buf')
        np.zeros((3, 8), dtype='<u2').tofile(folder/'BlendRemapVertexVG.buf')
        for n in ('Position.buf', 'Vector.buf'):
            shutil.copyfile(folder/n, folder/(n+'.orig'))
    def part(prefix, folder, component):
        lines = []
        for name, fmt, stride in (('Position','R32G32B32_FLOAT',12), ('Vector','R8G8B8A8_SNORM',8),
                                  ('Index','R32_UINT',None), ('Blend','R8_UINT',16),
                                  ('BlendRemapVertexVG','R16_UINT',None)):
            lines += [f'[Resource{prefix}{name}]', f'filename = {folder}/{name}.buf',
                      f'format = DXGI_FORMAT_{fmt}']
            if stride is not None:
                lines.append(f'stride = {stride}')
        lines += [f'[TextureOverrideComponent{component}]', f'vb0 = Resource{prefix}Position',
                  f'vb1 = Resource{prefix}Vector', f'ib = Resource{prefix}Index',
                  f'vb4 = Resource{prefix}Blend', 'if $choice == 0', f'; Draw {prefix} body',
                  'drawindexed = 3, 0, 0', 'endif']
        return '\n'.join(lines) + '\n'
    ini = root/'mod.ini'
    ini.write_text('[Include]\ninclude_recursive = parts\n[Constants]\n'
                   'global $choice = 0\nglobal $unrelated = 12\n'
                   '[ResourceTexture]\nfilename = original.dds\n' + part('First','Meshes',3), encoding='utf-8')
    (root/'parts'/'second.ini').write_text(part('Second','../Meshes/second',4), encoding='utf-8')
    return ini


def semantic(ini):
    return multi.geometry_signature(multi.analysis_inputs(ini))


class FixtureTestCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ini = fixture(self.root/'mod')
        self.include = self.ini.parent/'parts'/'second.ini'


class ResourceTests(FixtureTestCase):
    def test_recursive_inventory_reuse_and_membership(self):
        with patch.object(resolver, 'analyze', wraps=resolver.analyze) as analyze:
            report = multi.resource_report(self.ini)
            for _ in range(5):
                self.assertIs(multi.resource_report(self.ini), report)
            self.assertEqual(analyze.call_count, 1)
            old = semantic(self.ini)
            extra = self.include.parent/'empty.ini'
            extra.write_text('', encoding='utf-8')
            changed = multi.resource_report(self.ini)
            self.assertIsNot(changed, report)
            self.assertIn(str(extra), changed['included_files'])
            self.assertEqual(semantic(self.ini), old)
            extra.write_text('[ResourceUnused]\nfilename = new.dds\n', encoding='utf-8')
            self.assertIsNot(multi.resource_report(self.ini), changed)
            self.assertEqual(semantic(self.ini), old)
            extra.unlink()
            self.assertNotIn(str(extra), multi.resource_report(self.ini)['included_files'])
            self.assertEqual(semantic(self.ini), old)

    def test_semantics_ignore_unrelated_changes_and_relocation(self):
        old = semantic(self.ini)
        legacy = multi.legacy_geometry_signature(multi.analysis_inputs(self.ini))
        original = self.ini.read_text(encoding='utf-8')
        self.ini.write_text(original.replace('original.dds','different.dds').replace('$unrelated = 12','$unrelated = 18')+'; tail comment\n', encoding='utf-8')
        self.assertEqual(semantic(self.ini), old)
        self.assertNotEqual(multi.legacy_geometry_signature(multi.analysis_inputs(self.ini)), legacy)
        relocated = self.root/'relocated'; shutil.copytree(self.ini.parent, relocated)
        self.assertEqual(semantic(relocated/'mod.ini'), old)
        self.assertNotEqual(multi.legacy_geometry_signature(multi.analysis_inputs(relocated/'mod.ini')), legacy)
        original_source = gb._source_records(self.ini.parent, self.ini)
        relocated_source = gb._source_records(relocated, relocated/'mod.ini')
        self.assertNotEqual(original_source['physical_layout'], relocated_source['physical_layout'])
        self.assertEqual(gb.source_geometry_hash(original_source), gb.source_geometry_hash(relocated_source))
        # Existing monobuffer persistent generation hashes are not changed.
        mono = {'original': {'Position.buf': {'size':36}}, 'ini':{'sha256':'old'}}
        self.assertEqual(gb.source_geometry_hash(mono), gb.digest(mono))

    def test_guard_draw_and_original_content_change_invalidate(self):
        old = semantic(self.ini)
        original = self.ini.read_text(encoding='utf-8')
        self.ini.write_text(original.replace('$choice = 0','$choice = 1'), encoding='utf-8')
        self.assertNotEqual(semantic(self.ini), old)
        self.ini.write_text(original, encoding='utf-8')
        text = self.include.read_text(encoding='utf-8')
        self.include.write_text(text.replace('drawindexed = 3, 0, 0','; drawindexed = 3, 0, 0'), encoding='utf-8')
        self.assertNotEqual(semantic(self.ini), old)  # conservatively retain visibility dependency
        self.include.write_text(text, encoding='utf-8')
        position = self.ini.parent/'Meshes'/'Position.buf'
        original_pos = position.with_name('Position.buf.orig')
        position.write_bytes(b'\0'*position.stat().st_size)
        self.assertEqual(semantic(self.ini), old)
        original_pos.write_bytes(b'\0'*original_pos.stat().st_size)
        self.assertNotEqual(semantic(self.ini), old)

    def test_snapshot_reuses_inventory_but_checks_actual_index_bytes(self):
        with patch.object(resolver, 'analyze', wraps=resolver.analyze) as analyze:
            geometry, _ = multi._geometry_snapshot(self.ini)
            self.assertEqual(len(geometry.positions), 6)
            self.assertTrue(geometry.bone_verified[geometry.indices].all())
            self.assertEqual(analyze.call_count, 1)
            index = self.ini.parent/'Meshes'/'second'/'Index.buf'
            np.array([0,1,99], dtype='<u4').tofile(index)
            with self.assertRaisesRegex(ValueError, 'Invalid DrawIndexed range'):
                multi._geometry_snapshot(self.ini)
            # The byte count did not change; load must detect the real bad index.
            self.assertEqual(analyze.call_count, 1)

    def test_old_hash_is_exact_and_remapper_dependencies_change(self):
        report = multi.resource_report(self.ini)
        inputs = multi.analysis_inputs(self.ini, report=report)
        inis = {Path(p) for p in report['source_files']}
        inis.update(p for folder in (self.ini.parent,self.ini.parent.parent) for p in folder.glob('*.ini'))
        bufs = {Path(p) for p in report['resource_paths'].values() if Path(p).suffix.casefold()=='.buf'}
        expected = []
        for p in sorted(inis|bufs):
            backup=Path(str(p)+'.orig')
            src=backup if p in inputs[2] and backup.is_file() else p
            expected.append((str(p), storage._identity_record(src) if src.is_file() else None))
        self.assertEqual(multi.legacy_geometry_signature(inputs), dc.digest([('structure','wwmi_multibuffer'), *expected]))
        # This is the actual symbolic palette resolver used by geometry.load.
        commands = '\n[CommandListRemap]\n$\\wwmi\\blend_remap_id = 0\n$\\wwmi\\vg_count = 1\ncs-t37 = ResourceFirstBlendRemapVertexVG\ncs-u5 = ResourceDestination\nrun = CustomShader\\SkeletonRemapper\nResourceRemapped = copy ResourceDestination\n'
        self.ini.write_text(self.ini.read_text(encoding='utf-8')+commands, encoding='utf-8')
        first = semantic(self.ini)
        self.ini.write_text(self.ini.read_text(encoding='utf-8').replace('blend_remap_id = 0','blend_remap_id = 1'), encoding='utf-8')
        self.assertNotEqual(semantic(self.ini), first)

    def test_cached_physical_apply_restore_never_loads_geometry(self):
        from wwmi_buffer_install import install_generation
        with patch.object(storage,'CACHE_ROOT',self.root/'cache'), contextlib.redirect_stdout(io.StringIO()):
            source=gb._source_records(self.ini.parent,self.ini)
            layout=source['physical_layout']
            data={'Position.buf':np.arange(18,dtype='<f4').tobytes(),
                  'Vector.buf':np.arange(48,dtype='i1').tobytes()}
            records=library._bytes_records(data)
            with patch('wwmi_geometry.load',side_effect=AssertionError('geometry must not load')):
                self.assertTrue(install_generation(self.ini.parent,source,data,records,
                    lambda: gb._source_records(self.ini.parent,self.ini)==source))
                for p,v,start,count in layout:
                    self.assertEqual(Path(p).read_bytes(),data['Position.buf'][start*12:(start+count)*12])
                    self.assertEqual(Path(v).read_bytes(),data['Vector.buf'][start*8:(start+count)*8])
                multi.restore(self.ini)
                for p,v,_,_ in layout:
                    for path in (Path(p),Path(v)):
                        self.assertEqual(path.read_bytes(),Path(str(path)+'.orig').read_bytes())
                self.assertEqual(gb._source_records(self.ini.parent,self.ini),source)

    def test_session_reuse_uses_semantic_identity_not_old_install_addresses(self):
        # The existing session cache remains authoritative; its data is not
        # reinstalled using the old generation's physical address manifest.
        old = gb._source_records(self.ini.parent, self.ini)
        current = copy.deepcopy(old)
        current['input_files'].append(str(self.ini.parent/'irrelevant.ini'))
        identity = {'source_geometry_hash':gb.source_geometry_hash(old)}
        data = {'Position.buf':bytes(6*12),'Vector.buf':bytes(6*8)}
        gen = {'identity':identity, 'key':gb.digest(identity),'source':old,'settings_hash':'same',
               'application_hash':'same','buffers':library._bytes_records(data)}
        expected = dict(gen, source=current)
        with patch.object(storage,'CACHE_ROOT',self.root/'cache'), patch.dict(library._SESSION_RESULTS,clear=True):
            # The session store must already belong to this physical instance.
            storage.mod_cache_dir(self.ini.parent)
            library.capture_session(self.ini.parent,{},gen,data)
            self.assertIsNotNone(library.temporary_result(self.ini.parent,expected))
            current['resource_layout']='changed'
            self.assertIsNone(library.temporary_result(self.ini.parent,expected))


class MigrationTests(FixtureTestCase):
    def legacy_cache(self):
        from thicc_edit import parse_draws, find_ini
        from wwmi_canonical import canonical_ini
        from anatomical_reconstruction import reconstruct
        geometry, stamps = multi._geometry_snapshot(self.ini)
        names = list(geometry.faces)
        cfg = {'skin':names, 'anatomy':names, 'virtual_subparts':{}}
        storage.write_section(self.ini.parent,'thicc.json',cfg)
        directory = storage.mod_cache_dir(self.ini.parent)
        canonical, states = canonical_ini(geometry,multi._mod_boundary(self.ini))
        canon = self.root/'canonical.ini'; canon.write_bytes(canonical)
        metadata={}; parse_draws(str(canon),{},metadata)
        old_hash=multi.legacy_geometry_signature(multi.analysis_inputs(self.ini))
        keys=dc.analysis_key(self.ini.parent,find_ini,cfg,authored_ini=self.ini)
        keys=dict(keys,mesh_hash=old_hash,detectors_hash='1'*64,analysis_hash='2'*64)
        context_key=mc.normalized_key(self.ini.parent,self.ini,cfg,AnalysisOptions(),geometry_hash=old_hash)
        context_key=dict(context_key,detectors_hash='1'*64,analysis_hash='2'*64)
        landmarks={name:float(i+1) for i,name in enumerate(sorted(storage.REQUIRED_LANDMARKS))}
        result=dict(parts=[[n,'skin',0.,2.,3,'torso'] for n in names],cfg=cfg,landmarks=landmarks,natural=landmarks,
                    draw_meta=metadata,role_evidence={},ready=True,subparts={},split_parents=[],full_body=reconstruct(str(canon),metadata),
                    ini=str(self.ini),warnings=[],height=100.,stickman=True,skeleton_status='complete',multibuffer=True,
                    viewer_layout=multi._viewer_layout(geometry,stamps),
                    geometry_sources={n:(d['source_file'],d['source_line']) for n,d in named_draws(geometry.report)},
                    default_draws=[n for n in names if states[n]=='active'])
        wrapper=dc.wrap(dict(keys=keys,result=result,console='historical fixture',seconds=10.,created_at=100.))
        n=len(geometry.positions); tri=np.concatenate(list(geometry.faces.values()))
        data=dict(options=AnalysisOptions(),DRAWS=geometry.draws,tris=geometry.faces.__getitem__,skin_v=np.arange(n),
                  skin_core=np.arange(n),skin_tri=tri,armw=np.zeros(n),rw={r:np.ones(n) for r in mc.REGIONS},
                  child_parent={x:x for x in names},SKIN=names,GARMENTS=[],freeze=set(),auto_frozen=[],morphology_refs=names,
                  reference={'active':names,'uncertain':[]},H=100.,L=landmarks,natural=landmarks,arm_note='fixture',anatomy_names=names,
                  cfg=cfg,context=types.SimpleNamespace(blend_bone_graph={'stickman_complete':True}),central_axis=np.empty((0,3)),N=n)
        meta,arrays=mc._pack(data)
        path=directory/'context'/'anatomy.npz'; np.savez(path,**arrays)
        checksum=storage.sha256(path)
        record=dict(schema=mc.SCHEMA,key=context_key,file='context/anatomy.npz',size=path.stat().st_size,
                    sha256=checksum,created_at=storage.now(),data=meta)
        record['integrity']=mc._seal(record)
        index=storage.read_json(directory/'cache.json',{})
        index.update(analysis=wrapper,morphology_context=record,history=['preserve'])
        storage.atomic_json(directory/'cache.json',index)
        return directory,cfg,old_hash,checksum

    def test_migration_persists_context_and_rebinds_relocated_viewer(self):
        with patch.object(storage,'CACHE_ROOT',self.root/'cache'), contextlib.redirect_stdout(io.StringIO()) as log:
            directory,cfg,old_hash,checksum=self.legacy_cache()
            hit=storage.read_section(self.ini.parent,'thicc_analysis_cache.json',{})
            self.assertTrue(hit,log.getvalue())
            new_hash=semantic(self.ini)
            self.assertNotEqual(old_hash,new_hash)
            self.assertEqual(hit['payload']['keys']['mesh_hash'],new_hash)
            index=storage.read_json(directory/'cache.json',{})
            self.assertEqual(index['analysis']['payload']['keys']['mesh_hash'],new_hash)
            self.assertEqual(index['morphology_context']['key']['mesh_hash'],new_hash)
            self.assertEqual(index['morphology_context']['sha256'],checksum)
            self.assertEqual(index['history'],['preserve'])
            self.assertIn('Semantic identity migrated',log.getvalue())
            self.assertEqual(storage.sha256(directory/index['morphology_context']['file']),checksum)
            with self.ini.open('a',encoding='utf-8') as stream: stream.write('; irrelevant tail\n')
            self.assertTrue(storage.read_section(self.ini.parent,'thicc_analysis_cache.json',{}))
            # Simulate a future detector revision, without modifying geometry.
            import source_versions
            keys=source_versions.detection_keys('fast',False)
            with patch.object(source_versions,'detection_keys',side_effect=lambda *a: dict(keys,detectors_hash='3'*64,analysis_hash='4'*64)):
                compatible=storage.read_section(self.ini.parent,'thicc_analysis_cache.json',{})
                self.assertTrue(compatible,log.getvalue())
                self.assertEqual(compatible['payload']['keys']['detectors_hash'],'3'*64)
                self.assertEqual(storage.read_json(directory/'cache.json',{})['morphology_context']['sha256'],checksum)
            relocated=self.root/'relocated';shutil.copytree(self.ini.parent,relocated)
            storage.write_section(relocated,'thicc.json',cfg)
            peer=storage.read_section(relocated,'thicc_analysis_cache.json',{})
            self.assertTrue(peer,log.getvalue())
            result=peer['payload']['result']
            self.assertEqual(Path(result['ini']),relocated/'mod.ini')
            self.assertTrue(all(Path(p).is_relative_to(relocated) for p,_,_ in result['viewer_layout']['origins']))
            self.assertTrue(all(Path(p).is_relative_to(relocated) for p,_ in result['geometry_sources'].values()))
            self.assertTrue(all(Path(p).is_relative_to(relocated) for p in result['viewer_layout']['stamps']))
            # A genuine change is not a valid cache hit even with intact arrays.
            self.ini.write_text(self.ini.read_text(encoding='utf-8').replace('$choice = 0','$choice = 1'),encoding='utf-8')
            self.assertEqual(storage.read_section(self.ini.parent,'thicc_analysis_cache.json',{}),{})
            self.assertEqual(storage.read_section(self.ini.parent,'thicc.json'),cfg)

    def test_old_record_with_different_inputs_cannot_be_migrated(self):
        with patch.object(storage,'CACHE_ROOT',self.root/'cache'), contextlib.redirect_stdout(io.StringIO()):
            directory,cfg,old_hash,checksum=self.legacy_cache()
            self.ini.write_text(self.ini.read_text(encoding='utf-8').replace('$choice = 0','$choice = 1'),encoding='utf-8')
            self.assertEqual(storage.read_section(self.ini.parent,'thicc_analysis_cache.json',{}),{})
            self.assertEqual(storage.read_json(directory/'cache.json',{})['analysis']['payload']['keys']['mesh_hash'],old_hash)


if __name__ == '__main__':
    unittest.main()

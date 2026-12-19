"""02L-G: real physical + INI inventory and user-facing projection, no Qt required."""
import ast
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'thicc_tool'),str(ROOT/'experiments'),str(ROOT/'tests')]
from test_body_discovery_02c import block
from physical_inventory import load_physical_inventory
from physical_ini_enrichment import IniEnrichment
from physical_wardrobe import PhysicalWardrobe, OVERVIEW
from physical_input_validation import explicit_roles, validate_manual_vertices
import cache_storage as storage


def source(root, components=tuple(range(7)), missing_ini=False, folder='Meshes'):
    m=root/folder;m.mkdir(parents=True,exist_ok=True)
    vertices=np.array([(i*4+x,y,z) for i in range(len(components))
                       for x,y,z in ((.25,.5,1),(1.25,.5,1),(.25,1.5,1))],dtype='<f4')
    vertices.tofile(m/'Position.buf')
    np.arange(len(vertices),dtype='<u4').tofile(m/'Index.buf')
    np.zeros((len(vertices),8),dtype='i1').tofile(m/'Vector.buf')
    blend=np.zeros((len(vertices),16),np.uint8);blend[:,8]=255;blend.tofile(m/'Blend.buf')
    # Deliberately viable-looking auxiliary inputs.
    vertices.tofile(m/'ShapeKeyVertexOffset.buf')
    np.arange(len(vertices),dtype='<u4').tofile(m/'ShapeKeyIndex.buf')
    if not missing_ini:
        base=block('Main',folder).split('[TextureOverrideComponent3]')[0]
        pieces=[f'[TextureOverrideComponent{c}]\nhash = abc12345\nvb0 = ResourceMainPosition\nvb1 = ResourceMainVector\nvb4 = ResourceMainBlend\nib = ResourceMainIndex\n; Draw Part {c}\ndrawindexed = 3, {3*i}, 0\n' for i,c in enumerate(components)]
        (root/'mod.ini').write_text(base+'\n'.join(pieces))
    return root


def view_for(root):
    v=PhysicalWardrobe(load_physical_inventory(root))
    return v

def enriched(root):
    v=view_for(root);v.adopt_enrichment(IniEnrichment(v.inventory));v.select_initial_body()
    return v

def snapshot(root):return {p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file()}

def by_component(v):return {d['component']:v.draw_key(d['id']) for d in v._wardrobe_draws()}

def gui_method(name, **ns):
    tree=ast.parse((ROOT/'thicc_tool/thicc_tool_gui.pyw').read_text())
    cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='App')
    fun=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name==name)
    exec(compile(ast.Module(body=[fun],type_ignores=[]),'gui','exec'),ns)
    return ns[name]


class WardrobePresentationTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name);self.root=source(self.tmp/'mod')

    def test_pre_ini_flat_and_auxiliary_hidden(self):
        v=view_for(self.root)
        rows=list(v.wardrobe_rows())
        self.assertEqual(rows[0].name,'Full Body')
        self.assertEqual(rows[0].state,'Virtual')
        self.assertEqual(len(rows),2,rows)
        self.assertTrue(any('ShapeKey' in g['index'] for g,_,_ in v.groups.values()))
        self.assertTrue(all(not r.expandable and r.depth==0 for r in rows))
        req=v.wardrobe_requests((OVERVIEW,))
        self.assertEqual(len(req[0]),1)
        self.assertEqual(v.records[req[0][0][0]]['index'],'Meshes/Index.buf')
        self.assertEqual(len(v.scene(req)[0]),1)
        self.assertEqual(len(v.wardrobe_requests((rows[1].key,))[0]),1)

    def test_enrichment_flat_exact_names_and_full_body(self):
        v=enriched(self.root);rows=list(v.wardrobe_rows())
        expected=[d['name'] for d in v.enrichment.draws.values()]
        self.assertEqual([r.name for r in rows[1:]],expected)
        self.assertTrue(all(not r.expandable and r.depth==0 for r in rows))
        req=v.wardrobe_requests((OVERVIEW,))
        self.assertEqual(len(req[0]),7)
        self.assertTrue(all(k.startswith('@physical:draw:') for k,_ in req[0]))
        scene,clouds=v.scene(req);self.assertFalse(clouds)
        self.assertEqual(sum(len(f) for _,p,f,ids in scene),7)
        for k,p,f,ids in scene:
            m=v.enrichment.mesh(v.enrichment.draws[k[len('@physical:draw:'):]]['inspection_range_id'])
            np.testing.assert_array_equal(p,m.positions)
            np.testing.assert_array_equal(f,m.triangles)
            np.testing.assert_array_equal(ids,m.vertex_indices)
        self.assertFalse(v.enrichment._src.cache)

    def test_defaults_and_virtual_never_assigned(self):
        v=enriched(self.root);keys=by_component(v);before=snapshot(self.root)
        for c in (0,1,2):
            d=v.enrichment.draws[keys[c][len('@physical:draw:'):]]
            self.assertEqual(v.assignment_fields(d)[:3],('frozen',c==2,'default'))
        with self.assertRaisesRegex(ValueError,'character components'):v.assign_manual([OVERVIEW],'skin')
        with self.assertRaisesRegex(ValueError,'character components'):v.include_manual([OVERVIEW],True)
        with self.assertRaisesRegex(ValueError,'Skin'):v.manual_request()
        v.assign_manual([OVERVIEW,keys[3]],'skin')
        v.assign_manual([keys[4]],'garment')
        req=v.manual_request()
        ids={d['component']:d['name'] for d in v._wardrobe_draws()}
        self.assertEqual(req.cfg['skin'],[ids[3]])
        self.assertEqual(req.cfg['move'],[ids[4]])
        self.assertEqual(set(req.cfg['freeze']),{ids[c] for c in (0,1,2,5,6)})
        self.assertEqual(set(req.cfg['anatomy']),{ids[2],ids[3]})
        self.assertEqual(set(req.default_roles),set(req.cfg['freeze']))
        self.assertEqual(set(explicit_roles(req.cfg,req.names)),set(ids.values()))
        self.assertNotIn(OVERVIEW,v.manual_roles);self.assertNotIn(OVERVIEW,v.manual_anatomy)
        v.include_manual([keys[4]],True);v.include_manual([keys[3]],False)
        v.assign_manual([keys[4]],'frozen')
        req=v.manual_request();self.assertEqual(set(req.cfg['anatomy']),{ids[2],ids[4]})
        self.assertEqual(snapshot(self.root),before)

    def test_suggestions_preserved_and_manual_override(self):
        v=enriched(self.root);ds=v._wardrobe_draws();key=by_component(v)[3]
        roles={d['name']:('skin' if d['component']==3 else 'frozen') for d in ds}
        anatomy=[d['name'] for d in ds if d['component'] in (2,3,4)]
        v.adopt_detection_review(v.authored_body,roles,anatomy)
        req=v.manual_request();self.assertEqual(req.cfg['anatomy'],anatomy)
        self.assertFalse(req.default_roles);self.assertFalse(req.default_anatomy)
        v.assign_manual([key],'skin');v.include_manual([key],False)
        self.assertNotIn(ds[3]['name'],v.manual_request().cfg['anatomy'])

    def test_full_body_deduplicates_shared_ranges(self):
        v=enriched(self.root)
        from copy import deepcopy
        other=deepcopy(v._wardrobe_draws()[0]);other.update(id='another-draw',name='another named part')
        v.enrichment.draws[other['id']]=other
        self.assertEqual(len(list(v.wardrobe_rows())),9)
        self.assertEqual(len(v.wardrobe_requests((OVERVIEW,))[0]),7)

    def test_missing_invalid_ini_keeps_mesh(self):
        for text in ('','[TextureOverrideComponent3]\ndrawindexed=3,0,0\n[TextureOverrideComponent3]\ndrawindexed=3,0,0\n'):
            with self.subTest(text=text):
                (self.root/'mod.ini').write_text(text)
                v=enriched(self.root)
                self.assertEqual(len(v.wardrobe_requests((OVERVIEW,))[0]),1)
                self.assertEqual([r.name for r in v.wardrobe_rows()],['Full Body','Mesh 1'])

    def test_unavailable_component_still_blocks_manual(self):
        (self.root/'mod.ini').write_text((self.root/'mod.ini').read_text().replace('3, 18, 0','3, 999, 0'))
        v=enriched(self.root);keys=by_component(v)
        v.assign_manual([keys[3]],'skin')
        self.assertTrue(any(r.key==keys[6] and r.state=='Unavailable' for r in v.wardrobe_rows()))
        with self.assertRaises(ValueError):v.manual_request()
        with self.assertRaisesRegex(ValueError,'No local geometry'):v.wardrobe_requests((keys[6],))
        self.assertEqual(len(v.wardrobe_requests((OVERVIEW,))[0]),6)

    def test_multibody_one_at_a_time(self):
        parent=self.tmp/'multi'
        for folder in ('Normal','Transform'):source(parent/folder,(3,4))
        v=enriched(parent)
        self.assertEqual(len(v.enrichment.bodies),2)
        for body in v.enrichment.bodies:
            v.set_authored_body(body['body_key'])
            rows=list(v.wardrobe_rows())
            self.assertEqual(len(rows),3)
            self.assertTrue(all(v.enrichment.draws[r.key[len('@physical:draw:'):]]['body_key']==body['body_key'] for r in rows[1:]))
            self.assertEqual(len(v.wardrobe_requests((OVERVIEW,))[0]),2)

    def test_batch_reuses_reads_and_rejects_stale_source(self):
        v=enriched(self.root);req=v.wardrobe_requests((OVERVIEW,));src=v.enrichment._src
        with patch.object(src,'read',wraps=src.read) as reads:
            v.scene(req)
            self.assertEqual(reads.call_count,2)
        self.assertFalse(src.cache)
        p=self.root/'Meshes/Position.buf';p.write_bytes(p.read_bytes()+b'bad')
        with self.assertRaises((OSError,ValueError)):v.scene(req)
        self.assertFalse(src.cache)

    def test_save_from_virtual_selection_and_confirm_defaults(self):
        v=enriched(self.root);k=by_component(v)[3];v.assign_manual([k],'skin');v.selected=(OVERVIEW,)
        app=Mock();app._physical_presented=True;app.busy=False;app._active_physical_view.return_value=v
        msg=Mock();msg.askyesno.return_value=False
        f=gui_method('save_anatomy',messagebox=msg)
        f(app);self.assertIn('6 unedited components',msg.askyesno.call_args.args[1]);app._discover_for_analysis.assert_not_called()
        msg.askyesno.return_value=True;f(app)
        config=app._discover_for_analysis.call_args.args[2]
        self.assertEqual(set(config.names),{d['name'] for d in v._wardrobe_draws()})
        self.assertNotIn(OVERVIEW,config.names)
        msg.showwarning.assert_not_called()

    def test_assignment_controls_disabled_on_full_body(self):
        v=enriched(self.root);app=Mock();app._active_physical_view.return_value=v;app.busy=False
        app._physical_assignment_buttons=[Mock() for _ in range(5)]
        app.tree.selection.return_value=[0];app.tree.item.return_value=OVERVIEW
        f=gui_method('_physical_selection_changed');f(app)
        for b in app._physical_assignment_buttons:b.setEnabled.assert_called_with(False)
        app.tree.item.return_value=by_component(v)[3];f(app)
        for b in app._physical_assignment_buttons:b.setEnabled.assert_called_with(True)

    def test_conflicting_shared_vertices_still_blocked(self):
        with self.assertRaisesRegex(ValueError,'shared physical'):
            validate_manual_vertices(dict(skin=['a'],move=[],freeze=['b'],anatomy=['a']),['a','b'],lambda n:np.array([0,1,2]),3)

    def test_direct_install_defaults_and_saved_guard(self):
        from wwmi_body_analysis import catalog,prepare_body
        v=enriched(self.root);v.assign_manual([by_component(v)[3]],'skin');req=v.manual_request()
        with patch.object(storage,'CACHE_ROOT',self.tmp/'cache'):
            cat=catalog(self.root);req.bind(cat);path,_=prepare_body(cat,req.body_key,enrichment=v.enrichment)
            names=req.direct_names(path)
            cfg=req.install_settings(path)
            self.assertEqual(cfg['skin'],[names[req.cfg['skin'][0]]])
            # A previous explicit Clothing role must not be silently replaced.
            name=names[req.default_roles[-1]]
            cfg['freeze'].remove(name);cfg['move'].append(name)
            storage.write_section(path,'thicc.json',cfg)
            with self.assertRaisesRegex(ValueError,'Saved Wardrobe differs'):req.install_settings(path)
            self.assertEqual(storage.read_section(path,'thicc.json',{}),cfg)

    def test_real_producer_with_single_skin_and_default_frozen(self):
        from wwmi_body_analysis import catalog,prepare_body
        from analysis_worker import diagnose
        from accepted_context import read_accepted,read_settings
        import detection_cache,anatomical_reconstruction
        # Reuse the existing synthetic F control without importing pytest.
        tree=ast.parse((ROOT/'tests/test_manual_anatomy_115.py').read_text())
        fun=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='complete_fixture')
        env={'np':np};exec(compile(ast.Module(body=[fun],type_ignores=[]),'fixture','exec'),env)
        def deny(*a,**kw):raise AssertionError('automatic classifier invoked')
        for route in ('direct','canonical'):
            with self.subTest(route=route):
                root=self.tmp/route;src=root if route=='direct' else root/'Normal';src.mkdir(parents=True)
                count=env['complete_fixture'](src);m=src/'Meshes'
                p=np.fromfile(m/'Position.buf','<f4').reshape(-1,3);n=len(p)
                np.concatenate([p,np.array([[40,0,80],[41,0,80],[40,1,80]],dtype='<f4')]).tofile(m/'Position.buf')
                idx=np.fromfile(m/'Index.buf','<u4')
                np.concatenate([idx,np.arange(n,n+3,dtype='<u4')]).tofile(m/'Index.buf')
                arr=np.fromfile(m/'Vector.buf','i1')
                np.concatenate([arr,np.zeros(24,dtype='i1')]).tofile(m/'Vector.buf')
                blend=np.fromfile(m/'Blend.buf','u1').reshape(-1,16);a=np.zeros((3,16),dtype='u1');a[:,8]=255
                np.concatenate([blend,a]).tofile(m/'Blend.buf')
                (src/'mod.ini').write_text(block('Main','Meshes').replace('drawindexed = 3, 0, 0',f'drawindexed = {count}, 0, 0')+
                    f'\n[TextureOverrideComponent4]\nhash = abc12345\nvb0 = ResourceMainPosition\nvb1 = ResourceMainVector\nvb4 = ResourceMainBlend\nib = ResourceMainIndex\n; Draw Accessory\ndrawindexed = 3, {count}, 0\n')
                with patch.object(storage,'CACHE_ROOT',self.tmp/(route+'-cache')):
                    v=enriched(root);v.assign_manual([by_component(v)[3]],'skin');req=v.manual_request()
                    data=catalog(root);req.bind(data);path,_=prepare_body(data,req.body_key,enrichment=v.enrichment)
                    req.install_settings(path);before=snapshot(root)
                    with patch.object(detection_cache,'detection',deny),patch.object(anatomical_reconstruction,'diagnose',deny):
                        result=diagnose(path,['--force','--wardrobe','preserve','--manual-roles'])
                    self.assertTrue(result['ready'],result['warnings'])
                    self.assertTrue(read_accepted(path,read_settings(path))['result']['ready'])
                    self.assertEqual(diagnose(path,[])['_cache']['source'],'full_cache')
                    self.assertTrue(all(snapshot(root)[k]==val for k,val in before.items()))

    def test_experiment_123_through_director(self):
        import subprocess,json
        from experiment_runner import invocation,experiment_details
        script=ROOT/'experiments/123_wardrobe_presentation_integration.py'
        info=experiment_details(script)
        self.assertTrue(info['source_only'] and info['batch'] and not info['writes'])
        cmd,env=invocation(script,ROOT/'experiments',ROOT/'thicc_tool',str(self.root),'')
        output=self.tmp/'out';env.update(THICC_EXPERIMENT_SOURCE_MOD=str(self.root),THICC_EXPERIMENT_OUTPUT=str(output),THICC_PARAMETER_MODE='protocol',THICC_EXPERIMENT_MODE='batch')
        before=snapshot(self.root)
        result=subprocess.run(cmd,env=env,cwd=ROOT/'experiments',capture_output=True,text=True,timeout=60)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('[Experiment 123 - 02L-G Wardrobe Presentation & Geometry Cleanup] completed.',result.stdout)
        r=json.loads((output/'123_wardrobe_presentation_integration/123_summary.json').read_text())
        self.assertEqual(r['named_components'],7)
        self.assertTrue(r['source_verification']['passed'])
        self.assertEqual(r['manual_drafts'],{'completed_defaults_only':1})
        self.assertFalse(r['anatomy_published'])
        self.assertEqual(snapshot(self.root),before)


if __name__=='__main__':unittest.main()

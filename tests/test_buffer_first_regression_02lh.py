"""02L-H: consumer integration on real synthetic geometry, no Qt or pytest."""
import ast
import importlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'thicc_tool'),str(ROOT/'experiments'),str(ROOT/'tests')]
import cache_storage as storage
from test_wardrobe_presentation_02lg import enriched, by_component, snapshot, source, block
from wwmi_body_analysis import catalog, prepare_body
from physical_ini_enrichment import LocalSource
from physical_inventory import load_physical_inventory
reg=importlib.import_module('124_buffer_first_integration_regression')


def complete(root, canonical=False, multibuffer=False):
    tree=ast.parse((ROOT/'tests/test_manual_anatomy_115.py').read_text())
    fun=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='complete_fixture')
    ns={'np':np};exec(compile(ast.Module(body=[fun],type_ignores=[]),'fixture','exec'),ns)
    src=root/'Normal' if canonical else root
    count=ns['complete_fixture'](src)
    ini=block('Main','Meshes').replace('drawindexed = 3, 0, 0',f'drawindexed = {count}, 0, 0')
    if multibuffer:
        from test_body_discovery_02c import mesh
        mesh(src,'Accessory')
        p=src/'Accessory/Position.buf'
        (np.fromfile(p,'<f4').reshape(-1,3)+[40,0,80]).astype('<f4').tofile(p)
        ini+=block('Aux','Accessory',4).replace('; Draw Body','; Draw Accessory')
        # Explicit global IDs are synthetic fixture evidence, not inferred
        # correspondence between real resource namespaces.
        for i,folder in enumerate(('Meshes','Accessory')):
            vertices=(src/folder/'Position.buf').stat().st_size//12
            np.zeros((vertices,8),dtype='<u2').tofile(src/folder/'BlendRemapVertexVG.buf')
            ini+=f'\n[ResourceExplicitRemap{i}]\ntype=Buffer\nformat=DXGI_FORMAT_R16_UINT\nfilename={folder}/BlendRemapVertexVG.buf\n'
    (src/'mod.ini').write_text(ini)
    v=enriched(root);v.assign_manual([by_component(v)[3]],'skin');req=v.manual_request()
    data=catalog(root);req.bind(data);model,_=prepare_body(data,req.body_key,enrichment=v.enrichment)
    req.install_settings(model)
    return model


class Regression(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name)
        self.cache=self.base/'production-cache';p=patch.object(storage,'CACHE_ROOT',self.cache);p.start();self.addCleanup(p.stop)

    def exercise(self,canonical):
        root=self.base/'source';complete(root,canonical)
        before=snapshot(root);cache_before=snapshot(self.cache)
        r=reg.run(root,self.base/'out')
        self.assertEqual(r['body_status_counts'],{'ready':1},r)
        self.assertEqual(r['output_status_counts'],{'verified':1},r)
        a=r['body_results'][0];o=r['output_results'][0]
        self.assertEqual(a['selection_origin'],'saved_exact_whole_draw_roles')
        self.assertTrue(a['explicit_roles_preserved'] and a['repeat_analyze_hit'])
        self.assertEqual(o['route'],'coordinated' if canonical else 'direct')
        self.assertEqual(o['preview_deformations'],1)
        self.assertEqual(o['apply_deformations'],0)
        self.assertEqual(o['restore_deformations'],0)
        for k in ('apply_cache_hit','preview_unchanged','apply_matches_preview','restore_exact','accepted_context_unchanged'):
            self.assertTrue(o[k],k)
        self.assertGreater(o['changed_buffers'],0)
        self.assertEqual(o['physical_buffers'],2)
        self.assertEqual(snapshot(root),before)
        self.assertEqual(snapshot(self.cache),cache_before)
        self.assertEqual(list((self.base/'out').iterdir()),[self.base/'out/124_summary.json'])

    def test_direct_real_cycle(self):self.exercise(False)
    def test_canonical_real_cycle(self):self.exercise(True)
    def test_multibuffer_incomplete_skeleton_never_installs(self):
        root=self.base/'source';complete(root,True,True)
        before=snapshot(root);cache_before=snapshot(self.cache)
        r=reg.run(root,self.base/'out')
        # Global-ID fixture has deliberately no real head/hands/feet
        # skeleton evidence. Do not waive existing producer readiness.
        self.assertEqual(r['body_status_counts'],{'blocked':1},r)
        self.assertEqual(r['output_status_counts'],{'blocked':1},r)
        self.assertTrue(r['body_results'][0]['explicit_roles_preserved'])
        self.assertFalse(r['body_results'][0]['ready'])
        self.assertNotIn('apply_cache_hit',r['output_results'][0])
        self.assertEqual(snapshot(root),before)
        self.assertEqual(snapshot(self.cache),cache_before)

    def test_replica_rejects_symlink(self):
        root=self.base/'source';source(root)
        (root/'link').symlink_to(root/'mod.ini')
        v=LocalSource(load_physical_inventory(root))
        with self.assertRaisesRegex(ValueError,'links'):
            reg.copy_source(v,self.base/'replica')
        self.assertFalse((self.base/'replica').exists())

    def test_director_invocation_for_incomplete_input(self):
        from experiment_runner import invocation,experiment_details
        script=ROOT/'experiments/124_buffer_first_integration_regression.py';info=experiment_details(script)
        self.assertTrue(info['source_only'] and info['batch'] and not info['writes'])
        root=self.base/'source';source(root,missing_ini=True);before=snapshot(root)
        cmd,env=invocation(script,ROOT/'experiments',ROOT/'thicc_tool',str(root),'')
        output=self.base/'out';env.update(THICC_EXPERIMENT_SOURCE_MOD=str(root),THICC_EXPERIMENT_OUTPUT=str(output),THICC_PARAMETER_MODE='protocol',THICC_EXPERIMENT_MODE='batch')
        result=subprocess.run(cmd,env=env,cwd=ROOT/'experiments',capture_output=True,text=True,timeout=80)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        self.assertIn('[Experiment 124 - 02L-H Buffer First Integration Regression] completed.',result.stdout)
        r=json.loads((output/'124_buffer_first_integration_regression/124_summary.json').read_text())
        self.assertTrue(r['source_verification']['passed'])
        self.assertFalse(r['output_results'])
        self.assertIn('replica_blocked',r)
        self.assertEqual(snapshot(root),before)


if __name__=='__main__':unittest.main()

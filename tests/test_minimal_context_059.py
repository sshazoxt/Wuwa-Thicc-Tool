"""059: production context inventory, exact restoration and cache integrity."""
import contextlib
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
import morphology_context as mc
from analysis_context import AnalysisOptions


def fixture(profile='production',stickman=True,available=True):
    N=12
    face=np.arange(N,dtype=np.int64).reshape(-1,3)
    axis=np.array([[1.,2.,30.],[1.25,2.25,70.]],dtype=np.float64) if available else np.empty((0,3),np.float64)
    # Full evidence supports the same original production_axis validation.
    graph={'central_axis_available':available,'axis_anchors':[{'xyz':r.tolist()} for r in axis],
           'height':100.,'search_seed_x':1.,'nodes':[{'xyz':r.tolist()} for r in axis],
           'stickman_complete':stickman,'local_centroids':[{'xyz':[1.,2.,3.]}], 'edges':[]}
    ctx=types.SimpleNamespace(blend_bone_graph=graph,central_axis=axis,central_axis_available=available)
    return dict(options=AnalysisOptions(debug=False,detection_mode='fast',analysis_profile=profile),
                DRAWS={'body':(0,N)}, tris=lambda n:face, skin_v=np.arange(N), skin_core=np.arange(N),skin_tri=face,
                armw=np.linspace(0,1,N), rw={n:np.linspace(i,i+1,N) for i,n in enumerate(mc.REGIONS)} if stickman else None,
                child_parent={'body':'body'},SKIN=['body'],GARMENTS=[],freeze=set(),auto_frozen=[],morphology_refs=['body'],
                reference={'active':['body'],'uncertain':[],'notes':[]},H=100.,L={'waist':70.},natural={'waist':69.},arm_note='test',
                anatomy_names=['body'],cfg={'anatomy':['body'],'virtual_subparts':{}},context=ctx,central_axis=axis,N=N,
                ini='mod.ini',context_input_cfg={})


class MinimalContext(unittest.TestCase):
    def test_production_and_research_roundtrip(self):
        d=fixture(); pm,pa=mc._pack(d)
        rm,ra=mc._pack(dict(d,options=fixture('research')['options']))
        self.assertEqual(set(ra)-set(pa),{'rw_head','rw_arm_l','rw_arm_r'})
        self.assertEqual(set(rm)-set(pm),{'central_bone_graph'})
        self.assertTrue(all(np.array_equal(v,ra[k]) and v.dtype==ra[k].dtype for k,v in pa.items()))
        self.assertEqual(sum(a.nbytes for a in ra.values())-sum(a.nbytes for a in pa.values()),3*d['N']*8)
        for meta,arrays in ((pm,pa),(rm,ra)):
            stream=io.BytesIO(); np.savez(stream,**arrays); stream.seek(0)
            with np.load(stream,allow_pickle=False) as z:
                result=mc._unpack(meta,z,d['N'])
            self.assertTrue(np.array_equal(result['central_axis'],d['central_axis']))
            self.assertEqual(set(result['rw']),set(mc.PRODUCTION_REGIONS if meta['profile']=='production' else mc.REGIONS))
            self.assertTrue(np.array_equal(result['armw'],d['armw']))
            self.assertEqual(result['natural'],d['natural'])
            restored=types.SimpleNamespace()
            with contextlib.redirect_stdout(io.StringIO()): axis=mc.restore_axis(restored,result)
            self.assertTrue(np.array_equal(axis,d['central_axis']))
            self.assertEqual(restored.central_axis_available,True)
            if meta['profile']=='production': self.assertEqual(restored.blend_bone_graph,{})
            else: self.assertEqual(restored.blend_bone_graph,rm['central_bone_graph'])

    def test_missing_stickman_and_axis(self):
        d=fixture(stickman=False,available=False); m,a=mc._pack(d); out=mc._unpack(m,a,d['N'])
        self.assertFalse(any(k.startswith('rw_') for k in a));self.assertIsNone(out['rw'])
        self.assertEqual(out['central_axis'].shape,(0,3))
        ctx=types.SimpleNamespace()
        with contextlib.redirect_stdout(io.StringIO()): mc.restore_axis(ctx,out)
        self.assertFalse(ctx.central_axis_available)

    def test_reject_corrupt_data(self):
        d=fixture(); m,a=mc._pack(d)
        for key in ('rw_torso','armw','central_axis','face_0'):
            bad=dict(a);bad.pop(key)
            with self.assertRaises((ValueError,KeyError)): mc._unpack(m,bad,d['N'])
        for axis in (np.array([[1.,2.,3.]]),np.array([[1.,2.,70.],[1.,2.,30.]]),np.array([[1.,2.,30.],[np.nan,2.,70.]])):
            with self.assertRaises(ValueError): mc._unpack(m,dict(a,central_axis=axis),d['N'])
        with self.assertRaises(ValueError): mc._unpack(dict(m,central_axis_available=False),a,d['N'])
        with self.assertRaises(ValueError): mc._unpack(dict(m,central_bone_graph={}),a,d['N'])
        with self.assertRaises(ValueError): mc._unpack(m,dict(a,rw_head=np.zeros(d['N'])),d['N'])
        with self.assertRaises(ValueError): mc._unpack(m,dict(a,rw_torso=np.full(d['N'],np.nan)),d['N'])

    def test_manifest_save_load_and_frame(self):
        d=fixture(); expected={'schema':mc.SCHEMA,'mesh_hash':'mesh','analysis_hash':'analysis','settings_hash':'wardrobe'}
        with tempfile.TemporaryDirectory() as root:
            directory=Path(root);(directory/'context').mkdir()
            def read_json(path,default): return json.loads(Path(path).read_text()) if Path(path).exists() else default
            def atomic_json(path,data): Path(path).write_text(json.dumps(data,allow_nan=False))
            def sha256(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()
            source=types.SimpleNamespace(assert_unchanged=lambda:{'application_hash':'test','frame_hash':'test-frame'})
            with patch.dict(sys.modules,{'source_versions':source}), patch.multiple(mc.storage,
                is_private=lambda owner:False,mod_cache_dir=lambda owner:directory,existing_cache_dir=lambda owner:directory,lock=lambda p:contextlib.nullcontext(),
                read_json=read_json,atomic_json=atomic_json,sha256=sha256,now=lambda:'test'), patch.object(mc,'key',return_value=expected),contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(mc.save('mod',expected,d))
                out=mc.load('mod',expected,d['N']);self.assertIsNotNone(out)
                self.assertEqual(set(out['rw']),set(mc.PRODUCTION_REGIONS))
                self.assertIsNone(mc.load('mod',dict(expected,settings_hash='changed'),d['N']))
                self.assertFalse(mc.save('mod',expected,fixture('research')))
                axis={sign:(np.array([1.,2.]),np.array([3.,4.]),np.array([5.,6.])) for sign in (-1,1)}
                self.assertTrue(mc.save_frame('mod',expected,axis,None,None))
                frame=mc.load_frame('mod',expected);self.assertIsNotNone(frame)
                self.assertTrue(np.array_equal(frame['axis'][1][0],axis[1][0]))
                manifest=read_json(directory/'cache.json',{})
                self.assertEqual(manifest['morphology_context']['schema'],3)
                self.assertNotIn('central_bone_graph',manifest['morphology_context']['data'])
                # A legacy context cannot be interpreted as the reduced schema.
                old=copy.deepcopy(manifest); old['morphology_context']['schema']=2
                old['morphology_context']['integrity']=mc._seal(old['morphology_context'])
                atomic_json(directory/'cache.json',old)
                self.assertIsNone(mc.load('mod',expected,d['N']))
                atomic_json(directory/'cache.json',manifest)
                with (directory/'context'/'anatomy.npz').open('ab') as f: f.write(b'corrupt')
                self.assertIsNone(mc.load('mod',expected,d['N']))

if __name__=='__main__': unittest.main()

"""060: real on-disk isolation with synthetic geometry and stubbed engine."""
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
import cache_storage as storage
import experiment_cache as ec
import experiment_worker as worker
import detection_cache as dc
import morphology_context as mc
from analysis_context import AnalysisOptions, analysis_options


class IsolatedCache(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name); self.source=self.root/'source'; self.source.mkdir()
        (self.source/'Meshes').mkdir();(self.source/'Meshes'/'Position.buf').write_bytes(b'original')
        (self.source/'mod.ini').write_text('test',encoding='utf8')
        storage.atomic_json(self.source/'thicc.json',{'skin':['body'],'anatomy':['body']})
        self.patch=patch.object(storage,'CACHE_ROOT',self.root/'cache'); self.patch.start();self.addCleanup(self.patch.stop)
        self.one=self.root/'one';self.two=self.root/'two';worker.prepare_snapshot(self.source,self.one);worker.prepare_snapshot(self.source,self.two)
        self.expected={'schema':3,'mesh_hash':'mesh','analysis_hash':'analysis','settings_hash':'settings','experiment_ini_hash':'ini'}

    def test_snapshot_never_initializes_production(self):
        self.assertFalse((storage.CACHE_ROOT/'mods').exists())
        self.assertEqual(storage.read_section(self.one,'thicc.json'),{'skin':['body'],'anatomy':['body']})
        self.assertFalse((self.one/'thicc_detection_cache.json').exists())
        self.assertEqual(storage.read_json(self.one/'.thicc-experiment-origin.json',{})['source'],str(self.source.resolve()))
        self.assertTrue((self.source/'thicc.json').exists())
        with self.assertRaises(ValueError):
            with ec.activate(self.source,self.source): pass

    def test_distinct_paths_and_scope(self):
        self.assertFalse(ec.active(self.one))
        with ec.activate(self.one):
            a=ec.directory(self.one,self.expected,'analysis')
            ec.write(self.one,'thicc_analysis_cache.json',self.expected,{'result':'first'})
            self.assertTrue(ec.active(self.one));self.assertFalse(ec.active(self.two))
            self.assertNotEqual(a,ec.directory(self.one,dict(self.expected,analysis_hash='research'),'analysis'))
            self.assertNotEqual(a,ec.directory(self.one,dict(self.expected,settings_hash='new'),'analysis'))
            self.assertNotEqual(a,ec.directory(self.one,dict(self.expected,experiment_ini_hash='new'),'analysis'))
            self.assertNotEqual(a,ec.directory(self.one,self.expected,'detection'))
        with ec.activate(self.two):
            self.assertEqual(a,ec.directory(self.two,self.expected,'analysis'))
            self.assertEqual(ec.read(self.two,'thicc_analysis_cache.json',self.expected),{'result':'first'})
            self.assertEqual(ec.read(self.two,'thicc_analysis_cache.json',dict(self.expected,settings_hash='new')), {})
        self.assertFalse(ec.active(self.two))
        self.assertFalse((storage.CACHE_ROOT/'mods').exists())
        self.assertFalse((self.one/'thicc_analysis_cache.json').exists())
        with self.assertRaises(ValueError):ec.directory(self.one,self.expected,'analysis')

    def test_real_diagnose_router(self):
        source=types.SimpleNamespace(session=lambda **kw:None,assert_unchanged=lambda:{'application_hash':'test','frame_hash':'test-frame'})
        engine=types.SimpleNamespace(DEFAULT_CFG={},normalize_legacy_part_names=lambda *a:None)
        fusion=types.SimpleNamespace(DeferredARFEvidence=type('DeferredARFEvidence',(dict,),{}))
        calls=[]
        def runner(m,mode,automatic_proposal=False):
            calls.append(m)
            return dict(parts=[['body','skin',0,100,100,'torso']],cfg={'skin':['body'],'anatomy':['body']},landmarks={},natural={},draw_meta={},role_evidence={},ready=True,subparts={},split_parents=[],full_body={},ini=str(Path(m)/'mod.ini'),warnings=[])
        def find(m):return str(Path(m)/'mod.ini')
        def hashes(*a,**kw):return {'mesh_hash':'mesh','detectors_hash':'det','classifier_hash':'c','analysis_hash':AnalysisOptions().analysis_profile,'experiment_ini_hash':'ini'}
        with patch.dict(sys.modules,{'source_versions':source,'thicc_edit':engine,'detection002.fusion':fusion}),patch.object(dc,'hashes',side_effect=hashes),contextlib.redirect_stdout(io.StringIO()):
            with ec.activate(self.one):
                dc.diagnose(self.one,runner,find,force=True,automatic_proposal=False)
            with ec.activate(self.two):
                hit=dc.diagnose(self.two,runner,find)
                self.assertEqual(hit['_cache']['source'],'full_cache');self.assertEqual(len(calls),1)
                self.assertEqual(hit['ini'],find(self.two))
                cfg=storage.read_section(self.two,'thicc.json');cfg['amounts']={'hips':2};storage.write_section(self.two,'thicc.json',cfg)
                self.assertEqual(dc.diagnose(self.two,runner,find)['_cache']['source'],'full_cache')
                research=AnalysisOptions(analysis_profile='research')
                self.assertEqual(dc.diagnose(self.two,runner,find,options=research)['_cache']['source'],'real')
                self.assertEqual(len(calls),2)
                cfg['freeze']=['shirt'];storage.write_section(self.two,'thicc.json',cfg)
                dc.diagnose(self.two,runner,find)
                self.assertEqual(len(calls),3)
                self.assertEqual(storage.read_section(self.two,'thicc.json'),cfg)
        self.assertFalse((storage.CACHE_ROOT/'mods').exists())

    def test_context_save_restore_and_reject(self):
        N=6;tri=np.arange(N).reshape(-1,3); axis=np.array([[1.,0.,30.],[1.,0.,70.]])
        graph={'central_axis_available':True,'axis_anchors':[{'xyz':r.tolist()} for r in axis], 'height':100.,'search_seed_x':1.,'nodes':[{'xyz':r.tolist()} for r in axis], 'stickman_complete':True,'local_centroids':[], 'edges':[]}
        d=dict(options=AnalysisOptions(analysis_profile='research'),DRAWS={'body':(0,N)},tris=lambda n:tri,skin_v=np.arange(N),skin_core=np.arange(N),skin_tri=tri,armw=np.ones(N),rw={n:np.ones(N) for n in mc.REGIONS},child_parent={'body':'body'},SKIN=['body'],GARMENTS=[],freeze=set(),auto_frozen=[],morphology_refs=['body'],reference={'active':['body'],'uncertain':[]},H=100.,L={'waist':70.},natural={'waist':70.},arm_note='test',anatomy_names=['body'],cfg={'anatomy':['body'],'virtual_subparts':{}},context=types.SimpleNamespace(blend_bone_graph=graph),central_axis=axis,N=N,ini=str(self.one/'mod.ini'),context_input_cfg={})
        source=types.SimpleNamespace(assert_unchanged=lambda:{'application_hash':'test','frame_hash':'test-frame'})
        with patch.dict(sys.modules,{'source_versions':source}),patch.object(mc,'key',return_value=self.expected),contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(mc.save(self.one,self.expected,d))
            with ec.activate(self.one): self.assertTrue(mc.save(self.one,self.expected,d))
            with ec.activate(self.two):
                data=mc.load(self.two,self.expected,N);self.assertIsNotNone(data)
                self.assertEqual(data['profile'],'research');self.assertEqual(set(data['rw']),set(mc.REGIONS));self.assertTrue(np.array_equal(data['central_axis'],axis))
                self.assertIsNone(mc.load(self.two,dict(self.expected,settings_hash='new'),N))
                frame={s:(np.array([1.,2.]),np.array([3.,4.]),np.array([5.,6.])) for s in (-1,1)}
                self.assertTrue(mc.save_frame(self.two,self.expected,frame,None,None))
                self.assertIsNotNone(mc.load_frame(self.two,self.expected))
                (ec.context_directory(self.two,self.expected)/'context'/'anatomy.npz').write_bytes(b'bad')
                self.assertIsNone(mc.load(self.two,self.expected,N))
            self.assertIsNone(mc.load(self.two,self.expected,N))
        self.assertFalse((storage.CACHE_ROOT/'mods').exists())

if __name__=='__main__':unittest.main()

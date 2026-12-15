"""062: exercise the production transaction with disk-backed isolated test storage."""
import contextlib, copy, io, json, sys, tempfile, types, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
import cache_storage as storage
import morphology_context as mc
import detection_cache as dc
import context_keys as keys
from analysis_context import AnalysisOptions

class PublicationTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.mod=Path(temp.name)/'mod'; self.mod.mkdir()
        self.directory=Path(temp.name)/'cache'; (self.directory/'context').mkdir(parents=True)
        self.index=self.directory/'cache.json'; self.ini=str(self.mod/'mod.ini')
        self.settings={'skin':['body'],'anatomy':['body']}
        storage.atomic_json(self.index,{'settings':self.settings,'history':['keep']})
        self.opts=AnalysisOptions()
        engine=types.SimpleNamespace(DEFAULT_CFG={},parse_draws=lambda *a:{'body':(0,6)},normalize_legacy_part_names=lambda *a:None)
        version=types.SimpleNamespace(assert_unchanged=lambda:{'application_hash':'test'})
        self.enter(patch.dict(sys.modules,{'thicc_edit':engine,'source_versions':version}))
        self.enter(patch('wwmi_ini.parse_draws', return_value={'body':(0,6)}))
        self.enter(patch.object(storage,'mod_cache_dir',return_value=self.directory))
        self.enter(patch.object(storage,'existing_cache_dir',return_value=self.directory))
        self.enter(patch.object(keys,'hashes',return_value={'mesh_hash':'mesh','analysis_hash':'analysis','detectors_hash':'det','classifier_hash':'class'}))
        self.enter(contextlib.redirect_stdout(io.StringIO()))
    def enter(self,cm):
        value=cm.__enter__();self.addCleanup(cm.__exit__,None,None,None);return value
    def stage(self, cfg=None, offset=0.):
        n=6;tri=np.arange(n).reshape(-1,3);axis=np.array([[offset,0.,30.],[offset,0.,70.]])
        d=dict(options=self.opts,DRAWS={'body':(0,n)},tris=lambda name:tri,skin_v=np.arange(n),skin_core=np.arange(n),skin_tri=tri,armw=np.ones(n),rw={r:np.ones(n) for r in mc.REGIONS},child_parent={'body':'body'},SKIN=['body'],GARMENTS=[],freeze=set(),auto_frozen=[],morphology_refs=['body'],reference={'active':['body'],'uncertain':[]},H=100.,L={'waist':70.},natural={'waist':70.},arm_note='test',anatomy_names=['body'],cfg={'anatomy':['body'],'virtual_subparts':{}},context=types.SimpleNamespace(blend_bone_graph={}),central_axis=axis,N=n,ini=self.ini,context_input_cfg=cfg if cfg is not None else self.settings)
        return mc.stage_analysis(self.mod,d)
    def wrapper(self):
        return dc.wrap({'result':{'parts':[['body','skin']], 'landmarks':{'waist':70.},'split_parents':[],'subparts':{}}})
    def publish(self,record,cfg=None,accept=False):
        return mc.publish_analysis(self.mod,self.ini,self.opts,self.settings,cfg or self.settings,self.wrapper(),record,accept=accept)
    def test_preserve_and_restore(self):
        before=self.index.read_bytes();r=self.stage();self.assertEqual(before,self.index.read_bytes());self.assertTrue(self.publish(r))
        data=mc.load(self.mod,mc.normalized_key(self.mod,self.ini,self.settings,self.opts),6)
        self.assertEqual(data['central_axis'][0,0],0.)
        self.assertEqual(storage.read_json(self.index,{})['history'],['keep'])
    def test_pending_then_accept(self):
        self.publish(self.stage());before=self.index.read_bytes()
        r=self.stage({},1.);self.assertEqual(before,self.index.read_bytes())
        new=dict(self.settings,virtual_subparts={},freeze=[],move=[])
        self.assertTrue(self.publish(r,new,True));self.assertEqual(storage.read_json(self.index,{})['settings'],new)
        data=mc.load(self.mod,mc.normalized_key(self.mod,self.ini,new,self.opts),6)
        self.assertEqual(data['central_axis'][0,0],1.)
    def test_failure_and_corruption(self):
        self.publish(self.stage());before=self.index.read_bytes();r=self.stage({},1.);new=dict(self.settings,virtual_subparts={})
        with patch.object(storage,'atomic_json',side_effect=OSError('test failure')):
            with self.assertRaises(OSError):self.publish(r,new,True)
        self.assertEqual(before,self.index.read_bytes())
        (self.directory/r['file']).write_bytes(b'bad')
        with self.assertRaises(ValueError):self.publish(r,new,True)
        self.assertEqual(before,self.index.read_bytes())
        self.assertIsNotNone(mc.load(self.mod,mc.normalized_key(self.mod,self.ini,self.settings,self.opts),6))
    def test_concurrent_settings(self):
        r=self.stage();changed=dict(self.settings,landmarks={'waist':71.});storage.atomic_json(self.index,{'settings':changed});before=self.index.read_bytes()
        with self.assertRaises(ValueError):self.publish(r)
        self.assertEqual(before,self.index.read_bytes())
if __name__=='__main__':unittest.main()

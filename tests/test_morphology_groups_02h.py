"""02H configuration ownership; no detector or geometry edits."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
import cache_storage as storage
import morphology_groups as mg
from wwmi_body_analysis import catalog,prepare_body
from test_body_discovery_02c import mesh,block

class GroupTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'source'; self.root.mkdir()
        cm=patch.object(storage,'CACHE_ROOT',Path(tmp.name)/'cache'); cm.start(); self.addCleanup(cm.stop)
        mesh(self.root,'Shared'); mesh(self.root,'Private')
        for name,folder in [('A','Shared'),('B','Shared'),('C','Private')]:
            (self.root/name).mkdir(); (self.root/name/'mod.ini').write_text(block('Main','../'+folder))
        self.data=catalog(self.root); self.inv=self.data['inventory']; self.models={}; self.keys={}
        for b in self.inv['bodies']:
            n=b['ini'][0]; self.keys[n]=b['body_key']; self.models[n]=prepare_body(self.data,b['body_key'])[0]
            storage.write_section(self.models[n],'thicc.json',{'skin':[n],'anatomy':[n],'amounts':{'hips':1 if n=='A' else 2},'landmarks':{'waist':3}})
    def load(self,n):
        cfg=storage.read_section(self.models[n],'thicc.json',{})
        return mg.load(self.root,self.inv,self.keys[n],self.models[n],cfg)
    def test_link_and_restart_preserve_body_settings(self):
        old={n:storage.read_section(m,'thicc.json') for n,m in self.models.items()}
        a=self.load('A'); self.assertTrue(a['linked']); self.assertTrue(a['messages'])
        self.assertEqual(self.load('B')['parameters'],a['parameters'])
        value={'amounts':{'hips':4},'morphology_engine':'Direct Section','engine_profiles':{'Legacy':{'amounts':{'hips':3}},'Direct Section':{'direct_depth':{'hips':2}}}}
        self.assertTrue(mg.save(a,value))
        with patch.object(storage,'_READY',set()):
            b=self.load('B'); self.assertEqual(b['parameters'],value)
            effective=mg.effective_config(old['B'],b); self.assertEqual(effective['skin'],['B']); self.assertEqual(effective['amounts'],{'hips':4})
        self.assertEqual(old,{n:storage.read_section(m,'thicc.json') for n,m in self.models.items()})
        self.assertEqual(self.load('C')['parameters']['amounts'],{'hips':2})
    def test_independent_and_stale_write(self):
        a=self.load('A'); b=self.load('B'); mg.save(a,{'amounts':{'hips':8}})
        with self.assertRaisesRegex(ValueError,'changed elsewhere'): mg.save(b,{'amounts':{'hips':9}})
        c=self.load('C'); self.assertFalse(c['linked']); mg.save(c,{'amounts':{'hips':7}})
        self.assertEqual(storage.read_section(self.models['C'],'thicc.json')['skin'],['C'])
        self.assertEqual(self.load('C')['parameters']['amounts'],{'hips':7})
        self.assertEqual(self.load('B')['parameters']['amounts'],{'hips':8})
    def test_preserve_engine_only_values(self):
        saved={'seam_guard':True,'engine_profiles':{'Legacy':{'seam_guard':True,'amounts':{'hips':1}},'Direct Section':{'direct_depth':{'hips':2}}}}
        v=mg.edited_parameters(saved,{'amounts':{'hips':5},'skin':['wrong'],'engine_profiles':{'Legacy':{'amounts':{'hips':5}}}})
        self.assertTrue(v['seam_guard']); self.assertTrue(v['engine_profiles']['Legacy']['seam_guard']); self.assertEqual(v['engine_profiles']['Direct Section'],saved['engine_profiles']['Direct Section']); self.assertNotIn('skin',v)
    def test_invalid_record_retained(self):
        a=self.load('A'); p=mg._record_path(a['identity']); p.write_text('{}'); before=p.read_bytes()
        with self.assertRaises(ValueError): self.load('B')
        self.assertEqual(p.read_bytes(),before)

if __name__=='__main__': unittest.main()

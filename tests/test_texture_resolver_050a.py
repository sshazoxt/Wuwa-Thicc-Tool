import sys
import tempfile
import unittest
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
from viewer3d import resolve_textures, load_texture_uv

class TextureResolverTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); (self.root/'Textures').mkdir(); (self.root/'Meshes').mkdir()
        self.ini=self.root/'mod.ini'
    def report(self,body,resources='',component=3):
        text=f'[TextureOverrideComponent{component}]\n'+body+'\n'+resources
        self.ini.write_text(text,encoding='utf8')
        meta={f'part{i}':{'component':component,'line':n} for i,n in enumerate([n for n,l in enumerate(text.splitlines(),1) if l.strip().lower().lstrip('; ').startswith('drawindexed')])}
        return list(resolve_textures(self.root,self.ini,metadata=meta)['parts'].values())
    def resource(self,name,file,exists=True):
        if exists: (self.root/'Textures'/file).write_bytes(b'fixture')
        return f'[{name}]\nfilename = Textures/{file}\n'
    def test_dhash(self):
        r=self.resource('ResourceTexture1','c=3 f=BC7_UNORM_SRGB.dds')+self.resource('ResourceTexture2','normal.dds')
        a=self.report('ps-t[FilterTexture1] = ref ResourceTexture1\nps-t[FilterTexture2] = ref ResourceTexture2\ndrawindexed = 3,0,0',r)
        self.assertEqual(a[0]['status'],'probable')
    def test_branches(self):
        r=self.resource('ResourceA','diffuse_A.dds')+self.resource('ResourceB','diffuse_B.dds')
        a=self.report('if $a\nps-t1 = ResourceA\ndrawindexed = 3,0,0\nelse\nps-t1 = ResourceB\ndrawindexed = 3,3,0\nendif\ndrawindexed = 3,6,0',r)
        self.assertEqual([x['status'] for x in a],['resolved','resolved','ambiguous'])
    def test_commandlist_hidden(self):
        r=self.resource('ResourceA','diffuse.dds')+'[CommandListTexture]\nps-t4 = ref ResourceA\n'
        a=self.report('run = CommandListTexture\n; drawindexed = 3,0,0\nrun = RestoreInitialTextures\ndrawindexed = 3,3,0',r)
        self.assertEqual([x['status'] for x in a],['resolved','no_local'])
    def test_legacy(self):
        r=self.resource('ResourceA','Components-3 diffuse.dds')+self.resource('ResourceB','Components-4 diffuse.dds')+'[TextureOverrideTexture1]\nthis = ResourceA\n[TextureOverrideTexture2]\nthis = ResourceB\n'
        self.assertEqual(self.report('drawindexed = 3,0,0',r)[0]['status'],'resolved')
    def test_unknown_missing(self):
        self.assertEqual(self.report('ps-t0 = ResourceA\ndrawindexed = 3,0,0',self.resource('ResourceA','abc.dds'))[0]['status'],'unknown_role')
        self.assertEqual(self.report('ps-t0 = ResourceA\ndrawindexed = 3,0,0',self.resource('ResourceA','diffuse.dds',False))[0]['status'],'missing_file')
    def test_rabbitfx(self):
        a=self.report('Resource\\RabbitFX\\Diffuse = ref ResourceA\ndrawindexed = 3,0,0',self.resource('ResourceA','hash.dds'))
        self.assertEqual(a[0]['status'],'resolved')
    def test_uv(self):
        self.ini.write_text('[ResourceTexcoordBuffer]\nfilename=Meshes/TexCoord.buf\nformat=DXGI_FORMAT_R16G16_FLOAT\nstride=16\n')
        a=np.zeros((3,8),dtype='<f2'); a[:,:2]=[[0,1],[.5,.25],[2,-1]];a.tofile(self.root/'Meshes'/'TexCoord.buf')
        np.testing.assert_array_equal(load_texture_uv(self.root,self.ini,3),a[:,:2])
        with self.assertRaises(ValueError):load_texture_uv(self.root,self.ini,4)
    def test_no_external_path(self):
        a=self.report('ps-t0 = ResourceA\ndrawindexed = 3,0,0','[ResourceA]\nfilename=../diffuse.dds\n')
        self.assertEqual(a[0]['status'],'no_local')
if __name__=='__main__': unittest.main()

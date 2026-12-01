import sys, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
import viewer3d as v

class Actor:
    def __init__(self): self.texture=None; self.color=None
    def SetTexture(self,x): self.texture=x
    def GetProperty(self): return self
    def SetColor(self,*x): self.color=x

class Texture:
    def SetRepeat(self,x): self.repeat=x
    def SetInterpolate(self,x): self.interpolate=x

class Tests(unittest.TestCase):
    def test_modes(self):
        for mode in ('Original','Current','Preview'): self.assertTrue(v.texture_mode_allowed(mode))
        for mode in ('Comparison','Displacement'): self.assertFalse(v.texture_mode_allowed(mode))
        self.assertFalse(v.texture_mode_allowed('Current',True))
    def test_uv_ids_and_flip(self):
        raw=np.array([[0,0],[.25,.7],[2,-1]],np.float32)
        np.testing.assert_allclose(v.display_uv(raw,[2,0]),[[2,2],[0,1]])
        np.testing.assert_array_equal(raw,[[0,0],[.25,np.float32(.7)],[2,-1]])
    def test_partial_and_unload(self):
        a,b=Actor(),Actor(); m,n=SimpleNamespace(),SimpleNamespace()
        parts=[('body',np.array([1,0]),m,a,'#fff'),('face',np.array([0]),n,b,'#fff')]
        report={'parts':{'body':{'status':'resolved','path':'body.dds'},'face':{'status':'no_local','path':None}},'warnings':[]}
        tex=object(); log=[]; pv=SimpleNamespace(Color=lambda c:SimpleNamespace(float_rgb=(.5,.6,.7)))
        with patch.dict(sys.modules,{'pyvista':pv}),patch.object(v,'resolve_textures',return_value=report),patch.object(v,'load_positions',return_value=np.zeros((2,3))),patch.object(v,'load_texture_uv',return_value=np.array([[0,0],[1,1]])):
            self.assertEqual(v.apply_view_textures('.', 'mod.ini',parts,SimpleNamespace(get=lambda p:tex),log.append),1)
            self.assertIs(a.texture,tex); self.assertIsNone(b.texture)
            self.assertTrue(any('No local texture available' in x for x in log))
            np.testing.assert_array_equal(m.active_texture_coordinates,[[1,0],[0,1]])
            v.clear_view_textures(parts); self.assertIsNone(a.texture); self.assertEqual(a.color,(.5,.6,.7))
    def test_decode_cache_and_invalidate(self):
        from PIL import Image
        calls=[]
        def make(p): calls.append(p.copy()); return Texture()
        with tempfile.TemporaryDirectory() as d,patch.dict(sys.modules,{'pyvista':SimpleNamespace(numpy_to_texture=make)}):
            path=Path(d)/'albedo.dds'; Image.new('RGB',(4,4),'red').save(path)
            cache=v.TextureCache(100); a=cache.get(path); self.assertIs(a,cache.get(path)); self.assertEqual(len(calls),1)
            Image.new('RGB',(4,4),'blue').save(path); self.assertIsNot(a,cache.get(path)); self.assertEqual(len(calls),2)
            self.assertEqual(cache.total,48); self.assertEqual(tuple(calls[-1][0,0]),(0,0,255))
    def test_uv_failure_does_not_stop_view(self):
        a=Actor(); log=[]; pv=SimpleNamespace(Color=lambda c:SimpleNamespace(float_rgb=(.5,.6,.7)))
        report={'parts':{'body':{'status':'resolved','path':'body.dds'}},'warnings':[]}
        with patch.dict(sys.modules,{'pyvista':pv}),patch.object(v,'resolve_textures',return_value=report),patch.object(v,'load_positions',return_value=np.zeros((2,3))),patch.object(v,'load_texture_uv',side_effect=ValueError('bad stride')):
            self.assertEqual(v.apply_view_textures('.', 'mod.ini',[('body',np.array([0]),SimpleNamespace(),a,'#fff')],None,log.append),0)
            self.assertIsNone(a.texture); self.assertTrue(any('bad stride' in x for x in log))
if __name__=='__main__':unittest.main()

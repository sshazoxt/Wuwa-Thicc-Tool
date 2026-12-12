"""02J-D: mixed physical backups, conservative skips, and atomic failure."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
import cache_storage as storage
import wwmi_body_output as output
from wwmi_body_analysis import catalog, prepare_body, body_directory
from test_body_discovery_02c import mesh, block


class SmartRestoreTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'source'; self.root.mkdir()
        p=patch.object(storage,'CACHE_ROOT',Path(tmp.name)/'cache'); p.start(); self.addCleanup(p.stop)
        for name in ('Shared','Exclusive'):
            mesh(self.root,name)
            (self.root/name/'BlendRemapVertexVG.buf').write_bytes(bytes(3*8*2))
        for name in ('A','B'):
            folder=self.root/name; folder.mkdir()
            ini=block('Main','../Shared')+'[ResourceMainGlobal]\nfilename = ../Shared/BlendRemapVertexVG.buf\n'
            if name=='B': ini+=block('Alt','../Exclusive',4)+'[ResourceAltGlobal]\nfilename = ../Exclusive/BlendRemapVertexVG.buf\n'
            (folder/'mod.ini').write_text(ini)
        self.data=catalog(self.root)
        self.keys={b['ini'][0]:b['body_key'] for b in self.data['inventory']['bodies']}
        self.models={k:Path(prepare_body(self.data,key)[0]) for k,key in self.keys.items()}
        self.shared=self.root/'Shared/Position.buf'
        self.exclusive=self.root/'Exclusive/Position.buf'
        self.original=self.shared.read_bytes()
        self.changed=bytes([1])+self.original[1:]
    def backup_and_modify(self,path):
        Path(str(path)+'.orig').write_bytes(path.read_bytes())
        path.write_bytes(bytes([1])+path.read_bytes()[1:])
    def restore(self):
        return output.run(self.root,self.keys['A'],'restore',{})
    def snapshot(self):
        return {p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
    def test_mixed_restore_skips_verified_original(self):
        self.backup_and_modify(self.shared)
        result=self.restore()
        self.assertEqual(result['changed'],1)
        self.assertEqual(result['physical'],4)
        self.assertEqual(result['skipped_without_backup'],3)
        self.assertEqual(self.shared.read_bytes(),self.original)
        self.assertFalse(Path(str(self.exclusive)+'.orig').exists())
        self.assertEqual(result['warnings'],[])
    def test_all_original_no_install_or_refresh(self):
        before=self.snapshot()
        with patch.object(output,'install') as install,patch('wwmi_body_analysis.prepare_body') as refresh:
            result=self.restore()
        self.assertEqual(result['changed'],0); self.assertEqual(result['skipped_without_backup'],4)
        install.assert_not_called(); refresh.assert_not_called()
        self.assertEqual(before,self.snapshot())
    def test_changed_missing_backup_blocks_entire_transaction(self):
        self.backup_and_modify(self.shared)
        self.exclusive.write_bytes(self.changed)
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,'differs from cached baseline'):
            self.restore()
        self.assertEqual(before,self.snapshot())
    def test_recorded_backup_lost_blocks_even_when_bytes_equal(self):
        backup=Path(str(self.exclusive)+'.orig'); backup.write_bytes(self.exclusive.read_bytes())
        prepare_body(catalog(self.root),self.keys['B'])
        backup.unlink(); self.backup_and_modify(self.shared)
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,'previously recorded'):
            self.restore()
        self.assertEqual(before,self.snapshot())
    def test_missing_snapshot_blocks_unknown_original(self):
        import shutil
        shutil.rmtree(self.models['B'])
        self.backup_and_modify(self.shared)
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,'no verified unchanged baseline'):
            self.restore()
        self.assertEqual(before,self.snapshot())
    def test_changed_canonical_evidence_blocks(self):
        p=self.models['B']/'Meshes/Position.buf'; p.write_bytes(p.read_bytes()+b'bad')
        before=self.snapshot()
        with self.assertRaisesRegex(ValueError,'Prepared original evidence changed'):
            self.restore()
        self.assertEqual(before,self.snapshot())
    def test_skip_source_stamps_checked_during_transaction(self):
        self.backup_and_modify(self.shared)
        before=self.shared.read_bytes()
        real=output.install
        def concurrent(outputs,stamps,stamp_files,**kwargs):
            self.exclusive.write_bytes(self.changed)
            return real(outputs,stamps,stamp_files,**kwargs)
        with patch.object(output,'install',side_effect=concurrent):
            with self.assertRaisesRegex(ValueError,'resources or settings changed'):
                self.restore()
        self.assertEqual(self.shared.read_bytes(),before)

if __name__=='__main__': unittest.main()

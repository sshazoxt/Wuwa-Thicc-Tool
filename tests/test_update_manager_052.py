"""Offline tests for release metadata, verified package and rollback."""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import subprocess
import unittest
from unittest.mock import patch
import zipfile
import hashlib

SPEC=importlib.util.spec_from_file_location('update_manager',Path(__file__).resolve().parents[1]/'update_manager.py')
u=importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(u)


def release(tag='v2.2.11',**changes):
    name='Thicc_Tool-v'+tag.lstrip('v')+'.zip'
    data={'tag_name':tag,'draft':False,'prerelease':False,'body':'Notes','assets':[{'name':name,'browser_download_url':f'{u.RELEASES}/download/{tag}/{name}','digest':'sha256:'+'a'*64,'size':4}]}
    data.update(changes); return data


REQUIRED=['VERSION','Thicc_tool.bat','update_manager.py','update_launcher.ps1','thicc_tool/thicc_tool_gui.pyw','thicc_tool/bootstrap.ps1','thicc_tool/launcher.ps1','thicc_tool/thicc_edit.py','thicc_tool/requirements.txt','thicc_tool/viewer3d.py']

class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.work=Path(self.tmp.name); self.root=self.work/'tool'; self.root.mkdir(); self.stage=self.work/'stage'; self.stage.mkdir(); self.backup=self.work/'backup'; self.backup.mkdir()
        (self.root/'VERSION').write_text('2.2.10')
    def tearDown(self): self.tmp.cleanup()
    def package(self,extra=(),version='2.2.11'):
        f=self.work/'release.zip'
        with zipfile.ZipFile(f,'w') as z:
            for n in REQUIRED: z.writestr(n,version if n=='VERSION' else 'new content: '+n)
            for n,v in extra:z.writestr(n,v)
        return f
    def test_version_numeric_not_lexicographic(self):
        self.assertGreater(u.version_tuple('v2.2.10'),u.version_tuple('2.2.9'))
        self.assertEqual(u.release_status(release('v2.2.9'),'2.2.10')['state'],'current')
        self.assertEqual(u.release_status(release(),'2.2.10')['state'],'available')
    def test_no_release_or_prerelease(self):
        self.assertEqual(u.release_status(None,'2.2.10')['state'],'none')
        self.assertEqual(u.release_status(release(prerelease=True),'2.2.10')['state'],'none')
    def test_no_asset_or_wrong_asset_url(self):
        self.assertFalse(u.release_status(release(assets=[]),'2.2.10')['installable'])
        r=release(); r['assets'][0]['browser_download_url']='https://example.org/anything.zip'; self.assertFalse(u.release_status(r,'2.2.10')['installable'])
    def test_offline_nonfatal(self):
        with patch.object(u,'read_release',side_effect=OSError('offline')):
            self.assertEqual(u.check(self.root)['state'],'error')
    def test_checksum_download(self):
        data=b'test'; info=u.release_status(release(),'2.2.10'); info['sha256']=hashlib.sha256(data).hexdigest(); info['asset']['size']=len(data)
        with patch.object(u,'request',return_value=io.BytesIO(data)):u.fetch_archive(info,self.work/'download.zip')
        info['sha256']='f'*64
        with patch.object(u,'request',return_value=io.BytesIO(data)):
            with self.assertRaises(ValueError):u.fetch_archive(info,self.work/'bad.zip')
    def test_path_protection(self):
        for n in ('../outside.py','thicc_tool/../outside.py','C:/test.py','thicc_tool/.venv/x.py','cache/mods/cache.json','thicc_tool/thicc_tool_settings.json','thicc_tool/.thicc_environment.lock','thicc_tool/Meshes/Position.buf','thicc_tool/CON.py','thicc_tool/x.py:stream','thicc_tool/x.py.','thicc_tool/Textures/a.png'):
            with self.subTest(n=n),self.assertRaises(ValueError):u.safe_rel(n)
    def test_duplicate_paths(self):
        f=self.package([('thicc_tool/VIEWER3D.py','duplicate')]);
        with self.assertRaises(ValueError):u.stage_zip(f,self.stage,'2.2.11')
    def test_package_version_mismatch(self):
        f=self.package(version='2.2.12')
        with self.assertRaises(ValueError):u.stage_zip(f,self.stage,'2.2.11')
    def test_package_missing_files(self):
        f=self.work/'partial.zip'
        with zipfile.ZipFile(f,'w') as z:z.writestr('VERSION','2.2.11')
        with self.assertRaises(ValueError):u.stage_zip(f,self.stage,'2.2.11')
    def test_success_preserves_cache_and_settings(self):
        (self.root/'thicc_tool').mkdir(); (self.root/'cache').mkdir(); (self.root/'cache'/'cache.json').write_text('history'); (self.root/'thicc_tool'/'thicc_tool_settings.json').write_text('settings'); (self.root/'thicc_tool'/'viewer3d.py').write_text('old viewer')
        files=u.stage_zip(self.package(),self.stage,'2.2.11'); self.assertEqual(str(files[-1]),'VERSION');u.install_staged(self.root,self.stage,files,self.backup)
        self.assertEqual(u.installed(self.root),'2.2.11'); self.assertEqual((self.backup/'thicc_tool'/'viewer3d.py').read_text(),'old viewer');self.assertEqual((self.root/'cache'/'cache.json').read_text(),'history');self.assertEqual((self.root/'thicc_tool'/'thicc_tool_settings.json').read_text(),'settings')
        self.assertEqual(json.loads((self.backup/'journal.json').read_text())['state'],'complete')
    def test_rollback_after_failure(self):
        (self.root/'thicc_tool').mkdir(); (self.root/'thicc_tool'/'viewer3d.py').write_text('old viewer'); (self.root/'Thicc_tool.bat').write_text('old launcher')
        files=u.stage_zip(self.package(),self.stage,'2.2.11'); original=u.replace_copy
        def fail(src,dest):
            if str(src).startswith(str(self.stage)) and dest.name=='viewer3d.py': raise OSError('injected')
            return original(src,dest)
        with patch.object(u,'replace_copy',side_effect=fail):
            with self.assertRaises(OSError):u.install_staged(self.root,self.stage,files,self.backup)
        self.assertEqual(u.installed(self.root),'2.2.10');self.assertEqual((self.root/'Thicc_tool.bat').read_text(),'old launcher');self.assertEqual((self.root/'thicc_tool'/'viewer3d.py').read_text(),'old viewer');self.assertFalse((self.root/'update_manager.py').exists());self.assertEqual(json.loads((self.backup/'journal.json').read_text())['state'],'rolled_back')
    def test_development_checkout_not_overwritten(self):
        (self.root/'.git').mkdir()
        with self.assertRaises(RuntimeError):u.install('v2.2.11',self.root)
    def test_symlink_destination(self):
        outside=self.work/'outside';outside.mkdir();(self.root/'thicc_tool').symlink_to(outside,target_is_directory=True)
        files=u.stage_zip(self.package(),self.stage,'2.2.11')
        with self.assertRaises(ValueError):u.install_staged(self.root,self.stage,files,self.backup)
        self.assertFalse((outside/'viewer3d.py').exists())
    def test_interrupted_journal_guard_and_recovery(self):
        folder=self.root/'.updates'; folder.mkdir(); backup=folder/'backup-test';backup.mkdir();(backup/'VERSION').write_text('2.2.10');(self.root/'VERSION').write_text('2.2.11');(backup/'journal.json').write_text(json.dumps({'state':'installing','records':[{'path':'VERSION','existed':True}]}))
        with self.assertRaises(RuntimeError):u.check_interrupted(self.root)
        u.recover('backup-test',self.root);self.assertEqual(u.installed(self.root),'2.2.10');self.assertEqual(u.check_interrupted(self.root),folder)

    def test_full_install_with_mocked_release(self):
        f=self.package(); data=f.read_bytes(); info=u.release_status(release(),'2.2.10'); info['sha256']=hashlib.sha256(data).hexdigest(); info['asset']['size']=len(data)
        with patch.object(u,'check',return_value=info),patch.object(u,'request',side_effect=lambda _:io.BytesIO(data)):
            u.install('v2.2.11',self.root)
        self.assertEqual(u.installed(self.root),'2.2.11'); self.assertFalse((self.root/'.updates'/'install.lock').exists());self.assertEqual(len(list((self.root/'.updates').glob('backup-*'))),1)
    def test_release_builder_uses_only_committed_tree(self):
        for n in REQUIRED:
            p=self.root/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('2.2.11' if n=='VERSION' else n)
        (self.root/'thicc_tool'/'.thicc_environment.lock').write_text('')
        subprocess.run(['git','init','-q'],cwd=self.root,check=True)
        subprocess.run(['git','add','.'],cwd=self.root,check=True)
        subprocess.run(['git','-c','user.email=test@example.invalid','-c','user.name=Test','commit','-qm','test'],cwd=self.root,check=True)
        (self.root/'VERSION').write_text('9.9.9')
        (self.root/'thicc_tool'/'thicc_tool_settings.json').write_text('private')
        dest=self.work/'dist';u.build_release(dest,self.root)
        f=dest/'Thicc_Tool-v2.2.11.zip'; self.assertTrue(f.is_file())
        with zipfile.ZipFile(f) as z:
            self.assertEqual(z.read('VERSION'),b'2.2.11');self.assertNotIn('thicc_tool/.thicc_environment.lock',z.namelist());self.assertNotIn('thicc_tool/thicc_tool_settings.json',z.namelist())
        self.assertTrue((dest/(f.name+'.sha256')).read_text().startswith(u.digest_file(f)))

if __name__=='__main__':unittest.main(verbosity=2)

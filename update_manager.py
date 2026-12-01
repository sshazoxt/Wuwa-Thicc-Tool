"""052: stable GitHub Release updater for packaged Thicc Tool installs.
Stdlib only. No mod/cache/environment files are managed by this updater.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
REPO = 'sshazoxt/Wuwa-Thicc-Tool'
API = f'https://api.github.com/repos/{REPO}/releases/latest'
RELEASES = f'https://github.com/{REPO}/releases'
MAX_DOWNLOAD = 512 * 1024 * 1024
MAX_EXPANDED = 1024 * 1024 * 1024
VERSION_RE = re.compile(r'v?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)\Z')
ROOT_FILES = {'VERSION', 'Thicc_tool.bat', 'update_manager.py', 'update_launcher.ps1',
              'README.md', 'LICENSE', '.gitignore', '.gitattributes'}
DIRS = {'thicc_tool', 'docs', 'tests', 'experiments'}
SUFFIXES = {'.py', '.pyw', '.ps1', '.bat', '.cmd', '.md', '.txt', '.json', '.jpg', '.jpeg', '.png', '.ico', '.svg', '.webp', '.qss', '.csv', '.npz', '.yaml', '.yml'}
BLOCK_DIRS = {'cache','logs','temp','tmp','venv','env','site-packages','__pycache__','build','dist','meshes','textures','mods','backups','original','buffers'}
BLOCK_FILES = {'thicc_tool_settings.json','thicc_environment_cache.json','thicc.json','registry.json','cache.json','thicc_analysis_cache.json','thicc_detection_cache.json','thicc_shape_cache.json','gui_error.log'}


def version_tuple(value):
    m = VERSION_RE.fullmatch(str(value).strip())
    if not m: raise ValueError('Expected stable version X.Y.Z (optional v prefix).')
    return tuple(map(int, m.groups()))


def installed(root=ROOT):
    value = (Path(root)/'VERSION').read_text(encoding='utf-8-sig').strip()
    version_tuple(value)
    return value.lstrip('v')


def request(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={
        'User-Agent':'Thicc-Tool-Updater/052', 'Accept':'application/vnd.github+json'}), timeout=8)


def read_release():
    try:
        with request(API) as response:
            return json.loads(response.read(2*1024*1024).decode('utf-8'))
    except urllib.error.HTTPError as e:
        if e.code == 404: return None
        raise


def release_status(release, local):
    version_tuple(local)
    if not release or release.get('draft') or release.get('prerelease'):
        return {'state':'none','installed':local,'url':RELEASES}
    tag = str(release.get('tag_name',''))
    remote = version_tuple(tag)
    version = tag.lstrip('v')
    expected = f'Thicc_Tool-v{version}.zip'
    assets = [a for a in release.get('assets',[]) if a.get('name') == expected]
    asset = assets[0] if len(assets)==1 else None
    prefix = f'https://github.com/{REPO}/releases/download/{tag}/'
    if asset and asset.get('browser_download_url') != prefix+expected:
        asset = None
    digest = str((asset or {}).get('digest') or '')
    sha = digest[7:].lower() if re.fullmatch(r'sha256:[0-9a-fA-F]{64}',digest) else None
    checksum = next((a for a in release.get('assets',[]) if a.get('name')==expected+'.sha256' and a.get('browser_download_url')==prefix+expected+'.sha256'),None)
    return {'state':'available' if remote>version_tuple(local) else 'current',
            'installed':local,'latest':version,'tag':tag,'url':f'{RELEASES}/tag/{tag}',
            'notes':str(release.get('body') or '')[:24000], 'asset':asset,
            'sha256':sha,'checksum':checksum,'installable':bool(asset and (sha or checksum))}


def check(root=ROOT):
    local=installed(root)
    try: return release_status(read_release(),local)
    except Exception as e: return {'state':'error','installed':local,'url':RELEASES,'error':str(e)}


def safe_rel(name):
    if '\\' in name or ':' in name or name.startswith('/') or '\x00' in name:
        raise ValueError('Unsafe archive path: '+name)
    parts = name.split('/')
    if any(not p or p in ('.','..') or p.endswith((' ','.')) or re.search(r'[<>"|?*\x00-\x1f]',p)
           or p.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))} for p in parts):
        raise ValueError('Unsafe archive path: '+name)
    if len(parts)==1 and name in ROOT_FILES: return PurePosixPath(name)
    if len(parts)<2 or parts[0] not in DIRS: raise ValueError('Unmanaged archive path: '+name)
    if any(p.startswith('.') or p.lower() in BLOCK_DIRS for p in parts[1:]): raise ValueError('Protected archive path: '+name)
    if parts[-1].lower() in BLOCK_FILES or PurePosixPath(name).suffix.lower() not in SUFFIXES:
        raise ValueError('Unmanaged archive file: '+name)
    return PurePosixPath(name)


def reparse(p):
    if p.is_symlink(): return True
    try: return bool(getattr(p.lstat(),'st_file_attributes',0)&0x400)
    except FileNotFoundError: return False


def target(root, rel):
    root=Path(root).resolve(); p=root
    for part in rel.parts:
        p=p/part
        if reparse(p): raise ValueError('Symlink/reparse point not allowed: '+str(p))
    return p


def stage_zip(archive, stage, expected):
    seen=set(); files=[]; expanded=0
    with zipfile.ZipFile(archive) as z:
        if len(z.infolist())>10000: raise ValueError('Too many archive entries.')
        for item in z.infolist():
            name=item.filename
            mode=(item.external_attr>>16)&0xffff
            if item.orig_filename != name: raise ValueError('Malformed archive path.')
            if stat.S_ISLNK(mode) or (item.create_system==0 and item.external_attr&0x400): raise ValueError('Archive symlinks/reparse points not allowed.')
            if mode and stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR): raise ValueError('Archive special files not allowed.')
            if item.is_dir(): continue  # never create unvalidated directory entries
            rel=safe_rel(name); key=str(rel).casefold()
            if key in seen: raise ValueError('Duplicate archive path: '+name)
            seen.add(key); expanded+=item.file_size
            if expanded>MAX_EXPANDED: raise ValueError('Expanded release too large.')
            dest=target(stage,rel); dest.parent.mkdir(parents=True,exist_ok=True)
            with z.open(item) as src, dest.open('xb') as out: shutil.copyfileobj(src,out)
            files.append(rel)
    required={'VERSION','Thicc_tool.bat','update_manager.py','update_launcher.ps1',
              'thicc_tool/thicc_tool_gui.pyw','thicc_tool/bootstrap.ps1','thicc_tool/launcher.ps1',
              'thicc_tool/thicc_edit.py','thicc_tool/requirements.txt','thicc_tool/viewer3d.py'}
    if not required.issubset({str(f) for f in files}): raise ValueError('Release is not a complete Thicc Tool package.')
    if installed(stage)!=expected: raise ValueError('Package VERSION does not match release tag.')
    return sorted(files,key=lambda p:(str(p)=='VERSION',str(p)))


def digest_file(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()


def fetch_archive(info, dest):
    sha=info['sha256']
    if not sha:
        with request(info['checksum']['browser_download_url']) as response:
            raw=response.read(4096).decode('ascii').strip()
        match=re.fullmatch(r'([a-fA-F0-9]{64})(?:\s+\*?'+re.escape(info['asset']['name'])+r')?',raw)
        if not match: raise ValueError('Invalid SHA-256 checksum asset.')
        sha=match[1].lower()
    size=int(info['asset'].get('size',0))
    if not 0<size<=MAX_DOWNLOAD: raise ValueError('Invalid release asset size.')
    count=0
    with request(info['asset']['browser_download_url']) as response, open(dest,'xb') as out:
        while True:
            chunk=response.read(1024*1024)
            if not chunk: break
            count+=len(chunk)
            if count>size or count>MAX_DOWNLOAD: raise ValueError('Download exceeds declared size.')
            out.write(chunk)
    if count!=size or digest_file(dest)!=sha: raise ValueError('Release download integrity check failed.')


def atomic_json(path, data):
    tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(data,indent=2),encoding='utf-8'); os.replace(tmp,path)


def replace_copy(src,dest):
    dest.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.thicc-update-',dir=dest.parent)
    os.close(fd)
    try:
        shutil.copy2(src,tmp); os.replace(tmp,dest)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def rollback(root, backup, records):
    errors=[]
    for row in reversed(records):
        try:
            rel=safe_rel(row['path']); dest=target(root,rel)
            if row['existed']:
                saved=target(backup,rel)
                saved_hash=digest_file(saved)
                if row.get('sha256') and saved_hash!=row['sha256']: raise ValueError('Backup integrity check failed: '+str(rel))
                if not dest.is_file() or digest_file(dest)!=saved_hash: replace_copy(saved,dest)
            elif dest.exists(): dest.unlink()
        except Exception as e: errors.append(str(e))
    if errors: raise RuntimeError('Rollback incomplete: '+'; '.join(errors))


def install_staged(root, stage, files, backup):
    records=[]
    for rel in files:
        dest=target(root,rel)
        if dest.exists() and not dest.is_file(): raise ValueError('Destination is not a file: '+str(dest))
        # Check parent chain before changing anything.
        for parent in dest.parents:
            if parent==Path(root).resolve(): break
            if parent.exists() and not parent.is_dir(): raise ValueError('Invalid destination parent: '+str(parent))
        existed=dest.is_file(); original_hash=None
        if existed:
            saved=target(backup,rel); saved.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(dest,saved)
            original_hash=digest_file(dest)
            if digest_file(saved)!=original_hash: raise RuntimeError('Backup verification failed.')
        records.append({'path':str(rel),'existed':existed,'sha256':original_hash})
    journal=backup/'journal.json'; atomic_json(journal,{'state':'installing','records':records})
    try:
        for rel in files: replace_copy(target(stage,rel),target(root,rel))
        for rel in files:
            if digest_file(target(stage,rel))!=digest_file(target(root,rel)): raise RuntimeError('Installed file verification failed.')
        atomic_json(journal,{'state':'complete','records':records})
    except BaseException:
        rollback(root,backup,records)
        atomic_json(journal,{'state':'rolled_back','records':records})
        raise


def check_interrupted(root):
    folder=Path(root)/'.updates'
    if reparse(folder): raise ValueError('Protected update directory is a reparse point.')
    if folder.exists():
        for p in folder.glob('backup-*/journal.json'):
            if reparse(p.parent) or reparse(p): raise ValueError('Unsafe update journal.')
            data=json.loads(p.read_text(encoding='utf-8'))
            if data.get('state')=='installing': raise RuntimeError('Interrupted installation: recover from '+str(p.parent)+' before launching.')
    return folder


def install(tag, root=ROOT):
    root=Path(root).resolve()
    if (root/'.git').exists(): raise RuntimeError('Development checkout: use Git to update, not the package installer.')
    folder=check_interrupted(root); folder.mkdir(exist_ok=True)
    lock=folder/'install.lock'
    lock.mkdir()  # exclusive; no simultaneous package installs
    try:
        check_interrupted(root)
        info=check(root)
        if info['state']!='available' or info.get('tag')!=tag or not info.get('installable'):
            raise RuntimeError('The selected stable release is not available as a verified update package.')
        with tempfile.TemporaryDirectory(prefix='stage-',dir=folder) as tmp:
            work=Path(tmp); archive=work/'release.zip'; stage=work/'package'; stage.mkdir()
            fetch_archive(info,archive); files=stage_zip(archive,stage,info['latest'])
            backup=Path(tempfile.mkdtemp(prefix='backup-',dir=folder))
            install_staged(root,stage,files,backup)
            print('Update installed:',info['latest'],'| backup:',backup,flush=True)
    finally:
        lock.rmdir()


def recover(backup_name, root=ROOT):
    root=Path(root).resolve()
    if (root/'.git').exists(): raise RuntimeError('Development checkout: recovery is not supported.')
    if not re.fullmatch(r'backup-[a-zA-Z0-9_-]+',backup_name): raise ValueError('Invalid backup directory name.')
    folder=root/'.updates'; backup=folder/backup_name; journal=backup/'journal.json'
    if any(reparse(p) for p in (folder,backup,journal)): raise ValueError('Unsafe backup path.')
    lock=folder/'install.lock'
    lock.mkdir()  # caller must remove a stale lock only after confirming all processes are closed
    try:
        data=json.loads(journal.read_text(encoding='utf-8'))
        if data.get('state')!='installing': raise RuntimeError('The journal is not an interrupted installation.')
        records=data['records']
        for row in records:
            rel=safe_rel(row['path'])
            if row['existed'] and not target(backup,rel).is_file(): raise ValueError('Missing backup: '+str(rel))
        rollback(root,backup,records)
        atomic_json(journal,{'state':'rolled_back','records':records})
        print('Interrupted update rolled back:',backup,flush=True)
    finally: lock.rmdir()


def build_release(destination, root=ROOT):
    """Package a clean committed Git tree, never working-tree mods or caches."""
    root=Path(root).resolve(); dest=Path(destination).resolve(); dest.mkdir(parents=True,exist_ok=True)
    version=subprocess.check_output(['git','show','HEAD:VERSION'],cwd=root,text=True).strip().lstrip('v')
    version_tuple(version)
    name=f'Thicc_Tool-v{version}.zip'; package=dest/name; checksum=dest/(name+'.sha256')
    if package.exists() or checksum.exists(): raise FileExistsError('Release package already exists; choose an empty destination.')
    with tempfile.TemporaryDirectory(prefix='release-build-') as temp:
        work=Path(temp); original=work/'git.zip'; filtered=work/name; stage=work/'stage'; stage.mkdir()
        with original.open('wb') as out:
            subprocess.run(['git','archive','--format=zip','HEAD'],cwd=root,stdout=out,check=True)
        with zipfile.ZipFile(original) as source, zipfile.ZipFile(filtered,'w',compression=zipfile.ZIP_DEFLATED) as output:
            for item in source.infolist():
                if item.is_dir() or item.filename=='thicc_tool/.thicc_environment.lock': continue
                safe_rel(item.filename)
                if stat.S_ISLNK((item.external_attr>>16)&0xffff): raise ValueError('Git source includes a symlink.')
                output.writestr(item,source.read(item))
        stage_zip(filtered,stage,version)
        shutil.copy2(filtered,package)
        checksum.write_text(digest_file(package)+'  '+name+'\n',encoding='ascii')
    print(package); print(checksum); print('Tag:', 'v'+version)


def main():
    p=argparse.ArgumentParser(); g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--check',action='store_true'); g.add_argument('--install'); g.add_argument('--guard',action='store_true'); g.add_argument('--recover'); g.add_argument('--build-release'); a=p.parse_args()
    if a.check: print(json.dumps(check(),ensure_ascii=True))
    elif a.guard: check_interrupted(ROOT)
    elif a.recover: recover(a.recover)
    elif a.build_release: build_release(a.build_release)
    else: install(a.install)

if __name__=='__main__':
    try: main()
    except Exception as e: print('Update error:',e,file=sys.stderr); sys.exit(1)

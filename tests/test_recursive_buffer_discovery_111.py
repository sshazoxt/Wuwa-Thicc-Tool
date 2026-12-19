"""Synthetic fixtures only; no real mod assumptions."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

PROJECT=Path(__file__).resolve().parents[1]
EXPERIMENTS=PROJECT/'experiments'
sys.path[:0]=[str(EXPERIMENTS),str(PROJECT/'thicc_tool')]
import _physical_buffer_discovery as lab
from experiment_runner import experiment_details, invocation, discover

SCRIPT=EXPERIMENTS/'111_recursive_buffer_discovery.py'


def mesh(folder, prefix='', ext='.buf', index_ext='.buf', index_dtype='<u4'):
    folder.mkdir(parents=True,exist_ok=True)
    np.array([[0.125,0.5,1.25],[2.25,0.5,1.25],[0.125,3.5,1.25], [1.5,2.5,4.5]],dtype='<f4').tofile(folder/(prefix+'Position'+ext))
    np.array([0,1,2,1,2,3],dtype=index_dtype).tofile(folder/(prefix+'Index'+index_ext))
    np.tile(np.array([1,2,3,4,-1,-2,-3,-4],dtype='i1'),(4,1)).tofile(folder/(prefix+'Vector'+ext))
    np.tile(np.array([0,1,2,3,255,0,0,0],dtype='u1'),(4,1)).tofile(folder/(prefix+'Blend'+ext))


def scan(root):
    summary,rows=lab.discover_physical(root)
    assert summary['verification']['passed'],summary['verification']
    return summary,{r['path']:r for r in rows}


@pytest.mark.parametrize('family', ['standard','multibuffer','multibody'])
def test_recursive_families_and_ini_independence(tmp_path, family, monkeypatch):
    root=tmp_path/'mod'; root.mkdir()
    mesh(root/'Meshes')
    if family=='multibuffer':
        mesh(root/'Meshes'/'nested',prefix='C5_',ext='.rawdata',index_ext='.ib',index_dtype='<u2')
    if family=='multibody':
        mesh(root/'Normal'/'Meshes',prefix='A',ext='.dat')
        mesh(root/'Transform'/'Meshes',prefix='B',ext='.asset',index_dtype='<u2')
        mesh(root/'Shared'/'Deep'/'Meshes',prefix='Shared_')
    before={p.relative_to(root).as_posix():p.read_bytes() for p in root.rglob('*') if p.is_file()}
    real=lab.open_checked
    def forbid_ini(root,rel,expected):
        assert not rel.lower().endswith('.ini')
        return real(root,rel,expected)
    monkeypatch.setattr(lab,'open_checked',forbid_ini)
    s1,r1=scan(root)
    assert s1['regular_files']==len(before)
    assert s1['verification']['hash_verified_files']==len(before)
    assert s1['confirmed_semantic_layouts']==s1['mesh_associations']==s1['bodies_interpreted']==0
    assert all(r1[n]['status']=='supported_candidate' for n in before if 'Position' in n)
    for n in before:
        if 'Index' in n:
            assert r1[n]['status']=='ambiguous'
            assert {l['layout'] for l in r1[n]['layouts']}>={'index_u16','index_u32'}
    (root/'mod.ini').write_text('[ResourcePosition]\nfilename=Meshes/Position.buf\nstride=12\n')
    _,r2=scan(root)
    (root/'mod.ini').write_bytes(b'\xff\x00 deliberately invalid ini')
    _,r3=scan(root)
    for name in before:
        assert r1[name]==r2[name]==r3[name]
        assert (root/name).read_bytes()==before[name]
    assert r3['mod.ini']['sha256'] is None
    assert r3['mod.ini']['reason']=='known_text_or_ini_extension_not_opened'


def test_ambiguous_unknown_layout_and_misleading_name(tmp_path):
    mesh(tmp_path)
    (tmp_path/'arbitrary.noextension').write_bytes((tmp_path/'Position.buf').read_bytes())
    (tmp_path/'PositionMisleading.raw').write_bytes(np.array([1,2,3,4,5,6],dtype='<u4').tobytes())
    (tmp_path/'odd.raw').write_bytes(b'\x01\x02\x03')
    (tmp_path/'empty.buf').touch()
    np.full((4,3),np.nan,dtype='<f4').tofile(tmp_path/'PositionBad.buf')
    s,r=scan(tmp_path)
    assert r['arbitrary.noextension']['status']=='ambiguous'
    assert r['PositionMisleading.raw']['status']=='ambiguous'
    assert r['PositionBad.buf']['status']=='ambiguous'
    assert r['odd.raw']['status']==r['empty.buf']['status']=='unidentified'
    assert len(r['Index.buf']['layouts'])>2
    assert s['confirmed_semantic_layouts']==0
    assert r['arbitrary.noextension']['sha256']==r['Position.buf']['sha256']
    assert r['arbitrary.noextension']['path']!=r['Position.buf']['path']


def test_backup_exclusions_and_no_external_links(tmp_path):
    root=tmp_path/'mod'; root.mkdir(); mesh(root)
    p=root/'Position.buf'; backup=root/'Position.buf.orig'; backup.write_bytes(p.read_bytes())
    (root/'Orphan.buf.orig').write_bytes(b'1234')
    (root/'mod.ini.orig').write_text('not parsed')
    (root/'texture.weird').write_bytes(b'DDS '+b'\x00'*256)
    (root/'Texture.dds').write_bytes(b'DDS '+b'\x00'*256)
    (root/'cache').mkdir(); (root/'cache'/'fake.buf').write_bytes(p.read_bytes())
    outside=tmp_path/'outside'; outside.mkdir(); mesh(outside)
    try:
        (root/'external').symlink_to(outside,target_is_directory=True)
        (root/'cycle').symlink_to(root,target_is_directory=True)
        (root/'OutsidePosition.buf').symlink_to(outside/'Position.buf')
    except OSError:
        pytest.skip('symlinks unavailable')
    s,r=scan(root)
    assert r['Position.buf.orig']['status']=='backup'
    assert r['Position.buf']['original_backup']['size_matches']
    assert not r['Position.buf']['original_backup']['layout_verified']
    assert r['Orphan.buf.orig']['backup_for'] is None
    assert r['mod.ini.orig']['sha256'] is None
    assert r['texture.weird']['reason']=='recognized_nonbuffer_header:dds'
    assert r['Texture.dds']['status']=='excluded'
    assert s['skipped_links']==3 and s['excluded_directories']==1
    assert not any(n.startswith(('external/','cycle/','cache/')) for n in r)
    assert r['OutsidePosition.buf']['sha256'] is None


def test_sample_bounds_and_full_hash(tmp_path):
    p=tmp_path/'PositionLarge.dat'; n=lab.WINDOW*4//12
    np.tile(np.array([[0.25,1.,2.],[1.25,2.,3.]],dtype='<f4'),(n//2,1)).tofile(p)
    s,r=scan(tmp_path); row=r[p.name]
    assert len(row['sample_ranges'])==3
    assert row['sample_bytes']<=3*lab.WINDOW+47<p.stat().st_size
    assert all(a['offset']%48==0 for a in row['sample_ranges'])
    assert s['verification']['first_hash_bytes']==s['verification']['second_hash_bytes']==p.stat().st_size
    assert s['verification']['hash_verified_files']==1


def test_changed_file_is_not_reported_as_verified(tmp_path,monkeypatch):
    mesh(tmp_path); p=tmp_path/'Position.buf'; old=lab.inspect_file
    def mutate(root,rel,entry):
        row,n=old(root,rel,entry)
        if rel==p.name:
            p.write_bytes(p.read_bytes()+b'\x00')
        return row,n
    monkeypatch.setattr(lab,'inspect_file',mutate)
    s,_=lab.discover_physical(tmp_path)
    assert not s['verification']['passed'] and p.name in s['verification']['changed_paths']


def test_director_metadata_and_source_only_subprocess(tmp_path):
    info=experiment_details(SCRIPT)
    assert info['source_only'] and info['batch'] and not info['writes']
    assert info['parameter_source']=='protocol' and 'analysis' not in info
    assert SCRIPT in discover(EXPERIMENTS)
    assert EXPERIMENTS/'_physical_buffer_discovery.py' not in discover(EXPERIMENTS)
    root=tmp_path/'mod'; root.mkdir(); mesh(root/'nested'); (root/'mod.ini').write_text('invalid')
    output=tmp_path/'results'
    cmd,env=invocation(SCRIPT,EXPERIMENTS,PROJECT/'thicc_tool',str(root),'')
    # Python subprocess guard: forbid project modules except experiment itself.
    guard=tmp_path/'guard'; guard.mkdir()
    (guard/'sitecustomize.py').write_text('''import sys\nfrom pathlib import Path\nclass Guard:\n    def find_spec(self, fullname, path=None, target=None):\n        if fullname.startswith(('wwmi_', 'detection', 'morphology', 'cache_storage', 'accepted_context', 'engine_input', 'analysis_context', 'experiment_worker')):\n            raise AssertionError('Forbidden import: '+fullname)\n        return None\nsys.meta_path.insert(0,Guard())\n''')
    env['PYTHONPATH']=str(guard)+os.pathsep+env['PYTHONPATH']
    env.update(THICC_EXPERIMENT_SOURCE_MOD=str(root),THICC_EXPERIMENT_OUTPUT=str(output),THICC_PARAMETER_MODE='protocol',THICC_EXPERIMENT_MODE='batch')
    result=subprocess.run(cmd,env=env,cwd=EXPERIMENTS,capture_output=True,text=True,timeout=30)
    assert result.returncode==0,result.stdout+result.stderr
    assert '[Experiment 111 - Recursive Buffer Discovery] completed.' in result.stdout
    report=output/'111_recursive_buffer_discovery'
    summary=json.loads((report/'111_summary.json').read_text())
    assert summary['verification']['passed'] and summary['regular_files']==5
    assert (report/'111_resources.csv').is_file() and (report/'111_resources.json').is_file()
    assert not summary['ini_parsed'] and not summary['anatomy_published']
    # No output directory may be created inside the source.
    result=subprocess.run([*cmd,str(root),'--output',str(root/'bad')],env=env,cwd=EXPERIMENTS,capture_output=True,text=True,timeout=30)
    assert result.returncode!=0 and not (root/'bad').exists()


def test_python310_syntax():
    for path in (SCRIPT,EXPERIMENTS/'_physical_buffer_discovery.py'):
        ast.parse(path.read_text(encoding='utf-8'),feature_version=(3,10))

from pathlib import Path
import sys
import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'thicc_tool'),str(ROOT/'experiments')]
from _runtime_geometry_audit import runtime_root, qualified, parse_ini, inventory, inspect_definition, override_candidates, neutral_record


def write(root,name,content):
    p=root/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(content,encoding='utf-8'); return p


def runtime(tmp_path,extra=''):
    write(tmp_path,'d3dx.ini','[Include Core]\ninclude = Core/main.ini\n'+extra)
    write(tmp_path,'Core/main.ini','namespace=Runtime\n[Include Helper]\ninclude=DISABLED_helper.ini\n[CustomShaderMerge]\ncs=merge.hlsl\nrun=CommandListHelper\ndispatch=1,1,1\n')
    write(tmp_path,'Core/DISABLED_helper.ini','namespace=Runtime\n[CommandListHelper]\ncs-u6=null\n')
    write(tmp_path,'Core/merge.hlsl','// synthetic shader')
    return tmp_path


def test_root_ancestor(tmp_path):
    r=runtime(tmp_path); mod=r/'Mods'/'one'; mod.mkdir(parents=True)
    assert runtime_root(mod)==r and runtime_root(mod,r)==r


def test_absent_root(tmp_path):
    assert runtime_root(tmp_path) is None and runtime_root(tmp_path,tmp_path) is None


def test_namespace_and_named_include(tmp_path):
    r=runtime(tmp_path); inv=inventory(r)
    assert set(inv['files'])=={'d3dx.ini','Core/main.ini','Core/DISABLED_helper.ini'}
    res=inspect_definition(r'customshader\runtime\merge',inv,r)
    assert res['definitions_found']==1 and not res['missing_targets'] and not res['ia_assignments']
    assert res['shader_files'][0]['sha256'] and res['resource_or_write_commands']
    assert not res['runtime_verified']


def test_qualified_reference():
    assert qualified(r'CommandList\Other\Helper','Runtime')==r'commandlist\other\helper'
    assert qualified('CommandListHelper','Runtime')==r'commandlist\runtime\helper'


def test_recursive_duplicate_and_exclusion_evidence(tmp_path):
    r=runtime(tmp_path,'[Include Mods]\ninclude_recursive=Mods\nexclude_recursive=foo*\nexclude_recursive=DISABLED*\n')
    write(r,'Mods/one.ini','namespace=Runtime\n[CustomShaderMerge]\nvb9=null\n')
    write(r,'Mods/DISABLED_skip.ini','[CommandListSkip]\nib=null\n')
    inv=inventory(r); res=inspect_definition(r'customshader\runtime\merge',inv,r)
    assert res['definitions_found']==2 and res['duplicate_targets'] and res['ia_assignments'][0]['key']=='vb9'
    assert 'Mods/DISABLED_skip.ini' not in inv['files'] and inv['exclusions']


def test_override_can_bind_ia_through_run(tmp_path):
    r=runtime(tmp_path,'[Include Mods]\ninclude=Mods/active.ini\n')
    write(r,'Mods/active.ini','[TextureOverrideX]\nrun=CommandListX\n[CommandListX]\nif $x==1\npost ib=null\nendif\n')
    inv=inventory(r); res=override_candidates(inv,r)
    assert res['candidate_sections']==1 and res['flag_counts']['ia_assignments']==1
    assert res['flagged_examples'][0]['ia_assignments'][0]['phase']=='post'
    assert not res['slot_hashes_known'] and not res['runtime_verified']


def test_missing_and_cycle(tmp_path):
    r=runtime(tmp_path); write(r,'Core/DISABLED_helper.ini','namespace=Runtime\n[CommandListHelper]\nrun=CommandListHelper\nrun=CommandListMissing\n')
    res=inspect_definition(r'customshader\runtime\merge',inventory(r),r)
    assert res['missing_targets']==[r'commandlist\runtime\missing'] and res['cycles_or_depth']


def test_unsupported_scope_and_missing(tmp_path):
    r=runtime(tmp_path,'[Include X]\ninclude=../outside.ini\ninclude=absent.ini\ninclude=Core/merge.hlsl\n')
    assert {i['kind'] for i in inventory(r)['issues']}=={'outside_runtime_root','read_error','non_ini_include'}


def test_file_limit(tmp_path):
    r=runtime(tmp_path); assert any(i['kind']=='file_limit' for i in inventory(r,max_files=1)['issues'])


def test_neutral_not_writable():
    r=neutral_record(dict(source_section='s',source_file='f',source_line=1,component=5,count=3,start=0,base_vertex=0,status='incoming_geometry_evidence',hazards=[]))
    assert r['preparation_blocking'] and not r['runtime_verified'] and r['writable_destinations']==[] and r['canonical_vertex_mapping'] is None


def test_parse_keeps_duplicate_definitions():
    ns,sec=parse_ini('namespace=A\n[CommandListX]\nib=null\n[CommandListX]\nvb0=null\n')
    assert ns=='A' and len(sec)==2

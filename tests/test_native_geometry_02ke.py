from pathlib import Path
import sys
import pytest

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'thicc_tool'),str(ROOT/'experiments')]
from _native_geometry_evidence import collect, evidence_for, SLOTS
from wwmi_draw_resources import analyze


def fixture(tmp_path, commands, tail='', *, start=12, count=12, draw='3, 15, 0'):
    ini=tmp_path/'mod.ini'
    ini.write_text('[TextureOverrideComponent3]\nhash = abc12345\n'
                   f'match_first_index = {start}\nmatch_index_count = {count}\n'
                   +commands+'\ndrawindexed = '+draw+'\n'+tail,encoding='utf-8')
    from wwmi_draw_resources import read_sections
    sec=read_sections(ini); report=analyze(ini)
    d=next(d for d in report['draws'] if d['source_section']=='textureoverridecomponent3')
    evidence=evidence_for(d,sec,collect(sec,['textureoverridecomponent3'],report['resources']))
    return d,evidence


def test_incoming_no_external(tmp_path):
    d,e=fixture(tmp_path,'handling = skip\nps-t0 = ResourceTexture', '[ResourceTexture]\nfilename = missing.dds\n')
    assert d['validation']=='unresolved'  # production is not bypassed
    assert e['status']=='incoming_geometry_evidence'
    assert e['strict_incoming'] and e['match_range_contained']


@pytest.mark.parametrize('operation',['run = CustomShader\\external\\dispatch','checktextureoverride = vs-cb4','post vb0 = null'])
def test_external_uncertainty(tmp_path,operation):
    _,e=fixture(tmp_path,operation)
    assert e['status']=='incoming_geometry_candidate_runtime_unverified'
    assert e['authored_incoming'] and not e['strict_incoming'] and e['hazards']


def test_save_restore_on_conditional_call(tmp_path):
    tail='[ResourceSave]\n[ResourceReplacement]\nfilename = mesh.bin\n[CommandListReplace]\n'
    tail+='ResourceSave = ref vb0\nvb0 = ResourceReplacement\nvb0 = ref ResourceSave\n'
    _,e=fixture(tmp_path,'if $choice == 1\nrun = CommandListReplace\nendif',tail)
    assert e['status']=='incoming_geometry_evidence'


def test_replacement_and_missing_file_not_native(tmp_path):
    _,e=fixture(tmp_path,'vb0 = ResourceReplacement','[ResourceReplacement]\nfilename = missing.buf\n')
    assert e['status']=='replacement_or_mixed_candidate'
    assert not e['authored_incoming']


def test_mixed_branch_not_native(tmp_path):
    _,e=fixture(tmp_path,'if $choice == 1\nib = ResourceReplacement\nendif','[ResourceReplacement]\nfilename = missing.ib\n')
    assert e['status']=='replacement_or_mixed_candidate'
    assert 'entry:ib' in e['observations'][0]['authored']['ib']


@pytest.mark.parametrize('draw',['3, 9, 0','6, 21, 0','3, 15, 1','2, 15, 0'])
def test_outside_match_range_or_noncanonical_draw(tmp_path,draw):
    _,e=fixture(tmp_path,'handling = skip',draw=draw)
    assert e['authored_incoming'] and not e['match_range_contained']
    assert e['status']=='insufficient_evidence'


def test_null_is_not_entry(tmp_path):
    _,e=fixture(tmp_path,'vb0 = null')
    assert not e['authored_incoming'] and e['status']=='insufficient_evidence'


def test_copy_is_not_entry_alias(tmp_path):
    _,e=fixture(tmp_path,'ResourceSave = copy vb0\nvb0 = ref ResourceSave','[ResourceSave]\n')
    assert e['status']=='replacement_or_mixed_candidate'


def test_recursive_call_not_certified(tmp_path):
    _,e=fixture(tmp_path,'run = CommandListLoop','[CommandListLoop]\nrun = CommandListLoop\n')
    assert e['status']=='incoming_geometry_candidate_runtime_unverified'

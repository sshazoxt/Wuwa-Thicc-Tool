"""Dead-branch evidence never stands in for uncertain runtime geometry."""
from pathlib import Path
import sys
import numpy as np
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'thicc_tool'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'experiments'))
from test_conditional_bindings_02kd import fixture, bind
from wwmi_draw_resources import analyze, proven_unreachable, geometry_draws
from wwmi_geometry import load, named_draws, canonical_resource_layout
from wwmi_body_discovery import discover_bodies
from wwmi_canonical import canonical_ini
from importlib import import_module
probe = import_module('104_conditional_reachability_uv')

CHOICES='if $choice == 0\n'+bind('A')+'else\n'+bind('B')+'endif\n'
DEAD='if $choice == 0\nif $choice != 0\ndrawindexed = 3,0,0\nendif\nendif\n'


def test_certified_branch_retained_as_evidence_not_allocated(tmp_path):
    ini=fixture(tmp_path,CHOICES+DEAD+'\n'+bind('A')+'drawindexed = 3,0,0\n',prefixes=('A','B'))
    before=ini.read_bytes()
    report=analyze(ini)
    assert len(report['draws'])==2 and proven_unreachable(report['draws'][0])
    assert report['draws'][0]['reachability']['guards']==['$choice == 0','$choice != 0']
    assert len(list(geometry_draws(report)))==1 and len(list(named_draws(report)))==1
    assert len(canonical_resource_layout(report))==1
    g=load(ini,report=report)
    assert len(g.draws)==1 and len(g.positions)==3
    raw,_=canonical_ini(g,tmp_path)
    assert raw.count(b'drawindexed =')==1
    inventory,reports=discover_bodies(tmp_path)
    body=inventory['bodies'][0]
    assert inventory['inventory_complete'] and len(body['draws'])==1
    assert len(body['unreachable_draws'])==1
    assert proven_unreachable(reports['body_001']['draws'][0])
    assert ini.read_bytes()==before


@pytest.mark.parametrize('between', ['run = ExternalCommand\n','checktextureoverride = ps-t0\n','draw = 3,0\n','$other = 1\n','unknowncommand\n'])
def test_runtime_barriers_do_not_certify_dead_code(tmp_path,between):
    ini=fixture(tmp_path,CHOICES+'if $choice == 0\n'+between+'if $choice != 0\ndrawindexed = 3,0,0\nendif\nendif\n',prefixes=('A','B'))
    d=analyze(ini)['draws'][0]
    assert d['validation']=='ambiguous_binding' and not proven_unreachable(d)


def test_cross_invocation_not_certified(tmp_path):
    ini=fixture(tmp_path,CHOICES+'if $choice == 0\nrun = CommandListNested\nendif\n',prefixes=('A','B'),tail='[CommandListNested]\nif $choice != 0\ndrawindexed = 3,0,0\nendif\n')
    assert not proven_unreachable(analyze(ini)['draws'][0])


def test_mutable_and_hidden_branches_remain_pending(tmp_path):
    ini=fixture(tmp_path,CHOICES+DEAD.replace('drawindexed','; drawindexed'),prefixes=('A','B'))
    assert not proven_unreachable(analyze(ini)['draws'][0])
    ini.write_text(ini.read_text().replace('; drawindexed','drawindexed').replace('if $choice != 0','$choice = 1\nif $choice != 0'))
    assert not proven_unreachable(analyze(ini)['draws'][0])


def test_unknown_operation_in_prior_alternative_not_executed(tmp_path):
    ini=fixture(tmp_path,CHOICES+'if $choice == 1\nrun = ExternalCommand\nelif $choice == 0\nif $choice != 0\ndrawindexed = 3,0,0\nendif\nendif\n',prefixes=('A','B'))
    assert proven_unreachable(analyze(ini)['draws'][0])


def test_unknown_operation_in_join_remains_barrier(tmp_path):
    ini=fixture(tmp_path,CHOICES+'if $choice == 0\nif $other == 0\nrun = ExternalCommand\nendif\nif $choice != 0\ndrawindexed = 3,0,0\nendif\nendif\n',prefixes=('A','B'))
    assert not proven_unreachable(analyze(ini)['draws'][0])


def uv_fixture(root, bad=False, other_stream=False):
    cmd=bind('A')+'if $other == 0\nvb2 = ResourceUV1\nelse\nvb2 = ResourceUV2\n'+('vb0 = ResourceBPosition\n' if other_stream else '')+'endif\n$other = 1\ndrawindexed = 3,0,0\n'
    tail=''.join(f'[ResourceUV{i}]\ntype = Buffer\nformat = R16G16_FLOAT\nstride = 4\nfilename = uv{i}.bin\n' for i in (1,2))
    ini=fixture(root,cmd,prefixes=('A','B'),tail=tail)
    np.zeros((3,2),dtype='<f2').tofile(root/'uv1.bin')
    np.ones((2 if bad else 3,2),dtype='<f2').tofile(root/'uv2.bin')
    return ini


@pytest.mark.parametrize('bad,other_stream,expected',[(False,False,1),(True,False,0),(False,True,0)])
def test_uv_probe_keeps_runtime_pending(tmp_path,bad,other_stream,expected):
    root=tmp_path/'source';root.mkdir();ini=uv_fixture(root,bad,other_stream)
    before={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    result=probe.run(root,tmp_path/'out')[0]
    assert result['runtime_pending']==1 and result['distinct_valid_uv0_rows']==expected
    assert analyze(ini)['draws'][0]['validation']==('valid' if expected else 'ambiguous_binding')
    assert before=={p:p.read_bytes() for p in root.rglob('*') if p.is_file()}
    if expected:
        assert load(ini).texcoords is None
    else:
        with pytest.raises(ValueError,match='Unresolved or invalid'):
            load(ini)


@pytest.mark.parametrize('outer,inner',[('$choice == 16777216','$choice == 16777217'),('$choice < 0','$choice >= 0'),('$choice == 0.1','$choice == 0.2')])
def test_no_certificate_from_non_discrete_or_rounded_comparisons(tmp_path,outer,inner):
    ini=fixture(tmp_path,CHOICES+f'if {outer}\nif {inner}\ndrawindexed = 3,0,0\nendif\nendif\n',prefixes=('A','B'))
    assert not proven_unreachable(analyze(ini)['draws'][0])


@pytest.mark.parametrize('with_live',[False,True])
def test_certified_draw_never_reenters_direct_legacy_route(tmp_path,with_live):
    from wwmi_body_resources import catalog
    root=tmp_path/'source';root.mkdir()
    fixture(root,CHOICES+DEAD+(bind('A')+'drawindexed = 3,0,0\n' if with_live else ''),prefixes=('A','B'),folders={'A':'Meshes','B':'Other'})
    data=catalog(root)
    assert not data['direct']
    assert len(data['inventory']['bodies'][0]['unreachable_draws'])==1
    assert data['inventory']['inventory_complete']==with_live

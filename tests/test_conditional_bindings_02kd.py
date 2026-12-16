"""Correlated conditional bindings, unchanged canonical contract and fail-closed paths."""
from pathlib import Path
import shutil
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'thicc_tool'))
from test_body_discovery_02c import mesh, block
from wwmi_draw_resources import analyze
from wwmi_geometry import load, named_draws
from wwmi_body_discovery import discover_bodies
from wwmi_canonical import canonical_ini, _default_states
from wwmi_multibuffer import find_multibuffer_ini, analysis_inputs, geometry_signature
from wwmi_body_resources import catalog
from wwmi_body_analysis import prepare_body
from wwmi_ini import parse_draws
import cache_storage as storage


def declarations(root, prefix, directory):
    mesh(root, directory)
    return block(prefix, directory).split('[TextureOverrideComponent3]')[0]


def bind(prefix):
    return '\n'.join(f'{slot} = Resource{prefix}{name}' for slot,name in (
        ('vb0','Position'), ('vb1','Vector'), ('vb4','Blend'), ('ib','Index')))+'\n'


def fixture(root, commands, *, prefixes=('A','B','C'), tail='', default=0, folders=None):
    folders = folders or {p:'Meshes/'+p for p in prefixes}
    txt = '[Constants]\nglobal persist $choice = '+str(default)+'\nglobal $other = 0\n'
    txt += ''.join(declarations(root,p,folders[p]) for p in prefixes)
    txt += '[TextureOverrideComponent3]\nhash = abc12345\n'+commands+tail
    ini = root/'mod.ini'; ini.write_text(txt)
    return ini


def rows(report):
    return report['draws']


def pairs(report):
    return {tuple(d['bindings'][slot][0] for slot in ('vb0','vb1','vb4','ib')) for d in rows(report)}


def expected(*prefixes):
    return {tuple('resource'+p.lower()+n.lower() for n in ('Position','Vector','Blend','Index')) for p in prefixes}


def states(report, root, **env):
    meta = dict(named_draws(report))
    return _default_states(report, meta, root, environment={'$'+k:v for k,v in env.items()})


def test_joint_if_elif_else_and_original_files(tmp_path):
    ini = fixture(tmp_path,'if $choice == 0\n'+bind('A')+'elif $choice == 1\n'+bind('B')+'else\n'+bind('C')+'endif\n; Draw body\ndrawindexed = 3,0,0\n')
    original = {p:p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}
    report = analyze(ini)
    assert len(rows(report)) == 3 and pairs(report) == expected('A','B','C')
    assert all(d['validation']=='valid' for d in rows(report))
    names = [n for n,_ in named_draws(report)]
    assert len(set(names))==3 and all('Binding:' in n for n in names)
    for choice, prefix in [(0,'a'),(1,'b'),(9,'c')]:
        active = [n for n,v in states(report,tmp_path,choice=choice).items() if v=='active']
        assert len(active)==1 and 'vb0=resource'+prefix+'position' in active[0]
    g = load(ini, report=report)
    assert len(g.positions)==9 and len(g.indices)==9
    assert len(g.split(g.positions,g.vectors))==6
    canonical, default_states = canonical_ini(g,tmp_path)
    # The direct canonical writer and existing DrawIndexed reader agree.
    target=tmp_path/'canonical.ini'; target.write_bytes(canonical)
    assert parse_draws(str(target)) == g.draws
    target.unlink()
    assert original == {p:p.read_bytes() for p in tmp_path.rglob('*') if p.is_file()}


def test_separate_conditions_correlated_through_commands_and_aliases(tmp_path):
    ini=fixture(tmp_path, 'run = CommandListChoose\nrun = CommandListStreams\n; Draw Body\ndrawindexed = 3,0,0\n', prefixes=('A','B'),
        tail='[ResourceAlias]\n[CommandListChoose]\nif $choice == 0\nResourceAlias = ref ResourceAPosition\nelse\nResourceAlias = copy ResourceBPosition\nendif\n[CommandListStreams]\nvb0 = ref ResourceAlias\nif $choice != 0\nvb1 = ResourceBVector\nvb4 = ResourceBBlend\nib = ResourceBIndex\nelse\nvb1 = ResourceAVector\nvb4 = ResourceABlend\nib = ResourceAIndex\nendif\n')
    assert pairs(analyze(ini)) == expected('A','B')
    assert len(rows(analyze(ini))) == 2


def test_nested_multi_scalar_guard_and_implicit_else(tmp_path):
    ini=fixture(tmp_path,bind('A')+'if $choice == 1 || $other == 2\nif $choice == 1 && $other != 2\n'+bind('B')+'else\n'+bind('C')+'endif\nendif\n; Draw Body\ndrawindexed = 3,0,0\n')
    r=analyze(ini); assert pairs(r)==expected('A','B','C')
    for choice,other,prefix in [(0,0,'a'),(1,0,'b'),(1,2,'c'),(0,2,'c')]:
        active=[n for n,s in states(r,tmp_path,choice=choice,other=other).items() if s=='active']
        assert len(active)==1 and 'vb0=resource'+prefix+'position' in active[0]


def test_active_guard_eliminates_incompatible_pairs_without_removing_draw(tmp_path):
    ini=fixture(tmp_path,'if $choice == 1\n'+bind('A')+'else\n'+bind('B')+'endif\nif $choice != 1\n; Draw body\ndrawindexed = 3,0,0\nendif\n',prefixes=('A','B'))
    r=analyze(ini); assert pairs(r)==expected('B')
    assert len(rows(r))==1 and rows(r)[0]['conditional_binding']['variants']==1
    assert rows(r)[0]['conditions']==['$choice != 1']


def test_constant_condition_resolves_only_reachable_variant(tmp_path):
    ini=fixture(tmp_path,'if 0\n'+bind('A')+'else\n'+bind('B')+'endif\ndrawindexed = 3,0,0\n',prefixes=('A','B'))
    assert pairs(analyze(ini))==expected('B')


@pytest.mark.parametrize('commands,reason',[
    ('if $choice == 0\n'+bind('A')+'else\n'+bind('B')+'endif\n$choice = 1\ndrawindexed = 3,0,0\n','runtime_or_unsupported_guard'),
    ('if vs-cb4 == 123\n'+bind('A')+'else\n'+bind('B')+'endif\ndrawindexed = 3,0,0\n','runtime_or_unsupported_guard'),
    ('if $choice == 0\n'+bind('A')+'else\n'+bind('B')+'endif\nif $choice == 0\nif $choice != 0\ndrawindexed = 3,0,0\nendif\nendif\n','contradictory_guards'),
])
def test_unproved_authored_draw_retained(tmp_path,commands,reason):
    ini=fixture(tmp_path,commands,prefixes=('A','B'))
    r=analyze(ini); assert len(rows(r))==1
    assert rows(r)[0]['validation']==('unreachable' if reason=='contradictory_guards' else 'ambiguous_binding')
    assert rows(r)[0]['conditional_binding']['reason']==reason
    with pytest.raises(ValueError,match='No valid WWMI geometry' if reason=='contradictory_guards' else 'Unresolved or invalid'):
        load(ini,report=r)


def test_invalid_or_unbound_alternative_not_discarded(tmp_path):
    ini=fixture(tmp_path,'if $choice == 0\n'+bind('A')+'elif $choice == 1\n'+bind('B')+'endif\ndrawindexed = 3,0,0\n',prefixes=('A','B'))
    np.array([0,1,99],dtype='<u4').tofile(tmp_path/'Meshes/B/Index.buf')
    r=analyze(ini)
    assert sorted(d['validation'] for d in rows(r))==['invalid_vertex_reference','unresolved','valid']
    with pytest.raises(ValueError,match='Unresolved or invalid'):
        load(ini,report=r)


def test_variant_only_vector_forces_canonical_input_and_preliminary_candidate(tmp_path):
    ini=fixture(tmp_path,bind('A')+'if $choice == 1\nvb1 = ResourceAlternativeVector\nendif\ndrawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'},tail='[ResourceAlternativeVector]\nfilename = Meshes/AltVector.dat\nstride = 8\n')
    shutil.copyfile(tmp_path/'Meshes/Vector.buf',tmp_path/'Meshes/AltVector.dat')
    assert find_multibuffer_ini(tmp_path)==ini
    inv,reps=discover_bodies(tmp_path)
    assert inv['inventory_complete'] and len(inv['bodies'][0]['draws'])==2
    assert not catalog(tmp_path)['direct']
    # Shared physical source may not receive inconsistent outputs.
    g=load(ini,report=reps['body_001'])
    changed=g.positions.copy(); changed[3:]+=1
    with pytest.raises(ValueError,match='Conflicting outputs'):
        g.split(changed,g.vectors)


def test_unproved_optional_geometry_never_falls_back_to_direct(tmp_path):
    ini=fixture(tmp_path,bind('A')+'if $choice == 1\nvb1 = ResourceAlternativeVector\nendif\n$choice = 0\ndrawindexed = 3,0,0\n',prefixes=('A',),folders={'A':'Meshes'},tail='[ResourceAlternativeVector]\nfilename = Meshes/AltVector.dat\nstride = 8\n')
    shutil.copyfile(tmp_path/'Meshes/Vector.buf',tmp_path/'Meshes/AltVector.dat')
    data=catalog(tmp_path)
    assert not data['direct']
    assert not data['inventory']['inventory_complete']
    assert data['reports']['body_001']['draws'][0]['validation']=='ambiguous_binding'


def test_relocation_and_guard_changes_semantic_key(tmp_path):
    root=tmp_path/'source'; root.mkdir()
    ini=fixture(root,'if $choice == 0\n'+bind('A')+'else\n'+bind('B')+'endif\ndrawindexed = 3,0,0\n',prefixes=('A','B'))
    before=geometry_signature(analysis_inputs(ini))
    target=tmp_path/'moved'; shutil.copytree(root,target)
    assert geometry_signature(analysis_inputs(target/'mod.ini'))==before
    text=ini.read_text(); ini.write_text(text.replace('if $choice == 0','if $choice == 1'))
    assert geometry_signature(analysis_inputs(ini))!=before


def test_texture_only_branch_does_not_split_geometry(tmp_path):
    ini=fixture(tmp_path,bind('A')+'if $choice == 0\nps-t0 = ResourceTextureA\nelse\nps-t0 = ResourceTextureB\nendif\ndrawindexed = 3,0,0\n',prefixes=('A',),tail='[ResourceTextureA]\nfilename = a.dds\n[ResourceTextureB]\nfilename = b.dds\n')
    d=rows(analyze(ini))[0]
    assert d['validation']=='valid' and 'conditional_binding' not in d
    assert d['bindings']['ps-t0']==['resourcetexturea','resourcetextureb']


def test_prepared_cache_reuses_exact_conditional_inventory_and_refreshes_stale(tmp_path,monkeypatch):
    root=tmp_path/'source'; root.mkdir()
    ini=fixture(root,'if $choice == 0\n'+bind('A')+'else\n'+bind('B')+'endif\ndrawindexed = 3,0,0\n',prefixes=('A','B'))
    for prefix in ('A','B'):
        np.zeros((3,8),dtype='<u2').tofile(root/'Meshes'/prefix/'BlendRemapVertexVG.buf')
    ini.write_text(ini.read_text()+''.join(f'[Resource{prefix}Remap]\nfilename = Meshes/{prefix}/BlendRemapVertexVG.buf\nformat = R16_UINT\n' for prefix in ('A','B')))
    monkeypatch.setattr(storage,'CACHE_ROOT',tmp_path/'cache')
    data=catalog(root); key=data['inventory']['bodies'][0]['body_key']
    model,b=prepare_body(data,key); model=Path(model)
    assert len(parse_draws(str(model/'mod.ini')))==2
    from wwmi_body_resources import MARKER, scope_for_model
    from unittest.mock import patch
    marker=scope_for_model(model)
    with patch('wwmi_body_analysis.export_body',side_effect=AssertionError('Unnecessary rebuild')):
        assert prepare_body(catalog(root),key)[0]==str(model)
    # Simulate a pre-D inventory marker while retaining its ordinary stamps.
    stale=dict(marker, body=dict(marker['body'],draws=[]))
    storage.atomic_json(model/MARKER,stale)
    from wwmi_body_input import export_body
    with patch('wwmi_body_analysis.export_body',wraps=export_body) as rebuild:
        assert prepare_body(catalog(root),key)[0]==str(model)
        assert rebuild.call_count==1
    assert scope_for_model(model)['body']['draws']==b['draws']


def test_negation_only_when_precedence_is_unambiguous(tmp_path):
    ini=fixture(tmp_path,'if !($choice == 1)\n'+bind('A')+'else\n'+bind('B')+'endif\ndrawindexed = 3,0,0\n',prefixes=('A','B'))
    report=analyze(ini)
    assert pairs(report)==expected('A','B')
    assert 'vb0=resourceaposition' in next(n for n,s in states(report,tmp_path,choice=0).items() if s=='active')
    ini.write_text(ini.read_text().replace('!($choice == 1)','!($choice) == 1'))
    assert rows(analyze(ini))[0]['conditional_binding']['reason']=='runtime_or_unsupported_guard'

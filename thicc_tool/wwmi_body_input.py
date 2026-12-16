"""02D-A: body-scoped detector input boundary. No detector or cache policy.

The canonical writer is the tested experiment 101 implementation. Production
callers must keep the selected body key separate from the temporary path.
"""
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
import tempfile
import numpy as np
from wwmi_geometry import load, named_draws
from wwmi_canonical import canonical_ini


def export_body(root, b, report, dest, *, evidence=False):
    """Materialize one candidate in a new, external directory; mutate metadata only."""
    root, dest = Path(root).resolve(), Path(dest).resolve()
    if dest.is_relative_to(root):
        raise ValueError('Detector input must be outside the source mod')
    if b.get('errors'):
        raise ValueError('Cannot prepare an unresolved body')
    ini = (root / b['ini']).resolve()
    if Path(report['ini']).resolve() != ini:
        raise ValueError('Report belongs to another INI')
    if not ini.is_relative_to(root):
        raise ValueError('Body INI is outside the source mod')
    if [name for name, _ in named_draws(report)] != [d['name'] for d in b['draws']]:
        raise ValueError('Report does not match the selected body draw inventory')
    # Check the physical inputs while loading. The caller supplies a freshly
    # resolved inventory; this is not a persistent dependency signature.
    from wwmi_buffer_install import input_stamps
    from wwmi_draw_resources import report_buffer_paths
    buffers = report_buffer_paths(report)
    paths = buffers | {Path(str(p)+'.orig') for p in buffers}
    paths.update(Path(p) for p in report.get('included_files', [ini]))
    before = input_stamps(paths)
    g=load(ini,original=True,report=report)
    if input_stamps(paths) != before:
        raise ValueError('Source resources changed during body preparation')
    b['vertices']=len(g.positions); b['triangles']=len(g.indices)//3
    used=np.unique(g.indices); verified=bool(g.bone_verified[used].all() and g.bone_ids.max()<=65535)
    b['global_bones_verified']=verified; b['local_bones_verified']=bool(g.local_verified[used].all()); b['local_conflict']=bool(g.local_conflict)
    b['bounds']=[g.positions[used].min(axis=0).tolist(),g.positions[used].max(axis=0).tolist()]
    # Export the exact production canonical contract only where the
    # existing adapter would accept it. Keep local evidence separate.
    dest.mkdir(parents=True, exist_ok=False)
    if evidence: np.savez_compressed(dest/'geometry_evidence.npz',positions=g.positions,indices=g.indices,vectors=g.vectors,**({'texcoords':g.texcoords} if g.texcoords is not None else {}),local_ids=g.local_ids,bone_ids=g.bone_ids,bone_weights=g.bone_weights,bone_verified=g.bone_verified,local_verified=g.local_verified)
    b['draw_ranges']={k:list(v) for k,v in g.draws.items()}
    if verified or (b['local_bones_verified'] and not b['local_conflict'] and len(g.origins)==1):
        activation = {}
        authored,states=canonical_ini(g,root,selected_body=True,activation=activation); mesh=dest/'Meshes'; mesh.mkdir(exist_ok=True)
        b['virtual_activation'] = activation
        if activation:
            print('[02D-C] Virtual body activation: %s | %d active draws' % (activation, sum(v == 'active' for v in states.values())), flush=True)
        arrays={'Position.buf':g.positions.astype('<f4'),'Vector.buf':g.vectors,'Index.buf':g.indices.astype('<u4'),'Blend.buf':np.concatenate((g.local_ids,np.rint(g.bone_weights*255).astype('u1')),axis=1),'BlendRemapVertexVG.buf':g.bone_ids.astype('<u2')}
        if not verified:
            arrays.pop('BlendRemapVertexVG.buf')
            authored=re.sub(rb'(?ms)^\[ResourceBlendRemapVertexVGBuffer\]\n.*?(?=^\[|\Z)',b'',authored)
        for name,data in arrays.items(): data.tofile(mesh/name)
        from wwmi_draw_uv import write_canonical_uv
        write_canonical_uv(g,dest)
        (dest/'mod.ini').write_bytes(authored)
        from wwmi_ini import parse_draws
        from anatomy_geometry import load_bones
        if parse_draws(str(dest/'mod.ini'))!=g.draws: raise ValueError('Canonical DrawIndexed round-trip mismatch')
        ids,weights=load_bones(str(mesh),len(g.positions))
        if not np.array_equal(ids,g.bone_ids if verified else g.local_ids) or not np.allclose(weights,g.bone_weights): raise ValueError('Bone loader round-trip mismatch')
        b['detector_input']='verified_canonical' if verified else 'local_only_canonical'; b['default_states']=states
    else: b['detector_input']='not_ready_unverified_bone_namespace'
    if input_stamps(paths) != before:
        raise ValueError('Source resources changed during body export')
    return b


def copy_canonical_input(canonical, destination, body):
    """Give a detector a private copy of a previously validated 101 input."""
    from cache_storage import mark_private
    from wwmi_ini import parse_draws
    canonical, destination = Path(canonical).resolve(), Path(destination).resolve()
    if destination.exists() or destination.is_relative_to(canonical):
        raise ValueError('Private body copy must be a new, separate directory')
    if body.get('detector_input') not in ('verified_canonical', 'local_only_canonical'):
        raise ValueError('Body has no safe canonical input')
    from wwmi_draw_uv import canonical_uv_files, read_canonical_uv
    uv_files = canonical_uv_files(canonical)
    filenames = ['Position.buf','Vector.buf','Index.buf','Blend.buf']
    if uv_files:
        read_canonical_uv(canonical,body['draw_ranges'],body['vertices'])
    else:
        filenames.append('TexCoord.buf')
    if body['detector_input'] == 'verified_canonical':
        filenames.append('BlendRemapVertexVG.buf')
    source_files = [canonical/'mod.ini'] + [canonical/'Meshes'/name for name in filenames]
    if any(not p.is_file() for p in source_files):
        raise ValueError('Incomplete canonical body input')
    model = mark_private(destination)
    mesh = model/'Meshes'; mesh.mkdir()
    for name in filenames:
        shutil.copy2(canonical/'Meshes'/name, mesh/name)
    shutil.copy2(canonical/'mod.ini', model/'mod.ini')
    for path in uv_files:
        shutil.copy2(path,model/path.name)
    if uv_files:
        read_canonical_uv(model,body['draw_ranges'],body['vertices'])
    if parse_draws(str(model/'mod.ini')) != {k:tuple(v) for k,v in body['draw_ranges'].items()}:
        raise ValueError('Canonical draw ranges no longer match body inventory')
    if (mesh/'Position.buf').stat().st_size != body['vertices']*12:
        raise ValueError('Canonical position count mismatch')
    return model


def select_body(inventory, key):
    """Stable keys only: ordinals are presentation labels, never identities."""
    matches = [b for b in inventory['bodies'] if b['body_key'] == key]
    if len(matches) != 1:
        raise ValueError('Unknown or ambiguous body key')
    return matches[0]


def direct_input(root, inventory, body):
    """Use the existing reader unchanged for an unambiguous root-level body."""
    from wwmi_ini import find_ini
    from wwmi_multibuffer import find_multibuffer_ini
    root = Path(root).resolve()
    if not inventory.get('inventory_complete') or len(inventory['bodies']) != 1:
        return False
    if body.get('errors') or (root / body['ini']).parent != root:
        return False
    # One authored line may now describe several canonical draw identities.
    # Route that resource layout through the existing prepared-body adapter.
    if body.get('unreachable_draws') or any('conditional_binding' in draw or 'per_draw_uv' in draw for draw in body.get('draws', ())):
        return False
    # The legacy direct cache/original-pair contract requires these names.
    # An otherwise valid arbitrary-name body uses the existing canonical route.
    if not all((root / 'Meshes' / name).is_file() for name in ('Position.buf', 'Vector.buf')):
        return False
    try:
        ini = find_multibuffer_ini(root) or find_ini(str(root))
    except (SystemExit, OSError, ValueError):
        return False
    return Path(ini).resolve() == (root / body['ini']).resolve()


@contextmanager
def body_input(root, inventory, reports, key, *, workspace=None, allow_direct=True):
    """Yield a selected body as a conventional mod input, never a sibling body.

    Complex inputs are disposable and marked private; preparation does not
    write production cache or the original INI. The direct route deliberately
    delegates to the unchanged production caller. Caller owns the result and
    the stable body key.
    This API does not publish cache/context or authorize Preview/Apply.
    """
    from copy import deepcopy
    from cache_storage import mark_private
    root = Path(root).resolve()
    if Path(inventory['source']).resolve() != root:
        raise ValueError('Inventory belongs to another mod')
    b = deepcopy(select_body(inventory, key))
    if b.get('errors'):
        raise ValueError('Cannot prepare an unresolved body')
    if allow_direct and direct_input(root, inventory, b):
        yield root, b, 'direct'
        return
    if workspace is not None:
        workspace = Path(workspace).resolve()
        if workspace.is_relative_to(root):
            raise ValueError('Workspace must be outside the source mod')
    with tempfile.TemporaryDirectory(prefix='thicc-body-', dir=workspace) as tmp:
        model = Path(tmp) / 'model'
        export_body(root, b, reports[b['id']], model)
        if b.get('detector_input') not in ('verified_canonical', 'local_only_canonical'):
            raise ValueError('Unverified bone namespace: body is not a safe detector input')
        mark_private(model)
        yield model, b, 'canonical'

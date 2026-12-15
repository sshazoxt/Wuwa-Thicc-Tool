"""02J-G: pre-morphology union of physically linked accepted body states.

No detection, authored INI edits, or persistent anatomy publication. A single
private canonical input borrows a deterministic reference and the existing
roles/masks, while physical resources retain reversible per-state mappings.
02J-F resolves differing accepted roles only in the private union.
"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from time import perf_counter
import numpy as np


class UnifiedFailure(ValueError):
    """Virtual input or generation failed before physical installation."""


class NotEquivalent(ValueError):
    """Structural input validation, never an anatomical comparison."""


def require(condition, reason):
    if not condition:
        raise NotEquivalent(reason)


def _context(model, cfg, n):
    from analysis_context import AnalysisOptions
    from morphology_context import normalized_key, load
    from wwmi_ini import find_ini
    return load(model, normalized_key(model, find_ini(model), cfg, AnalysisOptions()), n)


def _signature(ctx):
    """Content fingerprint, independent of temporary paths and context timestamps."""
    from generated_buffers import digest
    def item(x):
        if isinstance(x, np.ndarray):
            return [str(x.dtype), list(x.shape), sha256(np.ascontiguousarray(x)).hexdigest()]
        if isinstance(x, dict): return {k:item(v) for k,v in x.items()}
        if isinstance(x, (list,tuple)): return [item(v) for v in x]
        if isinstance(x, np.generic): return x.item()
        return x
    return digest(item(ctx))


def _role_mask(ctx,n):
    roles=np.zeros(n,dtype='u1')
    for group,bit in [('skin',1),('garments',2),('frozen',4)]:
        for name in ctx[group]: roles[ctx['faces'][name].ravel()] |= bit
    return roles


def _report_shared(states):
    """Informational only. Connectivity is already proven by writable paths."""
    keys=sorted(states)
    for i,k in enumerate(keys):
        ma,ca,ra,_,_=states[k]
        for j in keys[:i]:
            mb,cb,rb,_,_=states[j]
            common,ai,bi=np.intersect1d(ma[ra!=0],mb[rb!=0],return_indices=True)
            different=np.count_nonzero(ra[np.flatnonzero(ra!=0)[ai]]!=rb[np.flatnonzero(rb!=0)[bi]])
            print('[02J-G] Shared referenced vertices=%d | different roles=%d | informational only'%(len(common),different),flush=True)


def _inputs(jobs, layouts):
    from wwmi_buffer_install import split_generation,PAIR_FILES
    from wwmi_body_output import merge_outputs
    blocks={}; originals={}; maps={}; contexts={}; pos=[]; vec=[]; offset=0
    partners={}
    for key,model,_,_,cfg in sorted(jobs,key=lambda j:j[0]):
        mesh=Path(model)/'Meshes'; layout=layouts[key]; n=sum(r[3] for r in layout)
        baseline={name:(mesh/name).read_bytes() for name in PAIR_FILES}
        merge_outputs(originals,split_generation(layout,baseline,n))
        mapping=np.empty(n,dtype=np.int64)
        for p,v,start,count in layout:
            pair=Path(p),Path(v)
            for a,b in (pair,pair[::-1]):
                require(a not in partners or partners[a]==b,'ambiguous Position/Vector pairing')
                partners[a]=b
            if pair not in blocks:
                blocks[pair]=(offset,count); offset+=count
                pos.append(np.frombuffer(originals[pair[0]],dtype='<f4').reshape(-1,3))
                vec.append(np.frombuffer(originals[pair[1]],dtype='i1').reshape(-1,8))
            base,size=blocks[pair]; require(size==count,'physical buffer size differs')
            mapping[start:start+count]=np.arange(base,base+count)
        ctx=_context(model,cfg,n)
        require(ctx is not None and ctx['profile']=='production','accepted production context unavailable')
        maps[key]=mapping; contexts[key]=ctx
    positions=np.concatenate(pos); vectors=np.concatenate(vec)
    require(np.isfinite(positions).all(),'non-finite geometry')
    return blocks,originals,maps,contexts,positions,vectors


def _evidence(jobs,maps,contexts):
    states={}
    for key,model,*_ in jobs:
        mesh=Path(model)/'Meshes'; mapping=maps[key]; ctx=contexts[key]; n=len(mapping)
        roles=_role_mask(ctx,n)
        raw=np.fromfile(mesh/'Index.buf',dtype='<u4')
        require(len(raw)>0 and len(raw)%3==0 and int(raw.max())<n,'invalid physical triangles')
        used=np.zeros(n,dtype=bool); used[raw]=True
        require(np.array_equal(used,roles!=0),'accepted leaves do not cover physical references')
        states[key]=(mapping,ctx,roles,None,None)
    return states


def _union_context(states, positions, anchor):
    """Map all accepted leaves; only the anchor contributes calibration faces."""
    n=len(positions); ma,ca,_,_,_=states[anchor]
    result=deepcopy(ca); result.update(vertices=n,names=[],draws={},faces={},child_parent={},
                                      skin=[],garments=[],frozen=[],auto_frozen=[],morphology_refs=[],anatomy_names=[])
    result['reference']=dict(ca['reference'],active=[],uncertain=[])
    result['effective_anatomy']=[]; result['virtual_subparts']={}
    # Keep the anchor's calibration surface; include exclusive accepted core
    # vertices for downstream operations such as inner fill and clothing.
    result['skin_core']=np.unique(np.concatenate([m[c['skin_core']] for m,c,*_ in states.values()]))
    result['skin_tri']=ma[ca['skin_tri']]
    result['armw']=np.zeros(n,dtype=ca['armw'].dtype)
    # Mixed regional-weight availability uses the engine's existing non-bone
    # fallback, rather than interpreting missing regional weights as zero.
    result['rw']=None if any(c['rw'] is None for _,c,*_ in states.values()) else {r:np.zeros(n,dtype=w.dtype) for r,w in ca['rw'].items()}
    result['stickman']=result['rw'] is not None
    all_skin=[]; index=[]; physical_offset=0; used=np.zeros(n,dtype=bool)
    # Keep the anchor's accepted calibration and weight ownership. Role
    # reconciliation is strictly local to this disposable input. In particular,
    # Frozen is a physical protection: one shared vertex cannot be both fixed
    # and moving. Never silently reopen a vertex frozen by any accepted state.
    order=[anchor]+sorted(k for k in states if k!=anchor)
    priorities={'garments':1,'skin':2,'frozen':3}
    group_for={v:k for k,v in priorities.items()}
    chunks=[]; triangles=[]; claims=[]; auto=[]; cursor=0
    for key in order:
        mapping,ctx,roles,ids,w=states[key]
        local=np.flatnonzero(roles); glob=mapping[local]; new=~used[glob]
        if result['rw'] is not None:
            for r in result['rw']: result['rw'][r][glob[new]]=ctx['rw'][r][local[new]]
        np.maximum.at(result['armw'],glob,ctx['armw'][local]); used[glob]=True
        all_skin.append(mapping[ctx['skin_v']])
        for group in ('skin','garments','frozen'):
            names=ctx[group]
            if key==anchor and group=='skin':
                active=set(ctx['morphology_refs']) & set(ctx['reference']['active'])
                names=sorted(names,key=lambda name:name not in active)
            for name in names:
                tri=mapping[ctx['faces'][name]]
                if not len(tri): continue
                stop=cursor+len(tri)
                chunks.append((key,ctx,name,cursor,stop)); cursor=stop
                triangles.append(tri)
                claims.append(np.full(len(tri),priorities[group],dtype='u1'))
                auto.append(np.full(len(tri),group=='frozen' and name in ctx['auto_frozen'],dtype=bool))
    require(bool(triangles),'missing unified faces')
    triangles=np.concatenate(triangles); claims=np.concatenate(claims); auto=np.concatenate(auto)
    # Only exact oriented duplicates (including cyclic permutations) are
    # collapsed. Opposite winding and distinct alternatives remain separate.
    # Vectorized identity lookup avoids a Python loop over every triangle.
    roll=np.argmin(triangles,axis=1)
    oriented=triangles[np.arange(len(triangles))[:,None],(roll[:,None]+np.arange(3))%3]
    _,first,inverse=np.unique(oriented,axis=0,return_index=True,return_inverse=True)
    inverse=inverse.reshape(-1)
    role=np.zeros(len(first),dtype='u1'); np.maximum.at(role,inverse,claims)
    low=np.full(len(first),3,dtype='u1'); np.minimum.at(low,inverse,claims)
    auto_frozen=np.zeros(len(first),dtype=bool); np.logical_or.at(auto_frozen,inverse,auto)
    keep=np.zeros(len(triangles),dtype=bool); keep[first]=True
    conflicts=role!=low
    print('[02J-F] Virtual triangle roles | unique=%d | duplicates=%d | differing=%d | Frozen wins=%d | Skin wins=%d'%
          (len(first),len(triangles)-len(first),conflicts.sum(),np.count_nonzero(conflicts&(role==3)),
           np.count_nonzero(conflicts&(role==2))),flush=True)
    # First occurrence owns reference metadata (anchor first). Split a leaf
    # only when its resolved role changes. Even when an anchor face becomes
    # Frozen it remains a calibration reference, not a movable surface.
    for key,ctx,name,start,stop in chunks:
        ids=np.flatnonzero(keep[start:stop])+start
        if not len(ids): continue
        resolved=role[inverse[ids]]
        for rank in (2,1,3):
            rows=ids[resolved==rank]
            if not len(rows): continue
            tri=triangles[rows]; group=group_for[rank]
            label='Unified %d'%len(result['names']); result['names'].append(label)
            result['draws'][label]=[physical_offset,int(tri.size)]; physical_offset+=tri.size
            result['faces'][label]=tri; result['child_parent'][label]=label; result[group].append(label); index.append(tri)
            if rank==3 and auto_frozen[inverse[rows]].any(): result['auto_frozen'].append(label)
            if key==anchor:
                for field in ('morphology_refs','anatomy_names'):
                    if name in ctx[field]: result[field].append(label)
                for field in ('active','uncertain'):
                    if name in ctx['reference'].get(field,[]): result['reference'][field].append(label)
    # Verify the union of all accepted Frozen masks is represented exactly.
    expected_frozen=np.zeros(n,dtype=bool); actual_frozen=np.zeros(n,dtype=bool)
    for mapping,ctx,roles,_,_ in states.values(): expected_frozen[mapping[(roles&4)!=0]]=True
    for name in result['frozen']: actual_frozen[result['faces'][name].ravel()]=True
    if not np.array_equal(expected_frozen,actual_frozen):
        raise ValueError('Unified Frozen protection mismatch')
    print('[02J-F] Virtual protection | Frozen vertices=%d | saved roles unchanged'%actual_frozen.sum(),flush=True)
    result['skin_v']=np.unique(np.concatenate(all_skin))
    result['effective_anatomy']=list(result['anatomy_names'])
    require(bool(index) and bool(result['skin']) and bool(set(result['morphology_refs']) & set(result['reference']['active'])),'missing unified reference faces')
    return result,np.concatenate(index),used


def _execute(context, index, positions, vectors, cfg):
    import cache_storage as storage
    import morphology_pipeline as te
    from morphology_context import virtual_input
    with TemporaryDirectory(prefix='thicc-unified-') as tmp:
        model=storage.mark_private(Path(tmp)/'model'); mesh=model/'Meshes'; mesh.mkdir()
        positions.tofile(mesh/'Position.buf'); vectors.tofile(mesh/'Vector.buf'); index.astype('<u4').tofile(mesh/'Index.buf')
        # These are CPU-only virtual draws, not authored game overrides.
        lines=['[ResourcePositionBuffer]','filename = Meshes/Position.buf','[TextureOverrideComponent3]']
        for name,(start,count) in context['draws'].items(): lines.extend(['; Draw '+name,'drawindexed = %d, %d, 0'%(count,start)])
        (model/'mod.ini').write_text('\n'.join(lines)+'\n',encoding='utf-8')
        local=deepcopy(cfg); local.update(skin=context['skin'],freeze=context['frozen'],move=context['garments'],
                                           anatomy=context['effective_anatomy'],virtual_subparts={})
        storage.write_section(model,'thicc.json',local)
        with virtual_input(model,context):
            return te.run_morphology(str(model),'dry',config_override=local,persistent_context_source=model)


def try_generate(jobs,layouts,valid,retain_models):
    """Lock the accepted inputs for the lifetime of one unified operation."""
    if len(jobs)<2: return None
    from contextlib import ExitStack
    import cache_storage as storage
    from wwmi_body_resources import assert_current
    with ExitStack() as locks:
        for _,model,*_ in sorted(jobs,key=lambda j:j[1]):
            locks.enter_context(storage.lock(Path(model).parent/'.body.lock'))
            assert_current(model)
        result=_try_generate(jobs,layouts,valid,retain_models)
        if result is not None:
            for _,model,*_ in jobs: assert_current(model)
        return result


def _try_generate(jobs,layouts,valid,retain_models):
    """One virtual generation for a linked group, never automatic separate runs."""
    import morphology_pipeline as te
    import generated_buffers as gb
    from morphology_library import temporary_result
    from wwmi_buffer_install import split_generation
    from wwmi_body_output import merge_outputs
    started=perf_counter()
    try:
        blocks,originals,maps,contexts,p0,v0=_inputs(jobs,layouts)
        by_key={j[0]:j for j in jobs}
        anchor=min(contexts,key=lambda k:(-len(contexts[k]['skin_core']),k))
        # The caller supplies the existing connected physical resource group.
        keys=sorted(contexts)
        # Group-wide inputs are also part of the session-generation identity.
        base={k:gb.dependencies(by_key[k][1],te.find_ini(by_key[k][1]),by_key[k][4],te.DEFAULT_CFG,te.PRESETS) for k in keys}
        group=gb.digest({'policy':'02J-G-v1','anchor':anchor,'members':[
            [k,layouts[k],_signature(contexts[k]),base[k]] for k in keys]})
        expected={k:gb.group_dependencies(base[k],group) for k in keys}
        cached={k:temporary_result(by_key[k][1],expected[k]) for k in keys}
        if all(x is not None for x in cached.values()):
            outputs={}; positions={}
            for k in keys:
                payload=cached[k][2]; positions[k]=np.frombuffer(payload['Position.buf'],dtype='<f4').reshape(-1,3).copy()
                merge_outputs(outputs,split_generation(layouts[k],payload,len(maps[k])))
            print('[02J-C] Unified session HIT | no engine execution | %.3fs'%(perf_counter()-started),flush=True)
            return outputs,positions,originals
        states=_evidence(jobs,maps,contexts)
        _report_shared(states)
        try:
            ctx,index,used=_union_context(states,p0,anchor)
        except (ValueError,TypeError,KeyError,IndexError,RuntimeError) as exc:
            raise UnifiedFailure(str(exc)) from exc
    except NotEquivalent as exc:
        # A structurally unusable virtual input is not an authorization to
        # run separate engines on overlapping resources.
        raise UnifiedFailure(str(exc)) from exc
    print('[02J-C] Unified Body | %d states | %d unique physical vertices | %d triangles | preparation %.3fs'%
          (len(keys),len(p0),len(index),perf_counter()-started),flush=True)
    try:
        output=_execute(ctx,index,p0,v0,by_key[anchor][4])
        p=np.asarray(output['preview_positions']); v=np.asarray(output['generated_vectors'])
    except (Exception,SystemExit) as exc:
        raise UnifiedFailure(str(exc) or type(exc).__name__) from exc
    if p.shape!=p0.shape or p.dtype!=np.dtype('<f4') or not np.isfinite(p).all() or v.shape!=v0.shape or v.dtype!=np.dtype('i1'):
        raise UnifiedFailure('Invalid unified engine output')
    p=p.copy(); v=v.copy(); p[~used]=p0[~used]; v[~used]=v0[~used]
    if not valid(): raise ValueError('Source or settings changed during unified generation')
    outputs={}; positions={}
    for (pp,vp),(start,count) in blocks.items():
        outputs[pp]=p[start:start+count].tobytes(); outputs[vp]=v[start:start+count].tobytes()
    for k in keys:
        _,model,_,_,cfg=by_key[k]; positions[k]=p[maps[k]]
        local={'preview_positions':positions[k],'generated_vectors':v[maps[k]]}
        gb.save(model,te.find_ini(model),cfg,te.DEFAULT_CFG,te.PRESETS,expected[k],local,'','preview',
                settings_valid=valid,session_only=True,retain_models=retain_models,group_signature=group)
    print('[02J-C] Unified generation completed | %.3fs total'%(perf_counter()-started),flush=True)
    print('[Patch 02J-G] Physical Resource Union completed | one engine execution',flush=True)
    return outputs,positions,originals

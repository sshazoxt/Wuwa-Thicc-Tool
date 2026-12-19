"""02L-D: shared read-only dependency and canonical input validation.
Extracted from experiments 115/115A1; no role or anatomy producer, no cache policy.
"""
from copy import deepcopy
from pathlib import Path
import numpy as np
from physical_mesh_association import BudgetError
from physical_ini_ranges import eligibility


def draw_vertices(src,row):
    i=src.array(row['index'],'<u2' if row['index_width_bytes']==2 else '<u4')
    return np.unique(i[row['start']:row['start']+row['count']].astype(np.int64)+row['base_vertex'])


def manifest(src):
    # The historical experiment source and the production overlay expose the
    # same normalized manifest through different wrappers.
    return src.entries if hasattr(src,'entries') else src.s.initial

class Blocked(ValueError):
    pass


def validate_input(inputs):
    from anatomy_geometry import load_bones
    mesh=Path(inputs['M']);n=inputs['N'];p=inputs['P0']
    if not n or p.shape!=(n,3) or not np.isfinite(p).all():raise Blocked('Invalid Position layout or values')
    vector=mesh/'Vector.buf'; blend=mesh/'Blend.buf'; remap=mesh/'BlendRemapVertexVG.buf'
    if not vector.is_file() or vector.stat().st_size!=n*8:raise Blocked('Missing or incompatible Vector')
    if not blend.is_file() or blend.stat().st_size not in (n*8,n*16):raise Blocked('Missing or incompatible Blend')
    influences=blend.stat().st_size//n//2
    if remap.exists() and remap.stat().st_size!=n*influences*2:raise Blocked('Incompatible global bone remap; no local fallback')
    ids,w=load_bones(str(mesh),n)
    if ids.shape!=w.shape or ids.shape!=(n,influences) or not np.isfinite(w).all():raise Blocked('Invalid bone arrays')
    if not remap.exists():
        # Legacy per-component numbering is only safe if no physical vertex
        # belongs to incompatible local namespaces. No inferred global IDs.
        owner=np.full(n,-1,np.int32)
        for name in inputs['DRAWS']:
            vi=inputs['verts'](name);component=inputs['COMP'][name]
            if np.any((owner[vi]!=-1)&(owner[vi]!=component)):
                raise Blocked('Shared vertices across unresolved local component bone namespaces: '+name)
            owner[vi]=component
    used=np.unique(np.concatenate([a.ravel() for a in inputs['faces'].values()]))
    if np.any(np.abs(w[used].sum(axis=1)-1)>2/255+1e-12):raise Blocked('Referenced vertices have invalid Blend weight sums')
    return {'vertices':n,'referenced_vertices':len(used),'influences':influences,'global_remap_present':remap.exists()}


def global_namespace_declared(report):
    # Do not mistake absent global proof for a verified legacy-local input.
    return bool(report.get('palette_specs') or any(any(x is not None for x in d.get('skeleton_bindings',[])) for d in report.get('draws',[])) or
                any('blendremap' in Path(p).name.casefold() for p in report.get('resource_paths',{}).values()))


def physical_mapping(src,report,rows,ranges,model):
    from wwmi_geometry import canonical_resource_layout,_unique_resource,named_draws
    from wwmi_ini import parse_draws
    layout=canonical_resource_layout(report)
    offsets={(p,v):(start,n) for p,v,start,n in layout}
    if len({p for p,_,_,_ in layout})!=len(layout) or len({v for _,v,_,_ in layout})!=len(layout):
        raise Blocked('Duplicate physical Position/Vector destinations across canonical blocks; mapping requires reconciliation')
    mp=np.fromfile(model/'Meshes/Position.buf',dtype='<f4').reshape(-1,3)
    mv=np.fromfile(model/'Meshes/Vector.buf',dtype='i1').reshape(-1,8)
    mi=np.fromfile(model/'Meshes/Index.buf',dtype='<u4'); cd=parse_draws(str(model/'mod.ini'))
    named=dict(named_draws(report));expected={r['name']:r for r in rows}
    if set(cd)!=set(named) or set(cd)!=set(expected):raise Blocked('Canonical draw inventory differs from inspection')
    for (p,v),(start,n) in offsets.items():
        rel=Path(p).relative_to(src.root).as_posix();vr=Path(v).relative_to(src.root).as_posix()
        p_orig=rel+'.orig' in manifest(src);v_orig=vr+'.orig' in manifest(src)
        if p_orig!=v_orig:raise Blocked('Incomplete original Position/Vector pair: '+rel)
        orig=rel+'.orig' if p_orig else rel;vo=vr+'.orig' if v_orig else vr
        q=src.array(orig,'<f4').reshape(-1,3);qv=src.array(vo,'i1').reshape(-1,8)
        if not np.array_equal(mp[start:start+n],q):raise Blocked('Canonical Position does not round-trip to physical source')
        if not np.array_equal(mv[start:start+n],qv):raise Blocked('Canonical Vector does not round-trip to physical source')
    addresses={}
    for name,d in named.items():
        r=ranges[expected[name]['inspection_range_id']]
        p=str(src.root/r['position']);v=str(_unique_resource(report,d,'vb1',8));offset,n=offsets[p,v]
        idx=src.array(r['index'],'<u2' if r['index_width_bytes']==2 else '<u4')
        local=idx[r['start']:r['start']+r['count']].astype(np.int64)+r['base_vertex']
        first,count=cd[name]
        if count!=len(local) or not np.array_equal(mi[first:first+count],local+offset):raise Blocked('Canonical index mapping differs: '+name)
        addresses[name]={'inspection_range_id':r['id'],'canonical_index_start':first,'index_count':count,'canonical_vertex_offset':offset,'physical_position':r['position'],'physical_index':r['index'],'physical_index_start':r['start'],'index_width_bytes':r['index_width_bytes'],'base_vertex':r['base_vertex']}
    return {'source_state':'Original if verified backup exists, otherwise Current baseline','verified_draws':len(cd),'draw_addresses':addresses,'physical_blocks':[{'position':Path(p).relative_to(src.root).as_posix(),'vector':Path(v).relative_to(src.root).as_posix(),'canonical_start':a,'vertices':n} for (p,v),(a,n) in offsets.items()]}


def resource_candidates(src, report, d, slot, n, ids):
    """Inspect all declared alternatives, including non-file-backed alternatives.
    The rows' evidence concerns the exact referenced vertex IDs, not filenames.
    No zero-padding or automatic replacement of a missing binding.
    """
    keys = d.get('bindings', {}).get(slot, []) or [None]
    evidence, good = [], []
    for key in keys:
        path = report['resource_paths'].get(key)
        item = {'resource':key,'path':None,'status':'missing_or_runtime_resource'}
        evidence.append(item)
        if path is None:
            continue
        try:
            p=src.path(path); rel=p.relative_to(src.root).as_posix(); item['path']=rel
            size=p.stat().st_size
            width = size//n if n else 0
            stride=report['resources'][key].get('stride')
            item.update(bytes=size, bytes_per_vertex=width, declared_stride=stride)
            if not n or size != n*width or width not in ((8,) if slot=='vb1' else (8,16)):
                raise ValueError('incompatible vertex count or byte layout')
            if stride is not None and stride != str(width):
                raise ValueError('declared stride differs from layout')
            # The canonical Vector reader explicitly requires stride 8.
            if slot=='vb1' and stride!='8':raise ValueError('Vector stride 8 not declared')
            raw=src.array(rel,'u1').reshape(n,width)
            if slot=='vb4':
                w=raw[ids,width//2:].astype(np.int32).sum(axis=1)
                invalid=int(np.count_nonzero(np.abs(w-255)>2))
                item.update(influences=width//2,invalid_weight_vertices=invalid,
                            positive_weight_bone_ids=int(np.unique(raw[ids,:width//2][raw[ids,width//2:]>0]).size))
                if invalid:raise ValueError('referenced Blend weight sums invalid')
            item.update(status='validated_local_bytes',sha256=src.digest(p))
            good.append((key,rel,item['sha256'],width))
        except (ValueError,OSError,KeyError,TypeError,OverflowError,BudgetError) as exc:
            item.update(status='pending_budget' if isinstance(exc,BudgetError) else 'invalid_local_resource',reason=str(exc))
    # Byte-identical distinct Blend files are interchangeable for offline weights,
    # not write destinations. Vector aliases must be the same physical file.
    invariant=bool(good) and len(good)==len(keys) and len({(g[2],g[3]) for g in good})==1
    if slot=='vb1':invariant=invariant and len({g[1] for g in good})==1
    return {'candidates':evidence,'valid_local_candidates':len(good),
            'all_declared_alternatives_invariant':invariant,
            'offline_resource':good[0][0] if invariant else None}


def remap_evidence(src, report, d, r, ids, blend):
    """Check the existing adapter's direct remap and palette conventions.
    Direct remap bytes or palette round-trip alone do not identify runtime branch.
    """
    from wwmi_geometry import _resource, _palettes
    position=src.root/r['position']; n=r['vertices']; out={
        'namespace_declared':global_namespace_declared(report),
        'skeleton_bindings':list(d.get('skeleton_bindings',[])),
        'shader_slots':{k:list(d.get('bindings',{}).get(k,[])) for k in ('vs-cb3','vs-cb4')},
        'direct_remap':{'status':'not_declared'},'palette_candidates':[]}
    direct=_resource(report,'BlendRemapVertexVG.buf',position.parent) if position.name.casefold()=='position.buf' else None
    if direct is not None:
        item=out['direct_remap']; item.update(status='invalid',path=direct.relative_to(src.root).as_posix())
        try:
            p=src.path(direct); item['path']=p.relative_to(src.root).as_posix(); src.digest(p)
            from wwmi_draw_resources import normalize_dxgi_format
            formats={normalize_dxgi_format(report['resources'][key].get('format','')) for key,v in report['resource_paths'].items() if Path(v)==p}
            if formats!={'R16_UINT'}:raise ValueError('direct remap R16_UINT layout not unambiguously declared')
            bp=_resource(report,'Blend.buf',position.parent)
            if bp is None:raise ValueError('direct remap has no declared Blend.buf companion')
            bp=src.path(bp); rel=bp.relative_to(src.root).as_posix()
            width=bp.stat().st_size//n
            if width not in (8,16) or bp.stat().st_size!=width*n:raise ValueError('direct remap companion layout invalid')
            k=width//2; raw=src.array(rel,'u1').reshape(n,width)
            if np.any(np.abs(raw[ids,k:].astype(np.int32).sum(axis=1)-255)>2):raise ValueError('direct remap companion weights invalid')
            remap=src.array(p.relative_to(src.root).as_posix(),'<u2')
            if remap.size!=n*k:raise ValueError('direct remap count differs from Blend')
            companion_keys=[c['resource'] for c in blend['candidates'] if c['path']==rel and c['status']=='validated_local_bytes']
            item.update(status='layout_and_weights_validated',influences=k,companion=rel,companion_bound_keys=companion_keys,
                        sha256=src.digest(p),companion_sha256=src.digest(bp),
                        positive_weight_global_ids=int(np.unique(remap.reshape(n,k)[ids][raw[ids,k:]>0]).size))
        except (ValueError,OSError,KeyError,TypeError,OverflowError,BudgetError) as exc:item['reason']=str(exc)
    # _palettes is the existing inverse verification. Limit reads to explicit
    # local forward/reverse declarations; unknown or missing resources stay unknown.
    scopes=out['skeleton_bindings']; specs=report.get('palette_specs',{})
    for scope in scopes:
        if scope is None:continue
        item={'scope':scope,'status':'no_explicit_palette_spec'};out['palette_candidates'].append(item)
        values=specs.get(scope,[])
        if not values:continue
        try:
            if len(values)!=1:raise ValueError('multiple palette specs')
            path,row,count=values[0];p=src.path(path);src.digest(p)
            reverse=_resource(report,'BlendRemapReverse.buf',p.parent)
            if reverse is None:raise ValueError('missing reverse palette')
            reverse=src.path(reverse);src.digest(reverse)
            # Apply the same file budget as other local array reads.
            src.array(p.relative_to(src.root).as_posix(),'<u2')
            src.array(reverse.relative_to(src.root).as_posix(),'<u2')
            # Cache the already verified table per local source session, not
            # in the production cache. Keys include both source digests.
            cache=getattr(src,'palette_checks_115a',None)
            if cache is None:cache={};src.palette_checks_115a=cache
            key=(scope,str(p),src.digest(p),str(reverse),src.digest(reverse),row,count)
            if key not in cache:cache[key]=_palettes(dict(report,palette_specs={scope:values})).get(scope)
            palette=cache[key]
            if palette is None:raise ValueError('palette inverse verification failed')
            item.update(status='inverse_verified',entries=len(palette))
            checks=[]
            for candidate in blend['candidates']:
                if candidate['status']!='validated_local_bytes':continue
                width=candidate['bytes_per_vertex'];k=width//2
                raw=src.array(candidate['path'],'u1').reshape(n,width)[ids]
                checks.append({'resource':candidate['resource'],'used_local_ids_in_palette':bool(np.all(raw[:,:k][raw[:,k:]>0]<len(palette)))})
            item['blend_candidate_checks']=checks
        except (ValueError,OSError,KeyError,TypeError,OverflowError,BudgetError) as exc:item.update(status='invalid_or_unverified',reason=str(exc))
    return out


def inspect_draw(src, report, d, row, ranges):
    result={'name':row['name'],'body_key':row['body_key'],'range_id':row['inspection_range_id'],
            'original_status':row['status'],'original_validation':row['validation'],
            'inspection_status':row['inspection_status'],'blockers':[], 'status':'blocked'}
    if row['inspection_status'] not in ('local_geometry','local_geometry_runtime_unverified'):
        result['blockers'].append('physical_geometry_unavailable');return result
    r=ranges[row['inspection_range_id']];ids=draw_vertices(src,r)
    result['physical_position']=r['position'];result['referenced_vertices']=len(ids)
    for slot,key in (('vb1','vector'),('vb4','blend')):
        result[key]=resource_candidates(src,report,d,slot,r['vertices'],ids)
        if not result[key]['all_declared_alternatives_invariant']:
            result['blockers'].append(key+'_missing_invalid_or_noninvariant')
    remap=result['remap']=remap_evidence(src,report,d,r,ids,result['blend'])
    direct=remap['direct_remap']
    # The existing wwmi_geometry.load and anatomy_geometry.load_bones explicitly
    # consume the authored Blend + per-vertex global remap, NOT the generated
    # runtime vb4, when that pair exists. Establish that same input independently.
    # A valid file is insufficient: it must be the declared companion of the
    # validated Position block, and the Blend must appear among authored bindings.
    direct_ready=(direct['status']=='layout_and_weights_validated' and bool(direct.get('companion_bound_keys')))
    result['offline_bone_route']='authored_direct_vertex_remap' if direct_ready else 'declared_binding_invariance'
    if direct_ready:
        result['blockers']=[x for x in result['blockers'] if x!='blend_missing_invalid_or_noninvariant']
        result['offline_blend_key']=direct['companion_bound_keys'][0]
    else:
        result['offline_blend_key']=result['blend']['offline_resource']
    if row['status']!='local_geometry':
        if eligibility(d)!='eligible':result['blockers'].append('outside_independent_geometry_proof')
        # The direct per-vertex map provides an offline namespace without
        # selecting or asserting the effective shader branch. Without it, a
        # recovered global/conditional scope is still unverified.
        if not direct_ready:
            for slot,values in remap['shader_slots'].items():
                if len(set(values))>1:result['blockers'].append(slot+'_runtime_alternatives')
            if len(set(remap['skeleton_bindings']))>1:result['blockers'].append('skeleton_scope_ambiguous')
            if remap['namespace_declared'] or any(v for values in remap['shader_slots'].values() for v in values):
                result['blockers'].append('global_or_shader_namespace_requires_verified_mapping')
    uv=d.get('bindings',{}).get('vb2',[])
    if any(v is not None and v not in report['resource_paths'] for v in uv) or (len(uv)>1 and not (row['status']=='local_geometry' and d.get('per_draw_uv',{}).get('runtime_selection_unknown'))):
        result['blockers'].append('uv_binding_not_invariant')
    if direct['status']=='invalid':result['blockers'].append('direct_remap_invalid')
    if direct['status']=='layout_and_weights_validated' and not direct_ready:result['blockers'].append('direct_remap_companion_not_bound')
    if not result['blockers']:
        result['status']='offline_projection_candidate' if row['status']!='local_geometry' else 'existing_adapter_candidate'
    return result


def project_report(report, rows, evidence):
    """New disposable input description; never change original validation or guards.
    Only a byte-proven invariant offline tuple or an independently validated
    authored direct vertex remap can be materialized. Existing
    export_body and numerical validators are still called on the derived input.
    """
    from wwmi_geometry import named_draws
    projected=deepcopy(report); named=list(named_draws(projected))
    if [n for n,_ in named]!=[r['name'] for r in rows]:raise Blocked('Draw inventory differs from physical evidence')
    if len(evidence)!=len(named) or any(e['status']=='blocked' for e in evidence):
        raise Blocked('Unverified required draw dependencies; no canonical input')
    for (name,d),row,e in zip(named,rows,evidence):
        if e['name']!=name or e['range_id']!=row['inspection_range_id']:raise Blocked('Mismatched offline dependency evidence')
        if e['status']!='offline_projection_candidate':continue
        for slot,k in (('vb1','vector'),('vb4','blend')):
            key=e['offline_blend_key'] if slot=='vb4' else e[k]['offline_resource']
            if not key:raise Blocked('Unproven offline stream')
            d['bindings'][slot]=[key]
        # This status is ONLY the validated offline descriptor consumed by
        # the existing CPU loader; the authored draw retains ambiguous_binding.
        d['validation']='size_validated'
    return projected


def verify_direct_remap_roundtrip(src, model, mapping, rows, ranges, evidence):
    """Verify actual canonical IDs/weights against authored bytes at the physical addresses.
    The production writer zeroes IDs for zero-weight influences and pads 4 to 8.
    Compare positive influences and weights, not unused padding IDs.
    """
    verified=0; mesh=model/'Meshes'; n=(mesh/'Position.buf').stat().st_size//12
    global_file=mesh/'BlendRemapVertexVG.buf'
    for row,e in zip(rows,evidence):
        if e.get('offline_bone_route')!='authored_direct_vertex_remap':continue
        if not global_file.is_file():raise Blocked('Canonical input lost authored direct global remap')
        r=ranges[row['inspection_range_id']];direct=e['remap']['direct_remap'];k=direct['influences'];ids=draw_vertices(src,r)
        source_blend=src.array(direct['companion'],'u1').reshape(r['vertices'],2*k)[ids]
        source_ids=src.array(direct['path'],'<u2').reshape(r['vertices'],k)[ids]
        if verified==0:
            blend=np.fromfile(mesh/'Blend.buf','u1').reshape(n,-1); width=blend.shape[1]//2
            remap=np.fromfile(global_file,'<u2').reshape(n,width)
        addr=mapping['draw_addresses'][row['name']]; ix=ids+addr['canonical_vertex_offset'];w=source_blend[:,k:]
        if (not np.array_equal(blend[ix,width:width+k],w) or np.any(blend[ix,width+k:]) or
                not np.array_equal(remap[ix,:k][w>0],source_ids[w>0])):
            raise Blocked('Direct vertex remap/weights do not round-trip: '+row['name'])
        verified+=1
    return verified


# 02L-F: explicit assignment validation, shared by the input bridge and the
# existing producer. No classification or inferred role defaults.
def explicit_roles(cfg, names):
    known=set(names); roles={}
    for key,role in (('skin','skin'),('move','garment'),('freeze','frozen')):
        values=cfg.get(key,[])
        if not isinstance(values,list) or len(set(values))!=len(values):
            raise Blocked('Invalid explicit role list: '+key)
        for name in values:
            if name not in known or name in roles:
                raise Blocked('Unknown or conflicting explicit role: '+str(name))
            roles[name]=role
    if set(roles)!=known:
        raise Blocked('Assign Skin, Clothing or Frozen to every authored draw')
    anatomy=cfg.get('anatomy',[])
    if not isinstance(anatomy,list) or len(set(anatomy))!=len(anatomy) or not anatomy or not set(anatomy)<=known:
        raise Blocked('Select explicit Anatomy for at least one known draw')
    if not cfg.get('skin'):raise Blocked('Select at least one Skin draw')
    return roles


def validate_manual_vertices(cfg, names, vertices, count):
    roles=explicit_roles(cfg,names); labels=np.zeros(count,np.uint8); anatomical=set(cfg['anatomy'])
    for name,role in roles.items():
        ids=np.asarray(vertices(name),dtype=np.int64)
        if not ids.size or ids.min()<0 or ids.max()>=count:
            raise Blocked('Invalid manual vertex mapping: '+name)
        code=1+2*('skin','garment','frozen').index(role)+int(name in anatomical)
        if np.any((labels[ids]!=0)&(labels[ids]!=code)):
            raise Blocked('Conflicting role or Anatomy on shared physical vertices: '+name)
        labels[ids]=code
    return roles

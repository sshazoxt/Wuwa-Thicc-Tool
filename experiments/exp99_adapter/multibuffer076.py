"""076: virtual multi-buffer analysis. No mutation of INI or mesh files.

A vertex address is scoped by its source position and authored blend binding.
Bone IDs from different resources are never assumed to denote the same joint.
The existing detectors consume an in-memory geometry, not a synthetic mod on disk.
"""
from pathlib import Path
from collections import defaultdict
from dataclasses import dataclass
import copy
import time
import numpy as np


@dataclass
class Geometry:
    positions: np.ndarray
    faces: dict
    origins: dict
    bi: np.ndarray
    bw: np.ndarray
    namespaces: dict
    notes: list


def _read_positions(path, baseline):
    p = Path(path)
    backup = Path(str(p) + '.orig')
    src = backup if baseline and backup.is_file() else p
    if p.stat().st_size % 12 or src.stat().st_size != p.stat().st_size:
        raise ValueError('Invalid or changed position buffer: ' + str(p))
    a = np.fromfile(src, dtype='<f4').reshape(-1, 3)
    if not len(a) or not np.isfinite(a).all():
        raise ValueError('Invalid position values: ' + str(src))
    return a


def _blend_source(report, draw, count):
    """Find a declared authored Blend source, never guess a filename by shape.

    A nullable binding denotes a possible runtime override; the sole authored
    candidate is useful as local evidence, not as proof of the runtime skeleton.
    Conventional main-buffer remap is accepted only if declared and sized.
    """
    paths, resources = report['resource_paths'], report['resources']
    candidates = draw.get('bindings', {}).get('vb4', [])
    files = defaultdict(set)
    for key in candidates:
        if key in paths:
            try:
                stride = int(resources[key].get('stride', '0'))
            except (TypeError, ValueError):
                continue
            if stride in (8, 16) and Path(paths[key]).is_file() and Path(paths[key]).stat().st_size == count*stride:
                files[paths[key]].add(stride)
    if len(files) != 1 or any(len(v) != 1 for v in files.values()):
        return None, None, None, 'unresolved blend'
    blend, strides = next(iter(files.items()))
    stride = next(iter(strides))
    pos = Path(draw['position'])
    b = Path(blend)
    remap = None
    # This is the existing WWMI main-buffer format, not a character-specific
    # rule. It does not imply equivalence with separate Scene/Catalog resources.
    if pos.name.lower() == 'position.buf' and b.name.lower() == 'blend.buf' and b.parent == pos.parent:
        for resource, filename in paths.items():
            p = Path(filename)
            if (p.parent == pos.parent and p.name.lower() == 'blendremapvertexvg.buf'
                    and resources[resource].get('format', '').upper() == 'DXGI_FORMAT_R16_UINT'
                    and p.is_file() and p.stat().st_size == count*stride):
                remap = str(p)
                break
    note = 'declared per-vertex remap' if remap else ('authored blend; runtime binding conditional' if None in candidates else 'authored local blend')
    return blend, stride, remap, note


def assemble(report, entries, *, baseline=True, bones=True):
    positions = []
    faces, origins, namespaces = {}, {}, {}
    notes = set()
    position_cache, index_cache, blocks, bone_blocks = {}, {}, {}, []
    offsets = 0
    for name, d in entries.items():
        pp, ip = d['position'], d['index']
        if pp not in position_cache:
            position_cache[pp] = _read_positions(pp, baseline)
        p = position_cache[pp]
        blend, stride, remap, note = _blend_source(report, d, len(p))
        # Without an explicit remap, different components or different authored
        # blend resources may have unrelated local bone palettes.
        scope = (pp, blend, remap, None if remap else d['component'])
        if scope not in blocks:
            start = offsets
            offsets += len(p)
            blocks[scope] = start
            positions.append(p)
            namespaces[scope] = dict(offset=start, count=len(p), blend=blend, remap=remap, status=note)
            if bones:
                if blend is None:
                    raw_ids = np.zeros((len(p), 1), dtype=np.int64)
                    raw_weights = np.zeros((len(p), 1), dtype=np.float64)
                else:
                    raw = np.fromfile(blend, dtype=np.uint8).reshape(len(p), stride)
                    k = stride//2
                    raw_ids = (np.fromfile(remap, dtype='<u2').reshape(len(p), k) if remap else raw[:, :k]).astype(np.int64)
                    raw_weights = raw[:, k:].astype(np.float64)/255.
                    # Do not normalize invalid bytes into plausible weights.
                    mass = raw_weights.sum(axis=1)
                    invalid = (mass > 0) & (np.abs(mass-1) > 2/255.)
                    if invalid.any():
                        notes.add('%s: %d rows with invalid weight sum omitted' % (Path(blend).name, invalid.sum()))
                        raw_weights[invalid] = 0
                bone_blocks.append((raw_ids, raw_weights))
            if baseline and not Path(pp+'.orig').is_file():
                notes.add('No verified .orig for '+pp+'; current buffer used as baseline.')
        else:
            start = blocks[scope]
        if ip not in index_cache:
            formats = {report['resources'][k].get('format', '').upper() for k, v in report['resource_paths'].items() if v == ip}
            formats &= {'DXGI_FORMAT_R16_UINT', 'DXGI_FORMAT_R32_UINT'}
            if len(formats) != 1:
                raise ValueError('Ambiguous index format: '+ip)
            dtype = '<u2' if 'DXGI_FORMAT_R16_UINT' in formats else '<u4'
            if Path(ip).stat().st_size % np.dtype(dtype).itemsize:
                raise ValueError('Invalid index buffer: '+ip)
            index_cache[ip] = np.fromfile(ip, dtype=dtype)
        idx = index_cache[ip]; s, c = d['start'], d['count']
        if s < 0 or c <= 0 or c % 3 or s+c > len(idx):
            raise ValueError('Invalid DrawIndexed range: '+name)
        t = idx[s:s+c].astype(np.int64) + d['base_vertex']
        if t.min() < 0 or t.max() >= len(p):
            raise ValueError('Invalid vertex reference: '+name)
        faces[name] = (t+start).reshape(-1,3)
        origins[name] = dict(position=pp, index=ip, offset=start, scope=scope, blend=blend, remap=remap)
    P = np.concatenate(positions).astype(np.float64) if positions else np.empty((0,3),dtype=np.float64)
    if bones:
        # Compact, noncolliding IDs across namespaces. Zero-weight slots are
        # assigned zero, which contributes no graph evidence.
        kmax = max((i.shape[1] for i,w in bone_blocks), default=1)
        bi = np.zeros((len(P), kmax), dtype=np.int64)
        bw = np.zeros((len(P), kmax), dtype=np.float64)
        row, next_id = 0, 1
        for ids, w in bone_blocks:
            mask = w > 0
            unique = np.unique(ids[mask])
            k = ids.shape[1]; n = len(ids)
            dst = bi[row:row+n, :k]
            if len(unique):
                dst[mask] = np.searchsorted(unique, ids[mask])+next_id
                next_id += len(unique)
            bw[row:row+n, :k] = w
            row += n
    else:
        bi = bw = None
    return Geometry(P, faces, origins, bi, bw, namespaces, sorted(notes))


def _plain(value):
    if isinstance(value, np.ndarray): return _plain(value.tolist())
    if isinstance(value, np.generic): return _plain(value.item())
    if isinstance(value, dict): return {str(k):_plain(v) for k,v in value.items()}
    if isinstance(value, (list, tuple)): return [_plain(v) for v in value]
    if isinstance(value, float) and not np.isfinite(value): return None
    return value


def diagnostic(mod, ini, report, entries, reference):
    from analysis_context import AnalysisContext, AnalysisOptions
    from cache_storage import read_section
    from thicc_edit import DEFAULT_CFG, FREEZE_RE, measure
    from detection002.fusion import evaluate
    from anatomical_reconstruction import diagnose as arf_diagnose, coverage
    from virtual_subparts import plan
    t0 = time.perf_counter()
    g = assemble(report, entries); P, faces = g.positions, g.faces
    cfg = copy.deepcopy(DEFAULT_CFG); cfg.update(read_section(mod,'thicc.json',{}) or {})
    comp = {n:d['component'] for n,d in entries.items()}
    meta = {n:dict(line=d['source_line'], visible=d['visible'], draw='%d, %d, %d'%(d['count'],d['start'],d['base_vertex']), component=comp[n], source_file=d['source_file'], position=d['position'], index=d['index'], blend=g.origins[n]['blend'], bone_namespace='scoped') for n,d in entries.items()}
    ctx = AnalysisContext(P, faces, options=AnalysisOptions())
    # Explicitly indicate that local namespaces have already been separated.
    # Fusion's conventional component offset must not be applied again.
    ctx.bone_namespace_scoped = True
    ctx.surface_reference_names = frozenset(reference['active'])
    def load_bones(path, count):
        if count != len(P): raise ValueError('Mismatched virtual geometry')
        if not np.any(g.bw): raise ValueError('No verified authored Blend data')
        return g.bi, g.bw
    # An INI file path cannot contain a child BlendRemapVertexVG.buf. Engines
    # therefore use the existing local/unknown mode; no fake global remap file.
    bones_path = str(Path(ini).resolve())
    known = sum(v['count'] for v in g.namespaces.values() if v['blend'])
    print('[076] Virtual assembly: %d vertices | %d parts | %d bone scopes | %d authored-weight vertices'%(len(P),len(faces),len(g.namespaces),known),flush=True)
    print('[076] No cross-resource global bone equivalence assumed.',flush=True)
    for scope, v in g.namespaces.items():
        print('[076] Scope: %s | component=%s | %s | %d vertices'%(Path(scope[0]).name,scope[3],v['status'],v['count']),flush=True)
    if g.notes: print('[076] Baseline/weight notes: %d (see warnings)'%len(g.notes),flush=True)
    evidence = evaluate(P,faces,comp,str(ini),meta,bones_path,load_bones,context=ctx)
    explicit = {n:r for key,r in (('skin','skin'),('freeze','frozen'),('move','garment')) for n in cfg.get(key,[]) if n in faces}
    roles = {n:explicit.get(n,'frozen' if comp[n] in (0,1,2) or FREEZE_RE.search(n) else 'skin' if evidence[n]['role']=='skin' else 'garment') for n in faces}
    active = set(reference['active'])
    saved_anatomy = [n for n in cfg.get('anatomy',[]) if n in faces]
    anatomy = saved_anatomy or [n for n in faces if n in active and (roles[n]=='skin' or comp[n]==2)]
    skin_active = [n for n in faces if n in active and roles[n]=='skin']
    recovered = []
    warnings = ['Complex INI: multi-buffer anatomy is diagnostic; Preview, Apply, Restore and physical Show/Hide remain disabled.']
    if len(entries)<len(report['draws']): warnings.append('Some DrawIndexed entries are unresolved or repeated; only resolved geometry is analyzed.')
    try:
        blocked = set(explicit) | {n for n in faces if n not in active or comp[n]<3 or FREEZE_RE.search(n)}
        recovered = arf_diagnose(P,faces,comp,str(ini),meta,evidence,bones_path,load_bones,reference,blocked=blocked,anatomy=[n for n in anatomy if n in active],effective_skin=skin_active,context=ctx) or []
        recovered = [n for n in recovered if n not in blocked]
        for n in recovered: roles[n]='skin'
        if not saved_anatomy: anatomy=list(dict.fromkeys(anatomy+recovered))
    except Exception as exc:
        warnings.append('ARF unavailable: '+str(exc))
        print('[076] ARF error:',repr(exc),flush=True)
    # Keep inactive/uncertain alternatives out of the automatic body reference.
    # Manual policies are retained, but measurements use a consistent active set.
    try:
        sub = plan(P,faces,comp,roles,anatomy,reference['active'],cfg,g.bi,g.bw,False,measure)
    except Exception as exc:
        warnings.append('Island recognition unavailable: '+str(exc))
        print('[076] Island recovery error:',repr(exc),flush=True)
        sub = dict(children={},policies={},faces=faces,parent={n:n for n in faces},roles=roles,anatomy=anatomy,reference=[n for n in faces if roles[n]=='skin'])
    regions = {}
    for n,e in evidence.items():
        f = e.get('stickman_regions') or {}
        if f:
            key,val=max(f.items(),key=lambda pair:pair[1]); regions[n]='~ %s %d%%'%(key,round(val*100))
    # Measure only selected leaves of the resolved default assembly. No union
    # of mutually exclusive variants is used to claim a complete skeleton.
    anatomical_leaves = [n for n in sub['anatomy'] if sub['parent'][n] in active]
    skin_leaves = [n for n,r in sub['roles'].items() if r=='skin' and sub['parent'][n] in active and n in anatomical_leaves]
    H = None; landmarks = {}; natural = {}; status = 'old_format'; coverage_report = {}
    if anatomical_leaves:
        anat_tri = np.concatenate([sub['faces'][n] for n in anatomical_leaves])
        anat_ids = np.unique(anat_tri)
        H = float(P[anat_ids,2].max())
        if skin_leaves:
            try:
                skin_tri = np.concatenate([sub['faces'][n] for n in skin_leaves]); skin_ids=np.unique(skin_tri)
                coverage_report=coverage(P,skin_ids,float(P[anat_ids,2].min()),H)
                if not all(coverage_report.values()): raise ValueError('Selected Skin lacks lower-body coverage')
                natural=measure(P,skin_ids,H,skin_tri)
                if not all(np.isfinite(v) for v in natural.values()) or not natural['ankle']<natural['knee']<natural['crotch']<natural['waist']:
                    raise ValueError('Invalid anatomical landmarks')
                landmarks=dict(natural); landmarks.update(cfg.get('landmarks',{}))
            except Exception as exc:
                natural={}; landmarks={}; warnings.append('Measurements provisional/unavailable: '+str(exc))
        else: warnings.append('No active Skin selected for measurements.')
    else: warnings.append('No resolved default anatomical parts selected.')
    # Report per-scope skeleton completeness as evidence, not a merged skeleton.
    from detection002 import skeleton
    scope_reports=[]
    scope_groups=defaultdict(list)
    for n in anatomical_leaves: scope_groups[g.origins[sub['parent'][n]]['scope']].append(n)
    for scope,names in scope_groups.items():
        ids=np.unique(np.concatenate([sub['faces'][n] for n in names]))
        if not np.any(g.bw[ids]): continue
        try:
            mask=np.zeros(len(P),bool); mask[ids]=True
            tri=np.concatenate([sub['faces'][n] for n in names])
            reg, info=skeleton.label_bones(P,g.bi,g.bw,H,vertex_mask=mask,triangles=tri)
            seeds=info['seeds']; C=info['centroid']
            keys=('foot_r','foot_l','head','hand_r','hand_l')
            complete=all(seeds.get(k) is not None for k in keys)
            if complete:
                rw=skeleton.region_weights(g.bi[ids],g.bw[ids],reg)
                complete=bool(C[seeds['foot_r'],2]<.2*H and C[seeds['foot_l'],2]<.2*H and C[seeds['head'],2]>.75*H and min(abs(C[seeds['hand_r'],0]),abs(C[seeds['hand_l'],0]))>.08*H and all(rw[k].sum()>100 for k in ('leg_l','leg_r','arm_l','arm_r')))
            scope_reports.append(dict(position=scope[0],component=scope[3],seeds=seeds,complete=complete))
            print('[076] Scoped Stickman %s: complete=%s | seeds=%s'%(Path(scope[0]).name,complete,seeds),flush=True)
        except Exception as exc:
            print('[076] Scoped Stickman unavailable:',repr(exc),flush=True)
    # No shared global skeleton is asserted even if one scope passes its tests.
    warnings.append('Bone namespaces remain separate; full cross-buffer skeleton correspondence is not verified.')
    if any('No verified .orig' in n for n in g.notes): warnings.append('Some buffers use current geometry as a first-seen baseline; no original backup was created.')
    if any('invalid weight' in n for n in g.notes): warnings.append('Some invalid authored weight rows were excluded; see structure076 diagnostics.')
    rows=[]
    for n in faces:
        role=roles[n]
        children=sub['children'].get(n,[])
        if n in sub['policies'] and children and len({c['role'] for c in children})==1: role=children[0]['role']
        z0,z1,nv=ctx.part(n).z_info
        rows.append((n,role,z0,z1,nv,regions.get(n,'')))
    cfg['anatomy']=list(dict.fromkeys(sub['parent'][n] for n in sub['anatomy']))
    if sub['children'] or not cfg.get('virtual_subparts'): cfg['virtual_subparts']=sub['policies']
    # Effective classifications are returned to Wardrobe; persistence remains
    # the GUI's existing Save and Analyze operation. No automatic overwrite.
    print('[076] Effective Skin: %d | ARF: %d | active anatomical leaves: %d | landmarks: %s'%(sum(r[1]=='skin' for r in rows),len(recovered),len(anatomical_leaves),bool(landmarks)),flush=True)
    print('[Patch 076] Multi-Buffer Anatomy Integration completed.',flush=True)
    return _plain(dict(parts=rows,cfg=cfg,draw_meta=meta,role_evidence=evidence,ready=False,anatomy_ready=bool(landmarks),landmarks=landmarks,natural=natural,warnings=warnings,subparts=sub['children'],split_parents=sorted(sub['policies']),full_body=reference,ini=str(ini),height=H,stickman=False,skeleton_status=status,arf_recovered=recovered,structure075=report['structure_type'],structure076=dict(scopes=scope_reports,coverage=coverage_report,notes=g.notes,global_skeleton_verified=False),_cache=dict(source='real',seconds=time.perf_counter()-t0)))


def island_view(report, entries, names, mode, include_ids):
    from virtual_subparts import PREFIX, islands, identity, tolerance
    g=assemble(report,entries,baseline=True,bones=False)
    # Original/current geometry use identical virtual vertex addresses.
    current=g if mode=='Original' else assemble(report,entries,baseline=False,bones=False)
    groups={}; out=[]
    eps=tolerance(g.positions)
    for name in names:
        parent=name if name in entries else name.rsplit(PREFIX,1)[0]
        if parent not in entries: raise ValueError('Unknown part: '+name)
        if mode=='Original' and not Path(entries[parent]['position']+'.orig').is_file():
            raise ValueError('Original buffer not verified: '+entries[parent]['position'])
        t=g.faces[parent]
        if name!=parent:
            if parent not in groups:
                groups[parent]={identity(parent,i,g.positions,tri):tri for i,tri in enumerate(islands(g.positions,t,eps),1)}
            if name not in groups[parent]: raise ValueError('Island changed; Analyze again: '+name)
            t=groups[parent][name]
        ids,local=np.unique(t,return_inverse=True)
        p=current.positions[ids]
        item=(name,p,local.reshape(-1,3),p if mode=='Original' else None)
        out.append(item+(ids,) if include_ids else item)
    return out

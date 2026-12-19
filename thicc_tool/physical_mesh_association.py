"""Buffer First physical mesh association (112): whole-stream topology hypotheses, no INI, anatomy or welding.
Physical paths and offsets are diagnostic input identities, not production UID.
"""
from collections import Counter
import hashlib
import os
from pathlib import Path
import time

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

from physical_buffer_discovery import discover_physical, enumerate_tree, open_checked, full_digest, same_open_file

# Resource limits, not anatomical thresholds. Never truncate a stream and call it valid.
MAX_FILE_BYTES = 128 * 1024**2
MAX_VERTICES = 4_000_000
MAX_TRIANGLES = 4_000_000
MAX_PAIRS_PER_INDEX = 8
MAX_PAIRS_TOTAL = 512
MAX_TRIANGLE_EVALUATIONS = 60_000_000
CHUNK = 100_000


def layout(row, kind):
    return [x for x in row['layouts'] if x['kind'] == kind]


def named(row, kind):
    return kind in row.get('name_hints', [])


def plausible_position(row):
    return bool(layout(row, 'position')) and (named(row, 'position') or (
        not row.get('name_hints') and any(x['evidence']=='sample_consistent' for x in layout(row,'position'))))


def family(row):
    h=row['family_hint']; return h['directory'],h['name_remainder']


def pair_candidates(index, positions):
    """Bounded tiers; omissions remain explicit. Never cross arbitrary folders."""
    d,f=family(index)
    exact=[p for p in positions if p['path']!=index['path'] and named(p,'position') and family(p)==(d,f)]
    local=[p for p in positions if p['path']!=index['path'] and family(p)[0]==d]
    cross=[p for p in positions if p['path']!=index['path'] and named(p,'position') and f is not None and family(p)[1]==f]
    if named(index,'index') and exact:
        pool,tier=exact,'same_directory_family'
    elif local:
        pool,tier=local,'same_directory_fallback'
    elif cross:
        pool,tier=cross,'cross_directory_named_family'
    else:
        pool,tier=[],'no_bounded_candidate'
    return sorted(pool,key=lambda p:p['path']),tier,len(positions)-int(any(p['path']==index['path'] for p in positions))-len(pool)


def read_array(root,row,entries,dtype):
    rel=row['path']; expected=entries[rel]['stamp']
    if row['size']>MAX_FILE_BYTES:
        raise BudgetError('file_byte_budget')
    with open_checked(root,rel,expected) as f:
        raw=f.read()
        if len(raw)!=expected[0] or not same_open_file(os.fstat(f.fileno()),expected):
            raise OSError('source changed during full read: '+rel)
    if hashlib.sha256(raw).hexdigest()!=row['sha256']:
        raise OSError('source digest differs from discovery: '+rel)
    return np.frombuffer(raw,dtype=dtype)


class BudgetError(Exception):
    pass


def physical_id(pos,idx,width):
    # Never equate distinct physical paths just because bytes are equal.
    import json
    key=['Current',pos['path'],pos['sha256'],0,12,idx['path'],idx['sha256'],0,width,0]
    return hashlib.sha256(json.dumps(key,ensure_ascii=False).encode()).hexdigest()


def partition(P,T,valid):
    """Index-connected islands only. No coordinate weld or mutation.
    All physical vertex indices preserved; -1 for unreferenced or degenerate-only.
    Island identifier = smallest referenced physical vertex index.
    """
    t=T[valid].astype(np.int32,copy=False)
    # Two edges per face suffice for connectivity, no need to build 3 or weld seams.
    a=np.concatenate((t[:,0],t[:,1])); b=np.concatenate((t[:,1],t[:,2]))
    graph=coo_matrix((np.ones(len(a),dtype=bool),(a,b)),shape=(len(P),len(P))).tocsr()
    _,labels=connected_components(graph,directed=False)
    del graph,a,b
    ids=np.unique(t); labels_used=labels[ids]
    minima=np.full(int(labels.max())+1,len(P),dtype=np.int32)
    np.minimum.at(minima,labels_used,ids)
    vmap=np.full(len(P),-1,dtype=np.int32); vmap[ids]=minima[labels_used]
    fmap=np.full(len(T),-1,dtype=np.int32); fmap[valid]=vmap[t[:,0]]
    if not np.all(vmap[t]==fmap[valid,None]):
        raise AssertionError('inconsistent physical connectivity')
    # Exact duplicate triangles ignoring winding, not deduplicated in source mapping.
    unique=np.unique(np.sort(t,axis=1),axis=0)
    unique_faces=len(unique); del unique
    # Aggregate by physical island ID without per-island full scans.
    vc=np.bincount(vmap[ids],minlength=len(P)); fc=np.bincount(fmap[valid],minlength=len(P))
    groups=np.flatnonzero(vc)
    # Bound JSON preview; full membership is in NPZ, full counts in CSV via arrays.
    order=groups[np.argsort(-vc[groups],kind='stable')]
    preview=[{'island_id':int(g),'vertices':int(vc[g]),'triangles':int(fc[g])} for g in order[:100]]
    return {'islands':len(groups),'referenced_nondegenerate_vertices':len(ids),
            'unique_nondegenerate_triangles':unique_faces,'duplicate_nondegenerate_triangles':len(t)-unique_faces,
            'largest_island_vertex_fraction':float(vc[groups].max()/len(ids)),
            'island_preview':preview,'island_preview_truncated':len(groups)>100},(vmap,fmap)


def position_evidence(P):
    # Full-stream evidence, also available for an unpaired point-cloud hypothesis.
    finite=np.isfinite(P)
    m={'vertices':len(P),'nonfinite_values':int(np.count_nonzero(~finite))}
    if not len(P) or m['nonfinite_values']:
        return {**m,'status':'invalid_or_empty_xyz'}
    lo=P.min(axis=0).astype(np.float64); hi=P.max(axis=0).astype(np.float64)
    nonzero=P!=0; n=int(nonzero.sum())
    normal=int(np.count_nonzero(np.abs(P)>=np.finfo(np.float32).tiny))
    status='finite_varying_xyz' if np.any(hi>lo) and normal else 'constant_or_subnormal_xyz'
    return {**m,'status':status,'bounds_min':lo.tolist(),'bounds_max':hi.tolist(),
            'nonzero_values':n,'subnormal_nonzero_values':n-normal}


def topology(P,I,pos_evidence=None):
    """Assess every triangle in a zero-offset, base-zero stream, no range invention."""
    if len(P)>MAX_VERTICES or len(I)//3>MAX_TRIANGLES:
        raise BudgetError('vertex_or_triangle_budget')
    m={'vertices':len(P),'indices':len(I),'triangles':len(I)//3,'index_width_bytes':I.dtype.itemsize,
       'position_offset_bytes':0,'index_offset_bytes':0,'base_vertex':0}
    if not len(P) or not len(I) or len(I)%3:
        return 'invalid_whole_stream_size',m,None
    m['index_min']=int(I.min()); m['index_max']=int(I.max()); m['zero_index_fraction']=float(np.count_nonzero(I==0)/len(I))
    m['out_of_range_indices']=int(np.count_nonzero(I>=len(P)))
    e=position_evidence(P) if pos_evidence is None else pos_evidence
    m['nonfinite_position_values']=e['nonfinite_values']; m['xyz_evidence']=e['status']
    if m['out_of_range_indices'] or m['nonfinite_position_values']:
        return 'invalid_range_or_positions',m,None
    if not any(b>a for a,b in zip(e['bounds_min'],e['bounds_max'])):
        return 'constant_positions',m,None
    T=I.reshape(-1,3); valid=np.zeros(len(T),dtype=bool)
    repeated=zero=near=0; max_edge=0.; area_sum=0.
    for start in range(0,len(T),CHUNK):
        tri=T[start:start+CHUNK]; q=P[tri].astype(np.float64)
        rep=(tri[:,0]==tri[:,1])|(tri[:,1]==tri[:,2])|(tri[:,0]==tri[:,2])
        u=q[:,1]-q[:,0]; v=q[:,2]-q[:,0]; w=q[:,2]-q[:,1]
        edge2=np.maximum.reduce((np.einsum('ij,ij->i',u,u),np.einsum('ij,ij->i',v,v),np.einsum('ij,ij->i',w,w)))
        area2=np.linalg.norm(np.cross(u,v),axis=1)
        good=(~rep)&(area2>0)
        repeated+=int(rep.sum()); zero+=int(((~rep)&(area2==0)).sum())
        near+=int((good&(area2<=edge2*1e-10)).sum()); valid[start:start+len(tri)]=good
        max_edge=max(max_edge,float(edge2.max())); area_sum+=float(area2.sum())*.5
    n=int(valid.sum()); m.update(repeated_index_triangles=repeated,zero_area_distinct_index_triangles=zero,
        nondegenerate_triangles=n,near_degenerate_nondegenerate_triangles=near,
        degenerate_fraction=(len(T)-n)/len(T),max_edge_length=float(np.sqrt(max_edge)),triangle_area_sum=area_sum,
        referenced_vertices=int(np.count_nonzero(np.bincount(I.astype(np.int64),minlength=len(P)))))
    if I.dtype.itemsize==2 and len(I)%2==0:
        m['odd_word_zero_fraction']=float(np.count_nonzero(I[1::2]==0)/len(I[1::2]))
    if not n:
        return 'all_triangles_degenerate',m,None
    details,maps=partition(P,T,valid); m.update(details)
    return 'viable_hypothesis',m,maps


def decision(records, tier, omitted_budget, named_index):
    viable=[r for r in records if r['result']=='viable_hypothesis']
    if omitted_budget or any(r['result']=='not_tested_budget' for r in records):
        return 'incomplete_budget',None
    if not viable:
        return 'unresolved',None
    if len(viable)==1 and tier=='same_directory_family' and named_index and viable[0]['metrics']['xyz_evidence']=='finite_varying_xyz' and all(r['result']!='read_error' for r in records):
        return 'supported_whole_stream_hypothesis',viable[0]['id']
    # Diagnostic preference only: exact zero high words and higher degeneracy in
    # the reinterpretation as 16-bit. Never suppress a viable competing layout.
    if len(viable)==2 and tier=='same_directory_family' and named_index and viable[0]['position']==viable[1]['position']:
        by_width={r['index_width_bytes']:r for r in viable}
        if set(by_width)=={2,4}:
            a,b=by_width[2]['metrics'],by_width[4]['metrics']
            if b['xyz_evidence']=='finite_varying_xyz' and a.get('odd_word_zero_fraction')==1.0 and a['degenerate_fraction']>b['degenerate_fraction'] and b['degenerate_fraction']==0:
                return 'ambiguous_prefer_r32_diagnostic',by_width[4]['id']
    return 'ambiguous',None


def scan(root, store_mapping):
    """Shared read-only association. The caller chooses the mapping sink.

    No output directories, INI or anatomical dependencies are required here.
    Returns the verified source manifest alongside the diagnostic evidence.
    """
    root=Path(root).resolve(strict=True)
    t0=time.perf_counter(); initial,errors=enumerate_tree(root)
    discovery,rows=discover_physical(root); t1=time.perf_counter()
    entries,errs=enumerate_tree(root); errors+=errs
    if initial!=entries or not discovery['verification']['passed']:
        errors.append({'error':'source changed or discovery incomplete before topology'})
    candidates=[r for r in rows if r['status'] in ('supported_candidate','ambiguous') and r['sha256']]
    positions=[r for r in candidates if plausible_position(r)]
    indices=[r for r in candidates if layout(r,'index') and (named(r,'index') or not r.get('name_hints'))]
    # Prioritize explicitly named index hypotheses, then unknowns. Unknowns are never
    # declared supported automatically; they may be shape keys or other resources.
    indices.sort(key=lambda r:(not named(r,'index'),r['path']))
    records=[]; groups=[]; used=set(); pos_viable=set(); pos_supported=set(); evaluated=0
    position_details={}; triangle_evaluations=0
    if not errors:
        for idx in indices:
            pool,tier,outside=pair_candidates(idx,positions)
            limit=min(MAX_PAIRS_PER_INDEX,max(0,MAX_PAIRS_TOTAL-evaluated))
            group={'index':idx['path'],'named_index':named(idx,'index'),'tier':tier,
                   'candidate_positions':[p['path'] for p in pool], 'outside_tier_position_count':outside,
                   'omitted_due_to_budget':[p['path'] for p in pool[limit:]],'hypotheses':[]}
            local=[]
            for pos in pool[:limit]:
                evaluated+=1
                # At most one Position and one Index stream are loaded per pair.
                P=None; raw=None; load_error=None
                try:
                    if pos['size']//12>MAX_VERTICES:
                        raise BudgetError('vertex_budget')
                    P=read_array(root,pos,entries,'<f4').reshape(-1,3); used.add(pos['path'])
                    if pos['path'] not in position_details:
                        position_details[pos['path']]=position_evidence(P)
                    raw=read_array(root,idx,entries,'u1'); used.add(idx['path'])
                except BudgetError as exc:
                    load_error=('not_tested_budget',str(exc))
                except (OSError,ValueError) as exc:
                    load_error=('read_error',str(exc)); errors.append({'path':idx['path'],'position':pos['path'],'error':str(exc)})
                for width in (2,4):
                    rid=physical_id(pos,idx,width)
                    r={'id':rid,'position':pos['path'],'index':idx['path'],'index_width_bytes':width,
                       'position_sha256':pos['sha256'],'index_sha256':idx['sha256'],'state':'Current',
                       'position_stride_bytes':12,'position_offset_bytes':0,'index_offset_bytes':0,'base_vertex':0,
                       'position_size_bytes':pos['size'],'index_size_bytes':idx['size'],'association_tier':tier,
                       'result':None,'metrics':{},'mapping':None}
                    start=time.perf_counter()
                    if idx['size']%(width*3):
                        r['result']='invalid_whole_stream_size'
                    elif load_error:
                        r['result'],r['reason']=load_error
                    elif triangle_evaluations + idx['size']//(width*3)>MAX_TRIANGLE_EVALUATIONS:
                        r['result']='not_tested_budget'; r['reason']='aggregate_triangle_budget'
                    else:
                        try:
                            triangle_evaluations+=idx['size']//(width*3)
                            result,m,maps=topology(P,raw.view('<u2' if width==2 else '<u4'),position_details[pos['path']])
                            r.update(result=result,metrics=m)
                            if maps is not None:
                                r['mapping'],r['mapping_bytes']=store_mapping(rid,len(records)+1,maps)
                                pos_viable.add(pos['path'])
                            del maps
                        except BudgetError as exc:
                            r['result']='not_tested_budget'; r['reason']=str(exc)
                    r['elapsed_seconds']=time.perf_counter()-start
                    local.append(r); records.append(r); group['hypotheses'].append(rid)
                del P,raw
            status,preferred=decision(local,tier,bool(group['omitted_due_to_budget']),group['named_index'])
            group.update(status=status,preferred_hypothesis=preferred)
            if status=='supported_whole_stream_hypothesis':
                pos_supported.add(next(r['position'] for r in local if r['id']==preferred))
            groups.append(group)
        # A Position candidate with no tested Index still gets full XYZ evidence.
        for pos in positions:
            if pos['path'] in position_details: continue
            try:
                if pos['size']//12>MAX_VERTICES: raise BudgetError('vertex_budget')
                P=read_array(root,pos,entries,'<f4').reshape(-1,3); used.add(pos['path'])
                position_details[pos['path']]=position_evidence(P)
                del P
            except BudgetError as exc:
                position_details[pos['path']]={'status':'not_tested_budget','reason':str(exc)}
            except (OSError,ValueError) as exc:
                position_details[pos['path']]={'status':'read_error','reason':str(exc)}
                errors.append({'path':pos['path'],'error':str(exc)})
    t2=time.perf_counter()
    # Re-hash every previously hashed file after topology; not just the selected pairs.
    changed=[]; verified=0; hash_bytes=0
    for row in rows:
        if not row['sha256']: continue
        rel=row['path']
        try:
            with open_checked(root,rel,entries[rel]['stamp']) as f:
                digest,n=full_digest(f,entries[rel]['stamp']); hash_bytes+=n
            if digest==row['sha256']: verified+=1
            else: changed.append(rel)
        except (OSError,KeyError) as exc:
            changed.append(rel); errors.append({'path':rel,'error':str(exc)})
    after,errs=enumerate_tree(root); errors+=errs
    changed=sorted(set(changed)|{p for p in initial.keys()|after.keys() if initial.get(p)!=after.get(p)})
    t3=time.perf_counter()
    position_states=[{'path':p['path'],'sha256':p['sha256'],'vertices_if_xyz':p['size']//12,
                      'status':'supported_hypothesis' if p['path'] in pos_supported else 'ambiguous_geometry' if p['path'] in pos_viable else 'position_candidate_no_viable_index',
                      'xyz_evidence':position_details.get(p['path'],{'status':'not_tested'}),
                      'point_cloud_candidate_only':p['path'] not in pos_viable and position_details.get(p['path'],{}).get('status')=='finite_varying_xyz'} for p in positions]
    summary={'source':str(root),'ini_parsed':False,'anatomy_published':False,'bodies_interpreted':0,
             'confirmed_semantic_meshes':0,'source_state':'Current','position_candidates':len(positions),
             'index_candidates':len(indices),'named_positions':sum(named(p,'position') for p in positions),
             'named_indices':sum(named(i,'index') for i in indices),'pairs_evaluated':evaluated,
             'group_status_counts':dict(Counter(g['status'] for g in groups)),
             'named_index_status_counts':dict(Counter(g['status'] for g in groups if g['named_index'])),
             'unnamed_index_status_counts':dict(Counter(g['status'] for g in groups if not g['named_index'])),
             'hypothesis_status_counts':dict(Counter(r['result'] for r in records)),
             'supported_position_paths':len(pos_supported),'positions_without_viable_index':len(positions)-len(pos_viable),
             'position_state_counts':dict(Counter(p['status'] for p in position_states)),
             'mapping_files':sum(bool(r['mapping']) for r in records),'mapping_bytes':sum(r.get('mapping_bytes',0) for r in records),
             'full_array_reads_distinct_paths':len(used),'triangle_evaluation_budget_used':triangle_evaluations,'limits':{'file_bytes':MAX_FILE_BYTES,'vertices':MAX_VERTICES,'triangles':MAX_TRIANGLES,'pairs_per_index':MAX_PAIRS_PER_INDEX,'pairs_total':MAX_PAIRS_TOTAL,'triangle_evaluations':MAX_TRIANGLE_EVALUATIONS},
             'verification':{'passed':not changed and not errors,'hash_verified_files':verified,'final_hash_bytes':hash_bytes,
                             'changed_paths':changed,'errors':errors,'stamp_entries':len(initial)},
             'timings_seconds':{'discovery_and_snapshots':t1-t0,'association_and_mapping':t2-t1,'final_verification':t3-t2,'total':t3-t0},
             'discovery_111':discovery}
    return summary,rows,position_states,groups,records,initial


def inspect(root,output):
    """Compatibility export for historical experiments, not production storage."""
    root=Path(root).resolve(strict=True); output=Path(output).resolve()
    if output.is_relative_to(root):
        raise ValueError('Output must be outside source mod')
    output.mkdir(parents=True,exist_ok=False); (output/'mappings').mkdir()
    def store_mapping(rid,number,maps):
        rel=f'mappings/h{number:06d}.npz'
        np.savez_compressed(output/rel,vertex_island_id=maps[0],triangle_island_id=maps[1])
        return rel,(output/rel).stat().st_size
    return scan(root,store_mapping)[:5]

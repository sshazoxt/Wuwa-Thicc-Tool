"""Weighted automatic suggestions, with bounded progressive detection (047A)."""
import contextlib
import math
import os
import re
import time
import numpy as np
from . import legacy_geometry as lg, skeleton, shape_recognition, surface_evidence
from . import stickman_precheck
from wwmi_role_evidence import _island_evidence, welded_island_evidence

WEIGHTS = dict(surface=40., stickman=25., welded=12., shape=8., height=6.,
               naming=5., topology=3., vertices=1.)
KNOWN = {0:'front_hair', 1:'back_hair', 2:'face'}
# Bounds on normalized votes, including the zero contribution of unavailable evidence.
BOUNDS = dict(surface=(-1.,1.), stickman=(0.,1.), welded=(-.5,1.),
              shape=(-.5,.5), height=(0.,1.), naming=(-1.,1.),
              topology=(-1.,0.), vertices=(0.,1.))

class Quiet:
    def write(self, s): return len(s)
    def flush(self): pass


def body_name(name):
    """069: explicit Body marker takes precedence over conflicting name hints."""
    return "body" in name.casefold()


def classify_part(component_id, evidence, weights=None):
    weights = WEIGHTS if weights is None else weights
    if component_id in KNOWN:
        return dict(role=KNOWN[component_id], fixed=True, score=None, coverage=None, contributions={})
    total = sum(weights.values())
    if total <= 0 or any(not math.isfinite(w) or w < 0 for w in weights.values()):
        raise ValueError('Invalid detection weights')
    contributions = {}
    for k, w in weights.items():
        v = evidence.get(k)
        contributions[k] = None if v is None or not math.isfinite(float(v)) else w * max(-1., min(1., float(v)))
    available = sum(weights[k] for k,v in contributions.items() if v is not None)
    score = sum(v for v in contributions.values() if v is not None)*100/total
    if not available: role, strength = 'unresolved', 'insufficient'
    elif score >= 60: role, strength = 'skin', 'strong'
    elif score >= 40: role, strength = 'skin', 'candidate'
    elif score >= 20: role, strength = 'ambiguous', 'partial'
    elif score <= -20: role, strength = 'garment', 'candidate'
    else: role, strength = 'unresolved', 'insufficient'
    return dict(role=role, fixed=False, score=round(score,3) if available else None,
                strength=strength, coverage=available/total, contributions=contributions)


def score_interval(evidence, pending, weights=None):
    weights = WEIGHTS if weights is None else weights
    total = sum(weights.values())
    if total <= 0 or any(not math.isfinite(w) or w < 0 for w in weights.values()):
        raise ValueError('Invalid detection weights')
    lo = hi = 0.
    for k,w in weights.items():
        if k in pending:
            a,b = BOUNDS.get(k,(-1.,1.)); lo += w*a; hi += w*b
        else:
            v=evidence.get(k)
            if v is not None and math.isfinite(float(v)):
                v=w*max(-1.,min(1.,float(v))); lo+=v; hi+=v
    return lo*100/total, hi*100/total


def guaranteed_classification(component_id, evidence, pending, weights=None):
    """Use the real classifier at both bounds; preserve its strength as well as role."""
    weights = WEIGHTS if weights is None else weights
    if not pending: return None
    if not any(w>0 and evidence.get(k) is not None and math.isfinite(float(evidence[k]))
               for k,w in weights.items() if k not in pending):
        return None
    low=dict(evidence); high=dict(evidence)
    for k in pending:
        low[k],high[k]=BOUNDS.get(k,(-1.,1.))
    a=classify_part(component_id,low,weights); b=classify_part(component_id,high,weights)
    if (a['role'],a['strength']) == (b['role'],b['strength']):
        return a['role'],a['strength']
    return None


def topology_veto(name, raw, fragmented, welded_count, welded_fraction):
    rescue=bool(fragmented and welded_count<=2 and welded_fraction>=.90 and re.search(r'(?:skin|body|nude|basebody)',name,re.I))
    return bool(raw and fragmented and not rescue),rescue


def deferred_veto(P, part, name, record):
    """Compute only the legacy veto needed by ARF, not a new weighted score.

    Preserve the original topology/welded formulas. Reuse existing welded
    evidence; no global geometry or other detector is recomputed.
    """
    if not record.get('raw_skin'): return False, []
    t=part.triangles
    i,f=_island_evidence(t,local_geometry=(part.vertex_ids,part.local_triangles))
    calls=['topology']
    fragmented=i>=12 and f<.35 and len(t)>=100
    if not fragmented: return False,calls
    if 'welded_islands' in record:
        j,g=record['welded_islands'],record['welded_dominant_fraction']
    else:
        calls.append('welded')
        j,g=welded_island_evidence(P,t,local_geometry=(part.vertex_ids,part.local_triangles),points=part.points)
    return topology_veto(name,True,fragmented,j,g)[0],calls


class DeferredARFEvidence(dict):
    """Per-run record. Only reading the legacy veto triggers the ARF request.

    Cache serialization via items() is deliberately passive. The weighted
    snapshot (score, bounds, omitted votes) remains unchanged.
    """
    def __init__(self, record, resolver):
        super().__init__(record)
        self._resolver=resolver

    def _ensure_veto(self):
        if self._resolver is None: return
        resolver=self._resolver
        self._resolver=None
        veto,calls=resolver(self)
        self['veto_auto_skin']=veto
        self['arf_deferred_detectors']=calls
        self['arf_veto_deferred']=False

    def get(self, key, default=None):
        if key=='veto_auto_skin': self._ensure_veto()
        return super().get(key,default)

    def __getitem__(self,key):
        if key=='veto_auto_skin': self._ensure_veto()
        return super().__getitem__(key)


def attach_arf_evidence(parts, P, context, on_error):
    """Attach fresh per-run requests to both real and cached detection results."""
    for name, record in list(parts.items()):
        if not (record.get('early_exit') and record.get('role') in ('ambiguous','unresolved')
                and (record.get('contributions',{}).get('naming') or 0)>0
                and record.get('raw_skin') and record.get('vertices',0)>=20
                and 'topology' in record.get('skipped_detectors',[])):
            continue
        def resolve(r,n=name):
            start=time.perf_counter()
            try:
                veto,calls=deferred_veto(P,context.part(n),n,r)
                print('[ARF] Deferred veto: %s | veto=%s | detectors=%s | %.3fs'%(n,veto,calls,time.perf_counter()-start),flush=True)
                return veto,calls
            except Exception as ex:
                on_error(n,ex)
                # Do not promote an unchecked candidate after a detector error.
                return True,['error']
        wrapped=DeferredARFEvidence(record,resolve)
        wrapped['arf_veto_deferred']=True
        parts[name]=wrapped
    return parts


def evaluate(P, faces, comp, ini, meta, bones_path, load_bones, verbose=False, context=None):
    start=time.perf_counter(); N=len(P); names=list(faces)
    from analysis_context import AnalysisContext, AnalysisOptions
    context = context or AnalysisContext(P, faces, options=AnalysisOptions(debug=verbose))
    verbose = context.options.debug
    mode=context.options.effective_detection_mode
    fast=mode=='fast'
    use_precheck=fast and not verbose and context.options.analysis_profile=='production'
    precheck_stats=dict(geometry=0,centroid=0,full=0,fallback=0,seconds=0.)
    V={n:context.vertex_ids(n) for n in names}
    body=[n for n in names if comp[n]>=3]; face=[n for n in names if comp[n]==2]
    filtered=face+body
    def union(ns): return context.union(ns)
    def triangles(ns): return np.concatenate([faces[n] for n in ns]) if ns else np.empty((0,3),dtype=np.int64)
    faceids=union(face); filterids=union(filtered)
    H=float(P[faceids,2].max()) if len(faceids) else float(P[filterids,2].max()) if len(filterids) else float(P[:,2].max())
    extent=H-float(P[filterids,2].min()) if len(filterids) else float(np.ptp(P[:,2]))
    info={n:context.part(n).z_info for n in names}
    print('\n===== WEIGHTED DETECTION 002 =====',flush=True)
    print('Mode:',mode,'| Weights:',WEIGHTS,'| face Zmax:',H,'| fixed 0/1/2 excluded')
    raw=[]; evidence={}; details={}; pending={}; resolved={}; calls=dict(surface=0,stickman=0,welded=0,topology=0,shape=0)
    for n in body:
        lo,hi,nv=info[n]; named=body_name(n) or bool(lg.SKIN_RE.search(n)); excluded=not body_name(n) and bool(lg.NOT_SKIN_RE.search(n) or lg.FREEZE_RE.search(n))
        height=bool(H>0 and lo<.15*H and hi>.70*H)
        if not excluded and (named or (height and nv>3000)): raw.append(n)
        evidence[n]=dict(surface=None,stickman=None,welded=None,shape=None,height=float(height),naming=-1. if excluded else float(named),topology=None,vertices=float(nv>3000))
        details[n]=dict(name_skin=named,excluded_name=excluded,height_match=height,vertices=nv)
        pending[n]={'surface','stickman','welded','shape','topology'}
    if raw:
        lo=min(info[n][0] for n in raw)
        raw += [n for n in body if n not in raw and info[n][0]<.12*H and info[n][1]>lo-.04*H and info[n][1]<.65*H and (body_name(n) or not lg.NOT_SKIN_RE.search(n))]
    for n in body: details[n]['raw_skin']=n in raw

    def exit_if_safe(n):
        if not fast or not pending[n]: return False
        result=guaranteed_classification(comp[n],evidence[n],pending[n])
        if result is None: return False
        resolved[n]=result
        return True

    def welded(n):
        calls['welded']+=1; e=evidence[n]; d=details[n]
        try:
            j,g=welded_island_evidence(P,faces[n],local_geometry=(V[n],context.part(n).local_triangles),points=context.part(n).points)
            d.update(welded_islands=j,welded_dominant_fraction=g)
            e['welded']=1. if g>=.90 else .75 if g>=.70 else .25 if g>=.40 else -.50
        except Exception as ex: print('[Detection] welded',n,ex)
        pending[n].discard('welded')

    def indexed(n):
        calls['topology']+=1; e=evidence[n]; d=details[n]
        try:
            i,f=_island_evidence(faces[n], local_geometry=(V[n],context.part(n).local_triangles)); d.update(islands=i,dominant_fraction=f)
            fragmented=i>=12 and f<.35 and len(faces[n])>=100
            d['fragmented']=bool(fragmented)
            e['topology']=0. if not (n in raw and fragmented) else None
            if 'welded_islands' in d:
                j,g=d['welded_islands'],d['welded_dominant_fraction']
                veto,rescue=topology_veto(n,n in raw,fragmented,j,g)
                d.update(veto_auto_skin=veto,index_fragmentation_rescued=bool(rescue)); e['topology']=-1. if veto else 0.
        except Exception as ex: print('[Detection] indexed',n,ex)
        pending[n].discard('topology')

    def shape(n):
        calls['shape']+=1; e=evidence[n]; d=details[n]
        try:
            sh=shape_recognition.describe(P,faces[n],extent,debug=verbose,vertex_ids=V[n],local_faces=context.part(n).local_triangles,points=context.part(n).points); label=sh['label']; d['shape']={k:sh[k] for k in ('label','islands','dominant','surface')}; d['shape']['dominant_profile']=sh['profiles'][0] if sh['profiles'] else None
            e['shape']=.5 if label=='candidato volumen inferior' else -.5 if label.startswith('fragmentado') else 0.
        except Exception as ex: print('[Detection] shape',n,ex)
        pending[n].discard('shape')

    bi=bw=None; unified=False
    try:
        bi,bw=context.bones(bones_path,N,load_bones); vg=os.path.join(bones_path,'BlendRemapVertexVG.buf')
        unified=os.path.isfile(vg) and os.path.getsize(vg)==N*bi.shape[1]*2
    except Exception as ex: print('[Detection] Bone data unavailable:',ex)
    def stick(ns, anchor=False, prepared=None):
        v=union(ns); mask=np.zeros(N,bool); mask[v]=True; fm=np.zeros(N,bool); fm[np.intersect1d(faceids,v)]=True
        with contextlib.redirect_stdout(Quiet()):
            if prepared is not None and not anchor:
                r,s=stickman_precheck.label_prepared(P,bi,bw,H,mask,triangles(ns),prepared)
            else:
                r,s=skeleton.label_bones(P,bi,bw,H,vertex_mask=mask,triangles=triangles(ns),face_mask=fm if anchor else None)
        rw=skeleton.region_weights(bi,bw,r) if anchor else skeleton.region_weights(bi[v],bw[v],r); seeds=s['seeds']; C=s['centroid']
        good=all(seeds.get(k) is not None for k in ('foot_r','foot_l','head','hand_r','hand_l'))
        if good:
            good=bool(C[seeds['foot_r'],2]<.2*H and C[seeds['foot_l'],2]<.2*H and C[seeds['head'],2]>.75*H and min(abs(C[seeds['hand_r'],0]),abs(C[seeds['hand_l'],0]))>.08*H and all((rw[k][v] if anchor else rw[k]).sum()>100 for k in ('leg_l','leg_r','arm_l','arm_r')))
        return rw,s,good
    def individual(n):
        if bi is not None and H>0:
            calls['stickman']+=1
            try:
                prepared=None
                if use_precheck:
                    t0=time.perf_counter()
                    try:
                        ids=union([n])
                        reason,prepared=stickman_precheck.precheck(P[ids],bi[ids],bw[ids],H)
                    except (ValueError,IndexError,FloatingPointError,OverflowError):
                        reason,prepared=None,None
                        precheck_stats['fallback']+=1
                    finally:
                        precheck_stats['seconds']+=time.perf_counter()-t0
                    if reason:
                        precheck_stats[reason.split(':',1)[0]]+=1
                        details[n].update(stickman_complete=False)
                        evidence[n]['stickman']=0.0
                        pending[n].discard('stickman')
                        return
                    precheck_stats['full']+=1
                rw,s,good=stick([n],prepared=prepared); fractions={k:float(x.mean()) for k,x in rw.items()}
                details[n].update(stickman_complete=good,stickman_regions=fractions,stickman_seeds=s['seeds']); evidence[n]['stickman']=float(good)
            except Exception as ex: print('[Detection] individual Stickman',n,ex)
        pending[n].discard('stickman')
    global_st=None
    if bi is not None and H>0 and unified and filtered:
        try: global_st=stick(filtered,True)
        except Exception as ex: print('[Detection] filtered Stickman',ex)
    scoped_cache = []
    def scoped_bones():
        if unified or bi is None: return bi
        if scoped_cache: return scoped_cache[0]
        vc=np.full(N,-1,dtype=np.int64)
        for n in names:
            if np.any((vc[V[n]]!=-1)&(vc[V[n]]!=comp[n])): raise ValueError('Shared vertices across local namespaces')
            vc[V[n]]=comp[n]
        scoped_cache.append(bi+(vc[:,None]+1)*(int(bi.max())+1))
        return scoped_cache[0]
    def surfaces(ns):
        calls['surface']+=1
        v=union(ns); t=triangles(ns)
        if global_st and global_st[2]:
            rw=global_st[0]; arm=rw['arm_l']+rw['arm_r']; v=v[arm[v]<.01]; t=t[(arm[t]<.01).all(1)]
        elif bi is not None:
            try: b=scoped_bones()
            except ValueError: b=None
            if b is not None:
                widths=[(lg.band_stats(P,v,z-1,z+1) or (np.nan,))[0] for z in np.arange(.35*H,.47*H,1.)]
                if not np.isfinite(widths).any(): raise ValueError('No thigh reference')
                half=np.nanmax(widths); nb=int(b.max())+1; wsum=np.zeros(nb); wout=np.zeros(nb); cz=np.zeros(nb)
                outside=(np.abs(P[v,0])>1.05*half).astype(float)
                for k in range(b.shape[1]):
                    ids=b[v,k]; weights=bw[v,k]; np.add.at(wsum,ids,weights); np.add.at(wout,ids,weights*outside); np.add.at(cz,ids,weights*P[v,2])
                ok=wsum>1.; wout[ok]/=wsum[ok]; cz[ok]/=wsum[ok]; arm_bone=ok&(wout>.5)&(cz>.45*H)&(cz<.88*H)
                arm=np.sum(np.where(arm_bone[b],bw,0.),axis=1); v=v[arm[v]<.01]; t=t[(arm[t]<.01).all(1)]
        if len(v)<500 or not len(t): raise ValueError('Insufficient reference geometry')
        with contextlib.redirect_stdout(Quiet()): L=lg.measure(P,v,H,t)
        if not all(np.isfinite(x) for x in L.values()) or not L['ankle']<L['knee']<L['crotch']<L['waist']: raise ValueError('Invalid reference landmarks')
        try: b=scoped_bones(); w=bw; u=unified
        except ValueError: b=w=None; u=False
        if b is None: b=np.zeros((N,1),dtype=np.int64); w=np.zeros((N,1)); u=False
        ds=[(n,faces[n],'unclassified') for n in body]
        with contextlib.redirect_stdout(Quiet()): out=surface_evidence.calculate(P,ds,L,b,w,u,ini,meta,independent=True,debug=verbose,context=context)
        return out or {},L
    all_surface={}; raw_surface={}
    for label,ns in [('all',body),('raw',raw)]:
        if not ns: continue
        if label=='raw' and not verbose and all(all_surface.get(n) is not None for n in body):
            print('[Detection] Surface raw skipped: all draws have ALL evidence.',flush=True)
            continue
        if label=='raw' and set(ns)==set(body) and all_surface:
            raw_surface=all_surface; continue
        try:
            out,L=surfaces(ns)
            print('[Detection] Surface',label,'reference:',ns,'landmarks:',L,flush=True)
            if label=='all': all_surface=out
            else: raw_surface=out
        except Exception as ex: print('[Detection] Surface',label,'unavailable:',ex,flush=True)
    for n in body:
        e=evidence[n]; d=details[n]; a=all_surface.get(n); b=raw_surface.get(n); s=a if a is not None else b
        d.update(surface_all=a,surface_raw=b,surface_source='all' if a is not None else 'raw' if b is not None else None)
        if s is not None:
            label,an,ac=s
            e['surface']=1. if label=='skin candidate' else -1. if label=='non-anatomical candidate' else .25 if an>0 else 0.
        pending[n].discard('surface')
    # Detector-major scheduling: only unresolved parts enter the next stage.
    active=[n for n in body if not exit_if_safe(n)]
    print('[Detection] Surface stage: pending=%d/%d'%(len(active),len(body)),flush=True)
    for label,detector in (('Welded',welded),('Individual Stickman',individual),('Indexed Topology',indexed),('Shape',shape)):
        stage_start=time.perf_counter(); entered=len(active); remaining=[]
        for n in active:
            detector(n)
            if not exit_if_safe(n): remaining.append(n)
        active=remaining
        print('[Detection] %s stage: entered=%d | early exits=%d | %.3fs'%(label,entered,entered-len(active),time.perf_counter()-stage_start),flush=True)
    final={}
    for n in names:
        if n in evidence:
            e=evidence[n]; d=details[n]; f=classify_part(comp[n],e); f.update(d); f['normalized_evidence']=e
            f['detection_mode']=mode; f['early_exit']=n in resolved; f['skipped_detectors']=sorted(pending[n])
            if n in resolved:
                f['role'],f['strength']=resolved[n]
                f['score_bounds']=list(score_interval(e,pending[n])); f['partial_score']=f['score']; f['score']=None
        else: f=classify_part(comp[n],{})
        final[n]=f
        print('%s | weighted=%s | score=%s | coverage=%s | contributions=%s' % (n,f['role'],f['score'],f['coverage'],f['contributions']))
        if n in resolved: print('  Early Exit | range=%s | accumulated=%s | skipped=%s'%(f['score_bounds'],f['partial_score'],f['skipped_detectors']))
        if n in evidence:
            print('  raw=%s veto=%s | indexed=%s/%s welded=%s/%s | shape=%s | stickman_complete=%s | surface_all=%s surface_raw=%s source=%s' % (f.get('raw_skin'),f.get('veto_auto_skin'),f.get('islands'),f.get('dominant_fraction'),f.get('welded_islands'),f.get('welded_dominant_fraction'),f.get('shape',{}).get('label'),f.get('stickman_complete'),f.get('surface_all'),f.get('surface_raw'),f.get('surface_source')))
    if use_precheck:
        print('[Patch 068] Individual Stickman Precheck | geometry=%d | centroid=%d | full=%d | fallback=%d | %.3fs'%(precheck_stats['geometry'],precheck_stats['centroid'],precheck_stats['full'],precheck_stats['fallback'],precheck_stats['seconds']),flush=True)
    print('[Detection] Early exits: %d/%d | Calls: %s | Namespace: %s'%(len(resolved),len(body),calls,'global' if unified else 'local/unknown'))
    print('===== END WEIGHTED DETECTION | %.3fs =====\n'%(time.perf_counter()-start),flush=True)
    return final

"""Experimental, read-only default-state reconstruction and ARF diagnostics.
Returns recovery candidates; the caller owns effective roles and anatomy.
"""
import re
import time
import contextlib
import io
import numpy as np

from wwmi_ini import FULL_BODY, VAR, ASSIGN, UNKNOWN, OPS, expression, tri, both, sections, standalone_guards

from wwmi_ini import reconstruct

def coverage(P,ids,lo,hi):
    """Conservative provisional Z-band coverage trigger, not a material classifier."""
    out={}; h=hi-lo
    for name,a,b in [('feet',0,.14),('calves',.14,.32),('thighs',.32,.49),('pelvis',.49,.60),('waist',.60,.72)]:
        pts=P[ids]; q=pts[(pts[:,2]>=lo+a*h)&(pts[:,2]<lo+b*h)] if h>0 else pts[:0]
        out[name]=bool(len(q)>=20 and (name not in ('feet','calves','thighs') or ((q[:,0]<0).sum()>=10 and (q[:,0]>0).sum()>=10)))
    return out


def upper_material_gate(record):
    """047B2: allow an indexed fragmentation veto only with corroboration.
    Never relax a veto caused by a failed deferred detector. No weighted vote is
    changed. This gate alone never authorizes recovery.
    """
    veto=bool(record.get('veto_auto_skin',False))
    if 'error' in record.get('arf_deferred_detectors',[]): return False, 'detector error'
    surface=record.get('surface_all') or record.get('surface_raw')
    welded=record.get('welded_dominant_fraction')
    if surface is not None and (surface[0]=='non-anatomical candidate' or surface[2]>=2):
        return False, 'conflicting surface material evidence'
    if not veto: return True, 'no veto'
    if surface is None or welded is None or not np.isfinite(welded) or welded<.70:
        return False, 'fragmentation with insufficient corroboration'
    return True, 'fragmentation veto overridden provisionally by welded/surface evidence'


def restored_branches(before,after):
    return [k for k,v in before.items() if not v and after.get(k,False)]


def diagnose(P,faces,comp,ini,meta,evidence,bones_path,load_bones,reference,blocked=(), anatomy=(), effective_skin=None,context=None):
    """One conditional invocation; returns conservative anatomical recovery candidates."""
    from scipy.spatial import cKDTree
    from detection002 import skeleton
    from analysis_context import AnalysisContext
    context=context or AnalysisContext(P,faces)
    start=time.perf_counter(); V={n:context.vertex_ids(n) for n in faces}
    def union(names):return context.union(names)
    body=union([n for n in V if comp[n]>=3]); face=union([n for n in V if comp[n]==2]); skin_names=[n for n in V if comp[n]>=3 and evidence[n]['role']=='skin'] if effective_skin is None else list(effective_skin); skin=union(skin_names)
    if not len(body):print('[ARF] Skipped: no body candidates.');return
    baseline=union([n for n in reference['active'] if comp[n]>=3]); baseline=baseline if len(baseline) else body
    lo=float(P[baseline,2].min()); hi=float(P[face,2].max()) if len(face) else float(P[baseline,2].max())
    cov=coverage(P,skin,lo,hi)
    import os
    import skeleton as engine_skeleton
    bi=bw=None
    try:
        bi,bw=context.bones(bones_path,len(P),load_bones); vg=os.path.join(bones_path,'BlendRemapVertexVG.buf')
        if not (os.path.isfile(vg) and os.path.getsize(vg)==len(P)*bi.shape[1]*2): bi=bw=None
    except Exception: bi=bw=None
    unified=bi is not None
    def bone_map(names):
        if not unified or not names: return None,None
        try:
            mask=np.zeros(len(P),bool); mask[union(names)]=True
            with contextlib.redirect_stdout(io.StringIO()):
                r,info=engine_skeleton.label_bones(P,bi,bw,hi,vertex_mask=mask,triangles=np.concatenate([faces[n] for n in names]))
            return engine_skeleton.region_weights(bi,bw,r),info
        except Exception as e:
            print('[ARF] Skeleton coverage unavailable:',repr(e)); return None,None
    base_anatomy=list(anatomy) if anatomy else list(dict.fromkeys(skin_names+[n for n in V if comp[n]==2]))
    def upper_coverage(weights,info,ids):
        if info is None: return {}
        seeds=info['seeds']; C=info['centroid']; paths=info.get('paths',{})
        out={}
        for side in ('r','l'):
            hand=seeds.get('hand_'+side)
            good=hand is not None and bool(paths.get('hand_'+side)) and abs(C[hand,0])>.08*hi and weights['arm_'+side][ids].sum()>100
            out['arm_'+side]=bool(good); out['hand_'+side]=bool(good)
        out['head']=bool(seeds.get('head') is not None and paths.get('head') and C[seeds['head'],2]>.75*hi)
        return out
    base_rw,base_info=bone_map(base_anatomy)
    upper=upper_coverage(base_rw,base_info,union(base_anatomy))
    cov.update(upper)
    print('[ARF] Automatic Skin / Anatomy coverage:',cov)
    if all(cov.values()):print('[ARF] Skipped: lower-body coverage present; required skeleton branches available.');return
    print('\n===== ARF CONDITIONAL RECOVERY =====')
    active=reference['active']; print('[ARF] Default active parts:',len(active)); print('[ARF] Active:',active); print('[ARF] Uncertain:',reference['uncertain']);print('[ARF] INI notes:',reference['notes'])
    names=[n for n in active if comp[n]>=2]; ids=union(names)
    if not len(ids):print('[ARF] No resolved reference; no suggestions.');return
    zlo=float(P[ids,2].min()); zhi=float(P[face,2].max()) if len(face) else float(P[ids,2].max()); h=zhi-zlo
    if h<=0:print('[ARF] Invalid reference extent.');return
    preferred=[n for n in names if comp[n]==2 or (evidence[n].get('contributions',{}).get('naming') or 0)>0 or evidence[n]['role']=='skin']
    refids=union(preferred); pc=coverage(P,refids,zlo,zhi)
    refnames=preferred
    preferred_complete=all(pc.values())
    if not preferred_complete:
        refids=ids; refnames=names
        print('[ARF] Reference includes clothing/unknown surfaces; material cannot be inferred from overlap alone.')
    print('[ARF] Reference coverage:',coverage(P,refids,zlo,zhi))
    z=(P[refids,2]-zlo)/h; labels=np.select([z<.14,z<.32,z<.49,z<.60,z<.72,z<.88],['feet','calves','thighs','pelvis','waist','torso'],default='head_neck')
    try:
        if not unified:raise ValueError('Local/unknown bone namespace; spatial fallback only')
        mask=np.zeros(len(P),bool);mask[refids]=True; fm=np.zeros(len(P),bool);fm[np.intersect1d(face,refids)]=True
        with contextlib.redirect_stdout(io.StringIO()):
            r,s=skeleton.label_bones(P,bi,bw,zhi,vertex_mask=mask,triangles=np.concatenate([faces[n] for n in refnames]),face_mask=fm)
        rw=skeleton.region_weights(bi,bw,r); arm=rw['arm_l'][refids]+rw['arm_r'][refids]; head=rw['head'][refids]
        labels[arm>.55]='arms';labels[head>.65]='head_neck'
        print('[ARF] Bone seeds:',s['seeds'])
    except Exception as e:print('[ARF] Bone segmentation unavailable:',e)
    tree=cKDTree(P[refids]); print('[ARF] Region map is provisional; nearest-vertex distances are not proof of skin.')
    recovered=[]
    eligible=[n for n in V if comp[n]>=3 and n not in blocked and n not in reference['uncertain']
              and evidence[n]['role'] in ('ambiguous','unresolved')
              and (evidence[n].get('contributions',{}).get('naming') or 0)>0 and len(V[n])>=20]
    missing_upper=bool(upper and not all(upper.values()))
    missing_lower=not all(cov[k] for k in ('feet','calves','thighs','pelvis','waist'))
    upper_candidates=[]
    for n in V:
        if comp[n]<3:continue
        q=V[n]; d,j=tree.query(P[q]); near=labels[j]; u,c=np.unique(near,return_counts=True); fractions={k:round(100*int(v)/len(q),1) for k,v in zip(u,c)}
        selfmatch=bool(np.intersect1d(q,refids).size); naming=evidence[n].get('contributions',{}).get('naming')
        close=float(np.mean(d<=.015*h)); lower=sum(fractions.get(k,0) for k in ('feet','calves','thighs','pelvis','waist'))
        candidate=('review lower-body anatomical candidate' if lower>=60 and close>=.75 and (naming or 0)>0 else 'review material' if close>=.75 else 'weak spatial match')
        # Preserve the original lower-body veto, including deferred resolution.
        if (missing_lower and n in eligible and preferred_complete and lower>=60 and close>=.75
                and not evidence[n].get('veto_auto_skin',False)):
            recovered.append(n)
        # A complete torso can contain substantial trunk/neck area and less than
        # 60% arm weight. Test it independently rather than requiring that fraction.
        if missing_upper and n in eligible:
            upper_extent=float(np.mean(P[q,2]>zlo+.55*h))
            if upper_extent>=.50:
                allowed,reason=upper_material_gate(evidence[n])
                print('[ARF] Upper screening: %s | upper extent=%.1f%% | %s'%(n,100*upper_extent,reason))
                if allowed:
                    upper_candidates.append(n); candidate='independent upper skeleton trial'
        if selfmatch: candidate+='; reference member, not independent validation'
        print('[ARF] %s | %s | regions=%s | distance median=%.5f H p90=%.5f H | near=%.1f%% | naming=%s | self-reference=%s | original=%s | suggestion=%s'%(n,'active' if n in active else 'inactive/unknown',fractions,np.median(d)/h,np.percentile(d,90)/h,100*close,naming,selfmatch,evidence[n]['role'],candidate))
    # Each variant is evaluated against the same original anatomy. An already
    # accepted variant must not hide a missing branch for the next variant.
    lower_recovered=list(recovered)
    trial_base=list(dict.fromkeys(base_anatomy+lower_recovered))
    accepted_upper=[]
    expected_upper_gains=set()
    for n in upper_candidates:
        proposed=list(dict.fromkeys(trial_base+[n])); q=V[n]; t0=time.perf_counter()
        r2,i2=bone_map(proposed); u2=upper_coverage(r2,i2,union(proposed))
        gains=restored_branches(upper,u2)
        # Require candidate's own bone-weight support for newly restored arms.
        # The head path can be restored by a torso bridge without head vertices.
        if r2 is not None and gains:
            arm_support={side:float(r2['arm_'+side][q].sum()) for side in ('r','l')}
            restored_arms=[side for side in ('r','l') if 'arm_'+side in gains and arm_support[side]>100]
            # For a head-only bridge retain the existing central, high neck rule.
            neck_bridge=('head' in gains and float(np.abs(P[q,0]).max())<.14*h and float(P[q,2].min())>zlo+.75*h)
            preserves=all(not v or u2.get(k,False) for k,v in upper.items())
            accepted=bool(preserves and (restored_arms or neck_bridge))
        else:
            arm_support={}; accepted=False
        print('[ARF] Independent trial: %s | restored=%s | own arm weight=%s | accepted=%s | %.3fs'%(n,gains,arm_support,accepted,time.perf_counter()-t0))
        if accepted:
            accepted_upper.append(n)
            expected_upper_gains.update(gains)
    recovered=list(dict.fromkeys(recovered+accepted_upper))
    def candidate_coverage(names):
        out=coverage(P,union(skin_names+names),lo,hi)
        if upper:
            anat=list(dict.fromkeys(base_anatomy+names)); r2,i2=bone_map(anat)
            out.update(upper_coverage(r2,i2,union(anat)) or {k:False for k in upper})
        return out
    improved=candidate_coverage(recovered)
    if (not restored_branches(cov,improved)
            or any(v and not improved.get(k,False) for k,v in cov.items())
            or any(not improved.get(k,False) for k in expected_upper_gains)):
        # A union of alternative meshes can change the skeleton. Fail closed for
        # the combined recovery; do not publish a regression in prior coverage.
        print('[ARF] Combined recovery failed coverage validation.')
        recovered=[]; improved=dict(cov)
    print('[ARF] Recovery candidates:',recovered)
    print('[ARF] Candidate coverage:',improved)
    print('===== END ARF | %.3fs =====\n'%(time.perf_counter()-start))
    return recovered

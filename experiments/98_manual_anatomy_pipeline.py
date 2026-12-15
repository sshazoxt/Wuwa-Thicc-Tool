"""Read-only end-to-end audit of existing WWMI loading and manual Anatomy."""
EXPERIMENT_INFO = {'description':'98 - Manual Anatomy Pipeline', 'objective':'Trace INI resource resolution, saved manual roles, anatomical masks and real Legacy/ADS dry output.', 'parameter_source':'saved','batch':True,'writes':False}
import os, sys, json, copy, hashlib, inspect, tempfile, traceback, time, contextlib
from pathlib import Path
import numpy as np
import thicc_edit as te
import cache_storage as storage
import detection_cache as dc
from experiment_worker import prepare_snapshot, saved_settings
from analysis_context import AnalysisOptions, analysis_options
from unittest.mock import patch

TITLE='EXPERIMENT 98 — MANUAL ANATOMY PIPELINE'
def say(*a): print('[98]',*a,flush=True)
def serial(x):
    if isinstance(x,np.ndarray): return x.tolist()
    if isinstance(x,np.generic): return x.item()
    if isinstance(x,set): return sorted(x)
    return str(x)
def digest(a):
    a=np.ascontiguousarray(a); return hashlib.sha256(a.tobytes()).hexdigest()
def fingerprint(root):
    return {str(p.relative_to(root)):storage.sha256(p) for p in root.rglob('*') if p.is_file() and (p.suffix.lower() in ('.ini','.buf','.orig'))}
def ids_summary(ids):
    a=np.unique(np.asarray(ids,dtype=np.int64)); return {'count':len(a),'sha256':digest(a),'min':int(a.min()) if len(a) else None,'max':int(a.max()) if len(a) else None}
def names(x): return list(x) if x is not None else []
def inventory(mod):
    ini=te.find_ini(str(mod)); comp={}; meta={}; draws=te.parse_draws(ini,comp,meta)
    out={'ini':str(ini),'draw_count':len(draws),'draws':{},'resources':{},'warnings':[]}
    mesh=mod/'Meshes'; pos=mesh/'Position.buf'; pos=Path(str(pos)+'.orig') if Path(str(pos)+'.orig').exists() else pos
    P=np.fromfile(pos,np.float32).reshape(-1,3); idx=np.fromfile(mesh/'Index.buf',np.uint32)
    if not np.isfinite(P).all(): raise ValueError('Nonfinite source positions')
    for n,(s,c) in draws.items():
        base=int(meta[n]['draw'].split(',')[2]) if len(meta[n]['draw'].split(','))>2 else 0
        if s<0 or c<0 or s+c>len(idx) or c%3: raise ValueError('Invalid range '+n)
        v=idx[s:s+c].astype(np.int64)+base
        if len(v) and (v.min()<0 or v.max()>=len(P)): raise ValueError('Invalid vertex '+n)
        out['draws'][n]={'component':comp[n],'meta':meta[n],'start':s,'count':c,'base':base,'vertices':ids_summary(v)}
    out['positions']=len(P);out['indices']=len(idx)
    try:
        from wwmi_structure import analyze
        st=analyze(ini);out['structure']=st
        for name,record in st['resources'].items():
            filename=record.get('filename')
            if not filename: continue
            path=(Path(ini).parent/filename.strip('"').replace('\\','/')).resolve()
            out['resources'][name]={'filename':filename,'exists':path.is_file(),'bytes':path.stat().st_size if path.is_file() else None}
        byline={int(m['line']):n for n,m in meta.items()}
        out['structural_matches']=[{'source':d['source_file'],'line':d['source_line'],'wardrobe':byline.get(d['source_line']) if Path(d['source_file']).resolve()==Path(ini).resolve() else None,'bindings':d['bindings']} for d in st['draws']]
    except Exception as e: out['warnings'].append('Structural report unavailable: '+repr(e))
    out['production_buffers']={n:str(mesh/n) for n in ('Position.buf','Index.buf','Blend.buf','Vector.buf','BlendRemapVertexVG.buf') if (mesh/n).is_file()}
    bi,bw=te.load_bones(str(mesh),len(P)); out['bones']={'shape':bi.shape,'finite_weights':bool(np.isfinite(bw).all()),'global_remap_size_valid':(mesh/'BlendRemapVertexVG.buf').is_file() and (mesh/'BlendRemapVertexVG.buf').stat().st_size==bi.size*2}
    say('INI',ini,'| validated draws',len(draws),'| positions',len(P),'| bones',out['bones'])
    return out,P

def traced_run(events, *args, **kwargs):
    from detection_pipeline import build_anatomy
    code=build_anatomy.__code__; lines,start=inspect.getsourcelines(build_anatomy); prior=sys.gettrace()
    anchors={'parent_anatomy = set(anatomy_names)':'parent','morphology_refs = subparts':'leaf','anatomy_mask = np.zeros':'mask','region_weights(bi, bw, region)':'bones','skin_core = skin_v':'skin','if len(skin_core) <':'core'}
    seen=set()
    def trace(frame,event,arg):
        if frame.f_code is not code: return None
        if event!='line': return trace
        line=lines[frame.f_lineno-start].strip(); stage=next((v for k,v in anchors.items() if k in line),None)
        if not stage or stage in seen:return trace
        seen.add(stage); d=frame.f_locals; rec={}
        for k in ('saved_anatomy','anatomy_names','unknown','explicit_skin','SKIN','GARMENTS','freeze','split_parents'):
            if k in d:rec[k]=names(d[k])
        for k in ('anatomy_v','skin_v','skin_core'):
            if k in d:rec[k]=ids_summary(d[k])
        if 'sinfo' in d:rec['seeds']=d['sinfo'].get('seeds',{})
        if 'parent_roles' in d:rec['parent_roles']=d['parent_roles']
        if 'child_parent' in d:rec['child_parent']=d['child_parent']
        events[stage]=rec;say('TRACE',stage,'| anatomy',len(rec.get('anatomy_names',[])),'| vertices',rec.get('anatomy_v',{}).get('count'))
        return trace
    try:sys.settrace(trace);return te.run(*args,**kwargs)
    finally:sys.settrace(prior)

def preview(mod,engine,P,result,events):
    observed={}
    def observe(stage,d):
        if stage!='calibrated':return
        observed['landmarks']=dict(d.get('L',{})); observed['roles']={}
        for label,key in [('skin','SKIN'),('clothing','GARMENTS'),('frozen','freeze')]:
            selected=names(d.get(key,[])); ctx=d.get('context'); observed['roles'][label]={'names':selected,'ids':ctx.union(selected) if ctx is not None and selected else np.array([],dtype=int)}
    cfg={'preset':'pear','amounts':{'hips':1.2,'butt':1.1,'thighs':1.15,'calves':1.05},'bounce':'normal','inner_fill':False,'belly_morphology':{'amount':0.0,'advanced':False},'morphology_engine':engine}
    t=time.perf_counter(); r=traced_run(events,str(mod),'dry',config_override=cfg,observer=observe)
    Q=np.asarray(r['preview_positions']); V=np.asarray(r['generated_vectors']); valid=Q.shape==P.shape and np.isfinite(Q).all() and V.size>0 and np.isfinite(V).all()
    if not valid:raise ValueError('Invalid dry output')
    delta=np.linalg.norm(Q-P,axis=1); report={'seconds':time.perf_counter()-t,'positions_shape':Q.shape,'vectors_shape':V.shape,'positions_hash':digest(Q),'vectors_hash':digest(V),'landmarks':observed.get('landmarks'),'roles':{},'max_displacement':float(delta.max())}
    roles=observed.get('roles',{}); allids={k:np.asarray(v['ids'],dtype=int) for k,v in roles.items()}
    for k,v in roles.items():
        ids=allids[k]; other=[a for j,a in allids.items() if j!=k]; exclusive=np.setdiff1d(ids,np.concatenate(other)) if other else ids
        report['roles'][k]={'names':v['names'],'vertices':len(ids),'exclusive_vertices':len(exclusive),'changed':int((delta[ids]>1e-5).sum()),'exclusive_changed':int((delta[exclusive]>1e-5).sum()),'max_displacement':float(delta[ids].max()) if len(ids) else 0.0}
    report['valid']=bool(valid and report['roles'].get('skin',{}).get('changed',0)>0 and report['roles'].get('frozen',{}).get('exclusive_changed',0)==0);say(engine,report['valid'],'| max displacement',report['max_displacement']);return report

def main():
    start=time.perf_counter()
    snapshot=Path(os.environ['THICC_MOD_DIR']).resolve()
    source=Path(os.environ['THICC_EXPERIMENT_SOURCE_MOD']).resolve()
    # Current-mod console runs do not necessarily have a Director output folder.
    output=os.environ.get('THICC_EXPERIMENT_OUTPUT')
    if output:
        out=Path(output).resolve()
    else:
        out=Path(tempfile.mkdtemp(prefix='thicc-exp98-results-')).resolve()
        say('Director output not provided; persistent fallback:',out)
    out.mkdir(parents=True,exist_ok=True)
    say('Results directory:',out)
    report={'experiment':98,'status':'ERROR','cases':{}}; path=out/'98_pipeline.json'
    def save():path.write_text(json.dumps(report,indent=2,ensure_ascii=False,default=serial),encoding='utf8')
    try:
        if not storage.is_private(snapshot) or snapshot==source:raise RuntimeError('Director private snapshot required')
        original=fingerprint(source); original_cfg=copy.deepcopy(saved_settings(source)); snap_before=fingerprint(snapshot)
        with tempfile.TemporaryDirectory(prefix='thicc-098-') as tmp:
            root=Path(tmp); model=root/'model';prepare_snapshot(snapshot,model)
            cfg=copy.deepcopy(storage.read_section(model,'thicc.json',{}) or {})
            report['saved']={k:cfg.get(k) for k in ('skin','move','freeze','anatomy','virtual_subparts')}
            report['manual_selection_present']=bool(cfg.get('skin') and cfg.get('anatomy'))
            report['inventory'],P=inventory(model)
            # Use a disposable production-like owner, never the actual production cache.
            (model/storage.PRIVATE_MARKER).unlink()
            with patch.object(storage,'CACHE_ROOT',root/'cache'),analysis_options(AnalysisOptions(analysis_profile='production',detection_mode='fast',debug=False)):
                for label,settings in [('saved_exact',cfg),('manual_skin_union',dict(copy.deepcopy(cfg),anatomy=list(dict.fromkeys(names(cfg.get('anatomy'))+names(cfg.get('skin'))+[n for n,d in report['inventory']['draws'].items() if d['component']==2]))))]:
                    case={'trace':{},'previews':{}};report['cases'][label]=case
                    try:
                        storage.write_section(model,'thicc.json',copy.deepcopy(settings)); case['input_anatomy']=settings.get('anatomy',[])
                        r=dc.diagnose(model,lambda *a,**kw:traced_run(case['trace'],*a,**kw),te.find_ini,force=True,automatic_proposal=False,options=AnalysisOptions(analysis_profile='production',detection_mode='fast',debug=False))
                        case['diagnosis']={k:r.get(k) for k in ('ready','stickman','skeleton_status','warnings','landmarks','cfg','parts','split_parents')};say(label,case['diagnosis']['ready'],case['diagnosis']['skeleton_status']);save()
                        if r.get('ready'):
                            import morphology_context as mc
                            effective=storage.read_section(model,'thicc.json',{}) or {}
                            key=mc.normalized_key(model,te.find_ini(str(model)),effective,AnalysisOptions(analysis_profile='production',detection_mode='fast',debug=False))
                            context=mc.load(model,key,len(P))
                            case['published_context']=None if context is None else {k:ids_summary(context[k]) for k in ('skin_v','skin_core') if k in context}
                            for engine in ('Legacy','Direct Section'):
                                events={};case['previews'][engine]={'trace':events}
                                try:case['previews'][engine].update(preview(model,engine,P,r,events))
                                except Exception as e:case['previews'][engine]['error']=repr(e);traceback.print_exc()
                    except Exception as e:case['error']=repr(e);traceback.print_exc()
                    save()
            after=fingerprint(model);report['disposable_existing_bytes_unchanged']=all(after.get(k)==v for k,v in snap_before.items())
        report['source_unchanged']=fingerprint(source)==original and saved_settings(source)==original_cfg;report['snapshot_unchanged']=fingerprint(snapshot)==snap_before
        ok=lambda c:bool(c.get('diagnosis',{}).get('ready') and all(c.get('previews',{}).get(e,{}).get('valid') for e in ('Legacy','Direct Section')))
        report['status']='PASS' if ok(report['cases']['saved_exact']) and report['manual_selection_present'] and report['source_unchanged'] and report['snapshot_unchanged'] and report['disposable_existing_bytes_unchanged'] else 'REVIEW'
    except (Exception,SystemExit) as e:report['error']=repr(e);traceback.print_exc()
    finally:
        report['elapsed']=time.perf_counter()-start;save();say('Results:',path);print('===== '+TITLE+' COMPLETED | '+report['status']+' =====',flush=True)
    if report['status']=='ERROR':raise SystemExit(1)
if __name__=='__main__':main()

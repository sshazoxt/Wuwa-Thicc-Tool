"""Reuse experiment 97's successful input adapter; export existing anatomy only."""
EXPERIMENT_INFO = {'description':'99A - Manual Body Context (no deformation)', 'objective':'Resolve traditional or multibuffer geometry, preserve saved manual Anatomy and validate the numerical production context without running morphology.', 'parameter_source':'saved','batch':True,'writes':False}
import os, sys, time, json, runpy, tempfile, traceback, hashlib, copy
from pathlib import Path
import numpy as np

TITLE='EXPERIMENT 99A — MANUAL BODY CONTEXT'
class StopAfterAnatomy(BaseException): pass
class ForbiddenDeformation(BaseException): pass
class StopFailedAnatomy(BaseException): pass

def say(*a): print('[99A]',*a,flush=True)
def plain(x):
    if isinstance(x,np.ndarray): return x.tolist()
    if isinstance(x,np.generic): return x.item()
    if isinstance(x,(set,tuple)): return list(x)
    return str(x)
def write_json(p,x): p.write_text(json.dumps(x,ensure_ascii=False,indent=2,default=plain),encoding='utf8')
def fingerprint(root):
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file() and (p.suffix.lower() in ('.ini','.buf','.orig'))}

def geometry_signature(p, t):
    # Canonicalize triangle order and corner order, retaining multiplicity.
    a=np.asarray(p, dtype='<f4')[np.asarray(t,dtype=np.int64)].copy()
    a[a==0]=0  # negative zero is geometrically identical
    order=np.lexsort((a[:,:,2],a[:,:,1],a[:,:,0]),axis=1)
    a=np.take_along_axis(a,order[:,:,None],axis=1).reshape(-1,9)
    order=np.lexsort(tuple(a[:,i] for i in reversed(range(9))))
    return hashlib.sha256(a[order].tobytes()).hexdigest()

def compare_geometry(inv,r,entries,d):
    from collections import Counter
    expected={}
    # Use each position buffer's verified .orig when present; otherwise use
    # its first-seen current bytes, matching the previous adapter convention.
    for name,p,t,ids in inv.mesh_arrays(r,entries,entries,original=False):
        src=Path(entries[name]['position']+'.orig')
        if src.is_file():
            raw=np.fromfile(src,dtype='<f4').reshape(-1,3)
            if ids.max()>=len(raw): raise ValueError('Original position range invalid: '+name)
            p=raw[ids]
        expected[name]=geometry_signature(p,t)
    actual={n:geometry_signature(d['P0'],t) for n,t in d['physical_faces'].items()}
    e,a=Counter(expected.values()),Counter(actual.values())
    missing=e-a; extra=a-e
    return dict(equal=e==a,expected_count=len(expected),actual_count=len(actual),
                missing=[n for n,h in expected.items() if h in missing],
                extra=[n for n,h in actual.items() if h in extra],
                expected_signatures=expected,actual_signatures=actual,
                note='Exact float32 triangle coordinates, independent of labels/order; not proof of buffer provenance.')

def main():
    import thicc_edit as te
    import morphology_context as mc
    import cache_storage as storage
    from analysis_context import AnalysisOptions, analysis_options
    here=Path(__file__).resolve().parent
    sys.path.append(str(here/'exp99_adapter'))
    # Explicitly use the recovered 075 resolver for the structural comparison.
    import importlib.util
    spec=importlib.util.spec_from_file_location('_exp99_resolver',here/'exp99_adapter'/'ini_resolver075.py')
    resolver=importlib.util.module_from_spec(spec);spec.loader.exec_module(resolver)
    spec=importlib.util.spec_from_file_location('_exp99_inventory',here/'exp99_adapter'/'multibuffer075.py')
    inv=importlib.util.module_from_spec(spec);spec.loader.exec_module(inv)
    snapshot=Path(os.environ['THICC_MOD_DIR']).resolve()
    source=Path(os.environ['THICC_EXPERIMENT_SOURCE_MOD']).resolve()
    out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or tempfile.mkdtemp(prefix='thicc-exp99-results-')).resolve();out.mkdir(parents=True,exist_ok=True)
    report={'experiment':99,'revision':'A','status':'ERROR','deformation_calls':0,'diagnoses':[]}; start=time.perf_counter()
    say('Results:',out)
    before=None; captured=False; prior=sys.getprofile(); prior_trace=sys.gettrace()
    oldenv={k:os.environ.get(k) for k in ('THICC_EXPERIMENT_OUTPUT','THICC_EXPERIMENT_STEM')}
    def capture(d,r):
        nonlocal captured
        meta,arrays=mc._pack(d)
        mc._unpack(meta,arrays,int(d['N']))
        P=np.asarray(d['P0']); bi=np.asarray(d['bi']); bw=np.asarray(d['bw'])
        if P.shape!=(d['N'],3) or bi.shape!=bw.shape or bi.shape[0]!=len(P) or not np.isfinite(P).all() or not np.isfinite(bw).all(): raise ValueError('Invalid geometry/bone layout')
        # Production numerical contract, plus a separate geometry bundle.
        np.savez_compressed(out/'99_context.npz',**arrays)
        with np.load(out/'99_context.npz',allow_pickle=False) as z: mc._unpack(meta,z,int(d['N']))
        write_json(out/'99_context.json',meta)
        physical=list(d['physical_faces']); geometry={'positions':P,'bone_ids':bi,'bone_weights':bw}
        geometry.update({f'physical_{i}':np.asarray(d['physical_faces'][n]) for i,n in enumerate(physical)})
        geometry['anatomy_vertices']=np.asarray(d['anatomy_v'])
        np.savez_compressed(out/'99_geometry.npz',**geometry)
        write_json(out/'99_geometry.json',{'physical_names':physical,'draw_meta':d['draw_meta'],'seeds':d.get('sinfo',{}).get('seeds',{}),'settings':d.get('context_input_cfg',{}),'effective_settings':d['cfg']})
        report['context']={'validated_by_production_unpack':True,'profile':meta['profile'],'vertices':int(d['N']),'physical_draws':len(physical),'anatomy_vertices':len(d['anatomy_v']),'skin_core':len(d['skin_core']),'skin':meta['skin'],'garments':meta['garments'],'frozen':meta['frozen'],'landmarks':meta['landmarks'],'central_axis_available':meta['central_axis_available'],'manual_anatomy':d.get('context_input_cfg',{}).get('anatomy',[]),'manual_skin':d.get('context_input_cfg',{}).get('skin',[])}
        captured=True; say('Numerical context validated | vertices',len(P),'| physical draws',len(physical),'| anatomy',len(d['anatomy_v']))
    def profile(frame,event,arg):
        # Also catches in-memory clones of the production run (same function name
        # and anatomical local variables). Reject every non-diagnose invocation.
        d=frame.f_locals
        if frame.f_code.co_name!='run' or 'mode' not in d or 'mod' not in d: return
        if frame.f_code is not te.run.__code__ and not ('automatic_proposal' in d and 'prepared_geometry' in d): return
        if event=='call' and d['mode']!='diagnose':
            report['deformation_calls']+=1
            raise ForbiddenDeformation('Blocked engine mode '+str(d['mode']))
        if event!='return': return
        if not isinstance(arg,dict) or 'ready' not in arg:
            raise StopFailedAnatomy('First engine diagnosis did not return a result')
        record={k:arg.get(k) for k in ('ready','stickman','skeleton_status','warnings','landmarks','height')}
        record['draws']=len(d.get('physical_faces',{})); report['diagnoses'].append(record)
        try:
            if not arg.get('ready') or not arg.get('stickman'):
                report['error']='First saved diagnosis is not ready or Stickman is incomplete'
                raise StopFailedAnatomy(report['error'])
            cfg=d.get('context_input_cfg',{})
            if not cfg.get('skin') or not cfg.get('anatomy'): raise ValueError('Ready result did not use explicit saved Skin and Anatomy')
            if d.get('automatic_proposal'): raise ValueError('Automatic proposal is not a manual anatomy test')
            if report['structure']=='complex':
                try:
                    comparison=compare_geometry(inv,r,entries,d)
                except Exception as exc:
                    comparison={'equal':False,'error':repr(exc)}
                report['geometry_comparison']=comparison
                write_json(out/'99_geometry_comparison.json',comparison)
                say('Geometry comparison:',comparison['equal'],'| expected',comparison.get('expected_count'),'| actual',comparison.get('actual_count'))
            capture(d,arg)
        except Exception as exc:
            report['error']=repr(exc); traceback.print_exc()
            raise StopFailedAnatomy(str(exc)) from exc
        # BaseException escapes the old experiment's except Exception.
        raise StopAfterAnatomy()
    def guard(frame,event,arg):
        if event=='call' and frame.f_code.co_name=='run':
            d=frame.f_locals
            if 'mod' in d and 'mode' in d and (frame.f_code is te.run.__code__ or ('automatic_proposal' in d and 'prepared_geometry' in d)) and d['mode']!='diagnose':
                report['deformation_calls']+=1
                raise ForbiddenDeformation('Blocked engine mode '+str(d['mode']))
        return None
    try:
        if not storage.is_private(snapshot) or snapshot==source: raise ValueError('Director private snapshot required')
        before=fingerprint(source)
        ini=te.find_ini(str(snapshot)); r=resolver.analyze(Path(ini),validate=True)
        entries=inv.inventory(r); complex_ini=r['structure_type'] in ('multi_buffer','indirect_single_buffer') or bool(r['indirect_draws'])
        report.update(structure='complex' if complex_ini else 'traditional',resolved_names=list(entries),resolved_draws=len(entries),buffer_pairs=r['buffer_pairs'],resolver_warnings=r['warnings'])
        write_json(out/'99_resolver.json',r); say('075 resolver:',r['structure_type'],'| resolved draws',len(entries),'| buffer pairs',len(r['buffer_pairs']))
        os.environ['THICC_EXPERIMENT_OUTPUT']=str(out);os.environ['THICC_EXPERIMENT_STEM']='99_reused97'
        if complex_ini:
            old=here/'97_saved_wardrobe_skeleton.py'
            if not old.is_file(): raise FileNotFoundError('Existing experiment 97_saved_wardrobe_skeleton.py is required; no fallback to the four-draw parser.')
            say('Reusing local experiment 97; stop after first saved Anatomy diagnosis, regardless of outcome.')
            sys.settrace(guard); sys.setprofile(profile)
            try: runpy.run_path(str(old),run_name='__main__')
            except StopAfterAnatomy: pass
            finally: sys.setprofile(prior); sys.settrace(prior_trace)
        else:
            say('Traditional geometry: original production diagnose, no adapter replacement.')
            opts=AnalysisOptions(analysis_profile='research',detection_mode='fast',debug=False)
            with analysis_options(opts):
                sys.settrace(guard); sys.setprofile(profile)
                try: te.run(str(snapshot),'diagnose',automatic_proposal=False)
                except StopAfterAnatomy: pass
                finally: sys.setprofile(prior); sys.settrace(prior_trace)
        report['status']='PASS' if captured and report['deformation_calls']==0 and report.get('geometry_comparison',{}).get('equal',True) else 'REVIEW'
    except StopFailedAnatomy as e:
        report.setdefault('error',str(e));report['status']='REVIEW';say(str(e))
    except ForbiddenDeformation as e:
        report['error']=str(e);report['status']='ERROR';say(str(e))
    except (Exception,SystemExit) as e:
        report['error']=repr(e);traceback.print_exc()
    finally:
        sys.setprofile(prior); sys.settrace(prior_trace)
        for k,v in oldenv.items():
            if v is None: os.environ.pop(k,None)
            else: os.environ[k]=v
        if before is not None:
            report['source_geometry_unchanged']=fingerprint(source)==before
            if not report['source_geometry_unchanged']: report['status']='ERROR'
        report['elapsed']=time.perf_counter()-start;write_json(out/'99_report.json',report)
        say('Results:',out); print('===== '+TITLE+' COMPLETED | '+report['status']+' =====',flush=True)
    if report['status']=='ERROR': raise SystemExit(1)
if __name__=='__main__': main()

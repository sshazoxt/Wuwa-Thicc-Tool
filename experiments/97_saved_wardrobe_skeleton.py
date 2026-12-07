"""Isolated WWMI resource/skeleton experiment. No production modifications."""
EXPERIMENT_INFO = {
    'description': '97 - Saved Wardrobe skeleton reconstruction',
    'objective': 'Resolve authored resources and global bone palettes, reconstruct the original Stickman using saved manual Wardrobe, and verify dry Morphology readiness.',
    'visual': 'Console, JSON, CSV; no game writes',
    'batch': False, 'writes': False, 'parameter_source': 'saved',
    'parameters': 'Saved roles and morphology; compare exact Anatomy with manual Skin union and active-only union in independent private cases.',
}
import copy, csv, hashlib, json, os, re, tempfile, time, traceback
from pathlib import Path
import numpy as np
from _wwmi97_geometry import load
from _wwmi97_draw_resources import analyze
from _wwmi97_reference import _ini


def read_saved(storage, source):
    """Read the current 064B instance without migrating or publishing anything."""
    canonical = storage.canonical_path(source)
    uid = hashlib.sha256(canonical.encode('utf8')).hexdigest()[:32]
    ident = storage.mod_identity(source)['uid']
    path = storage.CACHE_ROOT/'mods'/ident/'instances'/uid/'cache.json'
    if path.is_file():
        record = storage.read_json(path, {})
        if record.get('canonical_path') != canonical or record.get('universal_mod_id') != ident:
            raise ValueError('Saved instance identity mismatch: '+str(path))
        if isinstance(record.get('settings'), dict):
            return copy.deepcopy(record['settings']), str(path)
    from experiment_worker import saved_settings
    cfg = saved_settings(source)
    return (copy.deepcopy(cfg), 'legacy saved settings') if isinstance(cfg,dict) else (None,None)


def archived_saved(storage, source):
    """Optional read-only recovery of saved user settings from the discarded adapter.
    Never opens it as a mod to analyze, never imports its code, never writes to it.
    """
    key=hashlib.sha256(os.path.normcase(str(source.resolve())).encode('utf8')).hexdigest()
    folder=storage.CACHE_ROOT/'geometry_workspaces'/key
    path=folder/'.wwmi-model.json'
    if not path.is_file(): return None,None
    m=storage.read_json(path,{})
    if Path(m.get('source','')).resolve()!=source or Path(m.get('workspace','')).resolve()!=folder.resolve():
        return None,None
    return read_saved(storage,folder)


def remap(cfg,g,source_ini,te):
    names=set(g.faces); by_line={}; oldmeta={}
    te.parse_draws(str(source_ini),metadata=oldmeta)
    for n,d in g.metadata.items():
        by_line.setdefault((d['component'],Path(d['source_file']).name.casefold(),d['source_line']),[]).append(n)
    def resolve(n):
        if n in names:return n
        m=re.search(r'^Component\s+(\d+)\..*\[([^\]]+):(\d+)\](?: \(\d+\))?$',n)
        if m: key=(int(m[1]),m[2].casefold(),int(m[3]))
        elif n in oldmeta: key=(oldmeta[n]['component'],source_ini.name.casefold(),oldmeta[n]['line'])
        else: return None
        matches=by_line.get(key,[])
        return matches[0] if len(matches)==1 else None
    out=copy.deepcopy(cfg); missing=[]; mapped={}
    for role in ('skin','move','freeze','anatomy'):
        selected=[]
        for n in cfg.get(role,[]):
            x=resolve(n)
            if x is None: missing.append((role,n))
            else: selected.append(x); mapped[n]=x
        out[role]=list(dict.fromkeys(selected))
    policies=cfg.get('virtual_subparts',{})
    if policies:
        # Identity contains parent name and a hash of global indices + positions.
        # Preserve only exact verified identities; never use island ordinal alone.
        import virtual_subparts as vs
        groups=vs.partition(g.positions,g.faces,{n:d['component'] for n,d in g.metadata.items()})
        out['virtual_subparts']={}
        for parent,overrides in policies.items():
            n=resolve(parent)
            if n is None: missing.append(('virtual_parent',parent));continue
            keys={vs.identity(n,i,g.positions,t) for i,t in enumerate(groups.get(n,[]),1)}
            for old,policy in overrides.items():
                new=n+old[len(parent):] if old.startswith(parent+vs.PREFIX) else old
                if new not in keys: missing.append(('virtual_island',old));continue
                out['virtual_subparts'].setdefault(n,{})[new]=copy.deepcopy(policy)
    if missing: raise ValueError('Saved assignments cannot be mapped unambiguously: '+repr(missing))
    return out,mapped


def signature(paths):
    return {str(p): (p.stat().st_size,p.stat().st_mtime_ns,hashlib.sha256(p.read_bytes()).hexdigest()) for p in paths if p.is_file()}


def make_case(path,g,ini_bytes,cfg,storage):
    path.mkdir(); mesh=path/'Meshes';mesh.mkdir();storage.mark_private(path)
    p=g.positions.astype('<f4'); v=g.vectors
    for name,a in [('Position.buf',p),('Position.buf.orig',p),('Vector.buf',v),('Vector.buf.orig',v),('Index.buf',g.indices.astype('<u4')),('Blend.buf',np.concatenate((g.local_ids,np.rint(g.bone_weights*255).astype('u1')),axis=1)),('BlendRemapVertexVG.buf',g.bone_ids.astype('<u2')),('TexCoord.buf',g.texcoords.astype('<f4'))]:
        a.tofile(mesh/name)
    (path/'mod.ini').write_bytes(ini_bytes)
    storage.write_section(path,'thicc.json',cfg)


def skeleton_check(g,names):
    import skeleton
    if not names: return {'complete':False,'error':'No saved anatomical parts'}
    tri=np.concatenate([g.faces[n] for n in names]); ids=np.unique(tri)
    mask=np.zeros(len(g.positions),bool); mask[ids]=True
    H=float(g.positions[ids,2].max())
    try:
        region,info=skeleton.label_bones(g.positions,g.bone_ids,g.bone_weights,H,vertex_mask=mask,triangles=tri)
        rw=skeleton.region_weights(g.bone_ids,g.bone_weights,region); seeds=info['seeds']; C=info['centroid']
        required=('foot_r','foot_l','head','hand_r','hand_l')
        missing=[k for k in required if seeds.get(k) is None]
        good=not missing and C[seeds['foot_r'],2]<.2*H and C[seeds['foot_l'],2]<.2*H and C[seeds['head'],2]>.75*H and min(abs(C[seeds['hand_r'],0]),abs(C[seeds['hand_l'],0]))>.08*H and all(rw[k].sum()>100 for k in ('leg_l','leg_r','arm_l','arm_r'))
        return {'complete':bool(good),'vertices':int(len(ids)),'height':H,'seeds':{k:None if v is None else int(v) for k,v in seeds.items()},'seed_xyz':{k:C[v].tolist() for k,v in seeds.items() if v is not None},'missing':missing,'region_weight_sums':{k:float(v.sum()) for k,v in rw.items()}}
    except Exception as exc: return {'complete':False,'error':str(exc),'vertices':int(len(ids))}


def main():
    import cache_storage as storage, thicc_edit as te
    from detection_cache import diagnose
    from analysis_context import AnalysisOptions, analysis_options
    started=time.perf_counter(); snapshot=Path(os.environ['THICC_MOD_DIR']).resolve();source=Path(os.environ['THICC_EXPERIMENT_SOURCE_MOD']).resolve()
    if not storage.is_private(snapshot) or snapshot==source: raise RuntimeError('Run through Experiments > Run selected; private snapshot required')
    if os.environ.get('THICC_PARAMETER_MODE')!='saved': raise RuntimeError('Saved parameter source required')
    ini=source/Path(os.environ['THICC_INI']).name
    if not ini.is_file(): raise ValueError('Source INI not found: '+str(ini))
    # The runner does not copy nested Core/relative sibling resources. Resolve these
    # from the read-only source; all generated files go to temporary private cases.
    report=analyze(ini,validate=False); paths={Path(p) for p in report['source_files']}
    family=source.parent if (source.parent/'Meshes').is_dir() else source
    paths.update(p for folder in {source,family} for p in folder.glob('*.ini'))
    for p in map(Path,report['resource_paths'].values()):
        if p.suffix.lower()=='.buf': paths.update((p,Path(str(p)+'.orig')))
    before=signature(paths)
    g=load(ini,original=True); refs=np.unique(g.indices)
    if not g.bone_verified[refs].all(): raise ValueError('Cannot prove global IDs for all referenced vertices; no skeleton equivalence guessed')
    if g.bone_ids.max()>65535: raise ValueError('Global bone IDs exceed canonical uint16')
    ini_bytes,mapping,_,states=_ini(g,family)
    output=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path(os.environ['THICC_EXPERIMENT_DIR']).parent/'experiment_results'/('97_saved_wardrobe_'+time.strftime('%Y%m%d_%H%M%S')+'_'+str(os.getpid())))
    output.mkdir(parents=True,exist_ok=True); results={'source':str(source),'parts':len(g.faces),'referenced_vertices':int(len(refs)),'verified_vertices':int(g.bone_verified[refs].sum()),'cases':[],'settings_sources':[]}
    def save(): (output/'97_report.json').write_text(json.dumps(results,indent=2,ensure_ascii=False,default=str),encoding='utf8')
    print('[97] %d draws | %d referenced vertices | %d verified global weights'%(len(g.faces),len(refs),g.bone_verified[refs].sum()),flush=True)
    with (output/'97_parts.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f);w.writerow(['part','state','vertices','zmin','zmax','source_line'])
        for n,t in g.faces.items():
            ids=np.unique(t);z=g.positions[ids,2];w.writerow([n,states[n],len(ids),z.min(),z.max(),g.metadata[n]['source_line']])
    current,where=read_saved(storage,source)
    source_saved=copy.deepcopy(current)
    if current is None: current=storage.read_section(snapshot,'thicc.json',{}) or {};where='runner private snapshot'
    settings=[('current_saved',current,where)]
    # Older rejected adapter stored assignments under a different instance. Test
    # separately if available, never merge it into current settings or prefer it silently.
    try:
        old,oldwhere=archived_saved(storage,source)
        if old and old!=current: settings.append(('archived_adapter_saved',old,oldwhere))
    except (OSError,ValueError,KeyError) as exc: print('[97] Archived settings unavailable:',exc,flush=True)
    options=AnalysisOptions(analysis_profile='research',detection_mode='fast',debug=False)
    success=False
    try:
        with tempfile.TemporaryDirectory(prefix='thicc-exp97-') as td:
            for tag,saved,where in settings:
                print('[97] Saved settings source:',tag,where,flush=True)
                results['settings_sources'].append({'tag':tag,'path':where,'skin':saved.get('skin',[]),'anatomy':saved.get('anatomy',[])})
                try: cfg,renames=remap(saved,g,ini,te)
                except ValueError as exc:
                    results['cases'].append({'case':tag,'error':str(exc)});print('[97]',exc,flush=True);save();continue
                if not cfg.get('skin'):
                    results['cases'].append({'case':tag,'error':'No saved manual Skin assignments'});save();continue
                roles={k:cfg.get(k,[]) for k in ('skin','move','freeze')}
                face=[n for n,d in g.metadata.items() if d['component']==2]
                exact=cfg.get('anatomy',[]) or list(dict.fromkeys(cfg['skin']+face))
                union=list(dict.fromkeys(exact+cfg['skin']+face))
                active=[n for n in union if states[n]=='active' and g.metadata[n]['visible']]
                cases=[('saved_exact',exact),('manual_skin_union',union),('active_manual_union',active)]
                seen=set()
                for label,names in cases:
                    key=tuple(sorted(names))
                    if key in seen or not names:continue
                    seen.add(key); case=tag+'_'+label
                    print('\n[97] CASE',case,'| Anatomy:',names,flush=True)
                    rec={'case':case,'anatomy':names,'roles':roles,'renames':renames,'raw_stickman':skeleton_check(g,names)};results['cases'].append(rec);save()
                    print('[97] Original Stickman:',rec['raw_stickman'],flush=True)
                    candidate=copy.deepcopy(cfg)
                    # Exact case keeps saved list verbatim (including empty).
                    if label!='saved_exact': candidate['anatomy']=names
                    # Keep island-level policies verbatim in each case. If they
                    # override parent Anatomy, actual production output reports it.
                    root=Path(td)/case;make_case(root,g,ini_bytes,candidate,storage)
                    meta={};te.parse_draws(str(root/'mod.ini'),metadata=meta)
                    if set(meta)!=set(g.faces):raise RuntimeError('Canonical INI did not preserve physical draw names')
                    try:
                        result=diagnose(root,te.run,te.find_ini,force=True,automatic_proposal=False,options=options)
                        rec['analysis']={k:result.get(k) for k in ('ready','stickman','skeleton_status','warnings','landmarks','natural','height')}
                        rec['effective_anatomy']=result.get('cfg',{}).get('anatomy',[])
                        rec['effective_parts']=result.get('parts',[])
                        if result.get('ready') and result.get('skeleton_status')=='complete':
                            # Reuse the exact analyzed settings only inside this case.
                            effective=copy.deepcopy(result['cfg'])
                            for k,v in roles.items():
                                if not set(v).issubset(set(effective.get(k,[]))):raise RuntimeError('Saved role lost during analysis: '+k)
                            storage.write_section(root,'thicc.json',effective)
                            with analysis_options(options): dry=te.run(str(root),'dry')
                            p=np.asarray(dry['preview_positions']);v=np.asarray(dry['generated_vectors'])
                            if p.shape!=g.positions.shape or v.shape!=g.vectors.shape or not np.isfinite(p).all():raise RuntimeError('Invalid dry Morphology buffers')
                            if not np.array_equal(np.fromfile(root/'Meshes/Position.buf','<f4').reshape(-1,3),g.positions.astype('<f4')) or (root/'Meshes/Vector.buf').read_bytes()!=g.vectors.tobytes():raise RuntimeError('Dry run modified private input buffers')
                            rec['preview']={'valid':True,'engine':effective.get('morphology_engine','Legacy'),'changed_vertices':int(np.count_nonzero(np.any(p!=g.positions.astype('<f4'),axis=1)))}; success=True
                        else:rec['preview']={'valid':False,'reason':'Original analysis did not report complete skeleton and ready'}
                    except Exception as exc:
                        rec['error']=str(exc);traceback.print_exc()
                    save();print('[97] CASE RESULT',case,rec.get('analysis'),rec.get('preview'),flush=True)
    finally:
        if signature(paths)!=before:raise RuntimeError('Source resources changed during experiment; results invalid')
        if read_saved(storage,source)[0]!=source_saved: raise RuntimeError('Saved source Wardrobe changed during experiment; results invalid')
        results['success']=success;results['seconds']=time.perf_counter()-started;save();print('[97] Results:',output,flush=True)
    print('===== EXPERIMENT 97 — SAVED WARDROBE SKELETON RECONSTRUCTION COMPLETED | '+('PASS' if success else 'INCONCLUSIVE — no complete ready skeleton + dry preview')+' =====',flush=True)
    if not success: raise RuntimeError('No case passed all original readiness and dry-preview checks; review 97_report.json')

if __name__=='__main__':
    try: main()
    except Exception:
        print('===== EXPERIMENT 97 — SAVED WARDROBE SKELETON RECONSTRUCTION FAILED =====',flush=True)
        raise

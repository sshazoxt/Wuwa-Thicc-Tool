"""Read-only production snapshot; benchmark disposable cache publications."""
EXPERIMENT_INFO = {
    'description': '94 - Cache JSON Publication A/B/C',
    'objective': 'Separate JSON serialization, physical write, fsync, replace and shared publication costs',
    'visual': 'JSON, CSV, console', 'batch': True, 'writes': False,
    'parameter_source': 'saved', 'parameters': 'Existing accepted cache; 3 balanced repetitions; cold and warm shared cache',
}
import os, sys, json, csv, time, tempfile, shutil, hashlib, statistics
from pathlib import Path
import cache_storage as storage

NAME = '94 - Cache JSON Publication A/B/C'
clock = time.perf_counter

def sha(p):
    return storage.sha256(p)

def main():
    source = os.environ.get('THICC_EXPERIMENT_SOURCE_MOD')
    if not source:
        raise RuntimeError('Run via Experiment Director with a selected mod; original source identity required.')
    root = storage.CACHE_ROOT.resolve()
    canonical = storage.canonical_path(source)
    instance = hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:32]
    candidates = []
    for p in (root/'mods').glob('*/instances/'+instance+'/cache.json'):
        if p.is_symlink() or p.parent.is_symlink(): continue
        raw = p.read_bytes(); data = json.loads(raw)
        if data.get('canonical_path') == canonical and data.get('universal_mod_id') == p.parent.parent.parent.name:
            candidates.append((p,raw,data))
    if len(candidates)!=1: raise RuntimeError('Expected one existing accepted production cache; found %d. Analyze the mod first.'%len(candidates))
    p,raw,data = candidates[0]
    uid=data['universal_mod_id']; identity=p.parent.parent.parent/'identity.json'
    if not data.get('analysis'): raise RuntimeError('No accepted analysis in source cache')
    out=Path(os.environ.get('THICC_EXPERIMENT_OUTPUT') or Path.cwd()).resolve(); out.mkdir(parents=True,exist_ok=True)
    stem=os.environ.get('THICC_EXPERIMENT_STEM','94_cache_json_publication')
    rows=[]; trials=[]; originals=(storage.CACHE_ROOT,storage.atomic_json,storage._SHARED_PUBLISHED)
    # Snapshot immutable sidecars; verify hashes, never invoke mod_cache_dir on production.
    with tempfile.TemporaryDirectory(prefix='exp94-',dir=out) as work:
        work=Path(work); baseline=work/'source'; baseline.mkdir()
        for section in ('morphology_context','morphology_frame'):
            r=data.get(section)
            if not isinstance(r,dict): continue
            rel=Path(r['file'])
            if rel.is_absolute() or '..' in rel.parts: raise ValueError('Unsafe sidecar path')
            src=p.parent/rel; dst=baseline/rel; dst.parent.mkdir(parents=True,exist_ok=True)
            if src.is_symlink(): raise ValueError('Symlink sidecar')
            shutil.copyfile(src,dst)
            if dst.stat().st_size!=r['size'] or sha(dst)!=r['sha256']: raise ValueError('Source sidecar changed/corrupt')
        identity_raw=identity.read_bytes()
        if p.read_bytes()!=raw: raise RuntimeError('Source index changed while snapshotting; retry')
        try:
            for rep in range(3):
                variants=['A_stream_indent2','B_dumps_indent2','C_dumps_compact']
                for variant in variants[rep:]+variants[:rep]:
                    sandbox=work/('trial-%d-%s'%(rep,variant)); storage.CACHE_ROOT=sandbox
                    storage._SHARED_PUBLISHED=set()
                    directory=sandbox/'mods'/uid/'instances'/instance; directory.mkdir(parents=True)
                    shutil.copytree(baseline,directory,dirs_exist_ok=True)
                    (directory.parent.parent/'identity.json').write_bytes(identity_raw)
                    target=directory/'cache.json'; target.write_bytes(raw)
                    active_phase='cold'; depth=0
                    def measured(path,value):
                        nonlocal depth
                        path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
                        if not path.resolve().is_relative_to(sandbox.resolve()): raise RuntimeError('Write outside experiment sandbox')
                        level=depth; depth+=1; start=clock(); tmp=None
                        row=dict(rep=rep+1,variant=variant,phase=active_phase,level=level,file=str(path.relative_to(sandbox)),serialize_s=0.,encode_s=0.,write_s=0.,stream_dump_s=0.,flush_s=0.,fsync_s=0.,replace_s=0.,shared_s=0.)
                        try:
                            if variant=='A_stream_indent2':
                                with tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',dir=path.parent,prefix='.thicc-',suffix='.tmp',delete=False) as f:
                                    tmp=Path(f.name); t=clock(); json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False); row['stream_dump_s']=clock()-t
                                    t=clock(); f.flush(); row['flush_s']=clock()-t
                                    t=clock(); os.fsync(f.fileno()); row['fsync_s']=clock()-t
                            else:
                                t=clock(); string=json.dumps(value,ensure_ascii=False,allow_nan=False,**({'indent':2} if variant=='B_dumps_indent2' else {'separators':(',',':')})); row['serialize_s']=clock()-t
                                # Match baseline Windows text-mode newline conversion for pretty JSON.
                                t=clock(); payload=string.replace('\n',os.linesep).encode('utf-8'); row['encode_s']=clock()-t
                                with tempfile.NamedTemporaryFile(mode='wb',dir=path.parent,prefix='.thicc-',suffix='.tmp',delete=False) as f:
                                    tmp=Path(f.name); t=clock(); f.write(payload); row['write_s']=clock()-t
                                    t=clock(); f.flush(); row['flush_s']=clock()-t
                                    t=clock(); os.fsync(f.fileno()); row['fsync_s']=clock()-t
                            t=clock(); os.replace(tmp,path); row['replace_s']=clock()-t
                            if path.name=='cache.json' and isinstance(value,dict) and value.get('universal_mod_id'):
                                t=clock(); storage._publish_shared_index(path.parent,value); row['shared_s']=clock()-t
                            row['bytes']=path.stat().st_size
                        finally:
                            if tmp is not None: tmp.unlink(missing_ok=True)
                            row['total_s']=clock()-start; rows.append(row); depth-=1
                    storage.atomic_json=measured
                    for phase in ('cold','warm'):
                        active_phase=phase
                        t=clock(); restored=storage.read_json(target,{}); read_s=clock()-t
                        if restored!=data: raise ValueError('Input differs')
                        t=clock(); measured(target,restored); elapsed=clock()-t
                        if storage.read_json(target,{})!=data: raise ValueError('Roundtrip differs')
                        shared=directory.parent.parent/'shared_cache'; inventory={}
                        for f in shared.rglob('*'):
                            if f.is_file() and f.suffix in ('.json','.npz'):
                                inventory[str(f.relative_to(shared))]=hashlib.sha256(json.dumps(json.loads(f.read_bytes()),sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest() if f.suffix=='.json' else sha(f)
                        trials.append(dict(rep=rep+1,variant=variant,phase=phase,read_s=read_s,total_s=elapsed,bytes=target.stat().st_size,shared_inventory=inventory))
                        print('[94] %s %s #%d | read %.3fs | publication %.3fs | %d bytes | shared files=%d'%(variant,phase,rep+1,read_s,elapsed,target.stat().st_size,len(inventory)),flush=True)
            expected=trials[0]['shared_inventory']
            if not expected: raise RuntimeError('No shared records published; cannot validate shared path')
            if any(t['shared_inventory']!=expected for t in trials): raise ValueError('Shared records differ between trials')
        finally:
            storage.CACHE_ROOT,storage.atomic_json,storage._SHARED_PUBLISHED=originals
    if p.read_bytes()!=raw: raise RuntimeError('Production index changed externally during test; results inconclusive')
    summary={}
    for variant in ('A_stream_indent2','B_dumps_indent2','C_dumps_compact'):
        summary[variant]={phase:{k:statistics.median(t[k] for t in trials if t['variant']==variant and t['phase']==phase) for k in ('read_s','total_s','bytes')} for phase in ('cold','warm')}
    (out/(stem+'_summary.json')).write_text(json.dumps(dict(status='PASS',source_bytes=len(raw),summary=summary,trials=trials),indent=2),encoding='utf-8')
    with (out/(stem+'_timings.csv')).open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(json.dumps(summary,indent=2),flush=True)

if __name__=='__main__':
    try: main()
    except Exception:
        print('[Experiment 94] Cache JSON Publication A/B/C completed | ERROR',flush=True); raise
    else: print('[Experiment 94] Cache JSON Publication A/B/C completed | PASS',flush=True)

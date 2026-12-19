"""124 — final Buffer First consumer regression, on disposable copied inputs."""
EXPERIMENT_INFO = {
    'description': '124 - 02L-H Buffer First Integration Regression',
    'objective': 'Verify accepted Analyze, non-destructive Preview, cached Apply and byte-exact Restore with no downstream anatomy production',
    'visual': 'JSON and console; native GUI validation separate',
    'batch': True, 'writes': False, 'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'Existing saved settings when identifiable; otherwise explicit replay of an automatic control. All installs on disposable copies with isolated cache.'
}
import argparse
from collections import Counter
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import importlib
import json
import os
from pathlib import Path
import tempfile
import time
from unittest.mock import patch
import numpy as np
import cache_storage as storage
from physical_buffer_discovery import enumerate_tree, open_checked, full_digest, HASH_CHUNK
from physical_inventory import load_physical_inventory
from physical_ini_enrichment import LocalSource, IniEnrichment
from physical_wardrobe import PhysicalWardrobe, ManualAssignment
from physical_input_validation import explicit_roles
from wwmi_body_resources import body_directory, catalog, layout_for
from wwmi_body_analysis import prepare_body
from analysis_worker import diagnose
from accepted_context import read_accepted, read_settings

MAX_COPY = 8 * 1024**3
CONTROL_FILES = {storage.PRIVATE_MARKER, '.thicc-body-input.json', '.thicc-experiment-origin.json'}
replay = importlib.import_module('122_manual_assignment_integration').replay


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def copy_source(check, replica):
    entries=check.entries
    if any(e['kind'] in ('link','special') for e in entries.values()):
        raise ValueError('Source contains links/reparse points or special files; exact replica refused')
    files={k:e for k,e in entries.items() if e['kind']=='file'}
    if any(Path(k).name.casefold() in CONTROL_FILES for k in files):
        raise ValueError('Source contains internal experiment or prepared-body markers')
    if sum(e['stamp'][0] for e in files.values())>MAX_COPY:
        raise ValueError('Replica exceeds 8 GiB copy budget')
    replica.mkdir()
    for rel,e in files.items():
        dest=replica/rel; dest.parent.mkdir(parents=True,exist_ok=True)
        h=hashlib.sha256()
        with open_checked(check.root,rel,e['stamp']) as src, dest.open('xb') as dst:
            while True:
                b=src.read(HASH_CHUNK)
                if not b:break
                h.update(b);dst.write(b)
            digest,n=full_digest(src,e['stamp'])
        if n!=dest.stat().st_size or digest!=h.hexdigest() or digest!=storage.sha256(dest):
            raise OSError('Replica verification failed: '+rel)
        if rel in check.known and digest!=check.known[rel]:
            raise OSError('Physical inventory changed: '+rel)
        check.hashes[rel]=digest
    return len(files)


def source_verify(check):
    entries,errors=enumerate_tree(check.root)
    require(not errors and entries==check.entries,'Original source tree changed')
    return check.verify()


def saved_config(root, body, direct):
    # Do not call catalog, read_section, mod_cache_dir or locking readers on
    # the original. Only inspect the already established settings index.
    model=root if direct else body_directory(root,body['body_key'])/'model'
    try:
        directory=storage.existing_cache_dir(model)
    except (OSError,ValueError,KeyError,TypeError,SystemExit):
        return None
    cfg=storage.read_json(directory/'cache.json',{}).get('settings')
    return deepcopy(cfg) if isinstance(cfg,dict) else None


def safe_catalog(replica):
    from wwmi_draw_resources import report_buffer_paths
    data=catalog(replica)
    for report in data['reports'].values():
        for p in report_buffer_paths(report)|{Path(p) for p in report.get('included_files',[])}:
            if not p.resolve().is_relative_to(replica):
                raise ValueError('Nonlocal dependency; output regression refused: '+str(p))
    for body in data['inventory']['bodies']:
        if not body.get('errors'):layout_for(replica,body)
    return data


def deny(*args,**kwargs):
    raise AssertionError('Unexpected anatomy production or deformation invocation')


def prepare_and_analyze(data, e, view, b, saved, row):
    import detection_cache, anatomical_reconstruction
    from wwmi_ini import parse_draws, find_ini
    key=b['body_key']
    if b.get('errors'):raise ValueError('; '.join(b['errors']))
    model,_=prepare_body(data,key,enrichment=e);model=str(model)
    if saved is not None:
        storage.write_section(model,'thicc.json',saved)
    else:
        # Existing legacy settings may have been migrated by preparation,
        # but only within the disposable replica and isolated cache.
        saved=storage.read_section(model,'thicc.json',{}) or None
    names=tuple(d['name'] for d in b['draws'])
    from wwmi_multibuffer import find_multibuffer_ini
    direct_multi=data['direct'] and find_multibuffer_ini(model) is not None
    aliases=ManualAssignment(e,key,names,{}).direct_names(model) if data['direct'] and not direct_multi else None
    if direct_multi:
        # 02L-F deliberately retained ordinary Analyze for this direct layout.
        row['selection_origin']='saved_direct_multibuffer_preserve' if saved else 'ordinary_direct_multibuffer_analyze'
        result=diagnose(model,['--force','--wardrobe','preserve'] if saved else [])
        if saved and any(saved.get(k) for k in ('skin','move','freeze','anatomy','virtual_subparts')):
            from context_keys import anatomy_settings
            require(anatomy_settings(read_settings(model))==anatomy_settings(saved),'Saved direct multibuffer anatomy changed')
    elif saved and saved.get('virtual_subparts'):
        row['selection_origin']='saved_virtual_subparts_preserve'
        result=diagnose(model,['--force','--wardrobe','preserve'])
        from context_keys import anatomy_settings
        require(anatomy_settings(read_settings(model))==anatomy_settings(saved),'Saved subpart/anatomy settings changed')
    else:
        if saved and any(saved.get(k) for k in ('skin','move','freeze','anatomy')):
            roles=explicit_roles(saved,tuple(parse_draws(find_ini(model))))
            control={'parts':list(roles.items()),'cfg':saved}
            row['selection_origin']='saved_exact_whole_draw_roles'
        else:
            row['selection_origin']='automatic_control_replayed_not_user_manual'
            control=diagnose(model,['--force','--wardrobe','automatic'])
            if not control.get('_proposal'):raise ValueError('No complete automatic control proposal')
        request=replay(view,key,control,aliases=aliases)
        request.bind(data);request.install_settings(model)
        with patch.object(detection_cache,'detection',deny),patch.object(anatomical_reconstruction,'diagnose',deny):
            result=diagnose(model,['--force','--wardrobe','preserve','--manual-roles'])
        expected=explicit_roles(request.cfg,request.names)
        anatomy=set(request.cfg['anatomy'])
        if aliases is not None:
            expected={aliases[k]:v for k,v in expected.items()};anatomy={aliases[k] for k in anatomy}
        require(not result.get('_proposal'),'Explicit Analyze became an automatic proposal')
        if result.get('_cache',{}).get('source')=='inventory_only':
            raise ValueError('Manual Analyze returned inventory only: '+'; '.join(result.get('warnings',[])))
        require({r[0]:r[1] for r in result['parts']}==expected and set(result['cfg']['anatomy'])==anatomy,
                'Explicit Wardrobe roles or Anatomy differ')
        row['explicit_roles_preserved']=True
    row.update(ready=bool(result.get('ready')),warnings=result.get('warnings',[]))
    if not row['ready']:raise ValueError('Analysis incomplete; output not attempted')
    accepted=read_accepted(model,read_settings(model))
    require(accepted.get('keys') and accepted.get('result',{}).get('ready'),'Accepted 067 contract missing')
    second=diagnose(model,[])
    require(second.get('_cache',{}).get('source')=='full_cache','Repeated Analyze did not recover the accepted context')
    row['repeat_analyze_hit']=True
    return model


def context_signature(model):
    directory=storage.existing_cache_dir(model)
    meta=storage.read_json(directory/'cache.json',{})
    ctx=meta['morphology_context']
    return deepcopy((meta['settings'],meta['analysis'],ctx,storage.sha256(directory/ctx['file'])))


def hashes(paths):
    return {p:storage.sha256(p) for p in paths}


def originals(paths):
    return {p:storage.sha256(Path(str(p)+'.orig') if Path(str(p)+'.orig').is_file() else p) for p in paths}


def physical_paths(layouts):
    return {Path(p) for rows in layouts for row in rows for p in row[:2]}


def protected_files(replica, paths):
    # Check all non-output regular bytes in the replica (INI, Index,
    # Blend, textures, etc.). Only the current physical pair and its
    # original backup pair may be affected by the operation.
    excluded=paths|{Path(str(p)+'.orig') for p in paths}
    entries,errors=enumerate_tree(replica)
    require(not errors and not any(e['kind'] in ('link','special') for e in entries.values()),'Replica tree became unsafe')
    return hashes({replica/k for k,e in entries.items() if e['kind']=='file' and replica/k not in excluded})


def payload_hashes(payload):
    return {Path(p):hashlib.sha256(data).hexdigest() for p,data in payload.items()}


def direct_cycle(model, body, replica, row):
    import morphology_pipeline as te
    import generated_buffers as gb
    from morphology_reuse_ui import discover
    from wwmi_buffer_install import split_generation
    cfg=read_settings(model);ini=gb.generation_ini(model,te.find_ini)
    if cfg.get('_direct_section_045') or cfg.get('bounce',te.DEFAULT_CFG.get('bounce','normal'))!='normal':
        raise ValueError('Current mode intentionally disallows session reuse; no configuration override')
    layout=layout_for(replica,body);paths=physical_paths([layout])
    before=hashes(paths); baseline=originals(paths); protected=protected_files(replica,paths)
    t=time.perf_counter()
    with patch.object(te,'deform',wraps=te.deform) as deform:
        result=te.run_morphology(model,'dry',config_override=cfg)
        require(deform.call_count==1,'Cold Preview did not deform exactly once')
    row['preview_seconds']=time.perf_counter()-t
    expected=gb.dependencies(model,ini,cfg,te.DEFAULT_CFG,te.PRESETS)
    _,gen,_=gb.save(model,ini,cfg,te.DEFAULT_CFG,te.PRESETS,expected,result,'','preview')
    proposed=payload_hashes(split_generation(layout,gb._output(result,expected),body['vertices']))
    require(hashes(paths)==before,'Preview modified current physical buffers')
    require(originals(paths)==baseline,'Preview changed original baseline')
    require(protected_files(replica,paths)==protected,'Preview changed non-output resources')
    row['preview_deformations']=1
    with patch.object(te,'deform',deny):
        t=time.perf_counter()
        candidates,cached,_=discover(te,model,'write',cfg,expected,ini)
        require(not candidates and cached is not None and cached['generation']['uid']==gen['uid'],
                'Apply did not hit the exact Preview session generation')
        require(hashes(paths)==proposed,'Applied Position/Vector bytes differ from Preview')
        require(protected_files(replica,paths)==protected,'Apply changed non-output resources')
        row['apply_seconds']=time.perf_counter()-t
        t=time.perf_counter()
        te.run_morphology(model,'restore')
        row['restore_seconds']=time.perf_counter()-t
    require(hashes(paths)==originals(paths)==baseline,'Restore differs from original physical bytes')
    require(protected_files(replica,paths)==protected,'Restore changed non-output resources')
    row.update(apply_cache_hit=True,preview_unchanged=True,apply_matches_preview=True,restore_exact=True,
               apply_deformations=0,restore_deformations=0,non_output_resources_unchanged=True,physical_buffers=len(paths),
               changed_buffers=sum(proposed[p]!=baseline[p] for p in paths))


def group_cycle(data, key, models, row):
    import morphology_pipeline as te
    import wwmi_body_output as out
    import wwmi_unified_body as unified
    from morphology_groups import group_for,load
    inv=data['inventory'];group=group_for(inv,key);replica=Path(data['source'])
    if not inv['inventory_complete'] or not group['inventory_complete'] or not all(k in models for k in group['body_keys']):
        raise ValueError('Incomplete group; no Apply or fallback requested')
    states=out.readiness(data)
    if not all(states[k][0] for k in group['body_keys']):raise ValueError('Not all linked states ready')
    bodies={b['body_key']:b for b in inv['bodies']}
    paths=physical_paths([layout_for(replica,bodies[k]) for k in group['body_keys']])
    before=hashes(paths);baseline=originals(paths);protected=protected_files(replica,paths)
    params=load(replica,inv,key,models[key],read_settings(models[key]))['parameters']
    previews=[]
    def observe(fun):
        def observed(*a,**kw):
            val=fun(*a,**kw)
            if val is not None:previews.append(payload_hashes(val[0]))
            return val
        return observed
    t=time.perf_counter()
    with patch.object(te,'deform',wraps=te.deform) as deform, patch.object(out,'coordinate',observe(out.coordinate)), patch.object(unified,'try_generate',observe(unified.try_generate)):
        result=out.run(replica,key,'dry',params,known_catalog=data)
    row['preview_seconds']=time.perf_counter()-t
    if result.get('fallback_required') or result.get('positions') is None:
        raise ValueError('Group Preview unavailable; no single-state fallback selected: '+str(result.get('error','')))
    require(not result.get('provisional') and len(previews)==1 and set(previews[0])==paths,'Complete coordinated Preview payload missing')
    require(deform.call_count==1,'Cold group Preview did not deform exactly once')
    require(hashes(paths)==before and originals(paths)==baseline,'Group Preview modified original/current buffers')
    require(protected_files(replica,paths)==protected,'Group Preview changed non-output resources')
    row['preview_deformations']=1
    with patch.object(te,'deform',deny):
        t=time.perf_counter()
        applied=out.run(replica,key,'write',params,known_catalog=data)
        require(applied.get('positions') is not None and np.array_equal(result['positions'],applied['positions']),
                'Group Apply did not reproduce Preview positions')
        require(hashes(paths)==previews[0],'Group Apply differs from Preview physical bytes')
        require(protected_files(replica,paths)==protected,'Group Apply changed non-output resources')
        row['apply_seconds']=time.perf_counter()-t
        t=time.perf_counter()
        out.run(replica,key,'restore',params,known_catalog=data)
        row['restore_seconds']=time.perf_counter()-t
    require(hashes(paths)==originals(paths)==baseline,'Group Restore differs from original physical bytes')
    require(protected_files(replica,paths)==protected,'Group Restore changed non-output resources')
    row.update(apply_cache_hit=True,preview_unchanged=True,apply_matches_preview=True,restore_exact=True,
               apply_deformations=0,restore_deformations=0,non_output_resources_unchanged=True,physical_buffers=len(paths),
               changed_buffers=sum(previews[0][p]!=baseline[p] for p in paths))


def run(root,output):
    import anatomical_reconstruction, detection_cache, detection_pipeline, wwmi_body_analysis
    import morphology_library
    from morphology_groups import group_for
    root=Path(root).resolve(strict=True);output=Path(output).resolve();old=storage.CACHE_ROOT.resolve()
    if output.is_relative_to(root) or output.is_relative_to(old) or root.is_relative_to(old):
        raise ValueError('Use a real source mod and output outside source and production cache')
    output.mkdir(parents=True,exist_ok=False);started=time.perf_counter()
    check=LocalSource(load_physical_inventory(root));check.hashes.update(check.known)
    summary=dict(source=str(root),body_results=[],output_results=[],source_writes=False,
                 production_published=False,native_gui_executed=False,runtime_certified=False)
    try:
        with tempfile.TemporaryDirectory(prefix='124-replica-',dir=output) as tmp:
            temp=Path(tmp);replica=temp/'mod';summary['copied_files']=copy_source(check,replica)
            # Catalog itself can register direct identities. Never invoke it
            # on the original, and use isolated storage even for discovery.
            with patch.object(storage,'CACHE_ROOT',temp/'cache'):
                data=safe_catalog(replica)
            bodies=data['inventory']['bodies']
            saved={b['body_key']:saved_config(root,b,data['direct']) for b in bodies}
            with patch.object(storage,'CACHE_ROOT',temp/'cache'), patch.object(morphology_library,'_SESSION_RESULTS',{}):
                e=IniEnrichment(load_physical_inventory(replica));view=PhysicalWardrobe(e.inventory);view.adopt_enrichment(e)
                models={}; rows=summary['body_results']
                for b in bodies:
                    t=time.perf_counter();key=b['body_key'];row=dict(body_key=key,ini=b['ini'],ready=False)
                    rows.append(row)
                    try:
                        models[key]=prepare_and_analyze(data,e,view,b,saved[key],row);row['status']='ready'
                    except (ValueError,OSError,SystemExit) as exc:row.update(status='blocked',reason=str(exc))
                    except Exception as exc:row.update(status='error',reason=repr(exc))
                    row['seconds']=time.perf_counter()-t
                    print('[124] Analyze | '+b['ini']+' | '+row['status'],flush=True)
                visited=set()
                for b in bodies:
                    key=b['body_key']
                    if key in visited:continue
                    keys=[key] if data['direct'] else group_for(data['inventory'],key)['body_keys']
                    visited.update(keys);row=dict(body_keys=keys,route='direct' if data['direct'] else 'coordinated')
                    summary['output_results'].append(row)
                    try:
                        if not all(k in models for k in keys):raise ValueError('Accepted Analyze unavailable for one or more required bodies')
                        signatures={k:context_signature(models[k]) for k in keys}
                        with ExitStack() as stack:
                            for mod,fn in ((detection_cache,'detection'),(anatomical_reconstruction,'diagnose'),
                                           (detection_pipeline,'run_detection'),(wwmi_body_analysis,'prepare_body')):
                                stack.enter_context(patch.object(mod,fn,deny))
                            if data['direct']:direct_cycle(models[key],b,replica,row)
                            else:group_cycle(data,key,models,row)
                        require(all(context_signature(models[k])==signatures[k] and
                                    read_accepted(models[k],read_settings(models[k])).get('result',{}).get('ready')
                                    for k in keys),'Output changed accepted anatomy/settings/context')
                        row.update(accepted_context_unchanged=True,anatomy_production_forbidden=True,status='verified')
                    except (ValueError,OSError,SystemExit) as exc:row.update(status='blocked',reason=str(exc))
                    except Exception as exc:row.update(status='error',reason=repr(exc))
                    print('[124] '+row['route']+' | '+b['ini']+' | '+row['status'],flush=True)
    except (ValueError,OSError,SystemExit) as exc:summary['replica_blocked']=str(exc)
    except Exception as exc:summary['replica_error']=repr(exc)
    finally:
        require(storage.CACHE_ROOT.resolve()==old,'Production cache scope not restored')
        try:summary['source_verification']=source_verify(check)
        except Exception as exc:summary['source_verification']={'passed':False,'reason':repr(exc)}
        summary['body_status_counts']=dict(Counter(r['status'] for r in summary['body_results']))
        summary['output_status_counts']=dict(Counter(r['status'] for r in summary['output_results']))
        summary['total_seconds']=time.perf_counter()-started
        (output/'124_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    if (not summary['source_verification']['passed'] or summary.get('replica_error') or
            summary['body_status_counts'].get('error') or summary['output_status_counts'].get('error')):
        raise RuntimeError('124 encountered an unexpected regression; see 124_summary.json')
    print('[124] '+json.dumps({k:v for k,v in summary.items() if k not in ('body_results','output_results')},ensure_ascii=False),flush=True)
    print('[Experiment 124 - 02L-H Buffer First Integration Regression] completed.',flush=True)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod or provide its path')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'124_buffer_first_integration_regression' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('124_'+time.strftime('%Y%m%d_%H%M%S'))
    run(root,output)

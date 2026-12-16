"""105 — test per-draw UV addressability without promoting an incomplete body."""
EXPERIMENT_INFO = {
    'description':'105 - Per-Draw UV Resolution',
    'objective':'Verify UV-only runtime alternatives with one physical geometry allocation per block; preserve pending draws.',
    'visual':'Console, JSON and compact UV stream banks (NPZ)', 'batch':True, 'writes':False,
    'parameter_source':'protocol', 'parameters':'Read-only canonical subset and UV round-trip', 'source_only':True,
}
import argparse
from collections import Counter
from copy import deepcopy
from importlib import import_module
import json
import os
from pathlib import Path
import time
from unittest.mock import patch
import numpy as np
from _per_draw_uv_resolution import DrawUVBank, sha

probe = import_module('104_conditional_reachability_uv')


def candidate(report, draw, variants):
    """Only promote an experimental UV-only candidate when all possible
    non-UV bindings collapse to one tuple and every UV candidate validates.
    Preserve the original runtime uncertainty (including bone namespace).
    """
    if variants is None or len(variants) != 1:
        return None, 'non_uv_binding_not_unique'
    v = variants[0]
    # The real D1 resolver already checks correlation. Refuse unknown or
    # varying geometry; do not turn native or mixed bindings into a candidate.
    ev = probe.validate_uv_candidates(report, draw, variants)['candidates']
    if len(ev) != 1 or ev[0]['status'] != 'candidate_only':
        return None, 'non_uv_layout_invalid'
    uv = ev[0]['uv']
    if len(uv) < 2 or not all(u['valid'] for u in uv):
        return None, 'uv_candidate_invalid'
    d = deepcopy(draw)
    d['bindings'].update({k:[value] for k,value in v.items()})
    d['position'] = report['resource_paths'][v['vb0']]
    d['index'] = report['resource_paths'][v['ib']]
    d['validation'] = 'valid'  # experiment-only; original report unchanged
    return d, None


def inspect_body(root, body, report, captured, folder):
    from wwmi_geometry import load, named_draws, canonical_resource_layout, _unique_resource
    from wwmi_draw_resources import proven_unreachable
    named = dict((id(d), name) for name,d in named_draws(report))
    valid = []; recovered = []; pending = []; source_draws = {}; stripped = []
    dead = []
    for d in report['draws']:
        if proven_unreachable(d):
            dead.append(d); continue
        name = named[id(d)]
        if d['validation'] == 'valid':
            valid.append(d); source_draws[name]=(d,False)
        elif d.get('conditional_binding',{}).get('reason') == 'runtime_or_unsupported_guard':
            c, reason = candidate(report,d,next(captured))
            if c is None:
                pending.append({'name':name,'reason':reason,'draw':d}); continue
            recovered.append(c); source_draws[name]=(c,True)
        else:
            pending.append({'name':name,'reason':d['validation'],'draw':d}); continue
        # Pass geometry only to the existing D1 loader in this isolated probe.
        # No production input is written; all UVs stay in the bank below.
        current = source_draws[name][0]
        stripped.append(dict(current, bindings={**current['bindings'],'vb2':[]}))
    if not stripped:
        row = {'body':body['ini'],'status':'no_valid_geometry','pending_non_uv_or_other':len(pending),'unreachable':len(dead),'production_errors':body['errors']}
        folder.mkdir(parents=True,exist_ok=False)
        (folder/'evidence.json').write_text(json.dumps({'summary':row,'pending':pending,'unreachable':dead},indent=2,ensure_ascii=False),encoding='utf-8')
        return row
    before_layout = canonical_resource_layout(dict(report,draws=valid)) if valid else []
    sub = dict(report,draws=stripped)
    geometry = load(report['ini'], original=True, report=sub)
    # Refuse to certify if the diagnostic subset alters an authored identity.
    if list(geometry.draws) != list(source_draws):
        raise ValueError('Diagnostic subset changes draw names; no UV result certified')
    bank = DrawUVBank(root)
    uv_errors=[]; runtime_checked=[]
    for name,(draw,runtime) in source_draws.items():
        key = (Path(draw['position']), _unique_resource(report,draw,'vb1',8))
        start,n = geometry.origins[key]
        try:
            bank.add(report,name,draw,start,n,geometry.draws[name],runtime=runtime)
            if runtime:
                ids=np.unique(geometry.faces[name])
                options=bank.draws[name]['alternatives']
                arrays=[bank.coords(name,ids,resource=x['resource']) for x in options]
                distinct=any(not np.array_equal(arrays[0],a) for a in arrays[1:])
                refused=False
                try: bank.coords(name,ids)
                except ValueError: refused=True
                if distinct != refused:
                    raise ValueError('Runtime UV selection did not fail closed')
                runtime_checked.append({'name':name,'offset':start,'vertices':n,'referenced_vertices':len(ids),
                                        'alternatives':options,'distinct_on_referenced_vertices':distinct,
                                        'automatic_uv_refused':refused,'uv0_referenced_hashes':[sha(a) for a in arrays]})
        except (OSError,ValueError,KeyError,TypeError) as exc:
            uv_errors.append({'name':name,'runtime':runtime,'error':str(exc)})
            bank.draws.pop(name,None)
    # Save compact per-source UVs once, then verify every draw reference and
    # every byte of the reconstructed UV arrays. Not a production cache.
    bank.save(folder)
    restored=DrawUVBank.restore(folder,root)
    if restored.manifest()!=bank.manifest():
        raise ValueError('UV manifest did not round-trip')
    for name,row in bank.draws.items():
        ids=np.unique(geometry.faces[name])
        for option in row['alternatives']:
            resource=option['resource']
            if not np.array_equal(bank.coords(name,ids,resource=resource),restored.coords(name,ids,resource=resource)):
                raise ValueError('Per-draw UV round-trip changed values: '+name)
    layout=canonical_resource_layout(sub)
    before_blocks={(p,v):n for p,v,_,n in before_layout}
    after_blocks={(p,v):n for p,v,_,n in layout}
    # Verify the existing canonical split still writes exactly the original
    # physical Position/Vector arrays (no UV output destinations).
    split=geometry.split(geometry.positions,geometry.vectors)
    for path,a in split.items():
        original=Path(str(path)+'.orig'); original=original if original.is_file() else path
        if sha(a)!=sha(np.fromfile(original,dtype='u1')):
            raise ValueError('Physical geometry round-trip changed bytes: '+str(path))
    summary={'body':body['ini'],'status':'diagnostic_subset_only',
             'original_valid':len(valid),'runtime_candidates':len(recovered),
             'runtime_uv_verified':len(runtime_checked),'unreachable':len(dead),
             'pending_non_uv_or_other':len(pending),'uv_errors':len(uv_errors),
             'physical_blocks_before':len(before_blocks),'physical_blocks_after':len(after_blocks),
             'vertices_before':sum(before_blocks.values()),'vertices_after':sum(after_blocks.values()),
             'new_physical_blocks':len(set(after_blocks)-set(before_blocks)),
             'new_physical_pairs':[[Path(p).relative_to(root).as_posix(),Path(v).relative_to(root).as_posix(),after_blocks[p,v]] for p,v in sorted(set(after_blocks)-set(before_blocks))],
             'canonical_draws':len(geometry.draws),'canonical_indices':len(geometry.indices),
             'unique_uv_streams':len(bank.streams),'draw_uv_records':len(bank.draws),
             'physical_split_files':len(split),'global_bones_verified_referenced':int(geometry.bone_verified[np.unique(geometry.indices)].sum()),
             'global_bones_referenced':len(np.unique(geometry.indices)),
             'production_errors':body['errors']}
    # Pending/unreachable records retained verbatim; they are not discarded
    # from the production inventory or classified as native automatically.
    (folder/'evidence.json').write_text(json.dumps({'summary':summary,'runtime':runtime_checked,'uv_errors':uv_errors,
        'pending':pending,'unreachable':dead,'layout':[[Path(p).relative_to(root).as_posix(),Path(v).relative_to(root).as_posix(),s,n] for p,v,s,n in layout]},indent=2,ensure_ascii=False),encoding='utf-8')
    return summary


def run(root, output):
    import wwmi_draw_resources as reader
    from wwmi_body_discovery import discover_bodies
    from wwmi_buffer_install import input_stamps
    root,output=Path(root).resolve(),Path(output).resolve()
    if output.is_relative_to(root): raise ValueError('Output must be outside source mod')
    start=time.perf_counter(); output.mkdir(parents=True,exist_ok=False)
    before=input_stamps([p for p in root.rglob('*') if p.is_file()])
    captured=[]; resolver=reader._conditional_variants
    def observe(trace,state,active,proof,*args,**kwargs):
        result=resolver(trace,state,active,proof,*args,**kwargs)
        if result[1]=='runtime_or_unsupported_guard':
            captured.append(probe.probe_non_uv(trace,state,active,proof,resolver))
        return result
    # Keep this numbered experiment as the pre-D3 diagnostic baseline.
    with patch.object(reader,'_runtime_uv_binding',return_value=None), patch.object(reader,'_conditional_variants',observe):
        inventory,reports=discover_bodies(root,validate=True)
    count=sum(d.get('conditional_binding',{}).get('reason')=='runtime_or_unsupported_guard' for b in inventory['bodies'] for d in reports.get(b['id'],{}).get('draws',[]))
    if count!=len(captured): raise ValueError('Probe observations do not match runtime draws')
    it=iter(captured); summary=[]
    for b in inventory['bodies']:
        if b['id'] not in reports: continue
        row=inspect_body(root,b,reports[b['id']],it,output/b['id']); summary.append(row)
        print('[105] '+json.dumps(row,ensure_ascii=False),flush=True)
    sentinel=object()
    if next(it,sentinel) is not sentinel: raise ValueError('Unconsumed runtime observations')
    if before!=input_stamps([p for p in root.rglob('*') if p.is_file()]):
        raise ValueError('Source files changed during experiment')
    elapsed=time.perf_counter()-start
    (output/'105_summary.json').write_text(json.dumps({'bodies':summary,'elapsed_seconds':elapsed,'source_files_unchanged':len(before)},indent=2,ensure_ascii=False),encoding='utf-8')
    print(f'[105] Elapsed {elapsed:.3f}s | source files unchanged={len(before)}',flush=True)
    print('[Experiment 105 - Per-Draw UV Resolution] completed.',flush=True)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');args=p.parse_args()
    source=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source:p.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    out=Path(target)/'105_per_draw_uv_resolution' if target else Path.cwd().parent/'experiment_results'/('105_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source,out)

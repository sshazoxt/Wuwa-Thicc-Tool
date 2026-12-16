"""Experiment 104: local reachability certificates and unresolved UV candidates.

The UV probe is an upper-bound investigation, not a production resolver. It
never runs game commands and never selects a UV stream for canonical anatomy.
"""
EXPERIMENT_INFO = {
    'description': '104 - Conditional Reachability & Runtime UV',
    'objective': 'Audit proven unreachable draws and validate possible UV streams without choosing runtime state.',
    'visual': 'Console and JSON evidence per body', 'batch': True, 'writes': False,
    'parameter_source': 'protocol', 'parameters': 'Read-only full index and UV0 validation',
    'source_only': True,
}
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import time
from unittest.mock import patch


def probe_non_uv(trace, state, active, proof, resolver):
    """Remove UV only from an experimental branch query, not the source draw."""
    from wwmi_draw_resources import GEOMETRY_SLOTS, UNKNOWN
    if len(state.get('vb2', UNKNOWN)) < 2:
        return None
    stripped = dict(trace, vb2=None)
    union = dict(state, vb2=UNKNOWN)
    variants, reason = resolver(stripped, union, active, proof)
    if reason:
        return None  # unresolved position/vector/index/blend, not UV only
    if variants is None:
        if any(len(union.get(k, UNKNOWN)) != 1 for k in GEOMETRY_SLOTS):
            return None
        variants = [(dict((k, next(iter(union.get(k, UNKNOWN)))) for k in GEOMETRY_SLOTS), [])]
    return [dict((k, v) for k,v in chosen.items() if k != 'vb2') for chosen, _ in variants]


def validate_uv_candidates(report, draw, variants):
    import numpy as np
    from wwmi_draw_resources import normalize_dxgi_format
    rows = []
    if variants is None:
        return {'status':'not_isolated_to_uv', 'candidates':rows}
    paths, resources = report['resource_paths'], report['resources']
    for binding in variants:
        p, v, i, b = (binding.get(k) for k in ('vb0','vb1','ib','vb4'))
        try:
            if not all(x in paths for x in (p,v,i,b)):
                raise ValueError('missing physical geometry declaration')
            pp, vp, ip, bp = (Path(paths[x]) for x in (p,v,i,b))
            if not all(x.is_file() for x in (pp,vp,ip,bp)):
                raise ValueError('missing physical stream')
            stride = int(resources[p]['stride'])
            n, remainder = divmod(pp.stat().st_size, stride)
            if stride != 12 or remainder or not n or int(resources[v]['stride']) != 8 or vp.stat().st_size != n*8:
                raise ValueError('invalid Position/Vector layout')
            dtype = {'R16_UINT':'<u2','R32_UINT':'<u4'}[normalize_dxgi_format(resources[i]['format'])]
            count, start, base = (draw[k] for k in ('count','start','base_vertex'))
            if count % 3 or ip.stat().st_size % np.dtype(dtype).itemsize:
                raise ValueError('invalid Index layout')
            indices = np.fromfile(ip,dtype=dtype,count=count,offset=start*np.dtype(dtype).itemsize).astype(np.int64)+base
            if len(indices)!=count or not count or indices.min()<0 or indices.max()>=n:
                raise ValueError('invalid Index references')
            # This is only byte-layout evidence, not verification of bone palettes.
            if bp.stat().st_size not in (n*8,n*16):
                raise ValueError('invalid Blend byte count')
            entry = {'geometry':binding, 'vertices':n, 'draw_indices':count,
                     'uv':[], 'status':'candidate_only'}
            arrays = []
            for uv in draw['bindings'].get('vb2', []):
                item = {'resource':uv, 'valid':False}
                try:
                    path = Path(paths[uv]); decl=resources[uv]
                    dtype = {'R16G16_FLOAT':'<f2','R32G32_FLOAT':'<f4'}[normalize_dxgi_format(decl['format'])]
                    stride=int(decl['stride']); width=np.dtype(dtype).itemsize
                    if stride<2*width or stride%width or path.stat().st_size!=n*stride:
                        raise ValueError('invalid UV stride/count')
                    raw=np.fromfile(path,dtype=dtype).reshape(n,stride//width)[:,:2]
                    if not np.isfinite(raw).all():
                        raise ValueError('non-finite UV0')
                    array=raw.astype('<f4'); arrays.append(array)
                    item.update(valid=True, vertices=n, stride=stride,
                                uv0_sha256=hashlib.sha256(array.tobytes()).hexdigest())
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    item['error']=str(exc)
                entry['uv'].append(item)
            if len(arrays)==2:
                entry['different_uv0_vertices']=int(np.count_nonzero(np.any(arrays[0]!=arrays[1],axis=1)))
                entry['different_referenced_vertices']=int(np.count_nonzero(np.any(arrays[0][np.unique(indices)]!=arrays[1][np.unique(indices)],axis=1)))
            rows.append(entry)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            rows.append({'geometry':binding,'status':'invalid_candidate','error':str(exc)})
    return {'status':'possible_uv_streams_not_runtime_proven','candidates':rows}


def run(root, output):
    import wwmi_draw_resources as reader
    from wwmi_body_discovery import discover_bodies
    root, output=Path(root).resolve(),Path(output).resolve()
    if output.is_relative_to(root):
        raise ValueError('Output must be outside source mod')
    start=time.perf_counter(); output.mkdir(parents=True,exist_ok=False)
    captured=[]; resolver=reader._conditional_variants
    def observe(trace, state, active, proof, *args, **kwargs):
        result=resolver(trace,state,active,proof,*args,**kwargs)
        if result[1]=='runtime_or_unsupported_guard':
            captured.append(probe_non_uv(trace,state,active,proof,resolver))
        return result
    # Scope the instrumentation to this read-only experiment process.
    # Keep this numbered experiment as the pre-D3 diagnostic baseline.
    with patch.object(reader,'_runtime_uv_binding',return_value=None), patch.object(reader,'_conditional_variants',observe):
        inventory,reports=discover_bodies(root,validate=True)
    runtime_draws=[d for body in inventory['bodies'] for d in reports.get(body['id'],{}).get('draws',[])
                   if d.get('conditional_binding',{}).get('reason')=='runtime_or_unsupported_guard']
    if len(runtime_draws)!=len(captured):
        raise ValueError('Probe observations do not match authored runtime draws')
    it=iter(captured); summary=[]
    for body in inventory['bodies']:
        report=reports.get(body['id'])
        if report is None:
            continue
        dead=[]; runtime=[]
        for draw in report['draws']:
            if reader.proven_unreachable(draw):
                dead.append(draw)
            elif draw.get('conditional_binding',{}).get('reason')=='runtime_or_unsupported_guard':
                runtime.append({'draw':draw,'probe':validate_uv_candidates(report,draw,next(it))})
        row={'body':body['ini'],'output_rows':dict(Counter(d['validation'] for d in report['draws'])),
             'proven_unreachable':len(dead), 'runtime_pending':len(runtime),
             'runtime_uv_candidate_rows':sum(len(r['probe']['candidates']) for r in runtime),
             'distinct_valid_uv0_rows':sum(c.get('different_uv0_vertices',0)>0 and all(u['valid'] for u in c['uv']) for r in runtime for c in r['probe']['candidates']),
             'errors':body['errors']}
        summary.append(row)
        (output/(body['id']+'_reachability_uv.json')).write_text(json.dumps({'unreachable':dead,'runtime':runtime},indent=2,ensure_ascii=False),encoding='utf-8')
        print('[104] '+json.dumps(row,ensure_ascii=False),flush=True)
    elapsed=time.perf_counter()-start
    (output/'104_summary.json').write_text(json.dumps({'bodies':summary,'issues':inventory['issues'],'elapsed_seconds':elapsed},indent=2,ensure_ascii=False),encoding='utf-8')
    print(f'[104] Elapsed {elapsed:.3f}s',flush=True)
    print('[Experiment 104 - Conditional Reachability & Runtime UV] completed.',flush=True)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');args=p.parse_args()
    source=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source:p.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    out=Path(target)/'104_conditional_reachability_uv' if target else Path.cwd().parent/'experiment_results'/('104_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source,out)

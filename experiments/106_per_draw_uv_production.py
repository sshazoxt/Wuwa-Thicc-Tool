"""106 — production UV resolution, incomplete bodies remain diagnostics only."""
EXPERIMENT_INFO = {
    'description':'106 - Per-Draw UV Production Integration',
    'objective':'Check the production reader and per-draw UV round-trip without accepting incomplete anatomy.',
    'visual':'Console and JSON evidence', 'batch':True, 'writes':False,
    'parameter_source':'protocol', 'parameters':'Read-only validated subset, no engine execution', 'source_only':True,
}
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import tempfile
import time
import numpy as np


def run(root, output):
    from wwmi_body_discovery import discover_bodies
    from wwmi_draw_resources import proven_unreachable
    from wwmi_geometry import load,named_draws
    from wwmi_draw_uv import write_canonical_uv,read_canonical_uv,viewer_coords
    from wwmi_buffer_install import input_stamps
    from cache_storage import source_scope_key
    root,output=Path(root).resolve(),Path(output).resolve()
    if output.is_relative_to(root): raise ValueError('Output must be outside source mod')
    before=input_stamps([p for p in root.rglob('*') if p.is_file()]); uid=source_scope_key(root)
    output.mkdir(parents=True,exist_ok=False); start=time.perf_counter()
    inv,reports=discover_bodies(root,validate=True); rows=[]
    for body in inv['bodies']:
        report=reports.get(body['id'])
        if report is None: continue
        counts=Counter(d['validation'] for d in report['draws'])
        subset=dict(report,draws=[d for d in report['draws'] if d['validation']=='valid' or proven_unreachable(d)])
        expected=[name for name,d in named_draws(report) if d['validation']=='valid']
        row={'body':body['ini'],'output_rows':dict(counts),'production_errors':body['errors'],
             'status':'diagnostic_subset_only' if body['errors'] else 'resolved_geometry_only'}
        if expected:
            g=load(report['ini'],original=True,report=subset)
            if list(g.draws)!=expected: raise ValueError('Diagnostic subset changed draw identity')
            bank=g.uv_bank
            runtime=[name for name,d in bank.draws.items() if d['runtime_selection_unknown']]
            roundtrip=0
            with tempfile.TemporaryDirectory(prefix='106-',dir=output) as tmp:
                model=Path(tmp);(model/'Meshes').mkdir();g.indices.tofile(model/'Meshes'/'Index.buf')
                write_canonical_uv(g,model)
                if g.texcoords is None:
                    restored=read_canonical_uv(model,g.draws,len(g.positions))
                    if restored.manifest()!=bank.manifest(): raise ValueError('UV manifest changed')
                    for name in runtime:
                        ids=np.unique(g.faces[name]); opts=bank.draws[name]['alternatives']
                        for option in opts:
                            resource=option['resource']
                            if not np.array_equal(bank.coords(name,ids,resource=resource),restored.coords(name,ids,resource=resource)):
                                raise ValueError('UV alternative changed')
                        try: viewer_coords(restored,name,ids)
                        except ValueError: roundtrip+=1
                        else: raise ValueError('Viewer guessed runtime UV')
                elif runtime:
                    raise ValueError('Runtime UV collapsed to a global stream')
            split=g.split(g.positions,g.vectors)
            for path,arr in split.items():
                original=Path(str(path)+'.orig'); original=original if original.is_file() else path
                if arr.tobytes()!=original.read_bytes(): raise ValueError('Physical output differs from original')
            row.update(canonical_draws=len(g.draws),physical_blocks=len(g.origins),vertices=len(g.positions),
                       canonical_indices=len(g.indices),unique_uv_streams=len(bank.streams),runtime_uv_draws=len(runtime),
                       runtime_roundtrip_solid=roundtrip,global_uv=g.texcoords is not None,physical_split_files=len(split),
                       global_bones_verified_referenced=int(g.bone_verified[np.unique(g.indices)].sum()))
            del g,bank,split
        rows.append(row);print('[106] '+json.dumps(row,ensure_ascii=False),flush=True)
    if before!=input_stamps([p for p in root.rglob('*') if p.is_file()]) or uid!=source_scope_key(root):
        raise ValueError('Source mod changed')
    elapsed=time.perf_counter()-start
    (output/'106_summary.json').write_text(json.dumps({'bodies':rows,'source_uid':uid,'source_files_unchanged':len(before),'elapsed_seconds':elapsed},indent=2,ensure_ascii=False),encoding='utf-8')
    print(f'[106] Elapsed {elapsed:.3f}s | source files unchanged={len(before)} | UID={uid}',flush=True)
    print('[Experiment 106 - Per-Draw UV Production Integration] completed.',flush=True)
    return rows

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mod',nargs='?');parser.add_argument('--output');args=parser.parse_args()
    source=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'106_per_draw_uv_production' if target else Path.cwd().parent/'experiment_results'/('106_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source,output)

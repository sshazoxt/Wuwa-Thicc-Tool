"""Run unchanged production Analyze independently on each 101 canonical candidate."""
EXPERIMENT_INFO = {
    'description': '102 - Universal Detector Compatibility',
    'objective': 'Consume experiment 101 canonical bodies independently; test existing detectors and numerical anatomy without modifying production.',
    'visual': 'Console, per-body analysis JSON, validated context NPZ, summary JSON',
    'batch': True, 'writes': False, 'parameter_source': 'protocol',
    'parameters': 'Production/Fast, forced detection, fresh automatic suggestions, no morphology.',
    'source_only': True,
}
import argparse
import contextlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import traceback
from collections import Counter


def write_json(path, value):
    from detection_cache import plain
    path.write_text(json.dumps(plain(value), ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def discovery(source, base, explicit=None):
    inventory = Path(explicit).resolve() if explicit else base / '101_discovery' / '101_inventory.json'
    if not inventory.is_file():
        if explicit:
            raise FileNotFoundError(inventory)
        script = Path(__file__).with_name('101_universal_resource_discovery.py')
        spec = importlib.util.spec_from_file_location('experiment_101', script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        print('[102] No 101 inventory in this run; executing unchanged 101 discovery.', flush=True)
        module.run(source, inventory.parent)
    else:
        print('[102] Reusing existing 101 inventory: '+str(inventory), flush=True)
    data = json.loads(inventory.read_text(encoding='utf-8'))
    if Path(data['source']).resolve() != source:
        raise ValueError('101 inventory belongs to another source mod')
    if not isinstance(data['bodies'], list):
        raise ValueError('Invalid 101 candidate inventory')
    ids = [b['id'] for b in data['bodies']]
    if len(set(ids)) != len(ids) or any(not re.fullmatch(r'body_\d+', k) for k in ids):
        raise ValueError('Invalid or duplicate candidate IDs')
    return inventory, data


def analyze_body(body, inventory, destination, source):
    import numpy as np
    import cache_storage as storage
    import experiment_cache as ec
    import detection_cache as dc
    import morphology_context as mc
    import thicc_edit as te
    from analysis_context import AnalysisOptions
    row = {k: body.get(k) for k in ('id','ini','namespace','object_hash','vertices','detector_input')}
    row['expected_draws'] = len(body.get('draws', []))
    row.update(status='not_ready', context_validated=False)
    if body.get('detector_input') not in ('verified_canonical','local_only_canonical'):
        row['warnings'] = body.get('errors', []) or ['101 did not provide a safe canonical detector input']
        return row
    canonical = inventory.parent / body['id']
    dest = destination / body['id']; dest.mkdir()
    begin = time.perf_counter()
    old_root = storage.CACHE_ROOT
    try:
        # Disposable copy: the 101 artifacts and real mod remain read-only.
        with tempfile.TemporaryDirectory(prefix='102-private-', dir=dest) as tmp:
            model = storage.mark_private(Path(tmp)/'model')
            mesh = model/'Meshes'; mesh.mkdir()
            filenames = ['Position.buf','Vector.buf','Index.buf','Blend.buf','TexCoord.buf']
            if body['detector_input']=='verified_canonical': filenames.append('BlendRemapVertexVG.buf')
            for name in filenames:
                shutil.copy2(canonical/'Meshes'/name, mesh/name)
            shutil.copy2(canonical/'mod.ini', model/'mod.ini')
            draws = te.parse_draws(str(model/'mod.ini'))
            if draws != {k:tuple(v) for k,v in body['draw_ranges'].items()}:
                raise ValueError('Canonical draw ranges no longer match 101 inventory')
            N = (mesh/'Position.buf').stat().st_size//12
            if N != body['vertices'] or (mesh/'Position.buf').stat().st_size != N*12:
                raise ValueError('Canonical position count mismatch')
            # Opt into the existing experimental context mechanism, but redirect
            # its root to this disposable model's output, never production cache.
            storage.CACHE_ROOT = Path(tmp)/'isolated_cache'
            opts = AnalysisOptions(debug=False,detection_mode='fast',analysis_profile='production')
            storage.write_section(model,'thicc.json',{})
            with ec.activate(model, source=source/body['ini']):
                result = dc.diagnose(model,te.run,te.find_ini,force=True,automatic_proposal=False,options=opts)
                if not isinstance(result,dict): raise ValueError('Analyze returned no diagnostic dictionary')
                row.update(ready=bool(result.get('ready')), skeleton_status=result.get('skeleton_status'), stickman=bool(result.get('stickman')), central_axis_available=bool(result.get('central_axis_available')), central_axis_stickman_complete=bool(result.get('central_axis_stickman_complete')), warnings=result.get('warnings',[]), detector_cacheable=bool(dc.CACHEABLE), analyzed_draws=len(result.get('parts',[])), roles=dict(Counter(p[1] for p in result.get('parts',[]))), automatic_roles=dict(Counter(v.get('role','unknown') for v in result.get('role_evidence',{}).values())), anatomy=result.get('cfg',{}).get('anatomy',[]))
                row['missing_draws']=sorted(set(draws)-{p[0] for p in result.get('parts',[])})
                row['unexpected_draws']=sorted({p[0] for p in result.get('parts',[])}-set(draws))
                # Export diagnostic metadata, without a stale disposable path.
                result['ini']=body['ini']
                write_json(dest/'102_analysis.json',result)
                manifests=list(storage.CACHE_ROOT.rglob('cache.json'))
                for manifest in manifests:
                    data=json.loads(manifest.read_text(encoding='utf-8'))
                    record=data.get(mc.FIELD)
                    if not record: continue
                    restored=mc.load(model,record['key'],N)
                    if restored is None: raise ValueError('Produced numerical context failed its production loader')
                    sidecar=manifest.parent/record['file']
                    shutil.copy2(sidecar,dest/'102_context.npz')
                    export=dict(record); export['file']='102_context.npz'
                    export['integrity']=mc._seal(export)
                    write_json(dest/'102_context.json',export)
                    row['context_validated']=True
                    row['context_parts']=len(restored['names'])
                    break
                row['status']='ready' if row['ready'] and row['context_validated'] and row['detector_cacheable'] and not row['missing_draws'] and not row['unexpected_draws'] else 'review'
    except Exception as exc:
        row['status']='error'; row['error']=repr(exc)
        (dest/'102_error.txt').write_text(traceback.format_exc(),encoding='utf-8')
        traceback.print_exc()
    finally:
        storage.CACHE_ROOT=old_root
        row['seconds']=round(time.perf_counter()-begin,3)
    return row


def run(source, base, existing=None):
    source=Path(source).resolve(); base=Path(base).resolve()
    if base==source or base.is_relative_to(source): raise ValueError('Output must be outside source mod')
    base.mkdir(parents=True,exist_ok=True)
    inventory,data=discovery(source,base,existing)
    out=base/'102_detector_compatibility'; out.mkdir(exist_ok=False)
    rows=[]; start=time.perf_counter()
    for body in data['bodies']:
        print(f"\n===== [102] {body['id']} | {body['ini']} | {body['object_hash']} =====",flush=True)
        row=analyze_body(body,inventory,out,source); rows.append(row)
        print(f"[102] {row['id']} | {row['status']} | draws={row.get('analyzed_draws',0)}/{row['expected_draws']} | skeleton={row.get('skeleton_status')} | context={row['context_validated']} | {row.get('seconds',0):.3f}s | warnings={row.get('warnings',[])}",flush=True)
        write_json(out/'102_summary.json',{'source':str(source),'inventory':str(inventory),'bodies':rows,'discovery_issues':data.get('issues',[]),'status_counts':dict(Counter(r['status'] for r in rows)),'seconds':time.perf_counter()-start})
    print('[102] Summary: '+str(dict(Counter(r['status'] for r in rows))),flush=True)
    print('[Experiment 102 - Universal Detector Compatibility] completed.',flush=True)
    return rows


if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('mod',nargs='?'); p.add_argument('--output'); p.add_argument('--inventory',help='Explicit existing 101_inventory.json; must belong to selected source')
    a=p.parse_args(); source=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: p.error('Select a mod or provide its path')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT') or str(Path.cwd().parent/'experiment_results'/('102_'+time.strftime('%Y%m%d_%H%M%S')))
    run(source,target,a.inventory)

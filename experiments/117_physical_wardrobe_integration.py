"""117 — read-only integration smoke test of the production Wardrobe model."""
EXPERIMENT_INFO = {
    'description': '117 - 02L-B Physical Wardrobe Integration',
    'objective': 'Verify overview, alternatives, folders and island selection before Analyze',
    'visual': 'JSON and console; native GUI is tested separately',
    'batch': True, 'writes': False, 'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'One production physical inventory; Current; no classification',
}
import argparse
import json
import os
from pathlib import Path
import time

from physical_inventory import load_physical_inventory
from physical_wardrobe import PhysicalWardrobe, OVERVIEW


def run(root,output):
    root=Path(root).resolve(strict=True); output=Path(output).resolve()
    if output.is_relative_to(root): raise ValueError('Output must be outside source mod')
    started=time.perf_counter(); inv=load_physical_inventory(root); scanned=time.perf_counter()
    view=PhysicalWardrobe(inv); initial_scope=view.scope; folders=[]; samples=[]
    for folder in view.folders:
        view.set_scope(folder)
        rows=list(view.rows()); request=view.requests((OVERVIEW,))
        assert len({view.records[h]['index'] for h,_ in request[0]})==len(request[0])
        meshes,clouds=view.scene(request)
        assert len(meshes)==len(request[0]) and not clouds
        for (h,_),(_,p,t,ids) in zip(request[0],meshes):
            m=view.records[h]['metrics']
            assert len(p)==len(ids)==m['referenced_nondegenerate_vertices']
            assert len(t)==m['nondegenerate_triangles']
        folders.append({'folder':folder,'initial_rows':len(rows),'overview_meshes':len(meshes),
                        'index_groups':view.counts()[0],'point_candidates':view.counts()[2],
                        'overview_hypotheses':[h for h,_ in request[0]],
                        'provisional_preview_hypotheses':[view.previews[k] for k,(g,_,p) in view.groups.items() if g['named_index'] and k in view.previews and p!=view.previews[k] and view.in_scope(g['index'])]})
        del meshes,clouds
        # A representative from one group per folder, including ambiguous groups
        # without an overview preference. This is an inspection, not acceptance.
        key=next((k for k,(g,_,_) in view.groups.items() if view.in_scope(g['index'])),None)
        if key is None:
            path=next((p for p in view.clouds if view.in_scope(p)),None)
            if path is not None:
                m,c=view.scene(view.requests((view.cloud_key(path),)))
                assert not m and len(c)==1 and len(c[0][1])==view.clouds[path]['vertices_if_xyz']
                samples.append({'folder':folder,'point_candidate':path,'vertices':len(c[0][1])})
            continue
        g,candidates,preferred=view.groups[key]; h=view.previews.get(key) or candidates[0]
        if len(candidates)>1:
            view.toggle_expanded(key)
            if view.expand_request(view.hypothesis_key(h)) is not None:
                view.toggle_expanded(view.hypothesis_key(h),inv.islands(h))
            try: view.requests(tuple(view.hypothesis_key(x) for x in candidates[:2]))
            except ValueError: pass
            else: raise AssertionError('Conflicting layouts were not rejected')
        else: view.toggle_expanded(key,inv.islands(h))
        island=next(r for r in view.rows() if r.key.startswith('@physical:island:'+h+':'))
        m,c=view.scene(view.requests((island.key,)))
        assert len(m)==1 and not c and len(m[0][1])==island.vertices
        samples.append({'folder':folder,'hypothesis':h,'island':island.key,'vertices':len(m[0][1]),'triangles':len(m[0][2]),'alternatives':len(candidates)})
    summary={'source':str(root),'initial_folder':initial_scope,'folders':len(folders),'index_groups':len(view.groups),
             'viable_hypotheses':len(view.records),'overview_meshes_by_folder_sum':sum(r['overview_meshes'] for r in folders),
             'selection_samples':len(samples),'scan_seconds':scanned-started,'presentation_and_query_seconds':time.perf_counter()-scanned,
             'total_seconds':time.perf_counter()-started,'inventory_verification':inv.summary['verification'],
             'ini_parsed':False,'classification_executed':False,'anatomy_published':False,'source_writes':False,'native_gui_executed':False}
    output.mkdir(parents=True,exist_ok=False)
    for name,data in [('summary',summary),('presentation',{'folders':folders,'samples':samples})]:
        (output/f'117_{name}.json').write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('[117] '+json.dumps(summary,ensure_ascii=False),flush=True)
    print('[Experiment 117 - 02L-B Physical Wardrobe Integration] completed.',flush=True)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('mod',nargs='?'); parser.add_argument('--output')
    args=parser.parse_args()
    root=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root: parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'117_physical_wardrobe_integration' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('117_'+time.strftime('%Y%m%d_%H%M%S'))
    run(root,output)

"""110 — physical inventory without anatomical preparation or cache publication."""
EXPERIMENT_INFO = {
    'description':'110 - Independent Wardrobe & Viewer',
    'objective':'Verify local solid meshes and independent manual drafts.',
    'visual':'Console and JSON inventory', 'batch':True, 'writes':False,
    'parameter_source':'protocol', 'parameters':'Current positions, solid local meshes and isolated draft, no detector/engine', 'source_only':True,
}
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time


def run(root, output):
    from wwmi_body_discovery import discover_bodies
    from wardrobe_geometry import open_wardrobe
    from wwmi_ini import FULL_BODY
    import numpy as np
    from wwmi_buffer_install import input_stamps
    from cache_storage import source_scope_key
    root,output=Path(root).resolve(),Path(output).resolve()
    if output.is_relative_to(root): raise ValueError('Output must be outside source mod')
    before=input_stamps([p for p in root.rglob('*') if p.is_file()]); uid=source_scope_key(root)
    output.mkdir(parents=True,exist_ok=False); start=time.perf_counter()
    inv,reports=discover_bodies(root,validate=False); results=[]; inventory=[]
    for body in inv['bodies']:
        if body['id'] not in reports: continue
        t=time.perf_counter(); session=open_wardrobe(root,body['body_key']); view=session.inventory
        meshes=session.meshes((FULL_BODY,))
        count=sum(m[2].size for m in meshes)
        assert count==len(view.indices)
        for name,p,tri,ids in meshes:
            assert np.array_equal(p,view.positions[ids]) and tri.min()>=0 and tri.max()<len(p)
        names=tuple(view.draws); unavailable=[n for n in session.records if not session.editable(n)]
        session.assign(names[:1]+tuple(unavailable),'skin'); session.include(names[:1]+tuple(unavailable),True)
        assert len(session.roles)==len(names[:1])==len(session.anatomy)
        assert not session.meshes(unavailable)
        if names:
            n,p,tri,ids=session.meshes(names[:1])[0]
            assert np.array_equal(ids[tri],view.faces[n])
        saved=session.draft(); session.save(output/'isolated_drafts'); session.clear()
        assert session.load(output/'isolated_drafts') and session.draft()==saved
        counts=Counter(r['geometry_status'] for r in view.records)
        row={'body':view.ini, 'inventory_records':len(view.records), 'geometry_status':dict(counts),
             'local_draws':len(view.draws),'physical_blocks':len(view.blocks),'vertices':len(view.positions),
             'indices':len(view.indices),'vector_unavailable':sum(r['geometry_status']=='available' and not r['vector_available'] for r in view.records),
             'unassigned_position_candidates':len(view.unassigned_position_resources),
             'preparation_errors':list(view.preparation_errors),'anatomy_published':False,
             'solid_meshes':len(meshes),'draft_roundtrip':True,'unavailable_editable':0,
             'elapsed_seconds':round(time.perf_counter()-t,3)}
        inventory.append({'body':view.ini,'records':view.records,'unassigned_position_resources':view.unassigned_position_resources})
        results.append(row); print('[110] '+json.dumps(row,ensure_ascii=False),flush=True)
        del view,session,meshes
    if before!=input_stamps([p for p in root.rglob('*') if p.is_file()]) or uid!=source_scope_key(root):
        raise ValueError('Source mod changed')
    elapsed=time.perf_counter()-start
    (output/'110_inventory.json').write_text(json.dumps(inventory,indent=2,ensure_ascii=False),encoding='utf-8')
    (output/'110_summary.json').write_text(json.dumps({'bodies':results,'source_uid':uid,'source_files_unchanged':len(before),'elapsed_seconds':elapsed},indent=2,ensure_ascii=False),encoding='utf-8')
    print(f'[110] Elapsed {elapsed:.3f}s | source files unchanged={len(before)} | UID={uid}',flush=True)
    print('[Experiment 110 - Independent Wardrobe & Viewer] completed.',flush=True)
    return results

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mod',nargs='?');parser.add_argument('--output');args=parser.parse_args()
    source=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not source: parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'110_independent_wardrobe' if target else Path.cwd().parent/'experiment_results'/('110_'+time.strftime('%Y%m%d_%H%M%S'))
    run(source,output)

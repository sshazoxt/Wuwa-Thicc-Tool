"""113 — data-path validation for progressive Wardrobe (no renderer)."""
EXPERIMENT_INFO = {
    'description':'113 - Progressive Wardrobe & Manual Selection (data)',
    'objective':'Verify inspection selection, reversible compaction, cache reuse and isolated manual drafts without INI',
    'visual':'Console, JSON, NPZ; no GUI', 'batch':True,'writes':False,
    'parameter_source':'protocol','source_only':True,
    'parameters':'Bounded sample of named index groups; no anatomy publication',
}
import argparse
import json
import os
from pathlib import Path
import time
import numpy as np
from _progressive_wardrobe import Session, Cancelled
from threading import Event

def run(root,output):
    start=time.perf_counter(); s=Session(root,output); ready=time.perf_counter(); checked=[]
    # One preferred/first viable candidate from each named group, bounded. This
    # is a test selection, never a real anatomical decision or format inference.
    for g in [g for g in s.groups if g['named_index']][:16]:
        viable=[h for h in g['hypotheses'] if h in s.viable]
        if not viable:continue
        h=g['preferred_hypothesis'] or viable[0]; t=time.perf_counter()
        islands=s.islands(h); ids=(islands[0][0],)
        data=s.mesh(h,ids); cold=time.perf_counter()-t
        t=time.perf_counter(); warm_data=s.mesh(h,ids); warm=time.perf_counter()-t
        assert data is warm_data or all(np.array_equal(a,b) for a,b in zip(data,warm_data))
        assert len(data[0])==islands[0][1] and len(data[1])==islands[0][2]
        s.confirm(h); s.assign(h,ids,role='skin',anatomy=True)
        checked.append({'index':g['index'],'hypothesis':h,'status':g['status'],'island':ids[0],'cold_seconds':cold,'warm_seconds':warm,'vertices':len(data[0]),'triangles':len(data[1])})
    e=Event(); e.set()
    try:s.render_data([],e)
    except Cancelled:pass
    else:raise AssertionError('Cancelled request was not rejected')
    d=s.save(); end=time.perf_counter()
    report={'inspection_only':True,'test_assignments_not_user_roles':True,'ini_parsed':False,'anatomy_published':False,
            'groups':len(s.groups),'viable_hypotheses':len(s.viable),'cloud_candidates':len(s.point_paths),
            'tested_named_groups':len(checked),'named_group_limit':16,'selections':checked,
            'cache_hits':s.cache_hits,'compactions':s.compactions,'cache_bytes':s.cache_bytes,
            'verification':d['verification'],'conflicts':d['conflicts'],'inventory_seconds':ready-start,'total_seconds':end-start}
    s._write('113_summary.json',report)
    print('[113] '+json.dumps({k:v for k,v in report.items() if k!='selections'},ensure_ascii=False),flush=True)
    if not d['verification']['passed']:raise RuntimeError('Source changed')
    print('[Experiment 113 - Progressive Wardrobe & Manual Selection (data)] completed.',flush=True)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mod',nargs='?');p.add_argument('--output');a=p.parse_args()
    root=a.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:p.error('Select a mod first')
    target=a.output or os.environ.get('THICC_EXPERIMENT_OUTPUT') or str(Path(__file__).resolve().parents[1]/'experiment_results'/('113_'+time.strftime('%Y%m%d_%H%M%S')))
    run(root,Path(target)/'113_progressive_wardrobe')

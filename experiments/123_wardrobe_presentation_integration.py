"""123 — verify the clean user-facing projection and conservative draft defaults."""
EXPERIMENT_INFO = {
    'description': '123 - 02L-G Wardrobe Presentation & Geometry Cleanup',
    'objective': 'Verify flat named components, virtual Full Body, body isolation, exact local geometry and manual draft defaults without publication',
    'visual': 'JSON and console; Windows GUI tested separately',
    'batch': True, 'writes': False, 'parameter_source': 'protocol', 'source_only': True,
    'parameters': 'Read-only Current inventory and INI overlay; a synthetic single Skin selection tests draft mechanics, not anatomical recognition',
}
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import time
from physical_inventory import load_physical_inventory
from physical_ini_enrichment import IniEnrichment, LocalSource
from physical_wardrobe import PhysicalWardrobe, OVERVIEW


def inspect_view(view):
    rows=list(view.wardrobe_rows())
    assert rows[0].key==OVERVIEW and rows[0].name=='Full Body' and rows[0].state=='Virtual'
    assert all(not r.expandable and r.depth==0 for r in rows)
    assert not any(r.key.startswith(('@physical:mesh:','@physical:island:','@physical:authored-')) for r in rows)
    assert not any(view._auxiliary(view.groups[r.key][0]['index']) for r in rows if r.key in view.groups)
    assert not any(view._auxiliary(r.key[len('@physical:points:'):]) for r in rows if r.key.startswith('@physical:points:'))
    draws=view._wardrobe_draws();expected={view.draw_key(d['id']) for d in draws}
    assert {r.key for r in rows if r.key.startswith('@physical:draw:')}==expected
    request=view.wardrobe_requests((OVERVIEW,))
    assert OVERVIEW not in dict(request[0])
    begun=time.perf_counter();meshes,clouds=view.scene(request);seconds=time.perf_counter()-begun
    ranges={d['inspection_range_id'] for d in draws if view._renderable(d)}
    actual={view.enrichment.draws[k[len('@physical:draw:'):]]['inspection_range_id'] for k,_ in request[0] if k in expected}
    assert actual==ranges
    result=dict(visible_rows=len(rows),named_components=len(expected),local_components=sum(view._renderable(d) for d in draws),
                names=[r.name for r in rows],virtual_rows=1,physical_fallback_rows=len(rows)-1-len(expected),
                full_body_meshes=len(meshes),full_body_triangles=sum(len(m[2]) for m in meshes),
                point_clouds=len(clouds),full_body_seconds=seconds,manual_draft='not_attempted')
    # Never run automatic detection to test user-facing defaults. One eligible
    # named part merely exercises draft mechanics; role is not ground truth.
    if draws and view.authored_body is not None:
        candidate=next((d for d in draws if d['component']>=3 and view._renderable(d)),None)
        if candidate is not None:
            try:
                view.assign_manual([OVERVIEW,view.draw_key(candidate['id'])],'skin')
                cfg=view.manual_request()
                assert set(cfg.names)=={d['name'] for d in draws}
                assert OVERVIEW not in cfg.names and OVERVIEW not in view.manual_roles
                assert cfg.cfg['skin']==[candidate['name']]
                assert set(cfg.cfg['anatomy'])=={d['name'] for d in draws if d['component']==2 or d is candidate}
                result.update(manual_draft='completed_defaults_only',default_frozen=len(cfg.default_roles),default_anatomy=len(cfg.default_anatomy))
            except (ValueError,OSError) as exc:
                result.update(manual_draft='blocked',reason=str(exc))
            finally:view.clear_manual()
    return result


def run(root,output):
    root=Path(root).resolve(strict=True);output=Path(output).resolve()
    if output.is_relative_to(root):raise ValueError('Output must be outside source mod')
    started=time.perf_counter();inv=load_physical_inventory(root);view=PhysicalWardrobe(inv)
    physical=(inv.resources,inv.positions,inv.groups,inv.records)
    initial=inspect_view(view)
    e=IniEnrichment(inv);view.adopt_enrichment(e);view.select_initial_body()
    before=e.report();bodies=[]
    for body in e.bodies:
        view.set_authored_body(body['body_key'])
        row=inspect_view(view);row.update(body_key=body['body_key'],ini=body['ini']);bodies.append(row)
    if not e.bodies:bodies.append(dict(inspect_view(view),body_key=None,ini=None))
    assert physical==(inv.resources,inv.positions,inv.groups,inv.records) and before==e.report()
    check=LocalSource(inv);check.hashes.update(check.known);check.hashes.update(e._src.hashes);verification=check.verify()
    summary=dict(source=str(root),initial=initial,bodies=len(e.bodies),body_results=bodies,
                 original_authored_records=len(e.draws),named_components=sum(b['named_components'] for b in bodies),
                 manual_drafts=dict(Counter(b['manual_draft'] for b in bodies)),source_verification=verification,
                 native_gui_executed=False,anatomy_published=False,classification_executed=False,runtime_certified=False,
                 source_writes=False,total_seconds=time.perf_counter()-started)
    output.mkdir(parents=True,exist_ok=False)
    (output/'123_summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
    print('[123] %d bodies | %d named components | %d retained authored records | %.3f s'%(summary['bodies'],summary['named_components'],len(e.draws),summary['total_seconds']),flush=True)
    print('[Experiment 123 - 02L-G Wardrobe Presentation & Geometry Cleanup] completed.',flush=True)
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('mod',nargs='?');parser.add_argument('--output')
    args=parser.parse_args();root=args.mod or os.environ.get('THICC_EXPERIMENT_SOURCE_MOD') or os.environ.get('THICC_MOD_DIR')
    if not root:parser.error('Select a mod or provide its path')
    target=args.output or os.environ.get('THICC_EXPERIMENT_OUTPUT')
    output=Path(target)/'123_wardrobe_presentation_integration' if target else Path(__file__).resolve().parents[1]/'experiment_results'/('123_'+time.strftime('%Y%m%d_%H%M%S'))
    run(root,output)

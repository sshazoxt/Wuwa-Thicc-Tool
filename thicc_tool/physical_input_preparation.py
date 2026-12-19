"""02L-D: on-demand, private canonical input from an existing INI overlay.

This boundary prepares geometry for a future Detection caller. A pass is not
an accepted context, runtime certification, an export authorization, or a role
assignment. It does not scan the mod again, invoke Analyze or classify parts.
"""
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import tempfile
import time
import numpy as np

from physical_ini_enrichment import IniEnrichment, LocalSource
from physical_input_validation import (Blocked, inspect_draw, project_report,
    global_namespace_declared, physical_mapping, verify_direct_remap_roundtrip,
    validate_input)
from physical_mesh_association import BudgetError


def _source_dependencies(src,report):
    """Seal all existing loader dependencies and the absence of new backups.

    Includes and environment are already interpreted in the 02L-C descriptor.
    The current-to-original distinction is handled by the existing exporter.
    """
    from wwmi_draw_resources import report_buffer_paths
    paths=set(report_buffer_paths(report)) | {Path(report['ini'])}
    paths.update(Path(p) for p in report.get('included_files',[]))
    # The previous experiment seals all local INIs, including namespace files.
    paths.update(src.root/rel for rel,e in src.entries.items()
                 if e['kind']=='file' and Path(rel).suffix.casefold()=='.ini')
    absent=[]
    for p in sorted(paths):
        p=src.path(p);src.digest(p)
        # Exporter may read .orig rather than Current. An unexpected new backup
        # invalidates this inventory instead of silently changing the input.
        backup=Path(str(p)+'.orig');rel=backup.relative_to(src.root).as_posix()
        if rel in src.entries:src.digest(backup)
        elif backup.exists() or backup.is_symlink():raise Blocked('Original backup appeared after inventory: '+rel)
        else:absent.append(backup)
    return absent


def _verify(src,absent):
    result=src.verify()
    if not result['passed']:raise Blocked('Source verification failed')
    if any(p.exists() or p.is_symlink() for p in absent):raise Blocked('Original backup appeared during preparation')
    return result


def validate_canonical_files(model):
    """Use the exact 115 input checks with the conventional canonical parser.

    Unlike a diagnose/load_input call, this cannot consult saved settings,
    generate context keys or run analysis. The exporter already checks its
    draw and bone-loader round trip; check the actual produced bytes again.
    """
    from wwmi_ini import parse_draws
    mesh=Path(model)/'Meshes';pos=np.fromfile(mesh/'Position.buf','<f4').reshape(-1,3)
    indices=np.fromfile(mesh/'Index.buf','<u4');comps={};meta={}
    draws=parse_draws(str(Path(model)/'mod.ini'),comps,meta)
    if not draws or not len(pos):raise Blocked('No canonical geometry')
    faces={}
    for name,(start,count) in draws.items():
        fields=meta[name]['draw'].split(',');base=int(fields[2]) if len(fields)>2 else 0
        if start<0 or count<=0 or count%3 or start+count>len(indices):raise Blocked('Invalid canonical index range: '+name)
        t=indices[start:start+count].astype(np.int64)+base
        if base!=0 or t.min()<0 or t.max()>=len(pos):raise Blocked('Invalid canonical vertex address: '+name)
        faces[name]=t.reshape(-1,3)
    return validate_input(dict(M=str(mesh),N=len(pos),P0=pos,COMP=comps,DRAWS=draws,
        faces=faces,verts=lambda name:np.unique(faces[name])))


@contextmanager
def prepare_body(enrichment,body_key,*,workspace=None):
    """Yield a diagnostic result and, only on pass, a disposable model path.

    The caller must consume the model inside this context. A blocked result
    retains evidence and no model. No body is selected by ordinal or guessed.
    Existing physical and authored views remain unchanged. No permanent cache.
    """
    from wwmi_geometry import named_draws
    from wwmi_body_input import export_body
    from cache_storage import mark_private
    if not isinstance(enrichment,IniEnrichment):raise TypeError('Expected the existing INI enrichment')
    root=Path(enrichment.source).resolve();start=time.perf_counter()
    if workspace is not None:
        workspace=Path(workspace).resolve()
        if workspace.is_relative_to(root):raise ValueError('Preparation workspace must be outside source mod')
        if not workspace.is_dir():raise ValueError('Preparation workspace must exist')
    bodies=[b for b in enrichment.bodies if b['body_key']==body_key]
    if len(bodies)!=1:raise ValueError('Unknown or ambiguous body key')
    body=deepcopy(bodies[0]);rows=[deepcopy(r) for r in enrichment.draws.values() if r['body_key']==body_key and r['status']!='unreachable']
    result={'body_id':body['id'],'body_key':body_key,'ini':body['ini'],'preparation_status':'blocked',
            'inspection_draws':len(rows),'classification_executed':False,'anatomy_published':False,
            'runtime_certified':False,'source_writes':False,'model':None,'evidence':[]}
    src=LocalSource(enrichment.inventory)
    # Seal the exact earlier INI/geometry evidence. No report is interpreted a
    # second time. Never reuse arrays cached by the Viewer or another body.
    src.hashes.update(enrichment._src.hashes)
    absent=[]
    try:
        # Even the default OS temp folder must not be inside the selected mod.
        temp_root=Path(workspace or tempfile.gettempdir()).resolve()
        if temp_root.is_relative_to(root):raise ValueError('Temporary preparation folder inside source')
        with tempfile.TemporaryDirectory(prefix='thicc-02ld-',dir=temp_root) as temp:
            model=Path(temp)/'model'
            try:
                _verify(src,absent)
                if any(e['kind']=='link' for e in src.entries.values()):raise Blocked('Linked resources not supported in independent preparation')
                if body.get('errors'):raise Blocked('Authored body has unresolved report errors: '+'; '.join(body['errors']))
                if not rows:raise Blocked('No named geometry for body')
                report=enrichment.preparation_report(body_key)
                if report.get('preparation_metadata_error'):raise Blocked(report['preparation_metadata_error'])
                if any(x['kind'] in ('include','recursive_include') for x in enrichment.blocked_references):raise Blocked('Unresolved include; source draw inventory may be incomplete')
                named=dict(named_draws(report));ranges=enrichment.ranges
                if list(named)!=[r['name'] for r in rows]:raise Blocked('Draw inventory differs from authored overlay')
                for row in rows:
                    try:e=inspect_draw(src,report,named[row['name']],row,ranges)
                    except (ValueError,OSError,BudgetError) as exc:
                        e={'name':row['name'],'body_key':body_key,'range_id':row['inspection_range_id'],
                           'status':'blocked','blockers':['dependency_read_or_budget_failure'],'reason':str(exc)}
                    result['evidence'].append(e)
                ev=result['evidence'];result['dependency_status_counts']=dict(Counter(e['status'] for e in ev))
                result['dependency_blocker_counts']=dict(Counter(k for e in ev for k in e['blockers']))
                if any(e['status']=='blocked' for e in ev):raise Blocked('Required dependencies remain unverified; see per-draw evidence')
                absent=_source_dependencies(src,report)
                projected=project_report(report,rows,ev)
                count=sum(e['status']=='offline_projection_candidate' for e in ev)
                result['projected_draws']=count
                body['draws']=deepcopy(rows)
                # Existing canonical writer is unchanged; projection is private.
                body=export_body(root,body,projected,model)
                result['detector_input']=body.get('detector_input')
                result['bone_namespace']={k:body.get(k) for k in ('global_bones_verified','local_bones_verified','local_conflict')}
                if body.get('local_conflict'):raise Blocked('Conflicting local bone weights or namespaces')
                if body.get('detector_input')=='local_only_canonical' and global_namespace_declared(report):raise Blocked('Declared global namespace not verified; no legacy fallback')
                if body.get('detector_input') not in ('verified_canonical','local_only_canonical'):raise Blocked('Canonical namespace not verified')
                result['mapping']=physical_mapping(src,projected,rows,ranges,model)
                result['direct_remap_roundtrip_draws']=verify_direct_remap_roundtrip(src,model,result['mapping'],rows,ranges,ev)
                result['canonical_input_validation']=validate_canonical_files(model)
                result['source_verification']=_verify(src,absent)
                mark_private(model)
                result.update(preparation_status='pass',preparation_route='independent_offline_projection' if count else 'existing_adapter',body=body,model=model)
            except (ValueError,OSError,BudgetError,SystemExit) as exc:
                result.update(reason=str(exc),error_type=type(exc).__name__)
                # A blocked or partially written replica cannot be consumed.
                result['model']=None
                try:result['source_verification']=_verify(src,absent)
                except (ValueError,OSError,BudgetError) as failure:
                    result['source_verification']={'passed':False,'reason':str(failure)}
            result['body_seconds']=time.perf_counter()-start
            # Release scratch arrays before the consumer executes; model is
            # valid only for the lifetime of this context manager.
            src.cache.clear();src.bytes=0
            yield result
    finally:
        src.cache.clear()

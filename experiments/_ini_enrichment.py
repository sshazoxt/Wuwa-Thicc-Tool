"""114: experimental overlay of authored draw addresses on the 113 session.
No production publication, no runtime execution, no changes to inspection roles.
Single-process synchronous discovery; scoped reader guards only in this experiment.
"""
from collections import Counter, defaultdict, OrderedDict
from contextlib import ExitStack
import hashlib
import os
from pathlib import Path
import time
from unittest.mock import patch
import numpy as np
from _physical_buffer_discovery import open_checked, full_digest
from _physical_mesh_association import MAX_FILE_BYTES, MAX_VERTICES, MAX_TRIANGLES, CHUNK, BudgetError
from _progressive_wardrobe import Session

ARRAY_BUDGET = 128 * 1024**2
TOTAL_TRIANGLE_BUDGET = 60_000_000

class LocalSource:
    """Stable local manifest + extra digests for inputs newly read by INI phase."""
    def __init__(self, session):
        self.s=session; self.root=session.root; self.extra={}; self.blocked=[]
        self.cache=OrderedDict(); self.bytes=0; self.loads=0; self.hits=0
        self.manifest_case=defaultdict(list)
        if os.name=='nt':
            for rel in session.initial:self.manifest_case[rel.casefold()].append(rel)
    def manifest_name(self,rel):
        if rel in self.s.initial:return rel
        candidates=self.manifest_case.get(rel.casefold(),[]) if os.name=='nt' else []
        return candidates[0] if len(candidates)==1 else rel
    def path(self, path, kind='file'):
        # Lexical normalization permits legitimate ../Shared within the mod.
        p=Path(os.path.abspath(path)); rel=self.manifest_name(p.relative_to(self.root).as_posix()); p=self.root/rel
        if kind=='directory' and p==self.root:return p
        if self.s.initial.get(rel,{}).get('kind')!=kind or p.resolve()!=p:
            raise ValueError('Not a local manifest '+kind+': '+str(p))
        if kind=='file':
            with open_checked(self.root,rel,self.s.initial[rel]['stamp']):pass
        return p
    def digest(self,path):
        p=self.path(path); rel=p.relative_to(self.root).as_posix(); known=self.s.rows[rel]['sha256']
        if known:return known
        if rel not in self.extra:
            with open_checked(self.root,rel,self.s.initial[rel]['stamp']) as f:
                self.extra[rel],_=full_digest(f,self.s.initial[rel]['stamp'])
        return self.extra[rel]
    def array(self,rel,dtype):
        p=self.path(self.root/rel)
        # Use the validated manifest spelling for cache, stamps and reads.
        # Native Windows separators/case and normalized aliases are not keys.
        rel=p.relative_to(self.root).as_posix(); key=(rel,dtype)
        if key in self.cache:
            self.hits+=1; self.cache.move_to_end(key); return self.cache[key]
        stamp=self.s.initial[rel]['stamp']; size=stamp[0]
        if size>MAX_FILE_BYTES:raise BudgetError('declared_file_byte_budget')
        if not size or size%np.dtype(dtype).itemsize:raise ValueError('Invalid declared buffer byte size')
        with open_checked(self.root,rel,stamp) as f:raw=f.read()
        digest=hashlib.sha256(raw).hexdigest()
        if len(raw)!=size or digest!=self.digest(p):raise OSError('Source content changed: '+rel)
        arr=np.frombuffer(raw,dtype=dtype); self.loads+=1
        while self.cache and self.bytes+arr.nbytes>ARRAY_BUDGET:
            self.bytes-=self.cache.popitem(last=False)[1].nbytes
        if arr.nbytes<=ARRAY_BUDGET:self.cache[key]=arr;self.bytes+=arr.nbytes
        return arr
    def verify(self):
        result=self.s.verify(); changed=set(result['changed_paths']); n=0
        for rel,digest in self.extra.items():
            try:
                with open_checked(self.root,rel,self.s.initial[rel]['stamp']) as f:actual,_=full_digest(f,self.s.initial[rel]['stamp'])
                if actual!=digest:changed.add(rel)
                else:n+=1
            except OSError as exc:changed.add(rel);result['errors'].append({'path':rel,'error':str(exc)})
        result.update(extra_hash_verified_files=n,extra_hash_files=sorted(self.extra),changed_paths=sorted(changed),passed=not changed and not result['errors'])
        return result
    def block(self,kind,source,target,reason):
        self.blocked.append(dict(kind=kind,source=str(source),target=str(target),reason=str(reason)))


def discover_local(src):
    """Use 02K discovery once. Limit filesystem access to the physical manifest.
    External/missing declarations are retained as blocked evidence; their filename
    is removed only from the private parsed sections passed to the reader.
    """
    import wwmi_body_discovery as bd
    import wwmi_geometry as geo
    import wwmi_draw_uv as uv
    from wwmi_draw_resources import section_values
    original_analyze=bd.analyze; original_include=bd.include_children; original_uv=uv.read_uv0
    original_layout=geo.canonical_resource_layout
    root=src.root
    def files(directory,*,on_error=None):
        try:directory=src.path(directory,'directory')
        except (ValueError,OSError) as e:
            src.block('recursive_include',root,directory,e);return []
        paths=[]
        for rel,entry in src.s.initial.items():
            p=root/rel
            if entry['kind']=='file' and p.suffix.casefold()=='.ini' and p.is_relative_to(directory) and not any('disabled' in x.casefold() for x in p.relative_to(directory).parts):
                src.digest(p);paths.append(p)
        return sorted(paths)
    def includes(path,directive,target,root_arg):
        directive=directive.casefold()
        if directive not in ('include','include_recursive'):return
        try:src.path(target,'file' if directive=='include' else 'directory')
        except (ValueError,OSError) as e:
            src.block('include',path,target,e);return
        for child in original_include(path,directive,target,root_arg):
            child=src.path(child);src.digest(child);yield child
    def analyze(ini,validate=True,*,parsed_sections=None):
        if parsed_sections is None:raise ValueError('Scoped parsed sections required')
        sec=dict(parsed_sections)
        for name,rows in parsed_sections.items():
            if not name.startswith('resource') or not rows:continue
            values=section_values(rows)
            if 'filename' not in values:continue
            target=Path(rows[0][2]).parent/values['filename'].strip('"').replace('\\','/')
            try:src.path(target)
            except (ValueError,OSError) as e:
                src.block('resource',name,target,e)
                sec[name]=[(n,line,source) for n,line,source in rows if line.split('=',1)[0].strip().casefold()!='filename']
        # The production UV-only proof may read UV data even with validate=False.
        return original_analyze(ini,validate=False,parsed_sections=sec)
    def read_uv0(report,resource,n):
        p=src.path(report['resource_paths'][resource]);src.digest(p)
        if p.stat().st_size>MAX_FILE_BYTES:raise ValueError('UV byte budget')
        return original_uv(report,resource,n)
    def layout(report):
        # Production layout probes .orig. Do not follow an untrusted backup link.
        for key,p in report['resource_paths'].items():
            if report['resources'][key].get('stride') not in ('8','12'):continue
            backup=Path(p+'.orig'); rel=backup.relative_to(root).as_posix()
            if src.manifest_name(rel) in src.s.initial:src.path(backup)
        return original_layout(report)
    with ExitStack() as stack:
        for obj,name,fn in ((bd,'files',files),(bd,'include_children',includes),(bd,'analyze',analyze),(uv,'read_uv0',read_uv0),(geo,'canonical_resource_layout',layout)):
            stack.enter_context(patch.object(obj,name,fn))
        return bd.discover_bodies(root,validate=False)


from physical_ini_ranges import binding, key_id, draw_geometry as _shared_draw_geometry

def draw_geometry(src,report,d,budget):
    return _shared_draw_geometry(src,report,d,budget,total_triangle_budget=TOTAL_TRIANGLE_BUDGET)

def draw_vertices(src,row):
    i=src.array(row['index'],'<u2' if row['index_width_bytes']==2 else '<u4')
    return np.unique(i[row['start']:row['start']+row['count']].astype(np.int64)+row['base_vertex'])


def link_islands(s,ranges,draws):
    """One-to-many physical triangle-address evidence; reuse 113 island maps.
    Only aligned base-zero ranges are slices of a 112 whole-stream hypothesis.
    A new/ranged association is inspectable via its own exact source addresses,
    but must not inherit unrelated island IDs.
    """
    requested=defaultdict(set)
    for d in draws:
        for h in d.get('whole_stream_compatible_hypotheses',[]):
            requested[h].add(d['range_id'])
    result={}
    for h,rids in requested.items():
        _,tri=s._maps(h)
        for rid in sorted(rids):
            r=ranges[rid];start=r['start']//3;count=r['count']//3
            subset=tri[start:start+count]
            if len(subset)!=count:raise ValueError('Prior island map range differs from declared address')
            ids,counts=np.unique(subset[subset>=0],return_counts=True)
            result.setdefault(rid,[]).append({'hypothesis':h,'islands':[{'id':int(i),'triangles_in_draw':int(n)} for i,n in zip(ids,counts)],
                'unmapped_triangles':int(np.count_nonzero(subset<0)), 'physical_triangle_start':start,'physical_triangle_count':count})
    return result


def role_evidence(s,src,ranges):
    """Report only proposals. No role migration or changes to the draft.
    A contradictory declared pairing disqualifies its manual hypothesis.
    Map the exact physical vertex sets, never infer from coordinate equality.
    """
    by_index=defaultdict(set)
    for r in ranges.values():by_index[r['index']].add((r['position'],r['index_width_bytes'],r['base_vertex']))
    disputed=[];masks={};conflicts={}
    for h in sorted({h for h,_ in s.assignments} | set(s.confirmed.values())):
        r=s.viable[h];k=(r['position'],r['index_width_bytes'],0)
        if by_index[r['index']]-{k}:
            disputed.append(dict(hypothesis=h,index=r['index'],reason='INI declares different position, index width or base vertex',declared=sorted(by_index[r['index']])));continue
        v,_=s._maps(h);choices=defaultdict(list)
        for (hyp,i),decision in s.assignments.items():
            if hyp==h:choices[decision].append(i)
        if not choices:continue
        pos=r['position'];a=masks.setdefault(pos,np.zeros(len(v),np.uint8));bad=conflicts.setdefault(pos,np.zeros(len(v),bool))
        from _progressive_wardrobe import ROLES
        for (role,anatomy),islands in choices.items():
            code=1+2*ROLES.index(role)+int(anatomy);selected=np.isin(v,islands)
            bad |= selected & (a!=0) & (a!=code);a[selected&(a==0)]=code
    proposals={}
    for rid,r in ranges.items():
        if not r['renderable'] or r['position'] not in masks:continue
        ids=draw_vertices(src,r);a=masks[r['position']];values=a[ids];bad=conflicts[r['position']][ids]
        unique=np.unique(values)
        status='conflict' if bad.any() or len(unique[unique!=0])>1 else 'unassigned' if not np.any(values) else 'partial' if 0 in unique else 'uniform_full_draw_coverage'
        result={'status':status,'assigned_vertices':int(np.count_nonzero(values)),'draw_vertices':len(ids),'conflicting_vertices':int(bad.sum())}
        if status=='uniform_full_draw_coverage':
            from _progressive_wardrobe import ROLES
            code=int(unique[0])-1;result.update(role=ROLES[code//2],anatomy=bool(code%2),exact_full_assigned_position_set=bool(np.count_nonzero(a)==len(ids)))
        proposals[rid]=result
    return dict(disputed_hypotheses=disputed,range_role_evidence=proposals,original_draft_conflicts=s.conflicts(),published=False)


def enrich(s, *, after_baseline=None):
    from wwmi_geometry import named_draws
    from wwmi_draw_resources import proven_unreachable
    started=time.perf_counter();src=LocalSource(s);initial_choices=dict(s.confirmed);initial_roles=dict(s.assignments)
    error=None
    try:inventory,reports=discover_local(src)
    except (OSError,ValueError,KeyError,TypeError,OverflowError,RecursionError) as e:
        inventory={'bodies':[],'issues':[str(e)],'inventory_complete':False};reports={};error=str(e)
    parsed=time.perf_counter();budget={'ranges':{},'triangles':0};draws=[];declared={};by_pair=defaultdict(list)
    raw_draws=[] if after_baseline is not None else None
    for h,r in s.records.items():by_pair[(r['position'],r['index'],r['index_width_bytes'])].append(h)
    for b in inventory['bodies']:
        report=reports.get(b['id'])
        if report is None:continue
        for name,p in report['resource_paths'].items():
            rel=src.path(p).relative_to(s.root).as_posix();d=declared.setdefault(rel,{'path':rel,'owners':[],'declarations':[],'physical_inventory_status':s.rows[rel]['status']})
            if b['body_key'] not in d['owners']:d['owners'].append(b['body_key'])
            d['declarations'].append({'body_key':b['body_key'],'resource':name,'layout':report['resources'][name]})
        records=list(named_draws(report))+[(None,d) for d in report['draws'] if proven_unreachable(d)]
        for name,d in records:
            rec={k:d[k] for k in ('component','source_section','source_line','label','count','start','base_vertex','conditions','visible','validation','bindings')}
            rec.update(body_key=b['body_key'],body_id=b['id'],name=name,source_file=Path(d['source_file']).relative_to(s.root).as_posix(),range_id=None,status='unresolved',reason=None)
            for k in ('conditional_binding','per_draw_uv','reachability','skeleton_bindings'): 
                if k in d:rec[k]=d[k]
            rec['binding_resources']={slot:[{'resource':k,'path':src.path(report['resource_paths'][k]).relative_to(s.root).as_posix() if k in report['resource_paths'] else None} for k in keys] for slot,keys in d['bindings'].items()}
            draws.append(rec)
            if raw_draws is not None:raw_draws.append((report,d))
            if proven_unreachable(d):rec['status']='unreachable';continue
            if d['validation'] not in ('valid','size_validated'):rec['reason']='INI '+d['validation'];continue
            try:r=draw_geometry(src,report,d,budget)
            except BudgetError as e:rec.update(status='pending_budget',reason=str(e));continue
            except (OSError,ValueError,TypeError,KeyError,OverflowError) as e:rec.update(status='invalid_geometry',reason=str(e));continue
            rec['range_id']=r['id'];rec['status']='local_geometry' if r['renderable'] else 'degenerate_only'
            matches=by_pair[(r['position'],r['index'],r['index_width_bytes'])]
            rec['prior_pair_hypotheses']=matches
            viable=[h for h in matches if h in s.viable and r['base_vertex']==0 and r['start']%3==0]
            rec['whole_stream_compatible_hypotheses']=viable
            rec['association_evidence']='existing_whole_stream_range' if viable else 'new_or_subrange_only'
    validated=time.perf_counter();ranges={r['id']:r for r in budget['ranges'].values()}
    island_links=link_islands(s,ranges,draws)
    roles=role_evidence(s,src,ranges);verification=src.verify()
    if s.confirmed!=initial_choices or s.assignments!=initial_roles:raise AssertionError('Inspection decisions changed')
    resolved_index=defaultdict(set)
    owners=defaultdict(set);validated_resource_owners=defaultdict(set);bound_slots=defaultdict(set)
    for d in draws:
        for slot,bindings in d['binding_resources'].items():
            for item in bindings:
                if item['path'] is not None:bound_slots[item['path']].add(slot)
    for p,row in declared.items():row['bound_slots']=sorted(bound_slots[p])
    for d in draws:
        if d['status']!='local_geometry':continue
        r=ranges[d['range_id']];resolved_index[r['index']].add((r['position'],r['index_width_bytes'],r['base_vertex']));owners[r['id']].add(d['body_key'])
        for p in (r['position'],r['index']):validated_resource_owners[p].add(d['body_key'])
    groups=[]
    for g in s.groups:
        declarations=resolved_index[g['index']]
        groups.append({'index':g['index'],'prior_status':g['status'],'prior_hypotheses':g['hypotheses'],'declared_validated_pair_and_base':sorted(declarations),'status':'single_declared_pair_and_base' if len(declarations)==1 else 'multiple_declared_pairs_or_bases' if declarations else 'physical_only_or_unresolved'})
    known_indices={g['index'] for g in groups}
    for index,choices in sorted(resolved_index.items()):
        if index not in known_indices:
            groups.append({'index':index,'prior_status':'not_in_physical_index_groups','prior_hypotheses':[],
                'declared_validated_pair_and_base':sorted(choices),'status':'ini_discovered_index_ranges'})
    report=dict(inspection_only=True,source_state='Current',anatomy_published=False,ini_attempted=True,discovery_error=error,source=str(s.root),inventory=inventory,declared_resources=list(declared.values()),draws=draws,ranges=list(ranges.values()),group_reconciliation=groups,range_owners={k:sorted(v) for k,v in owners.items()},validated_position_index_owners={k:sorted(v) for k,v in validated_resource_owners.items()},range_island_links=island_links,roles=roles,blocked_references=src.blocked,verification=verification,
        physical_inventory_preserved=True,physical_inventory='113_inventory.json',manual_decisions_unchanged=True,
        manual_inspection_decisions={'confirmed':initial_choices,'assignments':[{'hypothesis':h,'island_id':i,'role':v[0],'anatomy':v[1]} for (h,i),v in sorted(initial_roles.items())]})
    summary=dict(bodies=len(inventory['bodies']),draw_status_counts=dict(Counter(d['status'] for d in draws)),association_counts=dict(Counter(d['association_evidence'] for d in draws if d['status']=='local_geometry')),prior_viable_hypotheses=len(s.viable),unique_validated_ranges=len(ranges),shared_validated_ranges=sum(len(v)>1 for v in owners.values()),shared_validated_position_index_resources=sum(len(v)>1 for v in validated_resource_owners.values()),ranges_with_prior_island_links=len(island_links),shared_position_vector_candidates=len(inventory.get('shared_physical_buffers',{})),group_status_counts=dict(Counter(g['status'] for g in groups)),blocked_references=len(src.blocked),declared_resources=len(declared),declared_resources_without_prior_hash=sum(not s.rows[p]['sha256'] for p in declared),bound_resources_without_prior_layout_evidence=sum(bool(bound_slots[p]) and not s.rows[p]['layouts'] for p in declared),manual_role_evidence=dict(Counter(r['status'] for r in roles['range_role_evidence'].values())),disputed_manual_hypotheses=len(roles['disputed_hypotheses']),discovery_issues=inventory['issues'],verification=verification,buffer_loads=src.loads,buffer_cache_hits=src.hits,timings_seconds={'ini_discovery':parsed-started,'draw_validation':validated-parsed,'roles_and_verification':time.perf_counter()-validated,'enrichment_total':time.perf_counter()-started})
    s._write('114_enrichment.json',report);s._write('114_summary.json',summary)
    if not verification['passed']:raise RuntimeError('Source verification failed; reports diagnostic only')
    if after_baseline is not None:
        return after_baseline(s,src,summary,report,raw_draws,budget)
    return summary,report

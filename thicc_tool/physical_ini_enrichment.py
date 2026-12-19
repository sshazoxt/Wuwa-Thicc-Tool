"""02L-C: authored inspection overlay on one physical inventory.

Uses the existing WWMI resource analyzer and draw naming/identity helpers.
No runtime execution, role proposals, canonical preparation or cache publication.
All paths are restricted to the existing local physical manifest. No monkeypatches
of shared readers, filesystem traversal, or writes to the selected mod.
"""
from collections import Counter, defaultdict, OrderedDict
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import time
import numpy as np
from physical_buffer_discovery import open_checked, full_digest
from physical_mesh_association import MAX_FILE_BYTES, CHUNK, BudgetError

ARRAY_BUDGET = 128 * 1024**2
INI_BYTE_BUDGET = 16 * 1024**2

from physical_ini_ranges import binding, key_id, draw_geometry, eligibility

class LocalSource:
    def __init__(self, inventory):
        self.root=Path(inventory.source)
        self.entries=inventory.local_manifest()
        self.known={r['path']:r['sha256'] for r in inventory.resources if r['sha256']}
        self.case=defaultdict(list)
        if os.name=='nt':
            for rel in self.entries:self.case[rel.casefold()].append(rel)
        self.hashes={}; self.cache=OrderedDict(); self.bytes=0
        self.blocked=[]; self.loads=0; self.hits=0; self._texts={}

    def path(self, path, kind='file'):
        p=Path(os.path.abspath(path)); rel=p.relative_to(self.root).as_posix()
        if kind=='directory' and p==self.root:return p
        if rel not in self.entries:
            names=self.case.get(rel.casefold(),[])
            if len(names)==1:rel=names[0]
        p=self.root/rel
        if self.entries.get(rel,{}).get('kind')!=kind or p.resolve()!=p:
            raise ValueError('Not a local manifest '+kind+': '+str(p))
        if kind=='file':
            with open_checked(self.root,rel,self.entries[rel]['stamp']):pass
        return p

    def read(self,path,limit=MAX_FILE_BYTES):
        p=self.path(path); rel=p.relative_to(self.root).as_posix(); stamp=self.entries[rel]['stamp']
        if stamp[0]>limit:raise BudgetError('declared_file_byte_budget')
        with open_checked(self.root,rel,stamp) as f:raw=f.read()
        digest=hashlib.sha256(raw).hexdigest()
        expected=self.hashes.get(rel,self.known.get(rel))
        if len(raw)!=stamp[0] or (expected is not None and digest!=expected):raise OSError('Source content changed: '+rel)
        self.hashes[rel]=digest
        # Check source after the read, not merely before it.
        self.path(p)
        return raw

    def digest(self,path):
        p=self.path(path); rel=p.relative_to(self.root).as_posix()
        if rel not in self.hashes:
            with open_checked(self.root,rel,self.entries[rel]['stamp']) as f:
                digest,_=full_digest(f,self.entries[rel]['stamp'])
            if rel in self.known and digest!=self.known[rel]:raise OSError('Source content changed: '+rel)
            self.hashes[rel]=digest
        return self.hashes[rel]

    def array(self,rel,dtype):
        p=self.path(self.root/rel); rel=p.relative_to(self.root).as_posix(); key=(rel,dtype)
        if key in self.cache:self.hits+=1;self.cache.move_to_end(key);return self.cache[key]
        raw=self.read(p)
        if not raw or len(raw)%np.dtype(dtype).itemsize:raise ValueError('Invalid declared buffer byte size')
        arr=np.frombuffer(raw,dtype=dtype);self.loads+=1
        while self.cache and self.bytes+arr.nbytes>ARRAY_BUDGET:self.bytes-=self.cache.popitem(last=False)[1].nbytes
        if arr.nbytes<=ARRAY_BUDGET:self.cache[key]=arr;self.bytes+=arr.nbytes
        return arr

    def verify(self):
        for rel,expected in self.hashes.items():
            with open_checked(self.root,rel,self.entries[rel]['stamp']) as f:
                actual,_=full_digest(f,self.entries[rel]['stamp'])
            if actual!=expected:raise OSError('Source content changed: '+rel)
        return {'passed':True,'hash_verified_files':len(self.hashes)}

    def text(self,path):
        p=self.path(path)
        if p not in self._texts:self._texts[p]=self.read(p,INI_BYTE_BUDGET).decode('utf-8-sig',errors='replace')
        return self._texts[p]

    def enabled_inis(self,directory):
        return sorted(self.root/rel for rel,e in self.entries.items()
                      if e['kind']=='file' and Path(rel).suffix.casefold()=='.ini'
                      and (self.root/rel).is_relative_to(directory)
                      and not any('disabled' in x.casefold() for x in (self.root/rel).relative_to(directory).parts))

    def block(self,kind,source,target,reason):
        self.blocked.append({'kind':kind,'source':str(source),'target':str(target),'reason':str(reason)})

    def sections(self,path,seen,stack):
        # Same section/include policy as wwmi_body_discovery.sections, but
        # enumerated from the existing manifest and no external reads.
        from wwmi_body_discovery import SEC
        path=self.path(path)
        if path in stack or len(stack)>=64:raise ValueError('Include cycle or depth limit: '+str(path))
        if path in seen:return {}
        seen.add(path);stack.add(path);out={};cur=None
        for n,raw in enumerate(self.text(path).splitlines(),1):
            line=raw.strip()
            if not line or (not line.startswith(';') and not line.split(';',1)[0].strip()):continue
            if not line.startswith(';'):line=line.split(';',1)[0].strip()
            m=SEC.fullmatch(line)
            if m:
                cur=m[1].casefold()
                if cur in out and cur not in ('constants','present','include'):raise ValueError('Duplicate section: '+cur)
                out.setdefault(cur,[])
            elif cur is not None:out[cur].append((n,line,str(path)))
        for _,line,_ in out.pop('include',[]):
            if line.startswith(';') or '=' not in line:continue
            directive,value=map(str.strip,line.split('=',1));directive=directive.casefold()
            if directive not in ('include','include_recursive'):continue
            target=path.parent/value.strip('"').replace('\\','/')
            try:target=self.path(target,'file' if directive=='include' else 'directory')
            except (ValueError,OSError) as e:self.block('include',path,target,e);continue
            children=[target] if directive=='include' else self.enabled_inis(target)
            for child in children:
                if any('disabled' in x.casefold() for x in child.relative_to(self.root).parts[:-1]):continue
                if 'disabled' in child.name.casefold() and not (directive=='include' and 'disabled' not in path.name.casefold() and child.suffix.casefold()=='.ini'):continue
                for name,rows in self.sections(child,seen,stack).items():
                    if name in out and name not in ('constants','present'):raise ValueError('Duplicate included section: '+name)
                    out.setdefault(name,[]).extend(rows)
        stack.remove(path)
        return out

    def sanitized(self,sections):
        from wwmi_draw_resources import section_values
        result=dict(sections)
        for name,rows in sections.items():
            if not name.startswith('resource') or not rows:continue
            values=section_values(rows)
            if 'filename' not in values:continue
            target=Path(rows[0][2]).parent/values['filename'].strip('"').replace('\\','/')
            try:
                p=self.path(target); rel=p.relative_to(self.root).as_posix()
                if self.entries[rel]['stamp'][0]>MAX_FILE_BYTES:raise BudgetError('declared_file_byte_budget')
                # The existing analyzer can read UVs while validating bindings.
                # Seal any local resource that may be read by its UV proof.
                if 'format' in values and values['format'].upper().replace('DXGI_FORMAT_','') in ('R16G16_FLOAT','R32G32_FLOAT'):
                    self.digest(p)
            except (ValueError,OSError,BudgetError) as e:
                self.block('resource',name,target,e)
                result[name]=[(n,line,source) for n,line,source in rows if line.split('=',1)[0].strip().casefold()!='filename']
        return result


def authored_reports(src):
    """Inspection-only entry grouping, using the existing hook/identity policy.

    Does not prepare canonical resources or claim a morphology group ready.
    Existing Analyze still owns its catalog and preparation independently.
    """
    from wwmi_body_discovery import COMP, body_key
    from wwmi_geometry import _palette_specs
    from wwmi_draw_resources import analyze, section_values
    parsed={};included=set();issues=[];bodies=[];reports={};env={};namespace_conflicts=set()
    for ini in src.enabled_inis(src.root):
        rel=ini.relative_to(src.root).as_posix()
        try:
            text=src.text(ini)
            ns=re.search(r'^\s*namespace\s*=\s*([^;\r\n]+)',text,re.I|re.M)
            if ns:
                for match in re.finditer(r'^\s*global\s+(?:persist\s+)?\$(\w+)\s*=\s*(-?\d+(?:\.\d+)?)',text,re.I|re.M):
                    key='$\\'+ns[1].strip().lower()+'\\'+match[1].lower(); value=float(match[2])
                    if key in env and env[key]!=value:namespace_conflicts.add(key)
                    env[key]=value
            if not re.search(r'^\s*(?:;[ \t]*)?drawindexed\s*=|^\s*\[include\]',text,re.I|re.M):continue
            seen=set();sec=src.sections(ini,seen,set());parsed[ini]=(sec,ns[1].strip() if ns else '',seen)
            included.update(seen-{ini})
        except (OSError,ValueError,BudgetError,RecursionError) as e:issues.append(rel+': '+str(e))
    for ini,(sec,ns,seen) in parsed.items():
        if ini in included:continue
        rel=ini.relative_to(src.root).as_posix(); scopes=defaultdict(list)
        for name,rows in sec.items():
            if COMP.fullmatch(name):scopes[section_values(rows).get('hash','unknown').lower()].append(name)
        if not scopes:issues.append(rel+': no supported component entry hooks');continue
        for hh,hooks in sorted(scopes.items()):
            b={'id':f'body_{len(bodies)+1:03d}','ini':rel,'namespace':ns,'object_hash':hh,'body_key':body_key(rel,ns,hh),'hooks':hooks,'source_files':sorted(p.relative_to(src.root).as_posix() for p in seen),'errors':[]}
            bodies.append(b)
            try:
                subset=src.sanitized({k:v for k,v in sec.items() if not COMP.fullmatch(k) or k in hooks})
                src.path(ini)
                report=analyze(ini,validate=False,parsed_sections=subset)
                if report['ini_sha256']!=src.digest(ini):raise OSError('INI changed while reading: '+rel)
                reports[b['body_key']]=report
                b['warnings']=report['warnings']
                # Retain the existing canonical reader's input metadata without
                # reading INIs again or upgrading inspection readiness.
                try:
                    report['source_root']=str(src.root)
                    report['included_files']=sorted(str(p) for p in seen)
                    report['palette_specs']=_palette_specs(report,subset)
                    report['default_environment']={**env, **{'$'+k:float(v) for k,v in report['variables'].items()}, '$mod_enabled':1,'$object_detected':1,'$active':1}
                    report['namespace_conflicts']=sorted(namespace_conflicts)
                    for key in report['default_environment']:
                        if re.fullmatch(r'\$merge_status_id(?:_\d+)?',key):report['default_environment'][key]=2
                except (ValueError,KeyError,TypeError,OverflowError) as exc:
                    report['preparation_metadata_error']=str(exc)
            except (OSError,ValueError,KeyError,TypeError,OverflowError,RecursionError,BudgetError) as e:
                b['errors'].append(str(e));issues.append(rel+': '+str(e))
    return bodies,reports,issues


def _base_record(src,body,report,name,d,ordinal):
    row={k:deepcopy(d[k]) for k in ('component','source_section','source_line','label','count','start','base_vertex','conditions','visible','validation','bindings')}
    row.update(body_key=body['body_key'],body_id=body['id'],name=name,source_file=Path(d['source_file']).relative_to(src.root).as_posix(),range_id=None,status='unresolved',reason=None)
    row['id']=key_id([body['body_key'],row['source_file'],row['source_line'],name,ordinal])
    for k in ('conditional_binding','per_draw_uv','reachability','skeleton_bindings'):
        if k in d:row[k]=deepcopy(d[k])
    row['binding_resources']={slot:[{'resource':k,'path':src.path(report['resource_paths'][k]).relative_to(src.root).as_posix() if k in report['resource_paths'] else None} for k in keys] for slot,keys in d['bindings'].items()}
    return row


@dataclass(frozen=True)
class AuthoredMesh:
    positions: np.ndarray
    triangles: np.ndarray
    vertex_indices: np.ndarray
    index_offsets: np.ndarray  # physical index element address of each face, even unaligned


class IniEnrichment:
    def __init__(self,inventory):
        from wwmi_geometry import named_draws
        from wwmi_draw_resources import proven_unreachable
        self.inventory=inventory; self.source=inventory.source
        src=LocalSource(inventory); self._src=src; started=time.perf_counter()
        bodies,reports,issues=authored_reports(src); parsed=time.perf_counter()
        self._reports=reports; self.bodies=bodies; self.issues=issues; self.draws={}; self.ranges={}; self.links={}
        self.range_owners=defaultdict(set); self.resource_owners=defaultdict(set)
        self.declared_resources=defaultdict(list); self.by_index=defaultdict(list)
        pairs=defaultdict(list)
        for r in inventory.records:
            if r['result']=='viable_hypothesis':pairs[(r['position'],r['index'],r['index_width_bytes'])].append(r['id'])
        budget={'ranges':{},'triangles':0};pending=[]
        for body in bodies:
            report=reports.get(body['body_key'])
            if report is None:continue
            for resource,path in report['resource_paths'].items():
                rel=src.path(path).relative_to(src.root).as_posix()
                self.declared_resources[rel].append({'body_key':body['body_key'],'resource':resource,'layout':deepcopy(report['resources'][resource])})
            named=list(named_draws(report))+[(None,d) for d in report['draws'] if proven_unreachable(d)]
            for ordinal,(name,d) in enumerate(named):
                row=_base_record(src,body,report,name,d,ordinal); self.draws[row['id']]=row
                row.update(inspection_status='unresolved',inspection_range_id=None,inspection_hypotheses=[],runtime_state='not_executed_or_certified',anatomy_readiness='not_evaluated')
                if proven_unreachable(d):row.update(status='unreachable',inspection_status='unreachable');continue
                if d['validation'] in ('valid','size_validated'):
                    self._validate(src,row,report,d,budget,pairs,False)
                else:
                    row['reason']='INI '+d['validation']
                    if eligibility(d)=='eligible':pending.append((row,report,d))
        # Preserve 114's priority: recover 114A ranges only after baseline.
        for row,report,d in pending:self._validate(src,row,report,d,budget,pairs,True)
        self.ranges={r['id']:r for r in budget['ranges'].values()}
        link_requests=defaultdict(set)
        for row in self.draws.values():
            rid=row['inspection_range_id']
            paths={x['path'] for x in row['binding_resources'].get('ib',[]) if x['path']}
            if rid is not None:
                r=self.ranges[rid];paths={r['index']}
                if r['renderable']:
                    self.range_owners[rid].add(row['body_key'])
                    for path in (r['position'],r['index']):self.resource_owners[path].add(row['body_key'])
                    for h in row['inspection_hypotheses']:link_requests[h].add(rid)
            # Only single authored index associates a row to an index group.
            row['index_hint']=next(iter(paths)) if len(paths)==1 else None
            self.by_index[row['index_hint']].append(row['id'])
        for h,rids in link_requests.items():
            rids=sorted(rids); spans=[(self.ranges[rid]['start']//3,self.ranges[rid]['count']//3) for rid in rids]
            for rid,link in zip(rids,inventory.range_island_links(h,spans)):
                self.links.setdefault(rid,[]).append(link)
        self.verification=src.verify(); self.blocked_references=src.blocked
        self.timings={'ini_discovery':parsed-started,'total':time.perf_counter()-started}
        # Release arrays; rendering reloads the selected range from verified bytes.
        src.cache.clear();src.bytes=0;src._texts.clear()

    def preparation_report(self,body_key):
        """A private copy of the authored descriptor, never a confirmed runtime report."""
        if body_key not in self._reports:raise ValueError('No authored report for body')
        return deepcopy(self._reports[body_key])

    def _validate(self,src,row,report,d,budget,pairs,recovery):
        try:r=draw_geometry(src,report,d,budget)
        except BudgetError as e:status='pending_budget';reason=str(e)
        except (OSError,ValueError,TypeError,KeyError,OverflowError) as e:status='invalid_geometry';reason=str(e)
        else:
            status=('local_geometry_runtime_unverified' if recovery else 'local_geometry') if r['renderable'] else 'degenerate_only'
            reason='Authored local range; runtime guard unverified' if recovery else None
            row['inspection_range_id']=r['id']
            row['inspection_hypotheses']=list(pairs[(r['position'],r['index'],r['index_width_bytes'])]) if r['base_vertex']==0 and r['start']%3==0 else []
            if not recovery:row['range_id']=r['id']
        row.update(inspection_status=status,inspection_reason=reason)
        if not recovery:row.update(status=status,reason=reason)

    def mesh(self,rid):
        r=self.ranges[rid]
        if not r['renderable']:raise ValueError('Authored range has no renderable faces')
        src=self._src
        # A stale INI overlay must not claim its old addresses are current.
        for rel in src.hashes:
            if Path(rel).suffix.casefold()=='.ini':src.path(src.root/rel)
        # Never use stale cached arrays for a later viewer request.
        p=np.frombuffer(src.read(src.root/r['position']),dtype='<f4').reshape(-1,3)
        i=np.frombuffer(src.read(src.root/r['index']),dtype='<u2' if r['index_width_bytes']==2 else '<u4')
        return self._mesh_from_arrays(r,p,i)

    def mesh_batch(self, ids):
        """Verify and reuse whole arrays only inside one Viewer request.

        The existing bounded LocalSource LRU avoids re-reading multi-draw
        Index/Position buffers for every component of Full Body. No arrays
        survive the request, including on stale source / exceptions.
        """
        src=self._src
        src.cache.clear();src.bytes=0
        try:
            for rel in src.hashes:
                if Path(rel).suffix.casefold()=='.ini':src.path(src.root/rel)
            out={}
            for rid in dict.fromkeys(ids):
                r=self.ranges[rid]
                if not r['renderable']:raise ValueError('Authored range has no renderable faces')
                p=src.array(r['position'],'<f4').reshape(-1,3)
                i=src.array(r['index'],'<u2' if r['index_width_bytes']==2 else '<u4')
                out[rid]=self._mesh_from_arrays(r,p,i)
            # Recheck all resource stamps involved, even if evicted from LRU.
            paths={self.ranges[rid][k] for rid in out for k in ('position','index')}
            paths.update(rel for rel in src.hashes if Path(rel).suffix.casefold()=='.ini')
            for rel in paths:src.path(src.root/rel)
            return out
        finally:src.cache.clear();src.bytes=0

    @staticmethod
    def _mesh_from_arrays(r,p,i):
        t=(i[r['start']:r['start']+r['count']].astype(np.int64)+r['base_vertex']).reshape(-1,3)
        if len(t)!=r['triangles'] or t.min()<0 or t.max()>=len(p):raise ValueError('Authored range changed')
        valid=np.empty(len(t),dtype=bool)
        for start in range(0,len(t),CHUNK):
            q=p[t[start:start+CHUNK]].astype(np.float64)
            if not np.isfinite(q).all():raise ValueError('Nonfinite referenced Position')
            valid[start:start+len(q)]=np.linalg.norm(np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]),axis=1)!=0
        if np.count_nonzero(~valid)!=r['degenerate_triangles']:raise ValueError('Authored topology changed')
        ids,inv=np.unique(t[valid],return_inverse=True); faces=inv.reshape(-1,3).astype(np.int32)
        data=(p[ids],faces,ids,r['start']+3*np.flatnonzero(valid))
        for a in data:a.flags.writeable=False
        return AuthoredMesh(*data)

    def summary(self):
        return {'bodies':len(self.bodies),'total_draws':len(self.draws),'original_draw_status_counts':dict(Counter(d['status'] for d in self.draws.values())),
                'inspection_status_counts':dict(Counter(d['inspection_status'] for d in self.draws.values())),
                'unique_validated_ranges':len(self.ranges),'ranges_with_prior_island_links':sum(bool(x) for x in self.links.values()),
                'shared_authored_physical_ranges':sum(len(v)>1 for v in self.range_owners.values()),'shared_authored_physical_resources':sum(len(v)>1 for v in self.resource_owners.values()),
                'blocked_references':len(self.blocked_references),'issues':self.issues,'verification':self.verification,'timings_seconds':self.timings,
                'classification_executed':False,'runtime_certified':False,'anatomy_published':False}

    def report(self):
        return {'bodies':self.bodies,'draws':list(self.draws.values()),'ranges':list(self.ranges.values()),'range_island_links':{k:v for k,v in self.links.items() if v},
                'authored_physical_range_owners':{k:sorted(v) for k,v in self.range_owners.items()},'authored_physical_resource_owners':{k:sorted(v) for k,v in self.resource_owners.items()},
                'declared_resources':dict(self.declared_resources),'blocked_references':self.blocked_references,'issues':self.issues}

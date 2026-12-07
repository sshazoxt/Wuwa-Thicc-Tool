"""Resolve authored WWMI draw resources without executing render commands."""
from pathlib import Path
import re, hashlib
from collections import defaultdict
from array import array
import sys

SEC = re.compile(r'^\s*\[([^]]+)\]\s*$')
COMP = re.compile(r'textureoverridecomponent(\d+)$', re.I)
DRAW = re.compile(r'(\d+)\s*,\s*(\d+)(?:\s*,\s*(-?\d+))?$')
SLOT = re.compile(r'ib|vb\d+|vs-cb\d+|ps-t\d+|cs-t\d+|cs-u\d+', re.I)
UNKNOWN = frozenset({None})

def read_sections(path, seen=None):
    path = Path(path).resolve(); seen = set() if seen is None else seen
    if path in seen: raise ValueError('Repeated INI: '+str(path))
    seen.add(path); sections = {}; current = None
    for n, raw in enumerate(path.read_text(encoding='utf-8-sig', errors='replace').splitlines(),1):
        line = raw.strip()
        if not line: continue
        if not line.startswith(';'): line = line.split(';',1)[0].strip()
        m = SEC.fullmatch(line)
        if m:
            current = m[1].lower()
            if current in sections: raise ValueError('Duplicate section: '+current)
            sections[current] = []
        elif current is not None: sections[current].append((n,line,str(path)))
    for _, line, _ in sections.pop('include',[]):
        if line.startswith(';') or '=' not in line: continue
        key,value = map(str.strip,line.split('=',1)); target = (path.parent/value.strip('"').replace('\\','/')).resolve()
        files = [target] if key.lower()=='include' else sorted(target.rglob('*.ini')) if key.lower()=='include_recursive' else []
        for f in files:
            for name, rows in read_sections(f,seen).items():
                if name in sections: raise ValueError('Duplicate included section: '+name)
                sections[name]=rows
    return sections

def section_values(lines):
    return {k.strip().lower():v.strip() for _,s,_ in lines if not s.startswith(';') and '=' in s for k,v in [s.split('=',1)]}

def merge(states):
    return {k:frozenset().union(*(s.get(k,UNKNOWN) for s in states)) for k in set().union(*(s.keys() for s in states))}

def analyze(ini, validate=True):
    ini=Path(ini).resolve(); sections=read_sections(ini)
    resources={n:section_values(rows) for n,rows in sections.items() if n.startswith('resource')}
    paths={n:str((Path(sections[n][0][2]).parent/r['filename'].strip('"').replace('\\','/')).resolve()) for n,r in resources.items() if 'filename' in r}
    initial={n:frozenset({n}) for n in resources}; warnings=set(); draws=[]; index_cache={}
    def resolve(value,state):
        v=value.lower().strip(); v=re.sub(r'^(?:ref|copy)\s+','',v)
        return state.get(v,UNKNOWN)
    def validate_pair(p,i,count,start,base):
        if p not in paths or i not in paths: return 'unresolved'
        pr,ir=resources[p],resources[i]; pp,ip=Path(paths[p]),Path(paths[i])
        if not pp.is_file() or not ip.is_file(): return 'missing_file'
        try:
            stride=int(pr.get('stride','0')); fmt=ir.get('format','').upper()
            width={'DXGI_FORMAT_R32_UINT':4,'DXGI_FORMAT_R16_UINT':2}.get(fmt)
            if stride!=12 or width is None: return 'unsupported_layout'
            ps,isz=pp.stat().st_size,ip.stat().st_size
            if ps%stride or isz%width or count%3 or start+count>isz//width: return 'invalid_range'
            if not validate: return 'size_validated'
            if (ip,width) not in index_cache:
                a=array('I' if width==4 else 'H'); a.frombytes(ip.read_bytes())
                if sys.byteorder!='little': a.byteswap()
                index_cache[ip,width]=a
            a=index_cache[ip,width][start:start+count]
            return 'valid' if not a or (min(a)+base>=0 and max(a)+base<ps//stride) else 'invalid_vertex_reference'
        except (OSError,ValueError,OverflowError): return 'read_error'
    def walk(name,comp,state,guards,stack):
        if name in stack or len(stack)>32:
            warnings.add('Recursive/deep call: '+name); return state
        if name not in sections:
            warnings.add('External/unresolved run: '+name); return state
        state=dict(state); branches=[]; guards=list(guards); label=''
        for number,line,source in sections[name]:
            low=line.lower()
            hidden=bool(re.match(r'^;\s*drawindexed\s*=',low))
            if line.startswith(';') and not hidden:
                m=re.match(r';\s*(?:draw\s+)?(.+)',line,re.I)
                if m: label=m[1]
                continue
            if hidden: low=low.lstrip('; ').split(';',1)[0].strip()
            if low.startswith('if '):
                branches.append([dict(state),[],False,[line[3:].strip()]])
                guards.append(line[3:].strip()); continue
            if low.startswith(('elif ','else if ')) or low=='else':
                if not branches: warnings.add('Orphan branch: '+name); continue
                b=branches[-1]; b[1].append(state); state=dict(b[0]); previous=' OR '.join(b[3]); cond=line.split(' ',1)[1] if low.startswith('elif ') else line[8:] if low.startswith('else if ') else ''
                guards[-1]='NOT ('+previous+')'+(' AND ('+cond+')' if cond else '')
                if cond: b[3].append(cond)
                else: b[2]=True
                continue
            if low=='endif':
                if not branches: warnings.add('Orphan endif: '+name); continue
                before,ends,has_else,_=branches.pop(); state=merge(ends+[state]+([] if has_else else [before])); guards.pop(); continue
            if '=' not in low: continue
            key,value=map(str.strip,low.split('=',1))
            if key=='run':
                state=walk(value,comp,state,guards,stack+[name]); continue
            if SLOT.fullmatch(key) or key.startswith('resource'):
                state[key]=resolve(value,state); continue
            if key!='drawindexed': continue
            m=DRAW.fullmatch(value)
            if not m: warnings.add('Unsupported draw: '+source+':'+str(number)); continue
            count,start,base=int(m[1]),int(m[2]),int(m[3] or 0)
            if not count: continue
            bindings={k:sorted(v,key=lambda x:x or '') for k,v in state.items() if SLOT.fullmatch(k)}
            pos=state.get('vb0',UNKNOWN); idx=state.get('ib',UNKNOWN)
            # Do not invent a pairing across conditional branches.
            p=next(iter(pos)) if len(pos)==1 else None; i=next(iter(idx)) if len(idx)==1 else None
            status=validate_pair(p,i,count,start,base) if p and i else 'ambiguous_binding' if len(pos)>1 or len(idx)>1 else 'unresolved'
            draws.append(dict(component=comp,source_section=name,source_file=source,source_line=number,label=label,count=count,start=start,base_vertex=base,conditions=list(guards),visible=not hidden,bindings=bindings,skeleton_bindings=sorted(state.get('resourcemergedskeletonoverride',UNKNOWN),key=lambda x:x or ''),position=paths.get(p),index=paths.get(i),validation=status,toggle_dependencies=sorted(set(re.findall(r'\$(\w+)', ' '.join(guards))))))
            label=''
        if branches: warnings.add('Unclosed conditional: '+name)
        return state
    for name in sections:
        m=COMP.fullmatch(name)
        if m: walk(name,int(m[1]),initial,[],[])
    groups=defaultdict(list)
    for d in draws:
        if d['position'] and d['index']:
            groups[(d['position'],d['index'],d['start'],d['count'],d['base_vertex'])].append(d)
    pairs=sorted({(d['position'],d['index']) for d in draws if d['position'] and d['index']})
    indirect=sum(not COMP.fullmatch(d['source_section']) for d in draws)
    nonstandard=any(Path(p)!=ini.parent/'Meshes'/'Position.buf' or Path(i)!=ini.parent/'Meshes'/'Index.buf' for p,i in pairs)
    kind='unresolved' if not pairs else 'multi_buffer' if len(pairs)>1 or nonstandard else 'indirect_single_buffer' if indirect else 'conventional'
    variables={}
    for _,line,_ in sections.get('constants',[]):
        m=re.match(r'global\s+(?:persist\s+)?\$(\w+)(?:\s*=\s*(-?\d+(?:\.\d+)?))?',line,re.I)
        if m: variables[m[1].lower()]=m[2] or '0'
    toggles=defaultdict(set)
    for name,rows in sections.items():
        if not name.startswith('key'): continue
        for _,line,_ in rows:
            m=re.fullmatch(r'\$(\w+)\s*=\s*(-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?)*)',line,re.I)
            if m and m[1].lower() in variables: toggles[m[1].lower()].update(x.strip() for x in m[2].split(','))
    return dict(variables=variables,toggle_domains={k:sorted(v) for k,v in toggles.items()},schema='wwmi_draw_resources',ini=str(ini),ini_sha256=hashlib.sha256(ini.read_bytes()).hexdigest(),sections=len(sections),source_files=sorted({str(ini)} | {src for rows in sections.values() for _,_,src in rows}),resources=resources,resource_paths=paths,draws=draws,structure_type=kind,indirect_draws=indirect,buffer_pairs=[list(x) for x in pairs],potential_shared_geometry=[dict(geometry_key=list(k),draw_sources=[f"{d['source_section']}:{d['source_line']}" for d in ds],conditions=[d['conditions'] for d in ds]) for k,ds in groups.items() if len(ds)>1],warnings=sorted(warnings),limitations=['Conservative symbolic branch merge; runtime conditions and external shaders are not executed.','Ambiguous bindings are not guessed.','Runtime-generated resources are not evaluated offline.'])

def discover_folder(folder,validate=True):
    reports=[]
    for ini in sorted(Path(folder).rglob('*.ini')):
        if any('disabled' in p.lower() for p in ini.relative_to(folder).parts): continue
        if not re.search(r'^\s*\[TextureOverrideComponent\d+\]',ini.read_text(encoding='utf-8-sig',errors='replace'),re.M|re.I): continue
        reports.append(analyze(ini,validate))
    shared=defaultdict(list)
    for r in reports:
        for p in set(r['resource_paths'].values()): shared[p].append(r['ini'])
    return dict(variants=reports,shared_resources={p:v for p,v in shared.items() if len(v)>1})

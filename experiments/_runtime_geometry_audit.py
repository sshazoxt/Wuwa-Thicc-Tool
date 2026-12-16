"""Read-only inventory of installed runtime definitions. Not a GPU interpreter.

Candidate scope is an approximation of authored includes, not active state.
No native geometry certification follows from a static scan.
"""
from collections import defaultdict
import hashlib
import os
from pathlib import Path
import re


PREFIX = re.compile(r'^(customshader|commandlist|textureoverride|shaderoverride|shaderregex|resource)(.*)$', re.I)
IA = re.compile(r'^(?:ib|vb\d+)$', re.I)
LIMIT_FILES = 4096
LIMIT_BYTES = 64 * 1024 * 1024
LIMIT_FILE = 8 * 1024 * 1024


def runtime_root(mod, explicit=None):
    if explicit:
        root = Path(explicit).resolve()
        return root if root.is_dir() and (root/'d3dx.ini').is_file() else None
    for root in Path(mod).resolve().parents:
        if (root/'d3dx.ini').is_file():
            return root
    return None


def qualified(name, namespace=''):
    name = name.strip().casefold().replace('/', '\\')
    m = PREFIX.fullmatch(name)
    if not m or not namespace or m[2].startswith('\\'):
        return name
    return m[1]+'\\'+namespace.casefold().strip('\\')+'\\'+m[2]


def parse_ini(raw):
    """Keep duplicate definitions and all named Include sections."""
    ns, sections, cur = '', [], None
    for n, line in enumerate(raw.splitlines(), 1):
        line = line.split(';', 1)[0].strip()
        if not line:
            continue
        m = re.fullmatch(r'\[([^\]]+)\]', line)
        if m:
            cur = {'name':m[1].strip(), 'rows':[]}
            sections.append(cur)
        elif cur is None:
            m = re.fullmatch(r'namespace\s*=\s*(.+)', line, re.I)
            if m: ns = m[1].strip()
        else:
            cur['rows'].append((n,line))
    return ns, sections


def inventory(root, *, max_files=LIMIT_FILES, max_bytes=LIMIT_BYTES):
    """Inspect actual manifest and candidate include graph; never execute it.

    Only the conventional DISABLED* and desktop.ini exclusion patterns are
    approximated as basename filters when explicitly declared in that Include
    section. All patterns are reported, and other patterns are not applied.
    Explicit includes may name disabled files. No loader equivalence claim.
    """
    root = Path(root).resolve()
    pending = [(root/'d3dx.ini', 'manifest')]
    seen, definitions, files, issues, exclusions = set(), defaultdict(list), {}, [], []
    total = 0
    while pending:
        path, reason = pending.pop()
        path = path.resolve()
        if path in seen: continue
        seen.add(path)
        if not path.is_relative_to(root):
            issues.append({'kind':'outside_runtime_root','from':reason}); continue
        rel = path.relative_to(root).as_posix()
        if len(seen)>max_files:
            issues.append({'kind':'file_limit','limit':max_files}); break
        try:
            size = path.stat().st_size
            if size>LIMIT_FILE or total+size>max_bytes:
                issues.append({'kind':'byte_limit','file':rel}); continue
            raw = path.read_bytes(); total += len(raw)
            if len(raw)>LIMIT_FILE or total>max_bytes:
                issues.append({'kind':'byte_limit','file':rel}); continue
            if raw.startswith((b'\xff\xfe',b'\xfe\xff')):
                data = raw.decode('utf-16')
            else:
                data = raw.decode('utf-8-sig')
        except (OSError,UnicodeError) as exc:
            issues.append({'kind':'read_error','file':rel,'error':type(exc).__name__}); continue
        digest = hashlib.sha256(raw).hexdigest(); files[rel]=digest
        ns, sections = parse_ini(data)
        for sec in sections:
            name = sec['name'].casefold()
            if name.startswith('include'):
                patterns = {v.strip().strip('"').casefold() for _,line in sec['rows'] if '=' in line for k,v in [line.split('=',1)] if k.strip().casefold()=='exclude_recursive'}
                for _,line in sec['rows']:
                    if '=' not in line: continue
                    key,value = map(str.strip,line.split('=',1)); key=key.casefold()
                    if key.startswith('exclude'):
                        exclusions.append({'file':rel,'key':key,'pattern':value}); continue
                    if key not in ('include','include_recursive'):
                        issues.append({'kind':'unsupported_include_directive','file':rel,'key':key}); continue
                    target = (path.parent/value.strip('"').replace('\\','/')).resolve()
                    if not target.is_relative_to(root):
                        issues.append({'kind':'outside_runtime_root','from':rel}); continue
                    if key=='include':
                        if target.suffix.casefold()!='.ini':
                            issues.append({'kind':'non_ini_include','from':rel}); continue
                        pending.append((target,rel))
                    elif target.is_dir():
                        # Bound pending enumeration as well as reads.
                        def on_error(exc): issues.append({'kind':'recursive_read_error','from':rel,'error':type(exc).__name__})
                        def excluded(name):
                            return ('disabled*' in patterns and name.casefold().startswith('disabled')
                                    or 'desktop.ini' in patterns and name.casefold()=='desktop.ini')
                        limit=False
                        for directory,dirs,names in os.walk(target,followlinks=False,onerror=on_error):
                            base=Path(directory)
                            dirs[:]=sorted(d for d in dirs if not excluded(d) and not (base/d).is_symlink())
                            for name in sorted(names):
                                child=base/name
                                if excluded(name) or child.suffix.casefold()!='.ini' or child.is_symlink() or child in seen:
                                    continue
                                if len(pending)>=max_files:
                                    issues.append({'kind':'recursive_file_limit','from':rel}); limit=True; break
                                pending.append((child,rel))
                            if limit: break
                    else: issues.append({'kind':'missing_recursive_directory','from':rel})
            elif PREFIX.fullmatch(name):
                definitions[qualified(name,ns)].append({'file':rel,'sha256':digest,'namespace':ns,'rows':sec['rows']})
    return {'definitions':dict(definitions),'files':files,'issues':issues,'exclusions':exclusions,'bytes_read':total}


def inspect_definition(name, inv, root):
    """Conservative closure of all run edges, with direct IA write evidence."""
    definitions=inv['definitions']; shader_hashes=inv.setdefault('_shader_hashes',{}); visited=set(); sources=[]; missing=set(); duplicates=set(); cycles=set(); ia=[]; checks=[]; aliases=[]; stages=[]; dispatch=[]; unknown=[]; shader_files=[]
    def walk(key, stack):
        if key in stack or len(stack)>=32:
            cycles.add(key); return
        if key in visited: return
        visited.add(key)
        defs=definitions.get(key,[])
        if not defs: missing.add(key); return
        if len(defs)!=1: duplicates.add(key)
        for d in defs:
            sources.append({'section':key,'file':d['file'],'sha256':d['sha256']})
            for number,line in d['rows']:
                if re.match(r'^(if\s|elif\s|else(?:\s|$)|endif$)',line,re.I):
                    continue
                if '=' not in line:
                    if not re.match(r'^(if\s|elif\s|else(?:\s|$)|endif$)',line,re.I):
                        unknown.append({'section':key,'line':number,'command':line.split()[0]})
                    continue
                k,v=map(str.strip,line.split('=',1)); k=k.casefold()
                phase='normal'
                if k.startswith(('post ','pre ')):
                    phase,k=k.split(None,1)
                item={'section':key,'file':d['file'],'line':number,'phase':phase,'key':k,'value':v}
                if k=='run': walk(qualified(v,d['namespace']),stack+[key])
                elif IA.fullmatch(k): ia.append(item)
                elif k=='checktextureoverride': checks.append(item)
                elif k.startswith('resource') or v.casefold().startswith(('copy ','copy_desc ')):
                    aliases.append(item)
                elif k in ('vs','ps','cs','hs','ds','gs'):
                    stages.append(item)
                    if v.casefold()!='null':
                        p=(Path(root)/d['file']).parent/v.strip('"').replace('\\','/')
                        p=p.resolve(); record=dict(item)
                        if p.is_relative_to(Path(root).resolve()):
                            record['shader_path']=p.relative_to(root).as_posix()
                            if p not in shader_hashes:
                                try:
                                    if p.stat().st_size>LIMIT_FILE: raise ValueError('too large')
                                    shader_hashes[p]=hashlib.sha256(p.read_bytes()).hexdigest()
                                except (OSError,ValueError): shader_hashes[p]=None
                            record['sha256']=shader_hashes[p]
                        else: record['shader_path']=None; record['sha256']=None
                        shader_files.append(record)
                elif k.startswith(('dispatch','draw')): dispatch.append(item)
                elif k.startswith(('cs-u','ps-u','om-u','so','clear','copy')):
                    aliases.append(item)
                elif not (k.startswith(('$','local $','global $','persist $','ps-t','vs-t','cs-t','vs-cb','cs-cb','ps-cb')) or re.fullmatch(r'[xyzw]\d+',k) or k in ('hash','match_first_index','match_index_count','match_priority','filter_index','handling')):
                    unknown.append(item)
    walk(name,[])
    return {'target':name,'definitions_found':len(definitions.get(name,[])), 'sources':sources,
            'missing_targets':sorted(missing),'duplicate_targets':sorted(duplicates),'cycles_or_depth':sorted(cycles),
            'ia_assignments':ia,'override_checks':checks,'resource_or_write_commands':aliases,
            'shader_stages':stages,'shader_files':shader_files,'draw_or_dispatch':dispatch,'unmodeled':unknown,
            'runtime_verified':False}


def override_candidates(inv,root):
    """No live slot hash is available: conservatively inspect all texture overrides.

    Return only counts and potentially relevant writers/unknowns, not a claim
    that these overrides would actually fire for this character.
    """
    names=[n for n in inv['definitions'] if n.startswith('textureoverride')]
    counts=defaultdict(int); flagged=[]
    for name in names:
        r=inspect_definition(name,inv,root)
        flags=[]
        for k in ('ia_assignments','resource_or_write_commands','override_checks','draw_or_dispatch','missing_targets','duplicate_targets','cycles_or_depth','unmodeled','shader_stages'):
            if r[k]: counts[k]+=1; flags.append(k)
        if flags and len(flagged)<100:
            flagged.append({'section':name,'sources':r['sources'][:10],'flags':flags,
                            'ia_assignments':r['ia_assignments'][:10],'missing_targets':r['missing_targets'][:10]})
    return {'candidate_sections':len(names),'flag_counts':dict(counts),'flagged_examples':flagged, 'flagged_examples_limit':100,
            'slot_hashes_known':False,'runtime_verified':False}


def neutral_record(evidence):
    """Proposed diagnostic record, never a canonical or writable resource."""
    return {'source_section':evidence['source_section'],'source_file':evidence['source_file'],
            'source_line':evidence['source_line'],'component':evidence['component'],
            'count':evidence['count'],'start':evidence['start'],'base_vertex':evidence['base_vertex'],
            'origin_evidence':evidence['status'],'runtime_verified':False,
            'resolved_physical_geometry_available':False,'canonical_vertex_mapping':None,
            'writable_destinations':[], 'preparation_blocking':True,
            'hazards':evidence['hazards']}

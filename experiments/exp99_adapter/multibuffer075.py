"""Read-only complex INI assembly for the normal Analyze and Viewer workflow."""
from pathlib import Path
import re
import time
import numpy as np
from ini_resolver075 import analyze


def report(ini):
    # Keep the normal reader for direct, single-buffer mods. Do not execute INI.
    p = Path(ini)
    r = analyze(p, validate=False)
    if r['structure_type'] in ('multi_buffer', 'indirect_single_buffer') or r['indirect_draws']:
        return r
    return None


def inventory(r):
    out = {}
    for d in r['draws']:
        if d['validation'] not in ('valid', 'size_validated'):
            continue
        label = d['label'] or d['source_section']
        name = 'Component %d.%s [%s:%d]' % (d['component'], label, Path(d['source_file']).name, d['source_line'])
        if name in out:
            old = out[name]
            if all(old[k] == d[k] for k in ('position','index','start','count','base_vertex','conditions')):
                continue
            base = name; n = 2
            while name in out:
                name = '%s (%d)' % (base,n); n += 1
        out[name] = d
    return out


def default_reference(r, entries):
    from anatomical_reconstruction import expression, tri, UNKNOWN
    env = {'$'+k:v for k,v in r['variables'].items()}
    env = {k:float(v) for k,v in env.items()}
    ini = Path(r['ini'])
    # Companion INIs may declare namespaced defaults. Do not merge geometry
    # from other entry points or assume runtime values from unknown shaders.
    for folder in (ini.parent, ini.parent.parent):
        for f in folder.glob('*.ini'):
            if f == ini or 'disabled' in f.name.lower(): continue
            raw = f.read_text(encoding='utf-8-sig',errors='replace')
            ns = re.search(r'^\s*namespace\s*=\s*([^;\r\n]+)',raw,re.M|re.I)
            if not ns: continue
            for m in re.finditer(r'^\s*global\s+(?:persist\s+)?\$(\w+)\s*=\s*(-?\d+(?:\.\d+)?)',raw,re.M|re.I):
                env.setdefault('$\\'+ns[1].strip().lower()+'\\'+m[1].lower(),float(m[2]))
    env.update({'$mod_enabled':1,'$object_detected':1,'$active':1})
    active=[]; uncertain=[]; duplicates=[]; seen=set()
    for name,d in entries.items():
        if not d['visible']: continue
        vals=[]
        for guard in d['conditions']:
            g=re.sub(r'\bNOT\b','!',guard); g=re.sub(r'\bAND\b','&&',g); g=re.sub(r'\bOR\b','||',g)
            # A skeleton availability test is an offline readiness condition,
            # not evidence about a particular game's live state.
            g=re.sub(r'\bResource\w*Skeleton\w*\s*!==\s*null\b','1',g,flags=re.I)
            vals.append(tri(expression(g,env)))
        if any(v is False for v in vals): continue
        if any(v is UNKNOWN for v in vals): uncertain.append(name); continue
        key=tuple(d[k] for k in ('position','index','start','count','base_vertex'))
        if key in seen: duplicates.append(name); continue
        seen.add(key); active.append(name)
    return dict(active=active, uncertain=uncertain, duplicates=duplicates, layouts={},notes=['Offline defaults; unknown runtime conditions omitted.'])


def mesh_arrays(r, entries, names, original=False):
    formats={str(Path(p)):r['resources'][n].get('format','').upper() for n,p in r['resource_paths'].items() if r['resources'][n].get('format','').upper() in ('DXGI_FORMAT_R32_UINT','DXGI_FORMAT_R16_UINT')}
    positions={}; indices={}
    for name in names:
        d=entries[name]; pp=Path(d['position']); ip=Path(d['index']); width=formats.get(str(ip))
        if pp not in positions:
            src=Path(str(pp)+'.orig') if original else pp
            if not src.is_file(): raise ValueError('Missing geometry: '+str(src))
            p=np.fromfile(src,dtype='<f4')
            if not p.size or p.size%3 or not np.isfinite(p).all(): raise ValueError('Invalid positions: '+str(src))
            positions[pp]=p.reshape(-1,3)
        if ip not in indices:
            dtype={'DXGI_FORMAT_R32_UINT':'<u4','DXGI_FORMAT_R16_UINT':'<u2'}.get(width)
            if dtype is None: raise ValueError('Unsupported index format: '+str(ip))
            indices[ip]=np.fromfile(ip,dtype=dtype)
        p=positions[pp]; idx=indices[ip]; s,c=d['start'],d['count']
        if s<0 or c<=0 or c%3 or s+c>len(idx): raise ValueError('Invalid range: '+name)
        t=idx[s:s+c].astype(np.int64)+d['base_vertex']
        if t.min()<0 or t.max()>=len(p): raise ValueError('Invalid vertex reference: '+name)
        ids,local=np.unique(t,return_inverse=True)
        yield name,p[ids],local.reshape(-1,3),ids


def diagnostic(mod, ini, r):
    from cache_storage import read_section
    from thicc_edit import DEFAULT_CFG
    import copy
    t=time.perf_counter(); entries=inventory(r)
    if not entries: raise ValueError('Complex INI detected, but no geometry could be resolved.')
    cfg=copy.deepcopy(DEFAULT_CFG); cfg.update(read_section(mod,'thicc.json',{}) or {})
    rows=[]; meta={}; evidence={}
    for name,p,tri,ids in mesh_arrays(r,entries,entries):
        d=entries[name]; role='frozen' if d['component'] in (0,1,2) else 'garment'
        for key,value in (('skin','skin'),('freeze','frozen'),('move','garment')):
            if name in cfg.get(key,[]): role=value; break
        rows.append((name,role,float(p[:,2].min()),float(p[:,2].max()),len(ids),''))
        meta[name]=dict(line=d['source_line'],visible=d['visible'],draw='%d, %d, %d'%(d['count'],d['start'],d['base_vertex']),component=d['component'],source_file=d['source_file'],position=d['position'],index=d['index'])
        evidence[name]=dict(role='unresolved',score=None,coverage=None,contributions={})
    ref=default_reference(r,entries)
    warnings=['Complex INI: geometry available for inspection; anatomical recognition, visibility editing and morphology are not enabled for this structure yet.']
    if len(entries)<len(r['draws']): warnings.append('Some draws were unresolved or repeated; inspect diagnostic output.')
    print('[075] %s | %d resolved parts | %d buffer pairs | %d default draws | %d uncertain'%(r['structure_type'],len(entries),len(r['buffer_pairs']),len(ref['active']),len(ref['uncertain'])),flush=True)
    print('[Patch 075] Integrated Multi-Buffer Geometry Discovery completed.',flush=True)
    return dict(parts=rows, cfg=cfg, draw_meta=meta, role_evidence=evidence, ready=False, landmarks={},natural={},warnings=warnings, subparts={},split_parents=[],full_body=ref,ini=str(ini),height=None,stickman=False,skeleton_status='pending',arf_recovered=[],structure075=r['structure_type'],_cache=dict(source='real',seconds=time.perf_counter()-t))


def viewer(ini,names,mode,preview_positions,include_ids):
    r=report(ini)
    if r is None: return None
    if preview_positions is not None or mode not in (None,'Current','Original'):
        raise ValueError('Complex INI: only Current and verified Original geometry are available.')
    entries=inventory(r); out=[]
    for name,p,t,ids in mesh_arrays(r,entries,names,original=mode=='Original'):
        item=(name,p,t,None if mode!='Original' else p)
        out.append(item+(ids,) if include_ids else item)
    return out

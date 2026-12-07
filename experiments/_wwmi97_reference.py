"""Experiment-only canonical INI construction; no publication or cache routing."""
from pathlib import Path
from collections import defaultdict
import hashlib, re
from _wwmi97_geometry import _palettes
TEXTURES = set()
def _sha(data): return hashlib.sha256(data).hexdigest()

def _default_states(report, metadata, family):
    from anatomical_reconstruction import expression, tri, UNKNOWN
    env = {'$'+k:float(v) for k,v in report['variables'].items()}
    ini = Path(report['ini'])
    for folder in {ini.parent,family}:
        for path in sorted(folder.glob('*.ini')):
            if path == ini or 'disabled' in path.name.casefold(): continue
            text = path.read_text(encoding='utf-8-sig',errors='replace')
            ns = re.search(r'^\s*namespace\s*=\s*([^;\r\n]+)',text,re.I|re.M)
            if not ns: continue
            for match in re.finditer(r'^\s*global\s+(?:persist\s+)?\$(\w+)\s*=\s*(-?\d+(?:\.\d+)?)',text,re.I|re.M):
                env.setdefault('$\\'+ns[1].strip().casefold()+'\\'+match[1].casefold(),float(match[2]))
    env.update({'$mod_enabled':1,'$object_detected':1,'$active':1})
    for key in env:
        if re.fullmatch(r'\$merge_status_id(?:_\d+)?',key): env[key]=2
    palettes = _palettes(report)
    result = {}
    for name,d in metadata.items():
        values=[]
        for guard in d['conditions']:
            guard=re.sub(r'\bNOT\b','!',guard);guard=re.sub(r'\bAND\b','&&',guard);guard=re.sub(r'\bOR\b','||',guard)
            # Offline readiness is available only for the declared and
            # validated remapped skeleton; other runtime conditions stay unknown.
            def skeleton_ready(m):
                return '1' if m[1].casefold() in palettes or m[1].casefold() == 'resourcemergedskeleton' else m[0]
            guard=re.sub(r'\b(Resource\w*Skeleton\w*)\s*!==\s*null\b',skeleton_ready,guard,flags=re.I)
            values.append(tri(expression(guard,env)))
        result[name] = 'inactive' if any(v is False for v in values) else 'unknown' if any(v is UNKNOWN for v in values) else 'active'
    return result


def _ini(g, family):
    report = g.report
    state = _default_states(report,g.metadata,family)
    lines = ['; Canonical CPU geometry; the original INI remains authoritative.']
    for resource,filename,fmt,stride in (
        ('ResourcePositionBuffer','Position.buf','R32G32B32_FLOAT',12),
        ('ResourceVectorBuffer','Vector.buf','R8G8B8A8_SNORM',8),
        ('ResourceIndexBuffer','Index.buf','R32_UINT',None),
        ('ResourceBlendBuffer','Blend.buf','R8_UINT',16),
        ('ResourceBlendRemapVertexVGBuffer','BlendRemapVertexVG.buf','R16_UINT',None),
        ('ResourceTexCoordBuffer','TexCoord.buf','R32G32_FLOAT',8)):
        lines.extend(['['+resource+']','type = Buffer','format = DXGI_FORMAT_'+fmt])
        if stride is not None: lines.append('stride = '+str(stride))
        lines.extend(['filename = Meshes/'+filename,''])
    texture_names = {}
    for key,p in report['resource_paths'].items():
        path = Path(p).resolve()
        if path.suffix.casefold() not in TEXTURES or not path.is_relative_to(family): continue
        name='ResourceTexture_'+re.sub(r'[^a-zA-Z0-9_]','_',key)+'_'+_sha(key.encode())[:8]
        texture_names[key]=name
        lines.extend(['['+name+']','filename = '+str(path).replace('\\','/')])
        fmt=report['resources'][key].get('format')
        if fmt: lines.append('format = '+fmt)
        lines.append('')
    by_component=defaultdict(list)
    for name,d in g.metadata.items(): by_component[d['component']].append(name)
    mapping={}
    for comp,names in sorted(by_component.items()):
        lines.extend(['[TextureOverrideComponent%d]'%comp,'vb0 = ResourcePositionBuffer','vb1 = ResourceVectorBuffer','vb2 = ResourceTexCoordBuffer','vb4 = ResourceBlendBuffer','ib = ResourceIndexBuffer'])
        for name in names:
            d=g.metadata[name]; offset,count=g.draws[name]
            if state[name] != 'active':
                lines.append('if '+('0' if state[name]=='inactive' else '$unresolved_runtime_state'))
            # Reset per-draw texture bindings; preserve unresolved alternatives.
            for slot in range(16):
                k='ps-t%d'%slot
                values=d['bindings'].get(k,[])
                possible=sorted({texture_names[v] for v in values if v in texture_names})
                lines.append(k+' = null')
                if len(possible)==1 and len(values)==1:
                    lines.append(k+' = '+possible[0])
                elif possible:
                    for i,p in enumerate(possible):
                        lines.append(('if ' if i==0 else 'elif ')+'$unresolved_texture_state == '+str(i+1))
                        lines.append(k+' = '+p)
                    lines.append('endif')
            lines.append('; Draw '+name)
            line=len(lines)+1
            lines.append(('' if d['visible'] else '; ')+'drawindexed = %d, %d, 0'%(count,offset))
            mapping[name]={'source':d['source_file'],'line':d['source_line'],'canonical_line':line,
                           'count':d['count'],'start':d['start'],'base_vertex':d['base_vertex']}
            if state[name]!='active': lines.extend(['else','endif'])
        lines.append('')
    return ('\n'.join(lines)+'\n').encode('utf-8'),mapping,sorted({str(Path(report['resource_paths'][k]).resolve()) for k in texture_names}),state



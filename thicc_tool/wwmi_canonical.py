"""Canonical INI construction for shared analysis."""
from pathlib import Path
from collections import defaultdict
import re
from wwmi_geometry import _palettes

def default_environment(report, family, *, conflicts=None):
    env = {'$'+k:float(v) for k,v in report['variables'].items()}
    ini = Path(report['ini'])
    for folder in sorted({ini.parent,family}):
        for path in sorted(folder.glob('*.ini')):
            if path == ini or 'disabled' in path.name.casefold(): continue
            text = path.read_text(encoding='utf-8-sig',errors='replace')
            ns = re.search(r'^\s*namespace\s*=\s*([^;\r\n]+)',text,re.I|re.M)
            if not ns: continue
            for match in re.finditer(r'^\s*global\s+(?:persist\s+)?\$(\w+)\s*=\s*(-?\d+(?:\.\d+)?)',text,re.I|re.M):
                key = '$\\'+ns[1].strip().casefold()+'\\'+match[1].casefold()
                value = float(match[2])
                if conflicts is not None and key in env and env[key] != value:
                    conflicts.add(key)
                env.setdefault(key, value)
    env.update({'$mod_enabled':1,'$object_detected':1,'$active':1})
    for key in env:
        if re.fullmatch(r'\$merge_status_id(?:_\d+)?',key): env[key]=2
    return env


def _default_states(report, metadata, family, *, environment=None):
    from wwmi_ini import expression, tri, UNKNOWN
    env = environment if environment is not None else report.get('default_environment')
    if env is None:
        env = default_environment(report, family)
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


# Only a declared, namespaced scalar equality common to every authored live
# draw can be used as an offline body selector. Never solve arbitrary runtime
# predicates, internal outfit toggles or conflicting namespace declarations.
_SELECTOR = re.compile(r"(\$\\[\w\\.]+)\s*==\s*(-?\d+(?:\.\d+)?)", re.I)


def body_default_states(report, metadata, family):
    """Return virtual states and evidence without changing the authored env."""
    original = _default_states(report, metadata, family)
    live = [name for name, d in metadata.items() if d['visible']]
    if not live or any(original[n] != 'inactive' for n in live):
        return original, {}
    env = report.get('default_environment')
    if env is None:
        return original, {}
    conflicts = set(report.get('namespace_conflicts', ()))
    common = None
    for name in live:
        matches = set()
        for guard in metadata[name]['conditions']:
            m = _SELECTOR.fullmatch(guard.strip())
            if m:
                key, value = m[1].casefold(), float(m[2])
                if key in env and key not in conflicts and env[key] != value:
                    matches.add((key, value))
        common = matches if common is None else common & matches
    # Multiple possible selector changes are ambiguous; stay conservative.
    if not common or len(common) != 1:
        return original, {}
    key, value = next(iter(common))
    virtual = dict(env, **{key: value})
    states = _default_states(report, metadata, family, environment=virtual)
    if not any(states[n] == 'active' for n in live):
        return original, {}
    return states, {key: {'original': env[key], 'selected': value}}


def canonical_ini(g, family, *, selected_body=False, activation=None):
    report = g.report
    if selected_body:
        state, changes = body_default_states(report, g.metadata, family)
        if activation is not None:
            activation.update(changes)
    else:
        state = _default_states(report,g.metadata,family)
    lines = ['; Canonical CPU geometry; the original INI remains authoritative.']
    for resource,filename,fmt,stride in (
        ('ResourcePositionBuffer','Position.buf','R32G32B32_FLOAT',12),
        ('ResourceVectorBuffer','Vector.buf','R8G8B8A8_SNORM',8),
        ('ResourceIndexBuffer','Index.buf','R32_UINT',None),
        ('ResourceBlendBuffer','Blend.buf','R8_UINT',16),
        ('ResourceBlendRemapVertexVGBuffer','BlendRemapVertexVG.buf','R16_UINT',None),
        ('ResourceTexCoordBuffer','TexCoord.buf','R32G32_FLOAT',8)):
        if resource == 'ResourceTexCoordBuffer' and g.texcoords is None:
            continue
        lines.extend(['['+resource+']','type = Buffer','format = DXGI_FORMAT_'+fmt])
        if stride is not None: lines.append('stride = '+str(stride))
        lines.extend(['filename = Meshes/'+filename,''])
    by_component=defaultdict(list)
    for name,d in g.metadata.items(): by_component[d['component']].append(name)
    for comp,names in sorted(by_component.items()):
        lines.extend(['[TextureOverrideComponent%d]'%comp,'vb0 = ResourcePositionBuffer','vb1 = ResourceVectorBuffer', *(['vb2 = ResourceTexCoordBuffer'] if g.texcoords is not None else []), 'vb4 = ResourceBlendBuffer','ib = ResourceIndexBuffer'])
        for name in names:
            d=g.metadata[name]; offset,count=g.draws[name]
            if state[name] != 'active':
                lines.append('if '+('0' if state[name]=='inactive' else '$unresolved_runtime_state'))
            lines.append('; Draw '+name)
            lines.append(('' if d['visible'] else '; ')+'drawindexed = %d, %d, 0'%(count,offset))
            if state[name]!='active': lines.extend(['else','endif'])
        lines.append('')
    return ('\n'.join(lines)+'\n').encode('utf-8'), state

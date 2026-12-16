"""Read-only authored binding provenance. Not a runtime or production resolver."""
from collections import defaultdict
import re

from wwmi_draw_resources import GEOMETRY_SLOTS, DRAW, COMP, section_values

SLOTS = tuple(GEOMETRY_SLOTS)
UNKNOWN = frozenset({'unknown'})


def _merge(states):
    return {k: frozenset().union(*(s.get(k, UNKNOWN) for s in states))
            for k in set().union(*(s.keys() for s in states))}


def collect(sections, hooks, resources):
    """Conservative unions of authored branches, including implicit else.

    Two tracks: authored assignments alone, and a strict track invalidating
    provenance at uninspected external operations. No feasibility pruning.
    """
    observations = defaultdict(list)
    tracked = set(SLOTS)
    for rows in sections.values():
        for _, line, _ in rows:
            if line.startswith(';') or '=' not in line:
                continue
            key, value = map(str.strip, line.casefold().split('=', 1))
            if key.startswith('resource') or re.fullmatch(r'(?:ib|vb\d+)', key):
                tracked.add(key)
    initial = {k: frozenset({'resource:'+k}) for k in resources}
    initial.update({k: frozenset({'entry:'+k}) for k in SLOTS})
    for k in tracked:
        initial.setdefault(k, UNKNOWN)

    def value_of(value, state):
        if value == 'null':
            return frozenset({'null'})
        if value.startswith('ref '):
            return state.get(value[4:].strip(), UNKNOWN)
        if value.startswith('copy '):
            # A copy may have a different lifetime/storage than the input.
            return frozenset('copy:'+x for x in state.get(value[5:].strip(), UNKNOWN))
        return state.get(value, UNKNOWN)

    def walk(name, hook, state, strict, hazards, stack):
        state, strict, hazards = dict(state), dict(strict), set(hazards)
        branches = []
        def hazard(reason):
            hazards.add(reason)
            strict.update({k: UNKNOWN for k in tracked})
        if name not in sections or name in stack or len(stack) >= 32:
            hazard('uninspected_run:'+name)
            # Preserve authored track only as a hypothesis, not a certificate.
            return state, strict, hazards
        for number, line, source in sections[name]:
            low = line.casefold().strip()
            hidden = bool(re.match(r'^;\s*drawindexed\s*=', low))
            if low.startswith(';') and not hidden:
                continue
            if hidden:
                low = low.lstrip('; ').split(';',1)[0].strip()
            if low.startswith('if '):
                branches.append((dict(state),dict(strict),set(hazards),[],False))
                continue
            if low.startswith(('elif ', 'else if ')) or low == 'else':
                if not branches:
                    hazard('orphan_branch'); continue
                a,b,h,ends,_ = branches[-1]
                ends.append((state,strict,hazards))
                branches[-1]=(a,b,h,ends,low=='else')
                state,strict,hazards=dict(a),dict(b),set(h)
                continue
            if low == 'endif':
                if not branches:
                    hazard('orphan_endif'); continue
                a,b,h,ends,has_else=branches.pop()
                ends.append((state,strict,hazards))
                if not has_else: ends.append((a,b,h))
                state=_merge([x[0] for x in ends]); strict=_merge([x[1] for x in ends])
                hazards=set().union(*(x[2] for x in ends))
                continue
            if '=' not in low:
                if low: hazard('unsupported_statement:'+low)
                continue
            key,value=map(str.strip,low.split('=',1))
            if key=='run':
                state,strict,hazards=walk(value,hook,state,strict,hazards,stack+[name]); continue
            if key=='checktextureoverride':
                hazard('checktextureoverride:'+value); continue
            if key.startswith('post ') and key[5:].strip() in tracked:
                hazard('deferred_binding:'+key[5:].strip()); continue
            if key in tracked:
                state[key]=value_of(value,state); strict[key]=value_of(value,strict); continue
            if key=='drawindexed' and DRAW.fullmatch(value):
                observations[(hook,name,source,number)].append({
                    'authored':{k:sorted(state.get(k,UNKNOWN)) for k in SLOTS},
                    'strict':{k:sorted(strict.get(k,UNKNOWN)) for k in SLOTS},
                    'hazards':sorted(hazards), 'hidden':hidden})
                continue
            # Metadata and scalar assignments don't bind IA streams. Unknown
            # commands are uncertainty, not evidence of native geometry.
            if key in ('hash','match_first_index','match_index_count','match_priority','handling','filter_index') or key.startswith('$') or key.startswith(('ps-t','vs-cb','cs-','blend','depth','rasterizer','topology','vs','ps','cs','dispatch')):
                continue
            if re.fullmatch(r'(?:global|local|persist|post)\s+.*',key) and '$' in key:
                continue
            hazard('unmodeled_command:'+key)
        if branches:
            hazard('unclosed_branch')
        return state,strict,hazards

    for hook in hooks:
        walk(hook,hook,initial,initial,set(),[])
    return observations


def evidence_for(draw, sections, observations):
    hook = 'textureoverridecomponent'+str(draw['component'])
    rows = observations.get((hook,draw['source_section'],draw['source_file'],draw['source_line']),[])
    meta = section_values(sections.get(hook,[]))
    try:
        start,count=int(meta['match_first_index']),int(meta['match_index_count'])
        contained = (draw['base_vertex']==0 and draw['count']>0 and draw['count']%3==0
                     and start<=draw['start'] and draw['start']+draw['count']<=start+count)
    except (ValueError,KeyError):
        contained=False
    def entry(track):
        return bool(rows) and all(all(r[track][k]==['entry:'+k] for k in SLOTS) for r in rows)
    authored, strict=entry('authored'),entry('strict')
    hazards=sorted({h for r in rows for h in r['hazards']})
    if strict and authored and contained and not hazards and draw.get('visible',True):
        status='incoming_geometry_evidence'
    elif authored and contained:
        status='incoming_geometry_candidate_runtime_unverified'
    elif rows and any(any(any(x.startswith('resource:') or x.startswith('copy:') for x in r['authored'][k]) for k in SLOTS) for r in rows):
        status='replacement_or_mixed_candidate'
    else:
        status='insufficient_evidence'
    return {'status':status,'component':draw['component'],'source_section':draw['source_section'],
            'source_file':draw['source_file'],'source_line':draw['source_line'],
            'count':draw['count'],'start':draw['start'],'base_vertex':draw['base_vertex'],
            'match_range_contained':contained,'authored_incoming':authored,'strict_incoming':strict,
            'observations':rows,'hazards':hazards}

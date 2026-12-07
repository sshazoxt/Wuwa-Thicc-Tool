"""071: read-only viewer assembly and per-instance resolution cache.

Offline texture layouts are inferred from explicit INI conditions. They are not
live game state; unresolved conditions stay unresolved. ARF is not modified.
"""
import hashlib
import os
import re
import time
from anatomical_reconstruction import (ASSIGN, UNKNOWN, both, expression,
                                      sections, standalone_guards, tri)

_FORMAT = re.compile(r'\bps-t(\d+)\s*->\s*format\b', re.I)
_EQUAL = re.compile(r'\bps-t(\d+)\s*->\s*format\s*==\s*(\d+)\b', re.I)
_COMPONENT = re.compile(r'textureoverridecomponent\d+', re.I)


def primary_layout(lines):
    """First explicit multi-slot conjunction in this component, not a mod name.

    No inference from OR branches, negation or game-dependent scalar predicates.
    Unspecified texture slots represent unbound slots in this offline profile.
    """
    for _, line in lines:
        m = re.match(r'^if\s+(.+)$', line, re.I)
        if not m:
            continue
        terms = m.group(1).split('&&')
        matches = [_EQUAL.fullmatch(t.strip()) for t in terms]
        if len(matches) < 2 or not all(matches):
            continue
        profile = {int(x.group(1)): int(x.group(2)) for x in matches}
        if len(profile) == len(matches):
            return profile
    return None


def reconstruct_viewer(ini, meta):
    """Viewer-only default assembly, with an inferred primary texture pass."""
    sec = sections(ini)
    by = {}
    for name, lines in sec:
        by.setdefault(name, []).append(lines)
    guards = standalone_guards(sec)
    env = {}
    active, uncertain, notes = set(), set(), set()
    mapped = {int(v['line']): n for n, v in meta.items()}
    layouts = {}

    def evaluate(text, layout):
        if layout is not None:
            text = _FORMAT.sub(lambda m: str(layout.get(int(m.group(1)), -1)), text)
        return expression(text, env)

    def execute(lines, outer=True, depth=0, layout=None):
        if depth > 12:
            notes.add('CommandList recursion limit')
            return
        stack = []
        state = outer
        for lineno, s in lines:
            m = re.match(r'^(if|elif|else|endif)\b\s*(.*)$', s, re.I)
            if m:
                cmd, cond = m.group(1).lower(), m.group(2)
                if cmd == 'if':
                    if lineno in guards and state is not False:
                        v = True
                    else:
                        v = tri(evaluate(cond, layout)) if state is not False else False
                    stack.append([state, v])
                    state = both(state, v)
                elif not stack:
                    notes.add('Unbalanced condition at line %s' % lineno)
                elif cmd == 'endif':
                    state = stack.pop()[0]
                else:
                    parent, taken = stack[-1]
                    remaining = UNKNOWN if taken is UNKNOWN else not taken
                    v = True if cmd == 'else' else (tri(evaluate(cond, layout)) if parent is not False and remaining is not False else False)
                    state = both(parent, both(remaining, v))
                    stack[-1][1] = True if taken is True or v is True else UNKNOWN if taken is UNKNOWN or v is UNKNOWN else False
                continue
            if state is False:
                continue
            if lineno in mapped:
                (active if state is True else uncertain).add(mapped[lineno])
                continue
            a = ASSIGN.match(s)
            if a:
                if not s.lower().startswith('post '):
                    env[a.group(1).lower()] = evaluate(a.group(2), layout) if state is True else UNKNOWN
                continue
            r = re.match(r'run\s*=\s*(\S+)', s, re.I)
            if r:
                target = r.group(1).lower()
                if target.startswith(('commandlist', 'customshader')) and target in by:
                    if len(by[target]) == 1:
                        execute(by[target][0], state, depth + 1, layout)
                    else:
                        notes.add('Ambiguous CommandList: ' + target)
    for lines in by.get('constants', []):
        execute(lines)
    ready = {'$mod_enabled': 1, '$object_detected': 1, '$active': 1}
    env.update(ready)
    for k in list(env):
        if re.fullmatch(r'\$merge_status_id(?:_\d+)?', k):
            env[k] = 2
    for lines in by.get('present', []):
        execute(lines)
    env.update(ready)
    # Present resets merge status for the next game frame. Offline geometry is
    # already assembled; do not re-enter the GPU skeleton merger.
    for k in list(env):
        if re.fullmatch(r'\$merge_status_id(?:_\d+)?', k):
            env[k] = 2
    for name, lines in sec:
        if _COMPONENT.fullmatch(name):
            layout = primary_layout(lines)
            if layout is not None:
                layouts[name] = layout
            execute(lines, layout=layout)
    active = {n for n in active if meta[n].get('visible', True)}
    uncertain = {n for n in uncertain - active if meta[n].get('visible', True)}
    # Identical ranges can be emitted by separate rendering passes. Display
    # each range once, preserving INI order and explicit visibility.
    seen, names, duplicates = set(), [], []
    for n in meta:
        if n not in active:
            continue
        fields = meta[n]['draw'].split(',')
        key = (int(fields[0].split('=')[-1]), int(fields[1]), int(fields[2]) if len(fields) > 2 else 0)
        if key in seen:
            duplicates.append(n)
            continue
        seen.add(key)
        names.append(n)
    return dict(active=names, uncertain=[n for n in meta if n in uncertain],
                notes=sorted(notes), layouts=layouts, duplicates=duplicates)


def resolve(ini, parse_draws, cache):
    """Cache only viewer selection, invalidated by any INI content change."""
    started = time.perf_counter()
    with open(ini, 'rb') as f:
        key = (os.path.abspath(ini), hashlib.sha256(f.read()).digest())
    fingerprint = time.perf_counter() - started
    if cache and cache[0] == key:
        return cache[1], cache, dict(hit=True, fingerprint=fingerprint, parsing=0., reconstruction=0.)
    t = time.perf_counter()
    meta = {}
    parse_draws(ini, metadata=meta)
    parsing = time.perf_counter() - t
    t = time.perf_counter()
    reference = reconstruct_viewer(ini, meta)
    reconstruction = time.perf_counter() - t
    with open(ini, 'rb') as f:
        if hashlib.sha256(f.read()).digest() != key[1]:
            raise RuntimeError('INI changed while resolving Full Body; retry.')
    return reference, (key, reference), dict(hit=False, fingerprint=fingerprint, parsing=parsing, reconstruction=reconstruction)

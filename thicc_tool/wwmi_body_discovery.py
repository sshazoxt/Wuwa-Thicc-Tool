"""Read-only universal body discovery promoted from experiment 101.

This is the resource-input boundary, not an anatomical detector or cache.
Existing single-body processing keeps its current reader until body selection
is integrated. No mod files, cache entries or numerical buffers are written.
"""
import hashlib
import json
import os
import re
from collections import defaultdict
from pathlib import Path

from wwmi_draw_resources import analyze, SEC, COMP, section_values, declared_buffer, geometry_draws, proven_unreachable

def iter_ini_files(root, *, on_error=None):
    """Enumerate enabled INIs without following directory/file symlinks."""
    root = Path(root).resolve()
    for directory, dirs, names in os.walk(root, followlinks=False, onerror=on_error):
        base = Path(directory)
        dirs[:] = sorted(name for name in dirs
                         if 'disabled' not in name.casefold()
                         and not (base / name).is_symlink())
        for name in sorted(names):
            path = base / name
            try:
                if (path.suffix.casefold() == '.ini' and 'disabled' not in name.casefold()
                        and not path.is_symlink() and path.is_file()
                        and path.resolve().is_relative_to(root)):
                    yield path
            except OSError as exc:
                if on_error is not None:
                    on_error(exc)


def files(root, *, on_error=None):
    return sorted(iter_ini_files(root, on_error=on_error))


def include_children(path, directive, target, root):
    """Shared enabled-entry/explicit-dependency policy (02K-A)."""
    directive = directive.casefold()
    children = [target] if directive == 'include' else files(target) if directive == 'include_recursive' else []
    for child in children:
        if child.is_relative_to(root) and any(
                'disabled' in x.casefold() for x in child.relative_to(root).parts[:-1]):
            continue
        if 'disabled' in child.name.casefold() and not (
                directive == 'include' and 'disabled' not in path.name.casefold()
                and child.suffix.casefold() == '.ini'):
            continue
        yield child


def source_buffer_declarations(root):
    """Inventory physical buffer declarations without executing render commands.

    Scan individual INI sections (legacy duplicate names are allowed here),
    including explicitly enabled dependencies. Only local files can become
    part of a relocatable UID. Geometry bindings also establish buffer intent.
    """
    from wwmi_ini import sections as local_sections
    root = Path(root).resolve()
    pending = list(files(root)); seen = set(); positive = set(); negative = set()
    while pending:
        ini = pending.pop().resolve()
        if ini in seen or not ini.is_relative_to(root) or not ini.is_file():
            continue
        seen.add(ini)
        rows = local_sections(ini)
        bound = set()
        for _, lines in rows:
            for _, line in lines:
                m = re.fullmatch(r'(?:ib|vb[0-9]+)\s*=\s*(?:(?:ref|copy)\s+)?(resource\S+)', line, re.I)
                if m:
                    bound.add(m[1].casefold())
        for name, lines in rows:
            values = section_values([(n, line, str(ini)) for n, line in lines])
            if name == 'include':
                for _, line in lines:
                    if '=' not in line:
                        continue
                    directive, value = map(str.strip, line.split('=', 1))
                    target = (ini.parent / value.strip('"').replace('\\', '/')).resolve()
                    pending.extend(include_children(ini, directive, target, root))
            if not name.startswith('resource') or 'filename' not in values:
                continue
            # Preserve the lexical filename for symlink checks at the UID boundary.
            path = Path(os.path.abspath(ini.parent / values['filename'].strip('"').replace('\\', '/')))
            if not path.is_relative_to(root) or not path.resolve().is_relative_to(root):
                continue
            if declared_buffer(values) or name in bound:
                positive.add(path)
            elif values.get('type'):
                negative.add(path)
    return positive, negative - positive


def sections(path, seen=None, stack=None, *, root=None):
    # Repeatable control sections may occur more than once. Never merge
    # competing resource declarations or override hooks by guesswork.
    seen=set() if seen is None else seen
    stack=set() if stack is None else stack
    path=Path(path).resolve()
    root=Path(root).resolve() if root is not None else path.parent
    if path in stack: raise ValueError('Include cycle: '+str(path))
    if path in seen: return {}
    seen.add(path); stack.add(path); out={}; cur=None
    for n,raw in enumerate(path.read_text(encoding='utf-8-sig',errors='replace').splitlines(),1):
        line=raw.strip()
        if not line or not line.startswith(';') and not line.split(';',1)[0].strip(): continue
        if not line.startswith(';'): line=line.split(';',1)[0].strip()
        m=SEC.fullmatch(line)
        if m:
            cur=m[1].casefold()
            if cur in out and cur not in ('constants','present','include'): raise ValueError('Duplicate section: '+cur)
            out.setdefault(cur,[])
        elif cur is not None: out[cur].append((n,line,str(path)))
    for _,line,_ in out.pop('include',[]):
        if line.startswith(';') or '=' not in line: continue
        k,v=map(str.strip,line.split('=',1)); target=(path.parent/v.strip('"').replace('\\','/')).resolve()
        for child in include_children(path, k, target, root):
            for name,rows in sections(child,seen,stack,root=root).items():
                if name in out and name not in ('constants','present'): raise ValueError('Duplicate included section: '+name)
                out.setdefault(name,[]).extend(rows)
    stack.remove(path)
    return out


def _relative(path, root):
    if path is None:
        return None
    try:
        return os.path.relpath(path, root).replace('\\', '/')
    except ValueError:  # Windows resource on a different drive
        return Path(path).as_posix()


def body_key(ini, namespace, object_hash):
    """Stable logical identity, not a geometry/content hash or an ordinal."""
    scope = [ini, namespace.casefold(), object_hash.casefold()]
    return hashlib.sha256(json.dumps(scope, ensure_ascii=False, separators=(',', ':')).encode('utf-8')).hexdigest()


def morphology_groups(bodies, physical):
    """Connected components of shared writable Position/Vector destinations."""
    by_id = {b['id']: b for b in bodies}
    edges = {k: set() for k in by_id}
    for owners in physical.values():
        owners = set(owners)
        for owner in owners:
            edges[owner].update(owners - {owner})
    remaining = set(edges)
    groups = []
    while remaining:
        seed = min(remaining)
        members, pending = set(), [seed]
        while pending:
            node = pending.pop()
            if node not in members:
                members.add(node)
                pending.extend(edges[node] - members)
        remaining.difference_update(members)
        keys = sorted(by_id[k]['body_key'] for k in members)
        group_id = hashlib.sha256(json.dumps(keys, separators=(',', ':')).encode()).hexdigest()
        shared = sorted(path for path, owners in physical.items()
                        if len(set(owners) & members) > 1)
        groups.append({'group_key': group_id, 'members': sorted(members),
                       'body_keys': keys, 'shared_physical_buffers': shared,
                       'linked': len(members) > 1,
                       'inventory_complete': all(not by_id[k]['errors'] for k in members)})
    return groups


def discover_bodies(root, *, validate=True):
    """Return (JSON-compatible inventory, resolved reports keyed by body ID).

    validate=False checks buffer sizes/ranges without reading index bytes.
    Canonical loading still validates numeric indices and bone namespaces.
    All discovered draw records are retained, including invalid/hidden draws;
    a candidate with unresolved geometry is not silently declared ready.
    """
    from wwmi_geometry import canonical_resource_layout, named_draws, _palette_specs
    root = Path(root).resolve()
    if not root.is_dir():
        raise NotADirectoryError(root)
    def rel(path):
        return _relative(path, root)
    inventory, bodies, issues = [], [], []
    physical = defaultdict(set)
    parsed, included, env, reports = {}, set(), {}, {}
    namespace_conflicts = set()
    for ini in files(root, on_error=lambda exc: issues.append(str(exc))):
        item = {'ini': rel(ini), 'namespace': '', 'classification': 'auxiliary',
                'errors': [], 'textual_indexed_draws': 0, 'overlay_2d_hint': False}
        inventory.append(item)
        try:
            text = ini.read_text(encoding='utf-8-sig', errors='replace')
            ns = re.search(r'^\s*namespace\s*=\s*([^;\r\n]+)', text, re.I | re.M)
            namespace = ns[1].strip() if ns else ''
            item['namespace'] = namespace
            for m in re.finditer(r'^\s*global\s+(?:persist\s+)?\$(\w+)\s*=\s*(-?\d+(?:\.\d+)?)', text, re.I | re.M):
                if namespace:
                    key = '$\\' + namespace.lower() + '\\' + m[1].lower()
                    value = float(m[2])
                    if key in env and env[key] != value:
                        namespace_conflicts.add(key)
                    env[key] = value
            item['textual_indexed_draws'] = len(re.findall(r'^\s*(?:;[ \t]*)?drawindexed\s*=', text, re.I | re.M))
            item['overlay_2d_hint'] = bool(re.search(r'(?im)^\s*topology\s*=\s*triangle_strip', text) and re.search(r'(?im)^\s*draw\s*=', text))
            if not item['textual_indexed_draws'] and not re.search(r'^\s*\[include\]', text, re.I | re.M):
                continue
            seen = set()
            sec = sections(ini, seen, root=root)
            parsed[ini] = (sec, item, seen)
            included.update(seen - {ini})
        except (OSError, ValueError) as exc:
            item['classification'] = 'unresolved'
            item['errors'].append(str(exc))
            issues.append(rel(ini) + ': ' + str(exc))
    for item in inventory:
        if (root / item['ini']).resolve() in included and item['classification'] != 'unresolved':
            item['classification'] = 'included_dependency'
    for ini, (sec, item, seen) in parsed.items():
        if ini in included:
            continue
        scopes = defaultdict(list)
        for name, rows in sec.items():
            if COMP.fullmatch(name):
                scopes[section_values(rows).get('hash', 'unknown').lower()].append(name)
        if not scopes:
            item['classification'] = 'unresolved_draw_source'
            issues.append(rel(ini) + ': no supported component entry hooks')
            continue
        item['classification'] = 'geometry_candidate'
        for hook_hash, hooks in sorted(scopes.items()):
            b = {'id': f'body_{len(bodies)+1:03d}', 'ini': rel(ini),
                 'namespace': item['namespace'], 'object_hash': hook_hash, 'hooks': hooks,
                 'body_key': body_key(rel(ini), item['namespace'], hook_hash),
                 'classification': 'independent_candidate', 'errors': [], 'draws': [],
                 'source_files': sorted(rel(p) for p in seen)}
            bodies.append(b)
            try:
                subset = {k: v for k, v in sec.items() if not COMP.fullmatch(k) or k in hooks}
                report = analyze(ini, validate=validate, parsed_sections=subset)
                reports[b['id']] = report
                report['source_root'] = str(root)
                report['included_files'] = sorted(str(p) for p in seen)
                report['palette_specs'] = _palette_specs(report, subset)
                report['default_environment'] = {**env, **{'$'+k: float(v) for k,v in report['variables'].items()},
                                                 '$mod_enabled': 1, '$object_detected': 1, '$active': 1}
                report['namespace_conflicts'] = sorted(namespace_conflicts)
                for key in report['default_environment']:
                    if re.fullmatch(r'\$merge_status_id(?:_\d+)?', key):
                        report['default_environment'][key] = 2
                b['warnings'] = report['warnings']
                unreachable = [dict(d, source_file=rel(d['source_file']),
                                    position=rel(d['position']), index=rel(d['index']))
                               for d in report['draws'] if proven_unreachable(d)]
                if unreachable:
                    b['unreachable_draws'] = unreachable
                b['resources'] = {k: rel(p) for k,p in report['resource_paths'].items()}
                for name, draw in named_draws(report):
                    b['draws'].append({**draw, 'name': name, 'source_file': rel(draw['source_file']),
                                       'position': rel(draw['position']), 'index': rel(draw['index'])})
                    # Record even ambiguous candidate bindings before validation.
                    # A failed body must not hide a possible shared destination.
                    for slot, stride in (('vb0', '12'), ('vb1', '8')):
                        for resource in draw['bindings'].get(slot, []):
                            path = report['resource_paths'].get(resource)
                            if path and report['resources'][resource].get('stride') == stride:
                                physical[rel(path)].add(b['id'])
                if not b['draws']:
                    raise ValueError('No indexed draws resolved from component hooks')
                if any(d['validation'] not in ('valid', 'size_validated') for d in geometry_draws(report)):
                    raise ValueError('Unresolved or invalid DrawIndexed resource bindings')
                layout = canonical_resource_layout(report)
                b['layout'] = [{'position': rel(p), 'vector': rel(v), 'offset': s, 'count': n,
                                'position_original': Path(p+'.orig').is_file(),
                                'vector_original': Path(v+'.orig').is_file()} for p,v,s,n in layout]
                b['vertices'] = sum(row[3] for row in layout)
                for p, v, _, _ in layout:
                    for path in (p, v):
                        physical[rel(path)].add(b['id'])
            except (OSError, ValueError, KeyError) as exc:
                b['errors'].append(str(exc))
                issues.append(b['id'] + ': ' + str(exc))
    physical = {k: sorted(v) for k,v in sorted(physical.items())}
    result = {'schema': 'wwmi_body_inventory_v1', 'source': str(root), 'inis': inventory,
              'bodies': bodies, 'physical_buffer_owners': physical,
              'shared_physical_buffers': {k:v for k,v in physical.items() if len(v)>1},
              'morphology_groups': morphology_groups(bodies, physical),
              'inventory_complete': not issues, 'issues': issues,
              'namespace_conflicts': sorted(namespace_conflicts),
              'grouping_policy': 'Conservative candidates by INI and component override hash; alternative/complementary relationship unconfirmed; no numeric bone merging.'}
    return result, reports

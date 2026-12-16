"""Resolve authored WWMI draw resources without executing render commands."""
from pathlib import Path
import re, hashlib
from collections import defaultdict
from array import array
import sys
import ast, math
from dataclasses import dataclass

SEC = re.compile(r'^\s*\[([^]]+)\]\s*$')
COMP = re.compile(r'textureoverridecomponent(\d+)$', re.I)
DRAW = re.compile(r'(\d+)\s*,\s*(\d+)(?:\s*,\s*(-?\d+))?$')
SLOT = re.compile(r'ib|vb\d+|vs-cb\d+|ps-t\d+|cs-t\d+|cs-u\d+', re.I)
UNKNOWN = frozenset({None})

def read_sections(path, seen=None, *, watch=None):
    lexical = Path(path)
    path = lexical.resolve(); seen = set() if seen is None else seen
    if watch is not None:
        watch['links'][lexical] = path
    if path in seen: raise ValueError('Repeated INI: '+str(path))
    seen.add(path); sections = {}; current = None
    if watch is not None:
        from wwmi_buffer_install import input_stamps
        watch['files'].update(input_stamps([path]))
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
        key,value = map(str.strip,line.split('=',1)); lexical = path.parent/value.strip('"').replace('\\','/')
        target = lexical.resolve()
        if watch is not None:
            watch['links'][lexical] = target
        files = [target] if key.lower()=='include' else sorted(target.rglob('*.ini')) if key.lower()=='include_recursive' else []
        if watch is not None and key.lower() == 'include_recursive':
            watch['recursive'][target] = tuple(files)
        for f in files:
            for name, rows in read_sections(f,seen,watch=watch).items():
                if name in sections: raise ValueError('Duplicate included section: '+name)
                sections[name]=rows
    return sections

def normalize_dxgi_format(value):
    """Compare authored DXGI names without the optional enum prefix.

    This is spelling normalization only; callers still validate supported
    layouts and the resource report retains the original INI declaration.
    """
    return value.strip().upper().removeprefix('DXGI_FORMAT_')


def declared_buffer(values):
    """Recognize file-backed buffer declarations, not a filename extension.

    Explicit non-buffer resource types take precedence. Untyped legacy
    declarations can establish a buffer through stride or an index format.
    A format alone (e.g. RGBA) is not sufficient to distinguish a texture.
    """
    kind = values.get('type', '').strip().casefold()
    if kind:
        return kind in {'buffer', 'structuredbuffer', 'byteaddressbuffer',
                        'rawbuffer', 'rwbuffer', 'rwstructuredbuffer', 'rwbyteaddressbuffer'}
    try:
        if int(values.get('stride', '0')) > 0:
            return True
    except ValueError:
        pass
    return normalize_dxgi_format(values.get('format', '')) in {'R16_UINT', 'R32_UINT'}


def report_buffer_paths(report):
    """File dependencies of a resolved or unresolved geometry inventory.

    Keep the historical untyped .buf convention, but include typed buffers
    of any extension and all candidate geometry stream/palette bindings.
    Never discard alternatives simply because their draw is unresolved.
    """
    resources = report['resources']
    paths = report['resource_paths']
    result = {Path(path) for key, path in paths.items()
              if declared_buffer(resources[key]) or
              (not resources[key].get('type') and Path(path).suffix.casefold() == '.buf')}
    for draw in report.get('draws', []):
        for slot in ('ib', 'vb0', 'vb1', 'vb2', 'vb4'):
            result.update(Path(paths[key]) for key in draw['bindings'].get(slot, []) if key in paths)
    for values in report.get('palette_specs', {}).values():
        result.update(Path(path) for path, _, _ in values)
    return result


def section_values(lines):
    return {k.strip().lower():v.strip() for _,s,_ in lines if not s.startswith(';') and '=' in s for k,v in [s.split('=',1)]}

def merge(states):
    return {k:frozenset().union(*(s.get(k,UNKNOWN) for s in states)) for k in set().union(*(s.keys() for s in states))}

# Only the streams consumed by the canonical geometry adapter are split.
# Shader/texture slots retain the original conservative union.
GEOMETRY_SLOTS = ('ib', 'vb0', 'vb1', 'vb2', 'vb4')


@dataclass(frozen=True)
class _Choice:
    token: int
    branches: tuple  # (signed predicates, value) for each branch in source order


def _binding_target(value):
    return re.sub(r'^(?:ref|copy)\s+', '', value.lower().strip())


def _trace_keys(sections):
    """Transitive aliases feeding geometry, not texture-only state."""
    dependencies = defaultdict(set)
    for rows in sections.values():
        for _, line, _ in rows:
            if line.startswith(';') or '=' not in line:
                continue
            key, value = map(str.strip, line.lower().split('=', 1))
            if SLOT.fullmatch(key) or key.startswith('resource'):
                dependencies[key].add(_binding_target(value))
    keys = set(GEOMETRY_SLOTS)
    pending = list(keys)
    while pending:
        for alias in dependencies.get(pending.pop(), ()):
            if alias not in keys:
                keys.add(alias)
                pending.append(alias)
    return keys


def conditional_geometry_candidate(text):
    """Cheap admission only; the resolver still proves the actual variants."""
    depth = 0
    rows, conditional = [], set()
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.split(';', 1)[0].strip()
        low = line.casefold()
        if SEC.fullmatch(line):
            depth = 0
        elif low.startswith('if '):
            depth += 1
        elif low == 'endif':
            depth = max(0, depth-1)
        elif '=' in low:
            key = low.split('=', 1)[0].strip()
            if SLOT.fullmatch(key) or key.startswith('resource'):
                rows.append((number, line, ''))
                if depth:
                    conditional.add(key)
    uv_assignments = {_binding_target(line.split('=',1)[1]) for _,line,_ in rows if line.split('=',1)[0].strip().lower() == 'vb2'}
    return bool(len(uv_assignments)>1 or conditional and conditional & _trace_keys({'admission': rows}))


def _trace_join(token, alternatives, keys):
    result = {}
    for key in keys:
        rows = tuple((terms, state.get(key)) for terms, state in alternatives)
        first = rows[0][1]
        result[key] = first if all(value == first for _, value in rows) else _Choice(token, rows)
    return result


# Bounded satisfiability for stable scalar predicates. Comparisons against
# numeric literals partition the real line; endpoints and open intervals
# suffice for all supported predicates. Unknown syntax is NOT guessed.
_SCALAR_VAR = re.compile(r'\$[\w\\.]+', re.I)
_SCALAR_WRITE = re.compile(r'^(?:(?:global|persist|local|post)\s+)*(\$[\w\\.]+)\s*(?:[+*/%&|^\-]?=(?!=)|\+\+|--)', re.I)


def _safe_scalar_negation(raw):
    # The offline scalar evaluator uses Python boolean precedence; a WWMI
    # unary negation followed by a comparison can have a different meaning.
    # Accept negation of a complete operand only; preserve all other syntax
    # as unresolved instead of using it to prune a possible binding.
    for match in re.finditer(r'!(?!=)', raw):
        rest = raw[match.end():].lstrip()
        if rest.startswith('('):
            depth = 0
            end = None
            for i, char in enumerate(rest):
                if char == '(':
                    depth += 1
                elif char == ')':
                    depth -= 1
                    if not depth:
                        end = i+1
                        break
            if end is None:
                return False
        else:
            operand = re.match(r'(?:'+_SCALAR_VAR.pattern+r'|[-+]?\d+(?:\.\d+)?)', rest)
            if operand is None:
                return False
            end = operand.end()
        suffix = rest[end:].lstrip()
        if suffix and not suffix.startswith(('&&','||',')')):
            return False
    return True


class _ProofLimit(Exception):
    pass


class _GuardProof:
    def __init__(self, sections):
        self.writes = {m[1].casefold() for name, rows in sections.items()
                       if not name.startswith(('constants', 'key'))
                       for _, line, _ in rows if (m := _SCALAR_WRITE.match(line))}
        # Unqualified names from multiple source files may belong to
        # different namespaces. Do not correlate them without scope evidence.
        local_sources = defaultdict(set)
        for rows in sections.values():
            for _, line, source in rows:
                if re.match(r'^(?:if|elif|else if)\s+', line, re.I):
                    for match in _SCALAR_VAR.finditer(line):
                        var = match.group().casefold()
                        if not var.startswith('$\\'):
                            local_sources[var].add(source)
        self.writes.update(var for var, sources in local_sources.items() if len(sources)>1)
        self.written_names = {v.rsplit('\\',1)[-1].lstrip('$') for v in self.writes}
        self.parsed = {}
        self.checked = {}

    def parse(self, raw):
        if raw in self.parsed:
            return self.parsed[raw]
        variables = sorted({m.group().casefold() for m in _SCALAR_VAR.finditer(raw)})
        out = None
        if _safe_scalar_negation(raw) and not any(v in self.writes or v.rsplit('\\',1)[-1].lstrip('$') in self.written_names for v in variables):
            names = {var: 'x'+str(i) for i,var in enumerate(variables)}
            reverse = {name: var for var,name in names.items()}
            text = _SCALAR_VAR.sub(lambda m: names[m.group().casefold()], raw).replace('&&', ' and ').replace('||', ' or ')
            text = re.sub(r'!(?!=)', ' not ', text).strip()
            cuts = defaultdict(set)
            def number(node):
                if isinstance(node, ast.Constant) and type(node.value) in (int, float):
                    return node.value
                if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
                    value = number(node.operand)
                    if value is not None:
                        return -value if isinstance(node.op, ast.USub) else value
                return None
            def scalar(node):
                return reverse.get(node.id) if isinstance(node, ast.Name) else None
            def inspect(node):
                literal = number(node)
                if literal is not None:
                    return math.isfinite(literal) and abs(literal) < 2**50
                var = scalar(node)
                if var is not None:  # bare toggle truth test
                    cuts[var].add(0)
                    return True
                if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                    return inspect(node.operand)
                if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
                    return all(inspect(child) for child in node.values)
                if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE)):
                    a, b = node.left, node.comparators[0]
                    var = scalar(a) or scalar(b)
                    n = number(b) if scalar(a) else number(a) if scalar(b) else None
                    if var is not None and n is not None and math.isfinite(n) and abs(n) < 2**50:
                        cuts[var].add(n)
                        return True
                return False
            try:
                if inspect(ast.parse(text, mode='eval').body):
                    out = {var: tuple(sorted(values)) for var,values in cuts.items()}
            except (SyntaxError, ValueError, OverflowError, RecursionError):
                pass
        self.parsed[raw] = out
        return out

    def possible(self, terms):
        # Unknown active guards are preserved, never used as negative evidence.
        key = tuple(sorted(set(terms)))
        if key in self.checked:
            return self.checked[key]
        from wwmi_ini import expression, tri, UNKNOWN as UNEVALUATED
        clauses = []
        cuts = defaultdict(set)
        for raw, truth in key:
            parsed = self.parse(raw)
            if parsed is not None:
                if not parsed:
                    value = tri(expression(raw, {}))
                    if value is UNEVALUATED:
                        raise _ProofLimit()
                    if value != truth:
                        return False
                    continue
                clauses.append((raw, truth, set(parsed)))
                for var, values in parsed.items():
                    cuts[var].update(values)
        # Solve independent variables separately. This avoids multiplying
        # outfit toggles that are unrelated to one another.
        remaining = set(cuts)
        result = True
        while remaining:
            group = {min(remaining)}
            while True:
                joined = group.union(*(vs for _,_,vs in clauses if group & vs))
                if joined == group:
                    break
                group = joined
            remaining -= group
            conditions = [(raw, truth, vs) for raw,truth,vs in clauses if group & vs]
            domains = {}
            for var in group:
                points = sorted(cuts[var])
                if any(not a < a+(b-a)/2 < b for a,b in zip(points,points[1:])):
                    domains = None  # precision insufficient: retain uncertainty
                    break
                domains[var] = points + [points[0]-1, points[-1]+1] + [a+(b-a)/2 for a,b in zip(points,points[1:])]
            if domains is None:
                raise _ProofLimit()
            order = sorted(group, key=lambda var:(len(domains[var]), -sum(var in vs for _,_,vs in conditions), var))
            visits = 0
            def search(env, pending):
                nonlocal visits
                visits += 1
                if visits > 4096:
                    raise _ProofLimit()
                unknown = []
                for raw, truth, vs in pending:
                    value = tri(expression(raw, env))
                    if value is UNEVALUATED:
                        unknown.append((raw,truth,vs))
                    elif value != truth:
                        return False
                if not unknown:
                    return True
                var = next((v for v in order if v not in env and any(v in vs for _,_,vs in unknown)), None)
                if var is None:
                    raise _ProofLimit()
                return any(search({**env,var:value},unknown) for value in domains[var])
            if not search({},conditions):
                result = False
                break
        if len(self.checked) < 16384:
            self.checked[key] = result
        return result


def _conditional_variants(trace, state, active, proof, limit=256):
    """Return correlated possible geometry tuples, or None (fail closed).

    Correlation is structural within a branch and based on supported, stable
    scalar predicates across branches. Do not choose the default toggle or
    construct a Cartesian product of independent resource unions.
    """
    if not any(len(state.get(key, UNKNOWN)) > 1 for key in GEOMETRY_SLOTS):
        return None, None
    class Unproved(Exception):
        pass
    attempts = 0
    def values(node, selected, terms):
        nonlocal attempts
        if not isinstance(node, _Choice):
            yield node, selected, terms
            return
        for i, (guards, value) in enumerate(node.branches):
            if node.token in selected and selected[node.token] != i:
                continue
            attempts += 1
            if attempts > limit * len(GEOMETRY_SLOTS):
                raise Unproved("branch_path_limit")
            if any(proof.parse(raw) is None for raw, _ in guards):
                raise Unproved("runtime_or_unsupported_guard")
            merged = tuple(dict.fromkeys(terms + guards))
            if not proof.possible(active + merged):
                continue
            yield from values(value, {**selected, node.token: i}, merged)
    groups = {}
    def visit(index, current, chosen, terms):
        if index == len(GEOMETRY_SLOTS):
            groups.setdefault(tuple(current), set()).add(terms)
            if len(groups) > limit or sum(map(len, groups.values())) > limit:
                raise Unproved("variant_limit")
            return
        key = GEOMETRY_SLOTS[index]
        # The trace mirrors the same assignment traversal; unknown leaves
        # remain explicit rather than being dropped from the alternatives.
        for value, selected, next_terms in values(trace.get(key), chosen, terms):
            visit(index+1, current+[value], selected, next_terms)
    try:
        visit(0, [], {}, ())
    except Unproved as exc:
        return None, str(exc)
    except (_ProofLimit, RecursionError):
        return None, "guard_proof_limit"
    if not groups:
        return None, "contradictory_guards"  # retain the authored draw
    return [(dict(zip(GEOMETRY_SLOTS, values)), sorted(terms))
            for values, terms in sorted(groups.items(), key=lambda row: tuple(v or '' for v in row[0]))], None


def _runtime_uv_binding(trace, state, active, proof, resources, paths):
    """D2 proof promoted only for UV-only ambiguity, never for native geometry."""
    candidates = state.get('vb2', UNKNOWN)
    if len(candidates) < 2 or None in candidates:
        return None
    variants, reason = _conditional_variants(dict(trace, vb2=None), dict(state, vb2=UNKNOWN), active, proof)
    if reason:
        return None
    if variants is None:
        if any(len(state.get(k, UNKNOWN)) != 1 for k in GEOMETRY_SLOTS if k != 'vb2'):
            return None
        variants = [({k:next(iter(state.get(k, UNKNOWN))) for k in GEOMETRY_SLOTS if k != 'vb2'}, [])]
    tuples = {tuple(v.get(k) for k in ('vb0','vb1','ib','vb4')) for v, _ in variants}
    if len(tuples) != 1:
        return None
    return _validate_uv_binding(next(iter(tuples)), candidates, resources, paths)


def _validate_uv_binding(geometry, candidates, resources, paths):
    p,v,i,b = geometry
    try:
        pp,vp,ip,bp = (Path(paths[k]) for k in (p,v,i,b))
        n, rem = divmod(pp.stat().st_size, 12)
        if not n or rem or int(resources[p]['stride']) != 12 or int(resources[v]['stride']) != 8 or vp.stat().st_size != n*8 or bp.stat().st_size not in (n*8,n*16):
            return None
        if normalize_dxgi_format(resources[i]['format']) not in ('R16_UINT','R32_UINT'):
            return None
        # UV proof requires explicit layouts, finite values and full count.
        from wwmi_draw_uv import read_uv0
        report = {'resources':resources,'resource_paths':paths}
        for key in candidates:
            if normalize_dxgi_format(resources[key].get('format','')) not in ('R16G16_FLOAT','R32G32_FLOAT'):
                return None
            read_uv0(report,key,n)
    except (OSError,ValueError,KeyError,TypeError,OverflowError):
        return None
    return dict(zip(('vb0','vb1','ib','vb4'), (p,v,i,b)))


def proven_unreachable(draw):
    """Only a certified local contradiction may leave the numerical inventory."""
    return (draw.get('validation') == 'unreachable'
            and draw.get('reachability', {}).get('proof') == 'same_invocation_scalar_contradiction')


def geometry_draws(report):
    """Authored evidence is retained; only proven unreachable draws are non-geometric."""
    return (draw for draw in report['draws'] if not proven_unreachable(draw))


def _local_discrete_guard(raw, proof):
    # The production reachability certificate is deliberately narrower than
    # the binding search: equality tests against exactly representable integer
    # literals only. No floating rounding, NaN ordering, or shader predicates
    # may make a numerical draw disappear.
    if proof.parse(raw) is None:
        return False
    text = _SCALAR_VAR.sub('v', raw).replace('&&', ' and ').replace('||', ' or ').strip()
    def literal(node):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return abs(node.value) <= 2**24
        return (isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub))
                and isinstance(node.operand, ast.Constant) and type(node.operand.value) is int
                and abs(node.operand.value) <= 2**24)
    def variable(node):
        return isinstance(node, ast.Name) and node.id == 'v'
    def valid(node):
        if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
            return all(valid(child) for child in node.values)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
            a, b = node.left, node.comparators[0]
            return (variable(a) and literal(b)) or (literal(a) and variable(b))
        return isinstance(node, ast.Constant) and type(node.value) is int and node.value in (0, 1)
    try:
        return valid(ast.parse(text, mode='eval').body)
    except (SyntaxError, ValueError, RecursionError):
        return False


def _local_contradiction(active, epochs, epoch, proof):
    # Use only positive tests evaluated in this invocation with no intervening
    # scalar write or run. In particular, never infer that a failed binding
    # search alone proves an authored draw unreachable.
    terms = tuple((raw, truth) for group, when in zip(active, epochs)
                  if when == epoch for raw, truth in group if truth
                  and _local_discrete_guard(raw, proof))
    try:
        if terms and not proof.possible(terms):
            return {'proof': 'same_invocation_scalar_contradiction',
                    'guards': [raw for raw, _ in terms]}
    except (_ProofLimit, RecursionError):
        pass
    return None


def _variant_guard(paths):
    if any(not path for path in paths):
        return None
    return ' || '.join('('+' && '.join('('+raw+')' if truth else '!('+raw+')' for raw, truth in path)+')'
                       for path in paths)


def analyze(ini, validate=True, *, parsed_sections=None):
    ini=Path(ini).resolve()
    sections=read_sections(ini) if parsed_sections is None else parsed_sections
    resources={n:section_values(rows) for n,rows in sections.items() if n.startswith('resource')}
    paths={n:str((Path(sections[n][0][2]).parent/r['filename'].strip('"').replace('\\','/')).resolve()) for n,r in resources.items() if 'filename' in r}
    initial={n:frozenset({n}) for n in resources}; warnings=set(); draws=[]; index_cache={}
    trace_keys = _trace_keys(sections)
    trace_initial = {key: key if key in resources else None for key in trace_keys}
    proof = _GuardProof(sections)
    branch_serial = 0
    def resolve(value,state):
        return state.get(_binding_target(value),UNKNOWN)
    def validate_pair(p,i,count,start,base):
        if p not in paths or i not in paths: return 'unresolved'
        pr,ir=resources[p],resources[i]; pp,ip=Path(paths[p]),Path(paths[i])
        if not pp.is_file() or not ip.is_file(): return 'missing_file'
        try:
            stride=int(pr.get('stride','0')); fmt=normalize_dxgi_format(ir.get('format',''))
            width={'R32_UINT':4,'R16_UINT':2}.get(fmt)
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
    def walk(name,comp,state,guards,stack,trace,active):
        nonlocal branch_serial
        if name in stack or len(stack)>32:
            warnings.add('Recursive/deep call: '+name); return state, trace
        if name not in sections:
            warnings.add('External/unresolved run: '+name); return state, trace
        state=dict(state); trace=dict(trace); branches=[]; guards=list(guards); label=''
        active = list(active)
        guard_epochs = []
        epoch = epoch_serial = 0
        def barrier():
            nonlocal epoch, epoch_serial
            epoch_serial += 1
            epoch = epoch_serial
        for number,line,source in sections[name]:
            low=line.lower()
            hidden=bool(re.match(r'^;\s*drawindexed\s*=',low))
            if line.startswith(';') and not hidden:
                m=re.match(r';\s*(?:draw\s+)?(.+)',line,re.I)
                if m: label=m[1]
                continue
            if hidden: low=low.lstrip('; ').split(';',1)[0].strip()
            if low.startswith('if '):
                raw=line[3:].strip(); branch_serial += 1
                branches.append([dict(state),[],False,[raw],dict(trace),[],branch_serial,epoch,[]])
                active.append(((raw, True),))
                guard_epochs.append(epoch)
                guards.append(raw); continue
            if low.startswith(('elif ','else if ')) or low=='else':
                if not branches: warnings.add('Orphan branch: '+name); continue
                b=branches[-1]; b[1].append(state); b[5].append((active[-1],trace)); state=dict(b[0]); trace=dict(b[4]); previous=' OR '.join(b[3]); cond=line.split(' ',1)[1] if low.startswith('elif ') else line[8:] if low.startswith('else if ') else ''
                b[8].append(epoch)
                epoch = b[7]  # earlier alternatives did not execute on this path
                guard_epochs[-1] = epoch
                active[-1]=tuple((raw,False) for raw in b[3])+(((cond,True),) if cond else ())
                guards[-1]='NOT ('+previous+')'+(' AND ('+cond+')' if cond else '')
                if cond: b[3].append(cond)
                else: b[2]=True
                continue
            if low=='endif':
                if not branches: warnings.add('Orphan endif: '+name); continue
                before,ends,has_else,predicates,trace_before,trace_ends,token,entry_epoch,end_epochs=branches.pop()
                state=merge(ends+[state]+([] if has_else else [before]))
                guard_epochs.pop()
                alternatives=trace_ends+[(active.pop(),trace)]
                if not has_else: alternatives.append((tuple((raw,False) for raw in predicates),trace_before))
                trace=_trace_join(token,alternatives,trace_keys)
                guards.pop()
                if any(e != entry_epoch for e in end_epochs+[epoch]):
                    barrier()  # subsequent tests can see writes from any branch
                else:
                    epoch = entry_epoch
                continue
            if _SCALAR_WRITE.match(low):
                barrier()
            if '=' not in low:
                barrier()
                continue
            key,value=map(str.strip,low.split('=',1))
            if key=='run':
                barrier()  # may mutate scalar state, including external commands
                state,trace=walk(value,comp,state,guards,stack+[name],trace,active); continue
            if SLOT.fullmatch(key) or key.startswith('resource'):
                state[key]=resolve(value,state)
                if key in trace_keys: trace[key]=trace.get(_binding_target(value))
                continue
            if key!='drawindexed':
                # Unknown runtime operations can invoke other overrides or
                # affect scalar state; never use them to certify dead code.
                barrier()
                continue
            m=DRAW.fullmatch(value)
            if not m:
                warnings.add('Unsupported draw: '+source+':'+str(number)); barrier(); continue
            count,start,base=int(m[1]),int(m[2]),int(m[3] or 0)
            if not count: continue
            bindings={k:sorted(v,key=lambda x:x or '') for k,v in state.items() if SLOT.fullmatch(k)}
            pos=state.get('vb0',UNKNOWN); idx=state.get('ib',UNKNOWN)
            # Do not invent a pairing across conditional branches.
            p=next(iter(pos)) if len(pos)==1 else None; i=next(iter(idx)) if len(idx)==1 else None
            status=validate_pair(p,i,count,start,base) if p and i else 'ambiguous_binding' if len(pos)>1 or len(idx)>1 else 'unresolved'
            base_draw=dict(component=comp,source_section=name,source_file=source,source_line=number,label=label,count=count,start=start,base_vertex=base,conditions=list(guards),visible=not hidden,bindings=bindings,skeleton_bindings=sorted(state.get('resourcemergedskeletonoverride',UNKNOWN),key=lambda x:x or ''),position=paths.get(p),index=paths.get(i),validation=status,toggle_dependencies=sorted(set(re.findall(r'\$(\w+)', ' '.join(guards)))))
            variants, reason=_conditional_variants(trace,state,tuple(t for group in active for t in group),proof)
            if variants is None:
                if reason == 'runtime_or_unsupported_guard':
                    uv_geometry = _runtime_uv_binding(trace,state,tuple(t for group in active for t in group),proof,resources,paths)
                    if uv_geometry is not None:
                        p,i = uv_geometry['vb0'],uv_geometry['ib']
                        uv_status = validate_pair(p,i,count,start,base)
                        if uv_status in ('valid','size_validated'):
                            base_draw.update(bindings={**bindings, **{k:[v] for k,v in uv_geometry.items()}},position=paths[p],index=paths[i],validation=uv_status,
                                             conditional_binding={'authored_validation':status,'variants':1,'reason':'uv_only_runtime'},
                                             per_draw_uv={'runtime_selection_unknown':True})
                            draws.append(base_draw)
                            label=''
                            if not hidden: barrier()
                            continue
                if reason:
                    if status in ('valid','size_validated'):
                        base_draw['validation']='ambiguous_binding'
                    base_draw['conditional_binding']={'authored_validation':status,'variants':0,'reason':reason}
                    if reason == 'contradictory_guards' and not hidden and guard_epochs:
                        evidence = _local_contradiction(active[-len(guard_epochs):], guard_epochs, epoch, proof)
                        if evidence:
                            base_draw['validation'] = 'unreachable'
                            base_draw['reachability'] = evidence
                draws.append(base_draw)
            else:
                # Collapse only certified UV-only alternatives on the exact same
                # geometry tuple. If any non-UV stream differs, keep D's
                # correlated geometry alternatives and their original guards.
                tuples = {tuple(v.get(k) for k in ('vb0','vb1','ib','vb4')) for v,_ in variants}
                candidates = {v.get('vb2') for v,_ in variants}
                if len(tuples)==1 and len(candidates)>1 and None not in candidates:
                    uv_geometry = _validate_uv_binding(next(iter(tuples)),candidates,resources,paths)
                    if uv_geometry is not None:
                        p,i=uv_geometry['vb0'],uv_geometry['ib']
                        uv_status=validate_pair(p,i,count,start,base)
                        if uv_status in ('valid','size_validated'):
                            terms=sorted({term for _,branch_paths in variants for term in branch_paths})
                            guard=_variant_guard(terms)
                            base_draw.update(bindings={**bindings, **{k:[v] for k,v in uv_geometry.items()}, 'vb2':sorted(candidates)},
                                             position=paths[p],index=paths[i],validation=uv_status,
                                             conditions=list(guards)+([guard] if guard else []),
                                             conditional_binding={'authored_validation':status,'variants':1,'reason':'uv_only_conditional'},
                                             per_draw_uv={'runtime_selection_unknown':True})
                            base_draw['toggle_dependencies']=sorted(set(re.findall(r'\$(\w+)', ' '.join(base_draw['conditions']))))
                            draws.append(base_draw)
                            label=''
                            if not hidden: barrier()
                            continue
                for chosen, branch_paths in variants:
                    candidate=dict(base_draw, bindings={**bindings, **{key:[value] for key,value in chosen.items() if key in bindings or value is not None}})
                    p,i=chosen['vb0'],chosen['ib']
                    candidate.update(position=paths.get(p),index=paths.get(i),validation=validate_pair(p,i,count,start,base) if p and i else 'unresolved')
                    guard=_variant_guard(branch_paths)
                    candidate['conditions']=list(guards)+([guard] if guard and len(variants)>1 else [])
                    candidate['toggle_dependencies']=sorted(set(re.findall(r'\$(\w+)', ' '.join(candidate['conditions']))))
                    candidate['conditional_binding']={'authored_validation':status,'variants':len(variants)}
                    if len(variants)>1:
                        candidate['conditional_binding']['label']=', '.join(
                            key+'='+str(chosen[key] or 'unresolved') for key in GEOMETRY_SLOTS
                            if len(state.get(key, UNKNOWN))>1)
                    draws.append(candidate)
            label=''
            if not hidden:
                barrier()
        if branches: warnings.add('Unclosed conditional: '+name)
        return state,trace
    for name in sections:
        m=COMP.fullmatch(name)
        if m: walk(name,int(m[1]),initial,[],[],trace_initial,[])
    groups=defaultdict(list)
    for d in draws:
        if d['position'] and d['index']:
            groups[(d['position'],d['index'],d['start'],d['count'],d['base_vertex'])].append(d)
    pairs=sorted({(d['position'],d['index']) for d in draws if d['position'] and d['index']})
    indirect=sum(not COMP.fullmatch(d['source_section']) for d in draws)
    nonstandard=any(Path(p)!=ini.parent/'Meshes'/'Position.buf' or Path(i)!=ini.parent/'Meshes'/'Index.buf' for p,i in pairs)
    conditional=any('conditional_binding' in d for d in draws)
    uv_by_pair=defaultdict(set)
    for d in draws:
        if not proven_unreachable(d):
            uv_by_pair[(d['position'],tuple(d['bindings'].get('vb1',())))].add(tuple(d['bindings'].get('vb2',())))
    per_draw_uv=any(len(v)>1 for v in uv_by_pair.values())
    if per_draw_uv:
        for d in draws:
            if not proven_unreachable(d) and len(uv_by_pair[(d['position'],tuple(d['bindings'].get('vb1',())))])>1:
                d.setdefault('per_draw_uv',{'runtime_selection_unknown':False})
    kind='unresolved' if not pairs else 'multi_buffer' if len(pairs)>1 or nonstandard or conditional or per_draw_uv else 'indirect_single_buffer' if indirect else 'conventional'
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
    return dict(variables=variables,toggle_domains={k:sorted(v) for k,v in toggles.items()},schema='wwmi_draw_resources',ini=str(ini),ini_sha256=hashlib.sha256(ini.read_bytes()).hexdigest(),sections=len(sections),source_files=sorted({str(ini)} | {src for rows in sections.values() for _,_,src in rows}),resources=resources,resource_paths=paths,draws=draws,structure_type=kind,indirect_draws=indirect,buffer_pairs=[list(x) for x in pairs],potential_shared_geometry=[dict(geometry_key=list(k),draw_sources=[f"{d['source_section']}:{d['source_line']}" for d in ds],conditions=[d['conditions'] for d in ds]) for k,ds in groups.items() if len(ds)>1],warnings=sorted(warnings),limitations=['Correlated geometry alternatives for supported stable scalar guards; runtime conditions and external shaders are not executed.','Ambiguous bindings are not guessed.','Runtime-generated resources are not evaluated offline.'])

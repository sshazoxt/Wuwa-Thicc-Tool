"""Neutral WWMI INI parsing and scalar expressions (02J-I)."""
import ast
import operator
import os
import re
import sys

FULL_BODY = 'Full Body (virtual)'
VAR = re.compile(r'\$[\w\\.]+', re.I)
ASSIGN = re.compile(r'^(?:(?:global|persist|local|post)\s+)*(\$[\w\\.]+)\s*=\s*(.+)$', re.I)
UNKNOWN = object()
OPS = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul, ast.Div:operator.truediv, ast.Mod:operator.mod, ast.Eq:operator.eq, ast.NotEq:operator.ne, ast.Lt:operator.lt, ast.LtE:operator.le, ast.Gt:operator.gt, ast.GtE:operator.ge}

def expression(text, env):
    """Restricted scalar expression evaluator; no eval, calls or external access."""
    text=text.strip()
    # Known WWMI render readiness guard (assumed ready for offline reconstruction).
    if re.fullmatch(r'ResourceMergedSkeleton\s*!==\s*null',text,re.I): return True
    names={}
    def sub(m):
        key='v'+str(len(names)); names[key]=env.get(m.group().lower(),UNKNOWN); return key
    text=VAR.sub(sub,text).replace('&&',' and ').replace('||',' or ')
    text=re.sub(r'!(?!=)',' not ',text).strip()
    def walk(n):
        if isinstance(n,ast.Constant) and isinstance(n.value,(int,float,bool)): return n.value
        if isinstance(n,ast.Name): return names.get(n.id,UNKNOWN)
        if isinstance(n,ast.UnaryOp):
            a=walk(n.operand)
            if a is UNKNOWN:return a
            if isinstance(n.op,ast.Not):return not a
            if isinstance(n.op,ast.USub):return -a
            if isinstance(n.op,ast.UAdd):return +a
        if isinstance(n,ast.BoolOp):
            a=[walk(x) for x in n.values]; known=[bool(x) for x in a if x is not UNKNOWN]
            if isinstance(n.op,ast.And):return False if False in known else UNKNOWN if UNKNOWN in a else True
            return True if True in known else UNKNOWN if UNKNOWN in a else False
        if isinstance(n,ast.BinOp) and type(n.op) in OPS:
            a,b=walk(n.left),walk(n.right); return UNKNOWN if a is UNKNOWN or b is UNKNOWN else OPS[type(n.op)](a,b)
        if isinstance(n,ast.Compare):
            a=walk(n.left); unknown=False
            for op,child in zip(n.ops,n.comparators):
                b=walk(child)
                if type(op) not in OPS:return UNKNOWN
                if a is UNKNOWN or b is UNKNOWN:unknown=True
                elif not OPS[type(op)](a,b):return False
                a=b
            return UNKNOWN if unknown else True
        return UNKNOWN
    try:return walk(ast.parse(text,mode='eval').body)
    except (SyntaxError,ValueError,TypeError,ArithmeticError,RecursionError):return UNKNOWN

def tri(v):return UNKNOWN if v is UNKNOWN else bool(v)
def both(a,b):return False if a is False or b is False else UNKNOWN if a is UNKNOWN or b is UNKNOWN else True

def sections(ini):
    out=[]; current=None
    with open(ini,encoding='utf-8-sig',errors='replace') as f:
        for i,line in enumerate(f,1):
            s=line.split(';',1)[0].strip(); m=re.fullmatch(r'\[([^]]+)\]',s)
            if m:current=[];out.append((m.group(1).lower(),current))
            elif current is not None and s:current.append((i,s))
    return out

def standalone_guards(sec):
    """Identify a single outer IF enclosing every live draw in a component.
    Variable origin, Key bindings and predicate value do not affect eligibility.
    Keep branches with outer ELSE/ELIF intact; nested conditions remain intact.
    """
    result={}
    for name,lines in sec:
        if not re.fullmatch(r'textureoverridecomponent\d+',name): continue
        stack=[]; blocks={}; draws=[]; valid=True
        for lineno,line in lines:
            m=re.match(r'^(if|elif|else|endif)\b\s*(.*)$',line,re.I)
            if m:
                cmd,cond=m.group(1).lower(),m.group(2)
                if cmd=='if':
                    if not stack: blocks[lineno]=[cond,False]
                    stack.append(lineno)
                elif not stack: valid=False; break
                elif cmd=='endif': stack.pop()
                elif len(stack)==1: blocks[stack[0]][1]=True
            elif re.match(r'drawindexed\s*=',line,re.I):
                draws.append(stack[0] if stack else None)
        if not valid or stack or not draws or len(set(draws))!=1 or draws[0] is None: continue
        line=draws[0]; cond,alternatives=blocks[line]
        if alternatives: continue
        result[line]=cond
    return result

def find_ini(mod):
    best, n = None, -1
    for f in os.listdir(mod):
        if not f.lower().endswith(".ini") or "disabled" in f.lower():
            continue
        t = open(os.path.join(mod, f), encoding="utf-8", errors="replace").read()
        c = t.count("drawindexed")
        if c > n and "Meshes/Position.buf" in t.replace("\\", "/"):
            best, n = f, c
    if not best:
        sys.exit("no WWMI ini with drawindexed + Meshes/Position.buf in " + mod)
    return os.path.join(mod, best)


DRAW_RE = re.compile(r"^(\s*)(;[ \t]*)?(drawindexed\s*=\s*(\d+),\s*(\d+)(?:,\s*(-?\d+))?)(?=\s|;|$)", re.I)

def parse_draws(ini, comps=None, metadata=None):
    """Map stable part names to index ranges in the conventional mesh buffers."""
    lines = open(ini, encoding="utf-8", errors="replace").read().splitlines()
    out = {}
    comp = None
    indirect_lines = set()
    for i, l in enumerate(lines):
        h = re.match(r"\s*\[TextureOverrideComponent(\d+)\]", l, re.I)
        if h:
            comp = h.group(1)
            continue
        if re.match(r"\s*\[", l):
            comp = None
            continue
        d = DRAW_RE.match(l)
        if not d or int(d.group(4)) == 0:
            continue
        if comp is None:
            indirect_lines.add(i + 1)
            continue
        name = None
        back = []
        for b in lines[max(i - 4, 0):i][::-1]:
            if DRAW_RE.match(b) or re.match(r"\s*(endif|\[)", b, re.I):
                break
            back.append(b)
        for b in back:
            m = re.match(r"\s*;\s*Draw (.+)$", b)
            if m:
                name = m.group(1).strip()
                break
        if name is None:
            name = "Component %s - Line %d" % (comp, i + 1)
        base, n = name, 2
        while name in out:
            name = "%s (%d)" % (base, n)
            n += 1
        out[name] = (int(d.group(5)), int(d.group(4)))
        if metadata is not None:
            metadata[name] = dict(line=i+1, visible=d.group(2) is None, draw=d.group(3), component=int(comp))
        if comps is not None:
            comps[name] = int(comp)

    if indirect_lines:
        from collections import Counter
        from pathlib import Path
        from wwmi_draw_resources import analyze

        source = Path(ini).resolve()
        try:
            inventory = analyze(source)
        except (OSError, ValueError):
            return out
        if inventory['structure_type'] != 'indirect_single_buffer':
            return out

        root_draws = [draw for draw in inventory['draws']
                      if Path(draw['source_file']) == source]
        calls = Counter(draw['source_line'] for draw in root_draws)
        for draw in root_draws:
            line = draw['source_line']
            # Wardrobe toggles an INI line. A shared call site or included file
            # cannot be exposed as an independently editable part.
            if line not in indirect_lines or calls[line] != 1 or draw['validation'] != 'valid':
                continue
            component = draw['component']
            label = draw['label'] or draw['source_section']
            base = f'Component {component}.{label} [{source.name}:{line}]'
            name, suffix = base, 2
            while name in out:
                name = f'{base} ({suffix})'
                suffix += 1
            out[name] = (draw['start'], draw['count'])
            if metadata is not None:
                metadata[name] = dict(line=line, visible=draw['visible'],
                                      draw=DRAW_RE.match(lines[line - 1]).group(3),
                                      component=component)
            if comps is not None:
                comps[name] = component
    return out


def set_visibility(ini, expected, visible):
    """Only change comment markers, preserving bytes, BOM and line endings."""
    import tempfile
    raw = open(ini, 'rb').read()
    lines = raw.splitlines(keepends=True)
    current = {}
    parse_draws(ini, metadata=current)
    for name, old in expected.items():
        now = current.get(name)
        if now != old:
            raise ValueError('The INI has changed: analyze again before changing visibility.')
        i = now['line'] - 1
        line = lines[i]
        match = re.match(rb'^([ \t]*)(;[ \t]*)?(drawindexed[ \t]*=)', line, re.I)
        if not match:
            raise ValueError('The expected DrawIndexed entry was not found.')
        if visible and match.group(2):
            lines[i] = line[:match.start(2)] + line[match.end(2):]
        elif not visible and not match.group(2):
            lines[i] = line[:match.end(1)] + b'; ' + line[match.end(1):]
    updated = b''.join(lines)
    if updated != raw:
        backup = ini + '.wardrobe.bak'
        if not os.path.exists(backup):
            with open(backup, 'xb') as f: f.write(raw)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(ini)))
        try:
            with os.fdopen(fd, 'wb') as f: f.write(updated)
            if open(ini, 'rb').read() != raw:
                raise ValueError('The INI changed during the operation.')
            os.replace(tmp, ini)
        finally:
            if os.path.exists(tmp): os.unlink(tmp)
    result = {}
    parse_draws(ini, metadata=result)
    return result




def reconstruct(ini,meta):
    """Resolve default constants, Present assignments and component draw guards.
    Unknown expressions do not silently select geometry. Duplicate section names
    are preserved; unsupported render state is reported, not executed.
    """
    sec=sections(ini); by={}
    for name,lines in sec:by.setdefault(name,[]).append(lines)
    guards=standalone_guards(sec)
    env={}; active=set(); uncertain=set(); notes=set(); mapped={int(v['line']):n for n,v in meta.items()}; visited_draws=set()
    def execute(lines,outer=True,depth=0):
        if depth>12:notes.add('CommandList recursion limit');return
        stack=[]; state=outer
        for lineno,s in lines:
            m=re.match(r'^(if|elif|else|endif)\b\s*(.*)$',s,re.I)
            if m:
                cmd,cond=m.group(1).lower(),m.group(2)
                if cmd=='if':
                    if lineno in guards and state is not False:
                        v=True
                        notes.add('Whole-component parent guard assumed active: '+guards[lineno])
                    else:
                        v=tri(expression(cond,env)) if state is not False else False
                    stack.append([state,v]);state=both(state,v)
                elif not stack:notes.add('Unbalanced condition at line '+str(lineno))
                elif cmd=='endif':state=stack.pop()[0]
                else:
                    parent,taken=stack[-1]; remaining=UNKNOWN if taken is UNKNOWN else not taken
                    v=True if cmd=='else' else tri(expression(cond,env)) if parent is not False and remaining is not False else False
                    state=both(parent,both(remaining,v))
                    stack[-1][1]=True if taken is True or v is True else UNKNOWN if taken is UNKNOWN or v is UNKNOWN else False
                continue
            if state is False:continue
            if lineno in mapped:
                visited_draws.add(lineno)
                (active if state is True else uncertain).add(mapped[lineno]);continue
            if re.match(r'drawindexed\s*=',s,re.I):notes.add('Draw outside supported Wardrobe ranges at line '+str(lineno));continue
            a=ASSIGN.match(s)
            if a:
                key=a.group(1).lower()
                if s.lower().startswith('post '):continue
                env[key]=expression(a.group(2),env) if state is True else UNKNOWN
                continue
            r=re.match(r'run\s*=\s*(\S+)',s,re.I)
            if r:
                target=r.group(1).lower()
                if target.startswith('commandlist') and target in by:
                    if len(by[target])!=1:notes.add('Ambiguous CommandList: '+target);continue
                    execute(by[target][0],state,depth+1)
                elif target.startswith('customshader') and target in by:
                    if any(re.match(r'drawindexed\s*=',line,re.I) for block in by[target] for _,line in block):notes.add('CustomShader draw not represented: '+target)
        if stack:notes.add('Unclosed conditional block')
    for lines in by.get('constants',[]):execute(lines)
    env.update({'$mod_enabled':1,'$object_detected':1,'$active':1})
    for k in list(env):
        if re.fullmatch(r'\$merge_status_id(?:_\d+)?',k):env[k]=2
    for lines in by.get('present',[]):execute(lines)
    env.update({'$mod_enabled':1,'$object_detected':1,'$active':1})
    for name,lines in sec:
        if re.fullmatch(r'textureoverridecomponent\d+',name):execute(lines)
    active={n for n in active if meta[n].get('visible',True)}
    uncertain={n for n in uncertain-active if meta[n].get('visible',True)}
    if uncertain:notes.add('Unknown draw guards: %d'%len(uncertain))
    return dict(active=[n for n in meta if n in active],uncertain=[n for n in meta if n in uncertain],notes=sorted(notes))

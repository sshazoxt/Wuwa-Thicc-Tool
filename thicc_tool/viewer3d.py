"""Read-only WWMI geometry viewer, including virtual subparts."""
import os
import numpy as np

def load_positions(path):
    a=np.fromfile(path,dtype='<f4')
    if not a.size or a.size%3 or not np.isfinite(a).all():
        raise ValueError('Invalid Position.buf: '+path)
    return a.reshape(-1,3)

def geometry(mod,ini,names,original=False,mode=None,preview_positions=None,include_ids=False,*,layout=None):
    from wwmi_ini import parse_draws
    from wwmi_multibuffer import find_multibuffer_ini, view
    mode=mode or ('Original' if original else 'Current')
    if layout is not None:
        return view(ini, names, mode, preview_positions, include_ids, layout=layout)
    authored_ini = find_multibuffer_ini(mod, preferred=ini)
    if authored_ini is not None:
        return view(authored_ini, names, mode, preview_positions, include_ids)
    meta={}; draws=parse_draws(ini,metadata=meta)
    folder=os.path.join(mod,'Meshes'); path=os.path.join(folder,'Position.buf')
    from wwmi_body_resources import scope_for_model
    prepared = scope_for_model(mod) is not None
    p=load_positions(path); o=None
    if prepared and preview_positions is None and mode != 'Original':
        from wwmi_body_resources import current_positions
        p=current_positions(mod)
    # Membership is always evaluated on the original, not the deformed mesh.
    original_path=path+'.orig'
    source=load_positions(path) if prepared else (load_positions(original_path) if os.path.isfile(original_path) else p)
    if source.shape!=p.shape: raise ValueError('Original and current buffers differ in size.')
    if preview_positions is not None:
        preview_positions=np.asarray(preview_positions)
        if preview_positions.shape!=p.shape or not np.isfinite(preview_positions).all(): raise ValueError('Invalid preview geometry.')
        p=preview_positions
    if mode in ('Original','Comparison','Displacement'):
        if not prepared and not os.path.isfile(original_path): raise ValueError('Position.buf.orig is missing; original geometry cannot be verified.')
        o=source
    idx=np.fromfile(os.path.join(folder,'Index.buf'),dtype='<u4'); out=[]; groups={}
    children=[n for n in names if n not in draws]
    cached_faces={}
    if children:
        from virtual_subparts import PREFIX, islands, identity, tolerance
        from morphology_context import viewer_faces
        cached_faces=viewer_faces(mod,ini,children,len(p))
    for name in names:
        parent=name if name in draws else name.rsplit(PREFIX,1)[0]
        if parent not in draws: raise ValueError('Unknown part: '+name)
        s,c=draws[parent]; fields=meta[parent]['draw'].split(','); base=int(fields[2]) if len(fields)>2 else 0
        if s<0 or c<=0 or c%3 or s+c>len(idx): raise ValueError('Invalid index range: '+parent)
        t=idx[s:s+c].astype(np.int64)+base
        if t.min()<0 or t.max()>=len(p): raise ValueError('Index outside Position.buf: '+parent)
        if name in cached_faces:
            t=cached_faces[name].ravel()
        elif name!=parent:
            if parent not in groups:
                orig=source.astype(np.float64)
                groups[parent]={identity(parent,i,orig,tri):tri for i,tri in enumerate(islands(orig,t.reshape(-1,3),tolerance(orig)),1)}
            if name not in groups[parent]: raise ValueError('Virtual subpart changed; analyze the mod again: '+name)
            t=groups[parent][name].ravel()
        ids,local=np.unique(t,return_inverse=True)
        item=(name,p[ids],local.reshape(-1,3),None if o is None else o[ids])
        out.append(item+(ids,) if include_ids else item)
    return out

def displacement(p,o):
    return np.linalg.norm(p.astype(np.float64)-o.astype(np.float64),axis=1)

def populate(plot,mod,ini,names,wire=False,original=False,mode=None,preview_positions=None,load_textures=False,*,data=None,part_actors=None):
    import pyvista as pv
    mode=mode or ('Original' if original else 'Current')
    if data is None:
        data=geometry(mod,ini,names,mode=mode,preview_positions=preview_positions,include_ids=True)
    if not data: raise ValueError("No resolved geometry in the default configuration.")
    controller=_texture_controller(plot)
    if controller is not None: controller.begin(mod,ini,mode,wire)
    plot.clear(); plot.set_background('#202733')
    style='wireframe' if wire else 'surface'
    maximum=max((float(displacement(p,o).max()) for _,p,_,o,_ in data),default=0) if mode=='Displacement' else 0
    handles=[]; texture_parts=[]

    def add_part(name, mesh, **style):
        actor=plot.add_mesh(mesh,render=False,reset_camera=False,**style)
        if part_actors is not None:
            part_actors[actor.GetAddressAsString('')]=(actor,name)
        return actor

    for i,(name,p,t,o,ids) in enumerate(data):
        faces=np.column_stack((np.full(len(t),3),t)).ravel()
        def mesh(points): return pv.PolyData(points,faces)
        if mode=='Comparison':
            add_part(name,mesh(p),color='#ed6a62',opacity=.55,style=style,label=('Preview' if preview_positions is not None else 'Current') if i==0 else None)
            add_part(name,mesh(o),color='#69a5ee',opacity=.40,style='wireframe',label='Original' if i==0 else None)
        elif mode=='Displacement':
            d=displacement(p,o); m=mesh(p); m['Displacement']=d
            add_part(name,m,scalars='Displacement',cmap='inferno',clim=(0,maximum or 1),style=style,show_scalar_bar=i==0,scalar_bar_args={'title':'Displacement (model units)'})
        else:
            m=mesh(o if mode=='Original' else p)
            color=['#b7c9dd','#e6af85','#8dcbb5','#c4a7e7'][i%4]
            actor=add_part(name,m,copy_mesh=False,color=color,style=style,label=name)
            texture_parts.append((name,ids,m,actor,color))
            if mode in ('Current','Preview'): handles.append((ids,m))
    if mode=='Displacement': plot.add_text(f'Maximum: {maximum:.4f} model units',font_size=10)
    elif mode=='Comparison' or len(data)<=12: plot.add_legend()
    else: plot.add_text(f'{len(data)} resolved parts',font_size=10)
    plot.add_axes(); plot.view_isometric(render=False); plot.reset_camera(render=False)
    if controller is not None:
        controller.finish(texture_parts)
    elif load_textures and texture_mode_allowed(mode,wire):
        apply_view_textures(mod,ini,texture_parts,TextureCache(),lambda msg: print(msg,flush=True))
    return handles

def update_preview(handles,positions):
    q=np.asarray(positions)
    if q.ndim!=2 or q.shape[1]!=3 or not np.isfinite(q).all(): raise ValueError("Invalid live positions")
    for ids,mesh in handles:
        mesh.points=q[ids]

def show(mod,ini,names,wire=False,original=False,mode=None):
    import pyvista as pv
    plot=pv.Plotter(title="Thicc Tool")
    populate(plot,mod,ini,names,wire,original,mode)
    plot.show()

# 050A — read-only texture resolution. Kept in this UI-only module so that
# 049J's source-version manager does not invalidate morphological generations.
import re
from pathlib import Path

_TEXTURE_SUFFIXES={'.dds','.png','.jpg','.jpeg','.tga','.bmp'}
_COMPONENT=re.compile(r'textureoverridecomponent(\d+)$',re.I)
_BINDING=re.compile(r'ps-t(?:\d+|\[[^\]]+\])$',re.I)
_NEGATIVE=re.compile(r'normal(?:map)?|lightmap|roughness|metallic|materialmap|cutout|specialmap|emissive|occlusion|(?:^|[ _.-])mask(?:[ _.-]|$)',re.I)
_POSITIVE=re.compile(r'albedo|diffuse|base[ _-]?colou?r',re.I)


def _texture_sections(ini):
    # Use the existing include-aware structural reader, not its symbolic draw
    # binding output (which is not isolated between conditional branches).
    from wwmi_structure import read_sections
    return read_sections(ini)


def _texture_values(rows):
    return {k.strip().lower():v.strip() for _,line,_ in rows
            if not line.startswith(';') and '=' in line
            for k,v in [line.split('=',1)]}


def _local_resource(rows,mod):
    for _,line,src in rows:
        if line.startswith(';') or '=' not in line: continue
        k,v=(x.strip() for x in line.split('=',1))
        if k.lower()!='filename': continue
        p=(Path(src).parent/v.strip('"').replace('\\','/')).resolve()
        if not p.is_relative_to(Path(mod).resolve()): return None
        return p
    return None


def _resource_name(value):
    return re.sub(r'^(?:ref|copy)\s+','',value.strip(),flags=re.I).lower()


def _component_hint(path):
    # Both old Components-3/Components-3-4 and new c=3 formats occur.
    m=re.search(r'(?:\bcomponents?[-_ ]|\bc=)(\d+(?:[-_,+]\d+)*)',path.name,re.I)
    return set(map(int,re.findall(r'\d+',m.group(1)))) if m else set()


def _texture_role(resource,path,fmt='',binding=''):
    label=resource+' '+path.stem+' '+binding
    if _NEGATIVE.search(label): return 'other'
    if _POSITIVE.search(label): return 'explicit'
    tokens=re.split(r'[_ .-]+',path.stem.lower())
    if tokens and tokens[0]=='slot':
        if any(t in tokens for t in ('n','ftm','rgid','hn','hl','glow')): return 'other'
        if 'd' in tokens or 'base' in tokens: return 'explicit'
    if 'srgb' in (fmt+' '+path.stem).lower(): return 'probable'
    # DX10 DDS header contains the DXGI format; sRGB is evidence, not proof.
    if path.suffix.lower()=='.dds' and path.is_file():
        try:
            with path.open('rb') as f: header=f.read(148)
            if len(header)==148 and header[:4]==b'DDS ' and header[84:88]==b'DX10':
                if int.from_bytes(header[128:132],'little') in {29,72,75,78,91,93,99}:
                    return 'probable'
        except OSError: pass
    return 'unknown'


def _merge_texture_states(states):
    keys=set().union(*(s.keys() for s in states))
    return {k:frozenset().union(*(s.get(k,frozenset({None})) for s in states)) for k in keys}


def texture_bindings(sections):
    """Conservative potential bindings at each physical DrawIndexed line.

    Branches are isolated, joined at endif; unknown conditions are not executed.
    Only texture state is tracked. Runtime shader matching is not simulated.
    """
    records={}; warnings=[]
    def walk(section,state,stack):
        if section in stack or len(stack)>20:
            warnings.append('Recursive/deep texture CommandList: '+section)
            return state
        state=dict(state); frames=[]
        for number,raw,source in sections.get(section,[]):
            line=raw.strip(); low=line.lower()
            if low.startswith('if '):
                frames.append([dict(state),[],False]); continue
            if low.startswith(('else if ','elif ')) or low=='else':
                if frames:
                    f=frames[-1]; f[1].append(state); state=dict(f[0]); f[2]|=low=='else'
                continue
            if low=='endif':
                if frames:
                    initial,branches,has_else=frames.pop(); branches.append(state)
                    if not has_else: branches.append(initial)
                    state=_merge_texture_states(branches)
                continue
            # Include hidden draws for Wardrobe, but ignore other comments.
            if low.startswith(';'):
                line=line[1:].strip(); low=line.lower()
                if not re.match(r'drawindexed\s*=',low): continue
            if '=' not in line: continue
            key,value=(x.strip() for x in line.split('=',1)); key=key.lower()
            resource=_resource_name(value)
            if _BINDING.fullmatch(key) or key.startswith('resource'):
                # Resolve aliases at assignment time, before another draw can rebind them.
                state[key]=state.get(resource, frozenset({resource if resource.startswith('resource') else None}))
            elif key=='run':
                if resource in sections:
                    state=walk(resource,state,stack+[section])
                elif resource=='restoreinitialtextures':
                    state={k:v for k,v in state.items() if not _BINDING.fullmatch(k)}
                # Snapshot does not itself replace any local resource.
            elif key=='drawindexed':
                loc=(str(Path(source).resolve()),number)
                records.setdefault(loc,[]).append(dict(state))
        if frames: warnings.append('Unclosed texture branch: '+section)
        return state
    for section in sections:
        if _COMPONENT.fullmatch(section): walk(section,{},[])
    return records,warnings


def _default_texture_bindings(sections):
    """Resolve the offline default state using the same primary pass as Full Body.

    Unknown branches are joined, not arbitrarily selected. No game execution,
    persisted runtime state, shader dispatch or writes are involved.
    """
    from wwmi_ini import ASSIGN, UNKNOWN, expression, tri
    from viewer_full_body import primary_layout, _FORMAT
    records={}; warnings=[]

    def evaluate(text,env,layout):
        if layout is not None:
            text=_FORMAT.sub(lambda m:str(layout.get(int(m.group(1)),-1)),text)
        return expression(text,env)

    def join_env(states):
        keys=set().union(*(s.keys() for s in states))
        out={}
        for k in keys:
            vals=[s.get(k,UNKNOWN) for s in states]
            out[k]=vals[0] if all(v is not UNKNOWN and v==vals[0] for v in vals) else UNKNOWN
        return out

    def walk(section,state,env,stack,layout=None):
        if section in stack or len(stack)>20:
            warnings.append('Recursive/deep texture CommandList: '+section)
            return state,env
        state=dict(state); env=dict(env); frames=[]; active=True
        for number,raw,source in sections.get(section,[]):
            line=raw.strip(); low=line.lower()
            cond=re.match(r'^(if|elif|else\s+if|else|endif)\b\s*(.*)$',line,re.I)
            if cond:
                cmd=cond.group(1).lower(); expr=cond.group(2)
                if cmd=='if':
                    v=tri(evaluate(expr,env,layout)) if active else False
                    frames.append([dict(state),dict(env),[],active,v is not True])
                    active=active and v is not False
                elif not frames:
                    warnings.append('Unbalanced texture condition: '+section)
                else:
                    f=frames[-1]
                    if active: f[2].append((state,env))
                    if cmd=='endif':
                        frames.pop()
                        if f[3] and f[4]: f[2].append((f[0],f[1]))
                        if f[2]:
                            state=_merge_texture_states([x[0] for x in f[2]])
                            env=join_env([x[1] for x in f[2]])
                        else: state,env=f[0],f[1]
                        active=f[3]
                    else:
                        state,env=dict(f[0]),dict(f[1])
                        v=True if cmd=='else' else tri(evaluate(expr,env,layout)) if f[3] and f[4] else False
                        active=f[3] and f[4] and v is not False
                        f[4]=f[4] and v is not True
                continue
            if not active: continue
            if low.startswith(';'):
                line=line[1:].strip(); low=line.lower()
                if not re.match(r'drawindexed\s*=',low): continue
            a=ASSIGN.match(line)
            if a:
                if not low.startswith('post '): env[a.group(1).lower()]=evaluate(a.group(2),env,layout)
                continue
            if '=' not in line: continue
            key,value=(x.strip() for x in line.split('=',1)); key=key.lower()
            resource=_resource_name(value)
            if _BINDING.fullmatch(key) or key.startswith('resource'):
                # Resolve aliases at assignment time, before another draw can rebind them.
                state[key]=state.get(resource, frozenset({resource if resource.startswith('resource') else None}))
            elif key=='run':
                if resource in sections:
                    state,env=walk(resource,state,env,stack+[section],layout)
                elif resource=='restoreinitialtextures':
                    state={k:v for k,v in state.items() if not _BINDING.fullmatch(k)}
            elif key=='drawindexed':
                loc=(str(Path(source).resolve()),number)
                records.setdefault(loc,[]).append(dict(state))
        if frames: warnings.append('Unclosed texture branch: '+section)
        return state,env

    _,env=walk('constants',{}, {},[])
    ready={'$mod_enabled':1,'$object_detected':1,'$active':1}
    def mark_ready():
        env.update(ready)
        for k in list(env):
            if re.fullmatch(r'\$merge_status_id(?:_\d+)?',k): env[k]=2
    mark_ready()
    _,env=walk('present',{},env,[])
    mark_ready()
    for name,rows in sections.items():
        if _COMPONENT.fullmatch(name):
            layout=primary_layout([(n,s) for n,s,_ in rows])
            _,env=walk(name,{},env,[],layout)
    return records,warnings


def _texture_geometry(mod, ini):
    from wwmi_multibuffer import find_multibuffer_ini

    authored_ini = find_multibuffer_ini(mod, preferred=ini)
    if authored_ini is None:
        return ini, None
    from wwmi_geometry import load

    return authored_ini, load(authored_ini)


def resolve_textures(mod,ini,names=None,*,metadata=None):
    """Return per-part evidence; never choose arbitrary slots or unknown maps.

    status: resolved, probable, ambiguous, unknown_role, missing_file, no_local.
    Probable (sRGB only) requires visual confirmation; not proven Albedo.
    """
    if metadata is None:
        ini, geometry = _texture_geometry(mod, ini)
        if geometry is None:
            from wwmi_ini import parse_draws
            metadata={}; parse_draws(ini,metadata=metadata)
        else:
            metadata = geometry.metadata
    sections=_texture_sections(ini); records,warnings=_default_texture_bindings(sections)
    fallback_records=None
    resources={}
    for name,rows in sections.items():
        if not name.startswith('resource'): continue
        p=_local_resource(rows,mod)
        if p is not None and p.suffix.lower() in _TEXTURE_SUFFIXES:
            resources[name]=(p,_texture_values(rows).get('format',''))
    # Old hash-based overrides: use only referenced resources whose exported
    # filename explicitly names the component; never borrow a different one.
    legacy=set()
    for name,rows in sections.items():
        if name.startswith('textureoverride') and not _COMPONENT.fullmatch(name):
            target=_resource_name(_texture_values(rows).get('this',''))
            if target in resources: legacy.add(target)
    result={}
    for part in (metadata if names is None else names):
        parent=part
        if parent not in metadata:
            from virtual_subparts import PREFIX
            parent=part.rsplit(PREFIX,1)[0]
        if parent not in metadata:
            result[part]={'status':'unknown_part','path':None,'candidates':[]}; continue
        info=metadata[parent]; component=int(info['component'])
        loc=(str(Path(info.get('source_file', ini)).resolve()),
             info['source_line'] if 'source_line' in info else info['line'])
        states=records.get(loc,[])
        if not states:
            # Explicitly inspected non-default/hidden parts retain the conservative resolver.
            if fallback_records is None:
                fallback_records,extra=texture_bindings(sections); warnings.extend(extra)
            states=fallback_records.get(loc,[])
        candidates={}; definite=set()
        def add(resource,binding='',optional=False):
            if resource not in resources: return
            path,fmt=resources[resource]
            if binding.startswith('ps-t['):
                filt=binding[5:-1].lower()
                fmt=_texture_values(sections.get(filt,[])).get('match_format',fmt)
            role=_texture_role(resource,path,fmt,binding)
            old=candidates.get(path)
            order={'other':0,'unknown':1,'probable':2,'explicit':3}
            if old is None or order[role]>order[old['role']]:
                candidates[path]={'resource':resource,'path':str(path),'role':role,'exists':path.is_file(),'binding':binding}
            if not optional and role in ('explicit', 'probable'): definite.add(path)
        has_local_reference = False
        for state in states:
            for slot,values in state.items():
                has_local_reference |= any(resource in resources for resource in values)
                # Resource variables carry aliases between commands. Only
                # shader slots and declared RabbitFX roles bind them to a draw.
                if not (_BINDING.fullmatch(slot) or slot.startswith('resource\\rabbitfx\\')):
                    continue
                for resource in values:
                    if resource: add(resource,slot,len(values)>1 or len(states)>1)
        # Do not guess from component hashes when local resource routing
        # exists but the effective texture binding is unknown.
        if not candidates and not has_local_reference:
            for resource in sorted(legacy):
                if component in _component_hint(resources[resource][0]): add(resource,'legacy hash / component filename')
        explicit=[p for p,d in candidates.items() if d['role']=='explicit']
        probable=[p for p,d in candidates.items() if d['role']=='probable']
        eligible=explicit or probable
        selected=None
        if len(eligible)>1 or eligible and eligible[0] not in definite: status='ambiguous'
        elif eligible:
            p=eligible[0]
            if p.is_file(): selected=str(p); status='resolved' if explicit else 'probable'
            else: status='missing_file'
        elif candidates:
            status='unknown_role' if any(d['role']=='unknown' for d in candidates.values()) else 'no_local'
        else: status='no_local'
        result[part]={'status':status,'path':selected,'candidates':list(candidates.values()),'parent':parent}
    return {'parts':result,'warnings':warnings}


def load_texture_uv(mod,ini,vertex_count):
    """Read TEXCOORD0.xy from declared interleaved WWMI layout; return raw UV.

    No clipping, wrapping, or V flip here: display conversion belongs to 050B.
    """
    sections=_texture_sections(ini); matches=[]
    for name,rows in sections.items():
        if not name.startswith('resource'): continue
        p=_local_resource(rows,mod)
        if p is not None and p.name.lower()=='texcoord.buf':
            values=_texture_values(rows); matches.append((p,values.get('format','').upper().removeprefix('DXGI_FORMAT_'),values.get('stride','')))
    unique=set(matches)
    if len(unique)!=1: raise ValueError('Missing or conflicting TexCoord.buf declaration')
    path,fmt,stride=unique.pop()
    dtype={'R16G16_FLOAT':'<f2','R32G32_FLOAT':'<f4'}.get(fmt)
    if dtype is None: raise ValueError('Unsupported TexCoord format: '+fmt)
    stride=int(stride); item=np.dtype(dtype).itemsize
    if vertex_count<=0 or stride<item*2 or stride%item or path.stat().st_size!=vertex_count*stride:
        raise ValueError('TexCoord layout does not match Position vertex count')
    raw=np.fromfile(path,dtype=dtype).reshape(vertex_count,stride//item)
    uv=raw[:,:2].astype(np.float32)
    if not np.isfinite(uv).all(): raise ValueError('Non-finite TEXCOORD0')
    return uv

# 050B — viewer-only texture rendering. No geometry or mod-file writes.
from collections import OrderedDict


def texture_mode_allowed(mode,wire=False):
    return not wire and mode in ('Original','Current','Preview')


def display_uv(raw,ids):
    uv=np.asarray(raw[ids],dtype=np.float32).copy()
    # WWMI/DirectX UVs use top-left image origin; VTK uses bottom-left.
    uv[:,1]=1.0-uv[:,1]
    return uv


class TextureCache:
    """Bounded per-viewer decoded texture cache, invalidated by file stamps."""
    def __init__(self,max_bytes=128*1024*1024):
        self.max_bytes=max_bytes; self.items=OrderedDict(); self.total=0

    def clear(self):
        self.items.clear(); self.total=0

    def get(self,path):
        path=Path(path).resolve(); st=path.stat()
        key=(str(path),st.st_size,st.st_mtime_ns,st.st_ctime_ns)
        if key in self.items:
            self.items.move_to_end(key); return self.items[key][0]
        import pyvista as pv
        from PIL import Image
        with Image.open(path) as image:
            w,h=image.size
            # Bound the displayed texture, not the original DDS resolution.
            # Pillow's own decompression-bomb protection remains enabled.
            # RGB intentionally excludes shader-specific alpha/cutout behavior.
            rgb=image.convert('RGB')
            if max(w,h)>4096:
                rgb.thumbnail((4096,4096),Image.Resampling.LANCZOS)
            pixels=np.asarray(rgb,dtype=np.uint8).copy()
        after=path.stat()
        if (after.st_size,after.st_mtime_ns,after.st_ctime_ns)!=(st.st_size,st.st_mtime_ns,st.st_ctime_ns):
            raise ValueError('Texture changed during decoding')
        texture=pv.numpy_to_texture(pixels)
        texture.SetRepeat(True); texture.SetInterpolate(True)
        size=pixels.nbytes
        for old in list(self.items):
            if old[0]==str(path): self.total-=self.items.pop(old)[1]
        if size<=self.max_bytes:
            while self.items and self.total+size>self.max_bytes:
                self.total-=self.items.popitem(last=False)[1][1]
            self.items[key]=(texture,size); self.total+=size
        return texture


def clear_view_textures(parts):
    import pyvista as pv
    for _,_,mesh,actor,color in parts:
        actor.SetTexture(None)
        actor.GetProperty().SetColor(*pv.Color(color).float_rgb)


def apply_view_textures(mod,ini,parts,cache,log):
    """Apply local albedo to existing actors; leave unresolved parts solid."""
    clear_view_textures(parts)
    if not parts: return 0
    try:
        from wwmi_draw_uv import canonical_uv_files, read_canonical_uv, viewer_coords
        from pathlib import Path
        bank = None
        if canonical_uv_files(mod):
            from wwmi_body_resources import scope_for_model, assert_current
            from wwmi_ini import parse_draws
            from wwmi_body_discovery import discover_bodies
            from wwmi_geometry import named_draws
            scope = scope_for_model(mod)
            if scope is None:
                raise ValueError('Per-draw UV input has no verified source scope')
            assert_current(mod)
            bank = read_canonical_uv(mod,parse_draws(ini),scope['body']['vertices'])
            source = Path(scope['source'])
            inventory, reports = discover_bodies(source,validate=False)
            selected = next(b for b in inventory['bodies'] if b['body_key']==scope['body_key'])
            metadata = dict(named_draws(reports[selected['id']]))
            if selected['errors'] or set(metadata)!=set(bank.draws):
                raise ValueError('Source draw inventory changed')
            mod, ini, geometry = source, source/selected['ini'], None
        else:
            ini, geometry = _texture_geometry(mod, ini)
            metadata = geometry.metadata if geometry is not None else None
            bank = geometry.uv_bank if geometry is not None else None
        report=resolve_textures(mod,ini,[x[0] for x in parts],metadata=metadata)
        for warning in report['warnings']: log('[Textures] '+warning)
    except Exception as exc:
        log('[Textures] Could not resolve INI: '+str(exc)); return 0
    uv=geometry.texcoords if geometry is not None else None
    uv_error=None; count=0
    for name,ids,mesh,actor,color in parts:
        item=report['parts'].get(name,{})
        status=item.get('status','unknown_part'); path=item.get('path')
        if not path or status not in ('resolved','probable'):
            reason={'no_local':'No local texture available for this element.',
                    'missing_file':'Referenced local texture is missing.',
                    'unknown_role':'Local texture found, but Albedo could not be identified.',
                    'ambiguous':'Ambiguous Albedo assignment; left solid.'}.get(status,'No resolved texture assignment.')
            log(f'[Textures] {name}: {reason}'); continue
        if bank is None and uv is None and uv_error is None:
            try:
                n=len(load_positions(Path(mod)/'Meshes'/'Position.buf'))
                uv=load_texture_uv(mod,ini,n)
            except Exception as exc: uv_error=str(exc)
        if uv_error is not None:
            log(f'[Textures] {name}: UV unavailable: {uv_error}'); continue
        try:
            if bank is not None:
                raw = viewer_coords(bank,name,ids)
                coordinates = display_uv(raw,np.arange(len(raw)))
            else:
                coordinates = display_uv(uv,ids)
            tex=cache.get(path)
            mesh.active_texture_coordinates=coordinates
            actor.SetTexture(tex)
            actor.GetProperty().SetColor(1.,1.,1.)
            count+=1
            suffix=' (probable Albedo; verify visually)' if status=='probable' else ''
            log(f'[Textures] {name}: {Path(path).name}{suffix}')
        except Exception as exc:
            actor.SetTexture(None)
            import pyvista as pv
            actor.GetProperty().SetColor(*pv.Color(color).float_rgb)
            log(f'[Textures] {name}: Could not load texture: {exc}')
    log(f'[Textures] Loaded {count}/{len(parts)} parts.')
    return count


class ViewerTextureController:
    """Attach a local button to the existing embedded 049J viewer panel.

    Does not replace GUI methods, signals, preview handles, or camera state.
    """
    def __init__(self,plot,host):
        from PySide6.QtWidgets import QPushButton
        self.plot=plot; self.host=host; self.cache=TextureCache()
        self.parts=[]; self.mod=None; self.ini=None; self.mode=None; self.wire=False
        self.button=QPushButton('Load Textures',host.viewhost.parentWidget())
        self.button.setObjectName('viewerLoadTextures')
        self.button.setCheckable(True)
        panel=host.viewhost.parentWidget().layout()
        # Separate row to avoid compressing the existing mode/wireframe controls.
        panel.insertWidget(2,self.button)
        self.button.clicked.connect(self.toggle)
        host.viewer_mode.w.currentTextChanged.connect(self.controls_changed)
        host.wire.w.toggled.connect(self.controls_changed)
        host.mod.w.textChanged.connect(self.mod_changed)
        self.sync()

    def log(self,message): self.host.say(message+'\n')

    def sync(self):
        allowed=(bool(self.parts) and texture_mode_allowed(self.mode,self.wire)
                 and texture_mode_allowed(self.host.viewer_mode.get(),self.host.wire.get())
                 and self.host.viewer_mode.get()==self.mode and self.host.wire.get()==self.wire
                 and self.mod==os.path.abspath(self.host.mod.get()))
        self.button.setEnabled(allowed)
        self.button.setText('Unload Textures' if self.button.isChecked() else 'Load Textures')
        self.button.setToolTip('Display local Albedo textures' if allowed else
            'Display a solid Original, Current or Preview geometry first (not Comparison, Displacement or Wireframe).')

    def controls_changed(self,*args):
        if not texture_mode_allowed(self.host.viewer_mode.get(),self.host.wire.get()):
            self.button.setChecked(False)
            if self.parts:
                clear_view_textures(self.parts); self.plot.render()
        self.sync()

    def mod_changed(self,*args):
        if self.mod!=os.path.abspath(self.host.mod.get()):
            self.button.setChecked(False)
            if self.parts:
                clear_view_textures(self.parts); self.plot.render()
            self.parts=[]; self.cache.clear()
        self.sync()

    def begin(self,mod,ini,mode,wire):
        if self.mod!=os.path.abspath(mod):
            self.button.setChecked(False); self.cache.clear()
        self.parts=[]; self.mod=os.path.abspath(mod); self.ini=ini
        self.mode=mode; self.wire=wire
        if not texture_mode_allowed(mode,wire): self.button.setChecked(False)
        self.sync()

    def finish(self,parts):
        self.parts=parts
        if self.button.isChecked() and texture_mode_allowed(self.mode,self.wire):
            self.load()
        self.sync()

    def load(self):
        n=apply_view_textures(self.mod,self.ini,self.parts,self.cache,self.log)
        if not n: self.button.setChecked(False)
        return n

    def toggle(self,checked):
        if self.host.busy or not getattr(self.host,'_viewer_has_geometry',False):
            self.button.setChecked(not checked); self.sync(); return
        if checked:
            if not self.button.isEnabled(): self.button.setChecked(False)
            else: self.load()
        else:
            clear_view_textures(self.parts)
            self.log('[Textures] Unloaded. Solid view restored.')
        self.plot.render(); self.sync()


def _texture_controller(plot):
    existing=getattr(plot,'_thicc_texture_controller',None)
    if existing is not None: return existing
    # Ordinary PyVista Plotters (experiments/standalone) remain unchanged.
    widget=None
    try:
        widget=plot.interactor
        while widget is not None:
            if all(hasattr(widget,k) for k in ('viewer_mode','wire','viewhost','mod','say')):
                controller=ViewerTextureController(plot,widget)
                plot.__dict__['_thicc_texture_controller']=controller
                return controller
            widget=widget.parentWidget()
    except (AttributeError,ImportError,RuntimeError) as exc:
        if widget is not None and hasattr(widget,'say'):
            widget.say('[Textures] Could not initialize texture controls: '+str(exc)+'\n')
        return None
    return None


if __name__=='__main__':
    import sys,json,traceback,faulthandler
    faulthandler.enable()
    try:
        print("Python:",sys.executable,flush=True)
        if len(sys.argv)==3 and sys.argv[1]=='--textures':
            ini=Path(sys.argv[2]).resolve(); mod=ini.parent
            report=resolve_textures(mod,ini)
            try:
                n=len(load_positions(mod/'Meshes'/'Position.buf'))
                uv=load_texture_uv(mod,ini,n)
                report['uv']={'vertices':n,'min':uv.min(axis=0).tolist(),'max':uv.max(axis=0).tolist()}
            except (OSError,ValueError) as exc: report['uv']={'error':str(exc)}
            print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
            print('[050A] Texture Resolver diagnostic completed.',flush=True)
        else:
            show(**json.loads(sys.argv[1]))
    except Exception:
        traceback.print_exc()
        sys.exit(1)


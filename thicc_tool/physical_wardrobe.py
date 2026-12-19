"""02L-B: read-only presentation of the 02L-A inventory.

02L-G separates the normal Wardrobe from the technical inventory. The original
rows/requests API remains diagnostic for source-only experiments; the GUI uses
wardrobe_rows/wardrobe_requests. No preview is an accepted anatomy.
"""
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

OVERVIEW = '@physical:overview'
ALL_FOLDERS = None


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    detail: str
    state: str
    vertices: object = '—'
    expandable: bool = False
    depth: int = 0
    label: str = ''


class PhysicalWardrobe:
    def __init__(self, inventory):
        self.inventory = inventory
        self.records = {r['id']: r for r in inventory.records if r['result'] == 'viable_hypothesis'}
        self.groups = {}
        self.by_hypothesis = {}
        self.previews = {}
        self.clouds = {p['path']: p for p in inventory.positions if p.get('point_cloud_candidate_only')}
        for g in inventory.groups:
            candidates = tuple(h for h in g['hypotheses'] if h in self.records)
            if not candidates:
                continue
            k = '@physical:index:' + g['index']
            preferred = g.get('preferred_hypothesis')
            preferred=preferred if preferred in candidates else None
            self.groups[k] = (g, candidates, preferred)
            preview=preferred
            # Display-only tie resolution for two formats of the SAME named
            # Position/Index family. Topology metrics already exist in 02L-A.
            # Never decide between different Position resources, never alter
            # the inventory's diagnostic preference or semantic status.
            if (preview is None and g['named_index'] and g['tier']=='same_directory_family'
                    and len(candidates)==2 and len({self.records[h]['position'] for h in candidates})==1
                    and {self.records[h]['index_width_bytes'] for h in candidates}=={2,4}
                    and all(self.records[h]['metrics']['xyz_evidence']=='finite_varying_xyz' for h in candidates)):
                a,b=sorted(candidates,key=lambda h:self.records[h]['metrics']['degenerate_fraction'])
                if self.records[a]['metrics']['degenerate_fraction']<self.records[b]['metrics']['degenerate_fraction']:
                    preview=a
            if preview is not None:self.previews[k]=preview
            for h in candidates:
                if h in self.by_hypothesis:
                    raise ValueError('Physical hypothesis belongs to more than one index group')
                self.by_hypothesis[h] = k
        folders = {self.folder(g['index']) for g, _, _ in self.groups.values()}
        folders.update(self.folder(p) for p in self.clouds)
        self.folders = tuple(sorted(folders, key=lambda x: (x.casefold(), x)))
        def scope_score(folder):
            hs=[h for k,h in self.previews.items() if self.groups[k][0]['named_index'] and self.folder(self.groups[k][0]['index'])==folder]
            return len(hs),sum(self.records[h]['metrics']['referenced_nondegenerate_vertices'] for h in hs)
        self.scope = max(self.folders,key=scope_score) if self.folders else ALL_FOLDERS
        self.expanded = set()
        self._islands = {}
        self.selected = (OVERVIEW,)
        self.enrichment = None
        self.enrichment_attempted = False
        self.enrichment_error = None
        self.authored_body = None
        self.review_roles = {}
        self.review_anatomy = {}
        self.review_mixed = set()
        self.review_saved = set()
        self.review_labels = {}
        self.manual_roles = {}
        self.manual_anatomy = {}

    @staticmethod
    def folder(path):
        return str(PurePosixPath(path).parent)

    @property
    def source(self): return self.inventory.source

    def in_scope(self, path):
        return self.scope is ALL_FOLDERS or self.folder(path) == self.scope

    def set_scope(self, scope):
        if scope is not ALL_FOLDERS and scope not in self.folders:
            raise ValueError('Unknown resource folder')
        if scope != self.scope:
            self.scope = scope
            self.selected = (OVERVIEW,)

    @staticmethod
    def hypothesis_key(h): return '@physical:mesh:' + h

    @staticmethod
    def island_key(h, island): return '@physical:island:' + h + ':' + str(island)

    @staticmethod
    def cloud_key(path): return '@physical:points:' + path

    def overview(self):
        # One explicitly provisional representative per named Index; never all
        # layouts. No arbitrary choice between different Position resources.
        return tuple(self.previews[k] for k,(g,_,_) in self.groups.items()
                     if g['named_index'] and k in self.previews and self.in_scope(g['index']))

    def counts(self):
        groups = [g for g, _, _ in self.groups.values() if self.in_scope(g['index'])]
        return len(groups), len(self.overview()), sum(self.in_scope(p) for p in self.clouds)

    def _description(self, h):
        r = self.records[h]
        return 'R%d · %s' % (8*r['index_width_bytes'], r['position'])

    def _island_rows(self, h, depth):
        # Full lists are requested only when the user expands a specific mesh.
        for i, nv, nt in self._islands.get(h, ()):
            yield Row(self.island_key(h, i), 'Island %s' % i, '%s triangles' % nt,
                      'Physical island', nv, depth=depth)

    def adopt_enrichment(self, enrichment):
        if enrichment.inventory is not self.inventory:
            raise ValueError('Enrichment belongs to another inventory')
        self.enrichment=enrichment; self.enrichment_attempted=True; self.enrichment_error=None
        self.authored_body=None
        self.review_roles.clear(); self.review_anatomy.clear(); self.review_mixed.clear()
        self.review_saved.clear(); self.review_labels.clear()
        self.manual_roles.clear(); self.manual_anatomy.clear()
        self.folders=tuple(sorted(set(self.folders)|{self.folder(r['index']) for r in enrichment.ranges.values()},key=lambda x:(x.casefold(),x)))

    def set_authored_body(self, key):
        if key is not None and (self.enrichment is None or key not in {b['body_key'] for b in self.enrichment.bodies}):
            raise ValueError('Unknown authored body')
        self.authored_body=key

    def clear_detection_review(self, body_key):
        if self.enrichment is None: return
        for did,d in self.enrichment.draws.items():
            if d['body_key']==body_key:
                key=self.draw_key(did); self.review_roles.pop(key,None); self.review_anatomy.pop(key,None)
                self.review_labels.pop(key,None)
        self.review_mixed.discard(body_key); self.review_saved.discard(body_key)

    def adopt_detection_review(self, body_key, roles, anatomy=None, mixed=False, *, saved=False, labels=None):
        """Project existing suggestions or validated saved Wardrobe by exact draw.

        The saved flag labels a transient readback, not a new accepted context
        or output authorization. Manual edits remain separate.
        """
        if self.enrichment is None:raise ValueError('No authored metadata')
        rows={d['name']:self.draw_key(did) for did,d in self.enrichment.draws.items()
              if d['body_key']==body_key and d['status']!='unreachable'}
        if not rows or set(rows)!=set(roles) or any(r not in ('skin','garment','frozen') for r in roles.values()):
            raise ValueError('Detection review does not match the authored body')
        if anatomy is not None and not set(anatomy)<=set(rows):
            raise ValueError('Detection review Anatomy does not match the authored body')
        self.clear_detection_review(body_key)
        self.review_roles.update({rows[n]:r for n,r in roles.items()})
        if anatomy is not None:self.review_anatomy.update({k:n in anatomy for n,k in rows.items()})
        if mixed:self.review_mixed.add(body_key)
        if saved:
            self.review_saved.add(body_key)
            self.review_labels.update({rows[n]:label for n,label in (labels or {}).items() if n in rows})

    def _body_for_manual(self):
        if self.enrichment is None:raise ValueError('Wait for INI enrichment before assigning roles')
        if self.authored_body is not None:return self.authored_body
        if len(self.enrichment.bodies)==1:return self.enrichment.bodies[0]['body_key']
        raise ValueError('Choose one authored body before assigning or saving roles')

    def _manual_draws(self, keys):
        body=self._body_for_manual(); out=[]
        for k in keys:
            if not k.startswith('@physical:draw:'):
                raise ValueError('Select named authored DrawIndexed rows, not physical hypotheses or islands')
            d=self.enrichment.draws.get(k[len('@physical:draw:'):])
            if (d is None or d['body_key']!=body or d['inspection_status'] not in ('local_geometry','local_geometry_runtime_unverified')
                    or not d.get('name') or d['inspection_range_id'] not in self.enrichment.ranges):
                raise ValueError('Component has no verified local range in the chosen body: '+(d.get('name') or 'Unknown component' if d else 'Unknown component'))
            out.append(k)
        if not out:raise ValueError('Select one or more authored draws')
        return tuple(out)

    def _component_selection(self, keys):
        # Full Body and physical inspection rows are not assignments. Ignore
        # them in a mixed selection, just as the analyzed Wardrobe ignores its
        # virtual Full Body row. A wholly virtual selection is not editable.
        selected=tuple(k for k in keys if k.startswith('@physical:draw:'))
        if not selected:raise ValueError('Select one or more character components, not Full Body.')
        return self._manual_draws(selected)

    def assign_manual(self, keys, role):
        if role not in ('skin','garment','frozen'):raise ValueError('Unknown role')
        self.manual_roles.update({k:role for k in self._component_selection(keys)})

    def include_manual(self, keys, include):
        self.manual_anatomy.update({k:bool(include) for k in self._component_selection(keys)})

    def clear_manual(self):
        body=self._body_for_manual()
        for did,d in self.enrichment.draws.items():
            if d['body_key']==body:
                k=self.draw_key(did); self.manual_roles.pop(k,None); self.manual_anatomy.pop(k,None)

    def assignment_fields(self, d):
        """Complete a draft using conservative defaults, never classify geometry.

        An explicit Anatomy edit survives role changes. A role edit otherwise
        uses the conventional Skin + face reference rule. Saved/suggested
        effective fields are carried forward when the user has not edited them.
        """
        k=self.draw_key(d['id'])
        role=self.manual_roles.get(k,self.review_roles.get(k,'frozen'))
        source='manual' if k in self.manual_roles else ('saved' if d['body_key'] in self.review_saved else 'suggested') if k in self.review_roles else 'default'
        if k in self.manual_anatomy:
            anatomy=self.manual_anatomy[k]; default_anatomy=False
        elif k in self.review_anatomy and k not in self.manual_roles:
            anatomy=self.review_anatomy[k]; default_anatomy=False
        else:
            anatomy=role=='skin' or d['component']==2; default_anatomy=True
        return role,anatomy,source,default_anatomy

    def manual_request(self):
        from physical_input_validation import explicit_roles
        body=self._body_for_manual()
        if body in self.review_mixed:
            raise ValueError('Mixed island proposals require reconciliation in the analyzed Wardrobe')
        draws=[d for d in self.enrichment.draws.values() if d['body_key']==body and d['status']!='unreachable']
        # All actual reachable draws still require independently verified
        # geometry. Non-renderable draws are not made valid by freezing them.
        self._manual_draws(self.draw_key(d['id']) for d in draws)
        cfg={k:[] for k in ('skin','move','freeze','anatomy')}
        default_roles=[]; default_anatomy=[]
        for d in draws:
            role,anatomy,source,anatomy_default=self.assignment_fields(d)
            if source=='default':default_roles.append(d['name'])
            if anatomy_default:default_anatomy.append(d['name'])
            cfg[{'skin':'skin','garment':'move','frozen':'freeze'}[role]].append(d['name'])
            if anatomy:cfg['anatomy'].append(d['name'])
        names=tuple(d['name'] for d in draws)
        if len(names)!=len(set(names)):raise ValueError('Ambiguous authored draw names')
        explicit_roles(cfg,names)
        return ManualAssignment(self.enrichment,body,names,cfg,tuple(default_roles),tuple(default_anatomy))

    @staticmethod
    def _auxiliary(path):
        # Presentation only. Never remove these resources from the inventory
        # or the validated preparation / export mapping.
        name=''.join(c for c in PurePosixPath(path).stem.casefold() if c.isalnum())
        return ('shapekey' in name or 'blendremap' in name or
                any(name.endswith(x) for x in ('blend','vector','texcoord','palette','uv','color')))

    def _renderable(self, d):
        return (d['inspection_status'] in ('local_geometry','local_geometry_runtime_unverified')
                and d['inspection_range_id'] in self.enrichment.ranges)

    def select_initial_body(self):
        """At enrichment choose one body, preferring the first physical folder."""
        if self.enrichment is None or self.authored_body is not None:return
        bodies=self.enrichment.bodies
        if not bodies:return
        def score(b):
            return sum(self.in_scope(self.enrichment.ranges[d['inspection_range_id']]['index'])
                       for d in self.enrichment.draws.values()
                       if d['body_key']==b['body_key'] and self._renderable(d))
        self.set_authored_body(max(bodies,key=score)['body_key'])

    def _wardrobe_draws(self):
        if self.enrichment is None:return ()
        return tuple(d for d in self.enrichment.draws.values() if d.get('name') and
                     d['status']!='unreachable' and
                     (self.authored_body is None or d['body_key']==self.authored_body))

    def _fallback_allowed(self, path, draws):
        if self.enrichment is None or self.authored_body is None or not draws:
            return self.in_scope(path)
        # A partial INI may not have proved a range; keep its declared
        # resource folders and physical meshes in its own subtree. Do not
        # accidentally show the previous body's resources after switching.
        owners=self.enrichment.resource_owners.get(path,())
        if owners and self.authored_body not in owners:return False
        declared={x['path'] for d in draws for slot in ('ib','vb0')
                  for x in d.get('binding_resources',{}).get(slot,()) if x.get('path')}
        if path in declared or self.folder(path) in {self.folder(p) for p in declared}:return True
        body=next(b for b in self.enrichment.bodies if b['body_key']==self.authored_body)
        root=PurePosixPath(body['ini']).parent
        if str(root)!='.':return PurePosixPath(path).is_relative_to(root)
        return len(self.enrichment.bodies)==1 and self.in_scope(path)

    def _fallback_meshes(self, draws):
        # Only a named Index and a supported/provisional single representative
        # may be shown as a mesh; never R16/R32 alternatives or raw islands.
        covered={self.enrichment.ranges[d['inspection_range_id']]['index']
                 for d in draws if self._renderable(d)} if draws else set()
        # A fully enriched body already has all its named components.
        if draws and all(self._renderable(d) for d in draws):return ()
        out=[]
        for key,(g,_,_) in self.groups.items():
            h=self.previews.get(key)
            if not h or not g['named_index'] or g['index'] in covered:continue
            if not self._fallback_allowed(g['index'],draws):continue
            r=self.records[h]
            if self._auxiliary(r['index']) or self._auxiliary(r['position']):continue
            out.append((key,h))
        return tuple(out)

    def _fallback_points(self, draws):
        # Genuine unpaired Position can still be inspected, but not arbitrary
        # binary hypotheses, and never as anatomy.
        if draws and all(self._renderable(d) for d in draws):return ()
        from physical_buffer_discovery import name_hints
        return tuple(p for p in self.clouds if self._fallback_allowed(p,draws) and
                     not self._auxiliary(p) and 'position' in name_hints(p)[0])

    def wardrobe_rows(self):
        """Flat end-user projection. Internal identities never change."""
        draws=self._wardrobe_draws()
        yield Row(OVERVIEW,'Full Body','Available local geometry; not a certified game assembly','Virtual')
        for d in draws:
            r=self._draw_row(d,0)
            state={'local_geometry':'Available','local_geometry_runtime_unverified':'Runtime unverified'}.get(d['inspection_status'],'Unavailable')
            yield Row(r.key,r.name,r.detail,state,r.vertices,label=self.review_labels.get(r.key,d.get('label') or ''))
        for n,(k,h) in enumerate(self._fallback_meshes(draws),1):
            r=self.records[h]
            yield Row(k,'Mesh %d'%n,self._description(h)+' · '+r['index'],'Inspection only',
                      r['metrics']['referenced_nondegenerate_vertices'])
        for n,p in enumerate(self._fallback_points(draws),1):
            yield Row(self.cloud_key(p),'Unpaired geometry %d'%n,'No verified Index association · '+p,
                      'Points only',self.clouds[p]['vertices_if_xyz'])

    def wardrobe_requests(self, keys):
        """Visible pieces only; Full Body is a virtual union, never a draw.

        Authored ranges have their own verified layouts/base offsets and may
        span resource folders. For a partial INI only unrepresented physical
        meshes are added. Never blend alternative interpretations of an Index.
        """
        keys=tuple(keys); draws=self._wardrobe_draws()
        authored={self.draw_key(d['id']):d for d in draws}
        fallback=dict(self._fallback_meshes(draws))
        points={self.cloud_key(p):p for p in self._fallback_points(draws)}
        full=OVERVIEW in keys
        if full:
            keys=tuple(k for k,d in authored.items() if self._renderable(d))+tuple(fallback)
            # Unpaired point data remains available individually, but is not
            # silently included in the solid Full Body view.
        picked={}; physical={}; clouds=[]
        for k in keys:
            if k in authored:
                d=authored[k]
                if not self._renderable(d):raise ValueError('No local geometry for this component.')
                picked.setdefault(d['inspection_range_id'],k)
            elif k in fallback:physical.setdefault(fallback[k],None)
            elif k in points:
                if points[k] not in clouds:clouds.append(points[k])
            else:raise ValueError('Select a visible character component.')
        return tuple((k,None) for k in picked.values())+tuple(physical.items()),tuple(clouds)

    @staticmethod
    def draw_key(did): return '@physical:draw:'+did

    def _authored_rows(self,index):
        if self.enrichment is None:return ()
        return tuple(self.enrichment.draws[did] for did in self.enrichment.by_index.get(index,())
                     if self.authored_body is None or self.enrichment.draws[did]['body_key']==self.authored_body)

    def _draw_row(self,d,depth):
        e=self.enrichment; rid=d['inspection_range_id']; r=e.ranges.get(rid)
        body=next(b for b in e.bodies if b['body_key']==d['body_key'])
        state={'local_geometry':'Authored range','local_geometry_runtime_unverified':'Runtime unverified',
               'unreachable':'Unreachable','invalid_geometry':'Invalid range','pending_budget':'Pending budget',
               'degenerate_only':'Degenerate only'}.get(d['inspection_status'],'Unresolved')
        detail=body['ini']+' · '+d['source_file']+':'+str(d['source_line'])
        if r is not None:
            detail+=' · R%d · start %d, count %d, base %d'%(8*r['index_width_bytes'],r['start'],r['count'],r['base_vertex'])
            if len(e.range_owners.get(rid,()))>1:detail+=' · shared range'
            elif any(len(e.resource_owners.get(path,()))>1 for path in (r['position'],r['index'])):detail+=' · shared buffers'
            if e.links.get(rid):detail+=' · %d linked islands'%sum(len(x['islands']) for x in e.links[rid])
        if d.get('inspection_reason') or d.get('reason'):detail+=' · '+(d.get('inspection_reason') or d['reason'])
        if not d['visible']:detail+=' · authored hidden'
        return Row(self.draw_key(d['id']),d['name'] or 'Component %s · %s'%(d['component'],d['label'] or d['source_section']),detail,state,r['referenced_vertices'] if r else '—',depth=depth)

    def rows(self):
        """Technical inventory for source-only diagnostics; not the Wardrobe UI."""
        groups, overview, clouds = self.counts()
        yield Row(OVERVIEW, 'Physical overview', '%d of %d index groups in preview' % (overview, groups), 'View only')
        for key, (g, candidates, preferred) in self.groups.items():
            if not self.in_scope(g['index']): continue
            representative = self.previews.get(key) or (candidates[0] if len(candidates)==1 else None)
            detail = self._description(representative) if representative else '%d possible associations' % len(candidates)
            if representative is not None and representative!=preferred and len(candidates)>1:
                detail += ' · provisional preview (lower degeneracy)'
            if len(candidates)>1: detail += ' · %d options' % len(candidates)
            state = 'Candidate' if not g['named_index'] else 'Ambiguous' if g['status']!='supported_whole_stream_hypothesis' else 'Local mesh'
            nv = self.records[representative]['metrics']['referenced_nondegenerate_vertices'] if representative else '—'
            authored=self._authored_rows(g['index'])
            if authored:detail+=' · %d authored draws'%len(authored)
            # Folder selector already shows path. Keep the complete path in detail.
            name=g['index'] if self.scope is None else PurePosixPath(g['index']).name
            yield Row(key,name,detail+' · '+g['index'],state,nv,True)
            if key not in self.expanded: continue
            for d in authored:
                yield self._draw_row(d,1)
            if len(candidates)==1:
                yield from self._island_rows(candidates[0],1)
            else:
                for h in candidates:
                    r=self.records[h]; hk=self.hypothesis_key(h)
                    yield Row(hk,self._description(h),'%d islands · %d triangles'%(r['metrics']['islands'],r['metrics']['nondegenerate_triangles']),
                              'Preview preference' if h==preferred else 'Provisional preview' if h==self.previews.get(key) else 'Alternative',r['metrics']['referenced_nondegenerate_vertices'],True,1)
                    if hk in self.expanded: yield from self._island_rows(h,2)
        for path in self.clouds:
            if self.in_scope(path):
                yield Row(self.cloud_key(path),path if self.scope is None else PurePosixPath(path).name,'No verified Index association · '+path,'Points only',self.clouds[path]['vertices_if_xyz'])
        if self.enrichment is not None:
            known={g['index'] for g,_,_ in self.groups.values()}
            extra=[]; unknown=[]
            for index in self.enrichment.by_index:
                if index in known:continue
                if index is not None and not self.in_scope(index):continue
                for d in self._authored_rows(index):
                    (extra if d['inspection_status'] in ('local_geometry','local_geometry_runtime_unverified') else unknown).append(d)
            for group,label,items in (('@physical:authored-extra','Additional authored ranges',extra),('@physical:authored-unresolved','Unresolved / unreachable authored draws',unknown)):
                if not items:continue
                yield Row(group,label,'%d records'%len(items),'INI evidence',expandable=True)
                if group in self.expanded:
                    for d in items:yield self._draw_row(d,1)

    def expand_request(self, key):
        """Pure request for a lazy island read, or None for alternative rows."""
        if key in self.groups:
            candidates = self.groups[key][1]
            return candidates[0] if len(candidates)==1 and candidates[0] not in self._islands else None
        if key.startswith('@physical:mesh:'):
            h=key[len('@physical:mesh:'):]
            if h in self.records and h not in self._islands: return h
        return None

    def toggle_expanded(self, key, islands=None):
        if key in self.expanded:
            self.expanded.remove(key); return
        h=self.expand_request(key)
        if h is not None:
            if islands is None: raise ValueError('Island data not loaded')
            self._islands[h]=tuple(islands)
        self.expanded.add(key)

    def requests(self, keys):
        """Resolve selected visible rows, deduplicate parent/children and reject
        two layouts for the same Index. Result is immutable inspection intent.
        """
        keys=tuple(keys)
        if OVERVIEW in keys:
            return tuple((h,None) for h in self.overview()), ()
        if any(k.startswith('@physical:draw:') for k in keys):
            if not all(k.startswith('@physical:draw:') for k in keys):
                raise ValueError('Select authored ranges separately from whole-stream hypotheses.')
            if self.enrichment is None:raise ValueError('No authored metadata')
            chosen={}; by_index={}
            for k in keys:
                d=self.enrichment.draws.get(k[len('@physical:draw:'):])
                if d is None or d['inspection_status'] not in ('local_geometry','local_geometry_runtime_unverified'):
                    raise ValueError('Authored draw has no verified renderable range.')
                if self.authored_body is not None and d['body_key']!=self.authored_body:raise ValueError('Draw outside authored body selection')
                rid=d['inspection_range_id']; r=self.enrichment.ranges[rid]
                if not self.in_scope(r['index']):raise ValueError('Draw outside folder selection')
                signature=(r['position'],r['index_width_bytes'],r['base_vertex'])
                if r['index'] in by_index and by_index[r['index']]!=signature:raise ValueError('Select one authored layout per Index buffer.')
                by_index[r['index']]=signature
                chosen.setdefault(rid,k)
            return tuple((k,None) for k in chosen.values()),()
        if any(k.startswith('@physical:authored-') for k in keys):
            raise ValueError('Expand the authored group to inspect individual ranges.')
        chosen={}; points=[]; by_index={}
        for key in keys:
            if key in self.groups:
                _,candidates,_=self.groups[key]
                h=self.previews.get(key)
                if h is None:
                    if len(candidates)!=1: raise ValueError('Expand the index row and select one geometry alternative.')
                    h=candidates[0]
                islands=None
            elif key.startswith('@physical:mesh:'):
                h=key[len('@physical:mesh:'):]; islands=None
            elif key.startswith('@physical:island:'):
                h,i=key[len('@physical:island:'):].rsplit(':',1); islands={int(i)}
            elif key.startswith('@physical:points:'):
                p=key[len('@physical:points:'):]
                if p not in self.clouds or not self.in_scope(p): raise ValueError('Unknown point candidate')
                if p not in points: points.append(p)
                continue
            else: raise ValueError('Unknown physical selection')
            if h not in self.records or not self.in_scope(self.records[h]['index']): raise ValueError('Unknown physical hypothesis')
            index=self.records[h]['index']
            if index in by_index and by_index[index]!=h:
                raise ValueError('Select only one alternative for each Index buffer.')
            by_index[index]=h
            if h not in chosen or islands is None: chosen[h]=islands
            elif chosen[h] is not None: chosen[h].update(islands)
        return tuple((h,None if i is None else tuple(sorted(i))) for h,i in chosen.items()), tuple(points)

    def scene(self, request):
        """Read on worker thread; Qt/VTK objects are never constructed here."""
        meshes,points=request
        data=[]
        authored_ids=[self.enrichment.draws[h[len('@physical:draw:'):]]['inspection_range_id']
                      for h,_ in meshes if h.startswith('@physical:draw:')]
        batch=self.enrichment.mesh_batch(authored_ids) if len(authored_ids)>1 else {}
        for h,islands in meshes:
            if h.startswith('@physical:draw:'):
                d=self.enrichment.draws[h[len('@physical:draw:'):]]
                m=batch.get(d['inspection_range_id']) or self.enrichment.mesh(d['inspection_range_id'])
                data.append((h,m.positions,m.triangles,m.vertex_indices));continue
            m=self.inventory.mesh(h,islands)
            key=self.island_key(h,islands[0]) if islands is not None and len(islands)==1 else self.hypothesis_key(h)
            data.append((key,m.positions,m.triangles,m.vertex_indices))
        clouds=[(self.cloud_key(p),self.inventory.cloud(p)) for p in points]
        return data,clouds


@dataclass(frozen=True)
class ManualAssignment:
    enrichment: object
    body_key: str
    names: tuple
    cfg: dict
    default_roles: tuple = ()
    default_anatomy: tuple = ()

    @property
    def source(self):return self.enrichment.source

    def bind(self,data):
        from wwmi_body_input import select_body, direct_input
        from wwmi_body_analysis import _matching_enrichment
        from physical_ini_enrichment import LocalSource
        b=select_body(data['inventory'],self.body_key)
        if self.source!=data['source'] or tuple(d['name'] for d in b['draws'])!=self.names:
            raise ValueError('Manual assignments differ from the current authored body')
        _matching_enrichment(data,b,self.enrichment)
        check=LocalSource(self.enrichment.inventory)
        check.hashes.update(check.known);check.hashes.update(self.enrichment._src.hashes);check.verify()
        if data['direct']:
            from wwmi_multibuffer import find_multibuffer_ini
            if not direct_input(self.source,data['inventory'],b) or find_multibuffer_ini(self.source) is not None:
                raise ValueError('Use ordinary Analyze and Wardrobe for this direct input layout')
            self.direct_names(self.source)
            # D proves the same source dependencies, without promoting its
            # temporary model or changing the established direct reader.
            from physical_input_preparation import prepare_body
            with prepare_body(self.enrichment,self.body_key) as prepared:
                if prepared['preparation_status']!='pass' or prepared['preparation_route']!='existing_adapter':
                    raise ValueError(prepared.get('reason','Direct input not verified for explicit Wardrobe'))
        return b

    def direct_names(self,model):
        # Existing direct parser uses shorter names. Reconcile only an exact
        # one-to-one source line/component/range/physical buffer match.
        from wwmi_ini import parse_draws,find_ini
        from wwmi_multibuffer import find_multibuffer_ini
        if str(Path(model).resolve())!=self.source or find_multibuffer_ini(model) is not None:
            raise ValueError('Not the selected direct monobuffer')
        ini=Path(find_ini(str(model))).resolve(); metadata={}; parsed=parse_draws(str(ini),{},metadata)
        mapping={}; used=set()
        for d in self.enrichment.draws.values():
            if d['body_key']!=self.body_key or d['status']=='unreachable':continue
            r=self.enrichment.ranges[d['inspection_range_id']]; n=d['name']
            if (Path(self.source)/d['source_file']).resolve()!=ini or (r['position'],r['index'],r['index_width_bytes'])!=('Meshes/Position.buf','Meshes/Index.buf',4):
                raise ValueError('Direct physical draw layout differs: '+n)
            hits=[]
            for name,m in metadata.items():
                fields=m['draw'].split(','); base=int(fields[2] if len(fields)>2 else 0)
                if m['line']==d['source_line'] and m['component']==d['component'] and tuple(parsed[name])==(r['start'],r['count']) and base==r['base_vertex']:
                    hits.append(name)
            if len(hits)!=1 or hits[0] in used:raise ValueError('Direct draw mapping not unique: '+n)
            mapping[n]=hits[0]; used.add(hits[0])
        if set(mapping)!=set(self.names) or used!=set(parsed):raise ValueError('Direct draw inventory differs from manual selection')
        return mapping


    def install_settings(self, model, *, private=False):
        # Same saved Wardrobe contract. Never replace unrelated configuration
        # or existing virtual subpart decisions with whole-draw guesses.
        from copy import deepcopy
        import cache_storage as storage
        import numpy as np
        from wwmi_ini import find_ini,parse_draws
        from wwmi_body_resources import scope_for_model,assert_current
        from physical_input_validation import validate_input,validate_manual_vertices
        model=Path(model).resolve(); marker=scope_for_model(model)
        if storage.is_private(model)!=private or (private and marker is not None):
            raise ValueError('Manual assignment destination does not match the review scope')
        if marker is not None:
            if marker['source']!=self.source or marker['body_key']!=self.body_key:raise ValueError('Manual assignments belong to another body')
            assert_current(model)
        elif not storage.is_private(model) and str(model)!=self.source:
            raise ValueError('Manual assignments belong to another mod')
        settings=deepcopy(self.cfg)
        default_roles=self.default_roles; default_anatomy=self.default_anatomy
        meta={}; comps={}; draws=parse_draws(find_ini(str(model)),comps,meta)
        if marker is None and not storage.is_private(model):
            names=self.direct_names(model)
            settings={k:[names[n] for n in v] for k,v in settings.items()}
            default_roles=tuple(names[n] for n in default_roles)
            default_anatomy=tuple(names[n] for n in default_anatomy)
        elif tuple(draws)!=self.names:raise ValueError('Canonical draw inventory differs from manual selection')
        mesh=model/'Meshes'; pos=mesh/'Position.buf'; vec=mesh/'Vector.buf'
        if Path(str(pos)+'.orig').exists()!=Path(str(vec)+'.orig').exists():raise ValueError('Incomplete original buffer pair')
        original=Path(str(pos)+'.orig') if Path(str(pos)+'.orig').exists() else pos
        P=np.fromfile(original,'<f4').reshape(-1,3); I=np.fromfile(mesh/'Index.buf','<u4'); faces={}
        if Path(str(vec)+'.orig').exists() and Path(str(vec)+'.orig').stat().st_size!=len(P)*8:
            raise ValueError('Original Vector size differs from original Position')
        for n,(start,count) in draws.items():
            if start<0 or count<=0 or count%3 or start+count>len(I):raise ValueError('Invalid manual draw range: '+n)
            fields=meta[n]['draw'].split(','); t=I[start:start+count].astype(np.int64)+int(fields[2] if len(fields)>2 else 0)
            if t.min()<0 or t.max()>=len(P):raise ValueError('Invalid manual vertex range: '+n)
            faces[n]=t.reshape(-1,3)
        vertices=lambda n:np.unique(faces[n])
        validate_input(dict(M=str(mesh),N=len(P),P0=P,COMP=comps,DRAWS=draws,faces=faces,verts=vertices))
        validate_manual_vertices(settings,draws,vertices,len(P))
        saved=storage.read_section(model,'thicc.json',{}) or {}
        if saved.get('virtual_subparts'):raise ValueError('Saved island assignments retained; edit them in analyzed Wardrobe')
        previous={n:k for k in ('skin','move','freeze') for n in saved.get(k,[])}
        proposed={n:k for k in ('skin','move','freeze') for n in settings[k]}
        changed=[n for n in default_roles if n in previous and previous[n]!=proposed[n]]
        if 'anatomy' in saved:
            old_anatomy=set(saved['anatomy']); new_anatomy=set(settings['anatomy'])
            changed.extend(n for n in default_anatomy if n in previous and
                           (n in old_anatomy)!=(n in new_anatomy))
        if changed:raise ValueError('Saved Wardrobe differs from draft defaults. Use Analyze to recover saved assignments or explicitly edit: '+', '.join(dict.fromkeys(changed)))
        updated=deepcopy(saved); updated.update(settings)
        storage.write_sections(model,{'thicc.json':updated},expected_settings=saved,check_settings=True)
        return updated

"""Anatomical producer. Analyze runs here without importing the deformation engine.
The legacy research runner may explicitly request anatomy before a private trial.
"""
import numpy as np
import os
import skeleton
from anatomy_geometry import FREEZE_RE, load_bones, band_stats, measure
from analysis_context import AnalysisContext
from cache_storage import is_private, backup_originals
from morphology_context import save as save_morphology_context, production_owner
from central_bone_axis import analyze as analyze_central_axis, attach as attach_central_axis
from source_versions import session, assert_unchanged
from wwmi_ini import find_ini
from engine_input import load_input


def build_anatomy(inputs, *, manual_roles=False):
    """Build anatomy using original algorithms; diagnose returns the existing diagnostic contract."""
    mod = inputs['mod']
    mode = inputs['mode']
    cfg = inputs['cfg']
    amounts = inputs['amounts']
    ini = inputs['ini']
    COMP = inputs['COMP']
    draw_meta = inputs['draw_meta']
    DRAWS = inputs['DRAWS']
    context_input_cfg = inputs['context_input_cfg']
    experimental_context = inputs['experimental_context']
    persistent_key = inputs['persistent_key']
    wwmi_structure_summary = inputs['wwmi_structure_summary']
    options = inputs['options']
    prepared_geometry = inputs['prepared_geometry']
    P0 = inputs['P0']
    N = inputs['N']
    T = inputs['T']
    context = inputs['context']
    verts = inputs['verts']
    tris = inputs['tris']
    faces = inputs['faces']
    info = inputs['info']
    M = inputs['M']
    if manual_roles:
        from physical_input_validation import validate_input, validate_manual_vertices
        if mode!='diagnose':raise ValueError('Explicit Wardrobe is a Detection-only entry')
        validate_input(inputs)
        roles=validate_manual_vertices(cfg,DRAWS,verts,N)
        if cfg.get('virtual_subparts'):
            raise ValueError('Existing island assignments require the analyzed Wardrobe')
        # Explicit roles are authoritative. No automatic Surface/Stickman
        # classification or ARF role proposals on this path. Anatomical
        # reconstruction, measurements, context staging and 067 are unchanged.
        from anatomical_reconstruction import reconstruct
        reference=reconstruct(ini,draw_meta)
        automatic_evidence={}  # no automatic evidence was computed
        suggested=[]; explicit_skin=set(cfg['skin']); explicit_roles=set(roles)
        recovered=[]; arf_ok=True
        print('[02L-F] Explicit Wardrobe | automatic classification and ARF skipped',flush=True)
    else:
        from detection_cache import detection
        automatic_evidence = detection(P0, faces, COMP,
                                      ini, draw_meta, M, load_bones, context=context)
        suggested = [n for n in DRAWS if automatic_evidence[n]['role'] == 'skin']
        explicit_skin = set(cfg.get('skin', []))
        explicit_roles = explicit_skin | set(cfg.get('freeze', [])) | set(cfg.get('move', []))
        reference = dict(active=[], uncertain=[], notes=[])
        recovered = []
        arf_ok = True
        try:
            from anatomical_reconstruction import reconstruct, diagnose as arf_diagnose
            reference = reconstruct(ini, draw_meta)
            if mode == 'diagnose':
                print('[Full Body] Default reference: %d active, %d unresolved draws' % (len(reference['active']), len(reference['uncertain'])))
                for note in reference['notes']: print('[Full Body]', note)
            effective_skin = [n for n in DRAWS if n in explicit_skin or (n not in explicit_roles and n in suggested)]
            base_anatomy = [n for n in cfg.get('anatomy',[]) if n in DRAWS] or effective_skin + [n for n in DRAWS if COMP[n]==2]
            candidates = arf_diagnose(P0, faces, COMP, ini, draw_meta, automatic_evidence, M, load_bones, reference, blocked=explicit_roles | {n for n in DRAWS if FREEZE_RE.search(n)}, anatomy=base_anatomy, effective_skin=effective_skin, context=context) or []
            recovered = [n for n in candidates if n not in explicit_roles and not FREEZE_RE.search(n)]
            suggested.extend(recovered)
            print('[ARF] Effective Skin recovery:', recovered)
            if set(candidates)-set(recovered): print('[ARF] Protected by saved roles or Frozen rule:', sorted(set(candidates)-set(recovered)))
        except Exception as exc:
            arf_ok = False
            print('[ARF] Recovery unavailable (original classification retained):', repr(exc))
    def role_for(n):
        if n in explicit_skin: return 'skin'
        if n in cfg.get('freeze', []): return 'frozen'
        if n in cfg.get('move', []): return 'garment'
        if COMP[n] in (0,1,2): return 'frozen'
        if n in suggested: return 'skin'
        return 'frozen' if FREEZE_RE.search(n) else 'garment'
    # A saved anatomy selection is authoritative. Otherwise use effective skin
    # (manual overrides included) plus known face; no topology veto.
    saved_anatomy = cfg.get('anatomy', [])
    anatomy_names = list(saved_anatomy) if saved_anatomy else [n for n in DRAWS if role_for(n)=='skin' or COMP[n]==2]
    unknown = [n for n in anatomy_names if n not in DRAWS]
    anatomy_names = [n for n in dict.fromkeys(anatomy_names) if n in DRAWS]
    # 048: parent-level Weighted Detection / ARF remain intact. Partition only
    # after their proposal, before anatomy, measurements or deformation.
    physical_draws = dict(DRAWS)
    physical_faces = dict(faces)
    physical_info = dict(info)
    physical_reference = dict(reference)
    parent_roles = {n: role_for(n) for n in physical_draws}
    parent_anatomy = set(anatomy_names)
    from virtual_subparts import plan as subpart_plan
    try:
        sub_bi, sub_bw = context.bones(M, N, load_bones)
        vg = os.path.join(M, 'BlendRemapVertexVG.buf')
        sub_unified = os.path.isfile(vg) and os.path.getsize(vg) == sub_bi.size * 2
    except (OSError, ValueError, IndexError):
        sub_bi = sub_bw = None
        sub_unified = False
    subparts = subpart_plan(P0, physical_faces, COMP, parent_roles, anatomy_names,
                            reference['active'], cfg, sub_bi, sub_bw, sub_unified, measure)
    if manual_roles:
        # Whole-draw assignments must not silently become different island
        # policies. Keep the existing analyzed Wardrobe for mixed islands.
        for leaf,parent in subparts['parent'].items():
            if (subparts['roles'][leaf]!=parent_roles[parent] or
                    (leaf in subparts['anatomy'])!=(parent in parent_anatomy)):
                raise ValueError('Explicit whole-draw assignment needs island reconciliation: '+parent)
    child_parent = subparts['parent']
    split_parents = set(subparts['policies'])
    cfg['virtual_subparts'] = subparts['policies']
    # Persist parent names only in the existing configuration lists. Children
    # have their own independent policy map and never enter the real INI parser.
    anatomy_names = subparts['anatomy']
    cfg['anatomy'] = list(dict.fromkeys(child_parent[n] for n in anatomy_names))
    morphology_refs = subparts['reference']
    virtual_arms = subparts['arms']
    if split_parents:
        physical_comp = dict(COMP)
        DRAWS = {n: physical_draws[parent] for n,parent in child_parent.items()}
        COMP = {n: physical_comp[parent] for n,parent in child_parent.items()}
        # Borrow the original positions; never alter original index ranges.
        context = AnalysisContext(P0, subparts['faces'], options=options)
        verts, tris = context.vertex_ids, context.triangles
        info = {n: context.part(n).z_info for n in DRAWS}
        reference = dict(physical_reference)
        for key in ('active','uncertain'):
            parents = set(physical_reference.get(key,[]))
            reference[key] = [n for n,parent in child_parent.items() if parent in parents]
        # The leaf policy is authoritative, even if the parent was Skin.
        original_role_for = role_for
        def role_for(n):
            return subparts['roles'][n] if child_parent[n] in split_parents else original_role_for(n)
        explicit_roles = {n for n,parent in child_parent.items() if parent in explicit_roles or parent in split_parents}
        explicit_skin = {n for n in explicit_roles if role_for(n)=='skin'}
    state = 'pending' 
    partial_regions = {}
    skeleton_warnings = []
    H = None
    rw = None
    print('\n===== WEIGHTED AUTO VS EFFECTIVE ROLES =====')
    for n in DRAWS:
        if manual_roles:
            print('%s | auto=not_requested | effective=%s | manual=%s | anatomy=%s' %
                  (n,role_for(n),n in explicit_roles,n in anatomy_names))
        else:
            f = automatic_evidence[child_parent[n]]
            print('%s | auto=%s score=%s | effective=%s | manual=%s | anatomy=%s' %
                  (n,f['role'],f['score'],role_for(n),n in explicit_roles,n in anatomy_names))
    print('===== END WEIGHTED AUTO VS EFFECTIVE ROLES =====\n')
    def result(warnings, landmarks=None, roles=None, regions=None, ready=False, natural=None):
        assert_unchanged()
        warnings = list(dict.fromkeys(skeleton_warnings + warnings))
        for w in warnings: print('WARNING: '+w)
        effective = roles or {n:role_for(n) for n in DRAWS}
        reg = regions if regions is not None else partial_regions
        virtual = subparts['children']
        parent_rows = []
        for parent in physical_draws:
            children = virtual.get(parent, [])
            split = parent in split_parents
            for child in children:
                k = child['id'] if split else parent
                child.update(role=effective[k], anatomy=k in anatomy_names, region=reg.get(k,''))
            parent_role = parent_roles[parent] if split else effective[parent]
            if split and len({c['role'] for c in children}) == 1:
                parent_role = children[0]['role']
            parent_rows.append((parent,parent_role,*physical_info[parent],reg.get(parent,'')))
        # Export only plain JSON-compatible metadata; no triangle arrays in cache.
        return dict(parts=parent_rows, subparts=virtual, split_parents=sorted(split_parents),
                    landmarks=landmarks or {}, natural=natural or {}, warnings=warnings, cfg=cfg, height=H,
                    stickman=rw is not None, skeleton_status=state, ready=ready, ini=ini, draw_meta=draw_meta,
                    wwmi_structure=wwmi_structure_summary, role_evidence=automatic_evidence, full_body=physical_reference, arf_recovered=recovered)
    if unknown or not anatomy_names:
        msg = 'Unknown anatomical parts: '+', '.join(unknown) if unknown else 'No anatomical parts were identified. Select them and save the anatomy.'
        if mode == 'diagnose': return result([msg])
        raise ValueError(msg)
    if not explicit_skin and not cfg.get('skin'):
        print('Automatic anatomy/roles are suggestions; check all body parts.')

    anatomy_v = context.union(anatomy_names)

    anatomy_mask = np.zeros(N, dtype=bool)
    anatomy_mask[anatomy_v] = True

    H = float(P0[anatomy_v, 2].max())

    print("\n--- ANATOMICAL GEOMETRY ---")
    print("Parts:", anatomy_names)
    print("Anatomical vertices:", len(anatomy_v))
    print("Anatomical height:", round(H, 3), "cm")

    # ---- bones: unified skeleton or per-component ids ------------------------
    try:
        bi, bw = context.bones(M, N, load_bones)
    except (OSError, ValueError, IndexError) as exc:
        if mode == 'diagnose':
            return result(['Could not read bones for deformation: '+str(exc)])
        raise
    ini_txt = open(ini, encoding="utf-8", errors="replace").read()
    unified = os.path.exists(os.path.join(M, "BlendRemapVertexVG.buf")) or "vg_offset" in ini_txt
    if not unified:
        # old WWMI format: every component numbers its own bones from 0
        vcomp = np.full(N, -1, np.int64)
        for n in DRAWS:
            vcomp[verts(n)] = COMP[n]
        bi = (vcomp[:, None] + 1) * 1024 + bi
        print("bones: per-component numbering (old format) -> stickman disabled")

    # ---- stickman (skeleton regions) ----------------------------------------
    rw = None
    state = "old_format" if not unified else "failed"
    if unified:
        try:
            region, sinfo = skeleton.label_bones(
                P0,
                bi,
                bw,
                H,
                vertex_mask=anatomy_mask,
                triangles=np.concatenate([tris(n) for n in anatomy_names]) if split_parents else T
            )
            rw = skeleton.region_weights(bi, bw, region)
            for n in DRAWS:
                v = verts(n)
                f = {'head':rw['head'][v].mean(), 'torso':rw['torso'][v].mean(),
                     'arms':(rw['arm_l'][v]+rw['arm_r'][v]).mean(), 'legs':(rw['leg_l'][v]+rw['leg_r'][v]).mean()}
                k = max(f,key=f.get)
                partial_regions[n] = '%s %d%%'%(k,round(100*f[k])) if f[k] > 0 else 'Unidentified'
            s = sinfo["seeds"]
            C = sinfo["centroid"]
            good = all(s[k] is not None for k in ("foot_r", "foot_l", "head", "hand_r", "hand_l"))
            if good:
                good = (C[s["foot_r"], 2] < 0.2 * H and C[s["foot_l"], 2] < 0.2 * H
                        and C[s["head"], 2] > 0.75 * H
                        and min(abs(C[s["hand_r"], 0]), abs(C[s["hand_l"], 0])) > 0.08 * H
                        and rw["leg_l"].sum() > 100 and rw["leg_r"].sum() > 100
                        and rw["arm_l"].sum() > 100 and rw["arm_r"].sum() > 100)
            if not good:
                print("stickman: incomplete skeleton -> falling back to geometric rules")
                missing = [label for key,label in [('foot_r','right foot'),('foot_l','left foot'),('head','head'),('hand_r','right hand'),('hand_l','left hand')] if s[key] is None]
                skeleton_warnings.append(('Not identified: '+', '.join(missing)+'. ' if missing else 'The detected body branches did not pass validation. ')+'Include the missing body parts in Anatomy, even if they are clothing or frozen.')
                partial_regions = {n: ('~ '+v if v != 'Unidentified' else v) for n,v in partial_regions.items()}
                rw = None
                state = "incomplete"
            else:
                state = "complete"
                cnt = {
                    r: sum(1 for v in region.values() if v == r)
                    for r in rw
                }

                print(
                    "stickman: "
                    + "  ".join("%s %d bones" % kv for kv in cnt.items())
                )

                if options.analysis_profile == "research":
                    skeleton.print_anatomy_report(sinfo, region)
        except Exception as e:  # never block the sculpt because of the labeller
            print("stickman failed (%s) -> falling back to geometric rules" % e)
            skeleton_warnings.append("Error reconstructing the skeleton: "+str(e))
            rw = None
    # ---- diagnostic: 3D leg root distribution -----------------------------
    if rw is not None and options.analysis_profile == "research":
        print("\n===== LEG ROOT 3D DIAGNOSTIC =====")

        for leg, sgn in (("leg_r", 1), ("leg_l", -1)):
            lw = rw[leg]
            tw = rw["torso"]

            shared = (lw > 0.05) & (tw > 0.05)
            dominant = lw > tw

            print(f"\n{leg}:")

            for z0 in range(35, 66, 5):
                z1 = z0 + 5

                mask = (
                    shared
                    & (P0[:, 2] >= z0)
                    & (P0[:, 2] < z1)
                )

                ids = np.where(mask)[0]

                if len(ids) == 0:
                    continue

                # Positive X means outward, negative means toward the center
                outward = sgn * P0[ids, 0]

                print(
                    f"  Z {z0:02d}-{z1:02d}: "
                    f"n={len(ids):4d} "
                    f"Xout=[{np.percentile(outward, 10):6.2f}, "
                    f"{np.percentile(outward, 50):6.2f}, "
                    f"{np.percentile(outward, 90):6.2f}] "
                    f"Y=[{np.percentile(P0[ids, 1], 10):6.2f}, "
                    f"{np.percentile(P0[ids, 1], 50):6.2f}, "
                    f"{np.percentile(P0[ids, 1], 90):6.2f}]"
                )

            # Show where leg influence becomes dominant
            ids = np.where(dominant & (P0[:, 2] >= 35) & (P0[:, 2] < 65))[0]

            if len(ids):
                print(
                    "  Leg-dominant vertices:"
                    f" Z={np.percentile(P0[ids, 2], [10, 50, 90]).round(2)}"
                    f" Xout={np.percentile(sgn * P0[ids, 0], [10, 50, 90]).round(2)}"
                )

        print("===== END 3D DIAGNOSTIC =====\n")
    headw = rw["head"] if rw is not None else np.zeros(N)

    # ---- classification ----------------------------------------------------
    info = {n: context.part(n).z_info for n in DRAWS}
    head_of = {n: float(headw[verts(n)].mean()) for n in DRAWS}
    SKIN = [n for n in DRAWS if role_for(n) == 'skin']
    if not SKIN or not morphology_refs:
        msg = 'No skin parts found. Manually mark the body parts.'
        if mode == 'diagnose': return result([msg])
        raise ValueError(msg)
    skin_v = context.union(morphology_refs)
    if options.analysis_profile == "research":
        print("\n--- COMPONENT DIAGNOSTIC ---")

        for name in DRAWS:
            v = verts(name)

            band = v[
                (P0[v, 2] > 0.3 * H) &
                (P0[v, 2] < 0.7 * H)
            ]

            if len(band):
                x = np.abs(P0[band, 0])

                print(
                    f"{name}: "
                    f"verts={len(v)}, "
                    f"band={len(band)}, "
                    f"min_abs_X={x.min():.3f}, "
                    f"X<0.8={np.sum(x < 0.8)}, "
                    f"X<3={np.sum(x < 3)}"
                )
            else:
                print(f"{name}: verts={len(v)}, no vertices in band")

    thigh_widths = [(band_stats(P0, skin_v, z - 1, z + 1) or (np.nan,))[0]
                    for z in np.arange(0.35 * H, 0.47 * H, 1.0)]
    if not np.isfinite(thigh_widths).any():
        msg = "No Skin surface in the thigh band (Z %.1f–%.1f cm). Mark the body parts covering that region as Skin and analyze again. Current Skin: %s." % (.35*H,.47*H,", ".join(SKIN))
        if mode == "diagnose": return result([msg])
        raise ValueError(msg)
    thigh_half = np.nanmax(thigh_widths)
    if rw is not None:
        armw = np.clip(rw["arm_l"] + rw["arm_r"], 0.0, 1.0)
        arm_note = "stickman arms"
    else:
        # arm bones: most of their skin weight lies outside the thigh/hip outline
        nb = int(bi.max()) + 1
        wsum, wout, cz = np.zeros(nb), np.zeros(nb), np.zeros(nb)
        outside = (np.abs(P0[skin_v, 0]) > 1.05 * thigh_half).astype(np.float64)
        for k in range(bi.shape[1]):
            bs, ws = bi[skin_v, k], bw[skin_v, k]
            np.add.at(wsum, bs, ws)
            np.add.at(wout, bs, ws * outside)
            np.add.at(cz, bs, ws * P0[skin_v, 2])
        ok = wsum > 1.0
        wout[ok] /= wsum[ok]
        cz[ok] /= wsum[ok]
        arm_bone = ok & (wout > 0.5) & (cz > 0.45 * H) & (cz < 0.88 * H)
        armw = np.zeros(N)
        for k in range(bi.shape[1]):
            armw += np.where(arm_bone[bi[:, k]], bw[:, k], 0.0)
        arm_note = "%d arm bones (skin weight mostly at |x| > %.1f cm)" % (arm_bone.sum(), 1.05 * thigh_half)

    # A verified arm island is a protected limb, not a torso section,
    # independently of the bone-region fallback.
    if virtual_arms:
        armw[context.union(virtual_arms)] = 1.0
    skin_core = skin_v[armw[skin_v] < 0.01]
    if options.analysis_profile == "research":
        print("\n--- FILTER DIAGNOSTIC ---")
        print("SKIN parts:", SKIN)
        print("Vertices skin_v:", len(skin_v))
        print("Vertices skin_core:", len(skin_core))

        for name, vertices in [
            ("BEFORE filtering", skin_v),
            ("AFTER filtering", skin_core)
        ]:
            band = vertices[
                (P0[vertices, 2] > 0.3 * H) &
                (P0[vertices, 2] < 0.7 * H)
            ]

            if len(band):
                x = np.abs(P0[band, 0])
                print(f"\n{name}:")
                print("Vertices in band:", len(band))
                print("Minimum |X|:", x.min())
                print("Vertices with |X| < 0.8:", np.sum(x < 0.8))
                print("Vertices with |X| < 3:", np.sum(x < 3))
                print("Vertices with |X| < 5:", np.sum(x < 5))
                print("Vertices with |X| < 11:", np.sum(x < 11))
    skin_tri = np.concatenate([tris(n) for n in morphology_refs])
    skin_tri = skin_tri[(armw[skin_tri] < 0.01).all(1)]
    if len(skin_core) < 500:
        if mode == "diagnose": return result(["Insufficient skin after filtering out the arms."])
        raise ValueError("Insufficient skin after filtering out the arms.")
    try:
        L = measure(P0, skin_core, H, skin_tri)
    except (ValueError, IndexError) as e:
        if mode == 'diagnose': return result(['Could not measure the landmarks: '+str(e)])
        raise
    natural = dict(L)
    # DEBUG_ONLY: enable via future debug mode; no effect on effective landmarks.
    DEBUG_LEGACY_REPORTS = context.options.debug
    if mode == "diagnose" and DEBUG_LEGACY_REPORTS:
        try:
            import torso_profile
            torso_profile.report(P0, skin_tri, natural, [
                (n, t[(armw[t] < 0.01).all(1)]) for n in SKIN
                for t in [tris(n)] if len(t) and (armw[t] < 0.01).all(1).any()
            ])
            refs = None
            if rw is not None:
                refs = {k: round(float(sinfo['centroid'][v, 2]), 3)
                        for k, v in sinfo['seeds'].items() if v is not None}
            torso_profile.report_continuity(
                P0, np.concatenate([tris(n) for n in SKIN]), skin_tri,
                natural, np.concatenate([tris(n) for n in anatomy_names]), refs)
            torso_profile.report_regions(
                P0, np.concatenate([tris(n) for n in SKIN]), skin_tri, natural, refs)
        except Exception as e:
            print("Torso profile unavailable (diagnostic only):", e)
    if mode == "diagnose" and DEBUG_LEGACY_REPORTS:
        try:
            import joint_profile
            joint_profile.report(P0, np.concatenate([tris(n) for n in SKIN]),
                                 natural, sinfo if rw is not None else None)
        except Exception as e:
            print("Joint profile unavailable (diagnostic only):", e)
    if mode == "diagnose" and DEBUG_LEGACY_REPORTS:
        try:
            import surface_evidence
            surface_evidence.report(P0, [(n, physical_faces[n], parent_roles[n]) for n in physical_draws], natural, bi, bw, unified, mod, ini, draw_meta)
        except Exception as e:
            print("Independent surfaces unavailable (diagnostic only):", e)
    L.update(cfg.get("landmarks", {}))
    warn = []
    if not (2.0 <= L["apex"] - L["crotch"] <= 14.0):
        print("INFO: vertical difference between crotch and gluteal apex: %.2f cm (non-blocking)." % (L["apex"] - L["crotch"]))
    if not (L["ankle"] < L["knee"] < L["crotch"] < L["waist"]):
        warn.append("landmark order ankle < knee < crotch < waist is broken")

    skin_top = float(P0[skin_core,2].max())
    if not all(np.isfinite(v) for v in L.values()) or L['waist'] >= min(skin_top,H) or not (L['knee'] < L['apex'] < L['waist'] and L['knee'] < L['hip_z'] < L['waist']) or L['hip_z'] > L['apex'] + .55*(L['crotch']-L['knee']):
        warn.append('Incompatible measurements: waist %.2f, hip Z %.2f, crotch %.2f, gluteal apex %.2f, skin limit %.2f cm. Check the Skin selection or correct the displayed measurements.' % (L['waist'],L['hip_z'],L['crotch'],L['apex'],skin_top))
    if state in ('incomplete','failed'):
        warn.append('Unified skeleton incomplete or not reconstructed; include the head, arms and legs in anatomy.')
    freeze = {n for n in DRAWS if (n in explicit_roles and role_for(n)=='frozen') or (COMP[n] in (0,1,2) and n not in explicit_roles)}
    auto_frozen = []
    for n in DRAWS:
        if n in SKIN or n in explicit_roles:
            continue
        zmin, zmax, _ = info[n]

        # Restrict automatic freezing to head-related elements.
        # Upper-body clothing and arm accessories remain classified as garments.
        # Arm deformation protection is handled separately by the anatomical masks.
        # Manual Frozen assignments remain unchanged.
        # When Stickman is unavailable, use naming and relative height as fallback.
        if rw is not None:
            hit = head_of[n] > 0.6 or FREEZE_RE.search(n)
        else:
            hit = bool(FREEZE_RE.search(n) or zmin > 0.90 * H)
        if hit:
            freeze.add(n)
            auto_frozen.append(n)
    GARMENTS = [n for n in DRAWS if n not in SKIN and n not in freeze]

    print("\nparts:")
    for n in DRAWS:
        role = "SKIN" if n in SKIN else ("frozen" if n in freeze else "garment")
        print("  %-8s z %6.1f..%6.1f  verts %6d   %s" % (role, info[n][0], info[n][1], info[n][2], n))
    print("\narms: %s   arm-weighted verts %d" % (arm_note, (armw > 0.01).sum()))
    print("landmarks: " + "  ".join("%s %.1f" % (k, v) for k, v in L.items()))
    for w in warn:
        print("WARNING: %s -> check the model and set \"landmarks\" in thicc.json" % w)
    print("amounts (%s): %s   inner_fill %s" % (cfg["preset"], amounts, cfg["inner_fill"]))

    # 053: reuse experiment 84 on the effective Anatomy, without changing roles/weights.
    try:
        axis_report = analyze_central_axis(P0, context, anatomy_names, child_parent, draw_meta, M, ini, L, load_bones)
    except Exception as exc:
        print('[053] Bone graph unavailable:', exc, flush=True)
        axis_report = {'error': str(exc), 'central_axis_available': False}
    central_axis = attach_central_axis(context, axis_report)
    if persistent_key is not None and (not is_private(mod) or experimental_context) and not (warn or skeleton_warnings):
        import detection_cache as _dc
        if _dc.CACHEABLE and (not _dc.FORCE or experimental_context) and arf_ok:
            save_morphology_context(mod, persistent_key, locals())
    if mode == 'diagnose':
        roles = {n: 'skin' if n in SKIN else 'frozen' if n in freeze else 'garment' for n in DRAWS}
        regions = dict(partial_regions)
        if rw is not None:
            for n in DRAWS:
                v = verts(n)
                f = {'head':rw['head'][v].mean(), 'torso':rw['torso'][v].mean(),
                     'arms':(rw['arm_l'][v]+rw['arm_r'][v]).mean(), 'legs':(rw['leg_l'][v]+rw['leg_r'][v]).mean()}
                k = max(f,key=f.get); regions[n] = '%s %d%%'%(k,round(100*f[k])) if round(100*f[k]) > 0 else 'Unidentified'
        diagnostic = result(warn, L, roles, regions, ready=not (warn or skeleton_warnings), natural=natural)
        diagnostic['central_axis'] = central_axis.tolist()
        diagnostic['central_axis_available'] = context.central_axis_available
        diagnostic['central_axis_stickman_complete'] = bool(axis_report.get('stickman_complete'))
        # 062: do not publish numerical anatomy until the analysis wrapper
        # validates inputs and, for automatic proposals, the user accepts.
        if diagnostic['ready'] and not is_private(production_owner(mod)) and prepared_geometry is None and arf_ok:
            import detection_cache as _dc
            if _dc.CACHEABLE:
                from morphology_context import stage_analysis
                diagnostic['_context_stage'] = stage_analysis(mod, locals())
        return diagnostic
    if warn:
        raise ValueError('Apply blocked: '+ '; '.join(warn))
    return dict(
        DRAWS=DRAWS,
        COMP=COMP,
        context=context,
        verts=verts,
        tris=tris,
        physical_faces=physical_faces,
        child_parent=child_parent,
        SKIN=SKIN,
        GARMENTS=GARMENTS,
        freeze=freeze,
        auto_frozen=auto_frozen,
        morphology_refs=morphology_refs,
        reference=reference,
        H=H,
        L=L,
        natural=natural,
        arm_note=arm_note,
        armw=armw,
        rw=rw,
        skin_v=skin_v,
        skin_core=skin_core,
        skin_tri=skin_tri,
        central_axis=central_axis,
        info=info,
        anatomy_names=anatomy_names,
        physical_draws=physical_draws,
        physical_info=physical_info,
        parent_roles=parent_roles,
        split_parents=split_parents,
        subparts=subparts,
        virtual_arms=virtual_arms,
        anatomy_v=anatomy_v,
        anatomy_mask=anatomy_mask,
        bi=bi,
        bw=bw,
        state=state,
        skeleton_warnings=skeleton_warnings,
        warn=warn,
        partial_regions=partial_regions,
        explicit_roles=explicit_roles,
        explicit_skin=explicit_skin,
        automatic_evidence=automatic_evidence,
    )


def run_detection(mod, mode='diagnose', bounce=None, automatic_proposal=False, *, prepared_geometry=None, manual_roles=False):
    """Analyze-only entry compatible with the existing cache/adapter callback."""
    if mode != 'diagnose':
        raise ValueError('Detection only supports diagnose')
    if manual_roles and automatic_proposal:
        raise ValueError('Explicit Wardrobe cannot be an automatic proposal')
    from wwmi_multibuffer import find_multibuffer_ini
    if find_multibuffer_ini(mod) is not None:
        if manual_roles:raise ValueError('Explicit roles require the verified canonical input')
        from detection_cache import diagnose
        return diagnose(mod, run_detection, find_ini, automatic_proposal=automatic_proposal)
    session(publish=not is_private(mod))
    from wwmi_body_resources import scope_for_model
    if scope_for_model(mod) is None:
        backup_originals(mod, required=False)
    inputs = load_input(mod, mode, bounce=bounce, automatic_proposal=automatic_proposal,
                        prepared_geometry=prepared_geometry)
    return build_anatomy(inputs,manual_roles=True) if manual_roles else build_anatomy(inputs)

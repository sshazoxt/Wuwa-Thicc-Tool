"""Neutral original geometry/configuration input for both pipelines.
No detection or deformation execution. Canonical resource preparation is the caller's responsibility.
"""
import json
import os
import shutil
import sys
import numpy as np
from context_config import DEFAULT_CFG, PRESETS, BOUNCE_LEVELS, normalize_legacy_part_names
from wwmi_ini import find_ini, parse_draws
from cache_storage import read_section, is_private


def load_input(mod, mode, *, bounce=None, automatic_proposal=False,
               config_override=None, prepared_geometry=None, persistent_context_source=None):
    M = os.path.join(mod, "Meshes")
    POS, VEC = os.path.join(M, "Position.buf"), os.path.join(M, "Vector.buf")
    from wwmi_body_resources import scope_for_model
    prepared_body = scope_for_model(mod) is not None
    saved_cfg = read_section(mod, "thicc.json")
    cfg = json.loads(json.dumps(DEFAULT_CFG))
    if saved_cfg is not None and not (prepared_body and config_override is not None):
        cfg.update(saved_cfg)
    if config_override is not None:
        import copy
        cfg.update(copy.deepcopy(config_override))
    if automatic_proposal:
        for k in ("skin", "freeze", "move", "anatomy"): cfg[k] = []
        cfg.pop("virtual_subparts", None)
    if bounce is not None:
        cfg["bounce"] = bounce
    level = cfg.get("bounce", "normal")
    if level not in BOUNCE_LEVELS:
        raise ValueError("Invalid bounce level: %s" % level)
    if mode != "diagnose" and level != "normal":
        raise ValueError("Bounce %s is not available yet: WWMI dynamic physics still needs validation. Select Normal. No buffers were modified." % level)
    for f in (POS, VEC):
        if mode != "diagnose" and not os.path.exists(f + ".orig"):
            shutil.copy2(f, f + ".orig")
            print("backup %s -> .orig" % os.path.basename(f))

    amounts = dict(PRESETS[cfg["preset"]])
    amounts.update(cfg.get("amounts", {}))

    ini = find_ini(mod)
    COMP = {}
    draw_meta = {}
    DRAWS = parse_draws(ini, COMP, draw_meta)
    normalize_legacy_part_names(cfg, DRAWS)
    from morphology_context import key as morphology_context_key, production_owner
    import copy
    context_input_cfg = copy.deepcopy(cfg)
    context_owner = persistent_context_source if persistent_context_source is not None else production_owner(mod)
    from experiment_cache import active as experiment_cache_active
    experimental_context = experiment_cache_active(mod)
    if experimental_context and persistent_context_source is not None and not experiment_cache_active(context_owner):
        raise ValueError("Experimental context cannot read from a production owner")
    use_persistent_context = (prepared_geometry is None and not automatic_proposal and
                              (not is_private(context_owner) or persistent_context_source is not None or experimental_context))
    # The source key is calculated from the actual input geometry (including a
    # Live snapshot), never from a possibly unrelated production folder.
    # Phase 1.9B: internal, read-only structural evidence. The user does not
    # launch a second script. Never change Wardrobe roles or morph masks here.
    wwmi_structure_summary = None
    # DEBUG_ONLY: reserved for future Debug Mode; structural report is not consumed.
    from analysis_context import AnalysisOptions
    options = AnalysisOptions()
    persistent_key = morphology_context_key(mod, ini, context_input_cfg, options) if use_persistent_context else None
    if mode == "diagnose" and options.debug:
        try:
            from wwmi_structure import analyze as analyze_wwmi_structure
            structural = analyze_wwmi_structure(ini)
            structural_draws = structural.get("draws", [])
            wwmi_structure_summary = {
                "schema": structural.get("schema"),
                "sections": structural.get("sections", 0),
                "resources": len(structural.get("resources", {})),
                "draws": len(structural_draws),
                "wardrobe_draws": len(DRAWS),
                "potential_shared_geometry": len(structural.get("potential_shared_geometry", [])),
                "warnings": structural.get("warnings", []),
                "limitations": structural.get("limitations", []),
            }
            print("\n--- WWMI STRUCTURE (diagnostic, no automatic classification) ---")
            print("sections=%d resources=%d structural_draws=%d wardrobe_draws=%d potential_shared=%d" % (
                wwmi_structure_summary["sections"], wwmi_structure_summary["resources"],
                wwmi_structure_summary["draws"], wwmi_structure_summary["wardrobe_draws"],
                wwmi_structure_summary["potential_shared_geometry"]))
            for warning in wwmi_structure_summary["warnings"]:
                print("WWMI structural note:", warning)
            if wwmi_structure_summary["draws"] != len(DRAWS):
                print("WWMI structural note: draw counts may differ because of inactive draws or CommandLists")
        except Exception as exc:
            # Structural diagnostics must never block a working mod analysis.
            wwmi_structure_summary = {"error": "%s: %s" % (type(exc).__name__, exc)}
            print("WWMI structure unavailable (diagnostic only):", exc)
    if prepared_geometry is not None:
        from pathlib import Path
        if prepared_geometry.root != Path(mod).resolve() or prepared_geometry.ini.resolve() != Path(ini).resolve() or set(prepared_geometry.faces) != set(DRAWS):
            raise ValueError("Prepared geometry belongs to a different model or INI")
    P0 = prepared_geometry.positions if prepared_geometry is not None else np.fromfile(POS + ".orig" if os.path.exists(POS + ".orig") else POS, np.float32).reshape(-1, 3).astype(np.float64)
    N = len(P0)
    idx = prepared_geometry.indices if prepared_geometry is not None else np.fromfile(os.path.join(M, "Index.buf"), np.uint32)
    T = idx[:len(idx) // 3 * 3].reshape(-1, 3)
    # Validate the actual index ranges and base-vertex offsets before any
    # component is measured or any mesh buffer is modified. This uses the
    # DrawIndexed metadata already collected by Wardrobe (including hidden
    # pieces), not a second list from an independent parser.
    for part_name, (first_index, index_count) in DRAWS.items():
        meta = draw_meta[part_name]
        fields = [x.strip() for x in meta["draw"].split(",")]
        base_vertex = int(fields[2]) if len(fields) > 2 else 0
        if first_index < 0 or index_count < 0 or first_index + index_count > len(idx):
            raise ValueError(
                "WWMI: %s has a DrawIndexed range outside Index.buf "
                "(start=%d, count=%d, indices=%d). "
                "No buffers were modified."
                % (part_name, first_index, index_count, len(idx)))
        if index_count % 3:
            raise ValueError(
                "WWMI: %s contains %d indices, not divisible by 3. "
                "No buffers were modified."
                % (part_name, index_count))
        if index_count:
            raw_indices = idx[first_index:first_index + index_count].astype(np.int64)
            actual_min = int(raw_indices.min()) + base_vertex
            actual_max = int(raw_indices.max()) + base_vertex
            if actual_min < 0 or actual_max >= N:
                raise ValueError(
                    "WWMI: %s references nonexistent vertices "
                    "(range=%d..%d, vertices=%d, base=%d). "
                    "No buffers were modified."
                    % (part_name, actual_min, actual_max, N, base_vertex))
    print("WWMI: DrawIndexed ranges and vertex references validated (%d parts)." % len(DRAWS))
    print("ini %s   verts %d   tris %d   parts %d"
          % (os.path.basename(ini), N, len(T), len(DRAWS)))
    if not DRAWS:
        sys.exit("no drawindexed found in the TextureOverrideComponent sections of " + ini)

    # Per-run immutable draw geometry: shared by analysis and deformation.
    from analysis_context import AnalysisContext
    def draw_triangles(n):
        s, c = DRAWS[n]
        fields = draw_meta[n]["draw"].split(",")
        base = int(fields[2]) if len(fields) > 2 else 0
        return (idx[s:s+c].astype(np.int64) + base).reshape(-1, 3)
    
    context = prepared_geometry.context if prepared_geometry is not None else AnalysisContext(P0, draw_triangles, DRAWS, options=options)
    verts, tris = context.vertex_ids, context.triangles
    faces = {n: tris(n) for n in DRAWS}
    # 002: independent read-only evidence, before effective roles or anatomy.
    info = {n: context.part(n).z_info for n in DRAWS}
    return dict(
        mod=mod,
        mode=mode,
        saved_cfg=saved_cfg,
        cfg=cfg,
        amounts=amounts,
        ini=ini,
        COMP=COMP,
        draw_meta=draw_meta,
        DRAWS=DRAWS,
        context_input_cfg=context_input_cfg,
        context_owner=context_owner,
        experimental_context=experimental_context,
        persistent_key=persistent_key,
        wwmi_structure_summary=wwmi_structure_summary,
        options=options,
        prepared_geometry=prepared_geometry,
        P0=P0,
        N=N,
        idx=idx,
        T=T,
        context=context,
        verts=verts,
        tris=tris,
        faces=faces,
        info=info,
        M=M,
        POS=POS,
        VEC=VEC,
        prepared_body=prepared_body,
    )

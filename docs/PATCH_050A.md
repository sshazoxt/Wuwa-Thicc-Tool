# 050A — Texture Resolver & UV Layout

Baseline: 049J, commit 2ac15c581aed22e541bc8b67edc57aed184367bf. Close the GUI and extract into repository root, replacing viewer3d.py. No additional dependencies, buffer writes, INI changes, or cache migration. The new functions stay in the existing UI_ONLY viewer module, so the source version manager should change application provenance only; engine and detection keys do not depend on viewer3d.py.

## Scope
- `resolve_textures` reports local Albedo candidates for each draw (or a virtual child via its parent). Uses existing include-aware section reader, independent conditional texture binding state, local command list traversal, explicit ps-t and Dhash filter bindings, RabbitFX role assignments, and legacy hash resources with explicit component filenames. Hidden draw lines are included.
- Explicit Albedo/Diffuse/BaseColor labels are stronger than sRGB evidence. sRGB (including DX10 DDS header evidence) is a *probable* color map, not proof. Multiple possible candidates or optional branch bindings remain ambiguous. Unknown slots are not assumed to be albedo. Paths outside the mod root are not used. No texture data is fetched from the game.
- `load_texture_uv` reads the first UV pair from the declared TexCoord.buf layout, validates the file length against Position vertex count and returns finite float32 coordinates. Supported declared formats R16G16_FLOAT and R32G32_FLOAT. Does not infer layout from stride alone or clamp UVs. V orientation and rendering deferred.
- Existing geometry/populate/update_preview behavior is unchanged. This patch does NOT include the GUI button or actual textured rendering; those belong to 050B. The diagnostic does not decode DDS pixels.

## Optional read-only diagnostic
From the repository root, using the established virtual environment:

```
python thicc_tool/viewer3d.py --textures "D:\\Mods\\Example\\mod.ini"
```

The JSON report identifies each element's candidate path, binding, role and status, plus UV count/range. `resolved` is explicit role evidence; `probable` is unverified sRGB evidence; `ambiguous`, `unknown_role`, `missing_file`, `no_local` and `unknown_part` do not select a path. `no_local` means no recognized local Albedo candidate, not proof the game has no texture. The final console line identifies patch 050A.

## Validation / limits
Eight synthetic unit tests passed using a local copy of the repository's read_sections implementation; Python compilation passed. Tests cover Dhash, branch isolation/merging, local CommandList propagation, hidden draws, restore clearing local slot overrides, legacy component matching, unknown and missing resources, RabbitFX roles, UV stride/count and external path rejection. DDS files in tests are placeholders, not decoded imagery. No real mod assets or native Windows/PyVista GUI were available. Runtime shader state, arbitrary INI expressions, dynamic aliases, global hash-to-component association without filename hints, multi-material shader passes, UV layout variants and correct sRGB/Albedo classification require real-mod validation. Snapshot/restore is only modeled as clearing local slot overrides on restore, not complete runtime snapshot emulation. Unknown runtime commands are not simulated. This is a conservative first-stage resolver, not a 3DMigoto interpreter.

References: WWMI Tools merged.ini.j2 (Dhash filters, resource bindings), XXMI-Libs-Package v1.3.3, and Divine Skins stable-texture guide.

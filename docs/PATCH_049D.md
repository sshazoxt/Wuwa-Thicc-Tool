# 049D — Persistent Morphology Context

Requires 049A, 049B and 049C. Close Thicc Tool and extract the patch over the repository root. Keep the existing cache folder. No additional installation or migration script is required.

## Scope

049C persisted Workspace metadata and diagnostics, but each production morphology run still called Weighted Detection, ARF, Virtual Subparts, Stickman and Measurements. 049D separates the resulting numerical anatomy from amount-dependent field evaluation.

The original cold analysis/deformation formulas are retained. A valid context skips the anatomical preparation block during Preview or Apply and reconstructs the same effective draw membership, Skin/Garments/Frozen roles, arm weights, regional influences, anatomical landmarks, reference triangles, and active draw list. The original positions and physical draw geometry are still read/validated from the mod. The leg frame (axis and both skinning/virtual angular roots) is stored separately once calculated. Slider-dependent masks and field operations are still evaluated using current settings. ADS/Legacy calibration functions are not serialized; they continue to run. This avoids restoring arbitrary Python interpolation objects and does not claim that every invariant calibration has already been optimized.

## Storage

`cache/mods/<uid>/cache.json` gains `morphology_context` and `morphology_frame` manifests, with schema, dependency key, original source application hash, checksum, byte count, timestamp and metadata. Numerical arrays are in `context/anatomy.npz` and `context/frame.npz`. The frame manifest is bound to the anatomy sidecar checksum. No pickle is used for the new persistent context. Existing Live Belly baseline remains a separate temporary mechanism. No historical deformed buffers are created in this phase.

## Dependencies and invalidation

The numerical context key combines 049B detection/classification/analysis signatures, original Position (or first baseline), Index, Blend, BlendRemapVertexVG, INI bytes and name, detection mode/debug flag, and the effective normalized input settings for Skin, Frozen, Move, Anatomy, Virtual Subparts and landmarks. Morphology amounts, engine selection, direction, rounding and other post-field switches do not change the anatomy key. The current 049B analysis signature is conservative for shared thicc_edit.py changes. Changes to the anatomical pipeline must update the key's setting inventory as necessary.

Analyze stores a numerical context after successful cold analysis, unless detection reported errors, ARF failed or anatomy has blocking warnings. Diagnose FULL HIT remains supported. Accepted Force Analyze atomically removes the previous context manifests when committing the new settings/analysis; the next production morphology run rebuilds the context. Rejecting/cancelling the proposal leaves the previous settings and context intact. When saved effective roles differ from the inputs of Analyze, the first Preview may rebuild; later identical anatomical settings reuse it. Missing, incompatible or corrupted NPZ is treated as a miss. Original backups, settings and morphology history are never removed by context invalidation. No automatic original recovery is implemented.

The Viewer reuses compatible stored virtual leaf triangles when available and falls back to the existing exact welded partition for other leaves. Current still means the current Position.buf in the mod; this phase does not implement generated-buffer provenance or historical selection. Live Preview can read a matching context from the production cache using its private snapshot's actual geometry and config key. Private experiments never publish into production context; their experimental overrides remain on the full calculation path. If no matching context exists, Live uses the normal calculation in its private copy. The temporary baseline continues to use the 049B invalidation checks.

## Expected console

- `[Context 049D] Saved anatomical context | ...`
- `[Context 049D] HIT: anatomy, Stickman and measurements restored | ...`
- `[Context 049D] Saved leg axes and angular roots.`
- `[Context 049D] Frame HIT: leg axes and angular roots | ...`
- `[Context 049D] MISS: missing or changed anatomy/geometry/version`
- `[Context 049D] Invalidated by accepted Force Analyze.`

## Validation performed

Python syntax compilation of all changed modules. Tests using the actual extracted Melodic-Suoming buffers (149,983 vertices, 182,656 physical triangles), production DrawIndexed parser, 048B welded partition/identities, production landmark and frame functions, and the new storage/restore functions. The test used controlled regional weights and role/reference inputs, not a newly reconstructed Stickman; its Skin Core therefore differs from the accepted production log. It verified exact equality of all cached/restored arrays, real 49-island identities, production restore branch, landmarks, axis/virtual-root data, viewer cached vs exact fallback geometry, input-key invalidation and private Live snapshot lookup. Skinning-root inputs in this test yielded empty root masks; full real reconstructed-root testing remains pending. The NPZ used approximately 15.74 MB in this test (uncompressed). Context read time was tens of milliseconds locally, not total Preview runtime. Corrupted sidecar fell back to MISS, accepted invalidation preserved original buffer hashes and protected backups. Previous 049C cache/migration/Force Analyze transaction tests were rerun using the real APIs and simulated diagnostic results.

Not tested: full production cold/warm deformation parity for ADS and Legacy, Windows Qt/VTK UI and full 14-mod regression. The repository checkout is incomplete in the isolated test environment, so missing production dependencies were not substituted to claim a complete execution. Before approving 049D, run Preview twice with identical anatomy (and then a changed slider), compare positions/visual results with 049C, verify Apply and both engines; confirm accepted Force Analyze triggers context rebuild. Measure full elapsed time separately from context load time. If any regression occurs, keep 049C as the reference.

Next: 049E — Morphology Configuration History.

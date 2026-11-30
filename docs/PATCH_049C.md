# 049C — Unified Analysis Cache

## Installation
Close Thicc Tool. Extract at the repository root, replacing the matching files. Requires 049A and 049B. Keep the `cache/` directory. Migration is automatic and per mod, on its next access. No extra dependencies or installer.

## Storage
Each production mod now uses `cache/mods/<uid>/cache.json` as the authoritative administrative index. The registry, protected original revisions, `original/`, `context/`, `buffers/` and `temp/` remain unchanged. `index_schema: 1` identifies the unified index independently from the existing registry and detection-wrapper schemas.

| Previous file | Section |
|---|---|
| thicc.json | settings |
| thicc_detection_cache.json | detection |
| thicc_analysis_cache.json | analysis |
| thicc_shape_cache.json | shape |
| .thicc_surface_cache.json | surface |

Detection and analysis preserve their integrity wrappers, existing versioned hashes, timing, complete captured console and result payload. Analysis contains the existing Workspace reconstruction data (parts, virtual subparts, roles, landmarks, natural landmarks, draw metadata, warnings, evidence and active body reference). Morphology continues to consume settings and reconstruct numerical context as before; persistent numerical context is 049D, not this patch.

Migration merges old central files and any newly found tool-owned JSON in a mod folder. The new index is written atomically under the per-mod lock and read back before migrated files are removed. Conflicting or malformed legacy files are retained verbatim under `migration_conflicts/<sha256>/`. The existing unified section is authoritative if both copies exist. A malformed legacy settings file with no valid settings section is archived and not usable as settings; review it before continuing. A malformed unified index fails rather than being silently overwritten. Author/WWMI JSONs are not migrated. No mesh buffer is written by migration.

## Integration
- Explicit `read_section`, `write_section`, `write_sections` APIs avoid creating standalone production JSON again. Writes merge against the latest index under the per-mod lock and preserve unrelated sections, history and original metadata.
- Analysis cache retains 049B source dependency validation and full-console replay. An invalid old analysis is not used; successful recomputation replaces it. The first 049C analysis will normally miss because code signatures change.
- Force Analyze still proposes changes. Acceptance commits settings and corresponding full analysis in a single atomic production index update; stale settings reject acceptance. Rejecting/cancelling a proposal does not overwrite effective settings or full analysis. Independent detector evidence may be refreshed during Force Analyze as before. An accepted but uncacheable proposal clears the previous full-analysis section.
- Live Preview fingerprints the settings section rather than the entire index file, so an unrelated evidence write does not invalidate the baseline. The 049B code/context signature is retained.
- Private disposable experiment snapshots intentionally retain their local legacy JSONs, isolated from the production cache. The snapshot copier materializes these from the unified index. This preserves compatibility with existing experiment scripts. No persistent standalone production JSON is needed.
- No changes to ADS/Legacy formulas, detector weights or anatomical selection logic.

## Validation
Tested with synthetic geometry and a simulated diagnostic result using the actual cache, version manager, snapshot and Live signature functions, against the available patched source subset. Verified five-file migration, preservation of original metadata and buffer bytes, author JSON preservation, conflict/corrupt legacy preservation, first MISS and second FULL HIT, equivalent JSON-compatible Workspace payload and complete stdout/stderr replay, rejection/acceptance of Force Analyze proposals, stale proposal rejection, integrity failure, isolated snapshot, settings-only Live signature and concurrent independent section writes. Python compilation includes the `.pyw` GUI source; archive integrity checked. Full Windows GUI, real detection/deformation and the 14-mod regression suite have not been executed here. Existing 049A/B user logs show stable Melodic-Suoming anatomy, not a new 049C test. No permanent numerical morphology context, history management, generated buffers or automatic original recovery implemented yet.

## Manual verification
1. Open a previously analyzed mod. Expect `[Cache 049C] Unified: ...` for each existing old JSON and one initial cache MISS.
2. Close/reopen or Analyze the same mod without changing settings. Expect `[Cache] FULL HIT` and identical Wardrobe, measurements, roles and console diagnostics.
3. Force Analyze and reject, then repeat and accept. Check saved settings and classification persistence.
4. Preview using ADS and Legacy; confirm the expected geometry and that the original mod contains no new administrative JSON files.
5. Confirm `cache.json` includes `settings`, `detection`, `analysis` and the protected `original_revisions` when available. Shape and Surface sections only exist if those diagnostics have produced data.

Next: 049D — Persistent Morphology Context.

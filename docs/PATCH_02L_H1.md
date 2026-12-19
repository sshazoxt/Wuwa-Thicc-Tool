# 02L-H1 — Restore Normal Analyze After Buffer First Open

Base: exact cumulative 02L-A through 02L-H, Thicc Tool 2.2.14.
Extract this incremental ZIP into the project root with the application closed.
Only one production file changes: `thicc_tool/thicc_tool_gui.pyw`.
No version bump, commit, push, cache migration, new classifier or engine change.

## Evidence and diagnosed regression

The user's Baizhi and Suoming screenshots show the physical inspection
projection (Frozen (default), virtual Full Body), not the normal analyzed
Wardrobe. The startup/open log ends after physical inventory, INI enrichment
and physical scene, without the ordinary Detection worker or cached console.
Comparison with the pre-02L source confirms that startup 074 and folder Open
previously called normal Analyze automatically; 02L-B replaced that
continuation with physical inspection and did not reconnect it.

The received 124 archive contains 12 source summaries: 29 bodies, 2 Ready,
27 blocked, 28 output groups (1 verified, 27 blocked). All 1,417 copied
source-file hashes were verified; all batch experiments completed. For Baizhi,
selection_origin=saved_exact_whole_draw_roles, explicit_roles_preserved=true,
repeat_analyze_hit=true. Direct Preview, Apply and Restore verified; one
deformation in Preview, zero in Apply/Restore, exact original restoration and
unchanged accepted context. Thus Baizhi's assignments were still available
in storage; missing presentation is not proof of deletion. The 124 copied
settings and exercised the producer/output, not normal GUI Open, which is why
it did not expose the missing callback. Fourteen bodies were blocked on
unresolved bindings, eight on no Skin, three on no Anatomy, two on incomplete
analysis. The forced experimental replay's outcome is not proof of a
classifier regression versus the former application.

## Correction

- Startup, Browse, library Open and Enter: show physical inventory/geometry,
  enrich authored INI metadata and, after the enriched scene is rendered (or
  inspection is unavailable), continue into the original ordinary Analyze
  orchestration exactly once.
- The continuation uses the existing catalog, preparation, worker, cached
  log playback and existing analyzed Wardrobe / measurements / Morphology
  presentation. It passes no new configuration, no Force and no manual
  assignment arguments. Existing normal 057 behavior determines cache hit,
  saved-role preservation or initial detection. It never saves the provisional
  Frozen rows as the user's roles.
- Preserve original initial body ordering for normal open; the inspection-only
  initial selection remains unchanged. Reopening an already inspected folder
  reuses its physical snapshot, except that an unsaved manual draft is left
  untouched instead of being overwritten.
- Physical or INI inspection failure does not interrupt previously supported
  normal analysis. Failed or cancelled analysis keeps its physical fallback;
  a later selection/render cannot start another automatic analysis. Source
  changes invalidate the continuation. Inspect/Refresh buffers is an explicit
  inspection-only action; Analyze remains available. This intentionally does
  not force a classifier on raw-only folders with no recognized analysis
  source.
- No bypass of existing output restrictions or review-only boundaries. In
  particular, a Suoming physical view with runtime-unverified draws is not by
  itself evidence of an invalid existing context or valid output; the ordinary
  Analyze route must be tested on that actual mod.

## Validation

New test file `tests/test_buffer_first_open_02lh1.py`. Thirteen focused tests
exercise actual opening callbacks with a headless Qt/VTK boundary, real
physical inventory/INI, existing catalogs, real detector/cache and actual
completion callbacks. Warm direct and canonical reopens recover exact saved
roles, Anatomy, labels, morphology settings and historical console without
invoking a detector/reconstructor; accepted settings/context bytes remain
unchanged. Direct warm reopen first generates and installs a real deformation
and verifies the modified current physical bytes remain unchanged on open.
Cold direct and canonical inputs use the pre-existing detector policies
without explicit/manual defaults. Remaining cases cover startup, inspection
refresh, explicit same-folder reopen and manual draft protection, render/INI/
inventory failures and stale source guard.

70 focused unittest cases passed in 30.861 s (13 new + 57 previous).
Python 3.10 syntax grammar passed; runtime Python 3.12/Linux, no native
Windows Qt/VTK or complete pytest suite available here.
Production hash comparison: only Application changes; Detection,
Classification, Anatomy, Measurements, Analysis, Legacy, ADS,
Postprocessing, Export and Frame equal. Other production files are byte-equal.

## Native acceptance (no new experiment required)

1. Close Thicc Tool, extract over H, restart with Baizhi as the last mod.
   Do not clear the cache, Reset automatic or Force analyze.
   It must show physical geometry first, then log:
   `[02L-H1] Physical inspection complete. Continuing normal Analyze (saved settings and cache preferred).`
   On a still-compatible accepted cache, expect `Analyze HIT -> Restore`,
   `[Cache] FULL HIT` and the historical analysis report. The final, ordinary
   Wardrobe shows the saved roles/Anatomy, Morphology shows the saved settings,
   and the current installed geometry is not changed merely by opening.
2. Browse to Suoming and allow the same ordinary continuation. If the old
   cache is still compatible, expect the same recovery. If it is missing or no
   longer compatible, expect the original normal detection/preserve policy
   and its real result, or the existing physical fallback with the specific
   diagnostic. Do not claim success solely from the physical render.
3. Open an unconfigured, previously compatible mod: expect original initial
   classification/analysis behavior, not persistent Frozen defaults.
4. Send complete console logs and final Wardrobe screenshots (after the worker
   finishes). No need to rerun 124 solely to demonstrate the GUI correction.
   The existing source-only experiment remains useful for other layouts,
   but it does not validate GUI opening.

The planned 02L closure stays pending until Native Open equivalence is verified.
Master slave and individual unsupported resource/anatomy issues remain separate.

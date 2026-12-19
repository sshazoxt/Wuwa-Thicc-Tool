# 02L-H2 — Restore normal Analyze / accepted cache policy

Base: 2.2.14, cumulative 02L-A through 02L-H1. Incremental ZIP.
Close Thicc Tool and extract at the project root. Do not delete existing cache
or reset Wardrobe. Experiment 125 is not a prerequisite. No commit/push/version
bump.

## Defect

H1 already passes force=False on normal Open. The older 02L-E
`_prepare_selected_body` interception ignored that flag whenever physical
enrichment existed and the authored catalog returned unresolved DrawIndexed
bindings. It invoked `DetectionReview` in a disposable model with
`--force --wardrobe automatic`, irrespective of the requested policy.
This is a general resource-condition branch, not a character/mod/type list.
The repeated native logs explicitly said Force and "effective snapshot not
replaced". The proposal cannot populate the source mod's accepted cache.
Removing only the flag would still use the wrong, disposable input.

## Correction

- Leave existing direct and stable prepared-body Analyze, worker, accepted
  analysis publication, saved configuration, compatible cache lookup and
  normal-miss behavior unchanged. Normal Analyze sends no forced arguments.
  The existing worker is entitled to recalculate **after** a genuine miss.
- Private proposal is now only reachable on explicit Force Analyze or explicit
  physical Save and analyze (preserve manual roles). Normal Open, ordinary
  Analyze, and body selection do not launch that worker on a blocked input.
  Keep the previous review visible until a new explicit review returns a
  matching proposal.
- On an ordinary preparation blockage, use the existing 067 read-only accepted
  context consumer. Resolve an already established source/body instance, use
  source stamps, exact draw identities and the existing direct-name mapping
  where appropriate, and validate keys, ready analysis and numerical context
  without registration, preparation, publication, or a detector. Recheck
  settings/source stability. Read the actual cached console; project only
  matched saved roles, parent Anatomy, and labels in the existing physical
  Wardrobe. Saved island policies are not flattened into writable whole-draw
  assignments. The label "Saved" distinguishes readback from new suggestions.
- If a cache cannot be safely validated/mapped, keep the physical geometry and
  report why no compatible accepted context is available. Do not infer a
  missing historical file or run Force on every restart. Previous cache files
  and assignments are not discarded.
- This does not authorize output where the existing catalog/preparation blocks
  it. A cached inspection is not a newly accepted context: Morphology/Apply
  remain unavailable on that representation. Compatible ordinary models still
  receive the original analyzed Wardrobe and Morphology exactly as before.
  A genuinely unsupported layout or stale/missing numerical context cannot be
  certified by this GUI correction.

Production files changed: thicc_tool_gui.pyw, wwmi_body_analysis.py (read-only
adapter to the existing consumer), physical_wardrobe.py (transient presentation).
No new persistent cache, UID/key/schema, detector, formula, resolver or output
gate change. No modifications to cache_storage, detection_cache, accepted_context,
worker, Morphology, or engine code.

## Validation

See tests/test_buffer_first_cache_route_02lh2.py. Synthetic complete fixtures
produce real direct and canonical accepted contexts. For readback on a formerly
accepted source, deliberately inject the catalog gate (or preparation failure)
while preserving the real cached records, original geometry, and actual 067
validators. Separately exercise real runtime-ambiguous bindings with no valid
accepted context: repeated opens, ordinary Analyze and structural variants
(multibuffer/multibody). Explicit review transport is tested with a fake lease
to verify the selected policy; no real Windows game runtime or unsupported mod
is certified by these tests. Cache/source bytes and worker call counts are
checked, including stale input rejection. Cold normal plus two warm opens must
use the real detector once and Full cache twice, with no detector on warm open.

## Windows check

1. Extract over H1, leave cache untouched. Open any known compatible saved mod.
   Expect ordinary Analyze and either real cached replay or a genuine normal
   MISS followed by detection. Open twice more without changes: expect
   "[Cache] FULL HIT" and the historical report, not "Explicit Force" as a
   fresh execution. Note historical reports may themselves contain earlier
   Force text, prefixed by "Historical analysis report (not recalculated)".
2. Open a mod that previously entered 02L-E runtime-unverified review. If its
   old accepted cache is still compatible and exactly mappable, expect
   "[02L-H2] Accepted cache HIT" + saved Wardrobe and historical console,
   read-only if output remains blocked. Otherwise expect "[02L-H2] No
   compatible accepted cache for inspection" and physical geometry retained.
   Neither case automatically starts the private proposal.
3. Use Force analyze explicitly only when desired; that action retains the
   existing automatic proposal behavior. The manual draft review is explicit.
4. Return the complete console log for first and second opens and the final
   Wardrobe view if a previously compatible mod does not return to normal.
   No need to run Experiment 125.

## Test results

- Final focused run (02L-H2 and 02L-H1): 23/23 passed, including 10 new H2 tests.
- Extended regression: 76/78 passed. The two failures are the existing
  `PolicyTests.test_diagnose_contract` tests in 056 and 057; both also fail
  identically on the unmodified H1 baseline (`full_cache` expected, `real`
  returned in their mocked fixtures). No changes were made to those engines.
- Python 3.10 grammar validation passed; tests executed in Python 3.12/Linux.
- The production source inventory comparison changes the application hash only,
  preserving the detection/classification, anatomy, measurement, analysis,
  legacy, ADS, postprocessing, export and frame engine hashes.
- Windows/Qt live interaction and the user's original saved mod cache remain
  to be verified on the user's installation.

# Patch 047A — Progressive Detection & Deferred ARF Evidence

Base: main commit e87edc718faccae5b4fe4a495eb152bd8ee9998b (046 ADS). This patch replaces 047; it can be applied directly to 046. Copy the archive contents into the repository root. No new dependencies.

## Detection pipeline

1. Preserve Component 0/1/2 fixed classification and calculate Naming, Height and Vertices for all body draws.
2. Preserve the collective ALL/RAW surface analysis and global Stickman when appropriate. All geometry remains available as reference, irrespective of early exit.
3. Check guaranteed role AND strength using lower and upper bounds of pending votes. Process remaining draws by detector stage: Welded, individual Stickman, Indexed Topology, Shape. After each stage remove resolved draws from the active list, not from the geometric context.
4. Do not force an otherwise resolved element through the intervening detectors just because ARF might need its veto.
5. Preserve original scores for exhaustive runs. Fast early exits report a partial score, bounds, coverage and skipped detectors; exact score is null. These fields refer to Weighted Detection, not subsequent ARF evidence.

## ARF on demand

ARF's existing coverage check and recovery logic are unchanged. The detection cache attaches a per-run dict-compatible evidence record only to positively named RAW ambiguous/unresolved draws with at least 20 vertices and omitted topology. Its existing `get('veto_auto_skin', False)` request resolves that veto lazily, using the same indexed fragmentation and welded rescue formula as Weighted Detection. Indexed topology runs first; if fragmented, reuse existing Welded evidence or compute it only if necessary. No Shape or individual Stickman is required for this request. Memoize the result per run. ARF's original early return on sufficient coverage never reads the deferred veto. A non-RAW draw cannot receive the original veto and needs no deferred calculation. Fixed roles and manually blocked candidates are not promoted by this change.

`arf_veto_deferred` indicates an outstanding request; `arf_deferred_detectors` identifies work performed later. A deferred result does not retroactively change Weighted Detection's score, bounds, or skipped-detectors list. If a deferred detector fails, conservatively veto recovery for that draw and prevent the full analysis snapshot from being saved; the partial detection cache itself is still valid. This is deliberately more conservative than silently treating a failed veto as false.

The lazy accessor avoids changing ARF or engine source files; only a read of the veto key triggers work. JSON serialization uses ordinary dictionary items, so it does not trigger calculations. On a Detection HIT, fresh resolvers are attached to cached evidence before ARF runs. No callable is persisted to JSON. Full snapshot HIT requires no new ARF work. Cache schema 3 invalidates older snapshots. Fast cache is classifier-sensitive; Full retains evidence reclassification. Mode/debug are included in the cache keys; existing cache filenames are retained (switching modes replaces snapshots on successful analysis).

## Modes

`thicc_tool/analysis_context.py`: `DETECTION_MODE = 'fast'` (default). `AnalysisOptions(detection_mode='full')` requests exhaustive evaluation. `AnalysisOptions(debug=True)` forces Full and enables existing debug reports. To run an experiment from PowerShell: `$env:THICC_DETECTION_MODE = 'full'`; then remove with `Remove-Item Env:THICC_DETECTION_MODE` to restore default. Force Analyze bypasses cache and retains the original proposal semantics; it is not itself Full mode.

## Files supplied (complete)

- `thicc_tool/analysis_context.py`: mode control and shared context (retained from 047).
- `thicc_tool/detection002/fusion.py`: detector-major scheduler, bounds, shared veto rule, deferred evidence adapter, stage counts and timings.
- `thicc_tool/detection_cache.py`: attach deferred resolvers on cache hit/miss, prevent full cache on deferred error, schema/version update.
- `thicc_tool/thicc_tool_gui.pyw`: Early Exit evidence tooltip and Force Analyze proposal review, based on exact 046 GUI source.
- `tests/test_detection_047A.py`: bounds, mode, deferred-veto and GUI formatting/proposal regression tests.
- `docs/PATCH_047A.md`: this document.

No changes to geometry buffers, Wardrobe role logic, ARF source, ADS or morphology algorithms. GUI evidence presentation is updated as described below. Weight thresholds remain unchanged. Early Exit guarantees role/strength equivalence under current vote bounds, not anatomical correctness. If vote semantics change, update BOUNDS.

## Validation

Syntax compilation passed. Nine unit tests passed in the local isolated environment using the actual patched fusion/context/cache code with unavailable geometry imports stubbed and deferred geometry functions mocked. The complete repository and real mod buffers were not locally available. Replay of the supplied Rover log: 49 evaluated, 46 early exits (3 after Welded, 43 after individual Stickman), 49 Welded, 46 individual Stickman, 3 Indexed Topology, 3 Shape; no deferred ARF candidates on this replay. Surface remains collective. This is a replay of recorded votes, not a measured runtime.

Run from repository root: `python -m unittest discover -s tests -p test_detection_047A.py`.

Test Force Analyze in Fast and Full on Rover, Hsin, Iuno, Lynae and both Suoming variants. Compare weighted roles/strength, Full scores versus Fast intervals, effective roles, ARF recovery and runtime. Check `[ARF] Deferred veto:` lines only when recovery actually requests missing evidence. Verify cache hit and mode switches. Do not accept a proposal merely to benchmark. Actual model testing remains pending.

## 047A revision — Early Exit presentation and Force Analyze review

The real Rover log confirms both Body No Nipples and Body Normal were classified as automatic and effective Skin, with anatomy enabled; each accumulated +89, final range +82 to +93, and weighted evidence coverage 89%. The intentionally null exact score caused the old tooltip to omit its evidence section. The old Force Analyze dialog also showed only changed rows, so previously saved Skin could be absent from the proposed-change table. The revision displays all proposed effective Skin, including unchanged Skin rows, with separate Weighted role and evidence columns. Changed rows and unchanged Skin are explicitly marked. A console summary lists all proposed effective Skin even if there is no dialog. The Wardrobe tooltip displays accumulated score, guaranteed final range, coverage, strength, and distinguishes skipped detectors from unavailable evidence. Exact score remains null for Early Exit; no fake final score is introduced. Full mode continues to display exact scores.

The existing proposal acceptance/rejection logic is untouched. Selecting Keep saved preserves the saved configuration and does not apply the proposed roles. No detector, cache, ARF, or morphology calculation was modified in this revision. The real 047A Rover detection duration was 16.136 s; performance changes are outside the scope of this revision.

The GUI source was checked against the 046 repository version before editing. GUI helper regression tests run without importing Qt; actual interactive GUI testing requires the user's Windows/PySide6 installation.

# 115A1 — Windows Path Normalization & Round-trip Validation

Incremental experimental overlay on exact 02K-E3 ZIP (5) + 111–115A. No production changes. The 113A end-user interface remains rejected; no drafts or new manual assignments required.

## Actual failure and correction

The Windows 115A batch (2026-12-16_19-49-31_722674) ran 11 mods / 28 discovered bodies. Seven processes exited 1, twelve bodies hit a `KeyError` after canonical export and mapping (355 draws), fourteen bodies passed preparation, and two HSin v1 bodies remained blocked by actual unresolved dependencies. Only one isolated accepted anatomy was established. The original 487 recovered records are still offline-projection candidates, not certified anatomy. Master slave was not included.

`remap_evidence` serialized the direct remap using `str(direct.relative_to(src.root))`; Windows supplies backslashes. `LocalSource.array` called `self.path(self.root/rel)` to validate the physical file but then used the original string for cache/stamp/open lookups. The manifest is keyed by POSIX relative paths. The old code also fails with lexically equivalent `..` aliases. The fix is narrowly scoped:

- `experiments/_ini_enrichment.py`: derive the key from the validated path (`p.relative_to(self.root).as_posix()`) before array cache, stamp, open and digest operations. Do not bypass `path`, `open_checked`, manifest membership, source stamps, file budget, SHA256 or containment checks. Equivalent aliases reuse one experimental array entry. Native path interpretation remains unchanged.
- `experiments/_manual_input_115a.py`: serialize remap evidence in POSIX relative form, using the validated manifest spelling after `src.path`. The comparison of positive-weight IDs and weights remains exactly the original function. Add an explicit experimental label to the existing runner so 115A1 has its own output names and completion line; 115A keeps its original names and default behavior, with the path correction.
- New Director entrypoint `experiments/115A1_windows_path_normalization.py`, using the same `source_only`, `protocol`, `batch=True`, `writes=False` metadata. No parallel implementation or production modifications.

The four HSin v1 draws with runtime-only `resourcepackblendlegs` and no verified bound companion remain blocked. This overlay does not alter their dependency gate, invent weights, drop draws, certify runtime, or change 067. No expected pass count is promised after completing the previously interrupted comparison; anatomy may still fail for independent reasons. Do not count a prepared partial/accessory body as an accepted complete anatomy.

## Verification

Linux Python 3.13.5. Four new regression cases were run against unmodified 115A and reproduced failures (three path aliases and an end-to-end nested direct remap). After the correction, eight new tests passed, including mixed/backslash/native lexical aliases, single array cache identity, rejection of missing/outside-root and changed files even after cache warmup, actual canonical round-trip with nested paths, Director entrypoint, and negative tests changing a positive-weight global ID or weight in the disposable canonical replica. On Linux the Windows separator translation is emulated at the native-path boundary of `LocalSource.path`; on Windows the same tests use native pathlib. No claim of native Windows execution. The fixture's direct-remap preparation passes without asserting a complete global skeleton. The full 111–115A1 experimental suite passed 121 tests, and the separate selected 02K reader/geometry/body preparation suite passed 133 tests (254 total distinct tests). Python 3.10 grammar checked for overlay Python files. The entire production suite was not run. No real mod buffers were available for rerun. 535/537 prior files unchanged byte-for-byte; only the two experimental helpers differ. No commit/push.

## Run

Close Thicc Tool; extract the incremental ZIP in the project root, replacing the two experimental helpers. Earlier experimental overlays including 115A must already be installed. In Experiments, Refresh, Uncheck all, select only `115A1_windows_path_normalization.py`, then Run automated > Library mods… with the same 11 mods. No Analyze, cache deletion, 113A draft or new assignments. Use a fresh results directory. Optional direct CLI from project root (Master slave or other selected mod):

```cmd
set PYTHONPATH=%CD%\thicc_tool;%CD%\experiments;%PYTHONPATH%
py -3.10 experiments\115A1_windows_path_normalization.py "%APPDATA%\XXMI Launcher\WWMI\Mods\Hsin 여별 - Master slave" --output "experiment_results\115A1_Master_slave"
```

Completion: `[Experiment 115A1 - Windows Path Normalization & Round-trip Validation] completed.` Expected diagnostic blockers may exit zero; unexpected errors remain nonzero. Send complete results and logs, especially `115A1_summary.json` and `115A1_dependencies.json`. Compare per-body `preparation_status`, `direct_remap_roundtrip_draws`, `status`, `error_type`, mapping, source verification and isolated accepted readbacks against 115A. The 355 previously interrupted draws are the main regression target, not a guarantee of recovered contexts. Only after inspecting the actual results decide whether a targeted dependency experiment for HSin v1 is needed. No promotion to production until authorized.

# Experiment 94 — Cache JSON Publication A/B/C

Base: 071E. Extract at repository root. Adds only an experiment and this document. No production scripts, cache schema, or VERSION changes.

## Run

Experiments → Refresh → check `94_cache_json_publication.py` → Run automated → Current mod (or Library mods). Use a previously analyzed mod with an accepted production cache. The Director pre-analysis is excluded. Open results and return the run directory.

## Protocol

Read the existing instance index directly using the original source path from the Director; never call production `mod_cache_dir`. Copy referenced numerical sidecars and verify their checksums. All writes occur inside disposable directories under experiment output, with `CACHE_ROOT` redirected in the experiment subprocess. The source index is checked for external changes. No Force Analyze, Preview, or Apply is performed by the experiment itself.

A: reproduce the current `json.dump(indent=2)` streaming publication. B: `json.dumps(indent=2)` then UTF-8 encoding and one binary write. C: same as B with compact separators. All retain flush, fsync, atomic replace and the actual shared publication helper. Three rotated A/B/C repetitions; each starts with an empty shared cache, then republishes the identical index with warm shared state. Cold means empty experimental shared cache, not cold OS disk cache. The source fixture is an already accepted index, not an actual new proposal. A is an instrumented reproduction, not a direct timing of the unmodified atomic_json function. Stream dump time includes serialization and buffered writes; separate serialization/write measurements are available for B/C only. Shared time includes nested JSON publications, validation, locks and NPZ copying; do not add nested durations to inclusive totals.

## Outputs

- `*_summary.json`: per-trial read/publication times, sizes, shared inventory and medians.
- `*_timings.csv`: per-file timings, depth (0 = local index, 1 = shared record), serialize, encode, write, stream dump, flush, fsync, replace, shared and total seconds.

PASS requires identical decoded index and shared records/sidecar hashes across all trials. A missing shared inventory or changed source index is an error, not a performance result. The output directory should be on the same disk as the cache for representative I/O. Windows/Director execution and real performance remain to be tested. Completion marker identifies experiment 94.

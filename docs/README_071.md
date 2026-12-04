# Patch 071 — Full Body Viewer & Wardrobe Performance

Base: patch 070. Incremental series 071A–071F (original distribution numbers 071–075 for A–E). Apply 071F after the corrected 071E; this is not a standalone cumulative installer. Application VERSION is unchanged. The detection weights, ARF policy, morphology formulas and accepted-cache consumer contract (067) are not changed.

## 071A (original 071) — Full Body resolution and profiling

* Resolve offline primary render passes inferred from INI texture format conditions; preserve visibility and exclude alternate shadow passes rather than selecting every unresolved draw.
* Cache Full Body resolution independently, invalidate when INI content changes, and profile request, parsing, resolution, queue, geometry/actors and render.
* Real test: 4 active / 26 unresolved became 20 active / 0 unresolved; Cloth Dress included. This is a mod-specific measurement, not a guarantee that all runtime shader conditions can be inferred offline. The analysis/ARF reference remains separate from the viewer resolution.

## 071B (original 072) — First-view freeze diagnostics

* Profile result adoption, proposal acceptance, Wardrobe construction, Qt event-loop gaps, individual PolyData and add_mesh calls, texture controller, native VTK render events and Qt paint events.
* Real test identified 23.094 s spent creating 15,129 Wardrobe rows, before the first Full Body request. Main event-loop gap: 26.969 s. Full Body itself: 0.640 s. No extra viewer warm-up or artificial delay needed.

## 071C (original 073) — Lazy Wardrobe

* Keep island metadata and policies in memory. Initially build only physical parent rows and Full Body. Materialize a parent's island rows when its ellipsis button is clicked; collapse removes the rows while retaining their data.
* Preserve roles, anatomy, labels and viewer visibility independently of expansion. Analysis and welded partition remain unchanged.
* Real test: 33 initial rows, 15,096 deferred islands, 0.063 s Wardrobe construction (99.73% reduction). Expansion/collapse and persistence still need explicit integration tests, especially for very large parents.

## 071D (original 074) — Startup auto-analysis and proposal preparation

* Restore the last valid mod path after viewer warm-up and launch normal Analyze, preferring accepted cache. Missing/incompatible cache follows normal recalculation policy; no unconditional Force Analyze.
* Avoid deep copying the entire proposal and reuse validated geometry keys when changing only classification settings. Preserve publication checks.
* Real startup: contract HIT and full analysis restored in 2.673 s; Wardrobe 0.062 s; Full Body 0.563 s. Historical replay is not a new detection run. Force Analyze proposal acceptance remained 2.359 s.

## 071E (formerly planned 075) — Proposal publication optimization

* Validate the actual serialized staged NPZ in the analysis worker. Mark the validation in the sealed staged record. At accepted publication, after all existing record/source/key/role/settings checks and exact file size/SHA-256 verification, reuse the validated stage instead of reopening and unpacking the identical bytes. Legacy records and non-accept publication retain full unpack validation.
* Preserve atomic manifest replacement and previous sidecar cleanup. No cache schema bump or forced invalidation.
* Capture proposal stdout into the GUI console and measure keys/roles, lock/read/checksum, NPZ unpack, manifest and atomic JSON stages. Existing 072 diagnostics are retained. This moves serialized validation to the worker, not merely a delayed GUI action; the end-to-end performance improvement must be measured.

* Real 071E test: NPZ unpack 0.000 s (validated stage reused); atomic JSON 1.562 s, proposal acceptance 2.188 s, Qt event-loop gap 2.641 s. Startup accepted-cache restore 2.499 s, Wardrobe 0.047 s, Full Body 0.547 s.

## 071F — Compact atomic cache serialization

Experiment 94 (Hiyuki feixue, three balanced trials per variant) passed semantic JSON and shared inventory equivalence. Median publication times:

| Variant | Shared cold | Shared warm | Instance JSON bytes |
| --- | ---: | ---: | ---: |
| A: streaming indent=2 | 2.152 s | 0.686 s | 6,344,818 |
| B: buffered indent=2 | 1.391 s | 0.432 s | 6,344,818 |
| C: buffered compact | 0.969 s | 0.145 s | 3,543,228 |

Variant C reduced publication time by approximately 55% cold / 79% warm and instance JSON size by 44%. Cold/warm refers to the isolated shared-cache publication state, not OS disk-cache state. These are experimental publication timings, not production end-to-end timings.

* In `cache_storage.atomic_json`, serialize with `json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')` and write the resulting bytes in one binary stream write. This matches variant C (compact JSON contains no literal formatting newlines).
* Retain the same-directory temporary file, flush, fsync, atomic replace, failure cleanup and shared publication hook. All callers of `atomic_json`, including registry, instance and shared record writers, use compact JSON. Existing pretty JSON remains readable; no migration or forced analysis is needed. Existing immutable shared records are not proactively rewritten. Canonical content-based integrity, schemas, locks, sidecar checks and 067 consumer contract remain unchanged. No new dependency.
* Trade-off: the complete serialized string and UTF-8 bytes are briefly held in memory; on unusually large caches this increases peak memory relative to streaming. No blanket speed guarantee for every mod.
* Only `thicc_tool/cache_storage.py` changes in production. No GUI, detection, morphology, INI, buffer or NPZ changes. No new per-write console logging in the hot path; use existing 071E atomic JSON and 072 event-loop timers.

## Console

    [Proposal 074] validation ... | preparation ... | snapshot ... | publication ...
    [Context 071E] keys/roles ... | lock/read/checksum ... | NPZ unpack ... (validated stage reused) | manifest ... | atomic JSON ... | total ...
    [Patch 071E] Proposal Publication Optimization completed.

Historical patch log labels 071–074 are retained for compatibility and comparisons.

## Installation and validation

Close Thicc Tool. From the repository root, after corrected 071E, apply `071F.patch` using:

    git apply --check 071F.patch
    git apply 071F.patch

Copy `docs/README_071.md` into the existing docs directory (included in this package). No Python installer or BAT is required. The patch targets the exact `atomic_json` block retrieved from repository blob `724ccef6da8f8f07c538087aaa91e4bb1638fb35`. If your local file differs, do not force the patch: inspect `atomic_json` and apply only the displayed serialization change. No full replacement file is bundled because the repository source was retrieved through the connector but could not be downloaded into the local build environment.

Validation: Python 3.10 syntax of the changed function, exact-function fixture git apply, Unicode/compact roundtrip, old pretty JSON reading, NaN rejection, cleanup and old-file preservation on fsync/replace failure, shared publication hook and local commit preservation on shared failure, canonical hash equality. These are isolated tests of the retrieved function, not the complete installed application. Experiment 94 previously passed real-mod A/B/C on Windows; production 071F performance is pending. No GitHub writes and no VERSION bump.

Run Force Analyze and accept the proposal. Compare `atomic JSON`, `accept_proposal`, and Qt event-loop gap with 071E (1.562 s, 2.188 s, 2.641 s). Restart and confirm `FULL HIT`; a source-code revision alone should not invalidate accepted compatible analysis under 067. Do not sum nested timers. Rejecting proposals and corrupt NPZ checks remain governed by 071E.

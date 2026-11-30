# Unified Cache & Morphology History — 049 Roadmap

**Baseline:** production 048B (Melodic-Suoming anatomical correction validated by the user).  
**Status:** development roadmap; 049A is the first storage-only patch. No changes to detector weights, ADS, Legacy, or their deformation formulas are planned for this series.

## Goals

- Keep source mods clean: no Thicc Tool administrative JSON in the original mod folder.
- Centralize versioned detection, anatomy, Measurements, Wardrobe and morphology context.
- Preserve configurations and generated buffers across engine versions, with explicit user selection.
- Keep independent, verified original Position and Vector backups. Do not implement automatic original-buffer recovery in this series.
- Avoid repeating morphology on Preview followed by Apply if a complete compatible result already exists.
- Make the source of the geometry shown in the 3D viewer explicit.

## Storage design

```text
Wuwa-Thicc-Tool/
  thicc_tool/
  experiments/
  docs/
  cache/                          # excluded from Git
    registry.json
    mods/<mod_uid>/
      cache.json                  # metadata / unified index
      context/                    # numeric data (.npz), if required
      original/<source_revision>/ # protected copies, never automatic cleanup
        Position.buf
        Vector.buf
      buffers/<generation_uid>/
        Position.buf
        Vector.buf
      temp/                       # disposable partial/live work
```

049A retains the existing individual JSON schemas in the central mod directory (`thicc.json`, `thicc_detection_cache.json`, `thicc_analysis_cache.json`, `thicc_shape_cache.json`, `.thicc_surface_cache.json`). This is an intentional transitional layout, avoiding simultaneous storage and serialization changes. 049C merges the detection, analysis and settings sections into the unified index and updates all consumers. Existing private experimental snapshots retain their local isolated JSON files.

Mod identification in 049A is a deterministic UID based on the normalized canonical path, not its name. Later relocation support should match complete source fingerprints and ask for confirmation when identity is ambiguous; never share settings between two separate mod copies merely because the geometry/name coincides. A source revision records original-buffer hashes and structural buffer hashes. New revisions must not overwrite historical ones.

## Dependency signatures (049B onward)

Calculate source signatures at startup, register new versions and retain historical signatures. Distinguish application, detector, classifier, anatomy, measurement, ADS, Legacy, postprocessing and export dependencies, including data files, dependency versions and shared source modules. Recheck/require restart when source changes in a running session. A UI-only change must not invalidate compatible geometric results. Preserve source geometry fingerprint, effective roles, landmarks and full effective morphology settings in the result key. Validate compatibility and output integrity independently of source-code version.

When a dependency changes, replace only stale computed analysis/context; preserve user settings, names, original backups and generated buffers. Force Analyze must ignore detector/full-analysis caches, invalidate temporary morphology/preview contexts and reject obsolete asynchronous results. On cancellation/failure retain the prior snapshot marked stale. Do not overwrite saved roles without the existing acceptance workflow.

## Unified per-mod index (target after 049C–F)

- Metadata: UID, current path/name, source revisions, original copies and checksums.
- Detection: evidence and code/input hashes.
- Analysis/context: complete console, effective and automatic roles, anatomy, virtual subpart identities and exact triangle membership, DrawIndexed metadata, active INI state, landmarks, skeletal regions, morphology references and readiness/warnings.
- Settings: complete current user configuration and manual labels.
- Morphology history: configuration UID, date created/last used, name, engine, normalized full parameters and configuration hash; generation references.
- Generations: UID, timestamp, engine, source/dependency hashes, source revision, anatomical context fingerprint, output file list/size/SHA-256/layout, completeness, quality and provenance.
- Applied state: identify actual in-mod output hashes and generation when known; never infer from current slider values alone.

Use a binary context file with schema/checksum for large numeric arrays rather than serializing millions of floats into JSON. Viewer reconstructs meshes from Position, Index, DrawIndexed/base vertex and stored virtual triangle membership. No need to cache a second full viewer mesh. Never render an old incompatible topology against current indices.

## Roadmap by phase

| Patch | Scope | Acceptance gate |
|---|---|---|
| 049A | Central cache directory, registry and per-mod identity; migrate all five known mod JSON files; verified original Position/Vector backups; adapt GUI, engine, cache, Live Preview and experiment snapshot readers/writers; ignore cache in Git. | JSONs migrated only after verified copies; unrelated files untouched; originals preserved; different mod paths isolated; repeated loads do not duplicate backups; private snapshots isolated; 14-mod validation before final acceptance. |
| 049B | Source Version Manager; dependency-aware hashes computed at startup, registry history, invalidation reasons; ensure Stickman/dependencies and non-Python data included. | Controlled edits in detector, ADS, Legacy, shared dependency and UI invalidate only appropriate results; mixed-code session rejected. |
| 049C | Unified Analysis Cache; merge current JSON formats into `cache.json` sections; preserve settings, manual roles, evidence and complete console; full Workspace reconstruction; migrate 049A layout safely. | Real analyze and compatible HIT give identical Wardrobe, Measurements, Anatomy and effective config; force/reject/cancel are transactional; mod remains clean. |
| 049D | Persistent Morphology Context; save reusable bone data, masks, references, original triangle/island mappings, landmarks and calibrations with explicit dependencies; invalidate Live Preview baseline and stale workers when inputs change. | Fresh vs cached context produce equivalent geometry for both engines; original/current/preview viewer modes remain correct; measure performance and memory. |
| 049E | Configuration History; timestamp, UID, optional manual name, favorite, engine, full normalized settings; deduplicate equivalent settings without including labels in geometry hash. | ADS/Legacy settings round trip exactly, rename does not invalidate result, history persists after restart. |
| 049F | Generated Buffer Repository; per-generation UID directory, Position/Vector and extensible file manifest; checksums, version and geometry compatibility; atomic publication of complete groups. | Generate/reload outputs byte-identically; detect missing/corrupted files, avoid partial commits and never touch original backups. |
| 049G | Unified Preview & Apply; same complete generation pipeline, reuse cached generation; Apply validates and copies with multi-file rollback; Preview never overwrites mod buffers; provenance. | Preview→Apply does not recalculate on compatible complete hit; both generate identical buffers; failures roll back; actual source geometry unchanged by Preview. |
| 049H | Historical Generation Selector; if only earlier compatible generations exist, popup with dates, code versions, status and Preview/Apply/Generate New/Delete/Cancel. | User can retain and apply older compatible results explicitly; incompatible source revision blocks Apply; deletion affects cache only. |
| 049I | Two Morphology buttons: Configuration History and Manage Buffers, both accessible when relevant; name editing, date sort, filters, load settings, favorites, select/verify/delete generations. | Manage one or multiple results, preserve metadata and other generations, distinguish applied vs compatible vs historical vs corrupt. Originals never included in routine deletion. |
| 049J | Regression, integrity, performance and disk management; validate all 14 mods; test Melodic-Suoming ADS defect specifically; test on Windows GUI. | 048B recognition and deformation preserved, all workflows pass, versioned history and safe failure behavior verified. |

## User interaction rules

- History stores explicit Preview/Apply or saved configurations, not every slider event. Live Preview is temporary and retains debounce; later promote a valid result if complete.
- History names are independent of internal UID/hash (e.g. `Supper Thicc`, `Big Ass 001`, `Este me gusta`). Rename must not trigger regeneration.
- If a current compatible complete generation exists, reuse it. If only historical compatible generations exist, ask the user which to show/apply, regenerate or delete; allow multiple versions to coexist. If a source geometry or layout is incompatible, block Apply. Show old geometry only with its correct source topology.
- The Viewer must distinguish original, applied current, and selected preview/historical geometry. Analyze must never claim that a deformation in Position.buf was newly calculated.
- Manage Buffers displays all existing generations for a mod, including one generation; date, engine, name, version, size, integrity and applied state. Deleting a cached generation does not alter the mod's current buffers.
- Do not automatically delete historical generations or protected originals. Backups are immutable by convention and verified by hashes; do not promise automatic repair.

## Original backup policy

Source `.orig` pair takes priority. If neither `.orig` exists and this is a first-seen model, record a validated current Position/Vector pair as an **unverified baseline**, not proof of pristine assets. An incomplete `.orig` pair must not be mixed with current files. If a known revision exists and current files no longer match it with no `.orig`, warn and block new deformation until the originals are verified. Never overwrite an existing protected original copy; preserve source revision history. No automatic recovery or restoration from central backup is implemented in 049A or planned in this series. The pre-existing Restore using in-mod `.orig` remains independent.

## Regression protocol

Compare output roles, landmarks, skeletal classification, virtual subpart membership, vertex displacement, normals and output checksums against 048B under identical configuration. Test cold/warm cache, force/accept/reject, modified source, moved or duplicate names, code updates, missing/corrupt files, interrupted writes, rollback, simultaneous workers, private snapshots and restarts. Every patch must be independently tested; 049J is a final integration gate, not the first test. No hardcoded character fixes. Keep detector formulas and morphology algorithms unchanged.

## Deferred

Automatic original-buffer recovery, cloud sync, history export/import, deduplication/compression, and simultaneous historical comparison are explicitly outside the 049A scope. ASG roadmap resumes after stable 049 infrastructure. The future history and buffer manager are planned, not present in 049A.

# 02E — Universal Body Cache & Migration

Baseline: 02D-C. This is a persistent-storage change, not a new detector or morphology algorithm.

## Ownership and storage

All production analysis, Wardrobe settings and numerical contexts now use the existing `cache_storage.mod_cache_dir`, `cache.json` index, instance lock, section APIs and 062 publication transaction. The original mod remains the source of physical resources. The 02D-C prepared model remains an input adapter, not an installed mod or an authoritative cache.

A discovered body is identified by the canonical source path and the stable body key (INI/namespace/object identity from 02C). Geometry/content keys remain separate; changes to those keys are still handled by the 067 consumer contract. The same `body_scope` metadata is recorded in the standard and adapted indexes, and `registry.json/body_scopes` provides a locator to the corresponding existing index. Standard mods keep their original 064A content identity, instance paths, shared content cache, histories and backups. Logical prepared bodies receive isolated storage UIDs, not new physical mod identities; identical buffers in two separately selectable bodies do not make their manual Wardrobe assignments interchangeable.

```
cache/
  registry.json                         # existing registry + logical body locators
  mods/<storage_uid>/
    identity.json
    instances/<source_instance>/
      cache.json                       # authoritative settings/analysis/context records
      context/                         # 062 numerical sidecars
      original/, buffers/, temp/       # existing common index layout
  body_sources/<source_key>/bodies/<body_key>/
    model/                             # 02D-C prepared detector input, unchanged location
    cache/                             # old 02D-B/C archive, no longer read/written actively
```

The logical body UID includes the source instance and stable body key, not a temporary workspace path, detector version or geometry digest. Moving/copying the source to a different path does not automatically merge manual assignments. The geometry identity returned by `mod_identity` remains a content digest for validation. The new logical body storage UID is not a physical buffer identity. The future morphology-group coordinator must own shared physical generation and installation; 02E does not unlock Preview/Apply, Restore, history, library or Live Preview for adapted bodies.

## Migration

- On first access to a prepared body, the validated 02D-B/C marker identifies exactly one old `cache` directory. The existing instance initializer copies persistent files with checksum verification under the old and new index locks, then publishes the central index. Old data remains intact for rollback; temporary files and locks are not migrated. The central index is authoritative once published, even on a restart; archived settings cannot overwrite it.
- Settings, analysis/detection wrappers, context/frame sidecars, invalidation markers and existing historical fields are copied without rewriting their dependency keys or numeric payloads. The usual 067 validators still decide whether an analysis/context can be restored. A missing/corrupt/incompatible required payload is not accepted merely because it was migrated.
- Conventional indexes are not relocated or duplicated. Proven direct discovery attaches only the scope metadata/registry locator. Existing legacy root-settings mapping remains in the 02D-B adapter, so no arbitrary sibling receives the root Wardrobe.
- Prepared logical scopes are not registered as installed physical mods, and do not create duplicate shared immutable records for themselves. Direct content-peer sharing is unchanged. Private snapshots remain isolated.
- No source INI, live buffer, detector threshold, engine formula, GUI layout or canonical geometry is changed. This patch does not attempt to merge manual assignments across a change of representation that alters logical body/draw identity.

## Validation

Apply after 02D-C and open normally (not Force Analyze). A body with previous data should log `[02E] Existing body settings, analysis and sidecars migrated; legacy cache retained.` Then a compatible snapshot should report `FULL HIT` / `CONTRACT HIT`. An incomplete snapshot remains a review snapshot, not a ready numerical context. Switch bodies, change one body's manual assignments, Save and Analyze, restart, and verify that the other body is unchanged. The next phases implement morphology-group settings and physical output coordination.

Tests: `python -m pytest -q tests/test_universal_body_cache_02e.py tests/test_body_activation_02dc.py tests/test_body_discovery_02c.py tests/test_body_input_02da.py tests/test_semantic_resources_02b.py tests/test_isolated_cache_060.py tests/test_atomic_publication_062.py`.

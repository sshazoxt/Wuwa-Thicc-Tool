# 02K-C — Extension-Independent Buffer Recognition

Base: 02J-I-H + 02K-A + 02K-B (the five 02K-B ZIP members were compared byte-for-byte with the working tree). Incremental overlay only. No commits or pushes.

## Purpose

Remove the extension-only filter from physical source buffer inventory, UID construction, resource candidate detection, production/research geometry dependencies, preparation and body output transaction watches. A `Buffer`, `StructuredBuffer`, `ByteAddressBuffer` or other recognized buffer declaration can refer to an `.ib`, another extension, or an extensionless file. Untyped resources may establish buffer intent by stride, supported index format, or vertex/index binding. Bound candidate streams and palette files are watched even for unresolved draws. Explicit non-buffer resources are excluded from the declaration inventory unless actually referenced as a geometry binding (which must still be validated). Undeclared/untyped `.buf` files retain historical treatment for compatibility; arbitrary unreferenced non-.buf files, ordinary texture files and shader source files are not automatically added.

## Identity and compatibility

`cache_storage.mod_identity` and `source_content_identity` use the same declaration inventory with their existing legacy fallback and manifest naming. No absolute path enters either UID. For unchanged file inventories and original bytes, the old manifest/hash remains unchanged. Newly discovered buffers necessarily change the UID; old records are not deleted or treated as proven equivalent. The existing G1 proof/migration rules remain authoritative. Physical locations and instance locks remain independent from UID.

The scanner follows enabled INIs and the 02K-A explicit-disabled-include rule; no render commands are executed. Files outside the source root are not added to the portable UID, but resolved external dependencies remain in the geometry watch set. Absent declared files remain subject to normal resource validation. The historical 02A proof key remains unchanged by default; private research keys retain strict INI hashing but now include current buffer dependencies. No automatic reanalysis is added to Morphology.

The direct reader still expects the conventional `Meshes/Position.buf` / `Vector.buf` pair. A resolved arbitrary-name body without that pair uses the existing canonical preparation path, not a new cache or geometry engine. Canonical workspace file names are intentionally unchanged. No changes to the numerical algorithms, skeleton/palette resolution, conditional semantics or output safety criteria.

## Changed files

- `wwmi_draw_resources.py`: common declaration and report-buffer inventory helpers.
- `wwmi_body_discovery.py`: shared 02K-A include policy and lightweight declaration inventory.
- `cache_storage.py`: use declared buffers in source/direct original-content UID manifests.
- `wwmi_multibuffer.py`: extension-independent candidate and dependency selection; strict research key includes current buffers; historical proof preserved.
- `wwmi_body_input.py`: watch resolved buffers and backups of any extension; choose existing canonical path if the direct pair is absent.
- `wwmi_body_output.py`: watch all report buffer dependencies and their backup paths before physical operations.
- `context_keys.py`, `morphology_context.py`: request current dependency inventory for strict research key.
- `tests/test_extension_independent_buffers_02kc.py`: eight regression cases.

## Evidence

Actual Hsin 여별 - Master slave archive (textures omitted by user):

| Metric | 02K-B | 02K-C |
|---|---:|---:|
| UID inventory files | 103 | 106 |
| Valid DrawIndexed | 260 | 260 |
| Ambiguous bindings | 400 | 400 |
| Unresolved bindings | 219 | 219 |

New UID members: `normal/meshes/promeiabody2a2a.ib` (6,346,572 bytes), `normal/meshes/promeiabodyba.ib` (10,739,568 bytes), `normal/meshes/r14hooddraws.ib` (406,368 bytes). Source UID on this supplied archive: 02K-B `bed6b2ebd3d3e2bc8ca98eac0280549db785171dae62ae84e802d5324cbc00fc`, 02K-C `b45f577216fdb00233c343c056515de6e88fa2f2cdc61a06141c179bc4ab3607`. The new files are actual geometric index resources. Neither INIs nor source buffers were edited.

Synthetic validation: ordinary UID byte-for-byte manifest equivalence, arbitrary names/no suffix, relocated source and semantic signature, changed index bytes invalidate source and semantic/research keys, historical proof unchanged, explicit texture exclusions, multiple explicit disabled includes, original backups, canonical preparation and cache for an arbitrary-name body. Python 3.10 syntax parsed for all changed Python files. Windows/Qt and full suite not executed. Conditional/native binding and bone namespace support remain 02K-D/E/F; Master slave remains correctly blocked from preparation rather than silently omitting draws.

Final combined focused suite (after all code changes): **95 passed, 10 subtests passed in 42.19 s**. The real archive was also copied to a different temporary location: its UID remained identical; flipping a single byte of `PromeiaBodyBA.ib` in that disposable copy changed the UID. The source archive was not modified.

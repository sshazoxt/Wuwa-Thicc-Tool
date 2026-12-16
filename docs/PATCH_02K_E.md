# 02K-E — Native & Replaced Geometry (diagnostic phase)

Incremental experimental overlay on 02K-D3. The user's experiment 106 returned 649 valid, 8 unreachable and 110/109 unresolved draws for Normal/Transform, respectively. No new production resolver, cache contract or engine changes. No commit/push.

## Method

Experiment 107 (`source_only`, no accepted context or engine required) takes the production discovery report and traces authored IA stream assignments (`ib`, `vb0`, `vb1`, `vb2`, `vb4`) and resource aliases through local calls and branch joins. Incoming stream provenance is distinct from missing, null, file-backed replacement and copied resources. The authored track records what is visible locally, and the strict track taints tracked bindings on uninspected runs, `checktextureoverride`, unknown commands, deferred binding commands or recursive calls. Branches are conservatively merged; no runtime shader or guard is executed. A range check compares the draw against the enclosing hook's explicit match range; this is corroborating evidence only, not validation of native index/vertex bytes. Even the `incoming_geometry_evidence` label describes static evidence, not a production exclusion certificate. Resource declarations and command names are never used to infer a native mesh merely because their names contain Native. This probe is not a general 3DMigoto interpreter: its scope is the unresolved DrawIndexed rows returned by D3, and it does not audit every possible implicit or shader-generated draw or other runtime effect.

## Results on the supplied archive (textures omitted)

| Measurement | Normal | Transform |
|---|---:|---:|
| Valid production rows | 649 | 649 |
| Proven unreachable (existing D1) | 8 | 8 |
| Unresolved audited | 110 | 109 |
| Component 0 | 1 | 1 |
| Component 1 | 1 | 1 |
| Component 2 | 102 | 102 |
| Component 5 | 6 | 5 |
| Authored incoming stream provenance | 110 | 109 |
| Match range contained | 110 | 109 |
| Runtime-unverified incoming candidates | 110 | 109 |
| Strict incoming evidence | 0 | 0 |

The local command sequences preserve or restore incoming streams for these draws. Nevertheless `checktextureoverride` and external `CustomShader\\WWMIv1\\SkeletonMerger` / `SkeletonRemapper` calls are not fully inspectable from the mod archive, and additional stage commands are not modeled. The strict track cannot certify the runtime origin. Native vertex and index data are not supplied. No draw was excluded, no canonical subset was promoted, and production preparation remains blocked. The 219 candidates are distinct from the 16 already-certified unreachable rows and from file-backed replacement draws with Native in their resource names. No palette verification is performed.

Local run elapsed 7.415 s (not a benchmark). All 126 extracted source file stamps unchanged; UID `b45f577216fdb00233c343c056515de6e88fa2f2cdc61a06141c179bc4ab3607` unchanged from D3. 97 focused tests passed (including 14 new cases for incoming streams, conditional restoration, mixed branches, external runs, checks, deferred writes, range evidence, explicit null, copy semantics and recursion). No full suite, Windows GUI or runtime capture. Production files are unchanged.

## Installation and experiment

Overlay on 02K-D3. Refresh Experiment Director and run `107_native_replaced_geometry.py` for the same mod. Results: `107_summary.json` and `107_draw_evidence.json` in the experiment output directory, never in the source. The latter records per-draw provenance alternatives and uncertainties. Console ends `[Experiment 107 - Native & Replaced Geometry Evidence] completed.` CLI optional: `python experiments/107_native_replaced_geometry.py MOD --output OUTPUT` with `thicc_tool` on PYTHONPATH. The production source hash and existing Preparation error should remain unchanged.

## Next stage

E1 should establish the scope of the actual installed WWMI external shader/override commands (and, where static evidence cannot establish the IA state, use explicit runtime evidence). Then design the neutral native-draw record and ensure it cannot become a writable buffer, contaminate anatomy or suppress unresolved replacements. If native geometry cannot be read offline, represent its absence explicitly. Do not declare complete anatomy, especially because Component 5 is involved. Only then promote a verified exclusion rule or partial-model contract, followed by F palette resolution and G full integration. No fixed component IDs, mod name or resource name exceptions.

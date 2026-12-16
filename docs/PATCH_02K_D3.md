# 02K-D3 — Per-Draw UV Production Integration

Incremental overlay on 02K-D2 (production base 02K-D1). The user's 105 log confirmed four runtime UV candidates per body, all verified, 649 diagnostic draws per body, ten physical blocks per body. This patch promotes the UV-only proof and its data representation to the production reader, not the incomplete anatomical subset. No engine formula, classifier, bone algorithm, source UID policy or source mod is edited. No commit/push.

## Production contract

- `wwmi_draw_resources`: isolate the non-UV tuple using the existing correlated branch resolver. Only accept explicit file-backed Position, Vector, Index and Blend with checked layouts, a unique non-UV tuple, and at least two explicit UV alternatives with finite and count-valid UV0. Full index validation remains mandatory. The same rule handles a conditional whose alternatives share exactly one non-UV tuple. In mixed geometry branches retain D's correlated alternatives; never invent a tuple or pick the active shader/toggle. Certified unreachable and unresolved rows remain in the report. The metadata `per_draw_uv` describes the data, not an execution bypass.
- `wwmi_draw_uv` / `wwmi_geometry`: validate and deduplicate physical UV0 streams, address them by canonical draw and physical block offset. Physical Position/Vector and index range allocations remain unchanged. Distinct static UV assignments on a shared block are valid; runtime selection remains explicitly unknown. When a single unambiguous stream per block can represent the old global UV array, preserve the old `TexCoord.buf` contract, including its historical absent-UV placeholder. Otherwise there is **no** global TexCoord or synthetic UV assignment: existing canonical input contains `uv_manifest.json` and `uv0_streams.npz` with relative resource names, draw addresses, layouts and UV0 hashes. No new independent cache, and no UV export destination in `Geometry.split`.
- `wwmi_canonical`, `wwmi_body_input`, `wwmi_multibuffer`: both canonical writers preserve the new contract. Private copies validate stream inventory, hashes, draw ranges and referenced physical vertex bounds. Ordinary canonical INIs retain their existing layout; only alternative UV models omit the fictitious global binding. Incomplete geometry and unverified bone namespaces still prevent safe preparation. Static distinct bindings and explicit conditional ambiguity cannot fall back to a conventional direct model.
- `wwmi_body_resources`, `wwmi_body_analysis`, `cache_storage`: include new canonical artifacts in existing stamp checks, validate and copy them in the existing prepared input, refresh when effective draw inventory changes, include UV manifest evidence in relocation comparison only for new models. UV source modifications invalidate the resolver inventory. No existing UID or cache deletion; source UID still uses the original physical content, not root location. Conventional canonical evidence format is unchanged. `source_versions` classifies the new reader dependency in Detection, not the deformation formula groups. Existing source/provenance hashes may change.
- `viewer3d`: use per-draw UV lookup for authored geometry; for a prepared input with the new contract, verify its scope/current stamps and recover the original source draw metadata. Unknown runtime UV/texture state remains solid rather than choosing a default. Static per-draw UVs use their correct physical addresses (including virtual subparts). The old direct Viewer fallback is retained for ordinary models. No runtime shader or UV state selector is added. The texture-binding resolver itself is not expanded in this patch.
- Historical experiments 104 and 105 explicitly suppress the new runtime promotion *inside the isolated diagnostic invocation* so their pre-D3 runtime evidence can still be reproduced. Their old assertions are updated to recognize D3 production acceptance. The new experiment 106 uses the production reader directly.

## Experiment 106

Refresh Experiment Director, run `106_per_draw_uv_production.py` with the source mod. `source_only`, read-only, no accepted context required. It inspects the valid subset only for diagnostic comparisons (retains the full production error), checks physical byte split, writes and rereads the new UV representation in an external temporary directory, verifies the runtime alternatives and the solid-rendering refusal, and checks source stamps and UID. Results in `106_summary.json`, outside the source. It ends with `[Experiment 106 - Per-Draw UV Production Integration] completed.`

Real archive results (textures intentionally absent):

| Measurement | Normal | Transform |
|---|---:|---:|
| Valid rows in production report | 649 | 649 |
| Unresolved | 110 | 109 |
| Unreachable | 8 | 8 |
| Ambiguous UV rows | 0 | 0 |
| Diagnostic physical blocks | 10 | 10 |
| Diagnostic vertices | 2,154,698 | 2,152,341 |
| Diagnostic indices | 6,240,120 | 6,234,123 |
| UV streams | 7 | 7 |
| Runtime UV alternatives round-tripped and refused for implicit rendering | 4 | 4 |
| Physical split files identical to original | 17 | 17 |
| Global bone references verified | 0 | 0 |

Local elapsed 13.684 s; not a benchmark. Source stamps unchanged for all 126 extracted files. UID `b45f577216fdb00233c343c056515de6e88fa2f2cdc61a06141c179bc4ab3607`, identical to D1/D2. No production prepared body or accepted anatomy generated for the incomplete Master slave source. Normal still has 759 geometric rows including unresolved, Transform 758. `Preparation` remains blocked as intended.

## Validation scope

101 focused tests passed, including 9 new production tests (parametrized cases included), historical 104/105 diagnostics, DXGI, conditionals, explicit includes, arbitrary buffer extensions, discovery, canonical input and mocked Viewer/texture handling. New tests cover stable and runtime UV-only alternatives, same-block static UVs, private round-trip and invalidation, corruption and non-UV uncertainty, prepared cache reuse and source UV change, and Viewer refusal on a real prepared synthetic input. An earlier broader run including additional architectural G1/H tests reached 84 test progress dots without visible failure, but timed out before a summary: do not claim it passed. No full suite, Windows Qt/PyVista rendering or real textured Master slave run. No Morphology operation over incomplete anatomy. Future 02K-E must investigate 219 unresolved native/replaced draws, F must validate palettes and G must validate full canonical input and downstream output. Physical byte round-trip of the original is not proof that future deformed shared-resource writes are compatible.

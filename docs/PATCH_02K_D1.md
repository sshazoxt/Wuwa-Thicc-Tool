# 02K-D1 — Conditional Reachability & Runtime UV Evidence

Incremental overlay on 02K-D (all nine D archive members matched before editing). Close Thicc Tool, extract at project root, keep caches/history/backups. No commit/push. No original mod writes, no engine/classifier/formula/UID changes, no new cache or persistent schema. Existing preparation compares the conditional draw inventory, including the new reachability evidence when present.

## Production change: reachability, not an ambiguity bypass

A failed conditional binding search alone is NOT proof that the source draw is unreachable. Only an authored non-commented ambiguous draw with contradictory binding guards and an additional independent local certificate can be excluded from numerical allocation. The certificate uses positive tests in the same command-list invocation and scalar epoch, on the supported stable variables, with equality/inequality against exactly representable integer literals and boolean conjunction/disjunction. Calls, scalar assignments, other runtime operations and draws introduce conservative barriers. Alternative branches restore their entry epoch; joins invalidate the epoch if any alternative could have changed it. No proof across calls, mutable/unsupported conditions, floating point ordering or unknown commands. Hidden/commented authored draws do not receive this certificate. No general dead-code or runtime interpreter claim. Unproved contradictions remain blocking. The original report retains the record, source address, resource candidates, `validation=unreachable` and signed-guard evidence; the body inventory retains a separate `unreachable_draws` list. The numerical layout, names and validation use the common reachable inventory; original naming reservations are preserved. These records are not allocated as geometry, and they cannot reenter via the legacy direct fallback. Declared source buffers remain dependencies and part of the existing UID rules. No source conditions or DrawIndexed commands are modified.

## Experiment 104 (source only)

`104_conditional_reachability_uv.py`: select source mod in Experiment Director, refresh and Run selected. CLI with `thicc_tool` on PYTHONPATH: `python experiments/104_conditional_reachability_uv.py "path/to/mod" --output "outside/source"`. JSON in `104_conditional_reachability_uv`. Completion marker includes 104 and name. Temporarily observes the existing correlated resolver in the isolated experiment process; queries non-UV bindings separately and checks the candidate UV stream declarations, full index ranges/references, position/vector sizes, blend byte sizes, UV stride/count/finite UV0, and UV0 hashes and differences. This is only an upper bound on possible UV streams, not a runtime state proof. No UV stream is selected in production, no duplicated canonical positions, no bone palette certification. Experiment 103 is retained, with separate unreachable and pending counters.

## Real supplied mod, without textures

| Expanded rows | D Normal | D1 Normal | D Transform | D1 Transform |
|---|---:|---:|---:|---:|
| Index-valid | 645 | 645 | 645 | 645 |
| Ambiguous | 12 | 4 | 12 | 4 |
| Certified unreachable | 0 | 8 | 0 | 8 |
| Unresolved | 110 | 110 | 109 | 109 |
| Authored/expanded report total | 767 | 767 | 766 | 766 |
| Body inventory elements | 767 | 759 | 766 | 758 |

Both real experiment runs completed: 104 5.245 s, 103 5.143 s locally (not a benchmark). All eight remaining dynamic draws have a non-UV candidate with valid index references and two size-valid, finite, distinct UV0 streams. The two UV streams differ in every one of 18,874 vertices (including 7,232 or 4,410 unique referenced vertices, depending on the draw). The source mod uses a runtime `$diffuse_slot` selected by shader/texture state; the canonical adapter currently enforces one UV stream per physical Position/Vector pair. Do not choose one, merge UV values or duplicate physical geometry. Per-draw UV representation and downstream texture/surface consumers need a separate investigation before a production resolution. The 219 original unresolved rows remain for 02K-E native/replaced classification. Prepare still fails explicitly, so no Detection or morphology was run on this incomplete mod.

Shared physical buffers: 13. UID `b45f577216fdb00233c343c056515de6e88fa2f2cdc61a06141c179bc4ab3607` unchanged from D. SHA-256 of all 111 source files unchanged across experiments. Synthetic tests cover certificate allocation, inventory retention, hidden/mutable/cross-call and unknown-command cases, branch epochs, non-discrete predicates, no direct fallback, valid and invalid UV candidates, and non-UV ambiguity. Existing D contradiction regression updated to require certificate retention and rejection of an empty canonical body. Combined final focused suite: 89 passed, 7 subtests passed in 18.23 s; 18 new parameterized cases. Python 3.10 grammar check and ZIP integrity checked. Full suite and Windows/Qt not run.

Next: D2 investigation of per-draw UV streams (including texture/viewer and detection consumers) before E/F/G; no unsupported draw bypass.

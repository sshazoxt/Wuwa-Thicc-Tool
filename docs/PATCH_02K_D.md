# 02K-D — Conditional Resource Bindings

Base: 02K-C over 02K-B/A and 02J-I-H. All ten members of the delivered 02K-C ZIP matched the working tree before this task. Incremental overlay; no commits/pushes. Extract with Thicc Tool closed. Keep all caches, backups and histories.

## Experiment first (103)

The existing Experiment Director source-only workflow is used. `experiments/103_conditional_resource_bindings.py` reads the original source without requesting prior anatomy, writes its report outside the mod, and emits an explicit completion marker and elapsed time. Select the source, refresh Experiments and Run selected; CLI from the project directory: `python experiments/103_conditional_resource_bindings.py "path/to/mod" --output "path/outside/mod"` with `thicc_tool` on PYTHONPATH. The output subdirectory is `103_conditional_bindings`; per-body JSON contains the authored draw addresses, guards, resources, and validation evidence. `103_summary.json` reports authored counts separately from expanded row counts. The script diagnoses the currently installed resolver; it does not run two independent production readers.

The candidate resolver was developed in a temporary module outside the production tree and exercised on the provided Master slave archive with the production discovery adapter before promotion. A first single-scalar proof recovered 78 authored ambiguous draws per body (198 output rows). Extending the proof to combined stable scalar predicates recovered 188 per body. The final production run reproduced this result (5.258 s locally, not a benchmark).

## Implementation

One existing INI traversal now retains branch-correlated bindings for the streams consumed by the canonical geometry adapter: IB, VB0, VB1, VB2, VB4. A transitive alias dependency inventory traces their assignments through local CommandLists and ref/copy. The original union remains for shader/texture slots and skeleton evidence. A branch decision DAG preserves correlation within IF/ELIF/ELSE, including implicit fallback, and a bounded scalar proof checks cross-branch compatibility. Supported expressions compare stable variables with finite numeric literals or use their truth values, conjunction/disjunction, and unambiguous negation; the proof partitions numeric intervals and evaluates them using the existing restricted scalar evaluator. No eval, shader execution, hardcoded mod names, sampled current toggle configuration or Cartesian product of independent resource unions is used. Runtime mutations, unresolved namespace aliases, unsupported conditions and proof limits leave the authored draw unresolved; existing opaque active guards are preserved and not used to exclude variants. Unknown runtime commands remain outside this static model. The proof is not a complete WWMI runtime interpreter.

Every resolved tuple keeps its source draw, count, index offset, base vertex, visibility and applicable guards. Distinct alternatives have deterministic readable resource-binding labels in their canonical names. All alternatives undergo the existing index-range/vertex checks; invalid and unbound alternatives are retained. Contradictory authored draws are retained, not deleted. Texture-only alternatives do not multiply canonical geometry. The guard proof uses bounded path search (256 result paths; 4096 partial evaluations per connected scalar group), fails closed when exhausted, and does not modify INIs.

Existing canonical readers/writers and physical split validation are reused. Conditional streams use the existing prepared-body input adapter instead of the legacy direct fallback; a lexical candidate predicate admits cases that only change Vector/UV/Blend or aliases, rather than only Position/Index. Known ambiguous conditional streams cannot bypass preparation by selecting the conventional root fallback. Existing nonconditional direct route and source schemas remain. The preparation cache compares the actual conditional draw inventory when present; it reuses identical prepared metadata and rebuilds only when that inventory differs. No new cache or persistent schema, no global preparation revision bump, no change to UID or G1 migration. Semantic geometry keys already include draw identities, guards and bindings; new compatible layouts therefore use the existing validation contract. Source-inventory compatibility hashes can change as designed. No morphology/classifier formulas, GUI, output algorithms, worker separation, texture resolution or bone palette changes.

## Actual Master slave results

The source mod was extracted without textures (as supplied). Original INIs and buffers were not written. Source UID still `b45f577216fdb00233c343c056515de6e88fa2f2cdc61a06141c179bc4ab3607`, identical to 02K-C.

| Metric | Normal before | Normal after | Transform before | Transform after |
|---|---:|---:|---:|---:|
| Authored draws with valid index bindings | 130 | 318 | 130 | 318 |
| Authored ambiguous draws | 200 | 12 | 200 | 12 |
| Authored unresolved draws | 110 | 110 | 109 | 109 |
| Authored total | 440 | 440 | 439 | 439 |
| Expanded valid index rows | 130 | 645 | 130 | 645 |
| Expanded total rows | 440 | 767 | 439 | 766 |

Per body, 188 resolved authored conditionals expand to 515 valid rows (some have only one feasible binding). Of the 12 still ambiguous, four have conditional UV dependent on a scalar written in runtime code; eight contain contradictory stable authored guards (nested condition requires the same toggle to be both zero and nonzero). These are evidence, not permission to delete their lines or assume native geometry. 110/109 original unresolved draws remain for native/runtime analysis. Neither body can yet pass Prepare; no Detection or deformation is run on this incomplete inventory. Full geometry readiness also requires the existing Vector/UV/Blend and skeleton compatibility checks. The index-valid rows are not a claim of canonical anatomy or texture correctness. Shared positions with differing Vector/UV/Blend or palette combinations may require further input-adapter investigation; the existing split/conflict checks are not weakened. Follow-up experiments should resolve runtime scalar evolution and native draws (02K-D continuation / 02K-E), then bone palettes (02K-F) and integrated canonical support (02K-G). Do not simply omit these draws.

## Files

- `thicc_tool/wwmi_draw_resources.py`: conditional binding trace, bounded guard proof, admission helper and diagnostics.
- `thicc_tool/wwmi_geometry.py`: distinct canonical variant labels.
- `thicc_tool/wwmi_multibuffer.py`: preliminary conditional stream candidate detection.
- `thicc_tool/wwmi_body_input.py`: existing canonical route for conditional layouts.
- `thicc_tool/wwmi_body_resources.py`: no conventional fallback for known conditional ambiguity.
- `thicc_tool/wwmi_body_analysis.py`: compare actual conditional inventory before reusing prepared input.
- `experiments/103_conditional_resource_bindings.py`, `tests/test_conditional_bindings_02kd.py`, this document.

## Automated validation

15 new cases: correlated joint assignments, distinct calls and ref/copy aliases, nested and compound scalar guards, implicit fallback, active guard narrowing, constant guards, mutable and unsupported guards, contradictory guards, invalid/unbound alternatives, vector-only variant routing, conventional fallback prevention, physical split conflicts, semantic key relocation and guard change, texture-only branches, prepared cache reuse/refresh and safe negation. Cases combine several checks. Final combined focused suite after all changes: **100 passed, 19 subtests passed in 37.28 s**. Python 3.10 grammar validation passed for all eight changed/new Python files. Full suite and Windows/Qt not run.

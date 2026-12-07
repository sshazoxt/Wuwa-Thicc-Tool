# Thicc Tool WWMI — Project Agent Instructions

## 1. Purpose and source of truth
Thicc Tool is a general-purpose morphological modification tool for WWMI mods. Prioritize universal compatibility, reliable anatomy, natural continuous deformation, independent controls, efficient reuse and maintainability. Do not optimize exclusively for individual characters or mods.

Read relevant documentation in `docs` and trace current production code before editing. The repository describes current implementation, not necessarily intended architecture. Treat documentation, code, user decisions and verified experimental results as distinct evidence. Report discrepancies rather than assuming existing bypasses are intentional. Do not revive archived approaches without approval.

## 2. Mandatory architecture: format-independent downstream systems
Monobuffer, multibuffer and future formats differ in physical resource organization, not in downstream responsibilities. Preserve a single universal workflow.

- Resource input adapters read, resolve and normalize geometry and dependencies; preserve stable source identity and reversible physical-resource mappings.
- Anatomical detection prepares geometry and anatomical context for downstream consumers. It must not perform deformation or orchestrate Preview/Apply.
- Wardrobe, Viewer, Morphology, Preview, Apply, Live Preview, Configuration History and Manage Buffers/Morphological Library consume common internal contracts. Do not make them branch on physical source format merely to support a new format.
- Reuse existing analysis, context, cache, generation, validation, history and export orchestration. Do not introduce parallel versions of these responsibilities or disable existing features as a compatibility shortcut.
- Output adapters translate canonical results to the physical destination buffers, preserving resource mapping, backups, validation and rollback. They must not invoke deformation merely to export an already generated result.
- Keep format-specific behavior at input/output boundaries. If the shared contract is insufficient, investigate a backward-compatible extension; obtain approval for significant contract or persistent-format changes.
- When format support introduces regressions, trace the complete lifecycle and identify bypasses before proposing fixes. Prefer restoring the common path over adding compensating branches.

A new format is not fully supported until it inherits all applicable existing downstream capabilities. A successful Analyze or Apply alone is insufficient.

## 3. Scope and production preservation
- Preserve ADS, Legacy and existing production engines, formulas, GUI behavior, terminology and console output unless explicitly requested otherwise.
- A detector or resource compatibility task does not authorize changes to morphological algorithms, Preview/Apply semantics, library behavior or unrelated code.
- If prior format-specific changes already violate these boundaries, explain where they occur. With explicit authorization, remove those deviations to restore the original common workflow, including edits in orchestration files if necessary. This is not permission to redesign Morphology.
- Respect user-imposed file/subsystem restrictions. If a fix cannot satisfy them, show the concrete dependency and request only the minimum necessary exception. Do not keep proposing a rejected workaround.
- Do not use character names, mod names, hashes, fixed vertex counts or fixed anatomical measurements as hardcoded general detection criteria. Derive references from actual geometry and evidence; support different and extreme stylized proportions.

## 4. Anatomy and Wardrobe
- Keep anatomical coverage, surface classification and geometry grouping distinct. Do not assume each component contains a complete body or that clothing is sufficient anatomical evidence.
- Respect complementary/alternative geometry, resource mappings and bone namespaces; never merge unrelated bone IDs without verified correspondence.
- Components 0, 1 and 2 remain excluded from automatic anatomical classification unless explicitly changed by the user.
- Preserve manual Wardrobe assignments and saved configurations; do not silently replace valid manual decisions or require repeated configuration.
- Distinguish visual visibility from anatomical participation. Preserve Show/Hide and unrelated INI behavior.
- The resulting context must satisfy the existing consumers' requirements, including landmarks, references, mappings and geometry needed for deformation and viewing. Verify contract compatibility, not merely successful detector execution.

## 5. Cache and context
- Inspect existing cache lifecycle, keys, payloads, dependencies and invalidation before modifying it. Reuse existing managers and persistence; one authoritative mechanism per cached responsibility.
- Keep anatomical analysis cache distinct from morphological result/generation cache. Do not add morphology settings to anatomical dependencies unless genuinely required.
- Use stable source identity, not temporary workspace paths. Include relevant physical resource dependencies through shared validation for all formats.
- Preserve valid manually corrected anatomy. Do not invalidate valid anatomical results merely because detection code or application version changed; invalidate when required inputs change or the context cannot satisfy the required contract. Evaluate compatibility/migration before discarding historical data.
- Do not invalidate on unrelated INI edits. Identify dependencies relevant to each responsibility. Do not overwrite valid data with failed or incomplete results.
- Analyze reuses valid cached results. Force Analyze explicitly bypasses or refreshes relevant analytical cache per existing semantics. Do not silently force ordinary Analyze.
- Logs must distinguish actual cache hits and recalculation; display recognizable mod names rather than internal hashes except in requested diagnostics.

## 6. Morphology, Preview, Apply and library
- Keep regional controls independent where appropriate, preserve advanced controls and anatomical continuity. Avoid unwanted valleys, spikes, corners and abrupt curvature changes; do not silently clamp or regularize away the requested shape. Formula changes require relevant experimental/visual evidence and authorization.
- Preserve the common generation lookup, registration, storage and restoration lifecycle. Use existing session and persistent result mechanisms rather than format-specific caches.
- Preview must be non-destructive. Apply must reuse a compatible completed generation without running the deformation engine again. If no compatible result exists, calculate once then install. Preserve any export-only steps needed for correctness.
- Validate source geometry, anatomical assignments, settings, engine mode/version as applicable and relevant dependencies before reuse. Do not reuse stale, incomplete or incompatible results.
- Preserve Live Preview, Configuration History, Manage Buffers, library compatibility, backups and rollback. Do not block these features merely because resources are physically distributed across multiple buffers.
- If the library's existing storage contract cannot represent a new format, investigate canonical representation and adapter mappings first. Any necessary persistent-format extension requires approval and backward compatibility for existing generations.

## 7. Experiments and evidence
Use the existing experiment framework for uncertain algorithms, recognition, diagnostics and performance investigations. Read its documentation before creating scripts; do not create a second framework.
- Keep experiments isolated from production using existing private snapshots where appropriate. Use saved settings and manual Wardrobe assignments when relevant. Do not edit live mods merely to test a hypothesis.
- Follow consecutive experiment numbering and conventions. Each experiment must end with an unambiguous number/name completion message; provide reproducible diagnostics and execution times.
- Do not promote experiments into production without authorization. Do not repeatedly patch production from speculative diagnoses.
- For investigations: trace the code and dependencies, reproduce or gather evidence, establish root cause, identify reusable implementations, test hypotheses, present the proposed integration, then implement only when authorized.
- Generate useful visual diagnostics in existing experiment output locations when appropriate: anatomy/landmarks, bone influences, cross-sections, displacement fields, ADS curves, component relationships, before/after geometry and benchmarks. Prefer available libraries and do not alter production to generate reports.

## 8. Regression and architecture acceptance
Test relevant monobuffer and multibuffer paths, automatic and manual assignments, varying geometry and proportions. Use available representative mods (historically Suoming variants, Hsin, Iuno, Rover and Lynae) without hardcoding identities into production.

For resource-format or cache integration changes, verify as applicable:
- Common context consumers receive valid compatible data; original resource mappings remain reversible.
- Repeated Analyze hits valid cache; Force Analyze and relevant dependency changes invalidate correctly; unrelated changes do not.
- With no compatible generation, Apply alone invokes deformation once; Preview followed by Apply with unchanged inputs invokes it only once in total. Changed relevant settings prevent stale reuse. Applying an already compatible generation invokes no deformation, apart from necessary export-only processing.
- History/library operations and Live Preview retain their applicable capabilities; installed buffers match expected outputs, with backups and rollback intact. Use snapshots or safe simulations for installation tests unless real installation is authorized.
- Existing monobuffer behavior, unrelated GUI/Wardrobe functionality and engine formulas remain intact. Inspect the actual diff for new format-specific downstream branches, duplicate caches and bypasses. Passing one mod's test is not sufficient.

Measure cold/warm performance under comparable conditions; profile actual bottlenecks, avoid redundant geometry loading/serialization/context generation, maintain GUI responsiveness and do not sacrifice correctness for speed.

## 9. GUI and reporting
Preserve approved layout, controls and behavior (Wardrobe, Morphology, Measurements and viewer). Do not rename or reorganize controls or expose meaningless internal identifiers. Maintain useful console diagnostics and responsiveness.

Before nontrivial production changes, report root cause, affected flow, existing functions reused, proposed correction and regression risks. Continue independently within authorization; communicate meaningful results and accept redirection. At completion report actual files changed, reused systems, tests and timings, remaining limitations and unrelated systems preserved. Verify changes were applied to the local repository, not merely prepared in a patch. Follow global local-editing and permission rules.

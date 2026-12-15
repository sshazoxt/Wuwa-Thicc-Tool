# 02J-I-C — Independent Body Presentation & Viewer Dispatch

Base: **02J-I-B**, applied on top of H, I-A and I-A1. Incremental archive; replace the listed files. No cache deletion, forced Analyze, schema migration, changes to detection algorithms, morphology engines, physical resource handling or rendering algorithms.

## Presentation boundaries

- `_morph_body_changed` loads the already accepted body through the B contract. It adopts the neutral active body identity and context, loads Morphology settings, synchronizes output eligibility and requests Current/Full Body. It no longer calls `_present_body_analysis`, changes the Wardrobe selector, writes Wardrobe measurements, constructs rows or allocates island widgets. The existing historical log delimiters and fallback continuation remain intact.
- `_adopt_body_context` resets the active model and transient preview/view data; `_load_morphology_context` owns sliders, profiles, group settings and the existing controls. Explicit Analyze completion still calls `_present_body_analysis`, which coordinates adoption and the existing Wardrobe presentation.
- `_present_wardrobe_context` is the Wardrobe-only presentation of an existing analysis. The panel's Qt Show event calls `_ensure_wardrobe_presentation`; the identity of the presented context prevents repeated presentation of that same context. It does not analyze, load sliders, stop live computations or rebuild the viewer. Explicit menu Show/Hide also ensures the matching presentation before it reads selection. Pending role/anatomy edits retain the existing safety semantics; the Morphology selector cannot discard an unsaved manual Wardrobe assignment. One neutral active body pointer is still shared, as in B; separate persistent selections for the two pages are not introduced.
- `show_full_body` dispatches directly to `_render_view` with the Full Body sentinel. The interactive View button is an adapter for Wardrobe selection; the actual render method does not read the Wardrobe table or its virtual row metadata. `viewer_request.virtual_part_maps` derives geometry selection metadata from the result's subpart data; viewer-only hidden islands continue to be honored. Original, Current, Preview, Comparison, Displacement, wireframe and existing PyVista/VTK rendering and cache mechanisms are unchanged.
- Body labels for both selectors, logs and fallback come from the common inventory, not the other selector. Existing labels for duplicate INIs and unresolved resources are preserved.
- Coordinated Preview/Apply no longer calls `write_cfg` to walk the Wardrobe table. The accepted-context worker still validates anatomy and physical inputs. The Wardrobe owner captures pending measurement data on edit (with the original tolerance and invalid-input error); coordinated output compares that data against saved overrides if present. Restore does not inspect anatomy/measurement drafts. Explicit config collection for Analyze or experiments uses the accepted data when Wardrobe has not yet presented the current body, avoiding stale rows from the previous body.

Expected successful selector message:

```
[Patch 02J-I-C] Morphology presentation completed | accepted context + viewer; Wardrobe untouched.
```

`[Patch 073] Lazy Wardrobe completed` should not appear on the Morphology body switch, Preview, Apply or Restore path; it is expected on explicit Analyze and on opening Wardrobe for a body not yet presented. Historical cached diagnostic content remains historical.

## Verification

- Reconstructed base verified against all 34 unique files in the supplied A, A1 and B overlay archives (latest overlay wins): no mismatches.
- Python 3.13.5, NumPy/SciPy local test environment. Compilation of changed production files passed.
- Selected regression suite: 43 passed, 17 subtests passed, 8 warnings. Eight new tests in `test_architecture_02ji_c.py` cover neutral adoption, lazy Wardrobe presentation, explicit Analyze, body label/virtual visibility resolution, stale-widget-free settings collection, pending measurements and dependency inspection. Updated earlier regression mocks to check the new dispatch boundary and explicitly forbid Wardrobe calls from the selector and fallback.
- Full B baseline: 299 passed, 27 failed, 150 subtests passed, 8 warnings. Full C: 305 passed, 27 failed, 157 subtests passed, 8 warnings (pytest counts tests/subtests separately). Same 14 failing test identities, including failures counted as subtests; no new failures.
- `source_versions.inventory` comparison B/C: only `application_hash` changes. Detection, classification, anatomy, measurements, analysis, ADS, Legacy, postprocessing and export hashes are identical. Changed production files are only `thicc_tool_gui.pyw` and `viewer_request.py`.
- No interactive Windows/PySide6/PyVista session or HSin physical buffers available here. GUI callbacks are tested with mocks and AST inspection; actual Show event and render behavior still require user validation. The user log from B confirms the previous state switch used the accepted cache, yet still constructed 102 Wardrobe rows; C removes that route. There is no measured real-world C speedup yet.

## Test on the installed project

1. Start HSin and allow normal cached Analyze; Wardrobe should display normally.
2. Enter Morphology, switch Normal / Ultimate / Normal without opening Wardrobe. Verify the 02J-I-C message, no new Lazy Wardrobe completion, correct sliders and Full Body for each state.
3. Preview, Apply and Restore, including changing state after Preview. Compare Current / Original / Comparison / Displacement. Verify the accepted context and output grouping remain valid.
4. Open Wardrobe explicitly after switching in Morphology: verify the correct state selector, labels, roles, measurements, island expansion, virtual visibility and part picking. Return to Morphology and confirm sliders/preview remain intact. Verify Save and analyze still operates explicitly.
5. Check a conventional monobuffer mod; ensure previously supported behavior is unchanged.

## Remaining architecture work

This completes the planned presentation separation stage, not complete subsystem isolation. `thicc_edit.run`, the worker, some GUI controller/orchestration responsibilities (including a shared active pointer and live-preview lifecycle), producer publication and source/generation key independence are still pending. Existing restrictions on unavailable prepared-body features are unchanged. No remote commit or push made.

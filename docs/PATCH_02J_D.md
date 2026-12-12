# 02J-D — Smart Physical Restore

Base: latest supplied codex-review archive plus 02J-C and 02D-D. Only the multicuerpo Restore branch of `wwmi_body_output.py` changes. Preview/Apply, detection, cache contract, GUI, ordinary single-body Restore and physical installer remain unchanged.

## Behavior

Resolve the existing physical group once. Deduplicate physical paths as before. Before any write, classify every resource:

- Existing regular `.orig`: use the existing transactional installer (size and source verification, locks, staging and rollback). Already identical bytes need no write.
- Missing `.orig`: omit only if an existing prepared body marker has the same source/body identity and exact physical layout, its canonical files still match recorded stamps, the marker explicitly records absent backup and an unchanged live source stamp, and the current bytes exactly equal the canonical original slice. Check every available relevant snapshot; known prior backup or conflicting baseline evidence blocks the operation.
- Missing original evidence, changed live bytes, previously recorded backup now missing, changed canonical snapshot, invalid backup: fail before writing any physical buffer. Do not create `.orig`, adopt live bytes as a new original, or prepare fresh geometry to decide whether the buffer is safe to skip.

All source stamps (including skipped files and missing backup paths) remain in the installer watch set. No-op Restore checks all source stamps and performs no installation or post-write refresh. Real writes retain the existing post-transaction refresh. Completion log reports backup count, verified skips, actual writes and elapsed time. No new persistent cache or backup format.

## Limits

Prepared canonical bytes establish the recorded baseline, not the historical pristine status of files before Thicc Tool first saw them. If all earlier original evidence was lost and the mod was subsequently re-prepared from modified live bytes, the existing metadata cannot establish the missing history. This patch does not reconstruct lost original backups. It fails closed when recorded evidence is absent or inconsistent; it does not claim that every missing backup can be skipped. The original HSin files were not supplied, so the actual Catalog12 resource and Windows timing must be tested in the user's installation. Do not Force Analyze to work around missing original evidence.

## Tests

`python -m pytest -q tests/test_smart_restore_02jd.py tests/test_body_output_02j.py tests/test_unified_body_02jc.py tests/test_morphology_body_selection_02dd.py`

32 passed (5 subtests also passed). Seven new tests: mixed physical backups including shared and exclusive states, no-op, changed live resource, recorded backup lost, missing canonical snapshot, changed canonical evidence, concurrent source mutation. Existing ADS tests emit NumPy trapz deprecation warnings.

# Patch 02C — Universal body discovery and physical resource groups

Base: supplied `Wuwa-Thicc-Tool-codex-review.zip`, archive commit
`73277bebd39337793adbe165c385e1f4f4f10d09`, including experiments 101/102,
source-only execution and recursive Mod Library admission.

## Scope

This is the first integration step, before detection. `wwmi_body_discovery`
owns recursive discovery and the independent candidate inventory promoted from
experiment 101. The experiment now calls this module, then performs its
existing canonical export and round-trip checks. Mod Library uses the same INI
traversal while retaining lightweight admission. No new persistent cache,
numerical anatomy algorithm, deformation algorithm or physical writer is added.
The existing production Analyze/Preview/Apply route remains unchanged, including
its existing limitations for multi-body roots. This is not full multi-body
support and does not enable deformation of newly discovered bodies yet.

## Contract

```python
from wwmi_body_discovery import discover_bodies
inventory, reports = discover_bodies(mod_root, validate=True)
```

- `inventory` is JSON-compatible. `reports` contains resolved source reports
  for existing geometry readers, not serialized numerical geometry or context.
- Each candidate has a stable logical `body_key` based on the relative entry
  INI, namespace and component override hash. The `body_001` style ID remains
  only for compatibility with experimental reports. Identical object hashes in
  independent INIs are not merged. A changed logical source path can change the
  identity; content changes are a separate concern for future cache validation.
- Resolved records preserve draw names, authored source file and line, ranges,
  bindings, conditions and visibility. Hidden, unresolved and failed draw
  records returned by the resolver are retained, rather than filtered by
  anatomical classification. Includes and auxiliary INIs are tracked.
- `physical_buffer_owners` and `shared_physical_buffers` describe writable
  Position/Vector destinations by resolved paths (including conservative
  candidate bindings on invalid draws). Index, blend and textures do not link
  morphology settings merely because they are shared. A graph of connected
  bodies produces `morphology_groups`; singleton bodies use the same structure.
  Groups carry stable member-based keys. These are dependency groups, not
  anatomical mergers or proof of equal deformations.
- The inventory is read-only. `validate=False` avoids reading index bytes but
  checks ranges and sizes; `validate=True` also verifies index references.
  Numeric UV/weight/palette validation remains with the existing geometry loader.
- Duplicate Constants/Present control sections follow the tested experiment
  policy. Conflicting resource declarations and unsupported entry structures are
  reported, not silently merged. `inventory_complete` means no reported
  structural errors under the supported offline resolver; it is not proof of
  runtime coverage. External shaders and dynamic bindings are not executed.
  Physical aliases through distinct hardlink names are not specially identified.
  Namespace default conflicts are reported and need validation before use.

## Tests

- Seven new synthetic tests: ordinary-reader equivalence and read-only behavior,
  stable keys across relocation and new siblings, transitive sharing, auxiliary
  and disabled files, repeated control sections/includes, hidden components,
  same-INI distinct object hashes, invalid candidates retaining ownership,
  and conflicting resource declarations.
- Existing Mod Library and 02B resource tests plus new tests: 19 passed.
- Full suite on the supplied source in Linux/Python 3.13.5:
  base 192 passed, 26 failed, 129 subtests passed;
  patched 199 passed, same 26 failed, 129 subtests passed.
  Failed test identities were compared, not just the count.
- Structural discovery tested against nine supplied archives (21 candidates,
  751 draws, no reported structural issues); Hsin v1 has 54 shared Position/Vector
  destinations and a linked two-member group. Its BlendRemapForward.buf could
  not be extracted by local libarchive, so Hsin v1 is a structural-only test.
- Old/new experiment 101 comparison on the other eight archives: 19 candidates,
  identical draw records, ranges, default states and input status; 119 generated
  canonical INI/buffer files matched SHA-256 byte for byte. This is not a full
  rerun of experiment 102, a Windows GUI test, or proof of universal runtime
  compatibility.

## Next integration steps

02D: feed selected body through the existing canonical/direct input adapters and
existing detectors. Preserve original semantic draw labels separately from
source addresses; never merge local bone namespaces. 02E: extend the existing
cache contract with body-scoped data and compatible migration for ordinary
single-body mods. Wardrobe must enumerate all discovered elements regardless of
roles/context readiness, then Save - Analyze the selected body. Morphology must
show only valid contexts and share one complete settings record per linked
resource group. Apply must validate every linked context and coordinate shared
output bytes transactionally; equal slider values do not prove equal output.

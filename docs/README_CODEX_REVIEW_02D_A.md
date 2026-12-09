# 02D-A — Body-scoped detector input

Base: 02C applied on archive commit 73277bebd39337793adbe165c385e1f4f4f10d09.

This is the input-adapter portion of 02D, not the complete production integration.
It does not change Analyze, the GUI, persistent cache, or the detector algorithms.

## Shared implementation

`wwmi_body_input.export_body(root, body, report, destination, evidence=False)`
uses the exact canonical serialization from experiment 101, with validated
DrawIndexed round-trip, bone namespace/weight round-trip and source stamps during
preparation. It retains the original inventory, names and source addresses.
An unsafe/unverified namespace must not become an admissible detector input.
Experiment 101 now calls this implementation, requesting the optional diagnostic
NPZ. Experiment 102 calls `copy_canonical_input` to isolate the same canonical
files before invoking the existing production detector dispatcher.

`body_input(root, inventory, reports, body_key, workspace=None, allow_direct=True)`
is a context manager for the future production coordinator. It requires a fresh
inventory from `discover_bodies`, chooses the selected stable body key, and yields
`(model_path, body_metadata, route)`. An unambiguous root-level input matching the
existing reader is returned directly; otherwise it creates a disposable canonical
model outside the source folder. Temporary paths must never be used as persistent
body identities. The model is marked private and removed when the context exits.
No source mod is changed by input preparation. The direct route delegates the
usual analysis/cache behavior to the caller.

A failed preparation is not permission to remove the body or its draws from the
inventory; it is a separate readiness status. The coordinator must keep those
records visible and allow manual assignments in future patches.

## Deferred integration

02D-B/02E must connect this adapter to the actual Analyze lifecycle and stable
per-body storage, including context ownership and migration. Neither the current
Analyze nor Library Analysis selects multiple bodies yet. The selector, manual
Wardrobe assignments, shared-resource coordination and physical output are later
phases. No attempt is made here to publish the context under the source mod's old
single-body identity or to deform/write a complex mod through a disposable input.

The adapter is not a morphology algorithm. Its bytes are validated before the
existing readers consume them; its addition is excluded from common engine-code
hashes in `source_versions.py`. The application hash still changes normally.

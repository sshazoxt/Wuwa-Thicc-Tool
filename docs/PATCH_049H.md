# 049H — Historical Generation Selector

Requires 049G. Close the application and extract the ZIP at the repository root, replacing the two included Python files. Do not remove cache/. No migration script required.

## Behavior

The 049G exact-match path remains first. On a miss, look for complete verified older-engine generations whose original Position/Vector hashes, INI and structural buffers, effective configuration, anatomy settings, engine and identity schema match the current request. Only the engine dependency hash may differ. The selector shows creation date, configuration name, engine, engine/source hash prefixes, pair size and generation UID. Unknown/mismatched identities and corrupt pairs are never offered. Historical matches are never chosen automatically.

- Use for Preview or Use for Apply: the original requested action; Apply has an explicit additional warning. Uses the existing verified 049G copy/rollback path, without a worker. Preview writes no mod buffers.
- Generate New: start the normal worker; retain all older results.
- Delete Selected: confirmation; remove only the selected cache record and its pair directory. Does not delete the configuration, installed mod buffers, other generations or original backups. If file deletion fails after committing metadata, retain the orphan and report it. Deleting the last candidate cancels rather than silently generating.
- Cancel or close: no worker and no geometry change.

This selector deliberately does not apply a different original geometry or changed roles/landmarks, even if buffer sizes happen to match. 049I will provide the general history/buffer manager. No change to deformation algorithms or cache identity schema. The current engine hash remains unchanged by this GUI/repository-only update (application hash changes).

## Validation

Storage and GUI launch branch tests using real Melodic-Suoming source buffers with controlled synthetic generated positions, simulated engine versions and mocked GUI callbacks: 049G regression, exact HIT, old-version selection, preview preservation, historical Apply, retention of new/old versions, deletion isolation, incompatible INI/config/engine/anatomy rejection, corrupt pair rejection, protected originals, cancellation and no subprocess on historical HIT. Python compilation and ZIP CRC. Actual Qt dialog interaction and Windows end-to-end regression remain pending.

## Manual test

1. With 049H installed, repeat a known configuration: current hit without popup. Change a slider to a new configuration: normal generation.
2. Close application, change an actual engine dependency (use a disposable test checkout), restart and analyze if necessary. Keep the same source mod, configuration and anatomy. Preview/Apply should offer earlier verified generations, if any. Select Preview to verify output. Use Apply only after confirmation.
3. Generate New to retain old and current generations; repeat to confirm current HIT. Cancel must not launch a worker. Delete only selected historical entry; confirm installed and original buffers remain unchanged.
4. For incompatible original geometry or anatomy, no historical option should be offered.

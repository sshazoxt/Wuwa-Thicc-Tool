# 047B1 — ARF evidence serialization hotfix

Apply over 047B / 047A GUI corrected. Replace thicc_tool/detection_cache.py only. After ARF completes, diagnose exports passive dictionaries instead of per-run DeferredARFEvidence objects. No resolver is invoked during export. Pending/resolved flags and votes are preserved. No changes to Surface, Stickman, geometry or GUI. Cache hashes invalidate prior snapshots automatically. Tested forced and ordinary diagnosis with pending and resolved evidence using isolated synthetic records; actual mods require validation.

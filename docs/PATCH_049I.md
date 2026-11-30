# 049I — History & Cache Manager

Requires 049A–049H. Close the application and extract into the repository root, replacing the three scripts. Keep cache/ and all original backups.

## Configuration History
- Load settings changes controls only.
- Preview and Apply to Mod choose the exact compatible generation. One compatible generation is used directly; multiple generations open an explicit selector.
- Manage Buffers opens the inventory scoped to the selected configuration.
- Applied means at least one verified generation has both buffer hashes identical to the installed pair.

## Manage Buffers
The new Morphology button opens all stored generations, with creation date, engine/source versions, size, compatibility, Applied and full generation UID. Filter by engine/status or search. Preview and Apply use the selected UID, never another generation; Delete Selected removes only the cache entry and its directory, even if the generation is incompatible or corrupt. Original backups and installed mod files are never deleted. If several generations have byte-identical buffers, each can show Applied.

Current and historical generations must match original geometry, source structure, configuration and current anatomy. Incomplete or corrupt buffers cannot be used. Applying requires confirmation. If controls cannot represent a historical configuration exactly, the operation fails without installing buffers (controls may have been loaded). No engine fallback. To regenerate, use Load settings then the regular Morphology Preview/Apply buttons (049H selector provides Generate New for older versions).

Normal 049G HIT and 049H selection are unchanged. No deformation/detection changes, no cache schema migration. Search filtering uses the in-memory inventory; Refresh explicitly rechecks disk.

## Tests
Actual Melodic-Suoming source buffers (149983 vertices), controlled synthetic generated positions/vectors, mocked engine versions: current/older generation selection, multiple configurations, correct installed hashes, no writes on Preview/cancel, repeated Apply skips writes, exact GUI callback via AST without Qt, geometry/anatomy incompatibility, corrupted generation rejection and removal, deletion leaves applied buffers and original backups unchanged. Previous 049G/049H storage and mocked GUI tests also pass, including rollback after injected failure of second buffer replacement. Python compile and archive integrity checked. No native PySide6/Windows GUI run or real end-to-end deformation test in this environment.

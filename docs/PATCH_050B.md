# 050B — Textured 3D Viewer

Requires 050A. Close Thicc Tool and extract at repository root. Replace viewer3d.py; preserve cache and originals. No changes to GUI main source, detection, morphology engines, source manager or requirements. The viewer module is already UI_ONLY. Pillow is imported only when decoding a texture (normally installed transitively by PyVista/Matplotlib); missing Pillow is reported per part without breaking solid rendering.

## Behavior
- After the first successful geometry display in the embedded 049J viewer, a Load Textures button appears in a separate row immediately below the viewer controls. It toggles the existing actors, preserving geometry, camera and live-preview handles. Default off. Unload Textures restores original solid colors.
- Supports Original, Current, Preview, multiple selection, Full Body and virtual children, using the original vertex IDs from geometry(). Comparison, Displacement and Wireframe disable the button and turn texture display off; select/render a supported mode before enabling again. Changing mod clears the toggle and texture cache. Selecting new geometry in the same mod while texture display is enabled automatically applies available textures.
- Uses the 050A resolver and declared TEXCOORD0 layout. V is flipped for DirectX-to-VTK image origin; out-of-range UVs preserved, repeat enabled. Explicit Albedo and probable sRGB candidates may be displayed; probable assignments are identified in console. Missing, ambiguous, unknown or unsupported resources leave affected elements solid. No game asset extraction, no mod writes. Errors for one part do not prevent other parts from displaying.
- Local DDS and other supported image files decoded through Pillow into RGB, PyVista numpy_to_texture; no alpha masking, normal maps, metallic, shaders, or exact in-game lighting yet. A bounded 128 MiB decoded texture cache per viewer reuses same-file textures and invalidates by file stamps. The bound covers cached RGB byte estimates, not total VTK/GPU allocations or active actors. New geometry may re-read UVs and resolve INI; image decoding is reused. First texture load is synchronous on GUI thread; large files may take longer. No change to Preview/Apply worker, generated buffer hashes or persistent cache schema.

## Verification
- All 8 050A resolver tests and 5 new tests pass in local Linux Python: mode gating, UV selection/V flip, partial textures/unload, real Pillow DDS decoding and file-stamp cache invalidation, UV failure fallback. PyVista actor calls mocked. Compilation passed. Native PySide6/PyVistaQt interaction and real game DDS/UV layouts not tested in this environment. Do not claim Windows/rendering acceptance.
- GUI integration uses existing 049J Qt parent hierarchy and mode/wire/mod signals, with no runtime patching of main-window methods. Button is installed only after first geometry display. If layout changes in a future version, recheck attachment.

## User smoke test
1. Analyze a mod, double-click a visible element or Full Body. Confirm Load Textures appears beneath viewer controls.
2. Click Load Textures; check console for `[Textures] Loaded N/M parts.` Verify correct mapping and image orientation. A missing game-original texture is not an error.
3. Orbit/zoom, click Unload Textures and confirm camera stays fixed. Load again, select another draw/virtual subpart, and test Preview and Original.
4. Select Comparison, Displacement or Wireframe. Confirm button disabled and textures removed. Return to solid Current and display geometry again.
5. Test an older hash mod and Dhash mod. For failures provide `[Textures]` console lines plus INI TexCoord resource and relevant draw/material assignments (no need to upload full mod initially).
6. Check repeated cached Preview/Apply still reports HIT with unchanged engine hashes. Texturing increases display time only, not morphology compute. Test actual alpha-dependent hair and clothing separately; this version intentionally renders RGB only.

050C remains compatibility/optimization work after these smoke tests.

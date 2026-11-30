# 049G — Unified Preview & Apply

Requires 049F. Close Thicc Tool and extract the archive into the repository
root. Keep cache/ and the original mod files. Only two production scripts are
replaced. No engine formula or detection algorithm was modified.

Manual Preview/Apply now look for a complete 049F generation in the per-mod
history before launching the Python subprocess. The matching identity includes
original Position/Vector, Index/Blend/BlendRemapVertexVG, INI, active engine,
effective morphology configuration, anatomy settings and the computational
version key (including export and postprocessing). Both outputs are verified
by size and SHA-256. GUI-only source changes do not invalidate compatible
engine outputs; historical engine versions are not automatically used (049H).
The existing .orig pair is required for direct reuse; if absent, the normal
engine path handles baseline validation and creation. Experimental dry-only
_direct_section_045 and unsupported bounce modes bypass direct reuse.

On a HIT, Preview loads cached Position into the viewer without writing the
mod. Apply validates the protected original pair, stages complete buffers and
rollback copies on the mod filesystem, checks source dependencies, replaces
only changed files and verifies the installed pair. Identical installed
buffers are not written. A failed replacement rolls back completed replacements;
if rollback itself fails, recovery files are retained and the error is reported.
This is not a crash-proof atomic two-file transaction. Do not modify the same
mod concurrently with external tools. No original recovery is implemented.

The console replays the historical worker output between explicit delimiters,
then reports the actual current operation. A genuine MISS follows the existing
049F worker/generation path. An attempted cached Apply that fails does not
silently fall back to the worker. Last-used dates and use counts are updated
without creating a duplicate generation. Historical files remain preserved.
Live Preview is unchanged. No historical picker or buffer manager yet.

The performance line measures wall time from run_task entry (after confirmation
for Apply) through the viewer render and release of the busy flag. It includes
settings, cache validation, worker time on MISS, storage and viewer update.
A failed viewer render is marked as incomplete. A HIT avoids worker startup,
not all file checks or viewer work.

Validation: previous 049F storage regression; real Melodic-Suoming original
buffers (149,983 vertices), controlled version signatures and synthetic output
changes: Preview exact positions/no writes, Apply exact bytes, identical Apply
skips writes, protected and local originals unchanged, injected second-buffer
replacement failure with rollback, config/engine/anatomy/INI changes reject
reuse, corrupted output rejected, GUI-only version change accepts same engine
key. Extracted GUI launch method tested with mocked widgets and cache HIT;
no subprocess reached. Python syntax and ZIP integrity verified. Local Linux
storage timings (without full GUI, renderer, real version inventory or actual
engine generation): 0.033 s Preview, 0.075 s Apply, 0.040 s already installed.
Windows end-to-end timing, real ADS/Legacy equivalence, very large histories
and full GUI behavior remain to be validated.

Suggested real test: Analyze, Preview once (MISS if no compatible generation),
repeat Preview (HIT), Apply (HIT), repeat Apply (HIT and write skipped). Change
one slider, Preview (MISS if new), revert slider, Preview (HIT). Repeat in Legacy.
Check [Performance 049G] TOTAL end-to-end, not the Viewer-only time. If a valid
049F generation already exists, the first operation after installing 049G can
be a HIT. The one-second target applies to HITs and is not a measured guarantee.

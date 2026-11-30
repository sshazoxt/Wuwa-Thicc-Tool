# 049F — Generated Buffer Repository

Requires 049E. Copy the archive contents to the repository root; retain cache/.

Manual Preview and Apply now return the exact float32 Position and int8 Vector
arrays from the existing full shading pipeline. The GUI commits the complete
pair to cache/mods/<mod_uid>/buffers/<generation_uid>/ after successful worker
completion. Each generation is indexed in morphology_history[].generations in
cache.json, with date, configuration UID, engine, application and subsystem
versions, source geometry/INI/structure hashes, anatomical settings hash,
configuration hash, output checksums, sizes and full worker console output.

A successful Apply is archived only if the installed files match the generated
arrays. Preview does not install generated buffers; the pre-existing engine
behavior of creating .orig files when missing is unchanged. No Live Preview,
private experiment, failed or partial operation is archived. The existing
per-mod lock and atomic manifest writer protect history updates. Files are staged
and verified before publishing. A failed manifest publication can leave an
unreferenced folder; it is not eligible for reuse and is retained for future
Cache Manager inspection. Identical verified outputs under the same application
version and generation key reuse their existing UID. Different versions or
output content retain distinct records, even for the same configuration.

049F still runs the engine for every manual Preview/Apply. 049G will use this
repository before worker startup and implement direct reuse/copy with rollback.
049H/I will expose historical generation selection and management. No originals
are deleted or restored; no detector or morphology formula is altered.

Validation: Python compilation; actual 049C storage + 049E history with synthetic
buffers and controlled version fixture: complete-pair archive, stable identity
across first .orig creation, Preview source unchanged, Apply byte verification,
deduplication, version and configuration separation, preservation of labels,
rejection of stale/partial/mismatched results, checksum corruption detection and
new generation creation. GUI/worker end-to-end and real ADS/Legacy regression
remain to be tested on Windows. No performance claim for 049F.

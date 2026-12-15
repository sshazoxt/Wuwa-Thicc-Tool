"""
Generic WWMI body sculpt ("thicc" / "pear") -- works on any WWMI mod.

Generalisation of rover_thicc_edit.py:
  * the mod's parts are read from the '; Draw <name>' blocks of its ini;
  * skin / frozen (hair, face, head pieces) / garment parts are classified
    automatically (names in English or Chinese + geometry) and can be
    overridden in the centralized per-mod thicc.json;
  * arms are masked from the bone weights (Blend.buf, or the global ids of
    BlendRemapVertexVG.buf when the mod uses blend remapping);
  * anatomical landmarks (ankle, knee, crotch, butt apex, waist, hip width,
    pelvis centre) are measured on the skin, and every field is evaluated in a
    normalised frame that maps the character onto the Rover reference body
    (piecewise-cubic in height, uniform scale laterally).  The fields, tables
    and calibrations are therefore exactly the ones validated on Rover.

Usage:
    python thicc_edit.py "<mod folder>"              dry run + report
    python thicc_edit.py "<mod folder>" --write      write Position.buf / Vector.buf
    python thicc_edit.py "<mod folder>" --restore    copy the .orig files back
    python thicc_edit.py "<mod folder>" --diagnose   parts / landmarks only

The script always starts from Meshes/Position.buf.orig + Vector.buf.orig, so it
can be re-run after editing thicc.json without compounding.
"""
# Historical CLI and experiment compatibility only. Production callers use
# morphology_pipeline or detection_pipeline directly.
from morphology_pipeline import *
import morphology_pipeline as _morphology
import skeleton
from anatomy_geometry import SKIN_RE, NOT_SKIN_RE, FREEZE_RE, load_bones, band_stats, measure


def run(mod, mode, bounce=None, automatic_proposal=False, *, config_override=None, observer=None, prepared_geometry=None, disable_hip=False, outline_factory=None, zero_calibration=False, field_observer=None, positions_only=False, persistent_context_source=None, accepted_context_only=False):
    if (positions_only or config_override is not None or observer is not None or prepared_geometry is not None or disable_hip or outline_factory is not None or zero_calibration or field_observer is not None or persistent_context_source is not None) and mode != "dry":
        raise ValueError("Experimental inputs are supported only in dry mode")
    if mode == "diagnose":
        from detection_pipeline import run_detection
        return run_detection(mod, mode, bounce, automatic_proposal, prepared_geometry=prepared_geometry)
    if accepted_context_only:
        return _morphology.run_morphology(mod, mode, bounce, config_override=config_override, observer=observer, prepared_geometry=prepared_geometry, disable_hip=disable_hip, outline_factory=outline_factory, zero_calibration=zero_calibration, field_observer=field_observer, positions_only=positions_only, persistent_context_source=persistent_context_source)
    handled, value = _morphology.prepare_operation(mod, mode, run, bounce, config_override=config_override, observer=observer, prepared_geometry=prepared_geometry, disable_hip=disable_hip, outline_factory=outline_factory, zero_calibration=zero_calibration, field_observer=field_observer, positions_only=positions_only, persistent_context_source=persistent_context_source, automatic_proposal=automatic_proposal)
    if handled:
        return value
    inputs = value
    cached_context, anatomy = _morphology.load_accepted_anatomy(inputs)
    if anatomy is None:
        if inputs['prepared_body'] and mode == 'dry':
            raise ValueError('Accepted morphology context is unavailable or stale. Run Analyze explicitly before generating geometry.')
        from detection_pipeline import build_anatomy
        anatomy = build_anatomy(inputs)
    from cache_storage import write_section
    saved_cfg, prepared_body, cfg = inputs['saved_cfg'], inputs['prepared_body'], inputs['cfg']
    child_parent, SKIN, auto_frozen, L = (anatomy[k] for k in ('child_parent','SKIN','auto_frozen','L'))
    if saved_cfg is None and not prepared_body:
        out = dict(DEFAULT_CFG)
        out["_auto_skin"] = list(dict.fromkeys(child_parent[n] for n in SKIN))
        out["_auto_frozen"] = list(dict.fromkeys(child_parent[n] for n in auto_frozen))
        out["virtual_subparts"] = cfg['virtual_subparts']
        out["anatomy"] = cfg['anatomy']
        out["_landmarks"] = {k: round(v, 2) for k, v in L.items()}
        write_section(mod, "thicc.json", out)
        print("[Cache 049C] Saved initial settings")
    return _morphology.deform(inputs, anatomy, cached_context, config_override=config_override, observer=observer, disable_hip=disable_hip, outline_factory=outline_factory, zero_calibration=zero_calibration, field_observer=field_observer, positions_only=positions_only)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args and "--version" not in sys.argv:
        sys.exit(__doc__ + "\n--bounce=normal|soft|medium|extra (solo normal disponible)\n--version")
    mode = ("write" if "--write" in sys.argv else "restore" if "--restore" in sys.argv
            else "diagnose" if "--diagnose" in sys.argv else "dry")
    if "--version" in sys.argv:
        print(VERSION)
    else:
        run(os.path.abspath(args[0]), mode, next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--bounce=")), None))

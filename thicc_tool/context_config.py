"""Neutral persisted configuration and part-name normalization."""
import re

ANATOMICAL_SETTINGS = ('skin', 'freeze', 'move', 'anatomy', 'virtual_subparts', 'landmarks')

DEFAULT_CFG = {
    "bounce": "normal",
    "morphology_engine": "Legacy",
    "legacy_hip_repair": True,
    "preset": "pear",
    "amounts": {},            # per-key overrides of the preset multipliers
    "belly_morphology": {"amount": 0.0, "advanced": False},
    "inner_fill": False,      # close the thighs (Rover "Closed Thighs" variant)
    "skin": [],               # part names; empty = automatic
    "freeze": [],             # extra part names never moved
    "move": [],               # part names forced to move (overrides auto freeze)
    "landmarks": {},          # overrides, e.g. {"crotch": 80.0}
    "anatomy": [],            # draw parts used to reconstruct the skeleton
}

def normalize_legacy_part_names(cfg, draws):
    """Migrate only generated legacy part IDs; preserve real mod names and labels."""
    def resolve(name):
        if not isinstance(name, str) or name in draws:
            return name
        # Historical non-English spelling, encoded to keep source text English.
        match = re.fullmatch(r"Component (\d+) - L\u00ednea (\d+)( \(\d+\))?", name)
        if match:
            candidate = "Component %s - Line %s%s" % (match[1], match[2], match[3] or "")
            if candidate in draws:
                return candidate
        return name
    for key in ("skin", "freeze", "move", "anatomy", "_auto_skin"):
        if isinstance(cfg.get(key), list):
            cfg[key] = [resolve(name) for name in cfg[key]]
    if isinstance(cfg.get("labels"), dict):
        labels = cfg["labels"]
        cfg["labels"] = {resolve(name): value for name, value in labels.items()}
        # If both names are present, the current ID takes precedence.
        cfg["labels"].update({name: value for name, value in labels.items() if name in draws})
    return cfg


PRESETS = {
    # multipliers on the Rover amounts
    "thicc": dict(butt=1.00, hips=1.00, thighs=1.00, calves=1.00),
    "pear":  dict(butt=0.85, hips=1.25, thighs=1.20, calves=1.05),
    "butt":  dict(butt=1.30, hips=0.90, thighs=0.80, calves=0.60),
}

BOUNCE_LEVELS = ("normal", "soft", "medium", "extra")


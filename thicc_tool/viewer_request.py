"""Explicit, UI-independent geometry requests for the shared 3D viewer."""
from dataclasses import dataclass
from typing import Any
from wwmi_ini import FULL_BODY, parse_draws


def visible_parts(names, groups, parents, hidden):
    """Resolve virtual visibility without a Wardrobe widget or role assignment."""
    out = []
    selected = set(names)
    for name in names:
        if name in hidden or parents.get(name) in selected:
            continue
        children = groups.get(name, ())
        if children and any(child in hidden for child in children):
            out.extend(child for child in children if child not in hidden)
        else:
            out.append(name)
    return tuple(dict.fromkeys(out))


@dataclass(frozen=True)
class ViewerRequest:
    model: str
    ini: str
    names: tuple[str, ...]
    mode: str = 'Current'
    wire: bool = False
    preview_positions: Any = None
    layout: Any = None
    full_body: bool = False

    def geometry(self):
        from viewer3d import geometry
        return geometry(self.model, self.ini, self.names, mode=self.mode,
                        preview_positions=self.preview_positions,
                        include_ids=True, layout=self.layout)


def resolve_selection(ini, names, *, default_draws=None, cache=None,
                      groups=None, parents=None, hidden=()):
    """Full Body resolution is a geometry selection, not a table operation.

    For multibuffer bodies, the accepted default draw inventory is passed
    explicitly. Conventional INIs retain the existing viewer-only resolver.
    """
    reference = profile = None
    if FULL_BODY in names:
        if default_draws is not None:
            names = default_draws
        else:
            from viewer_full_body import resolve
            reference, cache, profile = resolve(ini, parse_draws, cache)
            names = reference['active']
    names = visible_parts(names, groups or {}, parents or {}, hidden)
    return names, cache, reference, profile


def virtual_part_maps(subparts):
    """Geometry selection metadata from the context, never from table rows."""
    groups={parent: [child['id'] for child in specs]
            for parent,specs in subparts.items() if specs}
    parents={child: parent for parent,children in groups.items() for child in children}
    return groups,parents

"""02D-D: resolve a Morphology body pointer from accepted cache only."""
from time import perf_counter


def load_cached_body(source, inventory, key):
    """Return existing model, accepted result, binding and historical console.

    Use the existing 067 consumer contract. Never prepare/export a body, run
    diagnose/Detection, or create a new analysis. A miss leaves selection alone.
    """
    import cache_storage as storage
    from accepted_context import read_accepted, read_settings
    from context_keys import anatomy_settings, refresh_cached_config
    from wwmi_body_resources import body_directory, scope_for_model, assert_current
    from wwmi_body_resources import validate_result
    from wwmi_body_input import select_body
    from morphology_groups import load
    start = perf_counter()
    body = select_body(inventory, key)
    if body.get('errors'):
        raise ValueError('; '.join(body['errors']))
    model = str(body_directory(source, key) / 'model')
    scope = scope_for_model(model)
    if (scope is None or scope['body_key'] != key or
            storage.canonical_path(scope['source']) != storage.canonical_path(source)):
        raise ValueError('Body cache identity unavailable. Analyze the body in Wardrobe first.')
    assert_current(model)
    cfg = read_settings(model)
    cached = read_accepted(model, cfg)
    res = cached.get('result')
    required = ('parts','cfg','landmarks','natural','draw_meta','role_evidence','ready',
                'subparts','split_parents','full_body','ini','warnings')
    if (not cached.get('keys') or not isinstance(res, dict) or
            not res.get('ready') or not all(k in res for k in required) or
            not isinstance(cached.get('console'), str)):
        raise ValueError('Accepted body cache is missing or stale. Analyze explicitly in Wardrobe.')
    validate_result(model, res)
    # Read current sliders/labels rather than resurrecting old cached UI values.
    current = read_settings(model)
    if anatomy_settings(current) != anatomy_settings(cfg):
        raise ValueError('Body anatomy changed during selection. Analyze explicitly in Wardrobe.')
    assert_current(model)
    refresh_cached_config(res, current)
    if res.get('multibuffer'):
        from wwmi_multibuffer import unpack_viewer_layout
        res['viewer_layout'] = unpack_viewer_layout(res['viewer_layout'])
    binding = load(source, inventory, key, model, res['cfg'])
    res['_cache'] = dict(source='full_cache', seconds=perf_counter()-start,
                         original_seconds=cached.get('seconds', 0))
    return model, res, binding, cached['console']

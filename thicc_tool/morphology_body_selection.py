"""02D-D: resolve a Morphology body pointer from accepted cache only."""
from time import perf_counter


def load_cached_body(source, inventory, key):
    """Return existing model, accepted result, binding and historical console.

    Use the existing 067 consumer contract. Never prepare/export a body, run
    diagnose/Detection, or create a new analysis. A miss leaves selection alone.
    """
    import cache_storage as storage
    import detection_cache as dc
    import thicc_edit as te
    from wwmi_body_analysis import body_directory, scope_for_model, assert_current, validate_result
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
    cfg = storage.read_section(model, 'thicc.json', {}) or {}
    keys = dc.analysis_key(model, te.find_ini, cfg)
    cached = dc.read(model, 'thicc_analysis_cache.json', keys)
    res = cached.get('result')
    required = ('parts','cfg','landmarks','natural','draw_meta','role_evidence','ready',
                'subparts','split_parents','full_body','ini','warnings')
    if (cached.get('keys') != keys or not isinstance(res, dict) or
            not res.get('ready') or not all(k in res for k in required) or
            not isinstance(cached.get('console'), str)):
        raise ValueError('Accepted body cache is missing or stale. Analyze explicitly in Wardrobe.')
    validate_result(model, res)
    # Read current sliders/labels rather than resurrecting old cached UI values.
    current = storage.read_section(model, 'thicc.json', {}) or {}
    if dc.anatomy_settings(current) != dc.anatomy_settings(cfg):
        raise ValueError('Body anatomy changed during selection. Analyze explicitly in Wardrobe.')
    assert_current(model)
    dc.refresh_cached_config(res, current)
    if res.get('multibuffer'):
        from wwmi_multibuffer import unpack_viewer_layout
        res['viewer_layout'] = unpack_viewer_layout(res['viewer_layout'])
    binding = load(source, inventory, key, model, res['cfg'])
    res['_cache'] = dict(source='full_cache', seconds=perf_counter()-start,
                         original_seconds=cached.get('seconds', 0))
    return model, res, binding, cached['console']

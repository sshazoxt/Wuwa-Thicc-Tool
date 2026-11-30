"""049E: per-mod configuration history, independent of generated buffers."""
from copy import deepcopy
import hashlib
import json
from uuid import uuid4
import cache_storage as storage

# Keep all active parameters, including advanced/hidden options. Anatomy and
# labels belong to the context; inactive engine profiles are UI preferences.
EXCLUDED = frozenset(('skin','freeze','move','anatomy','virtual_subparts','landmarks',
                      'labels','engine_profiles','_auto_skin','_auto_frozen','_landmarks'))


def parameters(cfg, defaults, presets):
    effective = deepcopy(defaults)
    effective.update(deepcopy(cfg))
    result = {k:v for k,v in effective.items() if k not in EXCLUDED}
    engine = result.get('morphology_engine', 'Legacy')
    if engine == 'ADS': engine = 'Direct Section'
    if engine not in ('Legacy','Direct Section'):
        raise ValueError('Unknown morphology engine: '+str(engine))
    result['morphology_engine'] = engine
    preset = result.get('preset','pear')
    amounts = dict(presets[preset]); amounts.update(result.get('amounts',{}))
    result['amounts'] = amounts
    # Retain preset for exact UI restoration. Compare resolved values rather
    # than whether a slider happened to be represented as a preset override.
    json.dumps(result, allow_nan=False)
    return result


def configuration_hash(params):
    identity = deepcopy(params)
    identity.pop('preset',None)
    # Normalize numeric representations without conflating booleans.
    def normalize(v):
        if isinstance(v, bool): return v
        if isinstance(v, float) and v.is_integer(): return int(v)
        if isinstance(v, (int,float)): return v
        if isinstance(v, dict): return {k:normalize(x) for k,x in v.items()}
        if isinstance(v, list): return [normalize(x) for x in v]
        return v
    raw = json.dumps(normalize(identity), sort_keys=True, ensure_ascii=False,
                     separators=(',',':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _history(meta):
    rows = meta.setdefault('morphology_history',[])
    if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):
        raise ValueError('Invalid morphology history; existing data preserved.')
    return rows


def _transaction(mod, mutate=None):
    if storage.is_private(mod):
        raise ValueError('Persistent history is not available for private snapshots.')
    directory = storage.mod_cache_dir(mod)
    with storage.lock(directory/'.mod.lock'):
        path = directory/'cache.json'
        meta = storage.read_json(path,{})
        rows = _history(meta)
        result = mutate(rows) if mutate else sorted(rows,key=lambda r:r.get('last_used',''),reverse=True)
        if mutate: storage.atomic_json(path,meta)
        return deepcopy(result)


def _upsert(rows, params, operation, name=None):
    key = configuration_hash(params)
    stamp = storage.now()
    row = next((r for r in rows if r.get('configuration_hash') == key),None)
    if row is None:
        row = dict(uid=uuid4().hex, name='', favorite=False, created_at=stamp,
                   configuration_hash=key, engine=params['morphology_engine'],
                   parameters=params, generations=[], uses=0)
        rows.append(row)
    if name is not None: row['name'] = str(name).strip()
    row['last_used'] = stamp
    row['last_operation'] = operation
    row['uses'] = row.get('uses',0)+1
    return row


def record(mod, cfg, defaults, presets, operation, *, name=None):
    if operation not in ('preview','apply','save'): raise ValueError('Invalid history operation')
    params = parameters(cfg,defaults,presets)
    return _transaction(mod,lambda rows:_upsert(rows,params,operation,name))


def list_history(mod):
    return _transaction(mod)


def edit(mod, uid, *, name=None, favorite=None):
    def update(rows):
        row = next((r for r in rows if r.get('uid')==uid),None)
        if row is None: raise ValueError('Configuration no longer exists.')
        if name is not None: row['name']=str(name).strip()
        if favorite is not None: row['favorite']=bool(favorite)
        return row
    return _transaction(mod,update)


def delete(mod, uid):
    def update(rows):
        row = next((r for r in rows if r.get('uid')==uid),None)
        if row is None: raise ValueError('Configuration no longer exists.')
        if row.get('generations'): raise ValueError('Configuration has generated buffers; manage them first.')
        rows.remove(row)
        return True
    return _transaction(mod,update)

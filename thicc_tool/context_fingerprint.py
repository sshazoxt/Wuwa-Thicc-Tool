"""02J-I-G: identity of consumed numerical data, not producer provenance."""
import hashlib
from functools import lru_cache
import numpy as np
import cache_storage as storage
from context_keys import canonical


def content_hash(context):
    """Hash decoded values, array dtype/shape/content; no NPZ ZIP metadata."""
    def item(x):
        if isinstance(x, np.ndarray):
            return {'array': [x.dtype.str, list(x.shape), hashlib.sha256(np.ascontiguousarray(x)).hexdigest()]}
        if isinstance(x, dict):
            return {k:item(v) for k,v in x.items()}
        if isinstance(x, (list,tuple)): return [item(v) for v in x]
        if isinstance(x, np.generic): return x.item()
        return x
    # arm_note is a human-readable diagnostic, never a numerical input.
    return hashlib.sha256(canonical(item({k:v for k,v in context.items() if k != 'arm_note'}))).hexdigest()


@lru_cache(maxsize=32)
def _validated_content(path, stamp, checksum, metadata):
    # Cache only the digest of a validated immutable payload, never an alternate
    # anatomy record. File stamp and sealed metadata are part of the key.
    import json
    from morphology_context import _unpack
    data=json.loads(metadata)
    with np.load(path,allow_pickle=False) as z:
        return content_hash(_unpack(data,z,data['vertices']))


def accepted_fingerprint(mod, cfg, vertices=None):
    """Read sealed compatible context; callers may already hold .mod.lock.

    Atomic manifest reads + sidecar checksum + final record/stamp comparison
    avoid recursive locks. A concurrent publication is rejected, not repaired.
    """
    directory = storage.existing_cache_dir(mod)
    _, _, _, expected = storage._expected_shared(mod, cfg)
    index_path = directory/'cache.json'
    index = storage.read_json(index_path,{})
    parent = index.get('morphology_context')
    cutoff = index.get('shared_cache_invalidated',{}).get('morphology_context',0)
    if (not storage._compatible_record('morphology_context',parent,expected)
            or cutoff and storage._record_stamp('morphology_context',parent)<=cutoff):
        raise ValueError('Accepted morphology context missing or incompatible. Analyze explicitly.')
    path = directory/parent['file']
    data = parent['data']; n = data['vertices'] if vertices is None else vertices
    stamp = storage._stamp(path)
    storage._validate_context_067(parent,path,n)
    result = _validated_content(str(path),stamp,parent['sha256'],canonical(data))
    after = storage.read_json(index_path,{})
    if (storage._stamp(path)!=stamp or after.get('morphology_context')!=parent
            or after.get('shared_cache_invalidated',{}).get('morphology_context',0)!=cutoff):
        raise ValueError('Accepted numerical context changed during fingerprinting.')
    return result

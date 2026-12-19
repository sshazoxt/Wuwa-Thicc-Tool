"""Buffer First physical discovery (111): bounded byte inspection, no INI or engine imports.

A candidate layout is NOT an authenticated stream or a mesh. No persistent
identity, vertex association, body interpretation or writable mapping is made.
"""
from collections import Counter
import hashlib
import os
from pathlib import Path
import re
import stat
import time

import numpy as np

# Multiple of 48: every tested record width divides this window size.
WINDOW = 48 * 1024
HASH_CHUNK = 1024 * 1024
OPERATIONAL_DIRS = {'cache', '__pycache__', 'experiment_results', '_results', 'temp', 'tmp', '.git'}
TEXT_SUFFIXES = {'.ini', '.py', '.pyw', '.ps1', '.bat', '.cmd', '.md', '.txt', '.json', '.csv', '.xml', '.html', '.hlsl', '.fx', '.log', '.yaml', '.yml', '.toml'}
MEDIA_SUFFIXES = {'.dds', '.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif', '.tga', '.ktx', '.ktx2', '.tif', '.tiff', '.mp4', '.wav', '.ogg'}
ARCHIVE_SUFFIXES = {'.zip', '.rar', '.7z', '.gz', '.pdf', '.docx', '.xlsx', '.exe', '.dll'}
NAME_RE = re.compile(r'blendremapvertexvg|blendremap(?:reverse|forward)?|palette|texcoord|position|indices|index|vector|blend|uv(?=\d|[^a-z]|$)|color', re.I)
NAME_KINDS = {'position':'position', 'indices':'index', 'index':'index', 'vector':'vector', 'blend':'blend', 'texcoord':'uv', 'uv':'uv', 'color':'color', 'palette':'palette', 'blendremap':'palette', 'blendremapreverse':'palette', 'blendremapforward':'palette', 'blendremapvertexvg':'remap_vertex'}
LAYOUTS = (
    ('position_f32x3', 'position', 12, '<f4'),
    ('index_u16', 'index', 2, '<u2'), ('index_u32', 'index', 4, '<u4'),
    ('vector_i8x8', 'vector', 8, 'i1'),
    ('blend_u8_4x2', 'blend', 8, 'u1'), ('blend_u8_8x2', 'blend', 16, 'u1'),
    ('uv_f16x2', 'uv', 4, '<f2'), ('uv_f32x2', 'uv', 8, '<f4'),
    ('color_u8x4', 'color', 4, 'u1'),
    ('palette_u16', 'palette', 2, '<u2'),
    ('remap_vertex_u16x4', 'remap_vertex', 8, '<u2'),
    ('remap_vertex_u16x8', 'remap_vertex', 16, '<u2'),
)


def stamp(st):
    return (st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_dev, st.st_ino, st.st_mode,
            getattr(st, 'st_file_attributes', 0))


def same_open_file(st, expected):
    # fstat and lstat need not expose identical Windows file attributes.
    actual = stamp(st)
    return (actual[:3] == expected[:3] and stat.S_ISREG(st.st_mode)
            and all(not a or not b or a == b for a,b in zip(actual[3:5],expected[3:5])))


def is_link(st):
    # Windows junctions and other reparse points are excluded too (Python 3.10).
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, 'st_file_attributes', 0) & 0x400)


def enumerate_tree(root):
    """Enumerate physical paths; never descend through links or reparse points.

    Operational directories are recorded but not traversed. Other excluded files
    remain in the manifest. Read errors are explicit; they invalidate completeness.
    """
    entries, errors = {}, []
    pending = [root]
    seen_dirs = set()
    while pending:
        directory = pending.pop()
        try:
            ds = directory.lstat()
            if is_link(ds) or not directory.resolve().is_relative_to(root):
                raise OSError('directory became a link or left source root')
            key = (ds.st_dev, ds.st_ino)
            if ds.st_ino and key in seen_dirs:
                errors.append({'path': directory.relative_to(root).as_posix(), 'error':'repeated directory identity'})
                continue
            if ds.st_ino:
                seen_dirs.add(key)
            with os.scandir(directory) as it:
                children = sorted(it, key=lambda e: (e.name.casefold(), e.name))
        except OSError as exc:
            errors.append({'path':directory.relative_to(root).as_posix(), 'error':str(exc)})
            continue
        for e in children:
            p = Path(e.path); rel = p.relative_to(root).as_posix()
            try:
                # DirEntry.stat on Windows can return zero device/inode.
                s = p.lstat()
                if is_link(s):
                    kind = 'link'
                elif stat.S_ISDIR(s.st_mode):
                    kind = 'excluded_directory' if p.name.casefold() in OPERATIONAL_DIRS else 'directory'
                    if kind == 'directory':
                        pending.append(p)
                elif stat.S_ISREG(s.st_mode):
                    kind = 'file'
                else:
                    kind = 'special'
                entries[rel] = {'kind':kind, 'stamp':stamp(s)}
            except OSError as exc:
                errors.append({'path':rel, 'error':str(exc)})
    return dict(sorted(entries.items())), errors


def open_checked(root, rel, expected):
    p = root / rel
    # Check each component; on a stable source tree do not traverse reparse points.
    cursor = root
    for part in Path(rel).parts:
        cursor = cursor / part
        if is_link(cursor.lstat()):
            raise OSError('link/reparse point refused: '+rel)
    if not p.resolve().is_relative_to(root) or stamp(p.lstat()) != expected:
        raise OSError('source path changed: '+rel)
    flags = os.O_RDONLY | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    fd = os.open(p, flags)
    try:
        if not same_open_file(os.fstat(fd), expected):
            raise OSError('source identity changed on open: '+rel)
        return os.fdopen(fd, 'rb')
    except BaseException:
        os.close(fd)
        raise


def full_digest(f, expected):
    f.seek(0); h = hashlib.sha256(); total = 0
    while True:
        b = f.read(HASH_CHUNK)
        if not b:
            break
        total += len(b); h.update(b)
    if total != expected[0] or not same_open_file(os.fstat(f.fileno()), expected):
        raise OSError('source changed while reading')
    return h.hexdigest(), total


def name_hints(path):
    p = Path(path); stem = p.stem.casefold()
    matches = list(NAME_RE.finditer(stem))
    kinds = sorted({NAME_KINDS[m.group().casefold()] for m in matches})
    if p.suffix.casefold() == '.ib' and 'index' not in kinds:
        kinds.append('index')
    family = NAME_RE.sub('', stem).strip(' _.-')
    return sorted(kinds), {'directory':p.parent.as_posix(), 'name_remainder':family or None}


def magic_kind(h):
    for prefix, kind in ((b'DDS ', 'dds'), (b'\x89PNG\r\n\x1a\n','png'), (b'\xff\xd8\xff','jpeg'),
                         (b'GIF87a','gif'), (b'GIF89a','gif'), (b'\xabKTX','ktx'),
                         (b'PK\x03\x04','zip'), (b'Rar!\x1a\x07','rar'), (b'7z\xbc\xaf\x27\x1c','7z'),
                         (b'%PDF-','pdf'), (b'\x1f\x8b','gzip')):
        if h.startswith(prefix):
            return kind
    if h.startswith(b'RIFF') and h[8:12] in (b'WEBP', b'WAVE'):
        return h[8:12].decode('ascii').lower()
    return None


def sample_windows(f, size):
    if size <= 3 * WINDOW:
        offsets = [(0, size)]
    else:
        mid = ((size - WINDOW)//2//48)*48
        end = ((size - WINDOW)//48)*48
        offsets = [(0, WINDOW), (mid, WINDOW), (end, size-end)]
    chunks = []
    for offset, length in offsets:
        f.seek(offset); data = f.read(length)
        if len(data) != length:
            raise OSError('short sample read')
        chunks.append(data)
    return chunks, [{'offset':a, 'size':b} for a,b in offsets]


def fraction(mask):
    return float(np.count_nonzero(mask) / mask.size) if mask.size else None


def inspect_layout(chunks, size, layout, hints):
    label, kind, width, dtype = layout
    if not size or size % width:
        return None
    dt = np.dtype(dtype); columns = width // dt.itemsize
    a = np.concatenate([np.frombuffer(b[:len(b)//width*width], dtype=dt).reshape(-1, columns) for b in chunks])
    row = {'layout':label,'kind':kind,'stride':width,'records_if_whole_stream':size//width,
           'sample_records':len(a),'name_hint':kind in hints,'evidence':'size_only','metrics':{}}
    m = row['metrics']
    if kind in ('position','uv'):
        finite = np.isfinite(a); m['finite_fraction'] = fraction(finite)
        nonzero = finite & (a != 0)
        m['nonzero_fraction'] = fraction(nonzero)
        m['subnormal_nonzero_fraction'] = fraction((np.abs(a[nonzero]) < np.finfo(dt).tiny))
        if not finite.all():
            row['evidence'] = 'sample_nonfinite'
        elif not nonzero.any() or m['subnormal_nonzero_fraction'] == 1.0:
            row['evidence'] = 'sample_degenerate_or_subnormal'
        else:
            span = np.ptp(a.astype(np.float64), axis=0)
            m['axis_span'] = span.tolist()
            row['evidence'] = 'sample_consistent' if np.any(span > 0) else 'sample_constant'
    elif kind == 'index':
        m.update(sample_min=int(a.min()), sample_max=int(a.max()), zero_fraction=fraction(a == 0),
                 whole_count_divisible_by_3=(size//width)%3 == 0)
        # Without a vertex space, neither index width can be validated.
        row['evidence'] = 'size_only'
    elif kind == 'blend':
        sums = a[:, columns//2:].sum(axis=1, dtype=np.int64)
        m['weight_sum_255_fraction'] = fraction(np.abs(sums-255) <= 2)
        m['zero_weight_fraction'] = fraction(sums == 0)
        # Unreferenced vertices may have invalid/zero weights; no hard veto.
        row['evidence'] = 'sample_consistent' if np.all(np.abs(sums-255) <= 2) else 'sample_mixed_weights'
    elif kind == 'vector':
        m['zero_fraction'] = fraction(a == 0)
    elif kind in ('palette','remap_vertex'):
        m.update(sample_min=int(a.min()), sample_max=int(a.max()))
        if kind == 'palette':
            m['multiple_of_1024_u16_entries'] = size % 2048 == 0
    return row


def inspect_file(root, rel, entry):
    expected = entry['stamp']; size = expected[0]; p = Path(rel)
    hints, family = name_hints(rel)
    row = {'path':rel,'size':size,'kind':entry['kind'],'status':'excluded','reason':None,
           'name_hints':hints,'family_hint':family,'layouts':[],'sample_ranges':[], 'sample_bytes':0,
           'sha256':None,'state':'Current','original_backup':None,
           'filesystem_identity':{'device':expected[3],'inode':expected[4]},
           'mtime_ns':expected[1]}
    suffix = p.suffix.casefold()
    if entry['kind'] != 'file':
        row['reason'] = {'link':'link_or_reparse_point','excluded_directory':'operational_subtree',
                         'directory':'directory','special':'non_regular_file'}[entry['kind']]
        return row, 0
    if suffix == '.orig':
        row['status'] = 'backup'; row['state'] = 'Original'; row['reason'] = 'not_a_separate_resource'
        if Path(p.stem).suffix.casefold() in TEXT_SUFFIXES | MEDIA_SUFFIXES | ARCHIVE_SUFFIXES:
            row['reason'] = 'nonbuffer_backup_not_opened'; return row,0
        # Hash backup bytes separately, never mix with Current layout evidence.
        with open_checked(root,rel,expected) as f:
            row['sha256'], n = full_digest(f,expected)
        return row,n
    if suffix in TEXT_SUFFIXES:
        row['reason'] = 'known_text_or_ini_extension_not_opened'; return row,0
    if suffix in MEDIA_SUFFIXES or suffix in ARCHIVE_SUFFIXES:
        row['reason'] = 'known_media_or_container_extension_not_opened'; return row,0
    if p.name.casefold().startswith('~') or suffix in {'.tmp','.bak','.old','.part','.pyc'}:
        row['reason'] = 'operational_copy_or_temporary_name'; return row,0
    if not size:
        row['status'] = 'unidentified'; row['reason'] = 'empty'; return row,0
    with open_checked(root,rel,expected) as f:
        head = f.read(64); magic = magic_kind(head)
        if magic:
            row['reason'] = 'recognized_nonbuffer_header:'+magic; return row,0
        chunks, ranges = sample_windows(f,size)
        row['sample_ranges'] = ranges; row['sample_bytes'] = sum(r['size'] for r in ranges)
        row['layouts'] = [r for layout in LAYOUTS if (r := inspect_layout(chunks,size,layout,hints)) is not None]
        row['sha256'], n = full_digest(f,expected)
    named = [r for r in row['layouts'] if r['name_hint']]
    strong = [r for r in named if r['evidence'] == 'sample_consistent']
    # Even named, size-compatible formats stay hypotheses. Retain every alternative.
    if len(hints)==1 and len(strong)==1 and len(named)==1:
        row['status'] = 'supported_candidate'; row['reason'] = 'name_and_sample_agree_not_verified'
    elif named or row['layouts']:
        row['status'] = 'ambiguous'; row['reason'] = 'layout_or_semantics_unverified'
        if named and all(r['evidence'] in ('sample_nonfinite','sample_degenerate_or_subnormal','sample_constant') for r in named):
            row['reason'] = 'named_layout_sample_not_supportive'
    else:
        row['status'] = 'unidentified'; row['reason'] = 'no_aligned_supported_layout'
    return row,n


def discover_physical(root):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Select a mod directory')
    t0=time.perf_counter(); before, errors=enumerate_tree(root); t1=time.perf_counter()
    rows=[]; hash_bytes=0; changed=[]
    for rel, entry in before.items():
        try:
            row,n=inspect_file(root,rel,entry); hash_bytes+=n
        except (OSError, ValueError, OverflowError) as exc:
            errors.append({'path':rel,'error':str(exc)})
            row={'path':rel,'size':entry['stamp'][0],'kind':entry['kind'],'status':'error','reason':str(exc),
                 'layouts':[], 'sha256':None, 'sample_bytes':0}
        rows.append(row)
    t2=time.perf_counter()
    lookup={r['path']:r for r in rows}
    for row in rows:
        if row['status']=='backup':
            live=lookup.get(row['path'][:-5]); row['backup_for']=live['path'] if live and live['kind']=='file' else None
            if live and live['kind']=='file':
                live['original_backup']={'path':row['path'],'size_matches':live['size']==row['size'],
                                         'sha256':row['sha256'],'layout_verified':False}
    # Exact hashes verify only the files read in both passes; all other enumerated
    # entries are checked by stamps. Not a guarantee against concurrent changes.
    verified=0; rehash_bytes=0
    for row in rows:
        if not row['sha256']:
            continue
        rel=row['path']
        try:
            with open_checked(root,rel,before[rel]['stamp']) as f:
                digest,n=full_digest(f,before[rel]['stamp']); rehash_bytes+=n
            if digest!=row['sha256']:
                changed.append(rel)
            else:
                verified+=1
        except OSError as exc:
            errors.append({'path':rel,'error':str(exc)}); changed.append(rel)
    after, scan_errors=enumerate_tree(root); errors.extend(scan_errors)
    changed=sorted(set(changed)|{p for p in before.keys()|after.keys() if before.get(p)!=after.get(p)})
    t3=time.perf_counter()
    files=[r for r in rows if r['kind']=='file']
    summary={'source':str(root),'status_counts':dict(Counter(r['status'] for r in files)),
             'regular_files':len(files),'enumerated_entries':len(rows),
             'excluded_directories':sum(r['kind']=='excluded_directory' for r in rows),
             'skipped_links':sum(r['kind']=='link' for r in rows),
             'confirmed_semantic_layouts':0,'mesh_associations':0,'bodies_interpreted':0,
             'anatomy_published':False,'ini_parsed':False,'sample_bytes':sum(r['sample_bytes'] for r in rows),
             'layout_hypotheses':dict(Counter(l['layout'] for r in rows for l in r['layouts'])),
             'exclusion_reasons':dict(Counter(r['reason'] for r in rows if r['status']=='excluded')),
             'inspection_policy':{'window_bytes':WINDOW,'max_sample_bytes_per_file':3*WINDOW+47,
                                  'sample_only_layout_evidence':True,'operational_directories_not_traversed':sorted(OPERATIONAL_DIRS)},
             'verification':{'method':'SHA256 twice for inspected binaries/backups; lstat stamps for enumerated entries',
                             'hash_verified_files':verified,'first_hash_bytes':hash_bytes,'second_hash_bytes':rehash_bytes,
                             'stamp_entries':len(before),'stamp_only_entries':len(before)-sum(bool(r['sha256']) for r in rows),
                             'changed_paths':changed,'errors':errors,'passed':not changed and not errors},
             'timings_seconds':{'enumeration':t1-t0,'inspection_and_first_hash':t2-t1,'rehash_and_rescan':t3-t2,'discovery_total':t3-t0}}
    return summary,rows

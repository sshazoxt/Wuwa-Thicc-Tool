"""Read-only authored range validation shared by 114/114A and 02L-C."""
import hashlib
from pathlib import Path
import numpy as np
from physical_mesh_association import MAX_VERTICES, MAX_TRIANGLES, CHUNK, BudgetError
TOTAL_TRIANGLE_BUDGET = 60_000_000

def binding(src,report,draw,slot,stride=None):
    keys=draw['bindings'].get(slot,[])
    if not keys or any(k not in report['resource_paths'] for k in keys):raise ValueError('Unresolved '+slot)
    if stride is not None and any(report['resources'][k].get('stride')!=str(stride) for k in keys):raise ValueError('Unsupported '+slot+' stride')
    paths={src.path(report['resource_paths'][k]).relative_to(src.root).as_posix() for k in keys}
    if len(paths)!=1:raise ValueError('Ambiguous '+slot)
    return next(iter(paths))


def key_id(values):
    import json
    return hashlib.sha256(json.dumps(values,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def draw_geometry(src,report,d,budget,*,total_triangle_budget=None):
    if total_triangle_budget is None:total_triangle_budget=TOTAL_TRIANGLE_BUDGET
    from wwmi_draw_resources import normalize_dxgi_format
    pp=binding(src,report,d,'vb0',12);ip=binding(src,report,d,'ib')
    if src.root/pp!=Path(d['position']) or src.root/ip!=Path(d['index']):raise ValueError('Resolved address differs')
    fmts={normalize_dxgi_format(report['resources'][k].get('format','')) for k in d['bindings']['ib']}
    if len(fmts)!=1 or not fmts<={'R16_UINT','R32_UINT'}:raise ValueError('Unsupported/ambiguous index layout')
    width=2 if fmts=={'R16_UINT'} else 4
    start,count,base=(d[k] for k in ('start','count','base_vertex'))
    if start<0 or count<=0 or count%3:raise ValueError('Invalid DrawIndexed range')
    k=(pp,ip,width,start,count,base)
    if k in budget['ranges']:return budget['ranges'][k]
    if count//3>MAX_TRIANGLES or budget['triangles']+count//3>total_triangle_budget:raise BudgetError('draw_triangle_budget')
    p=src.array(pp,'<f4');i=src.array(ip,'<u2' if width==2 else '<u4')
    if len(p)%3 or len(p)//3>MAX_VERTICES:raise ValueError('Unsupported Position size')
    p=p.reshape(-1,3)
    if start+count>len(i):raise ValueError('DrawIndexed range outside buffer')
    # Avoid signed overflow on malformed INI values before NumPy addition.
    if abs(base)>2**32:raise ValueError('Base vertex outside address range')
    t=i[start:start+count].astype(np.int64)+base
    if t.min()<0 or t.max()>=len(p):raise ValueError('Invalid DrawIndexed vertex reference')
    ids=np.unique(t);degenerate=0
    for offset in range(0,count//3,CHUNK):
        tri=t.reshape(-1,3)[offset:offset+CHUNK];q=p[tri].astype(np.float64)
        if not np.isfinite(q).all():raise ValueError('Non-finite referenced Position')
        degenerate+=int(np.count_nonzero(np.linalg.norm(np.cross(q[:,1]-q[:,0],q[:,2]-q[:,0]),axis=1)==0))
    budget['triangles']+=count//3
    ph=src.digest(src.root/pp);ih=src.digest(src.root/ip)
    rid=key_id(['Current',pp,ph,12,ip,ih,width,start,count,base])
    row=dict(id=rid,position=pp,index=ip,index_width_bytes=width,position_stride_bytes=12,position_offset_bytes=0,index_offset_bytes=0,start=start,count=count,base_vertex=base,position_sha256=ph,index_sha256=ih,vertices=len(p),referenced_vertices=len(ids),triangles=count//3,degenerate_triangles=degenerate)
    # Degenerate-only ranges are valid addresses but not renderable surfaces.
    row['renderable']=degenerate<count//3
    budget['ranges'][k]=row
    return row


def eligibility(d):
    """Deliberately narrow evidence gate: the observed 114 failure class only."""
    from wwmi_draw_resources import proven_unreachable
    if proven_unreachable(d) or d.get('validation') == 'unreachable':
        return 'unreachable'
    c = d.get('conditional_binding', {})
    if (d.get('validation') != 'ambiguous_binding' or
            c.get('reason') != 'runtime_or_unsupported_guard' or
            c.get('authored_validation') not in ('valid', 'size_validated') or
            c.get('variants') != 0):
        return 'outside_recovery_scope'
    for slot, address in (('vb0', 'position'), ('ib', 'index')):
        keys = d.get('bindings', {}).get(slot, [])
        if len(keys) != 1 or not keys[0] or not d.get(address):
            return 'ambiguous_or_missing_' + slot
    return 'eligible'



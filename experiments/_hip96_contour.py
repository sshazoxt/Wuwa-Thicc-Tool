"""Experiment 96: a constrained *global* upper-hip contour, no production imports.

A degree-18 Bernstein polynomial is fitted to each side, with exact nodal
constraints and a single allowed convex->concave transition. Its correction
relative to the fitted baseline has zero value, first and second derivatives
at both endpoints. No mesh smoothing, local bumps, or independent segment joins.
"""
from dataclasses import dataclass
import numpy as np
from scipy.special import comb
from scipy.optimize import linprog, minimize, LinearConstraint

N = 18
NODES = np.array([0., .25, .5, .75, 1.])
GRID = np.linspace(0., 1., 201)


def bernstein(t, degree=N):
    t = np.asarray(t, dtype=float).reshape(-1, 1)
    k = np.arange(degree + 1)
    return comb(degree, k) * t**k * (1.-t)**(degree-k)


E = bernstein(NODES)
B = bernstein(GRID)
D1 = np.diff(np.eye(N+1), axis=0)
D2 = np.diff(np.eye(N+1), n=2, axis=0)
D3 = np.diff(np.eye(N+1), n=3, axis=0)
# Integrated squared third derivative: discourage changes of curvature, not just
# discontinuities. Normalize derivative weights in the same anatomical t frame.
J = bernstein(GRID, N-3) @ D3
Q = B.T @ B / len(GRID) + 0.000001 * (N*(N-1)*(N-2))**2 * (J.T @ J / len(GRID)) + 1e-10*np.eye(N+1)


def constraints(split):
    """Nonnegative slopes and at most one convex -> concave sign transition.

    Bernstein's variation-diminishing property bounds the number of sign
    changes of the second derivative. It does not require every segment to
    have a separate extremum or impose a flat tangent at the groin.
    """
    signs = np.r_[np.ones(split), -np.ones(len(D2)-split)]
    return np.vstack([D1, D2 * signs[:, None]])


# For a correction preserve coefficients 0..2 and N-2..N. This preserves
# value, slope and curvature of the reference polynomial at both anchors.
END = np.eye(N+1)[[0,1,2,N-2,N-1,N]]
MID = E[1:4]


def _fit(equal, target, desired, *, preferred=None, optimize=True):
    """Feasibility first, then a globally regularized quadratic fit.

    No clipping of the curve after fitting (would break continuity).
    """
    desired = np.asarray(desired, float)
    rhs = B.T @ desired / len(GRID)
    if preferred is None:
        order = sorted(range(len(D2)+1), key=lambda k: abs(k-len(D2)/2))
    else:
        order = sorted(range(len(D2)+1), key=lambda k: abs(k-preferred))
    best = None
    for split in order:
        M = constraints(split)
        r = linprog(np.zeros(N+1), A_ub=-M, b_ub=np.zeros(len(M)),
                    A_eq=equal, b_eq=target, bounds=[(None,None)]*(N+1),
                    method='highs')
        if not r.success:
            continue
        if not optimize:
            return r.x, split
        def fun(x):
            return float(x @ Q @ x - 2*rhs @ x)
        fit = minimize(fun, r.x, jac=lambda x: 2*(Q @ x-rhs),
                       constraints=[LinearConstraint(equal,target,target),
                                    LinearConstraint(M,0,np.inf)],
                       method='SLSQP', options={'maxiter':200,'ftol':1e-12})
        x = fit.x
        if (not fit.success or not np.isfinite(x).all() or
                np.max(abs(equal @ x-target))>2e-7 or np.min(M @ x)<-2e-7):
            # Do not accept a feasible but potentially angular LP result.
            continue
        score = fun(x)
        if best is None or score<best[0]:
            best = score, x, split
    return None if best is None else (best[1],best[2])


@dataclass
class Reference:
    t: np.ndarray
    width: np.ndarray
    nodes: np.ndarray
    coef: np.ndarray
    split: int
    span: float
    offset: float
    fit_error: float

    @classmethod
    def make(cls, t, width):
        t = np.asarray(t,float); width = np.asarray(width,float)
        if (t.ndim!=1 or t.shape!=width.shape or len(t)<21 or
                not np.isfinite(t).all() or not np.isfinite(width).all() or
                not np.all(np.diff(t)>0) or t[0]!=0 or t[-1]!=1 or
                np.any(width<=0)):
            raise ValueError('Insufficient bilateral upper-hip Skin sections')
        nodes = np.interp(NODES,t,width)
        offset = float(nodes[0]); span = float(nodes[-1]-offset)
        if span<=max(.02*offset,1e-5):
            raise ValueError('Groin anchor is not wider than waist; no valid upper-hip interval')
        v = (nodes-offset)/span
        if np.any(np.diff(v)<=1e-6):
            raise ValueError('ADS baseline nodes are not increasing toward the groin. No constrained profile can keep these anchors and all zero-control nodes.')
        desired = (np.interp(GRID,t,width)-offset)/span
        fit = _fit(E,v,desired)
        if fit is None:
            raise ValueError('Baseline does not admit a single-transition monotone contour through its five nodes')
        coef, split = fit
        err = float(np.max(abs(B@coef-desired))*span)
        return cls(t,width,nodes,coef,split,span,offset,err)

    def requested(self, percentages):
        p = np.asarray(percentages,float)/100.
        if p.shape!=(3,) or not np.isfinite(p).all() or np.max(abs(p))>1:
            raise ValueError('P1/P2/P3 must each be within -100..100')
        w = self.nodes[1:4]
        # Positive is fraction of distance to the fixed maximum; negative is
        # fraction of distance to the fixed origin. No absolute cm constants.
        return p*np.where(p>=0,self.nodes[-1]-w,w-self.nodes[0])

    def target(self, delta, alpha=1., optimize=True):
        v = (self.nodes[1:4]-self.offset+alpha*delta)/self.span
        # Zero controls do not solve or modify any baseline coefficient.
        if not np.any(delta) or alpha==0:
            return self.coef.copy(), self.split
        if np.any(np.diff(np.r_[0.,v,1.])<=1e-7):
            return None
        target = np.r_[END @ self.coef,v]
        desired = B @ self.coef + np.interp(GRID,NODES,np.r_[0.,alpha*delta/self.span,0.])
        return _fit(np.vstack([END,MID]),target,desired,preferred=self.split,optimize=optimize)


@dataclass
class Profile:
    reference: Reference
    coef: np.ndarray
    split: int
    requested: np.ndarray
    alpha: float

    def delta(self,t):
        t = np.asarray(t,float); out = np.zeros_like(t)
        m = (t>0)&(t<1)
        out[m] = bernstein(t[m]) @ (self.coef-self.reference.coef) * self.reference.span
        return out

    def base_width(self,t):
        return self.reference.offset + self.reference.span*(bernstein(t) @ self.reference.coef)

    def report(self):
        r=self.reference; target=r.offset+r.span*(E@self.coef)
        slope=N*(bernstein(GRID,N-1) @ np.diff(self.coef))*r.span
        curvature=N*(N-1)*(bernstein(GRID,N-2) @ np.diff(self.coef,n=2))*r.span
        # Ignore numerical zero when counting sign changes.
        sign=np.sign(curvature[np.abs(curvature)>max(r.span*1e-6,1e-8)])
        d=self.coef-r.coef
        return dict(base_nodes=r.nodes.tolist(),requested_nodes=(r.nodes+np.r_[0.,self.requested,0.]).tolist(),
                    effective_nodes=target.tolist(),base_fit_max_error_cm=r.fit_error,
                    minimum_slope=float(slope.min()),max_abs_curvature=float(np.max(abs(curvature))),
                    curvature_sign_changes=int(np.count_nonzero(np.diff(sign))),
                    endpoint_c2_error=float(np.max(abs(END@d))*r.span),
                    normalized_coefficients=self.coef.tolist(),inflection_partition=self.split)


def solve_pair(refs, percentages):
    """Common visible limit on both sides. Exact requested nodes if feasible.

    If not feasible, back off along the same requested direction on both sides.
    Do not silently clamp individual nodes. The effective values are reported.
    """
    req = [r.requested(percentages) for r in refs]
    if not np.any(percentages):
        return [Profile(r,r.coef.copy(),r.split,d,1.) for r,d in zip(refs,req)],1.
    def attempt(a,opt):
        out=[]
        for r,d in zip(refs,req):
            fit=r.target(d,a,optimize=opt)
            if fit is None:return None
            out.append(fit)
        return out
    fits=attempt(1.,True); alpha=1.
    if fits is None:
        lo,hi=0.,1.
        # Feasibility may vary with the inflection partition; this is a
        # conservative backoff, not a proof of global maximal feasible alpha.
        for _ in range(11):
            m=(lo+hi)/2
            if attempt(m,False) is None:hi=m
            else:lo=m
        alpha=lo
        fits=attempt(alpha,True)
        while fits is None and alpha>1e-5:
            alpha*=.8; fits=attempt(alpha,True)
        if fits is None or alpha<.005:
            raise ValueError('The requested point combination cannot be realized smoothly. Move the neighboring controls in the same direction or reduce the request.')
    return [Profile(r,x,k,d,alpha) for r,(x,k),d in zip(refs,fits,req)],alpha


def section_widths(positions, faces, heights, center):
    """Exact triangle/plane intersections, with linear interpolation of edges.

    `faces` must be active anatomical Skin, with arms already excluded.
    `center` maps Z to the anatomical X midline; returns +X and -X halfwidths.
    """
    tri=np.asarray(positions,float)[np.asarray(faces,int)]
    low=tri[:,:,2].min(1); high=tri[:,:,2].max(1)
    rows=[]
    for h in heights:
        f=tri[(low<=h)&(high>=h)]
        xx=[]
        for a,b in ((0,1),(1,2),(2,0)):
            A,C=f[:,a],f[:,b]; za,zb=A[:,2],C[:,2]
            m=((za<h)&(zb>h))|((za>h)&(zb<h))
            xx.append(A[m,0]+(h-za[m])/(zb[m]-za[m])*(C[m,0]-A[m,0]))
            xx.append(A[za==h,0])
        x=np.concatenate(xx)-float(center(h))
        rows.append([x.max(),-x.min()] if len(x) else [np.nan,np.nan])
    a=np.asarray(rows,float)
    if not np.isfinite(a).all() or np.any(a<=0):
        raise ValueError('Missing or invalid Skin contour at a sampled height')
    return a


def apply_profiles(base, center, waist, groin, profiles, mobility):
    """One bilateral lateral stretch shared by Skin and Clothing.

    This preserves X ordering at each slice for fully mobile vertices, leaves Y/Z
    bit-exact, and uses the production mobility/seam guard for protected regions.
    """
    base=np.asarray(base,dtype=np.float32)
    q=base.copy(); z=base[:,2].astype(float)
    t=(waist-z)/(waist-groin)
    m=(t>0)&(t<1)&(mobility>0)
    ids=np.flatnonzero(m)
    if not len(ids):return q
    mid=np.asarray(center(z[ids]),float)
    x=base[ids,0].astype(float)-mid
    for j,side in enumerate((1,-1)):
        mask=side*x>0; ii=ids[mask]; tt=t[ii]
        if not len(ii):continue
        prof=profiles[j]; delta=prof.delta(tt)
        w=prof.base_width(tt)
        if np.any(w<=0) or np.any(1+delta/w<=0):
            raise ValueError('Nonpositive lateral scale')
        q[ii,0]=base[ii,0]+x[mask]*(delta/w)*mobility[ii]
    if not np.isfinite(q).all():raise ValueError('Non-finite geometry')
    return q


def mesh_quality(base,q,faces):
    """Relative triangle diagnostics, not a full self-intersection test."""
    f=np.asarray(faces,int); f=f[np.any(np.any(base[f]!=q[f],axis=2),axis=1)]
    if not len(f):return dict(changed_faces=0,normal_reversals=0,collapsed=0,max_edge_stretch=1.,min_edge_ratio=1.)
    a=base[f].astype(float); b=q[f].astype(float)
    ea=a[:,[1,2,0]]-a; eb=b[:,[1,2,0]]-b
    la=np.linalg.norm(ea,axis=2); lb=np.linalg.norm(eb,axis=2)
    na=np.cross(ea[:,0],-ea[:,2]); nb=np.cross(eb[:,0],-eb[:,2]); aa=np.linalg.norm(na,axis=1); ab=np.linalg.norm(nb,axis=1)
    good=aa>1e-8; valid=la>1e-6; ratio=lb[valid]/la[valid]
    return dict(changed_faces=int(len(f)),normal_reversals=int(np.count_nonzero(good & ((na*nb).sum(1)<0))),
                collapsed=int(np.count_nonzero(good & (ab<aa*1e-3))),
                max_edge_stretch=float(ratio.max(initial=1.)),min_edge_ratio=float(ratio.min(initial=1.)))

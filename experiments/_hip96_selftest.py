"""Headless numerical regression; run with Python from the repository root.
No production engine or mod files are read. Not an Experiment Workspace entry.
"""
import numpy as np
from _hip96_contour import GRID, Reference, solve_pair, section_widths, apply_profiles, mesh_quality


def main():
    # Two slightly asymmetric continuous sections, tessellated into one shell.
    # No human-specific constants enter the solver.
    z0,z1=0.,24.
    tt=np.linspace(0,1,201);angles=np.linspace(0,2*np.pi,97,endpoint=False)
    r=8+16*(tt*tt*(3-2*tt));x=r[:,None]*np.cos(angles)[None,:];y=8*np.sin(angles)[None,:]+np.zeros_like(x)
    p=np.stack([x,y,np.broadcast_to((z1-tt*(z1-z0))[:,None],x.shape)],axis=-1).reshape(-1,3).astype('f4')
    n=len(angles);f=[]
    for i in range(len(tt)-1):
        a=i*n;b=(i+1)*n
        for j in range(n):
            k=(j+1)%n;f.extend([(a+j,a+k,b+k),(a+j,b+k,b+j)])
    f=np.array(f);center=lambda z:np.zeros_like(z);mob=np.ones(len(p));w0=section_widths(p,f,z1-GRID*(z1-z0),center)
    refs=[Reference.make(GRID,w0[:,i]) for i in range(2)]
    for case in ([0,0,0],[25,40,20],[40,40,40],[-20,-20,-20],[80,10,80],[0,60,0]):
        ps,alpha=solve_pair(refs,case);q=apply_profiles(p,center,z1,z0,ps,mob);w=section_widths(q,f,z1-GRID*(z1-z0),center)
        assert np.array_equal(p[:,1:],q[:,1:]);assert np.array_equal(p[(p[:,2]>=z1)|(p[:,2]<=z0)],q[(p[:,2]>=z1)|(p[:,2]<=z0)])
        if not any(case):assert np.array_equal(q,p)
        for r in ps:
            report=r.report();assert report['endpoint_c2_error']<1e-7 and report['minimum_slope']>=-1e-5 and report['curvature_sign_changes']<=1
        expected=np.column_stack([r.report()['effective_nodes'] for r in ps]);assert np.max(abs(w[::50]-expected))<.01
        quality=mesh_quality(p,q,f);assert not quality['collapsed'] and not quality['normal_reversals']
        print('[96 self-test]',case,'effective',np.round(np.asarray(case)*alpha,2).tolist(),'node error',float(np.max(abs(w[::50]-expected))),flush=True)
    print('===== EXPERIMENT 96 - NUMERICAL SELF-TEST COMPLETED =====',flush=True)
if __name__=='__main__':main()

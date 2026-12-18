"""Small, side-effect-free building blocks for experiments on users' own models."""
import numpy as np
from .splats import camera,render

def project(points,cam):
    """Return zero-based (column, row) sample positions plus a valid mask."""
    w,h,fx,fy,cx,cy,near,_,M=camera(cam)
    p=np.asarray(points,dtype=np.float64)
    if p.ndim!=2 or p.shape[1]!=3 or not np.isfinite(p).all():raise ValueError('Expected finite Nx3 centers')
    q=p@M[:,:3].T+M[:,3]
    ok=q[:,2]>near
    xy=np.full((len(p),2),np.nan)
    xy[ok]=q[ok,:2]/q[ok,2,None]*[fx,fy]+[cx-.5,cy-.5]
    ok&=((xy>=0)&(xy<=[w-1,h-1])).all(1)
    return xy,ok

def sample(image,xy):
    """Bilinear sampling at valid subpixel positions. Input may be HxW or HxWxC."""
    a=np.asarray(image)
    if a.ndim not in (2,3):raise ValueError('Expected HxW or HxWxC')
    h,w=a.shape[:2]
    xy=np.asarray(xy,float)
    if xy.ndim!=2 or xy.shape[1]!=2 or not np.all((xy>=0)&(xy<=[w-1,h-1])):raise ValueError('Outside image')
    x,y=np.floor(xy).astype(np.intp).T
    u,v=xy[:,0]-x,xy[:,1]-y
    if a.ndim==3:u=u[:,None];v=v[:,None]
    X=np.minimum(x+1,w-1);Y=np.minimum(y+1,h-1)
    return (1-v)*((1-u)*a[y,x]+u*a[y,X])+v*((1-u)*a[Y,x]+u*a[Y,X])

def visibility(g,selected,cam):
    """Screen contribution of a group in context, including occlusion by other splats."""
    z=np.asarray(selected)
    if z.dtype!=np.bool_ or z.shape!=(len(g),):raise ValueError('Expected a boolean selector')
    # Discard direction-dependent colours only. Black occluders still absorb light.
    a=np.asarray(g)[:,:14].copy()
    a[:,10:13]=z[:,None]
    return render(a,dict(cam,background=[0,0,0]))[:,:,0].copy()

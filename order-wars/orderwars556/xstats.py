"""Numbers behind the Day X-ray and Speed Test screens. Plain numpy on arrays, so the simulated day runs through exactly the same code as real days."""
import numpy as np
US,MS,S=10**3,10**6,10**9
GAP=np.r_[0,np.logspace(1,10,46)]                                                      # 0-10 ns, then 5 bins per decade up to 10 s
LAT=[0,.5,1,1.5,2,2.5,3,3.5,4,4.5,5,6,7,8,10,12,15,20,30,50]                     # reaction times, ms
SIG=[("1 ms",MS),("10 ms",10*MS),("100 ms",100*MS),("1 second",S),("10 seconds",10*S),("1 minute",60*S),("5 minutes",300*S)]
TICK=dict(NQ=.25,NASDAQ=.01)
rnd=lambda a,k=4:[None if not np.isfinite(v) else round(float(v),k) for v in np.asarray(a,float)]
def asof(t,x): return np.searchsorted(t,x,"right")-1
def share(x,w=None):
    h=np.histogram(np.clip(x,0,GAP[-1]*.999),GAP,weights=w)[0]; return rnd(100*h/max(1,h.sum()),3)
def book(t,q):
    """last quote at each timestamp, two-sided books only. q = bid, bid size, ask, ask size"""
    k=(q[:,0]>0)&(q[:,2]>q[:,0])&(q[:,1]>0)&(q[:,3]>0); t,q=t[k],q[k]; l=np.r_[t[1:]!=t[:-1],True] if len(t) else k[:0]; return t[l],q[l]
def one(nm,t,q,lo,hi):
    """t: every message time; q: (times, quotes)"""
    o={}; g=np.diff(t[(t>=lo)&(t<hi)]); o["gap"]=share(g); o["gap_med"]=float(np.median(g)) if len(g) else None
    if q is None: return o
    qt,qq=q; m=(qq[:,0]+qq[:,2])/2; c=np.r_[True,np.diff(m)!=0]; ct,cm=qt[c],m[c]; k=(ct>=lo)&(ct<hi); life=np.diff(np.r_[ct[k],hi]); o["life"]=share(life); o["life_med"]=float(np.median(life)) if len(life) else None
    k=(qt>=lo)&(qt<hi); w=np.diff(np.r_[qt[k],hi]); n=np.clip(np.round((qq[k,2]-qq[k,0])/TICK[nm]),1,10).astype(int); s=np.bincount(n,weights=w,minlength=11)[1:]; o["spread"]=rnd(100*s/s.sum(),2)
    x=np.arange(lo+S,hi-S,100*MS); i=asof(qt,x); ok=i>=0; x,i=x[ok],i[ok]; b=(qq[i,1]-qq[i,3])/(qq[i,1]+qq[i,3]); j=np.searchsorted(ct,x,"right"); ok=j<len(ct); up=cm[j[ok]]>m[i[ok]]; z=np.minimum(9,((b[ok]+1)*5).astype(int)); cnt=np.bincount(z,minlength=10)
    o["imb"]=rnd(np.where(cnt>=30,100*np.bincount(z,weights=up,minlength=10)/np.maximum(cnt,1),np.nan),1); o["imb_n"]=cnt.tolist()
    v=[]
    for _,d in SIG: i=asof(qt,np.arange(lo+60*S,hi+1,d)); r=np.diff(np.log(m[np.maximum(i,0)])); v.append(100*np.sqrt((r**2).sum()))
    o["vol"]=rnd(v,3); return o
def speed(B,q):
    """After each NQ burst: is the QQQ price from before the burst still there, and how much of the move is left after paying the spread?"""
    t,qq=q; T0=np.array([b[0] for b in B]); d=np.array([b[1] for b in B])
    if not len(T0): return None
    col=lambda i:np.where(d>0,qq[i,2],qq[i,0]); i0=np.maximum(asof(t,T0),0); p0=col(i0); i1=np.maximum(asof(t,T0+100*MS),0); m1=(qq[i1,0]+qq[i1,2])/2; here=[]; left=[]; gain=[]
    for L in LAT:
        p=col(np.maximum(asof(t,T0+int(L*MS)),0)); here.append(100*np.mean((p-p0)*d<=1e-9)); e=1e4*d*(m1-p)/p; left.append(e.mean()); gain.append(100*np.mean(e>0))
    return dict(n=len(T0),here=rnd(here,1),left=rnd(left,3),gain=rnd(gain,1))
def xray(day,parts,B,lo,hi):
    """parts: name -> (message times, (quote times, quotes) or None)"""
    return dict(day=day,bins=rnd(GAP,1),lat=LAT,scales=[s for s,_ in SIG],sym={k:one(k,t,q,lo,hi) for k,(t,q) in parts.items()},speed=speed(B,parts["NASDAQ"][1]) if B else None)

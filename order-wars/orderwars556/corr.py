"""python3 corr.py 20250407 ...  (no dates = every day) -> data/corr_<day>.js
1. Correlation matrix of mid-price returns at five time scales.  2. Lead-lag: correlation of each symbol's 1 ms return with NQ's, shifted -20..+20 ms."""
import sys, time; from engine import *; from config import CORR
SC=[("10 ms",10),("100 ms",100),("1 second",1000),("10 seconds",10000),("1 minute",60000)]; LAG=list(range(-20,21))
def grid(day,s,lo,hi):
    G=np.arange(lo,hi+1,MS)
    if s in ("NQ","ES"):
        if not has("cme_quotes",day): return None
        t=rd("cme_quotes",day,["ts_event_ns","bid_px_00","ask_px_00"],(F("symbol")==s)&(T>=lo-60*S)&(T<=hi)); c=("bid_px_00","ask_px_00")
    else: t=rd("nasdaq",day,["ts_event_ns","bid_px","ask_px"],(F("symbol")==s)&(F("type")=="Q")&(T>=lo-60*S)&(T<=hi)); c=("bid_px","ask_px")
    if t.num_rows<1000: return None
    x=num(t,"ts_event_ns",pa.int64()); o=np.argsort(x,kind="stable"); x,m,_=mids(x[o],num(t,c[0])[o],num(t,c[1])[o])
    if not len(x): return None
    i=np.maximum(np.searchsorted(x,G,"right")-1,0); return np.log(m)[i]
def corr_day(day):
    lo,hi=ns(day,"09:30:00"),ns(day,"16:00:00"); R={n:[] for n,_ in SC}; sy=[]; ll=[]; nq=None
    for s in CORR:
        g=grid(day,s,lo,hi)
        if g is None: continue
        sy.append(s)
        for n,k in SC: R[n].append(np.diff(g[::k]).astype(np.float32))
        r=np.diff(g).astype(np.float32); r-=r.mean(); sd=float(np.sqrt((r**2).mean()))
        if s=="NQ": nq=(r,sd)
        if nq is not None and sd>0:
            a,n=nq[0],len(r); ll.append([s,[round(float(np.dot(a[max(0,-L):n-max(0,L)],r[max(0,L):n-max(0,-L)])/n/nq[1]/sd),5) for L in LAG]])
    return dict(day=day,syms=sy,scales=[n for n,_ in SC],m={n:[[round(float(v),3) if np.isfinite(v) else None for v in row] for row in np.atleast_2d(np.corrcoef(np.stack(R[n])))] for n,_ in SC},lag=LAG,lead=ll)
def manifest(): open(HERE+"/data/corrdays.js","w").write("window.CORRDAYS="+json.dumps(sorted(re.search(r"\d{8}",f)[0] for f in glob.glob(HERE+"/data/corr_*.js")))+";\n")
if __name__=="__main__":
    for d in sys.argv[1:] or all_days():
        if os.path.exists(f"{HERE}/data/corr_{d}.js") and not sys.argv[1:]: continue
        t=time.time(); o=clean(corr_day(d)); js(f"corr_{d}","CORR",d,o); manifest(); i=o["syms"].index; m=o["m"]; print(d,len(o["syms"]),"symbols", {n:m[n][i("QQQ")][i("NVDA")] for n in m},"peak lag",{s:o["lag"][int(np.argmax(np.abs(v)))] for s,v in o["lead"]},f"{time.time()-t:.0f} s",flush=True)

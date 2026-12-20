"""python3 xray.py [days]   -> data/xray_*.js for the Day X-ray and Speed Test screens (no days = every day already built)."""
import sys, time; from engine import *; import xstats
def xray_day(day,sym="QQQ"):
    lo,hi=ns(day,"09:30:00"),ns(day,"16:00:00"); P={}; B=[]
    for nm in ("NQ","NASDAQ","IEX"):
        t,r=messages(day,lo-60*S,hi,sym,(nm,))
        if not len(t): continue
        q=None if nm=="IEX" else xstats.book(t[(k:=r[:,1]==0)],r[k][:,2:6]); P[nm]=(t,q); del r
        if nm=="NQ": m=(q[1][:,0]+q[1][:,2])/2; c=np.r_[True,m[1:]!=m[:-1]]; B=bursts(q[0][c],m[c],2.5,lo,hi)
    return clean(xstats.xray(day,P,B,lo,hi))
def manifest(): d=sorted(os.path.basename(f)[5:13] for f in glob.glob(HERE+"/data/xray_*.js")); open(HERE+"/data/xraydays.js","w").write("window.XRAYDAYS="+json.dumps(d)+";\n"); return d
if __name__=="__main__":
    for d in sys.argv[1:] or sorted(os.path.basename(f)[4:12] for f in glob.glob(HERE+"/data/day_*.js")):
        if len(sys.argv)<2 and os.path.exists(f"{HERE}/data/xray_{d}.js"): continue
        t=time.time(); o=xray_day(d); js(f"xray_{d}","XRAY",d,o); manifest(); print(d,o["speed"] and {k:o["speed"][k] for k in("n","here","left")},f"{time.time()-t:.0f} s",flush=True)

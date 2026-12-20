"""python3 publish.py   -> results/, the finished numbers for every day, safe to share on GitHub.
Only whole-day totals, averages, shares and correlations, plus half-hour averages of activity. No messages, quotes, trades, prices or signal times leave data/."""
import json, os, glob, csv, numpy as np
HERE=os.path.dirname(os.path.abspath(__file__)); OUT=HERE+"/results"
KEEP=("messages","peak_s","peak_ms","gap_us","same_us","trades","volume","trade_size","buy_share","per_trade","spread_bps","touch","moves")
def read(f): s=open(f).read(); return json.loads(s[s.index("]=")+2:s.rindex(";")])
sig=lambda v,n=4:None if v is None or not np.isfinite(v) else (int(v) if v==int(v) else float(f"{v:.{n}g}"))
half=lambda a:[sig(float(np.mean(a[i:i+30]))) for i in range(0,390,30)]
def flow10(m):
    """minutes sorted by buying pressure, in ten equal groups: average pressure and average price change"""
    k="NQ" if "NQ_flow" in m else "NASDAQ"; f=np.array(m[k+"_flow"],float); p=np.array([np.nan if v is None else v for v in m[k+"_mid"]],float); r=np.r_[np.nan,1e4*(p[1:]/p[:-1]-1)]; ok=np.isfinite(r); f,r=f[ok],r[ok]; o=np.argsort(f,kind="stable")
    return dict(k=k,r=sig(float(np.corrcoef(f,r)[0,1]),3),pts=[[sig(float(f[g].mean()),3),sig(float(r[g].mean()),3)] for g in np.array_split(o,10)])
def day(o): return dict(day=o["day"],sym=o["sym"],vol=sig(o["vol"]),range=sig(o["range"]),move=sig(o["move"],3),bursts=o.get("bursts"),react_ms=sig(o["react_ms"],3) if o.get("react_ms") else None,react_share=sig(o.get("react_share")),stats={k:{a:sig(s[a]) for a in KEEP if a in s} for k,s in o["stats"].items()},min={k:half(v) for k,v in dict(o["min"],burst_min=o.get("burst_min")).items() if v and (k.endswith(("_msg","_spr")) or k=="burst_min")},flow10=flow10(o["min"]))
def main():
    os.makedirs(OUT,exist_ok=True); g=lambda p:{os.path.basename(f)[len(p):-3]:read(f) for f in sorted(glob.glob(f"{HERE}/data/{p}2*.js"))}; D={k:day(v) for k,v in g("day_").items()}; R=dict(day=D,xray=g("xray_"),corr=g("corr_")); x="// Finished numbers only: no messages, quotes, trades or prices. Written by publish.py.\nwindow.RESULTS="+json.dumps(R,separators=(",",":"),allow_nan=False)+";\n"
    for name,var in (("campaign","CAMPAIGN"),("ripple","RIPPLE")):
        f=f"{HERE}/data/{name}.js"
        if not os.path.exists(f): continue
        s=open(f).read(); o=json.loads(s[s.index("=")+1:].rstrip().rstrip(";"))
        if name=="ripple": o["events"]=[]
        else: [d.pop("close",None) for d in o["days"]]
        x+=f"window.{var}={json.dumps(o,separators=(',',':'))};\n"
    open(OUT+"/results.js","w").write(x); cols=["day","volatility_pct","high_low_pct","open_close_pct","nq_bursts","qqq_first_reaction_ms"]+[f"{e}_{c}" for e in("nq","qqq_nasdaq","qqq_iex") for c in KEEP]
    with open(OUT+"/daily_statistics.csv","w",newline="") as f:
        w=csv.writer(f); w.writerow(cols); [w.writerow([d["day"],d["vol"],d["range"],d["move"],d["bursts"],d["react_ms"]]+[d["stats"].get(e,{}).get(c) for e in("NQ","NASDAQ","IEX") for c in KEEP]) for d in D.values()]
    print(len(R["day"]),"days,",len(R["xray"]),"X-rays,",len(R["corr"]),"correlation days,",round(os.path.getsize(OUT+"/results.js")/1e6,2),"MB")
if __name__=="__main__": main()

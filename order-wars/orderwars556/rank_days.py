"""Rank every day by QQQ realized volatility (5-minute returns, 09:30-16:00, Nasdaq mid). Writes day_stats.csv (summary numbers only)."""
import sys, os, glob, re, numpy as np, pandas as pd, pyarrow as pa, pyarrow.compute as C, pyarrow.dataset as ds, datetime as D
from zoneinfo import ZoneInfo
H=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.abspath(os.environ.get("FIN556_DATA",H+"/..")); F=C.field; S=10**9; NY=ZoneInfo("America/New_York"); out=[]
for f in sorted(glob.glob(ROOT+"/pull_local/stage/ticks_*")):
    d=re.search(r"\d{8}",f)[0]; b=D.datetime.strptime(d,"%Y%m%d").replace(tzinfo=NY); lo=int(b.replace(hour=9,minute=30).timestamp())*S; hi=int(b.replace(hour=16).timestamp())*S
    t=ds.dataset(f).to_table(columns=["ts_event_ns","bid_px","ask_px"],filter=(F("symbol")=="QQQ")&(F("type")=="Q")&(F("bid_px")>0)&(F("ask_px")>F("bid_px"))&(F("ts_event_ns")>=lo-60*S)&(F("ts_event_ns")<=hi))
    x=C.cast(t["ts_event_ns"],pa.int64()).to_numpy(); o=np.argsort(x,kind="stable"); x=x[o]; m=((t["bid_px"].to_numpy()+t["ask_px"].to_numpy())/2)[o]; sp=(1e4*(t["ask_px"].to_numpy()-t["bid_px"].to_numpy()))[o]/m
    g=m[np.maximum(np.searchsorted(x,np.arange(lo,hi+1,300*S),"right")-1,0)]; r=np.diff(np.log(g)); k=x>=lo; w=np.diff(np.r_[x[k],hi])
    cme=os.path.exists(f"{ROOT}/cme_local/cme_l1_{d}.parquet"); iex=bool(glob.glob(f"{ROOT}/iex_local/**/*{d}*",recursive=True))
    out.append(dict(day=d,vol_day_pct=100*np.sqrt((r**2).sum()),range_pct=100*(m[k].max()/m[k].min()-1),move_pct=100*(g[-1]/g[0]-1),spread_bps=float((sp[k]*w).sum()/w.sum()),quotes=int(k.sum()),cme=cme,iex=iex)); print(d,flush=True)
pd.DataFrame(out).sort_values("vol_day_pct",ascending=False).to_csv(H+"/day_stats.csv",index=False,float_format="%.4f")

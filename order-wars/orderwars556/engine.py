"""Order Wars 556 engine: turns our parquet files into replays. Exchange timestamps are kept to the nanosecond."""
import os, glob, re, json, functools, datetime as D, numpy as np, pyarrow as pa, pyarrow.compute as C, pyarrow.dataset as ds
from zoneinfo import ZoneInfo
from config import FILES, DATA
HERE=os.path.dirname(os.path.abspath(__file__)); NY=ZoneInfo("America/New_York"); US,MS,S=10**3,10**6,10**9; F=C.field
CH={"NQ":0,"ES":1,"NASDAQ":2,"IEX":3}                     # channel numbers used in the replay files
def path(k,day): return FILES[k].format(day=day)
def has(k,day): return os.path.exists(path(k,day))
def all_days(): return sorted({m[0] for f in glob.glob(FILES["nasdaq"].format(day="*")) if (m:=re.search(r"\d{8}",os.path.basename(f)))})
def ns(day,hms):
    """'10:14:03.250' New York time -> nanoseconds"""
    h,m,s=(hms.split(":")+["0","0"])[:3]; a,_,b=s.partition("."); d=D.datetime.strptime(day,"%Y%m%d").replace(hour=int(h),minute=int(m),second=int(a or 0),tzinfo=NY)
    return int(d.timestamp())*S+int((b+"0"*9)[:9])
def hms(t,dp=3): d=D.datetime.fromtimestamp(t//S,NY); return d.strftime("%H:%M:%S")+(("."+f"{t%S:09d}"[:dp]) if dp else "")
def rd(k,day,cols,flt): return ds.dataset(path(k,day)).scanner(columns=cols,filter=flt,batch_readahead=4,fragment_readahead=1).to_table()
def num(t,c,ty=pa.float64()): return C.fill_null(C.cast(t[c],ty),0).to_numpy()
def side(t): v=t["aggressor"]; return np.where(np.asarray(C.fill_null(C.equal(v,"B"),False)),1,np.where(np.asarray(C.fill_null(C.equal(v,"S"),False)),-1,0))
T=F("ts_event_ns")
def messages(day,lo,hi,sym="QQQ",want=("NQ","ES","NASDAQ","IEX")):
    """Every message in [lo,hi): int64 ts and rows [ch, kind, ...]. Trades come before quotes at the same nanosecond, because the feed prints the trade and then the new quote.
    kind 0 quote: bid, bid size, ask, ask size | 1 buyer hit / -1 seller hit / 2 hidden: price, size | 3 IEX level: side, price, new size | 4 IEX trade, side not given: price, size"""
    out=[]; w=(T>=lo)&(T<hi); add=lambda t,pri,rows:out.append((t,np.full(len(t),pri),rows))
    cs=[s for s in ("NQ","ES") if s in want]
    if cs and has("cme_quotes",day):
        q=rd("cme_quotes",day,["ts_event_ns","symbol","bid_px_00","bid_sz_00","ask_px_00","ask_sz_00"],w&F("symbol").isin(cs)); r=rd("cme_trades",day,["ts_event_ns","symbol","price","size","aggressor"],w&F("symbol").isin(cs))
        for s in cs:
            a=q.filter(C.equal(q["symbol"],s)); n=a.num_rows; add(num(a,"ts_event_ns",pa.int64()),1,np.column_stack([np.full(n,CH[s]),np.zeros(n),*(num(a,c) for c in("bid_px_00","bid_sz_00","ask_px_00","ask_sz_00"))]))
            a=r.filter(C.equal(r["symbol"],s)); n=a.num_rows; add(num(a,"ts_event_ns",pa.int64()),0,np.column_stack([np.full(n,CH[s]),side(a),num(a,"price"),num(a,"size"),np.zeros(n),np.zeros(n)]))
    if "NASDAQ" in want and has("nasdaq",day):
        t=rd("nasdaq",day,["ts_event_ns","type","bid_px","bid_sz","ask_px","ask_sz","price","size","aggressor","kind"],w&(F("symbol")==sym))
        a=t.filter(C.equal(t["type"],"Q")); n=a.num_rows; add(num(a,"ts_event_ns",pa.int64()),1,np.column_stack([np.full(n,2),np.zeros(n),*(num(a,c) for c in("bid_px","bid_sz","ask_px","ask_sz"))]))
        a=t.filter(C.equal(t["type"],"T")); n=a.num_rows; h=np.asarray(C.fill_null(C.equal(a["kind"],"P"),False)); add(num(a,"ts_event_ns",pa.int64()),0,np.column_stack([np.full(n,2),np.where(h,2,side(a)),num(a,"price"),num(a,"size"),np.zeros(n),np.zeros(n)]))
    if "IEX" in want and has("iex_levels",day):
        a=rd("iex_levels",day,["ts_event_ns","side","price","size"],w&(F("symbol")==sym)); n=a.num_rows; add(num(a,"ts_event_ns",pa.int64()),1,np.column_stack([np.full(n,3),np.full(n,3),np.where(np.asarray(C.equal(a["side"],"B")),1,-1),num(a,"price"),num(a,"size"),np.zeros(n)]))
        a=rd("iex_ticks",day,["ts_event_ns","price","size","aggressor"],w&(F("symbol")==sym)&(F("type")=="T")); n=a.num_rows; add(num(a,"ts_event_ns",pa.int64()),0,np.column_stack([np.full(n,3),np.where(side(a)==0,4,side(a)),num(a,"price"),num(a,"size"),np.zeros(n),np.zeros(n)]))
    if not out: return np.zeros(0,np.int64),np.zeros((0,6))
    t,p,r=np.concatenate([o[0] for o in out]),np.concatenate([o[1] for o in out]),np.concatenate([o[2] for o in out]); o=np.lexsort((np.arange(len(t)),p,t)); return t[o],r[o]
def before(day,lo,sym):
    """Order books just before lo"""
    st={}
    for s in ("NQ","ES"):
        if not has("cme_quotes",day): break
        for back in (5,120,3600):
            a=rd("cme_quotes",day,["ts_event_ns","bid_px_00","bid_sz_00","ask_px_00","ask_sz_00"],(F("symbol")==s)&(T>=lo-back*S)&(T<lo))
            if a.num_rows: i=int(np.flatnonzero((x:=num(a,"ts_event_ns",pa.int64()))==x.max())[-1]); st[CH[s]]=[float(num(a,c)[i]) for c in("bid_px_00","bid_sz_00","ask_px_00","ask_sz_00")]; break
    for back in (5,120,3600):
        a=rd("nasdaq",day,["ts_event_ns","bid_px","bid_sz","ask_px","ask_sz"],(F("symbol")==sym)&(F("type")=="Q")&(T>=lo-back*S)&(T<lo))
        if a.num_rows: i=int(np.flatnonzero((x:=num(a,"ts_event_ns",pa.int64()))==x.max())[-1]); st[2]=[float(num(a,c)[i]) for c in("bid_px","bid_sz","ask_px","ask_sz")]; break
    bk={1:{},-1:{}}
    if has("iex_levels",day):
        a=rd("iex_levels",day,["ts_event_ns","side","price","size"],(F("symbol")==sym)&(T<lo)).to_pandas(); a=a.iloc[np.argsort(a.ts_event_ns.to_numpy(),kind="stable")].drop_duplicates(["side","price"],keep="last"); a=a[a["size"]>0]
        for s,k,up in (("B",1,False),("S",-1,True)): b=a[a.side==s].sort_values("price",ascending=up).head(40); bk[k]=[[float(p),int(z)] for p,z in zip(b.price,b["size"])]
    st[3]=[bk[1] or [],bk[-1] or []]; return st
def window(day,lo,dur=S,sym="QQQ",cap=60000):
    t,r=messages(day,lo,lo+dur,sym); cut=len(t)>cap
    if cut: dur=int(t[cap]-lo); t,r=t[:cap],r[:cap]
    num_=lambda v:int(v) if v==int(v) else round(float(v),4); ev=[]
    for a,b in zip((t-lo).tolist(),r.tolist()): ev.append([a,int(b[0]),int(b[1])]+[num_(v) for v in (b[2:] if b[1]==0 else b[2:5] if b[1]==3 else b[2:4])])
    return dict(day=day,sym=sym,t0=str(lo),t0_text=hms(lo,9),off=lo-ns(day,"00:00:00"),dur=dur,cut=cut,state=before(day,lo,sym),ev=ev)
# ---------- whole-day summary
def asof(t,v,x): i=np.searchsorted(t,x,"right")-1; r=v[np.maximum(i,0)].astype(float); r[i<0]=np.nan; return r
def mids(x,b,a):
    k=(b>0)&(a>b); x,b,a=x[k],b[k],a[k]; l=np.r_[x[1:]!=x[:-1],True] if len(x) else k[:0]; x,b,a=x[l],b[l],a[l]; return x,(a+b)/2,(a-b)/((a+b)/2)*1e4
def bursts(t,m,K,lo,hi,W=5*MS,gap=100*MS):
    """The report's definition: NQ mid moves at least K points within 5 ms; repeats within 100 ms are one burst. Pass mid CHANGES only."""
    j=np.searchsorted(t,t-W,"right")-1; mv=np.where(j>=0,m-m[np.maximum(j,0)],0.); o=[]
    for d in (1,-1):
        h=np.flatnonzero(mv*d>=K-1e-9)
        if len(h): h=h[np.r_[True,np.diff(t[h])>gap]]; h=h[(t[h]>=lo)&(t[h]<hi)]; o+=[(int(t[i]),d,float(abs(mv[i]))) for i in h]
    return sorted(o)
def first_reaction(t,m,T0,d,cap=250*MS):
    i=np.searchsorted(t,T0,"right"); b=m[max(i-1,0)]; j=np.searchsorted(t,T0+cap,"right"); h=np.flatnonzero((m[i:j]-b)*d>1e-9); return (int(t[i+h[0]])-T0)/MS if len(h) else None
def day_summary(day,sym="QQQ"):
    lo,hi=ns(day,"09:30:00"),ns(day,"16:00:00"); n=390; parts={}; o=dict(day=day,sym=sym,min={},stats={})
    for nm,ch in (("NQ",0),("NASDAQ",2),("IEX",3)):
        t,r=messages(day,lo-60*S,hi,sym,(nm,))
        if not len(t): continue
        k=t>=lo; tr=np.isin(r[:,1],(1,-1,2,4)); x=t[k]; b=((x-lo)//(60*S)).astype(int); o["min"][nm+"_msg"]=np.bincount(b,minlength=n).tolist(); g=np.diff(x)
        peak=lambda w:int(np.bincount(((x-lo)//w).astype(int)).max()); sz=r[k&tr][:,3]; sd=r[k&tr][:,1]; vb,vs=float(sz[sd==1].sum()),float(sz[sd==-1].sum())
        st=dict(messages=len(x),peak_s=peak(S),peak_ms=peak(MS),gap_us=float(np.median(g))/US,same_us=float((g<=US).mean()),trades=int((k&tr).sum()),volume=float(sz.sum()),trade_size=float(np.median(sz)) if len(sz) else None,buy_share=vb/(vb+vs) if vb+vs else None,per_trade=len(x)/max(1,int((k&tr).sum())))
        if ch!=3:
            q=r[:,1]==0; mt,mm,sp=mids(t[q],r[q,2],r[q,4]); one=t[q][(r[q,2]<=0)|(r[q,4]<=r[q,2])] if nm=="NQ" else None; G=np.arange(lo+60*S,hi+1,60*S); o["min"][nm+"_mid"]=[round(v,2) for v in asof(mt,mm,G-1).tolist()]; parts[nm]=(mt,mm,sp); parts[nm+"_one"]=one
            i=mt>=lo; w=np.diff(np.r_[mt[i],hi]); st["spread_bps"]=float((sp[i]*w).sum()/w.sum()); qq=r[q&k]; st["touch"]=float(np.median(np.minimum(qq[:,3],qq[:,5]))); c=np.diff(mm[i])!=0; st["moves"]=int(c.sum())
            s_=np.bincount(((mt[i]-lo)//(60*S)).astype(int),weights=sp[i]*w,minlength=n); w_=np.bincount(((mt[i]-lo)//(60*S)).astype(int),weights=w,minlength=n); o["min"][nm+"_spr"]=[round(float(v),3) for v in s_/np.maximum(w_,1)]
        if nm!="IEX": f=np.bincount(((t[k&tr]-lo)//(60*S)).astype(int),weights=sz*np.where(abs(sd)==1,sd,0),minlength=n); o["min"][nm+"_flow"]=f.astype(int).tolist()
        o["stats"][nm]=st
    if "NQ" in parts:
        mt,mm,_=parts["NQ"]; k=np.r_[True,mm[1:]!=mm[:-1]]; B=bursts(mt[k],mm[k],2.5,lo,hi); o["bursts"]=len(B); rt=[first_reaction(*parts["NASDAQ"][:2],a,d) for a,d,_ in B]; hit=[v for v in rt if v is not None and v<=100]; o["react_ms"]=float(np.median(hit)) if hit else None; o["react_share"]=len(hit)/max(1,len(B))
        pick=[]
        for b in sorted(B,key=lambda b:-b[2]):
            z=parts["NQ_one"]; j=np.searchsorted(z,b[0],"right"); reopening=j>0 and b[0]-z[j-1]<2*S          # one-sided or crossed CME book just before: a pause, not a normal burst
            if not reopening and all(abs(b[0]-p[0])>300*S for p in pick): pick.append(b)
            if len(pick)==6: break
        o["scenes"]=[[str(a),hms(a),f"NQ {'up' if d>0 else 'down'} {z:g} points"] for a,d,z in sorted(pick)]; o["burst_min"]=np.bincount([int((a-lo)//(60*S)) for a,_,_ in B],minlength=n).tolist()
    else: o["scenes"]=[]
    mt,mm,_=parts["NASDAQ"]; g=asof(mt,mm,np.arange(lo,hi+1,300*S)); l=np.diff(np.log(g)); i=mt>=lo; o.update(vol=100*float(np.sqrt((l**2).sum())),range=100*float(mm[i].max()/mm[i].min()-1),move=100*float(g[-1]/g[0]-1)); return o
def js(name,var,key,obj):
    os.makedirs(HERE+"/data",exist_ok=True); f=f"{HERE}/data/{name}.js"; open(f,"w").write(f"window.{var}=window.{var}||{{}};window.{var}[{json.dumps(key)}]="+json.dumps(obj,separators=(",",":"),allow_nan=False)+";\n"); return os.path.getsize(f)
def clean(o): return {k:clean(v) for k,v in o.items()} if isinstance(o,dict) else [clean(v) for v in o] if isinstance(o,list) else None if isinstance(o,float) and not np.isfinite(o) else o

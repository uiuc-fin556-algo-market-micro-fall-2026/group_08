"""Turns picture.py's working files into data/big_<day>.js: everything the Big Picture page asks for, so it opens without a server. Uses the page's own readers in bigpicture/orderwars."""
import sys, os, json, glob, shutil, tempfile, time; from concurrent.futures import ProcessPoolExecutor
HERE=os.path.dirname(os.path.abspath(__file__)); KEY="IEX:QQQ"; KIND=dict(ice="refill",hidden="refill",ghost="pull",absorb="absorb",sweep="heli")
HEAD=["ts","symbol","ltp","volume","tbq","tsq"]+[f"{s}{k}{i}" for s in "ba" for i in range(1,6) for k in "pqo"]
def unpack(f):
    """the tape rows behind one packed day"""
    cum=lambda a:__import__("itertools").accumulate(a); L,V=list(cum(f["ltp"])),list(cum(f["vol"])); side={}
    for s,sg in (("b",-1),("a",1)): side[s]=(list(cum(f[s]["best"])),f[s]["gap"],f[s]["size"],f[s]["near"],sg)
    for i in range(f["n"]):
        row=[f["t0"]+i,"QQQ",L[i]/100,V[i],side["b"][3][i]*100,side["a"][3][i]*100]
        for s in "ba":
            p,g,z,_,sg=side[s]; c=p[i]
            for k in range(5):
                if k: c+=sg*g[k-1][i]
                row+=[c/100,z[k][i],0] if z[k][i] else ["",0,0]
        yield row
def events(w):
    """our message-level patterns in the words the page's log understands"""
    o=[]
    for t,k,d,p,n,x,ln,v in w["events"]:
        if v=="NQ": continue
        side=("bid" if d>0 else "ask") if k!="hidden" else None; ts=w["frames"]["t0"]-1+t//10**9+1
        note={"ice":f"{n:,} shares traded at {p:.2f}, which never showed more than {x:,} (Nasdaq)","hidden":f"{n:,} shares traded against an order that was never shown, at {p:.2f} (Nasdaq)","ghost":f"{n:,} shares at {p:.2f} appeared on IEX and left {ln/1e6:,.0f} ms later without trading","absorb":f"{n:,} more shares one way in 30 seconds, yet the price held near {p:.2f}","sweep":f"{x} prices taken within {max(1,ln//1000):,} microseconds, {n:,} shares (Nasdaq)"}[k]
        if k=="sweep": o.append(dict(ts=ts,type="heliB" if d>0 else "heliS",side="bid" if d>0 else "ask",price=p,size=n,n=x,x=None,note=note)); continue
        o.append(dict(ts=ts,type=KIND[k],side=side,price=p,size=n,n=None,x=round(n/w["typ"],1) if k!="ice" else round(n/max(1,x),1),note=note))
    return sorted(o,key=lambda e:e["ts"])
def bake(work,out,key=KEY,venue="IEX"):
    """work: {YYYYMMDD: working file}. Days are read in order, so each one only knows the days before it."""
    os.environ["ORDERWARS_DATA"]=tmp=tempfile.mkdtemp(prefix="orderwars_"); sys.path.insert(0,HERE+"/bigpicture"); from orderwars import tapes as T, server as V
    T.DATA=tmp; made=[]
    try:
        for d in sorted(work):
            w=json.load(open(work[d])); day=f"{d[:4]}-{d[4:6]}-{d[6:]}"; f=T.folder(venue,day); os.makedirs(f,exist_ok=True)
            with open(f"{f}/{key.split(':')[1]}.csv","w") as h: h.write(",".join(HEAD)+"\n"); h.writelines(",".join(map(str,r))+"\n" for r in unpack(w["frames"]))
            s=T.summary(key,day); s["events"]=events(w); json.dump(s,open(f"{f}/{key.split(':')[1]}.summary.json","w")); T._cached.cache_clear(); q=dict(key=[key],day=[day],asof=[day]); ask=lambda p,**k:V.api(p,{**q,**k})[0]
            o=dict(day=day,frames=w["frames"],events=s["events"],levels=w["levels"],map=ask("/api/map"),profile=ask("/api/profile"),depthview=ask("/api/depthview"),carry={n:ask("/api/carry",n=[n]) for n in "234"},prev=(lambda e:[T.summary(key,e[0])["close"],e[0]] if e else [None,None])([x for x in T.days(key) if x<day]),label=T.cover(s))
            open(f"{out}/big_{d}.js","w").write(f"window.TAPE556=window.TAPE556||{{}};window.TAPE556[{json.dumps(day)}]="+json.dumps(o,separators=(",",":"))+";\n"); made.append([day,o["label"]]); print("big",day,f"{os.path.getsize(f'{out}/big_{d}.js')/1e6:.2f} MB",flush=True)
        i=V.info(key); i["days"]=sorted((x[0] for x in made),reverse=True); open(f"{out}/bigdays.js","w").write("window.BIGINFO="+json.dumps(i,separators=(",",":"))+";window.BIGDAYS="+json.dumps(sorted(made,reverse=True),separators=(",",":"))+";\n")
    finally: shutil.rmtree(tmp,ignore_errors=True)
    return made
def _one(a): import picture; picture.one(*a)
def _front(d): import picture; return picture.front_day(d)
def main(days):
    import picture as P; from engine import all_days
    wk=HERE+"/data/work"; os.makedirs(wk,exist_ok=True); built=[os.path.basename(f)[4:12] for f in glob.glob(HERE+"/data/day_2*.js")]; todo=days or [d for d in sorted(built) if not os.path.exists(f"{wk}/{d}.json")]
    with ProcessPoolExecutor(2) as ex: list(ex.map(_one,[(d,wk) for d in todo]))
    with ProcessPoolExecutor(3) as ex:
        for d in ex.map(_front,[d for d in sorted(built) if days and d in days or not os.path.exists(f"{HERE}/data/front_{d}.js")]): print("arena 2",d,flush=True)
    P.manifest(); print("big picture days:",len(bake({os.path.basename(f)[:8]:f for f in glob.glob(wk+"/*.json")},HERE+"/data")))

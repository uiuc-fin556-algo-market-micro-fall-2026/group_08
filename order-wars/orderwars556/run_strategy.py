"""python3 run_strategy.py strategies/demo_nq_jump.py 20250407 [--from 10:00] [--to 10:30]
Streams one day through a strategy and writes signals/<day>__<name>.csv. The game then flags each signal.
Not using Python? Any program can write that CSV instead: ts_ns,side,symbol,price,note,until_ns
  ts_ns = nanoseconds since 1970 (UTC). side = BUY, SELL, EXIT, PULL_BID or PULL_ASK. price, note and until_ns may be empty; until_ns ends a PULL."""
import argparse, csv, heapq, importlib.util, sys, time; from engine import *; from config import CME_TO_NJ_MS; from strategies.base import Message
def stream(day,lo,hi,st,step=900*S):
    """messages in arrival order in New Jersey: CME ones are delayed by CME_TO_NJ_MS"""
    late=int(CME_TO_NJ_MS*MS); src=[]
    def feed(sym,want,ven,name,delay):
        a=lo-delay
        while a<hi-delay:
            b=min(a+step,hi-delay); t,r=messages(day,a,b,sym,(want,))
            for x,(c,k,p,q,u,v) in zip(t.tolist(),r.tolist()):
                if k==0:
                    if p>0 and u>p: yield (x+delay,ven=="CME" and 0 or 1,Message(x+delay,x,ven,name,"quote",p,int(q),u,int(v),None,None,0))
                elif k!=3: yield (x+delay,ven=="CME" and 0 or 1,Message(x+delay,x,ven,name,"trade",None,None,None,None,p,int(q),int(k) if abs(k)==1 else 0))
            a=b
    for s in st.cme: src.append(feed("QQQ",s,"CME",s,late))
    for s in st.nasdaq: src.append(feed(s,"NASDAQ","NASDAQ",s,0))
    for s in st.iex: src.append(feed(s,"IEX","IEX",s,0))
    for x in heapq.merge(*src,key=lambda v:v[0]): yield x[2]
CODE={"BUY":1,"SELL":-1,"EXIT":0,"PULL_ASK":2,"PULL_BID":-2}
def publish(day):
    """signals/*.csv -> data/signals_<day>.js. Rows: [ns after midnight, length ns, side code, symbol no., note no., price]"""
    o={}; z0=ns(day,"00:00:00")
    for f in sorted(glob.glob(f"{HERE}/signals/{day}__*.csv")):
        sy=[];no=[];rows=[]; ix=lambda l,v:l.index(v) if v in l else (l.append(v) or len(l)-1)
        for r in csv.DictReader(open(f)):
            t=(r.get("ts_ns") or "").strip(); c=CODE.get((r.get("side") or "").strip().upper())
            if not t.isdigit() or c is None: continue
            u=(r.get("until_ns") or "").strip(); rows.append([int(t)-z0,int(u)-int(t) if u.isdigit() else 0,c,ix(sy,r["symbol"].strip().upper()),ix(no,r.get("note") or ""),float(r["price"]) if r.get("price") else None])
        o[os.path.basename(f)[10:-4]]=dict(syms=sy,notes=no,rows=sorted(rows))
    js(f"signals_{day}","SIGNALS",day,o); return {k:len(v["rows"]) for k,v in o.items()}
def get_mids(day,lo,hi):
    c={}
    def g(sym):
        if sym not in c:
            t,r=messages(day,lo-5*S,hi,sym,("NQ" if sym=="NQ" else "NASDAQ",)); q=r[:,1]==0; x,m,_=mids(t[q],r[q,2],r[q,4]); k=np.r_[True,m[1:]!=m[:-1]] if len(m) else q[:0]; c[sym]=(x[k],m[k])
        return c[sym]
    return g
if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("strategy"); p.add_argument("day"); p.add_argument("--from",dest="a",default="09:30"); p.add_argument("--to",dest="b",default="16:00"); z=p.parse_args()
    sp=importlib.util.spec_from_file_location("pod",z.strategy); sys.path.insert(0,HERE); mod=importlib.util.module_from_spec(sp); sp.loader.exec_module(mod); st=mod.Pod(); book={}; out=[]; n=0; t0=time.time()
    if hasattr(st,"batch"): out=st.batch(z.day,ns(z.day,z.a),ns(z.day,z.b),get_mids(z.day,ns(z.day,z.a),ns(z.day,z.b)))
    else:
     for m in stream(z.day,ns(z.day,z.a),ns(z.day,z.b),st):
        n+=1
        if m.kind=="quote": book[(m.venue,m.symbol)]=m
        g=st.on_message(m,book)
        if g: q=book.get(("NASDAQ",g.symbol)); out.append((m.ts,g.side,g.symbol,"" if q is None else q.ask if g.side=="BUY" else q.bid,g.note,""))
    os.makedirs(HERE+"/signals",exist_ok=True); f=f"{HERE}/signals/{z.day}__{st.name}.csv"; w=csv.writer(open(f,"w")); w.writerow(["ts_ns","side","symbol","price","note","until_ns"]); w.writerows(out); del w
    print(f"{n:,} messages one by one, {len(out):,} signals, {time.time()-t0:.0f} s -> {os.path.relpath(f)}")
    print("the game now shows:",publish(z.day))

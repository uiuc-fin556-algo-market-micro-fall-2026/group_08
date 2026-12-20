"""python3 demo_day.py  -> writes demo/, a SIMULATED trading day that is safe to publish. It reads no market data at all:
prices, sizes and times come from a random number generator with round, hand-picked settings."""
import json, os, random, math
R=random.Random(556); MS=10**6; S=10**9; D="00000000"; HERE=os.path.dirname(os.path.abspath(__file__)); OPEN=34200*S
for f in os.listdir(HERE+"/demo") if os.path.isdir(HERE+"/demo") else []: os.remove(f"{HERE}/demo/{f}")     # start clean
def put(name,var,key,o): os.makedirs(HERE+"/demo",exist_ok=True); open(f"{HERE}/demo/{name}.js","w").write(f"// Simulated. Contains no exchange data.\nwindow.{var}=window.{var}||{{}};window.{var}[{json.dumps(key)}]="+json.dumps(o,separators=(",",":"))+";\n")
tod=lambda n:f"{n//S//3600:02d}:{n//S//60%60:02d}:{n//S%60:02d}.{n%S//MS:03d}"
def clip(off,d,pts):
    """half a second; a jump of `pts` NQ points near 20 ms if d is not 0"""
    ev=[]; nq=20000.; q=500.; ie=500.; tick=.25
    def quote(ch,t,m,step,size): b=math.floor(m/step)*step; return [t,ch,0,round(b,2),R.randint(1,size)*(1 if ch<2 else 20),round(b+step,2),R.randint(1,size)*(1 if ch<2 else 20)]
    st={"0":quote(0,0,nq,.5,6)[3:],"1":quote(1,0,5000.,.25,60)[3:],"2":quote(2,0,q,.02,20)[3:],"3":[[[round(499.99-i*.01,2),R.randint(1,5)*100] for i in range(6)],[[round(500.01+i*.01,2),R.randint(1,5)*100] for i in range(6)]]}
    path=[(0,0.)]; t=0; x=0.
    while t<S//2: t+=int(R.expovariate(1/6e6)); x+=R.choice((-.25,.25)); path.append((t,x))
    if d: path=[p for p in path if p[0]<18*MS]+[(18*MS+i*700_000,path[0][1]+d*pts*(i+1)/4) for i in range(4)]+[(a,v*.4+d*pts*(1+.3*min(1,a/(80*MS)))) for a,v in path if a>=22*MS]
    at=lambda t:next((v for a,v in reversed(path) if a<=t),0.)
    for a,v in path: ev.append(quote(0,a,nq+v,.5,6)); ev.append(quote(1,a+R.randint(1000,90000),5000+v/4,.25,60))
    c1=round(500+d*pts/40,2)
    if d:                                             # the IEX book moves to the new price just after the jump
        for i in range(1,7):
            for g in (1,-1): ev.append([23*MS+i*60_000,3,3,g,round(500-g*i*.01,2),0]); ev.append([24*MS+i*90_000,3,3,g,round(c1-g*i*.01,2),R.randint(1,5)*100])
        ev.append([23*MS,3,3,1,499.99,0]); ev.append([23*MS,3,3,-1,500.01,0])
    t=0
    while t<S//2:
        t+=int(R.expovariate(1/9e5)); c=R.random(); lag=at(t-int(4.3*MS))/40; ev.append(quote(0,t,nq+at(t),.5,6) if c<.45 else quote(2,t,q+lag,.02,20) if c<.9 else (lambda g:[t,3,3,g,round((c1 if t>24*MS else 500)-g*R.randint(1,6)*.01,2),R.randint(1,5)*100])(R.choice((1,-1))))
    hot=[R.gauss(21,2)*MS for _ in range(14)] if d else []
    for t in [R.random()*S/2 for _ in range(26)]+hot:
        t=int(t); s=(d if t in map(int,hot) else R.choice((1,-1))); ev.append([t,0,s,round(nq+at(t)+s*.25,2),R.randint(1,6)])
    for t in [R.random()*S/2 for _ in range(22)]+([R.gauss(23.6,1.2)*MS for _ in range(12)] if d else []):
        t=int(t); s=d if d and 21*MS<t<27*MS else R.choice((1,-1)); ev.append([t,2,2 if R.random()<.2 else s,round(q+at(t-int(4.3*MS))/40+s*.01,2),R.choice((10,50,100,100,200,400))])
    ev=[e for e in sorted(ev,key=lambda e:(e[0],e[2]==0)) if 0<=e[0]<S//2]; return dict(day=D,sym="QQQ",t0=str(off),t0_text=tod(off),off=off,dur=S//2,cut=False,state=st,ev=ev)
scenes=[[str(OPEN),"09:30:00.000","Opening bell"]]; put(f"clip_{D}_{OPEN}","CLIP",str(OPEN),clip(OPEN,0,0)); rows=[]
for i,(h,m) in enumerate(((10,5),(11,20),(12,45),(13,30),(14,40),(15,35))):
    t=(h*3600+m*60+R.randint(0,50))*S+R.randint(0,S-1); d=R.choice((1,-1)); z=R.choice((3,4,5,6)); scenes.append([str(t),tod(t),f"NQ {'up' if d>0 else 'down'} {z} points"]); put(f"clip_{D}_{t}","CLIP",str(t),clip(t-20*MS,d,z)); rows.append([t+int(4.5*MS),15*MS,2*d,0,0 if d>0 else 1,None]); sig=rows
n=390; u=lambda i:1.8-1.3*math.sin(math.pi*i/(n-1)); w=0.; mid=[]
for i in range(n): w+=R.gauss(0,6); mid.append(round(20000+w,2))
z=lambda base,s=.25:[round(base*u(i)*R.uniform(1-s,1+s),3) for i in range(n)]
mn=dict(NQ_msg=[int(v) for v in z(9000)],NASDAQ_msg=[int(v) for v in z(5000)],IEX_msg=[int(v) for v in z(4000)],NQ_mid=mid,NASDAQ_mid=[round(v/40,2) for v in mid],NQ_spr=z(.25),NASDAQ_spr=z(.4))
for k,c in (("NQ",180),("NASDAQ",90000)): mn[k+"_flow"]=[int(c*((mid[i]-mid[i-1] if i else 0)/6+R.gauss(0,1.2))) for i in range(n)]
st=lambda k,**a:dict(messages=sum(mn[k+"_msg"]),**a)
put(f"day_{D}","DAY",D,dict(day=D,sym="QQQ",min=mn,bursts=120,burst_min=[R.choice((0,0,1,0,0,0)) for _ in range(n)],react_ms=4.3,vol=1.0,range=1.5,move=round(100*(mid[-1]/mid[0]-1),2),scenes=scenes,stats=dict(NQ=st("NQ",peak_ms=60,spread_bps=.25,touch=3,per_trade=20),NASDAQ=st("NASDAQ",peak_ms=60,spread_bps=.4,touch=200,per_trade=40),IEX=st("IEX",peak_ms=20,per_trade=400))))
put(f"signals_{D}","SIGNALS",D,dict(quote_shield=dict(syms=["QQQ"],notes=["Price about to rise","Price about to fall"],rows=sorted(sig)))); 
# ---- a simulated day of messages, measured by the same code as real days (xstats.py)
import numpy as np, xstats
G=np.random.default_rng(556); LO,HI=OPEN,OPEN+23400*S; N=600_000
def times(n): g=np.exp(G.normal(0,2.2,n)); t=np.cumsum(g); return (LO-30*S+t/t[-1]*(HI-LO+29*S)).astype(np.int64)
BT=np.sort(G.integers(LO+60*S,HI-60*S,120)); BD=G.choice((-1,1),120); near=lambda k:(BT[:,None]+G.integers(-20*MS,130*MS,(120,k))).ravel()
tn=np.sort(np.r_[times(N),near(700)]); N=len(tn); chg=G.random(N)<.3; stp=np.where(chg,G.choice((-.25,.25),N),0.)
bid_n=20000+np.cumsum(stp)*.5; jump=np.zeros(N)
for a,d in zip(BT,BD): jump+=d*3.*np.clip((tn-a)/(2*MS),0,1)
bid_n=np.round((bid_n+jump)*4)/4; nx=np.sign(np.r_[bid_n[1:]-bid_n[:-1],0]); w_=np.clip(.5+.12*nx+G.normal(0,.18,N),.05,.95); tot=G.integers(4,16,N); bz=np.maximum(1,np.round(w_*tot)); qn=np.column_stack([bid_n,bz,bid_n+G.choice((.25,.5,.75),N,p=(.2,.6,.2)),np.maximum(1,tot-bz)])
tq=np.sort(np.r_[times(N//2),near(500)]); m=len(tq); bq=np.round((bid_n[np.maximum(np.searchsorted(tn,tq-G.normal(4.6*MS,.5*MS,m).astype(np.int64))-1,0)]/40)*100)/100; nx=np.sign(np.r_[bq[1:]-bq[:-1],0]); w_=np.clip(.5+.12*nx+G.normal(0,.2,m),.03,.97); tot=G.integers(4,30,m)*20; bz=np.maximum(20,np.round(w_*tot)); qq=np.column_stack([bq,bz,bq+G.choice((.01,.02,.03),m,p=(.3,.5,.2)),np.maximum(20,tot-bz)])
x=xstats.xray(D,dict(NQ=(tn,xstats.book(tn,qn)),NASDAQ=(tq,xstats.book(tq,qq)),IEX=(times(N//3),None)),[(int(a+1.7*MS),int(d),3.) for a,d in zip(BT,BD)],LO,HI); put(f"xray_{D}","XRAY",D,json.loads(json.dumps(x)))
# ---- one clip with each order pattern planted in it, for the Close-up
def planted(off,kind):
    o=clip(off,0,0); e=o["ev"]; t0=120*MS
    if kind=="ice":                                  # the ask stays at one price and refills while 60 contracts trade
        e=[x for x in e if not (x[1]==0 and t0<=x[0]<=t0+220*MS)]; n=0; t=t0
        while n<60: q=R.randint(1,3); e+=[[t,0,0,19999.75,R.randint(2,6),20000.,q],[t+2*MS,0,1,20000.,q]]; n+=q; t+=R.randint(4,9)*MS
        p,size,shown,side,ven,end=20000.,n,3,-1,"NQ",t
    elif kind=="hidden":
        p=500.; z=[R.randint(3,9)*100 for _ in range(9)]; e+=[[t0+i*MS,2,2,p,q] for i,q in enumerate(z)]; size,shown,side,ven,end=sum(z),0,0,"Nasdaq",t0+8*MS
    elif kind=="sweep":
        z=[R.randint(1,6)*100 for _ in range(5)]; e+=[[t0+i*20_000,2,1,round(500.01+i*.01,2),q] for i,q in enumerate(z)]; p,size,shown,side,ven,end=500.05,sum(z),5,1,"Nasdaq",t0+80_000
    else: p=499.92; e+=[[t0,3,3,1,p,3000],[t0+240*MS,3,3,1,p,0]]; size,shown,side,ven,end=3000,300,1,"IEX",t0+240*MS
    o["ev"]=sorted(e,key=lambda x:(x[0],x[2]==0)); first=kind in ("hidden","sweep"); return o,[off-OPEN+(t0 if first else end),kind,side,p,size,shown,end-t0,ven]
NAME=dict(ice="Iceberg-like refill",hidden="Large hidden order",sweep="Sweep",ghost="Vanishing wall"); sc=[]; evs=[]
for (h,m),k in zip(((10,30),(11,45),(13,5),(14,20)),("ice","hidden","sweep","ghost")):
    t=(h*3600+m*60)*S; o,ev=planted(t,k); put(f"clip_{D}_{t}","CLIP",str(t),o); evs.append(ev); sc.append([str(t),tod(t),f"{NAME[k]}, {ev[7]}"])
cnt={}; [cnt.update({e[7]+" "+e[1]:1}) for e in evs]; put(f"pic_{D}","PIC",D,dict(day=D,count=cnt,typ=300,events=evs,scenes=sc))
# ---- simulated days for the Big Picture. Only the last one is kept; the others give it yesterday's levels.
import picture, bigpicture_files as BF, tempfile, shutil
def big_day(day,start):
    lo=ns(day,"09:30:00"); T=np.arange(lo+S,lo+23400*S+1,S); n=len(T); z=np.zeros(n)
    for i in range(1,n): z[i]=z[i-1]*.9996+G.normal(0,.006)
    c=np.round((start+np.cumsum(np.r_[0,np.repeat(G.normal(0,.00025,n//900),900)])[:n]+z)*100).astype(np.int64); u=1.8-1.3*np.sin(np.pi*np.arange(n)/n); v=np.cumsum((G.exponential(900,n)*u).astype(np.int64))
    def side(g):
        P=c[:,None]+(0 if g<0 else 1)+g*np.arange(5)[None,:]; Q=np.zeros((n,5),np.int64); cur=G.integers(1,9,(5,))*100
        for i in range(n): k=G.random(5)<.18; cur=np.where(k,np.clip(G.lognormal(5.7,.6,5)//50*50,50,4000).astype(np.int64),cur); Q[i]=cur
        w=np.column_stack([np.repeat(np.round(c[::600]/50)*50+g*50,600)[:n],np.repeat(G.integers(8,40,n//600)*100,600)[:n]]).astype(np.int64); return P,Q,Q.sum(1)*6,w
    mid=c/100+.005; ev=[]
    for t in np.sort(G.integers(600,23000,46)):
        k=("ice","hidden","ghost","sweep","absorb")[G.integers(5)]; d=int(G.choice((-1,1))); q=int(G.integers(10,60)*100); ev.append([int(t)*S,k,0 if k=="hidden" else d,round(float(c[t])/100,2),q,5 if k=="sweep" else 300,30*S if k=="absorb" else 200*MS if k!="sweep" else 90_000,"IEX" if k=="ghost" else "Nasdaq"])
    f=(T,mid,c/100,v,side(-1),side(1)); return dict(frames=picture.pack(f),events=ev,typ=300,levels=[[a,round(float(p),2),int(T[min(i,n-1)]//S)] for a,p,i in picture.levels(T,mid,S)]),float(c[-1])/100,c,v
from engine import ns
tmp=tempfile.mkdtemp(); last=500.
for d in ("20000103","20000104","20000105","20000106"):
    o,last,c,v=big_day(d,last); json.dump(o,open(f"{tmp}/{d}.json","w"))
os.makedirs(tmp+"/out"); BF.bake({d:f"{tmp}/{d}.json" for d in ("20000103","20000104","20000105","20000106")},tmp+"/out","DEMO:QQQ","DEMO")
open(HERE+"/demo/big_20000106.js","w").write("// Simulated. Contains no exchange data.\n"+open(tmp+"/out/big_20000106.js").read()); s=open(tmp+"/out/bigdays.js").read(); I=json.loads(s[s.index("=")+1:s.index(";window")]); I["days"]=["2000-01-06"]
open(HERE+"/demo/bigdays.js","w").write("// Simulated. Contains no exchange data.\nwindow.BIGINFO="+json.dumps(I)+';window.BIGDAYS=[["2000-01-06","simulated day"]];\n'); shutil.rmtree(tmp)
m=4*len(c); b=np.repeat(c,4)+G.choice((-1,0,0,0,1),m); vol=np.repeat(np.diff(np.r_[0,v]),4)//4; k=G.random((3,m)); calm=lambda:np.repeat(np.clip(G.lognormal(5.6,.7,m//3+1)//20*20,20,3000),3)[:m].astype(int).tolist()
put("front_20000106","FRONT","2000-01-06",dict(t0=ns("20000106","09:30:00")/S,step=.25,n=m,bid=[int(b[0])]+np.diff(b).tolist(),gap=G.choice((1,2,2,3),m).tolist(),bs=calm(),az=calm(),buy=(vol*(k[0]<.3)*2).tolist(),sell=(vol*(k[1]<.3)*2).tolist(),hid=(vol*(k[2]<.12)*2).tolist()))
print("demo/ written:",len(os.listdir(HERE+"/demo")),"files")

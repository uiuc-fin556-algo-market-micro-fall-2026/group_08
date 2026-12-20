"""python3 report.py   -> results/README.md and its charts, from results/results.js only (run publish.py first). Needs matplotlib."""
import json, os, numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt; from matplotlib.colors import LinearSegmentedColormap
HERE=os.path.dirname(os.path.abspath(__file__)); OUT=HERE+"/results"; L=open(OUT+"/results.js").read().split("\n"); R=json.loads(L[1][len("window.RESULTS="):-1]); DAY,XR,CO=R["day"],R["xray"],R["corr"]
B,O,A="#257de0","#f47230","#00b894"; INK,SUB,GRID="#191919","#666666","#e6e6e6"
plt.rcParams.update({"font.size":9.5,"text.color":INK,"axes.labelcolor":SUB,"xtick.color":SUB,"ytick.color":SUB,"axes.edgecolor":"#bdbdbd","axes.spines.top":False,"axes.spines.right":False,"axes.grid":True,"grid.color":GRID,"grid.linewidth":.8,"axes.axisbelow":True,"axes.titlelocation":"left","axes.titlesize":11.5,"axes.titleweight":"bold","savefig.dpi":170,"savefig.bbox":"tight","legend.frameon":False,"figure.facecolor":"white"})
def save(f,n): f.savefig(f"{OUT}/{n}.png"); plt.close(f)
nm=lambda d:f"{['','Jan','Feb','Mar','Apr'][int(d[4:6])]} {int(d[6:])}"; days=sorted(DAY); RNG=np.random.default_rng(556)
def ci(x): x=np.asarray(x,float); b=x[RNG.integers(0,len(x),(10000,len(x)))].mean(1); return x.mean(),*np.quantile(b,(.025,.975))
Z={}
# 1 the sample
f,a=plt.subplots(2,1,figsize=(8.6,4.6),sharex=True); x=np.arange(len(days)); a[0].bar(x,[DAY[d]["vol"] for d in days],color=B,width=.72); a[0].set_title("Volatility of QQQ by day (%)"); bu=[DAY[d]["bursts"] or np.nan for d in days]; a[1].bar(x,bu,color=O,width=.72); a[1].set_yscale("log"); a[1].set_title("NQ bursts by day (log scale)"); tk=[i for i in x if i%5==0]; a[1].set_xticks(tk,[nm(days[i]) for i in tk]); [q.grid(axis="x",visible=False) for q in a]; f.tight_layout(); save(f,"fig1_days")
# 2 speed
sp=[d for d in days if d in XR and XR[d].get("speed")]; lat=XR[sp[0]]["lat"]; H=np.array([XR[d]["speed"]["here"] for d in sp]); V=np.array([DAY[d]["vol"] for d in sp]); hi=V>=np.median(V); f,a=plt.subplots(figsize=(7.2,3.9))
for m,c,l in((hi,O,"More volatile half of days"),(~hi,B,"Calmer half of days")): a.plot(lat,H[m].mean(0),color=c,marker="o",ms=4,lw=2,label=l)
a.axvline(3.9,color=SUB,ls="--",lw=1.2); a.text(4.0,97,"light from Chicago: 3.9 ms",color=SUB,fontsize=8.5); a.set(xlim=(0,20),ylim=(0,104),xlabel="Reaction time after the NQ jump (ms)",ylabel="Bursts with the old QQQ price still there (%)",title="How long the old QQQ price survives"); a.legend(loc="center right"); save(f,"fig2_speed"); Z["speed"]={t:ci(H[:,lat.index(t)]) for t in(3,4,5,10)}; Z["n_speed"]=(len(sp),int(sum(XR[d]["speed"]["n"] for d in sp)))
# 3 imbalance
f,a=plt.subplots(figsize=(6.6,3.7)); g=np.arange(10)*10+5
for k,c,l in(("NQ",B,"NQ on CME"),("NASDAQ",O,"QQQ on Nasdaq")): M=np.array([[np.nan if v is None else v for v in XR[d]["sym"][k]["imb"]] for d in days if d in XR and k in XR[d]["sym"]]); a.plot(g,np.nanmean(M,0),color=c,marker="o",ms=5,lw=2,label=l); Z["imb_"+k]=(np.nanmean(M[:,0]),np.nanmean(M[:,9]),len(M))
a.axhline(50,color=SUB,ls="--",lw=1); a.set(xlabel="Share of best-price size on the buy side (%)",ylabel="Next price change is up (%)",ylim=(20,80),title="The heavier side of the book points to the next move"); a.legend(loc="upper left"); save(f,"fig3_imbalance")
# 4 who moves first
BIG="NVDA AAPL MSFT AMZN META GOOGL TSLA AVGO AMD".split(); P=[]
for d in days:
    o=CO.get(d)
    if not o or "NQ" not in o["syms"]: continue
    lg=o["lag"]; ld=dict(o["lead"]); w=lambda v,k:sum(abs(v[lg.index(i)]) for i in k); s=[x for x in BIG if x in ld]; be=np.mean([w(ld[x],(-6,-5,-4,-3)) for x in s]); af=np.mean([w(ld[x],(3,4,5,6)) for x in s]); P.append((d,DAY[d]["vol"],be,af,100*af/(af+be)))
v=np.array([p[1] for p in P]); y=np.array([p[4] for p in P]); f,a=plt.subplots(figsize=(6.8,4)); a.scatter(v,y,s=46,color=B,edgecolor="white",linewidth=1); a.axhline(50,color=SUB,ls="--",lw=1); a.set_xscale("log"); a.set_xticks([.5,1,2,4,7],["0.5","1","2","4","7"]); a.minorticks_off(); lo,hi_=min(y.min(),30),max(y.max(),85); a.set(ylim=(lo-4,hi_+4),xlabel="QQQ volatility that day (%, log scale)",ylabel="Share of the link where NQ moves first (%)",title="Who moves first depends on the day")
a.text(a.get_xlim()[1],51,"NQ first",ha="right",color=SUB,fontsize=8.5); a.text(a.get_xlim()[1],46.6,"stocks first",ha="right",color=SUB,fontsize=8.5); save(f,"fig4_who_leads"); rk=lambda q:np.argsort(np.argsort(q)); Z["lead"]=(len(P),float(np.corrcoef(rk(v),rk(y))[0,1]),int((y<50).sum()),int((y>50).sum())); med=np.median(v); Z["lead_half"]=(int((y[v<med]<50).sum()),int((v<med).sum()),int((y[v>=med]>50).sum()),int((v>=med).sum()),med)
# 5 correlation
ok=[o for o in CO.values() if "NQ" in o["syms"]]; S=[s for s in ok[0]["syms"] if all(s in o["syms"] for o in ok)]; C=np.mean([[[o["m"]["1 second"][o["syms"].index(i)][o["syms"].index(j)] or 0 for j in S] for i in S] for o in ok],0); f,a=plt.subplots(figsize=(7.4,6.4)); cm=LinearSegmentedColormap.from_list("d",["#257de0","#f1f1f1","#f47230"]); im=a.imshow(C,cmap=cm,vmin=-1,vmax=1); a.grid(False); a.set_xticks(range(len(S)),S,rotation=90,fontsize=8); a.set_yticks(range(len(S)),S,fontsize=8); [a.text(j,i,f"{C[i,j]:.1f}".replace("0.","."),ha="center",va="center",fontsize=6,color=INK) for i in range(len(S)) for j in range(len(S)) if i!=j]; cb=f.colorbar(im,ax=a,shrink=.7); cb.outline.set_visible(False); [s.set_visible(False) for s in a.spines.values()]; a.set_title(f"Correlation of one-second price changes, average of {len(ok)} days"); save(f,"fig5_correlation"); Z["corr_days"]=len(ok)
json.dump({k:[float(q) if not isinstance(q,(tuple,list)) else q for q in v] if isinstance(v,tuple) else {str(a):list(map(float,b)) for a,b in v.items()} if isinstance(v,dict) else v for k,v in Z.items()},open(HERE+"/report_numbers.log","w"),indent=1)
n2=lambda v,d=2:"–" if v is None else f"{v:,.{d}f}"; t=Z["speed"]; row=lambda d:(lambda o:f"| {nm(d)} | {n2(o['vol'])} | {n2(o['move'],1)} | {n2(o['bursts'],0)} | {n2(o['react_ms'],1)} | {n2(o['stats'].get('NQ',{}).get('spread_bps'))} | {n2(o['stats']['NASDAQ'].get('spread_bps'))} | {n2((o['stats'].get('NQ',{}).get('messages') or 0)/1e6 or None,1)} | {n2(o['stats']['NASDAQ']['messages']/1e6,1)} |")(DAY[d]); e=lambda k:f"{t[k][0]:.0f}% [{t[k][1]:.0f}, {t[k][2]:.0f}]"; h=Z["lead_half"]
open(OUT+"/README.md","w").write(f"""# Results for every trading day

Finished numbers for **{len(days)} trading days**, {nm(days[0])} to {nm(days[-1])}, 2025, regular hours (9:30 to 4:00 New York time). Open [`../index.html`](../index.html) for the interactive version, or [`daily_statistics.csv`](daily_statistics.csv) for Excel.

These are descriptive statistics, not a trading strategy. Brackets are 95% intervals from resampling whole days.

## The days
A **burst** is a move of at least 2.5 NQ points within 5 ms.

![Volatility and bursts](fig1_days.png)

## The old price disappears in milliseconds
After an NQ burst, how often is QQQ's earlier best price still there on Nasdaq? Average of {Z['n_speed'][0]} days and {Z['n_speed'][1]:,} bursts:

| Reaction time | Old price still there |
|---|---|
| 3 ms | {e(3)} |
| 4 ms | {e(4)} |
| 5 ms | {e(5)} |
| 10 ms | {e(10)} |

Light needs about 3.9 ms from Chicago. The price is often gone sooner, because prices in New Jersey start moving at about the same time.

![Speed](fig2_speed.png)

## The heavier side of the book points to the next move
When at least 90% of the size at QQQ's best prices is on the buy side, the next price change is up {Z['imb_NASDAQ'][1]:.0f}% of the time. When at least 90% is on the sell side, it is up {Z['imb_NASDAQ'][0]:.0f}% of the time. The next move is often smaller than the spread, so this is not a profit.

![Book imbalance](fig3_imbalance.png)

## Who moves first depends on the day
We compared nine large stocks with NQ, 3 to 6 ms apart in each direction, about the time light needs to travel between them.

- More volatile half of days: NQ moved first on {h[2]} of {h[3]} days.
- Calmer half: NQ moved first on {h[1]-h[0]} of {h[1]} days, and the stocks moved first on {h[0]}.
- Rank correlation between volatility and NQ moving first: {Z['lead'][1]:.2f}, over {Z['lead'][0]} days.

This is correlation. It does not prove that one causes the other. The calm days are also mostly early in the sample.

![Who leads](fig4_who_leads.png)

## What moves together
![Correlation](fig5_correlation.png)

## Every day
Volatility is built from QQQ's 5-minute moves. Messages are in millions. A dash means that file was not usable that day.

| Day | Volatility % | Open to close % | NQ bursts | QQQ first reaction, ms | NQ spread, bps | QQQ spread, bps | NQ messages | QQQ messages |
|---|---|---|---|---|---|---|---|---|
"""+"\n".join(map(row,days))+"\n"); print(json.dumps(Z,default=str,indent=0)[:1800])

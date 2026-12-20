/* The follow-up from earlier days (starting tilt, five-session strip) and the deeper views of the book: reserves near the price, average order size per level,
   the recorded heat map and volume at price. Display only: nothing here is a signal and nothing is sent anywhere. */
(function(){
'use strict';
const el=(tag,attrs,...kids)=>{const n=document.createElement(tag);for(const [k,v] of Object.entries(attrs||{})){if(k==='text')n.textContent=v;else if(k.startsWith('on'))n[k]=v;else n.setAttribute(k,v)}for(const c of kids)if(c!=null)n.append(c);return n};
const get=async u=>{const r=await fetch(u),j=await r.json().catch(()=>({error:'the game server did not answer'}));if(j&&j.error)throw new Error(j.error);if(!r.ok)throw new Error('the game server did not answer');return j};
const dayWords=d=>new Date(d+'T12:00:00Z').toLocaleDateString('en-US',{timeZone:'UTC',weekday:'short',month:'short',day:'numeric'});
const big=v=>v==null?'–':v>=1e6?(v/1e6).toFixed(2)+'M':v>=1e4?(v/1e3).toFixed(1)+'K':Math.round(v).toLocaleString('en-US');
const px=v=>Number(v).toLocaleString('en-US',{maximumFractionDigits:2});
const pc=v=>(v>=0?'+':'−')+Math.abs(v).toFixed(2)+'%';
const GREEN='#22c55e',RED='#ef4444',GOLD='#facc15',MUT='#94a3b8';
// the instrument on the field; before anything is playing (no live book yet), the one chosen at the top
const chosen=()=>window.__owHub?window.__owHub.state().key:'';
const keyNow=()=>mode==='sim'?chosen():curKey(),dayNow=()=>mode==='sim'?(chosen()?nyDay():''):curDay();
const timeNow=()=>mode==='sim'?'':mode==='replay'?(JPL[jbar]||{}).t:TAPE?TAPE.time:'';
const minutes=t=>t?(+t.slice(0,2))*60+(+t.slice(3,5))-570:0;                     // since 09:30

// ---------------------------------------------------------------- carry-over and the five-session strip
let CARRY=null,STRIP=null,carryId='',carryNote='',carryN=0;
try{carryN=+localStorage.getItem('ow.carryN')||0}catch(e){}
if(![2,3,4].includes(carryN))carryN=2;
const cnDraw=()=>{for(const b of $('cn').querySelectorAll('button'))b.className=+b.dataset.n===carryN?'on':''};
async function loadFollow(){const key=keyNow(),day=dayNow(),id=key+'|'+day+'|'+carryN;if(id===carryId)return;carryId=id;CARRY=STRIP=null;carryNote='';followDraw();if(!key||!day)return;
 try{const j=await get('/api/carry?key='+encodeURIComponent(key)+'&day='+day+(carryN?'&n='+carryN:''));if(id!==carryId)return;STRIP=j.strip;if(j.carry.error)carryNote=j.carry.error;else CARRY=j.carry}catch(e){if(id!==carryId)return;carryNote='Follow-up unavailable: '+e.message}followDraw()}
const fade=()=>CARRY?Math.pow(0.5,Math.max(0,minutes(timeNow()))/CARRY.half_life_min):0;
function followDraw(){const box=$('follow');if(!box)return;box.style.display=keyNow()?'':'none';
 $('cbanner').textContent=CARRY?CARRY.banner:carryNote||(keyNow()?'Reading the earlier sessions…':'');
 $('cbanner').className=CARRY&&CARRY.side?(CARRY.side==='buyers'?'up':'down'):'';
 $('cdetail').textContent=CARRY?'Game rule, not a signal. Started '+Math.round(100*CARRY.buyers_share)+' buyers / '+(100-Math.round(100*CARRY.buyers_share))+' sellers from '+CARRY.n+' earlier session'+(CARRY.n>1?'s':'')+'; fades by half every '+CARRY.half_life_min+' minutes as today’s flow takes over.'+(CARRY.note?' Uses '+CARRY.note+'.':''):'';
 cnDraw();
 $('strip').replaceChildren(...((STRIP&&STRIP.days)||[]).map(d=>el('button',{type:'button',class:'tile '+(d.winner==='buyers'?'b':d.winner==='sellers'?'s':'')+(d.day===dayNow()?' on':''),title:'Replay '+d.day+(d.depth?' (order book recorded)':' (price and volume only)'),onclick:()=>window.__owHub.replay(keyNow(),d.day)},
  el('span',{text:dayWords(d.day)+(d.depth?' ●':'')}),el('b',{text:(d.winner==='buyers'?'▲ Buyers':d.winner==='sellers'?'▼ Sellers':'level')}),el('b',{text:pc(d.change_pct)}),el('span',{text:px(d.close)}))));
 tiltDraw()}
// the ground the carried side starts with: up to 15% of the field either way of the middle, shrinking as the session runs
function tiltDraw(){const army=$('army');if(!army)return;let t=$('carrytilt');if(!t){t=el('div',{id:'carrytilt','aria-hidden':'true'},el('span',{}));army.appendChild(t)}
 const f=mode==='sim'?1:fade(),shift=CARRY&&mode!=='sim'&&keyNow()===CARRY.key&&dayNow()===CARRY.day?(CARRY.buyers_share-0.5)*f:0,left=$('cbar'),now=0.5+shift;
 if(left){left.style.width=(100*now).toFixed(1)+'%';$('cbarwrap').style.display=CARRY?'':'none';$('cbarnote').textContent=CARRY?'now '+Math.round(100*now)+' / '+(100-Math.round(100*now))+' · '+Math.round(100*f)+'% of the carry left':''}
 if(Math.abs(shift)<0.003){t.style.display='none';return}t.style.display='';t.className=shift>0?'b':'s';t.style.left=(shift>0?50:50+100*shift)+'%';t.style.width=Math.abs(100*shift)+'%';
 t.firstChild.textContent=(shift>0?'buyers':'sellers')+' carried ground'}

// ---------------------------------------------------------------- live / replayed book: reserves and order sizes
let seenBook='',trail=[],trailId='';
const DEPTH={CME:'the ten levels CME publishes',NASDAQ:'all displayed Nasdaq size within 1% of the best price',IEX:'all displayed IEX size within 1% of the best price',DEMO:'nine invented levels a side'};
function reserveDraw(){const j=lastDepth,have=mode==='live'&&j&&j.tbq!=null&&j.tsq!=null&&j.tbq+j.tsq>0,share=have?j.tbq/(j.tbq+j.tsq):null;
 $('resbuy').style.width=have?(100*share).toFixed(1)+'%':'50%';$('resbar').className=have?'':'none';
 $('resnote').textContent=have?'Buy '+big(j.tbq)+' ('+Math.round(100*share)+'%) vs sell '+big(j.tsq)+' ('+(100-Math.round(100*share))+'%) resting: '+DEPTH[keyNow().split(':')[0]]+'.':mode==='replay'?'Not recorded for this replay (price and volume only).':'Waiting for a recorded order book.';
 const id=keyNow()+'|'+dayNow();if(id!==trailId){trailId=id;trail=[]}if(have){const t=minutes(timeNow());if(!trail.length||t!==trail[trail.length-1][0]){if(trail.length&&t<trail[trail.length-1][0])trail=[];trail.push([t,share])}}}
function sizesDraw(){const j=lastDepth,box=$('sizes');if(!box)return;if(mode!=='live'||!j||!(j.bids||[]).length){box.replaceChildren(el('div',{class:'sub',text:'Needs a recorded five-level book (a price-and-volume replay has none).'}));return}
 if(![...j.bids,...j.asks].some(x=>x[2]>0)){box.replaceChildren(el('div',{class:'sub',text:'This venue does not publish how many orders stand at a level.'}));return}
 const rows=[...[...j.asks].reverse().map(x=>['sell',...x]),...j.bids.map(x=>['buy',...x])].filter(r=>r[1]>0&&r[2]>0&&r[3]>0).map(r=>({side:r[0],p:r[1],q:r[2],n:r[3],avg:r[2]/r[3]}));
 const sorted=rows.map(r=>r.avg).sort((a,b)=>a-b),usual=sorted[sorted.length>>1]||1,most=Math.max(1,...sorted);
 box.replaceChildren(el('div',{class:'szr head'},...['price','size','orders','average per order'].map(t=>el('span',{text:t}))),...rows.map(r=>{const wall=r.avg>=3*usual&&(isCme(keyNow())||r.avg*r.p>=10000),bar=el('i',{});bar.style.width=Math.max(2,100*r.avg/most)+'%';
  return el('div',{class:'szr '+r.side+(wall?' wall':'')},el('span',{text:px(r.p)}),el('span',{text:big(r.q)}),el('span',{text:r.n}),el('span',{class:'avg'},bar,el('b',{text:big(r.avg)+(wall?' ◆ big orders':'')})))}))}

// ---------------------------------------------------------------- the recorded day over price and time, and volume at price
let HEAT=null,heatId='',PROF=null,profId='',span='session';
async function deepLoad(){if(!$('deep').open)return;const key=keyNow(),day=dayNow(),id=key+'|'+day;
 if(!key){$('heatnote').textContent='Choose an instrument to see its recorded book and volume profile.';return}
 if(id!==heatId){heatId=id;HEAT=null;$('heatnote').textContent='Reading the recorded book…';heatDraw();get('/api/depthview?key='+encodeURIComponent(key)+'&day='+day).then(j=>{if(id!==heatId)return;HEAT=j;heatDraw()}).catch(e=>{if(id===heatId){$('heatnote').textContent=e.message+'.';heatDraw()}})}
 if(id!==profId){profId=id;PROF=null;$('profnote').textContent='Reading the bars…';profDraw();get('/api/profile?key='+encodeURIComponent(key)+'&day='+day).then(j=>{if(id!==profId)return;PROF=j;profDraw()}).catch(e=>{if(id===profId)$('profnote').textContent=e.message+'.'})}}
function fit(cv,h){const w=cv.clientWidth||600,r=window.devicePixelRatio||1;if(cv.width!==Math.round(w*r)||cv.height!==Math.round(h*r)){cv.width=Math.round(w*r);cv.height=Math.round(h*r);cv.style.height=h+'px'}const c=cv.getContext('2d');c.setTransform(r,0,0,r,0,0);c.clearRect(0,0,w,h);c.font='10px system-ui';return[c,w,h]}
const hm=ts=>nyClock(ts).slice(0,5);
function heatDraw(){const cv=$('heat'),line=$('resline');if(!cv||!cv.getContext)return;const[c,W,H]=fit(cv,260),[l,LW,LH]=fit(line,86),H0=HEAT,L=50,w=W-L-4,h=H-18;
 if(!H0){return}const cw=w/H0.cols,ch=h/H0.rows,X=ts=>L+(ts-H0.from)/(H0.width_s*H0.cols)*w,Y=p=>h-(p-H0.low)/(H0.step*H0.rows)*h;
 for(const[x,y,side,v]of H0.cells){c.fillStyle=side===0?'rgba(34,197,94,'+(0.08+v*0.1)+')':'rgba(239,68,68,'+(0.08+v*0.1)+')';c.fillRect(L+x*cw,h-(y+1)*ch,cw+0.6,ch+0.6)}
 c.strokeStyle='#f8fafc';c.lineWidth=1.2;c.beginPath();let pen=false;H0.ltp.forEach((p,i)=>{if(p==null){pen=false;return}const x=L+(i+0.5)*cw;pen?c.lineTo(x,Y(p)):c.moveTo(x,Y(p));pen=true});c.stroke();
 c.textAlign='center';for(const m of H0.walls){c.fillStyle=GOLD;const x=X(m.ts),y=Y(m.price);c.beginPath();c.moveTo(x,y-6);c.lineTo(x-4,y+2);c.lineTo(x+4,y+2);c.fill()}
 c.strokeStyle='#38bdf8';c.lineWidth=1.6;for(const m of H0.pulls){const x=X(m.ts),y=Y(m.price);c.beginPath();c.moveTo(x-3,y-3);c.lineTo(x+3,y+3);c.moveTo(x+3,y-3);c.lineTo(x-3,y+3);c.stroke()}
 c.fillStyle=MUT;c.textAlign='right';for(let i=0;i<=4;i++){const p=H0.low+H0.step*H0.rows*i/4;c.fillText(px(+p.toFixed(2)),L-4,Math.max(9,Math.min(h,Y(p)+3)))}
 c.textAlign='center';for(let i=0;i<=4;i++){const ts=H0.from+H0.width_s*H0.cols*i/4;c.fillText(hm(ts),Math.max(L+14,Math.min(W-16,X(ts))),H-5)}
 // the buyers' share of resting size through the session
 const v=H0.book.filter(x=>x!=null),far=Math.max(0.05,...v.map(x=>Math.abs(x-0.5))),ly=s=>LH/2-(s-0.5)/far*(LH/2-8);
 l.fillStyle=MUT;l.textAlign='right';l.fillText(Math.round(100*(0.5+far))+'%',L-4,11);l.fillText('50%',L-4,LH/2+3);l.fillText(Math.round(100*(0.5-far))+'%',L-4,LH-3);l.strokeStyle='#334155';l.beginPath();l.moveTo(L,LH/2);l.lineTo(W-4,LH/2);l.stroke();
 H0.book.forEach((s,i)=>{if(s==null)return;l.fillStyle=s>=0.5?GREEN:RED;const x=L+i*cw;l.fillRect(x,Math.min(LH/2,ly(s)),cw+0.5,Math.abs(ly(s)-LH/2)+1)});
 const t=timeNow();if(t&&(TAPE||mode==='replay')){const ts=nyTime(H0.day,t),x=X(ts);if(x>=L&&x<=W-4)for(const[g,hh]of[[c,h],[l,LH]]){g.strokeStyle=GOLD;g.lineWidth=1;g.beginPath();g.moveTo(x,0);g.lineTo(x,hh);g.stroke()}}
 $('heatnote').textContent=H0.recorded[0].toUpperCase()+H0.recorded.slice(1)+'. Green = buy size resting at that price, red = sell size (five visible levels, one snapshot a second); white = price; ▲ a wall appeared; ✕ a large order was pulled without trading. Lower strip: buyers’ share of the resting size.'}
function profDraw(){const cv=$('prof');if(!cv||!cv.getContext)return;const[c,W,H]=fit(cv,300),p=PROF&&PROF[span];for(const b of $('profspan').children)b.className=b.dataset.s===span?'on':'';if(!p)return;
 const bins=p.bins,most=Math.max(1,...bins.map(b=>b[1])),L=52,h=(H-8)/bins.length,Y=i=>H-4-(i+1)*h,idx=price=>(price-bins[0][0])/p.step;
 c.fillStyle='rgba(250,204,21,.09)';const top=Y(idx(p.vah)-0.5),bottom=Y(idx(p.val)+0.5)+h;c.fillRect(L,top,W-L-4,Math.max(h,bottom-top));
 bins.forEach((b,i)=>{c.fillStyle=b[0]===p.poc?GOLD:b[0]>=p.val&&b[0]<=p.vah?'#60a5fa':'#475569';c.fillRect(L,Y(i)+0.5,(W-L-90)*b[1]/most,Math.max(1,h-1))});
 c.fillStyle=MUT;c.textAlign='right';const every=Math.max(1,Math.ceil(bins.length/12));bins.forEach((b,i)=>{if(i%every===0)c.fillText(px(b[0]),L-4,Y(i)+h/2+3)});
 c.fillStyle=GOLD;c.textAlign='left';const i=bins.findIndex(b=>b[0]===p.poc);c.fillText('POC '+px(p.poc),W-84,Y(i)+h/2+3);
 if(lastLtp||mode==='replay'){const now=mode==='replay'?(JPL[jbar]||{}).c:lastLtp,y=Y(idx(now))+h/2;if(now&&y>0&&y<H){c.strokeStyle='#f8fafc';c.setLineDash([4,3]);c.beginPath();c.moveTo(L,y);c.lineTo(W-4,y);c.stroke();c.setLineDash([])}}
 $('profnote').textContent=(span==='session'?dayWords(PROF.day):'Last '+p.days.length+' sessions')+' · most traded price (POC) '+px(p.poc)+' · 70% of volume between '+px(p.val)+' and '+px(p.vah)+' · from '+p.source+' bars, each bar’s volume spread over its range (an approximation). Dashed = the price on screen.'}
$('profspan').replaceChildren(...[['session','This session'],['five','Last 5 sessions']].map(([s,t])=>el('button',{type:'button','data-s':s,onclick:()=>{span=s;profDraw()},text:t})));
for(const b of $('cn').querySelectorAll('button'))b.onclick=()=>{carryN=+b.dataset.n;try{localStorage.setItem('ow.carryN',carryN)}catch(e){}cnDraw();loadFollow()};
cnDraw();
$('deep').addEventListener('toggle',()=>{deepLoad();setTimeout(()=>{heatDraw();profDraw()},50)});
addEventListener('resize',()=>{heatDraw();profDraw()});
let slow=0;
setInterval(()=>{const k=keyNow();$('follow').style.display=k?'':'none';loadFollow();tiltDraw();reserveDraw();if($('deep').open){sizesDraw();deepLoad();if(++slow%4===0){heatDraw();profDraw()}}
 for(const b of $('strip').children)b.classList.toggle('on',b.title.includes(dayNow()))},700);
window.__owDepth={state:()=>({carry:CARRY&&CARRY.banner,share:CARRY&&CARRY.buyers_share,fade:fade(),strip:STRIP&&STRIP.days.length,heat:HEAT&&HEAT.cells.length,profile:!!PROF})};
})();

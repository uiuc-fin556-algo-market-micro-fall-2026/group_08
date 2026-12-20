/* The battle in 3D: the same book the flat view shows, drawn on a plain canvas with our own perspective (no library).
   Across = price (buyers left, sellers right) · up = resting size · into the distance = earlier moments. Drawing only: nothing is computed that the flat view
   does not already know, and nothing is sent anywhere. Art: Kenney "Mini Arena" models and the game's Kenney sprites (CC0). */
(function(){
'use strict';
const ROWS=34,GAP=0.62,WIDE=11,TALL=4.2;
const GREEN=[34,197,94],RED=[239,68,68],GOLD=[250,204,21],STONE=[148,163,184];
let on=false,rows=[],lastStep=-1,lastRow=0,idOf='',mid=null,half=12,full=1,cam={yaw:-0.2,pitch:0.55,dist:30},spin=false,faces=[],cv,ctx,W=0,H=0,sparks=[],seenSt=-1;
const rgb=(c,k,a)=>'rgba('+Math.round(Math.min(255,c[0]*k))+','+Math.round(Math.min(255,c[1]*k))+','+Math.round(Math.min(255,c[2]*k))+','+(a==null?1:a)+')';

// ---------------------------------------------------------------- the camera
let sy,cy,sp,cp,focal;
function aim(){sy=Math.sin(cam.yaw);cy=Math.cos(cam.yaw);sp=Math.sin(cam.pitch);cp=Math.cos(cam.pitch);focal=Math.min(W*1.08,H*1.9)}
function project(x,y,z){const dz=z-6,dy=y-1.2,x1=x*cy-dz*sy,z1=x*sy+dz*cy,y2=dy*cp+z1*sp,z2=z1*cp-dy*sp,d=z2+cam.dist;if(d<1)return null;return[W/2+focal*x1/d,H*0.45-focal*y2/d,d]}
function poly(points,colour,edge,depth){const p=points.map(q=>project(q[0],q[1],q[2]));if(p.some(q=>!q))return;
 const area=(p[1][0]-p[0][0])*(p[2][1]-p[0][1])-(p[1][1]-p[0][1])*(p[2][0]-p[0][0]);if(depth==null&&area>=0)return;          // facing away (flat floor pieces are always drawn)
 faces.push({p,d:depth==null?p.reduce((a,q)=>a+q[2],0)/p.length:depth,colour,edge})}
function box(x,z,y0,w,d,h,c,a,edge){const x0=x-w/2,x1=x+w/2,z0=z-d/2,z1=z+d/2,y1=y0+h;
 poly([[x0,y0,z0],[x0,y1,z0],[x1,y1,z0],[x1,y0,z0]],rgb(c,0.82,a),edge);       // front
 poly([[x0,y1,z0],[x0,y1,z1],[x1,y1,z1],[x1,y1,z0]],rgb(c,1.15,a),edge);       // top
 poly([[x0,y0,z1],[x0,y1,z1],[x0,y1,z0],[x0,y0,z0]],rgb(c,0.58,a),edge);       // left
 poly([[x1,y0,z0],[x1,y1,z0],[x1,y1,z1],[x1,y0,z1]],rgb(c,0.58,a),edge);       // right
 poly([[x1,y0,z1],[x1,y1,z1],[x0,y1,z1],[x0,y0,z1]],rgb(c,0.45,a),edge)}       // back
function line(a,b,colour,width){const p=project(a[0],a[1],a[2]),q=project(b[0],b[1],b[2]);if(!p||!q)return;ctx.strokeStyle=colour;ctx.lineWidth=width;ctx.beginPath();ctx.moveTo(p[0],p[1]);ctx.lineTo(q[0],q[1]);ctx.stroke()}
function text(s,x,y,z,colour,size,align){const p=project(x,y,z);if(!p)return;ctx.font='600 '+(size||11)+'px system-ui,sans-serif';ctx.textAlign=align||'center';ctx.lineWidth=3;ctx.strokeStyle='rgba(0,0,0,.75)';ctx.strokeText(s,p[0],p[1]);ctx.fillStyle=colour;ctx.fillText(s,p[0],p[1])}

// ---------------------------------------------------------------- the downloaded art
// a model drawn once for the camera's angle into its own small picture, then stood on the field like a cut-out
const SPRITE=150,cache=new Map(),pics={};
function sprite(name,tint,heading){const M=window.OW_MODELS&&window.OW_MODELS[name];if(!M)return null;
 const yb=Math.round(cam.yaw/0.09),pb=Math.round(cam.pitch/0.09),key=name+'|'+(tint||'')+'|'+heading+'|'+yb+'|'+pb;let got=cache.get(key);if(got)return got;
 const yaw=yb*0.09+heading,pitch=pb*0.09,a=Math.sin(yaw),b=Math.cos(yaw),c=Math.sin(pitch),d=Math.cos(pitch),k=SPRITE/1000,n=M.v.length/3,pts=new Array(n);
 for(let i=0;i<n;i++){const x=M.v[3*i],y=M.v[3*i+1],z=M.v[3*i+2],x1=x*b-z*a,z1=x*a+z*b;pts[i]=[x1,y*d+z1*c,z1*d-y*c,x,y,z]}
 const el=document.createElement('canvas');el.width=SPRITE*2;el.height=Math.round(SPRITE*1.9);const g=el.getContext('2d'),ox=SPRITE,oy=Math.round(SPRITE*1.45),tris=[];
 for(let i=0;i<M.f.length;i+=4){const p=pts[M.f[i]],q=pts[M.f[i+1]],r=pts[M.f[i+2]];
  const ux=q[0]-p[0],uy=q[1]-p[1],uz=q[2]-p[2],vx=r[0]-p[0],vy=r[1]-p[1],vz=r[2]-p[2],nx=uy*vz-uz*vy,ny=uz*vx-ux*vz,nz=ux*vy-uy*vx,len=Math.hypot(nx,ny,nz)||1;
  tris.push([(p[2]+q[2]+r[2])/3,p,q,r,0.62+0.45*Math.max(0,(nx*-0.35+ny*0.75+nz*-0.55)/len),M.c[M.f[i+3]]])}
 tris.sort((x,y)=>y[0]-x[0]);const mix=tint==='B'?GREEN:tint==='S'?RED:tint==='G'?GOLD:null,share=name==='banner'?0.75:name==='character-soldier'?0.45:0.22;
 for(const [,p,q,r,light,hex] of tris){let col=[parseInt(hex.slice(1,3),16),parseInt(hex.slice(3,5),16),parseInt(hex.slice(5,7),16)];if(mix)col=col.map((v,i)=>v*(1-share)+mix[i]*share);
  g.beginPath();g.moveTo(ox+p[0]*k,oy-p[1]*k);g.lineTo(ox+q[0]*k,oy-q[1]*k);g.lineTo(ox+r[0]*k,oy-r[1]*k);g.closePath();g.fillStyle=g.strokeStyle=rgb(col,light);g.lineWidth=0.7;g.fill();g.stroke()}
 got={el,ox,oy};cache.set(key,got);if(cache.size>160)cache.delete(cache.keys().next().value);return got}
// stand a model (or one of the flat sprites) on the ground at x, z with the given height
function stand(name,tint,heading,x,y,z,h){const s=sprite(name,tint,heading),p=project(x,y,z);if(!s||!p)return false;const k=focal*h/p[2]/SPRITE;
 faces.push({d:p[2],img:s.el,at:[p[0]-s.ox*k,p[1]-s.oy*k,s.el.width*k,s.el.height*k]});return true}
function picture(name){const art=window.ARMY_ART;if(!art||!art[name])return null;let i=pics[name];if(!i){i=pics[name]=new Image();i.src=art[name]}return i.complete&&i.width?i:null}
function billboard(name,x,y,z,h,alpha,flip){const img=picture(name),p=project(x,y,z);if(!img||!p)return;const hh=focal*h/p[2],w=hh*img.width/img.height;faces.push({d:p[2]-0.01,img,at:[p[0]-w/2,p[1]-hh,w,hh],alpha,flip})}

// ---------------------------------------------------------------- what is on the field
const book=map=>[...map].filter(([,q])=>q>0);
function remember(){const id=(mode==='live'?liveKey:mode==='replay'?RNAME+RDAY:'sim'+scen)+'|'+TICK;
 if(id!==idOf){idOf=id;rows=[];mid=null;lastStep=-1;sparks=[];seenSt=-1}
 if(step<lastStep){rows=[];sparks=[];seenSt=-1}
 const now=performance.now();if(step===lastStep||now-lastRow<450)return;lastStep=step;lastRow=now;
 const b=book(bids),a=book(asks);if(!b.length&&!a.length)return;rows.unshift({b,a,p:price()});if(rows.length>ROWS)rows.pop()}
function orders(){const out=new Map();if(mode==='live'&&lastDepth)for(const list of [lastDepth.bids,lastDepth.asks])for(const [p,q,n] of list||[])if(p>0&&n>0)out.set(Math.round(p/TICK),q/n);return out}
function measure(){const now=price();if(now==null)return false;const t=now/TICK;
 const near=[...book(bids).sort((x,y)=>y[0]-x[0]).slice(0,6),...book(asks).sort((x,y)=>x[0]-y[0]).slice(0,6)];
 const reach=Math.max(6,...near.map(([k])=>Math.abs(k-t)))*1.18;
 mid=mid==null||Math.abs(t-mid)>half*1.5?t:mid+(t-mid)*0.08;half=half+(reach-half)*0.08;
 const sizes=near.map(x=>x[1]).sort((x,y)=>x-y),top=sizes.length?sizes[Math.floor(0.9*(sizes.length-1))]:1;full=full<=1?top:full+(Math.max(1,top)-full)*0.05;return true}
const X=t=>(t-mid)/half*WIDE,Y=q=>0.08+Math.min(1.35,Math.sqrt(q/full))*TALL;

function ground(){poly([[-WIDE-1,0,-3.4],[-WIDE-1,0,ROWS*GAP+0.6],[WIDE+1,0,ROWS*GAP+0.6],[WIDE+1,0,-3.4]],'#0d1f18','#1f3a2c',1e6);
 for(let k=0;k<=ROWS;k+=6)poly([[-WIDE-1,0.005,k*GAP],[-WIDE-1,0.005,k*GAP+0.04],[WIDE+1,0.005,k*GAP+0.04],[WIDE+1,0.005,k*GAP]],'#173226',null,9.5e5)}
// the ground the carried side starts with, fading as the session runs (the same rule as the flat view's banner)
function carried(){const d=window.__owDepth&&window.__owDepth.state();if(!d||d.share==null||mode==='sim')return;const shift=(d.share-0.5)*d.fade;if(Math.abs(shift)<0.004)return;
 const px=X(price()/TICK),to=px+shift*2*WIDE,c=shift>0?GREEN:RED,x0=Math.min(px,to),x1=Math.max(px,to);
 poly([[x0,0.02,-3.2],[x0,0.02,1.4],[x1,0.02,1.4],[x1,0.02,-3.2]],rgb(c,0.9,0.35),null,9e5);
 text((shift>0?'buyers':'sellers')+' carried ground',(x0+x1)/2,0.05,-3.0,'#e5e7eb',10)}
function landscape(){const span=half*1.15;
 for(let i=rows.length-1;i>=1;i--){const r=rows[i],z=i*GAP,a=Math.max(0.12,0.75-i/ROWS*0.7);
  for(const [side,list,c] of [['b',r.b,GREEN],['a',r.a,RED]]){const near=list.filter(([t])=>Math.abs(t-mid)<=span).sort((x,y)=>Math.abs(x[0]-mid)-Math.abs(y[0]-mid)).slice(0,7);
   for(const [t,q] of near)box(X(t),z,0,Math.max(0.18,Math.min(0.9,WIDE/half*0.8)),GAP*0.82,Y(q)*0.8,c,a)}}}
function army(){const avg=orders(),unit=Math.max(1,full/9),wide=Math.max(0.3,Math.min(1.05,WIDE/half*0.85));
 for(const [list,c,dir] of [[book(bids).sort((x,y)=>y[0]-x[0]).slice(0,6),GREEN,-1],[book(asks).sort((x,y)=>x[0]-y[0]).slice(0,6),RED,1]]){
  list.forEach(([t,q],rank)=>{const x=X(t);if(Math.abs(x)>WIDE+0.8)return;
   box(x,0,0,wide,0.5,Y(q),c,0.96,rank===0?'rgba(255,255,255,.55)':null);
   // soldiers in front of their level: more size, more soldiers; bigger average orders, bigger soldiers
   const n=Math.min(8,Math.max(1,Math.ceil(q/unit*0.7))),big=avg.has(t)?Math.max(0.85,Math.min(1.55,Math.sqrt(avg.get(t)/(full/14||1)))):1,s=0.21*big,cols=2;
   for(let k=0;k<n;k++){const bob=Math.abs(Math.sin(performance.now()/260+k+t))*(mode==='sim'||!paused?0.05:0),sx=x+((k%cols)-(cols-1)/2)*s*1.6,sz=-0.7-Math.floor(k/cols)*s*2.4;
    if(!stand('character-soldier',dir<0?'B':'S',dir<0?-0.7:0.7,sx,bob,sz,s*4.2)){box(sx,sz,bob,s,s*0.8,s*1.5,c,1);box(sx,sz,bob+s*1.5,s*0.7,s*0.7,s*0.7,[236,205,170],1)}}
   if(big>=1.35)billboard(dir<0?'tankG':'tankR',x,0,-1.9,0.75,1,dir>0);
   text(qty(q),x,Y(q)+0.35,0,dir<0?'#bbf7d0':'#fecaca',10);
   if(rank<3||wide>0.6)text((t*TICK).toFixed(dec()),x,0.02,-3.25+(rank%2)*0.42,'#94a3b8',9)})}}
function castles(){for(const [t,f] of forts){const x=X(t);if(Math.abs(x)>WIDE+0.5||!(f.hp>0))continue;const ratio=f.peak>0?Math.max(0.25,Math.min(1,f.hp/f.peak)):1,h=1.1+1.7*ratio,side=f.side==='B'?'B':'S';
  if(!stand(f.kind==='oi'?'wall-gate':'wall',side,0,x,0,1.0,h))box(x,1.0,0,0.8,0.55,h,STONE,0.97);
  stand('banner',side,0,x+0.55,0,0.7,h*0.95);
  text(f.label||'wall',x,h+0.55,1.0,'#e2e8f0',10)}}
// the arena around the field: trees down both sides and the price column in gold
function scenery(){for(let k=0;k<6;k++){const z=1.5+k*3.6;stand('tree',null,k,-WIDE-0.75,0,z,1.9);stand('tree',null,k+2,WIDE+0.75,0,z,1.9)}}
function pricePath(){const pts=rows.map((r,i)=>r.p==null?null:[Math.max(-WIDE,Math.min(WIDE,X(r.p/TICK))),0.12,i*GAP]).filter(Boolean);
 for(let i=1;i<pts.length;i++)line(pts[i-1],pts[i],'rgba(250,204,21,'+Math.max(0.15,1-i/ROWS)+')',2)}
// shots: volume traded just now flies up at its price
function fire(){for(const tr of trades)if(tr.st>seenSt){sparks.push({t:tr.t,side:tr.side,q:tr.v||tr.q,born:performance.now()})}seenSt=Math.max(seenSt,step);if(sparks.length>60)sparks=sparks.slice(-60)}
function shots(){const now=performance.now(),most=Math.max(1,...sparks.map(s=>s.q));sparks=sparks.filter(s=>now-s.born<900);
 for(const s of sparks){const x=X(s.t);if(Math.abs(x)>WIDE)continue;const k=(now-s.born)/900,from=s.side>0?-1.6:1.6,p=project(x+from*(1-k),0.9+Math.sin(Math.PI*k)*2.6,-0.2);if(!p)continue;
  if(s.q>=most*0.7&&k>0.65){const boom=picture('boom'+(1+Math.floor((k-0.65)/0.35*11)));if(boom){const bw=focal*1.4/p[2];ctx.drawImage(boom,p[0]-bw/2,p[1]-bw/2,bw,bw)}}
  const r=(2.5+6*Math.sqrt(s.q/most))*focal/(p[2]*40);ctx.fillStyle=rgb(s.side>0?GREEN:RED,1.2,1-k*0.7);ctx.beginPath();ctx.arc(p[0],p[1],Math.max(1.5,r),0,7);ctx.fill()}}

function paint(){faces=[];aim();
 const sky=ctx.createLinearGradient(0,0,0,H);sky.addColorStop(0,'#0b1226');sky.addColorStop(1,'#05070f');ctx.fillStyle=sky;ctx.fillRect(0,0,W,H);
 remember();
 if((typeof noBattle==='function'&&noBattle())||!measure()||(!bids.size&&!asks.size)){ctx.fillStyle='#94a3b8';ctx.font='13px system-ui';ctx.textAlign='center';ctx.fillText('No order book to stand an army on: pick a share, a replay or a practice battle.',W/2,H/2,W-24);return}
 ground();carried();scenery();landscape();castles();army();
 const px=X(price()/TICK);box(px,-0.1,0,0.07,0.07,TALL*1.35,GOLD,0.95);stand('column','G',0,px,0,0.55,1.5);
 faces.sort((a,b)=>b.d-a.d);
 for(const f of faces){if(f.img){const[x,y,w,h]=f.at;ctx.globalAlpha=f.alpha==null?1:f.alpha;if(f.flip){ctx.save();ctx.translate(x+w,y);ctx.scale(-1,1);ctx.drawImage(f.img,0,0,w,h);ctx.restore()}else ctx.drawImage(f.img,x,y,w,h);ctx.globalAlpha=1;continue}ctx.beginPath();f.p.forEach((q,i)=>i?ctx.lineTo(q[0],q[1]):ctx.moveTo(q[0],q[1]));ctx.closePath();ctx.fillStyle=f.colour;ctx.fill();if(f.edge){ctx.strokeStyle=f.edge;ctx.lineWidth=1;ctx.stroke()}}
 pricePath();fire();shots();
 text(coin()+price().toFixed(dec()),px,TALL*1.35+0.45,-0.1,'#facc15',14);
 const sum=m=>[...m.values()].reduce((a,q)=>a+Math.max(0,q),0),b=sum(bids),a=sum(asks);
 ctx.font='700 12px system-ui';ctx.textAlign='left';ctx.fillStyle='#4ade80';ctx.fillText('BUYERS '+qty(b),10,18);ctx.textAlign='right';ctx.fillStyle='#f87171';ctx.fillText('SELLERS '+qty(a),W-10,18);
 ctx.textAlign='center';ctx.fillStyle='#64748b';ctx.font='10.5px system-ui';ctx.fillText(mode==='replay'?'Replay: real prices and volume, SIMULATED book':mode==='sim'?'Practice: SIMULATED book':'Recorded five-level book',W/2,H-8,W-20)}

// ---------------------------------------------------------------- switching on, turning, zooming
function size(){const w=cv.clientWidth||600,h=Math.round(Math.max(320,Math.min(560,w*(w<620?1.05:0.52)))),r=Math.min(2,window.devicePixelRatio||1);
 if(W!==w||H!==h||cv.width!==Math.round(w*r)){W=w;H=h;cv.width=Math.round(w*r);cv.height=Math.round(h*r);cv.style.height=h+'px';ctx.setTransform(r,0,0,r,0,0)}}
let last=0;
function frame(now){if(!on)return;requestAnimationFrame(frame);if(now-last<33||document.hidden)return;last=now;const r=cv.getBoundingClientRect();if(r.bottom<-50||r.top>innerHeight+50){remember();return}
 size();if(spin)cam.yaw=0.75*Math.sin(now/6000);paint()}
function show(v){on=v;$('arena3d').style.display=v?'':'none';$('c3dbar').style.display=v?'':'none';$('army').style.display=v?'none':'';$('v3d').className=v?'on':'';$('v3d').textContent=v?'⬛ Flat view':'🧊 3D view';
 try{localStorage.setItem('ow.3d',v?'1':'')}catch(e){}if(v){rows=[];lastStep=-1;requestAnimationFrame(frame)}}
cv=$('arena3d');ctx=cv&&cv.getContext&&cv.getContext('2d');
if(!ctx)return;
$('v3d').onclick=()=>show(!on);
$('c3dreset').onclick=()=>{cam={yaw:-0.2,pitch:0.55,dist:30};spin=false;$('c3dspin').className=''};
$('c3dspin').onclick=()=>{spin=!spin;$('c3dspin').className=spin?'on':''};
$('c3din').onclick=()=>cam.dist=Math.max(14,cam.dist-3);$('c3dout').onclick=()=>cam.dist=Math.min(44,cam.dist+3);
const touches=new Map();let pinch=0;
cv.addEventListener('pointerdown',e=>{touches.set(e.pointerId,[e.clientX,e.clientY]);cv.setPointerCapture&&cv.setPointerCapture(e.pointerId);spin=false;$('c3dspin').className=''});
cv.addEventListener('pointermove',e=>{const was=touches.get(e.pointerId);if(!was)return;touches.set(e.pointerId,[e.clientX,e.clientY]);
 if(touches.size===1){cam.yaw=Math.max(-1.35,Math.min(1.35,cam.yaw+(e.clientX-was[0])*0.007));cam.pitch=Math.max(0.12,Math.min(1.25,cam.pitch+(e.clientY-was[1])*0.005))}
 else{const [a,b]=[...touches.values()],d=Math.hypot(a[0]-b[0],a[1]-b[1]);if(pinch)cam.dist=Math.max(14,Math.min(44,cam.dist*pinch/d));pinch=d}});
for(const k of ['pointerup','pointercancel','pointerleave'])cv.addEventListener(k,e=>{touches.delete(e.pointerId);if(touches.size<2)pinch=0});
cv.addEventListener('wheel',e=>{e.preventDefault();cam.dist=Math.max(14,Math.min(44,cam.dist+Math.sign(e.deltaY)*1.5))},{passive:false});
let start='';try{start=localStorage.getItem('ow.3d')||''}catch(e){}
if(start||new URLSearchParams(location.search).get('3d'))show(true);
window.__ow3d={show,sprite,state:()=>({on,rows:rows.length,faces:faces.length,half,yaw:cam.yaw,dist:cam.dist,sparks:sparks.length}),paint:()=>{size();paint()}};
})();

/* Answers the page's data requests from plain files (../data or ../demo), so nothing has to be running. Made by picture.py. */
(()=>{'use strict';
const load=s=>new Promise((ok,no)=>{const e=document.createElement('script');e.src=s;e.onload=()=>{e.remove();ok()};e.onerror=no;document.head.append(e)}),real=window.fetch&&window.fetch.bind(window),cache={};let dir='../data/';
const ready=(async()=>{try{await load('../data/bigdays.js')}catch(e){dir='../demo/';await load('../demo/bigdays.js')}window.BIGDEMO=dir==='../demo/';return window.BIGDAYS})();
const used=[],keep=(o,d)=>{const i=used.indexOf(d);if(i>=0)used.splice(i,1);used.push(d);while(used.length>3)used.shift();for(const k in o)if(!used.includes(k))delete o[k];return o[d]};      // only the last three days stay in memory
async function day(d){await ready;if(!(window.TAPE556||{})[d])await load(dir+'big_'+d.replace(/-/g,'')+'.js');return keep(TAPE556,d)}
function rows(b){if(b.rows)return b.rows;const f=b.frames,o=[];let L=0,V=0;const s={b:{p:0,g:-1},a:{p:0,g:1}},side=(k,i)=>{const x=f[k],z=s[k];z.p+=x.best[i];let c=z.p;const r=[];for(let j=0;j<5;j++){if(j)c+=z.g*x.gap[j-1][i];if(x.size[j][i])r.push([c/100,x.size[j][i],0])}return r};
 for(let i=0;i<f.n;i++){L+=f.ltp[i];V+=f.vol[i];o.push([f.t0+i,L/100,V,side('b',i),side('a',i),f.b.near[i]*100,f.a.near[i]*100])}for(const k in TAPE556)if(TAPE556[k]!==b)delete TAPE556[k].rows;return b.rows=o}
window.bigWall=(b,i)=>{const j=Math.min(b.frames.b.wall.length-1,Math.floor(i/5));return{b:b.frames.b.wall[j],a:b.frames.a.wall[j]}};
async function answer(u){const q=new URL(u,'http://x/'),p=q.pathname,a=k=>q.searchParams.get(k);await ready;const I=window.BIGINFO,d=a('day')||a('asof');
 if(p==='/api/info')return{...I,name:BIGDEMO?'Simulated':'QQQ: IEX’s order book, Nasdaq’s trades',days:BIGDAYS.map(x=>x[0]),why:BIGDEMO?{}:{orders:'IEX publishes the size at each price but not the number of orders'}};
 if(p==='/api/search')return[];if(p==='/api/picks')return{groups:[]};if(p==='/api/tapedays')return{days:BIGDAYS.map(x=>x[0])};
 if(p==='/api/days')return{key:I.key,note:'',days:BIGDAYS.map(x=>({day:x[0],depth:true,label:x[1]}))};if(p==='/api/events')return{days:[],day:d,events:[],saved:0};
 if(!d||!BIGDAYS.some(x=>x[0]===d))return{error:'no recording for that day'};const b=await day(d);
 if(p==='/api/tape')return{key:I.key,day:d,symbol:I.symbol,rows:rows(b),events:b.events.map(e=>({...e})),prev_close:b.prev[0],prev_day:b.prev[1]};
 return{'/api/map':b.map,'/api/profile':b.profile,'/api/depthview':b.depthview,'/api/carry':b.carry[a('n')||2]}[p]||{error:'not available here'}}
window.fetch=(u,o)=>{if(!String(u).startsWith('/api/'))return real(u,o);const k=String(u);return(cache[k]=cache[k]||answer(k).catch(()=>({error:'that day’s file could not be opened'}))).then(j=>{if(!(j&&j.rows))return{ok:true,json:async()=>j};delete cache[k];return{ok:true,json:async()=>j}})};
window.bigFront=async d=>{await ready;if(!(window.FRONT||{})[d])await load(dir+'front_'+d.replace(/-/g,'')+'.js');return keep(FRONT,d)};window.bigReady=ready;window.bigDay=day})();

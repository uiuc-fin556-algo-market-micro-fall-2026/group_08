/* The top of the game: search the tapes on this computer and replay any recorded day of a name.
   Uses the page's own battle (openKey, startTape, loadReplay). Read only. */
(function(){
'use strict';
const el=(tag,attrs,...kids)=>{const n=document.createElement(tag);for(const [k,v] of Object.entries(attrs||{})){if(k==='text')n.textContent=v;else if(k.startsWith('on'))n[k]=v;else n.setAttribute(k,v)}for(const c of kids)if(c!=null)n.append(c);return n};
const get=async u=>{const r=await fetch(u),j=await r.json().catch(()=>({error:'the game server did not answer'}));if(j&&j.error)throw new Error(j.error);return j};
const store=(k,v)=>{try{if(v===undefined)return JSON.parse(localStorage.getItem(k)||'null');localStorage.setItem(k,JSON.stringify(v))}catch(e){return null}};
const dayWords=(d,long)=>new Date(d+'T12:00:00Z').toLocaleDateString('en-US',{timeZone:'UTC',weekday:'short',day:'numeric',month:'short',...(long?{year:'numeric'}:{})});
const note=t=>{$('hdnote').textContent=t||''};

// ---------------------------------------------------------------- search and quick picks
let found=[],asked=0,wait=null,PICKS=[];
const recent=()=>store('owRecentUS')||[];
function choose(key){$('hres').replaceChildren();$('hq').value='';$('hq').blur();store('owRecentUS',[key,...recent().filter(k=>k!==key)].slice(0,8));picksDraw();
 history.replaceState(null,'','?key='+encodeURIComponent(key));openKey(key);showDays(key);$('themechip').scrollIntoView({block:'nearest'})}
function results(list,msg){$('hres').replaceChildren(...(list.length?list.map(r=>el('button',{type:'button',role:'option',onclick:()=>choose(r.key)},el('b',{text:r.key.split(':')[1]}),el('span',{text:r.name}),el('i',{text:r.key.split(':')[0]}))):msg?[el('div',{class:'sub',text:msg})]:[]))}
async function search(){const q=$('hq').value.trim(),n=++asked;if(!q){found=[];results([]);return}
 try{const j=await get('/api/search?q='+encodeURIComponent(q));if(n!==asked)return;found=j;results(found,'No tape matches “'+q+'”. Make one with make_tape.py (see the README).')}catch(e){if(n===asked){found=[];results([],'Search failed: '+e.message)}}}
$('hq').oninput=()=>{clearTimeout(wait);wait=setTimeout(search,200)};
$('hq').onkeydown=e=>{if(e.key==='Enter'&&found.length)choose(found[0].key);else if(e.key==='Escape'){results([]);$('hq').blur()}};
document.addEventListener('click',e=>{if(!e.target.closest('.hsearch'))results([])});
function picksDraw(){const have=new Set(PICKS.flatMap(g=>g.items.map(i=>i.key))),rows=[['Recent',recent().filter(k=>have.has(k)).map(key=>({key,name:key}))],...PICKS.map(g=>[g.title,g.items])];
 $('hpicks').replaceChildren(...rows.filter(r=>r[1].length).map(([title,list])=>el('div',{class:'hpick'},el('span',{text:title}),el('div',{},...list.map(p=>el('button',{type:'button',title:p.key,onclick:()=>choose(p.key),text:p.name}))))))}
get('/api/picks').then(j=>{PICKS=j.groups;picksDraw()}).catch(()=>{$('hpicks').textContent='The game server is not running: start it with python3 play.py'});

// ---------------------------------------------------------------- the recorded days of the name on screen
let dayKey='',DAYS=[],barsDay='';
const dayOn=()=>TAPE&&TAPE.key===dayKey?TAPE.day:barsDay;
async function showDays(key){if(!key)return;dayKey=key;barsDay='';DAYS=[];$('hdays').style.display='';$('hdname').textContent=key;$('hstrip').replaceChildren(el('span',{class:'sub',text:'Reading its recorded days…'}));note('');
 try{const j=await get('/api/days?key='+encodeURIComponent(key));if(key!==dayKey)return;DAYS=j.days;$('hdate').max=DAYS.length?DAYS[0].day:'';$('hdate').min=DAYS.length?DAYS[DAYS.length-1].day:'';daysDraw();note(DAYS.length?'Each day is a tape: five book levels, one snapshot a second.':'No tapes of it yet.')}
 catch(e){if(key===dayKey){$('hstrip').replaceChildren();note('Recorded days unavailable: '+e.message)}}}
function daysDraw(){$('hstrip').replaceChildren(...DAYS.map(d=>el('button',{type:'button',class:'hday deep'+(d.day===dayOn()?' on':''),'data-d':d.day,title:d.label,onclick:()=>playDay(d.day)},el('b',{text:dayWords(d.day)}),el('span',{text:'● '+d.label.replace(' only','')}))))}
async function playDay(day){const key=dayKey;if(!key||!day)return;const d=DAYS.find(x=>x.day===day);if(!d){note('No tape of '+key+' on '+dayWords(day,true)+'.');return}
 paused=false;$('pause').textContent='Pause';note('Loading '+dayWords(day,true)+'…');if(await startTape(key,day))note(dayWords(day,true)+': '+d.label+'.');else note($('tapenote').textContent)}
$('hlive').onclick=()=>{if(dayKey)openKey(dayKey)};
$('hdate').onchange=()=>playDay($('hdate').value);
setInterval(()=>{const k=curKey();if(k&&k!==dayKey)showDays(k);const on=dayOn();for(const b of $('hstrip').children)if(b.dataset.d)b.classList.toggle('on',b.dataset.d===on)},700);
const replay=async(key,day)=>{if(!key||!day)return;if(key!==dayKey||!DAYS.length)await showDays(key);await playDay(day)};
window.__owHub={choose,replay,state:()=>({key:dayKey,days:DAYS.length})};
})();

const $=id=>document.getElementById(id),all=(q,r=document)=>[...r.querySelectorAll(q)];
const media=p=>"/media?t="+T+"&path="+encodeURIComponent(p);
let S=null,P=null,rev=-1,sel=-1,tab="",stopAt=null,saver,wasRunning=false,box=null;
const el=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e};
const pad=n=>String(Math.floor(n)).padStart(2,"0");
const clock=(t,f)=>`${Math.floor(t/3600)}:${pad(t/60%60)}:${pad(t%60)}`+(f?"."+Math.floor(t*10%10+1e-6):"");
const secs=s=>{const n=s.trim().split(":").reduce((a,b)=>a*60+Number(b),0);return s.trim()&&isFinite(n)?n:null};
const size=b=>b>=1e9?(b/1e9).toFixed(2)+" GB":(b/1e6).toFixed(b<1e7?1:0)+" MB";
const left=s=>s>=3600?Math.floor(s/3600)+" h "+Math.round(s%3600/60)+" min":s>=60?Math.floor(s/60)+" min "+Math.round(s%60)+" s":Math.round(s)+" s";
let toastT;function toast(m){$("toast").textContent=m;$("toast").hidden=false;clearTimeout(toastT);toastT=setTimeout(()=>$("toast").hidden=true,4500)}
async function act(name,body={},quiet=false){let r;try{r=await(await fetch("/do/"+name,{method:"POST",headers:{"X-Token":T},body:JSON.stringify(body)})).json()}catch{if(!quiet)toast("Clipwich has stopped. Close this window and open it again.");throw 0}
  if(r.error){if(!quiet)toast(r.error);throw 0}return r.value}

/* movement: always short, and off when Windows or the person asks for calm */
const calm=matchMedia("(prefers-reduced-motion:reduce)"),moves=()=>!calm.matches&&S?.settings.motion!==false;
function countTo(node,n,show=String){const from=node._n??0;node._n=n;cancelAnimationFrame(node._r);if(!moves()||from===n||document.hidden)return void(node.textContent=show(n));const t0=performance.now(),step=t=>{const k=Math.min((t-t0)/650,1),e=1-(1-k)**3;node.textContent=show(Math.round(from+(n-from)*e));if(k<1)node._r=requestAnimationFrame(step)};node._r=requestAnimationFrame(step)}
function flip(box,change){const was=new Map([...box.children].map(c=>[c,c.getBoundingClientRect()]));change();if(!moves())return;let i=0;for(const c of box.children){const a=was.get(c),b=c.getBoundingClientRect();if(a){const x=a.left-b.left,y=a.top-b.top;if(x||y)c.animate([{transform:`translate(${x}px,${y}px)`},{transform:"none"}],{duration:380,easing:"cubic-bezier(.2,.8,.2,1)"})}else arrive(c,i++)}}
const arrive=(c,i=0)=>moves()&&c.animate([{opacity:0,transform:"translateY(14px)"},{opacity:1,transform:"none"}],{duration:320,delay:Math.min(i,12)*35,easing:"cubic-bezier(.2,.8,.2,1)",fill:"backwards"});
async function leave(c){if(moves())await c.animate([{opacity:1,transform:"none"},{opacity:0,transform:"scale(.92)"}],{duration:200,easing:"ease-in",fill:"forwards"}).finished}
function slice(){const b=document.querySelector(".tab[aria-selected=true]");if(b)$("slice").style.cssText=`transform:translate(${b.offsetLeft}px,${b.offsetTop}px);width:${b.offsetWidth}px;height:${b.offsetHeight}px`}
addEventListener("resize",slice);document.fonts.ready.then(slice);
let answer;function sure(title,text,yes){$("asktitle").textContent=title;$("asktext").textContent=text;$("askyes").textContent=yes;$("ask").showModal();return new Promise(r=>answer=r)}
$("askyes").onclick=()=>{answer(true);$("ask").close()};$("askno").onclick=()=>$("ask").close();$("ask").onclose=()=>answer(false);
addEventListener("unhandledrejection",e=>{if(e.reason===0)e.preventDefault()});
function go(t){const fresh=t!==tab;tab=t;["trending","download","clip","library","analysis","settings"].forEach(x=>$(x).hidden=x!==t);all(".tab").forEach(b=>b.setAttribute("aria-selected",b.dataset.tab===t));slice();if(fresh)[...$(t).children].filter(c=>!c.hidden).forEach(arrive);
  if(t==="library")loadLibrary();if(t==="analysis"&&S)openAnalysis();if(t==="settings")loadSpace();if(t==="trending"&&S?.twitch&&!H.list.length)loadTrending();if(t==="clip")drawStrip();else $("player").pause()}
all("[data-tab]").forEach(b=>b.onclick=()=>go(b.dataset.tab));all("[data-go]").forEach(b=>b.onclick=()=>go(b.dataset.go));

/* settings: every control with data-set saves itself */
function fill(){all("[data-set]").forEach(c=>{const v=S.settings[c.dataset.set];c.type==="checkbox"?c.checked=v:c.value=String(v)});$("mvtext").textContent=S.settings.music_volume;document.body.classList.toggle("still",!moves())}
all("[data-set]").forEach(c=>c.onchange=()=>{const k=c.dataset.set,old=S.settings[k];
  const v=c.type==="checkbox"?c.checked:typeof old==="number"?Number(c.value):c.value;S.settings[k]=v;if(k==="motion")fill();act("settings",{[k]:v})});$("mv").oninput=()=>$("mvtext").textContent=$("mv").value;

/* Groq key: only ever sent one way, the window is just told whether there is one */
$("groqsave").onclick=async()=>{if(!$("groqkey").value.trim())return toast("Paste your Groq key first.");$("groqsave").disabled=true;
  try{await act("groq_key",{key:$("groqkey").value});$("groqkey").value="";toast("Groq is ready.");poll()}finally{$("groqsave").disabled=false}};
$("writer").addEventListener("change",()=>{if($("writer").value==="groq"&&!S.groq)toast("Add your Groq key below. Until then, the AI on this computer writes.")});
$("groqoff").onclick=async()=>{await act("groq_key",{key:""});toast("Key removed.");poll()};
$("groqpage").onclick=()=>act("groq_page");

/* trending */
const H={list:[],who:null,turn:0},many=n=>n>=1e6?+(n/1e6).toFixed(1)+"M":n>=1e3?+(n/1e3).toFixed(n<1e4?1:0)+"K":String(n);
const ago=t=>{const h=(Date.now()-new Date(t))/36e5;return h<1?"less than an hour ago":h<24?Math.round(h)+" h ago":Math.round(h/24)+" d ago"};
async function loadTrending(){const turn=++H.turn,q=$("hsearch").value.trim();$("tops").textContent="";$("hots").textContent="";$("hothint").textContent="Asking Twitch...";$("topstitle").textContent=q?"Channels found":"Most viewers now";
  let d;try{d=await act("trending",{language:$("hlang").value,game:$("hgame").value,search:q})}catch(e){$("hothint").textContent="";throw e}if(turn!==H.turn)return;
  H.fresh=true;H.list=d.streamers;H.who=q&&H.list[0]?H.list[0].id:null;const g=$("hgame"),v=g.value,had=g.selectedOptions[0]?.textContent;g.textContent="";g.append(new Option("All games",""),...d.games.map(x=>new Option(x.name,x.id)));if(v&&![...g.options].some(o=>o.value===v))g.append(new Option(had,v));g.value=v;
  if(!H.list.length){$("hothint").textContent=q?"No channel with that name.":"Nobody is live with these filters.";return}paintTops();loadHots()}
function paintTops(){$("tops").textContent="";const search=!!$("hsearch").value.trim();if(!search){const a=el("button");a.style.gridTemplateColumns="1fr";a.setAttribute("aria-pressed",H.who===null);a.append(el("b","","All of these streamers"));a.onclick=()=>{H.who=null;paintTops();loadHots()};$("tops").append(a)}
  H.list.forEach((s,i)=>{const b=el("button"),im=el("img","face"),t=el("span");im.alt="";im.loading="lazy";im.onerror=()=>im.style.visibility="hidden";if(s.face)im.src=s.face;t.style.minWidth=0;t.append(el("b","",s.name),el("span","hint",s.game||"No game"));b.append(el("span","hint num",search?"":String(i+1)),im,t,el("span","num",s.viewers===null?(s.live?"Live":""):many(s.viewers)));b.setAttribute("aria-pressed",H.who===s.id);b.onclick=()=>{H.who=s.id;paintTops();loadHots()};$("tops").append(b);if(H.fresh)arrive(b,i)});H.fresh=false}
async function loadHots(){const turn=++H.turn,one=H.list.find(s=>s.id===H.who);$("hots").textContent="";$("hothint").textContent="Looking for clips...";$("hotstitle").textContent=one?"Most watched clips of "+one.name:"Most watched clips";
  let L;try{L=await act("hot_clips",{who:one?[one.id]:H.list.slice(0,12).map(s=>s.id),period:$("hperiod").value})}catch(e){$("hothint").textContent="";throw e}if(turn!==H.turn)return;
  $("hothint").textContent=L.length?"":"No clips from this time. Try a longer period.";
  for(const c of L){const d=el("div","h"),sh=el("div","shot"),im=el("img"),r=el("div","row"),go1=el("button","go",c.made?"Clip again":"Clip this"),w=el("button","quiet","Watch");im.alt="";im.loading="lazy";im.onerror=()=>im.style.visibility="hidden";if(c.picture)im.src=c.picture;sh.append(im,el("span","len num",Math.round(c.seconds)+" s"));
    go1.onclick=async()=>{go1.disabled=true;try{await act("clip_this",{clip:c});go1.textContent="Being made";toast("Fetching this moment. The clip appears in your Library when it's done.");poll()}catch(e){go1.disabled=false;throw e}};w.onclick=()=>act("hot_watch",{url:c.url});
    r.append(go1,w);d.append(sh,el("div","ti",c.title||"Untitled clip"),el("div","hint",`${c.name}, ${many(c.views)} views, ${ago(c.created)}`));if(c.made)d.append(el("div","st ok","You already made this one"));if(!c.vod)d.append(el("div","hint","The full stream isn't available, so the clip itself is used."));d.append(r);$("hots").append(d);arrive(d,$("hots").children.length)}}
$("hlang").onchange=$("hgame").onchange=()=>{$("hsearch").value="";loadTrending()};$("hperiod").onchange=()=>H.list.length&&loadHots();$("hrefresh").onclick=()=>loadTrending();let finder;$("hsearch").oninput=()=>{clearTimeout(finder);finder=setTimeout(loadTrending,600)};
$("twpage").onclick=()=>act("twitch_page");$("twsave").onclick=async()=>{$("twsave").disabled=true;try{await act("twitch_key",{id:$("twid").value,secret:$("twsecret").value});$("twid").value=$("twsecret").value="";await poll();$("keybox").hidden=true;$("hotbox").hidden=false;loadTrending()}finally{$("twsave").disabled=false}};
$("keyoff").onclick=async()=>{await act("twitch_key",{});H.list=[];poll()};

/* analysis: keeps itself up to date while it's open */
const N={rows:null,pick:null,mine:null,turn:0,view:"who",span:"hours",trs:new Map(),vts:new Map(),peeked:0,counted:0,read:0,wait:180,reading:false};
const named=()=>S.settings.yt_name||S.settings.tt_name,now=()=>Date.now()/1000;
$("alang").innerHTML=$("hlang").innerHTML;
function tip(e,text){const t=$("tip");if(!text)return t.hidden=true;t.textContent=text;t.hidden=false;t.style.left=Math.min(e.clientX+14,innerWidth-t.offsetWidth-8)+"px";t.style.top=Math.max(8,e.clientY-40)+"px"}
const hover=(n,text)=>{n.onmousemove=e=>tip(e,text);n.onmouseleave=()=>tip()};
function openAnalysis(){$("annokey").hidden=S.twitch;$("anbox").hidden=!S.twitch;if(S.twitch&&!N.rows)loadWho();if(!N.mine){$("yname").value=S.settings.yt_name;$("tname").value=S.settings.tt_name;act("my_stats").then(m=>{N.mine=m;N.read=m.read;paintMine()})}tick()}
all("[data-view]").forEach(b=>b.onclick=()=>{N.view=b.dataset.view;all("[data-view]").forEach(x=>x.setAttribute("aria-pressed",x===b));$("vwho").hidden=N.view!=="who";$("vmine").hidden=N.view!=="mine";arrive($(N.view==="who"?"vwho":"vmine"));if(N.view==="mine"&&N.mine)paintMine();tick()});
all("[data-span]").forEach(b=>b.onclick=()=>{N.span=b.dataset.span;all("[data-span]").forEach(x=>x.setAttribute("aria-pressed",x===b));paintGrowth(true)});
/* viewers every 20 seconds, clip views every 5 minutes, your own pages every 3 minutes */
function tick(){if(tab!=="analysis"||!S)return;const who=N.view==="who",on=who?S.twitch&&N.rows:N.mine?.count&&named(),at=who?N.peeked:N.read,s=Math.max(Math.round(now()-at),0);
  $("live").hidden=!on;$("live").classList.toggle("busy",who?N.peeking:N.reading);$("livetext").textContent=(!who&&N.reading)?"Reading your pages":s<5?"Updated just now":s<90?`Updated ${s} s ago`:`Updated ${Math.round(s/60)} min ago`;
  if(document.hidden)return;if(who&&N.rows?.length&&!N.peeking){if(now()-N.counted>300)loadWho(true);else if(now()-N.peeked>20)peek()}
  if(!who&&N.mine&&named()&&!N.reading&&now()-Math.max(N.read,N.tried||0)>N.wait)readMine(true)}
setInterval(tick,1000);document.addEventListener("visibilitychange",tick);
async function peek(){N.peeking=true;try{const v=await act("live_viewers",{ids:N.rows.map(r=>r.id)},true);for(const r of N.rows){r.viewers=v[r.id]??null;if(r.viewers)r.per=+(r.views/r.viewers).toFixed(2)}paintWho()}catch{}finally{N.peeked=now();N.peeking=false}}
async function loadWho(quiet=false){quiet=quiet===true;const turn=++N.turn;N.counted=now();if(!quiet){$("antable").hidden=$("annote").hidden=$("pick").hidden=true;$("anhint").textContent="Counting clip views on Twitch. This takes a few seconds."}let d;
  try{d=await act("who_to_clip",{language:$("alang").value,game:$("agame").value},quiet)}catch(e){if(!quiet)$("anhint").textContent="";throw e}if(turn!==N.turn)return;N.rows=d.rows;N.pick=d.pick;N.peeked=N.counted=now();const g=$("agame"),v=g.value;g.textContent="";g.append(new Option("All games",""),...d.games.map(x=>new Option(x.name,x.id)));g.value=v;paintWho()}
function whoRow(r){const tr=el("tr"),im=el("img","face"),w=el("div","who"),t=el("div"),bar=el("div","bar"),i=el("i"),see=el("button","quiet","See clips"),x={tr,i,game:el("span","hint"),v:tr.insertCell?null:null};im.alt="";im.onerror=()=>im.style.visibility="hidden";if(r.face)im.src=r.face;t.append(el("b","",r.name),x.game);w.append(im,t);tr.insertCell().append(w);
  x.v=tr.insertCell();x.v.className="r num hide";x.n=el("span","num");bar.append(i,x.n);x.c=tr.insertCell();x.c.append(bar);x.ch=tr.insertCell();see.onclick=()=>seeClips(r.id);const z=tr.insertCell();z.className="r";z.append(see);return x}
function paintWho(){const by=$("aorder").value,L=[...N.rows].sort((a,b)=>(b[by]??-1e9)-(a[by]??-1e9)),k=by==="per"?"per":"views",top=Math.max(...L.map(r=>r[k]),.01),B=$("antable").tBodies[0];
  $("anhint").textContent=L.length?"":"Nobody is live with these filters.";$("antable").hidden=$("annote").hidden=!L.length;$("anwhat").textContent=by==="per"?"Clip views per viewer":"Clip views, last 7 days";
  $("pick").hidden=!N.pick;if(N.pick){$("pick").textContent="";const b=el("button","","See the clips");b.style.marginTop="10px";b.onclick=()=>seeClips(N.pick.id);$("pick").append(el("b","","Try "+N.pick.name),el("p","",N.pick.why),b)}
  flip(B,()=>{const ids=new Set(L.map(r=>r.id));for(const[id,x]of N.trs)if(!ids.has(id)){x.tr.remove();N.trs.delete(id)}
    for(const r of L){let x=N.trs.get(r.id);if(!x)N.trs.set(r.id,x=whoRow(r));B.append(x.tr);x.game.textContent=r.game||"No game";
      if(r.viewers===null){cancelAnimationFrame(x.v._r);x.v.textContent="Offline"}else{const was=x.v._n;countTo(x.v,r.viewers,many);if(was!==undefined&&was!==r.viewers&&moves())x.v.animate([{color:r.viewers>was?"#8fd97c":"#ff9d8a"},{}],1400)}
      if(k==="per"){cancelAnimationFrame(x.n._r);x.n._n=undefined;x.n.textContent=r.per.toFixed(1)}else countTo(x.n,r.views,many);hover(x.c,`${r.name}: ${r.views.toLocaleString()} views on ${r.clips} clips, ${r.before.toLocaleString()} the week before`);
      x.ch.className="r num "+(r.change>0?"up":r.change<0?"down":"");x.ch.textContent=r.change===null?"Too few to compare":r.change>0?`Up ${r.change}%`:r.change<0?`Down ${-r.change}%`:"The same"}});
  requestAnimationFrame(()=>{for(const r of L)N.trs.get(r.id).i.style.width=Math.max(r[k]/top*100,0)+"%"})}
function seeClips(id){H.list=N.rows.map(x=>({...x}));H.who=id;$("hsearch").value="";$("hlang").value=$("alang").value;$("hperiod").value="week";$("topstitle").textContent="Most viewers now";go("trending");paintTops();loadHots()}
$("alang").onchange=$("agame").onchange=()=>loadWho();$("aorder").onchange=()=>N.rows&&paintWho();$("arefresh").onclick=()=>loadWho();
async function readMine(quiet=false){quiet=quiet===true;if(N.reading)return;N.reading=true;N.tried=now();$("mread").disabled=true;if(!quiet)$("mhint").textContent="Reading your pages. This can take half a minute.";
  const names=quiet?{youtube:S.settings.yt_name,tiktok:S.settings.tt_name}:{youtube:$("yname").value,tiktok:$("tname").value};
  try{N.mine=await act("read_stats",names,quiet);Object.assign(S.settings,{yt_name:N.mine.names.youtube,tt_name:N.mine.names.tiktok});N.read=N.mine.read;N.wait=N.mine.problem?Math.min(N.wait*2,1800):180;paintMine();$("mhint").textContent=N.mine.problem||"New counts come in by themselves while this page is open. YouTube and TikTok can be a little behind themselves."}
  catch(e){N.wait=Math.min(N.wait*2,1800);$("mhint").textContent=quiet?"Your pages couldn't be read just now. Trying again later.":"Your views couldn't be read.";throw e}finally{N.reading=false;$("mread").disabled=false;tick()}}
$("mread").onclick=()=>readMine();
function paintMine(){const m=N.mine;$("mbox").hidden=!m.count;if(!m.count)return;if(!N.figs){N.figs=[["total","views in total",many],["today","views today",n=>"+"+many(n)],["count","clips",String],["typical","views for a typical clip",many]].map(([k,t,f])=>{const d=el("div"),b=el("b","num");d.append(b,el("span","hint",t));$("figs").append(d);return[k,b,f]})}
  for(const[k,b,f]of N.figs)countTo(b,m[k],f);paintGrowth();
  const B=$("by");if(!m.by.length){B.textContent="";B.append(el("p","hint","Fill in the streamer when you post a clip, and this shows whose clips do best for you."))}else{const w=el("div","bybars"),top=Math.max(...m.by.map(b=>b.typical),1);for(const b of m.by){const r=el("div"),i=el("i");i.style.width=b.typical/top*100+"%";r.append(el("span","",b.name),i,el("span","num",many(b.typical)));hover(r,`${b.name}: ${b.count} clip${b.count>1?"s":""}, typically ${b.typical.toLocaleString()} views`);w.append(r)}B.replaceChildren(w)}
  const T1=$("mtable").tBodies[0],L=m.videos.slice(0,30);flip(T1,()=>{const urls=new Set(L.map(v=>v.url));for(const[u,x]of N.vts)if(!urls.has(u)){x.tr.remove();N.vts.delete(u)}
    for(const v of L){let x=N.vts.get(v.url);if(!x){const tr=el("tr"),b=el("button","quiet cliplink",v.title||"Without title");b.title="Open in your browser";b.onclick=()=>act("open_video_page",{url:v.url});tr.insertCell().append(b);const s=tr.insertCell();s.className="hide hint";tr.insertCell().textContent=v.site==="youtube"?"Shorts":"TikTok";const g=tr.insertCell();g.className="r num up";const n=tr.insertCell();n.className="r num";N.vts.set(v.url,x={tr,s,g,n})}
      T1.append(x.tr);x.s.textContent=v.streamer||"Unknown";x.g.textContent=v.today?"+"+v.today.toLocaleString():"";countTo(x.n,v.views,n=>n.toLocaleString())}})}
function paintGrowth(draw=false){const G=$("growth"),hours=N.span==="hours",pts0=hours?N.mine.moments.map(([t,n])=>[t*1000,n]):N.mine.days.map(([d,n])=>[new Date(d+"T12:00").getTime(),n]);
  if(pts0.length<2){G.textContent="";return G.append(el("p","hint",hours?"The line starts with the next reading, in about 3 minutes. Leave this page open.":"This line needs two days. Clipwich notes your total every day that you open this page."))}
  const W=520,Hh=210,l=48,r=14,t=12,b=26,vals=pts0.map(d=>d[1]),hi0=Math.max(...vals),lo0=Math.min(...vals),span=Math.max(hi0-lo0,hi0*.02,4),step=[1,2,2.5,5,10].map(k=>k*10**Math.floor(Math.log10(span/3))).find(k=>span/k<=4),lo=Math.max(0,Math.floor(lo0/step)*step),hi=Math.max(Math.ceil(hi0/step)*step,lo+step),t0=pts0[0][0],t1=pts0.at(-1)[0],X=x=>l+(x-t0)/(t1-t0||1)*(W-l-r),Y=v=>t+(hi-v)/(hi-lo)*(Hh-t-b);
  const when=x=>hours?new Date(x).toLocaleString("en-GB",t1-t0>72e6?{weekday:"short",hour:"2-digit",minute:"2-digit"}:{hour:"2-digit",minute:"2-digit"}):new Date(x).toLocaleDateString("en",{day:"numeric",month:"short"}),axis=v=>step<100&&hi>=1e3?v.toLocaleString():many(Math.round(v));
  let g="";for(let v=lo;v<=hi+1e-6;v+=step)g+=`<path d="M${l} ${Y(v)}H${W-r}" stroke="#30453a"/><text x="${l-8}" y="${Y(v)+4}" text-anchor="end">${axis(v)}</text>`;
  const e=pts0.at(-1);G.innerHTML=`<svg viewBox="0 0 ${W} ${Hh}" role="img" aria-label="Total views from ${when(t0)} to ${when(e[0])}">${g}<text x="${l}" y="${Hh-6}">${when(t0)}</text><text x="${W-r}" y="${Hh-6}" text-anchor="end">${when(e[0])}</text><path class="ln" pathLength="1" d="M${pts0.map(d=>X(d[0]).toFixed(1)+" "+Y(d[1]).toFixed(1)).join("L")}" fill="none" stroke="#cf8420" stroke-width="2" stroke-linejoin="round"/><path class="x" stroke="#b9c7b8" visibility="hidden"/><circle class="o" r="5" cx="${X(e[0])}" cy="${Y(e[1])}" fill="#cf8420" stroke="#1f2e26" stroke-width="2"/></svg>`;
  if((draw||!N.drawn)&&moves())G.querySelector(".ln").animate([{strokeDasharray:"1 1",strokeDashoffset:1},{strokeDasharray:"1 1",strokeDashoffset:0}],{duration:700,easing:"ease-out"});N.drawn=true;
  const v=G.firstChild;v.onmousemove=ev=>{const q=v.getBoundingClientRect(),k=Math.min(q.width/W,q.height/Hh),x=(ev.clientX-q.left-(q.width-W*k)/2)/k,d=pts0.reduce((a,c)=>Math.abs(X(c[0])-x)<Math.abs(X(a[0])-x)?c:a);v.querySelector(".x").setAttribute("d",`M${X(d[0])} ${t}V${Hh-b}`);v.querySelector(".x").setAttribute("visibility","visible");v.querySelector(".o").setAttribute("cx",X(d[0]));v.querySelector(".o").setAttribute("cy",Y(d[1]));tip(ev,`${when(d[0])}: ${d[1].toLocaleString()} views`)};v.onmouseleave=()=>{tip();v.querySelector(".x").setAttribute("visibility","hidden");v.querySelector(".o").setAttribute("cx",X(e[0]));v.querySelector(".o").setAttribute("cy",Y(e[1]))}}

/* downloads */
const rows=new Map(),LIVE=["waiting","starting","downloading","finishing"];
$("get").onclick=async()=>{await act("download",{links:$("links").value,start:$("from").value,end:$("to").value});$("links").value="";poll()};
$("links").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();$("get").click()}};
$("links").onpaste=()=>setTimeout(()=>{if($("links").value.trim())$("links").value=$("links").value.trim()+"\n"});
$("dlfolder").onclick=()=>act("folder",{which:"downloads"});
function makeRow(d){const r=el("div","dl"),top=el("div","row"),site=el("span","site "+d.site,d.site),t=el("span","t"),bar=el("div","track"),fact=el("div","facts num");
  bar.append(el("i"));const b={};for(const[k,label,fn]of[["open","Open in Clip",async()=>{await act("open",{path:b.d.path});await poll();go("clip")}],["show","Show in folder",()=>act("show",{path:b.d.path})],["retry","Retry",()=>act("download_retry",{id:d.id})],["cancel","Cancel",()=>act("download_cancel",{id:d.id})],["remove","Remove from list",()=>act("download_remove",{id:d.id})]]){b[k]=el("button",k==="open"?"go":k==="show"||k==="retry"?"":"quiet",label);b[k].onclick=()=>fn().then(poll)}
  top.append(site,t,b.open,b.show,b.retry,b.cancel,b.remove);r.append(top,bar,fact);return Object.assign(b,{r,t,bar,fact})}
function showDownloads(){const ids=new Set(S.downloads.map(d=>d.id));for(const[id,x]of rows)if(!ids.has(id)){x.r.remove();rows.delete(id)}
  S.downloads.forEach((d,i)=>{let x=rows.get(d.id);if(!x){x=makeRow(d);rows.set(d.id,x)}x.d=d;if($("dls").children[i]!==x.r){const isNew=!x.r.isConnected;$("dls").insertBefore(x.r,$("dls").children[i]||null);if(isNew)arrive(x.r,i)}if(x.was&&x.was!=="done"&&d.status==="done"&&moves())x.r.animate([{background:"#ffc02e3a"},{background:"transparent"}],1200);x.was=d.status;
    const live=LIVE.includes(d.status);x.t.textContent=x.t.title=d.title;x.bar.hidden=!live;x.bar.classList.toggle("wait",d.status==="starting"||d.status==="finishing");
    x.bar.firstChild.style.width=d.pct+"%";x.open.hidden=x.show.hidden=d.status!=="done";x.retry.hidden=!["failed","cancelled"].includes(d.status);x.cancel.hidden=!live;x.remove.hidden=live;
    x.fact.className="facts num"+(d.status==="failed"?" err":"");x.fact.textContent="";
    const add=(s,big)=>x.fact.append(el(big?"b":"span","",s));
    if(d.status==="downloading"){add(Math.floor(d.pct)+"%",1);add(d.speed?(d.speed/1e6).toFixed(1)+" MB/s":"Measuring speed",1);add(size(d.done)+(d.total?" of "+size(d.total):""));if(d.eta)add(left(d.eta)+" left")}
    else add({waiting:S.update.running?"Waiting for the downloader update":"Waiting for a free slot",starting:"Getting the video details",finishing:"Joining picture and sound",done:"Downloaded",failed:d.error,cancelled:"Cancelled"}[d.status])});
  $("nodls").hidden=S.downloads.length>0;const n=S.downloads.filter(d=>LIVE.includes(d.status)).length;$("dlcount").hidden=!n;$("dlcount").textContent=n}

/* clip */
const player=$("player"),color=m=>`var(--${["funny","angry","emotional"].includes(m.type)?m.type:"interesting"})`;
all("[data-pick]").forEach(b=>b.onclick=async()=>{b.disabled=true;try{await act("pick");await poll()}finally{b.disabled=false}});
async function loadProject(){const old=P&&P.video,oldRev=P&&P.rev;P=await act("project");$("noclip").hidden=!!P;$("bench").hidden=!P;$("bench").style.display=P?"grid":"none";if(!P)return;
  $("vname").textContent=P.name;if(P.video!==old){player.src=media(P.video);$("noplay").hidden=true}
  if(P.video!==old||P.rev!==oldRev){sel=-1;P.moments.forEach(m=>m.on=m.on!==false);drawList();if(P.video===old||P.moments.length)[...$("list").children].forEach(arrive);if(P.moments.length)pick(0,false);else $("edit").hidden=true}
  $("note").hidden=!P.note;$("note").textContent=P.note;$("cam").textContent=P.facecam?"Change face cam":"Mark face cam";drawStrip()}
player.onerror=()=>{if(player.src)$("noplay").hidden=false};
player.onloadedmetadata=()=>{if(P&&!P.duration){P.duration=player.duration;drawStrip()}};
player.ontimeupdate=()=>{if(P&&P.duration)$("head").style.left=player.currentTime/P.duration*100+"%";if(stopAt!==null&&player.currentTime>=stopAt){player.pause();stopAt=null}};
function drawStrip(){if(!P||tab!=="clip")return;const c=$("strip").querySelector("canvas"),W=c.clientWidth,H=c.clientHeight,r=devicePixelRatio;c.width=W*r;c.height=H*r;const g=c.getContext("2d");g.scale(r,r);g.fillStyle="#6b8273";
  const n=P.loudness.length;for(let i=0;i<n;i++){const h=Math.max(2,P.loudness[i]*H*.86);g.fillRect(i/n*W,(H-h)/2,Math.max(1,W/n-1),h)}
  $("total").textContent=P.duration?clock(P.duration):"";$("segs").textContent="";
  P.moments.forEach((m,i)=>{const s=el("button","seg"+(i===sel?" on":"")+(m.on?"":" off"));s.title=s.ariaLabel=m.title;s.style.cssText=`left:${m.start/P.duration*100}%;width:${(m.end-m.start)/P.duration*100}%;--c:${color(m)}`;s.onclick=e=>{e.stopPropagation();pick(i,true)};$("segs").append(s)});updateFoot()}
$("strip").onclick=e=>{if(!P||!P.duration)return;const r=$("strip").getBoundingClientRect();stopAt=null;player.currentTime=(e.clientX-r.left)/r.width*P.duration};
addEventListener("resize",drawStrip);
function drawList(){$("list").textContent="";P.moments.forEach((m,i)=>{const r=el("div","m");r.style.setProperty("--c",color(m));const t=el("input");t.type="checkbox";t.checked=m.on;t.ariaLabel="Export this clip";
  t.onclick=e=>{e.stopPropagation();m.on=t.checked;save();drawStrip()};const img=el("img");img.alt="";if(m.thumb)img.src=media(m.thumb);
  const x=el("div"),k=el("div","row num");k.append(el("span","k",m.type),el("span","tm hint"),el("span","hint",m.score+"/100"));x.append(k,el("div","ti"),el("div","why",m.reason||""));r.append(t,img,x);r.onclick=()=>pick(i,true);r.title=m.text||"";$("list").append(r);label(i)});
  $("nomoments").hidden=P.moments.length>0;$("mcount").textContent=P.moments.length?`${P.moments.length} moments`:"Moments"}
function label(i){const r=$("list").children[i],m=P.moments[i];r.querySelector(".ti").textContent=m.title;r.querySelector(".tm").textContent=clock(m.start)+", "+Math.round(m.end-m.start)+" s"}
function pick(i,play){sel=i;const m=P.moments[i];[...$("list").children].forEach((r,k)=>r.classList.toggle("on",k===i));$("edit").hidden=false;$("start").value=clock(m.start,1);$("end").value=clock(m.end,1);$("title").value=m.title;$("hooktext").value=m.hook||"";paintMusic();
  drawStrip();player.currentTime=m.start;stopAt=m.end;if(play){player.play().catch(()=>{});$("list").children[i].scrollIntoView({block:"nearest"})}}
function save(){clearTimeout(saver);const v=P.video,m=P.moments;saver=setTimeout(()=>{if(P&&P.video===v)act("moments",{moments:m})},500)}
function setTime(k,v){const m=P.moments[sel],n={start:m.start,end:m.end,[k]:v};if(v===null||n.end<=n.start||n.start<0||P.duration&&n.end>P.duration+1)toast("The clip has to end after it starts, and stay inside the video.");else{m[k]=v;label(sel);save()}
  $("start").value=clock(m.start,1);$("end").value=clock(m.end,1);stopAt=m.end;drawStrip()}
$("start").onchange=e=>setTime("start",secs(e.target.value));$("end").onchange=e=>setTime("end",secs(e.target.value));
$("setstart").onclick=()=>setTime("start",Math.round(player.currentTime*10)/10);$("setend").onclick=()=>setTime("end",Math.round(player.currentTime*10)/10);
$("title").oninput=e=>{P.moments[sel].title=e.target.value;label(sel);save()};$("hooktext").oninput=e=>{P.moments[sel].hook=e.target.value;save()};
const tickAll=v=>{if(!P)return;P.moments.forEach(m=>m.on=v);all("#list input").forEach(i=>i.checked=v);save();drawStrip()};$("all").onclick=()=>tickAll(true);$("none").onclick=()=>tickAll(false);
function updateFoot(){const c=P?P.moments.filter(m=>m.on):[],busy=S.job.running||S.queued>0;$("export").textContent=c.length?`Export ${c.length} clip${c.length>1?"s":""}`:"Export clips";$("export").disabled=!c.length||busy;$("find").disabled=busy;
  $("footnote").textContent=c.length?left(c.reduce((a,m)=>a+m.end-m.start,0))+" of video in total":""}
$("find").onclick=async()=>{await act("find");poll()};$("export").onclick=async()=>{await act("export",{clips:P.moments.filter(m=>m.on)});poll()};$("cancel").onclick=()=>act("cancel");

/* music: one window for a moment before export and for a finished clip */
let tracks=[],M=null,A=null;
const moodOf=m=>m.type==="angry"?"":"mood"in m?(m.mood==="none"?"":m.mood):m.type==="emotional"?"warm":"";
const trackOf=id=>tracks.find(t=>t.id===id),mmss=t=>`${Math.floor(t/60)}:${pad(t%60)}`;
function autoMix(m){const want=m.music||"auto";if(want==="none"||want==="auto"&&S.settings.music!=="fit")return null;const mood=want==="auto"?moodOf(m):want,fit=tracks.filter(t=>t.mood===mood),L=fit.some(t=>t.own)?fit.filter(t=>t.own):fit;
  return mood&&L.length?{track:L[Math.floor(m.start)%L.length].id,volume:S.settings.music_volume,duck:true,from:0,to:null,offset:0}:null}
async function getTracks(){tracks=await act("tracks",{},true)}
async function paintMusic(){if(!tracks.length)await getTracks().catch(()=>{});const m=P&&P.moments[sel];if(!m)return;const own="mix"in m,x=own?m.mix:autoMix(m),t=x&&trackOf(x.track);$("musicname").textContent=(own?"":"Automatic: ")+(t?t.name:own?"No music":"no music");$("music").classList.toggle("on",!!t)}
all("[data-set=music]").forEach(i=>i.addEventListener("change",()=>setTimeout(paintMusic,50)));
$("music").onclick=()=>{const m=P.moments[sel];player.pause();openMixer({moment:m,title:m.title,src:media(P.video),base:m.start,len:m.end-m.start,mix:"mix"in m?m.mix:autoMix(m),dry:""})};
async function openClipMusic(c){const d=await act("clip_music",{path:c.path});tracks=d.tracks;if(d.locked){if(await sure("Make this clip again first?",d.locked,"Redo captions"))redo(c);return}
  openMixer({clip:c,title:c.name,src:media(c.path)+"&v="+c.made+c.size,base:0,len:0,mix:d.mix,dry:d.dry?media(d.dry)+"&v="+c.made+c.size:""})}
async function openMixer(o){M=o;await getTracks().catch(()=>{});if(M!==o)return;M.mix=o.mix?{volume:50,duck:true,from:0,to:null,offset:0,...o.mix}:null;M.last=M.mix||{volume:S.settings.music_volume,duck:true,from:0,to:null,offset:0};
  $("mixtitle").textContent="Music for "+o.title;$("mixauto").hidden=!o.moment;$("mixvideo").src=o.src;$("mixvideo").onloadedmetadata=()=>{if(M!==o)return;if(!M.len)M.len=$("mixvideo").duration;$("mixvideo").currentTime=M.base;paintMix()};sound();A.dry.src=o.dry||"";if(!o.dry)A.dry.removeAttribute("src");loadTune();paintTracks();paintMix();$("mixer").showModal();$("mixtracks").querySelector("[aria-checked=true]")?.scrollIntoView({block:"nearest"})}
function sound(){if(A)return;const c=new AudioContext(),dry=new Audio(),song=new Audio();song.loop=true;const v=c.createMediaElementSource($("mixvideo")),d=c.createMediaElementSource(dry),s=c.createMediaElementSource(song),vg=c.createGain(),talk=c.createGain(),sg=c.createGain(),an=c.createAnalyser();sg.gain.value=0;an.fftSize=1024;v.connect(vg);vg.connect(talk);d.connect(talk);talk.connect(an);talk.connect(c.destination);s.connect(sg);sg.connect(c.destination);A={c,dry,song,vg,sg,an,buf:new Float32Array(1024),low:0}}
function loadTune(){const t=M.mix&&trackOf(M.mix.track);if(!t){A.song.pause();A.song.removeAttribute("src");M.tune="";return}if(M.tune!==t.id){M.tune=t.id;A.song.src=media(t.path);A.song.onloadedmetadata=()=>{if(M){M.long=A.song.duration;paintMix()}}}}
function paintTracks(){const B=$("mixtracks");B.textContent="";const add=(id,name,mood)=>{const b=el("button","tk"),on=(M.mix?.track||"")===id;b.type="button";b.setAttribute("role","radio");b.setAttribute("aria-checked",on);const e=el("span","eq");e.append(el("i"),el("i"),el("i"));b.append(e,el("span","",name),el("span","hint",mood));b.onclick=()=>{M.mix=id?{...M.last,...M.mix,track:id,offset:M.mix?.track===id?M.mix.offset:0}:null;if(M.mix)M.last=M.mix;[...B.children].forEach(x=>x.setAttribute("aria-checked",x===b));loadTune();paintMix();if(id)start()};B.append(b)};
  add("","No music","");for(const t of tracks)add(t.id,t.name,t.own?"Yours"+(t.mood?", "+t.mood:""):t.mood)}
function paintMix(){const x=M.mix,len=M.len||1;$("mixset").classList.toggle("off",!x);all("#mixset input,#mixset button").forEach(i=>i.disabled=!x);const y=x||M.last;$("mixvol").value=y.volume;$("mixvoltext").textContent=Math.round(y.volume)+"%";$("mixduck").checked=y.duck;const max=Math.max((M.long||60)-5,1);$("mixoff").max=max;$("mixoff").value=y.offset;$("mixofftext").textContent=mmss(y.offset);
  const a=y.from,b=y.to??len;$("lanebed").style.left=a/len*100+"%";$("lanebed").style.width=Math.max(b-a,0)/len*100+"%";$("mixrange").textContent=a<.05&&b>=len-.05?"the whole clip":`${mmss(a)} to ${mmss(b)}`}
const setMix=v=>{if(!M?.mix)return;Object.assign(M.mix,v);paintMix()};
$("mixvol").oninput=e=>setMix({volume:+e.target.value});$("mixduck").onchange=e=>setMix({duck:e.target.checked});$("mixoff").oninput=e=>{setMix({offset:+e.target.value});M.seek=true};
for(const[id,k]of[["gripa","from"],["gripb","to"]]){const g=$(id),put=v=>{const len=M.len,x=M.mix,a=x.from,b=x.to??len;setMix(k==="from"?{from:+Math.min(Math.max(v,0),b-1).toFixed(2)}:{to:v>=len-.15?null:+Math.max(Math.min(v,len),a+1).toFixed(2)});M.seek=true};
  g.onpointerdown=e=>{if(!M.mix)return;e.stopPropagation();e.preventDefault();g.focus();g.setPointerCapture(e.pointerId);g.onpointermove=m=>{const r=$("lane").getBoundingClientRect();put((m.clientX-r.left)/r.width*M.len)}};g.onpointerup=g.onpointercancel=()=>g.onpointermove=null;
  g.onkeydown=e=>{const d={ArrowLeft:-.5,ArrowRight:.5}[e.key];if(d&&M.mix){e.preventDefault();put((k==="from"?M.mix.from:M.mix.to??M.len)+d)}}}
$("lane").onpointerdown=e=>{const r=$("lane").getBoundingClientRect();$("mixvideo").currentTime=M.base+(e.clientX-r.left)/r.width*M.len;M.seek=true};
const mv=$("mixvideo");async function start(){A.c.resume();if(mv.currentTime>=M.base+M.len-.2||mv.currentTime<M.base-.1)mv.currentTime=M.base;await mv.play().catch(()=>toast("This video can't be previewed here. Saving still works."))}
$("mixplay").onclick=()=>mv.paused?start():mv.pause();mv.onclick=()=>$("mixplay").click();mv.onplay=()=>{$("mixplay").textContent="Pause";$("mixer").classList.add("playing");M.seek=true;requestAnimationFrame(follow)};
mv.onpause=()=>{$("mixplay").textContent="Play";$("mixer").classList.remove("playing");A.song.pause();A.dry.pause();A.sg.gain.value=0};
/* the same sums as the export: 40·log10(v/50)-5 dB, softer while somebody talks, faded at both ends */
function follow(){if(!M||mv.paused)return;const t=mv.currentTime-M.base,x=M.mix;$("lanehead").style.left=Math.min(Math.max(t/M.len,0),1)*100+"%";if(t>=M.len-.03){mv.pause();mv.currentTime=M.base;return}
  const dry=A.dry.hasAttribute("src");A.vg.gain.value=dry?0:1;if(dry){if(Math.abs(A.dry.currentTime-t)>.12)A.dry.currentTime=t;if(A.dry.paused)A.dry.play().catch(()=>{})}
  const end=x?x.to??M.len:0;if(x&&A.song.hasAttribute("src")&&t>=x.from&&t<end){const want=x.offset+t-x.from,L=A.song.duration||1;if(M.seek||Math.abs(A.song.currentTime-want%L)>.35&&!A.song.seeking){A.song.currentTime=want%L;M.seek=false}if(A.song.paused)A.song.play().catch(()=>{});
    A.an.getFloatTimeDomainData(A.buf);let e=0;for(const v of A.buf)e+=v*v;const db=10*Math.log10(e/A.buf.length+1e-9),goal=x.duck?Math.max(0,(db+26)*2/3):0;A.low+=(goal-A.low)*(goal>A.low?.25:.02);const long=end-x.from,fi=Math.min(1.2,long/3),fo=Math.min(1.5,long/3),fade=Math.min(1,(t-x.from)/fi,(end-t)/fo);
    A.sg.gain.value=x.volume<1?0:10**((40*Math.log10(x.volume/50)-5-A.low)/20)*Math.max(fade,0)}else{A.sg.gain.value=0;A.song.pause()}requestAnimationFrame(follow)}
$("mixclose").onclick=()=>$("mixer").close();$("mixer").onclose=()=>{mv.pause();mv.removeAttribute("src");mv.load();A.song.pause();A.song.removeAttribute("src");A.dry.removeAttribute("src");M=null};
$("mixsave").onclick=async()=>{const o=M;mv.pause();if(o.moment){o.moment.mix=o.mix?{...o.mix}:null;delete o.moment.music;save();paintMusic();$("mixer").close();return toast(o.mix?"Music saved. It goes in when you export.":"This clip gets no music.")}
  mv.removeAttribute("src");mv.load();$("mixsave").disabled=true;$("mixsave").textContent="Saving...";try{await act("clip_music_save",{path:o.clip.path,mix:o.mix});$("mixer").close();toast(o.mix?"The music is in the clip.":"The music is out of the clip.");loadLibrary()}catch(e){if(M){mv.src=o.src;mv.currentTime=o.base}throw e}finally{$("mixsave").disabled=false;$("mixsave").textContent="Save"}};
$("mixauto").onclick=()=>{const m=M.moment;delete m.mix;delete m.music;save();paintMusic();$("mixer").close();toast("Clipwich chooses the music for this clip.")};
$("mymusic").onclick=()=>{act("music_folder");$("mixnote").textContent="Put your files in this folder, or in the folder of a mood. They show up here when you come back. Only use music you have the rights to."};
addEventListener("focus",async()=>{if(M){const n=tracks.length;await getTracks().catch(()=>{});if(M&&tracks.length!==n)paintTracks()}});

/* face cam */
const shot=$("shot"),img=shot.querySelector("img");let from=null;
$("cam").onclick=async()=>{const p=await act("frame",{at:player.currentTime||0});img.src=media(p)+"&v="+Date.now();box=null;$("box").hidden=true;$("camsave").disabled=true;$("camdlg").showModal()};
$("camclose").onclick=()=>$("camdlg").close();
const at=e=>{const r=img.getBoundingClientRect();return[Math.min(Math.max((e.clientX-r.left)/r.width,0),1),Math.min(Math.max((e.clientY-r.top)/r.height,0),1)]};
shot.onpointerdown=e=>{from=at(e);shot.setPointerCapture(e.pointerId)};
shot.onpointermove=e=>{if(!from)return;const p=at(e),x=Math.min(p[0],from[0]),y=Math.min(p[1],from[1]),w=Math.abs(p[0]-from[0]),h=Math.abs(p[1]-from[1]);box=[x,y,w,h].map(n=>+n.toFixed(4));$("box").hidden=false;$("box").style.cssText=`left:${x*100}%;top:${y*100}%;width:${w*100}%;height:${h*100}%`;$("camsave").disabled=w<.03||h<.03};
shot.onpointerup=()=>from=null;
function onTop(){S.settings.layout="facecam";fill();return act("settings",{layout:"facecam"})}
$("camsave").onclick=async()=>{await act("facecam",{box});P.facecam=box;$("cam").textContent="Change face cam";await onTop();$("camdlg").close();toast("Face cam saved. It goes on top of your clips.")};
$("camauto").onclick=async()=>{await act("facecam_auto");$("camdlg").close();poll()};

/* library */
const making=new Set(),cards=new Map();
function redo(c){return act("recheck",{paths:[c.path],every:true}).then(()=>{making.add(c.path);cards.get(c.path)?.d.classList.add("making");toast("Making this clip again. It replaces the old one.");poll()})}
function makeCard(c){const d=el("div","c"),b=el("button","pic"),i=el("img"),r=el("div","row"),o=el("button","go","Post"),mu=el("button","quiet","Music"),f=el("button","quiet","Redo captions"),more=el("details","more"),sm=el("summary","","\u22ef"),menu=el("div"),x={d,i,c,info:el("div","hint"),state:el("div")};i.loading="lazy";sm.ariaLabel=sm.title="More";i.alt="Play "+c.name;b.append(i,el("span","again","Making it again"));
  b.onclick=()=>{const v=$("play").querySelector("video");v.src=media(x.c.path)+"&v="+x.c.made+x.c.size;$("play").showModal();v.play().catch(()=>{})};o.onclick=()=>openPost(x.c.path);mu.onclick=()=>openClipMusic(x.c);f.onclick=()=>redo(x.c);
  for(const[t,fn]of[["Thumbnail",()=>openCover(x.c)],["Copy post text",()=>navigator.clipboard.writeText(x.c.post.trim()).then(()=>toast("Title and hashtags copied"),()=>toast("Couldn't copy. The text is in the .txt file next to the clip."))],["Show in folder",()=>act("show",{path:x.c.path})],["Delete clip",async()=>{if(!await sure("Delete this clip?",`"${x.c.name}" is removed from this computer. Anything you already posted stays online.`,"Delete"))return;await act("delete_clip",{path:x.c.path});await leave(d);cards.delete(x.c.path);flip($("grid"),()=>d.remove());$("noclips").hidden=cards.size>0}]]){const m=el("button","quiet",t);m.onclick=()=>{more.open=false;fn()};menu.append(m)}
  more.append(sm,menu);r.append(o,mu,f,more);d.append(b,el("div","ti",c.name),x.info,x.state,r);return x}
async function loadLibrary(){let L=await act("library");$("noclips").hidden=L.length>0;$("recheckbox").hidden=!L.length;if($("show").value==="left")L=L.filter(c=>!Object.keys(c.posted).length);const G=$("grid");
  flip(G,()=>{const keep=new Set(L.map(c=>c.path));for(const[p,x]of cards)if(!keep.has(p)){x.d.remove();cards.delete(p)}
    L.forEach((c,n)=>{let x=cards.get(c.path);if(!x)cards.set(c.path,x=makeCard(c));x.c=c;if(G.children[n]!==x.d)G.insertBefore(x.d,G.children[n]||null);const src=c.thumb?media(c.thumb)+"&v="+c.made+c.cover:"";if(src&&x.src!==src){x.src=src;x.i.src=src}
      x.info.textContent=size(c.size)+(c.music?", music: "+c.music:"");x.state.textContent="";const on=Object.keys(c.posted).map(k=>k==="tiktok"?"TikTok":"Shorts").sort();if(on.length)x.state.append(el("div","st ok","Posted on "+on.join(" and ")));if(c.check)x.state.append(el("div","st "+c.check.status,c.check.why));x.d.classList.toggle("making",making.has(c.path))})})}
document.addEventListener("click",e=>all(".more[open]").forEach(m=>{if(!m.contains(e.target))m.open=false}));
/* thumbnail */
let C=null;
async function openCover(c){toast("Getting the pictures...");const d=await act("cover",{path:c.path});C={path:c.path,...d,turn:0};$("covertitle").textContent="Thumbnail for "+c.name;$("covertext").value=C.choice.text;$("toast").hidden=true;
  $("covertexts").replaceChildren(...d.texts.map(t=>{const b=el("button","",t);b.onclick=()=>{$("covertext").value=t;setCover({text:t})};return b}));
  $("coverstills").replaceChildren(...d.stills.map((p,n)=>{const b=el("button","still"),i=el("img");i.src=media(p)+"&v="+Date.now();i.alt="Picture "+(n+1);b.append(i);b.onclick=()=>setCover({still:n});return b}));
  $("covercolors").replaceChildren(...Object.entries(d.colors).map(([k,v])=>{const b=el("button","sw");b.style.background=v;b.title=b.ariaLabel=k;b.dataset.k=k;b.onclick=()=>setCover({color:k});return b}));
  $("covernote").textContent=d.clean?"":"The stream of this clip isn't here any more, so these pictures have captions in them. Redo captions gets clean ones.";$("coverbig").firstChild.removeAttribute("src");setCover({});$("cover").showModal()}
let coverT;function setCover(v){if(!C)return;Object.assign(C.choice,v);all("#coverlooks button").forEach(b=>b.setAttribute("aria-pressed",b.dataset.look===C.choice.look));all("#coverstills button").forEach((b,n)=>b.setAttribute("aria-pressed",n===C.choice.still));all("#covercolors button").forEach(b=>b.setAttribute("aria-pressed",b.dataset.k===C.choice.color));
  clearTimeout(coverT);coverT=setTimeout(async()=>{const o=C,turn=++o.turn;$("coverbig").classList.add("busy");try{const p=await act("cover_preview",{path:o.path,choice:o.choice});if(C===o&&turn===o.turn){const i=$("coverbig").firstChild;i.src=media(p)+"&v="+Date.now();await i.decode().catch(()=>{});arrive(i)}}finally{if(turn===o.turn)$("coverbig").classList.remove("busy")}},"text"in v?350:30)}
$("covertext").oninput=e=>setCover({text:e.target.value});all("#coverlooks button").forEach(b=>b.onclick=()=>setCover({look:b.dataset.look}));$("coverclose").onclick=()=>$("cover").close();$("cover").onclose=()=>C=null;
$("coversave").onclick=async()=>{const o=C;$("coversave").disabled=true;try{await act("cover_save",{path:o.path,choice:o.choice});$("cover").close();toast("Thumbnail saved next to the clip.");await loadLibrary();paintCover()}finally{$("coversave").disabled=false}};
function paintCover(){const x=Q&&cards.get(Q.path);if(!x)return;$("pcimg").hidden=!x.c.cover;$("pcedit").textContent=x.c.cover?"Change thumbnail":"Make a thumbnail";if(x.c.cover)$("pcimg").src=media(x.c.thumb)+"&v="+x.c.cover}
$("pcedit").onclick=()=>openCover(cards.get(Q.path).c);
/* space */
async function loadSpace(){const s=await act("space",{},true),streams=s.streams.reduce((a,x)=>a+x.size,0),parts=[["Your clips",s.clips,"--mark"],["Downloaded streams",streams,"--emotional"],["Old copies and leftovers",s.old+s.rest,"--angry"]],total=parts.reduce((a,p)=>a+p[1],0)||1,big=size(s.free);
  $("spacehint").textContent=big+" free. Clipwich uses "+size(total===1?0:total)+".";$("spacebar").hidden=total===1;$("spacebar").replaceChildren(...parts.map(p=>{const i=el("i");i.style.cssText=`flex-grow:${p[1]/total};background:var(${p[2]})`;return i}));$("spacekey").replaceChildren(...parts.map(p=>{const d=el("span"),i=el("i");i.style.background=`var(${p[2]})`;d.append(i,p[0]+" "+size(p[1]));return d}));
  $("spaceclean").hidden=s.old+s.rest<1e5;$("spaceclean").textContent=`Delete old copies and leftovers (${size(s.old+s.rest)})`;
  $("streams").replaceChildren(...s.streams.slice(0,12).map(v=>{const r=el("div","strow"),b=el("button","quiet","Delete");b.onclick=async()=>{if(!await sure("Delete this stream?",`"${v.name}" (${size(v.size)}) is removed from this computer. Your clips stay. To clip from it again, you'd have to download it again.`,"Delete"))return;await act("delete_stream",{path:v.path});await leave(r);toast(size(v.size)+" freed.");loadSpace();poll()};r.append(el("span","",v.name),el("span","hint num",size(v.size)),b);return r}))}
$("spaceclean").onclick=async()=>{if(!await sure("Delete old copies and leftovers?","These are the replaced clips that older versions kept, and files of clips and downloads that no longer exist. Your clips and streams stay.","Delete"))return;const n=await act("space_clean");toast(size(n)+" freed.");loadSpace()};
/* posting */
let Q=null,own={};   // Q = the clip being posted, own = texts the person typed, which suggestions never replace
const F={title:"yttitle",description:"ytdesc",caption:"ttcap"};
function texts(){const i=Q.ideas||{},who=$("streamer").value.trim(),me=$("channel").value.trim(),tags=(i.tags||[]),t=Q.pick??(i.titles||[Q.title])[0];
  const h=[...new Set([...(who?[who.toLowerCase().replace(/[^\p{L}\p{N}_]/gu,"")]:[]),...tags])].filter(Boolean).slice(0,5);
  return{title:t.slice(0,100),description:[i.description,[who&&"Streamer: "+who,me&&"Clipped by "+me].filter(Boolean).join("\n"),[...h,"shorts"].filter((x,n,a)=>a.indexOf(x)===n).map(x=>"#"+x).join(" ")].filter(Boolean).join("\n\n"),
    caption:[i.caption||t,h.map(x=>"#"+x).join(" ")].filter(Boolean).join(" ")}}
function paint(){const t=texts();for(const k in F)$(F[k]).value=own[k]??t[k];$("titlecount").textContent=`(${$("yttitle").value.length} of 100)`;
  $("ideas").textContent="";for(const x of(Q.ideas?.titles||[])){const b=el("button","",x);b.setAttribute("aria-pressed",$("yttitle").value===x);b.onclick=()=>{Q.pick=x;delete own.title;paint();keep()};$("ideas").append(b);if(Q.fresh)arrive(b,$("ideas").children.length)}Q.fresh=false;
  $("newideas").textContent=Q.ideas?"Suggest others":"Suggest texts";paintBy();$("ytdone").checked=!!Q.posted.youtube;$("ttdone").checked=!!Q.posted.tiktok}
function paintBy(){const big=S.settings.writer==="groq"&&S.groq,B=$("byline");B.textContent=big?"The next ones are written by GPT-OSS 120B at Groq. ":"The next ones are written by the AI on this computer. ";const b=el("button","quiet",big?"Use the one on this computer":"Use the bigger one at Groq");
  b.onclick=async()=>{if(!big){if(!S.groq){toast("Add your free Groq key in Settings first.");return}if(!await sure("Use the AI at Groq?","It writes better titles. For each clip where you press Suggest texts, the words said in it, the working title and the streamer's name are sent to Groq. The video never is.","Use it"))return}S.settings.writer=big?"local":"groq";fill();await act("settings",{writer:S.settings.writer});paintBy()};B.append(b)}
let keeper;function keep(){clearTimeout(keeper);const body={path:Q.path,texts:{...own},streamer:$("streamer").value,channel:$("channel").value};if(Q.pick)body.texts.title=Q.pick;keeper=setTimeout(()=>act("post_save",body),400);return body}
async function flush(){if(!Q)return;clearTimeout(keeper);const b=keep();clearTimeout(keeper);await act("post_save",b)}
async function openPost(path){Q=await act("post",{path});own={...Q.texts};$("streamer").value=Q.streamer;$("channel").value=Q.channel;$("ideahint").textContent=Q.ideas?"":"Let the AI write these for you. Fill in the streamer first.";
  $("postvideo").src=media(path);paint();paintCover();$("post").showModal()}
for(const k in F)$(F[k]).oninput=e=>{own[k]=e.target.value;if(k==="title"){Q.pick=undefined;$("titlecount").textContent=`(${e.target.value.length} of 100)`;all("#ideas button").forEach(b=>b.setAttribute("aria-pressed",b.textContent===e.target.value))}keep()};
$("streamer").oninput=$("channel").oninput=()=>{paint();keep()};
$("newideas").onclick=async()=>{await flush();await act("post_ideas",{path:Q.path});$("newideas").disabled=true;$("ideahint").textContent=S.job.running?"The app is busy with another job. Ideas come right after it.":"Writing ideas...";Q.waiting=true;poll()};
async function ideasReady(error){if(!Q||!Q.waiting)return;const n=await act("post",{path:Q.path});if(!error&&n.ideas?.made===Q.ideas?.made)return;Q.waiting=false;$("newideas").disabled=false;
  if(error)return $("ideahint").textContent=error+" You can still write the texts yourself.";Q.ideas=n.ideas;Q.fresh=true;$("ideahint").textContent="Pick a title. You can change everything.";if(Q.pick){Q.pick=undefined;delete own.title}paint();keep()}
const copy=(t,m)=>navigator.clipboard.writeText(t).then(()=>toast(m),()=>toast("Couldn't copy. Select the text and press Ctrl+C."));
$("ytopen").onclick=async()=>{await copy($("yttitle").value,"Title copied. Drag the clip onto the YouTube page.");await flush();act("post_open",{path:Q.path,site:"youtube"})};
$("ttopen").onclick=async()=>{await copy($("ttcap").value,"Caption copied. Drag the clip onto the TikTok page.");await flush();act("post_open",{path:Q.path,site:"tiktok"})};
$("ytcopy").onclick=()=>copy($("ytdesc").value,"Description copied.");
for(const[id,k]of[["ytdone","youtube"],["ttdone","tiktok"]])$(id).onchange=async e=>{Q.posted[k]=e.target.checked;await act("post_save",{path:Q.path,posted:{[k]:e.target.checked}})};
$("postclose").onclick=()=>$("post").close();$("post").onclose=async()=>{$("postvideo").pause();$("newideas").disabled=false;await flush();Q=null;loadLibrary()};$("show").onchange=loadLibrary;
$("play").onclose=()=>$("play").querySelector("video").pause();$("recheck").onclick=()=>act("recheck",{every:$("every").checked}).then(poll);$("clipfolder").onclick=()=>act("folder",{which:"clips"});
$("update").onclick=()=>act("update").then(poll);$("check").onclick=()=>act("check").then(poll);

/* keep up with the app */
let polling=false,lost=0;
async function poll(){if(polling)return;polling=true;try{const first=!S,r=await fetch("/state",{headers:{"X-Token":T}});if(!r.ok)throw 1;S=await r.json();lost=0;if(first)fill();showDownloads();
  const j=S.job,served=wasRunning&&!j.running&&!j.error&&j.text!=="Cancelled";if(served&&moves()){$("work").classList.add("done");setTimeout(()=>{$("work").classList.remove("done");poll()},1700)}$("work").hidden=!j.running&&!S.queued&&!$("work").classList.contains("done");$("cancel").hidden=!j.running&&!S.queued;$("worktext").textContent=j.text+(S.queued?` (${S.queued} more waiting)`:"");$("workbar").style.width=j.pct+"%";all("#work g").forEach(g=>g.classList.toggle("in",(j.running||$("work").classList.contains("done"))&&j.pct>=+g.dataset.at));
  $("joberr").hidden=!j.error||j.kind==="check";$("joberr").textContent=j.error;if(j.log.length){const L=$("log"),t=j.log.join("\n");if(L.textContent!==t){L.textContent=t;L.scrollTop=1e9}}
  const A=S.about;$("support").hidden=$("supportbtn").hidden=!A.donate;$("version").textContent="Version "+A.version;$("recheck").disabled=j.running&&j.kind==="recheck";if(j.summary){$("recheckresult").hidden=false;$("recheckresult").textContent=j.summary}
  $("abouttext").textContent="Version "+A.version+". "+(A.by?A.name+" by "+A.by+". ":A.name+". ")+(A.license?A.license+" ":"")+(A.donate?"If it saves you time, you can support it with a donation. You never have to.":"");
  $("keybox").hidden=S.twitch;$("hotbox").hidden=$("keyoff").hidden=!S.twitch;
  $("groqtext").textContent=S.groq?"On":"Off";$("groqoff").hidden=!S.groq;$("groqkey").placeholder=S.groq?"Saved. Paste a new one to replace it":"gsk_…";
  $("update").disabled=S.update.running;$("updatetext").textContent=S.update.text;
  if(S.rev!==rev){rev=S.rev;await loadProject()}
  if(j.kind==="post"&&!j.running&&Q?.waiting)await ideasReady(j.error||(j.text==="Cancelled"?"Cancelled.":""));
  if(wasRunning&&!j.running){if(j.kind==="recheck")making.clear();if(j.error&&j.kind!=="post")toast(j.error);else if(j.text!=="Cancelled"){if(j.kind==="export"){toast("Clips exported. They're in your Library.");if(tab==="library")loadLibrary()}if(j.kind==="recheck")toast(j.summary||"Clips checked.");if(j.kind==="facecam"){await onTop();toast("Face cam found. It goes on top of your clips.")}}if(j.kind==="recheck"&&tab==="library")loadLibrary()}
  wasRunning=j.running;updateFoot()}catch(e){if(++lost===4)toast("Clipwich has stopped. Close this window and open it again.")}finally{polling=false}}
addEventListener("beforeunload",e=>{if(S&&(S.job.running||S.downloads.some(d=>LIVE.includes(d.status))))e.preventDefault()});
addEventListener("pagehide",()=>navigator.sendBeacon("/do/bye?t="+T));
$("support").onclick=$("supportbtn").onclick=()=>act("donate");
go("download");poll();setInterval(poll,500);

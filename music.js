(()=>{
const root=$('#Music');
let lib,path=sessionStorage.mpath||null,query='',now={},full=null,shown;
const btn=(text,onclick,className='')=>el('button',{textContent:text,onclick,className});
const icon=(name,label,onclick,className='bare')=>el('button',{className,ariaLabel:label,onclick},pic(name));
const get=url=>fetch(url).then(r=>r.json());
const post=body=>fetch('/music',{method:'POST',body:JSON.stringify(body)}).then(r=>r.json());
const act=body=>post(body).then(update);
const art=(t,size='')=>t&&t.c?el('img',{src:'/music/cover?k='+t.id,className:'art '+size,loading:'lazy',alt:''}):el('i',{className:'art noart '+size});
const under=(f,p)=>f===p||f.startsWith(p.replace(/\\$/,'')+'\\');
const base=p=>p.split('\\').filter(Boolean).pop();
const clock=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
const lines=(title,note)=>el('span',{},el('b',{textContent:title}),el('small',{textContent:note}));
const row=(picture,title,note,tap)=>el('button',{className:'item',onclick:tap},picture,lines(title,note));
const find=el('input',{placeholder:'Search songs',oninput:()=>{query=find.value.toLowerCase();draw()}});
const head=el('div',{className:'row'}),list=el('div',{className:'scroll'}),mini=el('div',{className:'mini-player',hidden:true});
root.append(head,find,list,mini);

function open(next){
  if(!history.state)history.replaceState({m:path},'');
  path=next;sessionStorage.mpath=next||'';history.pushState({m:next},'');list.scrollTop=0;draw();
}
function draw(){
  if(!lib)return;
  const roots=lib.folders,many=roots.length>1;
  if(path&&!roots.some(r=>under(path,r)))path=null;
  find.hidden=!roots.length;head.hidden=true;
  if(!roots.length)return list.replaceChildren(btn('Add Folder',addFolder,'primary center'));
  const current=path||(many?null:roots[0]);
  const scope=current?lib.tracks.filter(t=>under(t.f,current)):lib.tracks;
  let folders=[],songs=[];
  if(query)songs=lib.tracks.filter(t=>(t.t+' '+t.a).toLowerCase().includes(query));
  else if(!current)folders=roots.map(r=>[base(r),r,lib.tracks.filter(t=>under(t.f,r)).length]);
  else{
    const prefix=current.replace(/\\$/,'')+'\\',found=new Map();
    for(const t of scope){
      if(t.f===current){songs.push(t);continue}
      const name=t.f.slice(prefix.length).split('\\')[0];
      found.set(name,(found.get(name)||0)+1);
    }
    folders=[...found].map(([name,count])=>[name,prefix+name,count]);
  }
  folders.sort((a,b)=>a[0].localeCompare(b[0]));
  if(!query&&path&&(many||path!==roots[0])){
    const up=()=>open(many&&roots.includes(path)?null:path.slice(0,path.lastIndexOf('\\')));
    head.hidden=false;head.replaceChildren(el('button',{className:'chev',ariaLabel:'Back',onclick:up}),el('span',{textContent:base(path)}));
  }
  const items=[];
  if(scope.length&&!query)items.push(row(pic('play','art'),'Play all',scope.length+' songs',()=>act({op:'play',ids:scope.map(t=>t.id),index:0})));
  items.push(...folders.map(([name,target,count])=>row(pic('folder-music','art'),name,count+' songs',()=>open(target))));
  items.push(...songs.map((t,index)=>row(art(t),t.t,t.a||'Unknown artist',()=>act({op:'play',ids:songs.map(s=>s.id),index}))));
  list.replaceChildren(...items);
}
function overlay(node){history.pushState({m:path,o:1},'');document.body.append(node)}
window.musicMenu=()=>{
  const sheet=el('div',{className:'sheet folders'});
  const veil=el('div',{className:'veil',onclick:e=>{if(e.target===veil)history.back()}},sheet);
  const fill=()=>sheet.replaceChildren(btn('Add Folder',()=>{veil.remove();addFolder(true)},'primary'),
    ...(lib?.folders||[]).map(r=>el('div',{className:'item'},pic('folder-music','art'),lines(base(r),r),
      el('button',{className:'close',ariaLabel:'Remove '+base(r),textContent:'✕',onclick:async()=>{if(!confirm('Remove '+base(r)+' from the library?'))return;await post({op:'remove',path:r});path=null;await load();fill()}}))),
    btn('Rescan',()=>{history.back();say('Scanning…');load(true)}));
  fill();overlay(veil);
};
function addFolder(replace){
  const top=el('div',{className:'row'}),rows=el('div',{className:'scroll'});
  const browse=async p=>{
    const d=await get('/fs?'+new URLSearchParams({p}));
    const choose=btn('Choose',async()=>{history.back();say('Scanning…');await post({op:'add',path:d.path});load()},'primary');
    top.replaceChildren(el('button',{className:'chev',ariaLabel:'Back',onclick:()=>d.path?browse(d.up||''):history.back()}),el('span',{textContent:d.path||'This PC'}),d.path?choose:'');
    rows.replaceChildren(...d.items.filter(i=>i.d).map(i=>el('button',{className:'item',onclick:()=>browse(i.p)},pic(/^[a-z]:\\$/i.test(i.p)?'disk':'folder','art'),el('span',{textContent:i.n}))));
  };
  const node=el('div',{className:'editor'},top,rows);
  replace===true?document.body.append(node):overlay(node);browse('');
}
function player(){
  full=el('div',{className:'editor now'});
  const seek=el('input',{type:'range',min:0,ariaLabel:'Seek',onchange:e=>act({op:'seek',to:+e.target.value})});
  const cover=el('div',{className:'cover'}),info=el('div',{className:'row'}),time=el('div',{className:'times'}),controls=el('div',{className:'ctrl'});
  full.append(el('button',{className:'chev down',ariaLabel:'Close',onclick:()=>history.back()}),cover,info,seek,time,controls);
  Object.assign(full,{seek,cover,info,time,controls});
  overlay(full);shown=null;update(now);
}
function update(s){
  now=s;mini.hidden=!s.id;
  if(!s.id)return;
  const play=()=>icon(s.playing?'pause':'play',s.playing?'Pause':'Play',()=>act({op:'toggle'}),'bare big');
  const prev=()=>icon('previous','Previous',()=>act({op:'prev'})),next=()=>icon('next','Next',()=>act({op:'next'}));
  const text=lines(s.t,s.a||'Unknown artist');text.onclick=player;
  const thumb=art(s);thumb.onclick=player;
  const key=s.id+s.playing;
  if(mini.dataset.key!==key){mini.dataset.key=key;mini.replaceChildren(thumb,text,prev(),play(),next())}
  if(!full||!full.isConnected)return;
  const state=[s.id,s.playing,s.shuffle,s.repeat].join();
  if(shown!==state){
    shown=state;
    full.style.backgroundImage=s.c?`linear-gradient(#0007,#000d),url(/music/cover?k=${s.id})`:'linear-gradient(#2b2140,#000)';
    full.cover.replaceChildren(art(s,'huge'));
    full.info.replaceChildren(lines(s.t,s.a||'Unknown artist'),icon(['repeat-off','repeat','repeat-one'][s.repeat],'Repeat',()=>act({op:'repeat'})));
    full.controls.replaceChildren(icon(s.shuffle?'shuffle':'shuffle-off','Shuffle',()=>act({op:'shuffle'})),prev(),play(),next(),el('i'));
  }
  full.seek.max=s.len;full.seek.value=s.pos;
  full.time.replaceChildren(el('span',{textContent:clock(s.pos)}),el('span',{textContent:clock(s.len)}));
}
async function load(scan){
  if(!lib&&localStorage.music){lib=JSON.parse(localStorage.music);draw()}
  lib=await get('/music/library'+(scan?'?scan=1':''));
  try{localStorage.music=JSON.stringify(lib)}catch{}
  draw();
  if(!scan&&lib.folders.length&&!load.done){load.done=true;load(true)}
  get('/music/state').then(update);
}
setInterval(()=>{if(!document.hidden&&(!root.hidden||full?.isConnected))get('/music/state').then(update).catch(()=>{})},1000);
[...$('nav').children].find(b=>b.textContent==='Music Player').addEventListener('click',()=>load());
addEventListener('popstate',e=>{if(e.state&&'m' in e.state&&!e.state.o&&e.state.m!==path){path=e.state.m;sessionStorage.mpath=path||'';go('Music');draw()}});
if(sessionStorage.page==='Music'){go('Music');load()}else{path=null;sessionStorage.mpath=''}
})();

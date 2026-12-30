(()=>{
const root=$('#Music');
let lib,path=sessionStorage.mpath||null,query='',now={},full=null,shown;
const btn=(text,onclick,className='')=>el('button',{textContent:text,onclick,className});
const icon=(name,label,onclick,className='bare')=>el('button',{className,ariaLabel:label,onclick},pic(name));
const get=url=>fetch(url).then(r=>r.json());
const post=body=>fetch('/music',{method:'POST',body:JSON.stringify(body)}).then(r=>r.json());
const act=body=>post(body).then(update);
const art=(t,size='')=>t&&t.c?el('img',{src:'/music/cover?v=2&k='+t.id,className:'art '+size,loading:'lazy',alt:''}):el('img',{src:size==='huge'?'/icons/no-cover-full.svg':'/icons/no-cover.svg',className:'art '+size,alt:''});
const under=(f,p)=>f===p||f.startsWith(p.replace(/\\$/,'')+'\\');
const base=p=>p.split('\\').filter(Boolean).pop();
const clock=s=>Math.floor(s/60)+':'+String(Math.floor(s%60)).padStart(2,'0');
const lines=(title,note)=>el('span',{},el('b',{textContent:title}),el('small',{textContent:note}));
const row=(picture,title,note,tap)=>el('button',{className:'item',onclick:tap},picture,lines(title,note));
const find=el('input',{placeholder:'Search songs',hidden:true,oninput:()=>{query=find.value.toLowerCase();draw()}});
let searching=false;
const searchButton=el('button',{className:'bare',ariaLabel:'Search',hidden:true,onclick:()=>{searching=!searching;if(!searching)find.value=query='';draw();if(searching)find.focus()}},pic('search'));
searchButton.dataset.page='Music';$('#headTools').append(searchButton);
const head=el('div',{className:'row'}),list=el('div',{className:'scroll'}),mini=el('div',{className:'mini-player',hidden:true});
root.append(head,find,list,mini);

const CATS=[['fav','Favorites','favorites'],['playlists','Playlists','playlist'],['albums','Albums','album'],['artists','Artists','artist'],['folders','Folders','folder']];
const SORTS={az:['Title A-Z',(a,b)=>a.t.localeCompare(b.t)],za:['Title Z-A',(a,b)=>b.t.localeCompare(a.t)],new:['Newest added',(a,b)=>b.added-a.added],old:['Oldest added',(a,b)=>a.added-b.added],artist:['Artist',(a,b)=>a.a.localeCompare(b.a)],album:['Album',(a,b)=>(a.al||'').localeCompare(b.al||'')]};
function open(next){
  if(!history.state)history.replaceState({m:path},'');
  path=next;sessionStorage.mpath=next||'';history.pushState({m:next},'');list.scrollTop=0;find.value=query='';searching=false;draw();
}
function sheet(...nodes){
  const born=Date.now(),panel=el('div',{className:'sheet folders'},...nodes);
  const veil=el('div',{className:'veil',onclick:e=>{if(e.target===veil)history.back()}},panel);
  veil.addEventListener('click',e=>{if(Date.now()-born<350)e.stopPropagation()},true);
  overlay(veil);
}
async function mutate(body){await post(body);await load()}
function collage(name,className='art'){
  if(lib.images?.[name])return el('img',{src:'/music/image?'+new URLSearchParams({n:name,t:lib.images[name]}),className,alt:''});
  const songs=inList(name).slice(0,4);
  if(!songs.length)return pic('playlist',className);
  return el('div',{className:'collage n'+songs.length+' '+className},...songs.map(t=>el('img',{src:t.c?'/music/cover?v=2&k='+t.id:'/icons/no-cover-full.svg',alt:''})));
}
function playlistSheet(t,from){
  const put=body=>{history.back();mutate({op:'add_to',p:t.p,...body}).then(()=>say('Added'))};
  sheet(btn('New Playlist',()=>put({create:t.t}),'primary'),
    ...Object.keys(lib.playlists).filter(n=>n!==from).sort().map(n=>el('button',{className:'item choice',onclick:()=>put({name:n})},collage(n),el('span',{textContent:n}))),
    ...(from===undefined?[]:[btn('Remove from this playlist',()=>{history.back();mutate({op:'remove_from',p:t.p,name:from})})]));
}
function playlistMenu(name){
  const close=()=>new Promise(done=>{addEventListener('popstate',done,{once:true});history.back()});
  const show=view=>{path=view;sessionStorage.mpath=view;history.replaceState({m:view},'');draw()};
  const file=el('input',{type:'file',accept:'image/*',hidden:true,onchange:async()=>{
    await close();say('Uploading…');
    const r=await fetch('/music/image?'+new URLSearchParams({n:name}),{method:'POST',body:file.files[0]});
    say(r.ok?'Image updated':'Cannot use this image');load();
  }});
  sheet(btn('Rename',async()=>{
      await close();const to=prompt('New name',name)?.trim(),inside=path==='pl:'+name;
      if(!to||to===name)return;
      const r=await post({op:'rename',name,to});await load();if(inside)show('pl:'+(r.renamed||name));
    }),
    btn('Change image',()=>file.click()),file,
    ...(lib.images?.[name]?[btn('Use song covers',async()=>{await close();mutate({op:'clear_image',name})})]:[]),
    btn('Delete playlist',async()=>{
      await close();if(!confirm('Delete playlist '+name+'?'))return;
      if(path==='pl:'+name)show('playlists');
      await mutate({op:'delete_list',name});
    }));
}
function draggable(node,tap,hold,drop){
  let timer,y0,s0,lifted,moved,from,to,rows,step;
  node.classList.add('drag');
  node.addEventListener('touchmove',e=>{if(lifted)e.preventDefault()},{passive:false});
  const reset=()=>{clearTimeout(timer);lifted=false;(rows||[]).forEach(r=>r.style.transform='');node.classList.remove('lift')};
  node.onpointerdown=e=>{
    y0=e.clientY;s0=list.scrollTop;lifted=moved=false;
    timer=setTimeout(()=>{
      lifted=true;navigator.vibrate?.(30);node.classList.add('lift');node.setPointerCapture(e.pointerId);
      rows=[...list.querySelectorAll('.drag')];from=to=rows.indexOf(node);step=node.offsetHeight+parseFloat(getComputedStyle(node).marginBottom);
    },380);
  };
  node.onpointermove=e=>{
    if(!lifted){if(Math.abs(e.clientY-y0)>10){clearTimeout(timer);moved=true}return}
    const box=list.getBoundingClientRect();
    if(e.clientY<box.top+70)list.scrollTop-=10;else if(e.clientY>box.bottom-70)list.scrollTop+=10;
    const dy=e.clientY-y0+list.scrollTop-s0;
    node.style.transform=`translateY(${dy}px) scale(1.03)`;
    to=Math.max(0,Math.min(rows.length-1,from+Math.round(dy/step)));
    rows.forEach((r,i)=>{if(r!==node)r.style.transform=i>from&&i<=to?`translateY(${-step}px)`:i<from&&i>=to?`translateY(${step}px)`:''});
  };
  node.onpointerup=e=>{
    const was=lifted,still=Math.abs(e.clientY-y0)<10;reset();
    if(was){if(to!==from)drop(from,to);else if(still)hold()}else if(!moved)tap();
  };
  node.onpointercancel=()=>{reset();moved=true};
}
function songRow(t,songs,index,from,sortable){
  const on=lib.favorites.includes(t.p);
  const star=icon(on?'star-on':'star','Favorite',e=>{e.stopPropagation();mutate({op:'fav',p:t.p})},'bare star');
  star.onpointerdown=star.onpointerup=e=>e.stopPropagation();
  const node=el('div',{className:'item'},art(t),lines(t.t,t.a||'Unknown artist'),star);
  const tap=()=>act({op:'play',ids:songs.map(s=>s.id),index}),hold=()=>playlistSheet(t,from);
  if(sortable)draggable(node,tap,hold,(a,b)=>{
    const paths=songs.map(s=>s.p);paths.splice(b,0,...paths.splice(a,1));
    lib.playlists[from]=paths;draw();post({op:'reorder',name:from,paths});
  });
  else holdable(node,tap,hold);
  return node;
}
const group=(key,prefix,fallback,picture)=>{
  const map=new Map();
  lib.tracks.forEach(t=>{const name=t[key]||fallback;map.set(name,[...(map.get(name)||[]),t])});
  return [...map].sort((a,b)=>a[0].localeCompare(b[0])).map(([name,items])=>row(picture(items),name,items.length+' songs',()=>open(prefix+name)));
};
const inList=name=>{const known=new Map(lib.tracks.map(t=>[t.p,t]));return (name===null?lib.favorites:lib.playlists[name]||[]).map(p=>known.get(p)).filter(Boolean)};
function draw(){
  if(!lib||!lib.favorites)return;
  const roots=lib.folders,single=roots.length===1;
  let view=path||'';if(view==='folders'&&single)view='dir:'+roots[0];
  find.hidden=!searching||!roots.length;head.hidden=!view;
  if(!roots.length){head.hidden=true;return list.replaceChildren(btn('Add Folder',addFolder,'primary center'))}
  const [kind,...rest]=view.split(':'),name=rest.join(':');
  let title='',back='',entries=[],songs=null,from,extra=[];
  if(!view){
    entries=CATS.map(([v,label,image])=>el('button',{className:'item',onclick:()=>open(v)},pic(image,'art'),el('span',{textContent:label})));
    songs=lib.tracks;
  }else if(kind==='fav'){title='Favorites';songs=inList(null)}
  else if(kind==='playlists'){
    title='Playlists';extra=Object.keys(lib.playlists).length?[]:[el('p',{textContent:'Press and hold a song to create a playlist.'})];
    entries=Object.keys(lib.playlists).sort().map(n=>{const node=row(collage(n),n,lib.playlists[n].length+' songs');holdable(node,()=>open('pl:'+n),()=>playlistMenu(n));return node});
  }else if(kind==='pl'){back='playlists';from=name;songs=inList(name)}else if(kind==='albums'){title='Albums';entries=group('al','al:','Unknown album',items=>art(items.find(t=>t.c)||items[0]))}
  else if(kind==='artists'){title='Artists';entries=group('a','ar:','Unknown artist',()=>pic('artist','art'))}
  else if(kind==='al'){title=name;back='albums';songs=lib.tracks.filter(t=>(t.al||'Unknown album')===name)}
  else if(kind==='ar'){title=name;back='artists';songs=lib.tracks.filter(t=>(t.a||'Unknown artist')===name)}
  else if(kind==='folders'){title='Folders';entries=roots.map(r=>row(pic('folder-music','art'),base(r),lib.tracks.filter(t=>under(t.f,r)).length+' songs',()=>open('dir:'+r)))}
  else{
    title=single&&name===roots[0]?'Folders':base(name);back=roots.includes(name)?(single?'':'folders'):'dir:'+name.slice(0,name.lastIndexOf('\\'));
    const prefix=name.replace(/\\$/,'')+'\\',found=new Map();songs=[];
    for(const t of lib.tracks.filter(t=>under(t.f,name))){
      if(t.f===name){songs.push(t);continue}
      const sub=t.f.slice(prefix.length).split('\\')[0];found.set(sub,(found.get(sub)||0)+1);
    }
    entries=[...found].sort().map(([sub,count])=>row(pic('folder-music','art'),sub,count+' songs',()=>open('dir:'+prefix+sub)));
  }
  head.replaceChildren(el('button',{className:'chev',ariaLabel:'Back',onclick:()=>open(back)}),el('span',{textContent:title}));
  let items=[];
  if(songs){
    const ordered=kind==='playlists'||kind==='pl';
    songs=songs.filter(t=>(t.t+' '+t.a).toLowerCase().includes(query));
    if(!ordered)songs.sort((SORTS[localStorage.sort]||SORTS.az)[1]);
    const playAll=()=>songs.length&&act({op:'play',ids:songs.map(t=>t.id),index:0});
    const sorter=()=>sheet(...Object.entries(SORTS).map(([key,[label]])=>btn(label,()=>{history.back();localStorage.sort=key;send({t:'settings',s:{sort:key}});draw()},(localStorage.sort||'az')===key?'on':'')));
    const play=icon('play-all','Play all',playAll);
    const top=kind==='pl'?el('div',{className:'hero'},collage(name,'huge'),el('h1',{textContent:name}),el('p',{textContent:songs.length+' songs'}),
      el('div',{className:'hero-bar'},play,icon('more','Playlist options',()=>playlistMenu(name)))):el('div',{className:'tools'},play,...(ordered?[]:[icon('sort','Sort',sorter)]));
    items=[top,...songs.map((t,i)=>songRow(t,songs,i,from,ordered&&!query))];
  }
  list.replaceChildren(...(query&&!view?[]:entries),...items,...extra);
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
    top.replaceChildren(el('button',{className:'chev',ariaLabel:'Back',onclick:()=>d.path?browse(d.up||''):history.back()}),el('span',{textContent:d.path||'Root'}),d.path?choose:'');
    let group;
    rows.replaceChildren(...d.items.filter(i=>i.d).flatMap(i=>[...(i.g&&i.g!==group?[el('h2',{textContent:group=i.g})]:[]),el('button',{className:'item',onclick:()=>browse(i.p)},pic(/^[a-z]:\\$/i.test(i.p)?'disk':'folder','art'),el('span',{textContent:i.n}))]));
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
  const state=[s.id,s.playing,s.shuffle,s.repeat,s.fav].join();
  if(shown!==state){
    shown=state;
    full.style.backgroundImage=`linear-gradient(#0007,#000d),url(${s.c?'/music/cover?v=2&k='+s.id:'/icons/no-cover-full.svg'})`;
    full.cover.replaceChildren(art(s,'huge'));
    full.info.replaceChildren(lines(s.t,s.a||'Unknown artist'),icon(s.fav?'star-on':'star','Favorite',()=>mutate({op:'fav',p:s.p}).then(()=>get('/music/state').then(update))));
    full.controls.replaceChildren(icon(s.shuffle?'shuffle':'shuffle-off','Shuffle',()=>act({op:'shuffle'})),prev(),play(),next(),icon(['repeat-off','repeat','repeat-one'][s.repeat],'Repeat',()=>act({op:'repeat'})));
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

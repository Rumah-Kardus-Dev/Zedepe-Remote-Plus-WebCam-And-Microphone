(()=>{
const TYPES=new Set('txt md log rtf doc docx odt srt pdf xls xlsx ods csv ppt pptx odp c h cpp hpp cs java kt js jsx ts tsx py php go rs rb swift dart lua html htm css scss xml json yml yaml sh bat cmd ps1 zip rar 7z tar gz iso ini cfg env msi apk dll sql db sqlite ttf otf woff'.split(' '));
const SOUND=/^(mp3|flac|wav|m4a|aac|ogg|opus|wma|aif|aiff|ape|wv|mka)$/,PICTURE=/^(jpe?g|png|gif|webp|bmp|tiff?|ico|avif|heic|heif|svg|mp4|mkv|webm|avi|mov|wmv|flv|m4v|3gp|mpg|mpeg)$/;
const SHELL=/^(exe|lnk|url)$/,blank=()=>pic('file','ico');
function fileIcon(i){
  const dot=i.n.lastIndexOf('.'),ext=dot<0?'':i.n.slice(dot+1).toLowerCase();
  if(SOUND.test(ext)||PICTURE.test(ext)||SHELL.test(ext)){
    const image=el('img',{className:'ico thumb',loading:'lazy',alt:'',src:'/thumb?'+new URLSearchParams({p:i.p,m:i.m})});
    image.onerror=()=>{image.onerror=null;SOUND.test(ext)?image.src='/icons/no-cover.svg':image.replaceWith(blank())};
    return image;
  }
  return TYPES.has(ext)?pic('file-'+ext,'ico'):blank();
}
const root=$('#Storage');
let dir='',items=[],shown=[],picked=new Set(),clip=null;
const TEXT=/\.(txt|py|html?|css|js|ts|jsx|tsx|json|md|csv|xml|ya?ml|ini|cfg|log|bat|cmd|ps1|sh|php|java|c|cpp|h|sql|iss|ahk|env)$/i;
const MEDIA=/\.(jpe?g|png|gif|webp|mp4|webm|mp3|wav|ogg)$/i;
const btn=(text,onclick,className='')=>el('button',{textContent:text,onclick,className});
const url=(path,q)=>path+'?'+new URLSearchParams(q);
const where=el('div',{className:'crumbs'});
const find=el('input',{placeholder:'Search this folder',hidden:true,oninput:()=>draw()});
const headButton=(name,label,onclick)=>{const b=el('button',{className:'bare',ariaLabel:label,hidden:true,onclick},pic(name));b.dataset.page='Storage';$('#headTools').append(b)};
headButton('search','Search',()=>{find.hidden=!find.hidden;if(find.hidden){find.value='';draw()}else find.focus()});
const SORT={new:['Newest',(a,b)=>b.m-a.m],old:['Oldest',(a,b)=>a.m-b.m],name:['Name',(a,b)=>a.n.localeCompare(b.n,undefined,{numeric:true})],size:['Largest',(a,b)=>b.s-a.s]};
const BUCKETS=['Today','Yesterday','Earlier this week','Last week','Earlier this month','Last month','Earlier this year','A long time ago'];
let grouped=false;
function bucket(seconds){
  const day=d=>new Date(d.getFullYear(),d.getMonth(),d.getDate()),now=new Date(),today=day(now),date=day(new Date(seconds*1000));
  const back=n=>new Date(today.getFullYear(),today.getMonth(),today.getDate()-n);
  const months=(today.getFullYear()-date.getFullYear())*12+today.getMonth()-date.getMonth();
  if(date>=today)return 0;if(date>=back(1))return 1;if(date>=back(today.getDay()))return 2;if(date>=back(today.getDay()+7))return 3;
  if(months===0)return 4;if(months===1)return 5;return date.getFullYear()===today.getFullYear()?6:7;
}
const sorts=()=>JSON.parse(localStorage.sorts||'{}'),sortKey=()=>sorts()[dir]||'new';
function sorter(){
  const choose=([key,[text]])=>btn(text,()=>{history.back();const map={...sorts(),[dir]:key};localStorage.sorts=JSON.stringify(map);send({t:'settings',s:{sorts:map}});draw()},key===sortKey()?'on':'');
  const veil=el('div',{className:'veil',onclick:e=>{if(e.target===veil)history.back()}},el('div',{className:'sheet folders'},...Object.entries(SORT).map(choose)));
  overlay(veil);
}
const count=el('span'),sel=el('div',{className:'row'},count,btn('⋮',()=>menu()),btn('✕',()=>{picked.clear();draw()}));
const list=el('div',{id:'list'});
let seq=0;
const paste=btn('',()=>{op({...clip,dest:dir});clip=null},'paste primary');
const file=el('input',{type:'file',multiple:true,hidden:true,onchange:upload});
const fab=el('div',{className:'fab'}),toggle=()=>fab.classList.toggle('open');
const sub=(text,run)=>btn(text,()=>{toggle();run()},'sub');
fab.append(sub('Upload',()=>file.click()),sub('New folder',()=>create('mkdir','Folder name')),sub('New file',()=>create('mkfile','File name, e.g. notes.txt')),
  el('button',{id:'plus',ariaLabel:'Add',onclick:toggle},el('span',{textContent:'+'})));
root.append(where,find,sel,list,file,fab,paste);

async function upload(){
  const target=dir;
  for(const f of file.files)await new Promise(done=>{
    const x=new XMLHttpRequest();
    x.open('POST',url('/up',{p:target,n:f.name}));
    x.upload.onprogress=e=>$('#msg').textContent=`${f.name} ${Math.round(e.loaded/e.total*100)}%`;
    x.onloadend=()=>{say(x.status===200?f.name+' uploaded':x.responseText||'Upload failed');done()};
    x.send(f);
  });
  file.value='';load(dir);
}
function create(kind,question){const name=prompt(question);if(name)op({op:kind,dest:dir,name})}
function render(d,push){
  const moved=d.path!==dir;dir=d.path;items=d.items;grouped=!!d.grouped;sessionStorage.sdir=dir;
  if(push&&history.state?.p!==dir)history[history.state?'pushState':'replaceState']({p:dir},'');
  picked.clear();find.value='';find.hidden=true;fab.classList.remove('open');draw();
  if(moved)list.scrollTop=0;
}
async function load(p,push=true){
  const n=++seq;
  if(!p&&localStorage.home)render(JSON.parse(localStorage.home),push);
  const r=await fetch(url('/fs',{p}));
  if(n!==seq)return;
  if(!r.ok)return say(await r.text());
  const d=await r.json();
  if(!p)localStorage.home=JSON.stringify(d);
  render(d,push);
}
async function op(body){
  say('Working…');
  const r=await fetch('/fs',{method:'POST',body:JSON.stringify(body)});
  say(r.ok?'Done':await r.text());load(dir);
}
function overlay(node){history.pushState({p:dir,o:1},'');document.body.append(node)}
function menu(){
  const paths=[...picked],born=Date.now(),sheet=el('div',{className:'sheet'});
  const veil=el('div',{className:'veil',onclick:e=>{if(e.target===veil)history.back()}},sheet);
  veil.addEventListener('click',e=>{if(Date.now()-born<350)e.stopPropagation()},true);
  const act=(text,run)=>sheet.append(btn(text,()=>{history.back();run()}));
  const hold=kind=>{clip={op:kind,paths};picked.clear();draw()};
  act('Select more',()=>{});
  act('Select all',()=>{shown.forEach(i=>picked.add(i.p));draw()});
  act('Copy',()=>hold('copy'));
  act('Cut',()=>hold('move'));
  if(paths.length===1)act('Rename',()=>{const name=prompt('New name',paths[0].split('\\').pop());if(name)op({op:'rename',paths,name})});
  act('Delete',()=>confirm(`Delete ${paths.length} item(s)? On USB drives this is permanent.`)&&op({op:'delete',paths}));
  act('Compress',()=>op({op:'zip',paths,dest:dir}));
  if(paths.every(p=>/\.zip$/i.test(p)))act('Extract',()=>op({op:'unzip',paths,dest:dir}));
  act('Download',()=>{const q=new URLSearchParams();paths.forEach(p=>q.append('p',p));el('a',{href:'/dl?'+q,download:''}).click()});
  overlay(veil);
}
async function edit(i){
  const r=await fetch(url('/text',{p:i.p}));
  if(!r.ok)return say(await r.text());
  const area=el('textarea',{value:await r.text(),spellcheck:false,autocapitalize:'off'});
  const saveFile=async()=>{const s=await fetch(url('/text',{p:i.p}),{method:'POST',body:area.value});say(s.ok?'Saved':await s.text())};
  overlay(el('div',{className:'editor'},el('div',{className:'row'},el('span',{textContent:i.n}),btn('Save',saveFile,'primary'),btn('✕',()=>history.back())),area));
}
function open(i){
  if(i.d)load(i.p);
  else if(TEXT.test(i.n))edit(i);
  else if(MEDIA.test(i.n))window.open(url('/dl',{view:1,p:i.p}));
  else say('Press and hold for options');
}
function draw(){
  const parts=dir.split('\\').filter(Boolean);
  where.replaceChildren(btn('Root',()=>load('')),...parts.map((name,n)=>btn(name,()=>load(n?parts.slice(0,n+1).join('\\'):name+'\\'))));
  where.scrollLeft=where.scrollWidth;
  fab.hidden=!dir;sel.hidden=!picked.size;count.textContent=picked.size+' selected';
  paste.hidden=!(clip&&dir);paste.textContent=clip?`Paste (${clip.paths.length})`:'';
  const k=sortKey(),q=find.value.toLowerCase(),when=i=>grouped?bucket(i.m):0;let group;
  shown=items.filter(i=>i.n.toLowerCase().includes(q)).sort((a,b)=>!dir?0:when(a)-when(b)||b.d-a.d||SORT[k][1](a,b));
  const counts={};if(grouped)shown.forEach(i=>counts[when(i)]=(counts[when(i)]||0)+1);
  const tools=dir?[el('div',{className:'tools sortbar'},el('button',{className:'bare',ariaLabel:'Sort',onclick:sorter},pic('sort')))]:[];
  list.replaceChildren(...tools,...shown.flatMap(i=>{
    const label=grouped?`${BUCKETS[when(i)]} (${counts[when(i)]})`:i.g;
    const head=label&&label!==group?[el('h2',{textContent:group=label})]:[];
    const row=el('button',{className:picked.has(i.p)?'item on':'item'},i.d?pic(/^[a-z]:\\$/i.test(i.p)?'disk':'folder','ico'):fileIcon(i),el('span',{textContent:i.n}),el('small',{textContent:i.d?'':(i.s/1048576).toFixed(1)+' MB'}));
    holdable(row,()=>{if(!picked.size)return open(i);picked.has(i.p)?picked.delete(i.p):picked.add(i.p);draw()},
      ()=>{if(!dir)return;picked.add(i.p);draw();menu()});
    return [...head,row];
  }));
}
[...$('nav').children].find(b=>b.textContent==='Storage').addEventListener('click',()=>load(localStorage.keepDir==='1'?dir:''));
$('#keepDir').checked=localStorage.keepDir==='1';
$('#keepDir').onchange=e=>send({t:'settings',s:{keepDir:localStorage.keepDir=e.target.checked?'1':''}});
const page=sessionStorage.page;
if(page&&page!=='Music'&&document.getElementById(page)){go(page);if(page==='Storage')load(sessionStorage.sdir||'')}
window.onpopstate=e=>{
  const top=document.querySelector('.editor,.veil');
  if(top)return top.remove();
  if(e.state&&'p' in e.state&&e.state.p!==dir){go('Storage');load(e.state.p,false)}
};
})();

(function(){
/* The Archive page: fields, two image slots that draw the rail head and the front header, one Save. */
var $=function(s,r){return(r||document).querySelector(s)};
var form=$('.ac-wrap');if(!form)return;
function post(url,data){return fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Hydra-Review':'1'},body:JSON.stringify(data)})
 .then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||'Not saved');return j})})}
function dataUrl(file){return new Promise(function(ok,no){var r=new FileReader();r.onload=function(){ok(r.result)};r.onerror=no;r.readAsDataURL(file)})}
var F=function(n){return $('[name='+n+']',form)};
var names=['name','title','sub','about','description'],start={};
names.forEach(function(n){start[n]=F(n).value});
var TS=['font','size','weight','tracking','case','align'],ts0={};
TS.forEach(function(k){var el=F('ts_'+k);ts0[k]=el.value});
function tsStyle(){var o={};TS.forEach(function(k){o[k]=F('ts_'+k).value});return o}
function tsVars(){var o=tsStyle(),b=$('.brand',logo),d=F('ts_font').selectedOptions[0].dataset.css;
 b.style.setProperty('--ts-font',d);b.style.setProperty('--ts-size',o.size+'rem');b.style.setProperty('--ts-weight',o.weight);b.style.setProperty('--ts-track',o.tracking+'em');
 b.style.setProperty('--ts-tt',o.case==='upper'?'uppercase':'none');b.style.setProperty('--ts-fv',o.case==='smallcaps'?'small-caps':'normal');
 b.style.setProperty('--ts-ai',{left:'flex-start',right:'flex-end'}[o.align]||'center');b.style.setProperty('--ts-ta',o.align)}
/* ---- number steppers (size, letter spacing): the stacked buttons and the wheel step the value; typing is clamped on change ---- */
function num(box,dir){var inp=$('input',box),lo=+box.dataset.min,hi=+box.dataset.max,st=+box.dataset.step,dec=+box.dataset.dec,v=parseFloat(inp.value);
 if(isNaN(v))v=+ts0[inp.name.slice(3)]||lo;
 if(dir)v=Math.round((v+dir*st)/st)*st;
 inp.value=Math.max(lo,Math.min(hi,v)).toFixed(dec)}
[].forEach.call(form.querySelectorAll('.ac-num'),function(box){
 box.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;num(box,+b.dataset.d);changed()});
 box.addEventListener('wheel',function(e){e.preventDefault();num(box,e.deltaY<0?1:-1);changed()},{passive:false});
 $('input',box).addEventListener('change',function(){num(box,0);changed()})});
/* ---- alignment: three toggle buttons write the hidden ts_align ---- */
var als=$('.ac-als',form);
als.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;F('ts_align').value=b.dataset.v;alp();changed()});
function alp(){[].forEach.call(als.children,function(b){b.setAttribute('aria-pressed',String(b.dataset.v===F('ts_align').value))})}
var save=$('#ac-save'),disc=$('#ac-discard'),say=$('.say');      /* the bar sits above the form, not in it */

/* ---- rail image: a square dragged and sized over the picture; the browser cuts it to 256 px ---- */
var logo=$('#ac-logo'),lfile=$('input[type=file]',logo),ldrop=$('.drop',logo),lcur=$('img.cur',ldrop),lcv=$('canvas.cv',ldrop),
 stage=$('.stage',logo),simg=$('img',stage),box=$('.crop',stage),grip=$('.grip',box),
 L={orig:null,cleared:false,sq:{x:0,y:0,s:0}};
function lplace(){var q=L.sq;box.style.cssText='left:'+q.x+'px;top:'+q.y+'px;width:'+q.s+'px;height:'+q.s+'px';lcut(lcv,96);changed()}
function lcut(cv,n){var k=simg.naturalWidth/simg.clientWidth,q=L.sq;cv.width=cv.height=n;var c=cv.getContext('2d');c.clearRect(0,0,n,n);
 c.drawImage(simg,q.x*k,q.y*k,q.s*k,q.s*k,0,0,n,n)}
function lfit(){var w=simg.clientWidth,h=simg.clientHeight,s=Math.min(w,h);L.sq={x:(w-s)/2,y:(h-s)/2,s:s};lplace()}
function lpick(f){if(!f||!/^image\//.test(f.type))return;L.orig=f;L.cleared=false;
 dataUrl(f).then(function(u){simg.onload=function(){logo.classList.add('has','new');lfit()};simg.src=u})}
var base=null;
box.addEventListener('pointerdown',function(e){if(e.target===grip)return;e.preventDefault();box.setPointerCapture(e.pointerId);base={x:L.sq.x,y:L.sq.y,cx:e.clientX,cy:e.clientY};
 function mv(ev){if(!base)return;L.sq.x=Math.max(0,Math.min(simg.clientWidth-L.sq.s,base.x+ev.clientX-base.cx));
  L.sq.y=Math.max(0,Math.min(simg.clientHeight-L.sq.s,base.y+ev.clientY-base.cy));lplace()}
 function up(){base=null;box.removeEventListener('pointermove',mv);box.removeEventListener('pointerup',up)}
 box.addEventListener('pointermove',mv);box.addEventListener('pointerup',up)});
grip.addEventListener('pointerdown',function(e){var s0=L.sq.s,cx=e.clientX,cy=e.clientY;
 function mv(ev){var d=Math.max(ev.clientX-cx,ev.clientY-cy),m=Math.min(simg.clientWidth-L.sq.x,simg.clientHeight-L.sq.y);
  L.sq.s=Math.max(24,Math.min(m,s0+d));lplace()}
 function up(){grip.removeEventListener('pointermove',mv);grip.removeEventListener('pointerup',up)}
 grip.setPointerCapture(e.pointerId);grip.addEventListener('pointermove',mv);grip.addEventListener('pointerup',up)});

/* ---- header card: shown at 4:1, cover; a click on a filled card picks the focal point ---- */
var card=$('#ac-card'),cfile=$('input[type=file]',card),cdrop=$('.drop',card),cimg=$('img',cdrop),dot=$('.dot',cdrop),
 foc0=JSON.parse(cdrop.dataset.focus||'[50,50]'),over0=card.dataset.over==='1',
 C={neu:null,url:cimg.getAttribute('src')||'',cleared:false,foc:foc0.slice(),over:over0};
function aim(){cimg.style.objectPosition=C.foc[0]+'% '+C.foc[1]+'%';dot.style.left=C.foc[0]+'%';dot.style.top=C.foc[1]+'%'}
function seg(){[].forEach.call($('.seg',card).children,function(b){b.setAttribute('aria-pressed',String((b.dataset.v==='1')===C.over))})}
function cpick(f){if(!f||!/^image\//.test(f.type))return;C.neu=f;C.cleared=false;C.foc=[50,50];
 dataUrl(f).then(function(u){C.url=u;cimg.src=u;card.classList.add('has','new');aim();changed()})}
cdrop.addEventListener('click',function(e){if(!card.classList.contains('has')){cfile.click();return}
 var r=cdrop.getBoundingClientRect();C.foc=[Math.round((e.clientX-r.left)/r.width*1000)/10,Math.round((e.clientY-r.top)/r.height*1000)/10];aim();changed()});
$('.seg',card).addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;C.over=b.dataset.v==='1';seg();changed()});

/* ---- rail image shape: a square or a circle mask over the same crop ---- */
var shape0=logo.dataset.shape||'square',shape=shape0,lseg=$('.seg',logo),lbrand=$('.brand',logo);
function lshape(){[].forEach.call(lseg.children,function(b){b.setAttribute('aria-pressed',String(b.dataset.v===shape))});lbrand.classList.toggle('round',shape==='circle')}
lseg.addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;shape=b.dataset.v;lshape();changed()});
lshape();

/* ---- rail header: a shade from the theme and an SVG behind the icon and name, in one small popover (Esc closes it) ---- */
var bmHead=$('.ac-rail',logo),bmArt=$('.bm-art',bmHead),bmBtn=$('.bm-open',logo),bmPop=$('.bm-pop',logo),bmFile=$('.bm-file',logo),
 shade0=bmHead.dataset.shade,shade=shade0,had0=!!bmArt.getAttribute('src'),B={neu:null,cleared:false};
function bmDraw(){bmHead.dataset.shade=shade;
 [].forEach.call($('.bm-sws',bmPop).children,function(b){b.setAttribute('aria-pressed',String(b.dataset.v===shade))});
 var u=B.cleared?'':(B.neu?B.url:bmArt.getAttribute('src')||'');
 if(B.neu)bmArt.src=B.url;else if(B.cleared)bmArt.removeAttribute('src');
 bmHead.classList.toggle('art',!!u)}
function bmClose(){bmPop.hidden=true;bmBtn.setAttribute('aria-expanded','false')}
bmBtn.addEventListener('click',function(e){e.stopPropagation();var o=bmPop.hidden;bmPop.hidden=!o;bmBtn.setAttribute('aria-expanded',String(o))});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!bmPop.hidden){e.stopPropagation();bmClose();bmBtn.focus()}},true);
document.addEventListener('click',function(e){if(!bmPop.hidden&&!bmPop.contains(e.target))bmClose()});
$('.bm-sws',bmPop).addEventListener('click',function(e){var b=e.target.closest('button');if(!b)return;shade=b.dataset.v;bmDraw();changed()});
$('.bm-up',bmPop).addEventListener('click',function(){bmFile.click()});
bmFile.addEventListener('change',function(){var f=bmFile.files[0];bmFile.value='';if(!f||!/svg/i.test(f.type+f.name))return;
 dataUrl(f).then(function(u){B.neu=f;B.cleared=false;B.url=u;bmDraw();changed()})});
$('.bm-reset',bmPop).addEventListener('click',function(){shade=bmPop.dataset.default;B.neu=null;B.cleared=true;bmDraw();changed()});
bmDraw();

/* ---- both slots: pick, drop, replace, remove ---- */
[[logo,lfile,ldrop,lpick,function(){L.cleared=true;L.orig=null;logo.classList.remove('has','new');lcur.removeAttribute('src');changed()}],
 [card,cfile,cdrop,cpick,function(){C.cleared=true;C.neu=null;C.url='';cimg.removeAttribute('src');card.classList.remove('has','new');changed()}]].forEach(function(a){
 var slot=a[0],file=a[1],drop=a[2],pick=a[3],clear=a[4];
 $('.add',slot).addEventListener('click',function(){file.click()});
 $('.rm',slot).addEventListener('click',clear);
 file.addEventListener('change',function(){pick(file.files[0]);file.value=''});
 if(drop!==cdrop)drop.addEventListener('click',function(){file.click()});
 drop.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();file.click()}});
 ['dragenter','dragover'].forEach(function(t){drop.addEventListener(t,function(e){e.preventDefault();drop.classList.add('dz')})});
 ['dragleave','drop'].forEach(function(t){drop.addEventListener(t,function(){drop.classList.remove('dz')})});
 drop.addEventListener('drop',function(e){e.preventDefault();pick(e.dataTransfer.files[0])})});
aim();seg();

/* ---- the slots are the preview: the rail head and the front header, redrawn as the fields change ---- */
var rail=$('.ac-rail',logo),pt=$('b',rail),ps=$('i',rail),hero=$('.hero',card),h1=$('h1',hero),pabout=$('.about',hero),pdesc=$('.desc',hero);
function logoSrc(){if(L.cleared)return '';if(L.orig&&logo.classList.contains('new'))return lcv.toDataURL('image/png');return lcur.getAttribute('src')||''}
function preview(){
 tsVars();
 var name=F('name').value.trim(),title=F('title').value.trim()||name;
 pt.textContent=title;ps.textContent=F('sub').value.trim();ps.style.display=ps.textContent?'':'none';
 var ab=F('about').value.trim();pabout.textContent=ab;pabout.style.display=ab?'':'none';
 var ds=F('description').value.trim();pdesc.textContent=ds;pdesc.style.display=ds?'':'none';
 h1.textContent='Welcome to '+title;
 var hasCard=!!C.url&&!C.cleared;cdrop.classList.toggle('over',hasCard&&C.over);
 if(hasCard&&C.over)cdrop.appendChild(h1);else hero.insertBefore(h1,pabout);
 if(hasCard){cimg.style.objectPosition=C.foc[0]+'% '+C.foc[1]+'%'}}

function grow(){var a=F('description');a.style.height='auto';a.style.height=a.scrollHeight+2+'px'}
function dirty(){
 if(names.some(function(n){return F(n).value!==start[n]}))return true;
 if(TS.some(function(k){return +F('ts_'+k).value!==+ts0[k]&&F('ts_'+k).value!==ts0[k]}))return true;
 if(L.orig||L.cleared||shape!==shape0||shade!==shade0||B.neu||(B.cleared&&had0))return true;
 if(C.neu||C.cleared)return true;
 if(!C.cleared&&card.classList.contains('has')&&(C.foc[0]!==foc0[0]||C.foc[1]!==foc0[1]||C.over!==over0))return true;
 return false}
function changed(){grow();preview();var d=dirty();save.disabled=disc.disabled=!d}
form.addEventListener('input',changed);form.addEventListener('change',changed);
disc.addEventListener('click',function(){location.reload()});
save.addEventListener('click',function(){
 var fields={};names.forEach(function(n){fields[n]=F(n).value});fields.rail_shape=shape;fields.rail_shade=shade;fields.title_style=tsStyle();
 var out={fields:fields,logo:null,card:null,art:null},jobs=[];
 if(B.neu)out.art=B.url;else if(B.cleared&&had0)out.art='clear';
 if(L.orig){var cv=document.createElement('canvas');lcut(cv,256);
  jobs.push(dataUrl(L.orig).then(function(o){out.logo={png:cv.toDataURL('image/png'),original:o}}))}
 else if(L.cleared)out.logo='clear';
 if(C.cleared&&!C.neu)out.card='clear';
 else if(C.neu||card.classList.contains('has')&&(C.foc[0]!==foc0[0]||C.foc[1]!==foc0[1]||C.over!==over0))
  jobs.push((C.neu?dataUrl(C.neu):Promise.resolve(null)).then(function(u){out.card={image:u,focus:C.foc,title_over:C.over}}));
 save.disabled=disc.disabled=true;say.textContent='';say.className='say';
 Promise.all(jobs).then(function(){return post('/archive/save',out)}).then(function(){location.reload()},function(x){
  say.textContent=x.message;say.className='say bad';changed()})});
grow();preview();
})();

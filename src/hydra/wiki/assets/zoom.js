/* zoom.js: a click on a content picture (infobox portrait, the People strip, category rows, a view's Selected card, article
   figures) opens it in a lightbox at full size fitted to the window. Esc, a click on the scrim, or x closes; the arrow keys
   step through the page's pictures. A picture inside a link is zoomed instead of followed; its name in the caption is the link. */
(function(){if(window.HydraZoom)return;window.HydraZoom=1;
var SEL='main img:not(.flag):not(.logo), .vside img', box, list, at;
function ok(i){return i.matches(SEL)&&!i.closest('.photo,.cyclebar,.lb-box')&&(i.currentSrc||i.src)&&i.getClientRects().length}
function name(i){var a=i.closest('a'),n,t;
 if(a){t=(a.querySelector('span')||a).textContent.trim();if(t)return{t:t,h:a.getAttribute('href')}}
 if(n=i.closest('.infobox')){t=(n.querySelector('caption')||{}).textContent;if(t)return{t:t.trim()}}
 if(n=i.closest('.vs-sel')){t=(n.querySelector('h2,h3,.sc-t,b')||{}).textContent;if(t)return{t:t.trim()}}
 if(n=i.closest('figure')){t=(n.querySelector('figcaption')||{}).textContent;if(t)return{t:t.trim()}}
 return{t:i.alt||''}}
function build(){box=document.createElement('div');box.className='zoom';box.hidden=true;box.setAttribute('role','dialog');box.setAttribute('aria-modal','true');
 box.innerHTML='<button type=button class=zx aria-label=Close title=Close>×</button><button type=button class="zn zp" aria-label=Previous title=Previous>‹</button>'
  +'<button type=button class="zn zq" aria-label=Next title=Next>›</button><figure><img alt=""><figcaption></figcaption></figure>';
 document.body.appendChild(box);
 box.addEventListener('click',function(e){var t=e.target;
  if(t.closest('.zp'))return step(-1);if(t.closest('.zq'))return step(1);
  if(t.closest('figcaption a')||t.tagName==='IMG')return;close()})}
function show(){var i=list[at],n=name(i),im=box.querySelector('img'),c=box.querySelector('figcaption');
 im.src=i.currentSrc||i.src;im.alt=n.t;c.textContent='';
 if(n.h){var a=document.createElement('a');a.href=n.h;a.textContent=n.t;c.appendChild(a)}else c.textContent=n.t;
 box.classList.toggle('one',list.length<2)}
function step(d){at=(at+d+list.length)%list.length;show()}
function open(i){if(!box)build();list=[].filter.call(document.querySelectorAll(SEL),ok);at=Math.max(0,list.indexOf(i));
 if(!list.length)return;show();box.hidden=false;box.querySelector('.zx').focus()}
function close(){if(box)box.hidden=true}
document.addEventListener('click',function(e){var i=e.target;
 if(e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||!i.matches||!i.matches('img')||!ok(i))return;
 e.preventDefault();e.stopPropagation();open(i)},true);
document.addEventListener('keydown',function(e){if(!box||box.hidden)return;
 if(e.key==='Escape'){e.preventDefault();close()}else if(e.key==='ArrowLeft'&&list.length>1){e.preventDefault();step(-1)}
 else if(e.key==='ArrowRight'&&list.length>1){e.preventDefault();step(1)}});
})();

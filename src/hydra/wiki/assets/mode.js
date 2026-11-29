/* B134: a theme has one mode, and `data-mode` on <html> follows it; there is no light / dark switch. The retired `hydra-mode` choice is read once:
   a dark one picks the theme's Night (`hydra-theme` X becomes X-night), then it is cleared. */
function hydraThemeMode(){var g=function(k){try{return hydraPrefs.get(k)||''}catch(e){return ''}},t=g('hydra-theme'),m=g('hydra-theme-mode');if(t&&(m==='dark'||m==='light'))return m;m=getComputedStyle(document.documentElement).getPropertyValue('--theme-mode').trim();return m==='dark'?'dark':'light'}
(function(){var P=window.hydraPrefs,g=function(k){try{return P.get(k)||''}catch(e){return ''}},old=g('hydra-mode'),t=g('hydra-theme');
try{if(old){if(old==='dark'&&t!=='light'&&!/^vsc-|-night$/.test(t)&&!g('hydra-theme-mode')){t=(t||'dune')+'-night';P.set('hydra-theme',t)}P.remove('hydra-mode')}
if(t&&!g('hydra-theme-mode'))P.set('hydra-theme-mode',/-night$/.test(t)?'dark':'light')}catch(e){}
document.documentElement.setAttribute('data-mode',hydraThemeMode())})();
(function(){var q=new URLSearchParams(location.search).get('review'),s=null;try{s=hydraPrefs.get('hydra-review')}catch(e){}
if(q==='1'||q==='0'){s=q;try{hydraPrefs.set('hydra-review',q)}catch(e){}}
if(s==='1')document.documentElement.setAttribute('data-review','1')})();
document.addEventListener('keydown',function(e){var t=e.target.tagName;if(e.key!=='/'||e.ctrlKey||e.metaKey||e.altKey||t==='INPUT'||t==='TEXTAREA'||t==='SELECT')return;var q=document.querySelector('.find input');if(!q)return;e.preventDefault();var b=document.querySelector('.find .find-ic');if(b&&b.offsetParent&&window.hydraFind){hydraFind(b);return}var h=document.getElementById('site');if(h&&!q.offsetParent)h.classList.add('open');q.focus()});
document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href^="#"]');if(!a||e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||matchMedia('(prefers-reduced-motion: reduce)').matches)return;var id=decodeURIComponent(a.getAttribute('href').slice(1)),t=id&&document.getElementById(id);if(!t||t.closest('[hidden]'))return;e.preventDefault();t.scrollIntoView({behavior:'smooth',block:'start'});try{history.replaceState(null,'','#'+id)}catch(x){}});
(function(){var r=document.documentElement;['flag','suggestions','menu','bar','scrollline','barline','doc-hl','doc-link','links','wikipedia','wikidata'].forEach(function(k){var v=null;try{v=hydraPrefs.get('hydra-'+k)}catch(e){}if(v)r.setAttribute('data-'+k,v)})})();
function hydraFlags(){var s=document.documentElement.getAttribute('data-flag'),st=(s==='rect'||s==='square')?s:'circle';[].forEach.call(document.querySelectorAll('img.flag[data-cc]'),function(i){var n='/flag/'+st+'/'+i.getAttribute('data-cc')+'.svg';if(i.getAttribute('src')!==n)i.setAttribute('src',n)})}
document.addEventListener('DOMContentLoaded',hydraFlags);


/* B54: a page kept for Back / Forward (or prerendered before a change) shows the theme it had; read the stored choice again and lay it over */
(function(){var r=document.documentElement,K=['hydra-theme','hydra-theme-mode'];
function ls(k){try{return localStorage.getItem(k)}catch(e){return null}}
function sync(){var P=window.__hydraPrefs;if(!P)return;K.forEach(function(k){var v=ls(k);if(v===null)delete P[k];else P[k]=v});
var t=ls('hydra-theme')||'',l=document.getElementById('hydra-theme');
if(!t){if(l)l.remove();r.removeAttribute('data-theme')}else{if(!l){l=document.createElement('link');l.rel='stylesheet';l.id='hydra-theme';document.head.appendChild(l)}
var h='/theme/'+encodeURIComponent(t)+'.css';if(l.getAttribute('href')!==h)l.setAttribute('href',h);r.setAttribute('data-theme',t)}
r.setAttribute('data-mode',hydraThemeMode())}
addEventListener('pageshow',function(e){if(e.persisted)sync()});
addEventListener('storage',function(e){if(K.indexOf(e.key)>=0)sync()});
document.addEventListener('prerenderingchange',sync)})();


/* B126: a picture that fails to load (a /media/ file or a figure's image) never shows as a broken box: the picture is hidden, and its figure with it unless the figure has a caption to keep */
document.addEventListener('error',function(e){var i=e.target;if(!i||i.tagName!=='IMG'||i.classList.contains('flag'))return;var f=i.closest('figure'),m=(i.getAttribute('src')||'').indexOf('/media/')===0;if(!f&&!m)return;i.hidden=true;if(f&&!f.querySelector('figcaption'))f.hidden=true},true);

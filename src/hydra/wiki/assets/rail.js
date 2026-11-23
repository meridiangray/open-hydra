(function(){var r=document.documentElement;['lenses','source-material','editing'].forEach(function(g){var v=null;try{v=hydraPrefs.get('hydra-rail:'+g)}catch(e){}if(v==='icons')r.setAttribute('data-rail-'+g,'icons')});
 var t=null;try{t=hydraPrefs.get('hydra-rail')}catch(e){}if(t==='thin')r.setAttribute('data-rail','thin')})();
function hydraRail(b){var g=b.getAttribute('data-g'),r=document.documentElement,on=r.getAttribute('data-rail-'+g)!=='icons';if(on)r.setAttribute('data-rail-'+g,'icons');else r.removeAttribute('data-rail-'+g);b.setAttribute('aria-pressed',on);try{if(on)hydraPrefs.set('hydra-rail:'+g,'icons');else hydraPrefs.remove('hydra-rail:'+g)}catch(e){}}
/* the folded rail: one icon per entry, the page gets the width. Kept per browser; the head script above applies it before
   the first paint. Its tooltips and the search field open beside the rail, outside it, so the rail's scrolling never
   clips them. */
function hydraFoldLabel(b){var thin=document.documentElement.getAttribute('data-rail')==='thin',t=thin?'Unfold the rail':'Fold the rail';b.setAttribute('aria-pressed',thin);b.setAttribute('aria-label',t);b.setAttribute('data-tip',t)}
function hydraFold(b){var r=document.documentElement,thin=r.getAttribute('data-rail')!=='thin';if(thin)r.setAttribute('data-rail','thin');else r.removeAttribute('data-rail');try{if(thin)hydraPrefs.set('hydra-rail','thin');else hydraPrefs.remove('hydra-rail')}catch(e){}hydraFoldLabel(b);hydraTip(null)}
function hydraTip(el){var tip=document.getElementById('rail-tip');if(!el){if(tip)tip.hidden=true;return}
 if(!tip){tip=document.createElement('div');tip.id='rail-tip';tip.setAttribute('role','tooltip');document.body.appendChild(tip)}
 var b=el.getBoundingClientRect();tip.textContent=el.getAttribute('data-tip');tip.style.left=(b.right+8)+'px';tip.style.top=(b.top+b.height/2)+'px';tip.hidden=false}
function hydraFind(b){var f=b.form,i=f.querySelector('input'),r=document.documentElement;if(r.getAttribute('data-rail')!=='thin'){i.focus();return}
 var x=b.getBoundingClientRect();f.style.setProperty('--fly-top',x.top+'px');f.style.setProperty('--fly-left',(x.right+8)+'px');f.classList.add('fly');hydraTip(null);i.focus()}
document.addEventListener('DOMContentLoaded',function(){[].forEach.call(document.querySelectorAll('button.rg'),function(b){b.setAttribute('aria-pressed',document.documentElement.getAttribute('data-rail-'+b.getAttribute('data-g'))==='icons')});
 [].forEach.call(document.querySelectorAll('button.fold'),hydraFoldLabel);
 var h=document.getElementById('site');if(!h)return;var thin=function(){return document.documentElement.getAttribute('data-rail')==='thin'&&matchMedia('(min-width:64rem)').matches};
 h.addEventListener('pointerover',function(e){var el=thin()&&e.target.closest&&e.target.closest('[data-tip]');hydraTip(el&&h.contains(el)?el:null)});
 h.addEventListener('pointerleave',function(){hydraTip(null)});h.addEventListener('scroll',function(){hydraTip(null)},{passive:true});
 h.addEventListener('focusin',function(e){var el=thin()&&e.target.matches&&e.target.matches(':focus-visible')&&e.target.closest('[data-tip]');if(el)hydraTip(el)});
 h.addEventListener('focusout',function(){hydraTip(null)});
 var f=h.querySelector('form.find');if(f){f.addEventListener('focusout',function(){setTimeout(function(){if(!f.contains(document.activeElement))f.classList.remove('fly')},0)});
  f.addEventListener('keydown',function(e){if(e.key==='Escape'){f.classList.remove('fly');var b=f.querySelector('.find-ic');if(b)b.focus()}})}});

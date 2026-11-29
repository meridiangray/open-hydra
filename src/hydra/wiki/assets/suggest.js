(function(){var s=document.currentScript,root=s&&s.parentNode;if(!root||root.dataset.ready||!root.querySelector('.sg-win'))return;root.dataset.ready=1;
var body=root.dataset.body,pill=root.querySelector('.act-pill'),win=root.querySelector('.sg-win'),dr=win.querySelector('.drawer'),cast=win.querySelector('.cast'),cur=null,meta=null,tick=0;
function qa(sel){return [].slice.call(pill.querySelectorAll(sel)).concat([].slice.call(win.querySelectorAll(sel)))}
function docked(){return !!(window.HydraAct&&HydraAct.docked().indexOf(win)>=0)}
function post(route,data){return fetch(route,{method:'POST',headers:{'Content-Type':'application/json','X-Hydra-Review':'1'},body:JSON.stringify(data)})
 .then(function(r){return r.json().then(function(j){if(!r.ok)throw new Error(j.error||'Not done');return j})})}
function ico(d,n){return '<svg class="ico" aria-hidden="true" xmlns="http://www.w3.org/2000/svg" width="'+n+'" height="'+n+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'+d+'</svg>'}
var CHECK='<path d="M20 6 9 17l-5-5"/>',X='<path d="M18 6 6 18"/><path d="m6 6 12 12"/>';
function rows(on){[].forEach.call(win.querySelectorAll('button.row'),function(b){b.classList.toggle('on',b.dataset.sg===on)})}
function label(){var n=cast.querySelectorAll('.tk input:checked').length,a=cast.querySelector('button.apply');if(!a)return;
 a.lastChild.textContent=meta.label.indexOf('{n}')>=0?meta.label.replace('{n}',n):meta.label+(meta.ticks?' '+n:'');var sa=cast.querySelector('.sgall');if(sa)sa.textContent=n?'Select none':'Select all';if(meta.enabled)a.disabled=meta.ticks?n===0:false}
function buttons(){var a=meta.apply;meta={label:a.label,ticks:a.ticks,enabled:a.enabled};
 var h=document.createElement('div');h.className='sg-go';
 h.innerHTML='<button type=button class=apply>'+ico(CHECK,15)+'<span></span></button><button type=button class=dismiss>'+ico(X,15)+'<span>Dismiss</span></button>';
 var b=h.querySelector('.apply');b.lastChild.textContent=a.label;if(!a.enabled){b.disabled=true;b.title=a.reason}
 cast.appendChild(h);label()}
function fail(e){var m=cast.querySelector('.sg-go');cast.insertAdjacentHTML('beforeend','<div class="cl bad" role=alert>'+String(e.message).replace(/</g,'&lt;')+'</div>');if(m)m.querySelectorAll('button').forEach(function(b){b.disabled=false})}
function place(){if(cast.hidden)return;try{cast.scrollIntoView({block:'nearest',behavior:'smooth'})}catch(_){}}
function shut(){if(cast.hidden)return;tick++;cast.hidden=true;cast.innerHTML='';cur=null;rows(null)}
function pick(id,q){cur=id;rows(id);var t=++tick;cast.hidden=false;place();cast.innerHTML='<div class=spin role=status aria-label=Loading></div>';
 post('/suggest/cast',q?{body:body,id:id,query:q}:{body:body,id:id}).then(function(j){if(t!==tick)return;cast.innerHTML=j.html;meta=j;buttons();place()},
  function(e){if(t!==tick)return;cast.innerHTML='';meta={apply:{label:'Apply',ticks:0,enabled:false,reason:e.message}};cast.insertAdjacentHTML('beforeend','<div class="cl bad">'+String(e.message).replace(/</g,'&lt;')+'</div>');buttons()})}
function close(){shut();qa('[data-tab]').forEach(function(t){t.setAttribute('aria-selected',false)});if(window.HydraAct)HydraAct.undock(win)}
function tab(k){qa('[data-tab]').forEach(function(t){t.setAttribute('aria-selected',t.dataset.tab===k)});
 win.querySelectorAll('.sg-list,.sg-added,.sg-bar [data-list]').forEach(function(l){l.hidden=l.dataset.list!==k});if(!docked()&&window.HydraAct)HydraAct.dock(win);
 cast.hidden=true;cast.innerHTML='';cur=null;rows(null);var f=win.querySelector('.sg-list[data-list='+k+'] .row[data-sg]');if(f&&k!=='enrich')pick(f.dataset.sg)}
function done(j){if(root.dataset.live&&window.HydraAct&&HydraAct.refresh){HydraAct.refresh(body);return}location.reload()}
function again(k){try{sessionStorage.setItem('sg-tab:'+body,k)}catch(_){}}
function ask(op,id,forget){cur=null;rows(null);var t=++tick;cast.hidden=false;place();cast.innerHTML='<div class=spin role=status aria-label=Loading></div>';
 post('/suggest/preview',{body:body,op:op,id:id||'',forget:forget!==false}).then(function(j){if(t!==tick)return;cast.innerHTML=j.html;var h=document.createElement('div');h.className='sg-go';
  h.innerHTML='<button type=button class="apply opdo">'+ico(CHECK,15)+'<span></span></button><button type=button class=opno>'+ico(X,15)+'<span>Cancel</span></button>';
  var b=h.querySelector('.opdo');b.lastChild.textContent=j.apply.label;b.dataset.route=j.op;b.dataset.id=id||'';if(!j.apply.enabled){b.disabled=true;b.title=j.apply.reason}
  cast.appendChild(h);place()},function(e){if(t!==tick)return;cast.innerHTML='<div class="cl bad" role=alert>'+String(e.message).replace(/</g,'&lt;')+'</div>'})}
function onclick(e){
 var rn=e.target.closest('button.sg-rename');if(rn){close();window.HydraAct&&window.HydraAct.rename({b:body,t:rn.dataset.t});return}
 var t=e.target.closest('[data-tab]');
 if(t&&!t.disabled){if(t.getAttribute('aria-selected')==='true'&&docked()){close();return}tab(t.dataset.tab);return}
 var hd=e.target.closest('button.ad-hide');
 if(hd){var li=hd.closest('li');hd.disabled=true;post('/suggest/hide',{body:body,id:li.dataset.e,on:!li.classList.contains('hid')}).then(function(){again('enrich');done()},function(x){hd.disabled=false;shut();cast.hidden=false;cast.innerHTML='<div class="cl bad" role=alert>'+String(x.message).replace(/</g,'&lt;')+'</div>';place()});return}
 var dl=e.target.closest('button.ad-del');if(dl){ask('delete',dl.closest('li').dataset.e);return}
 if(e.target.closest('button.sg-reset')){ask('reset');return}
 if(e.target.closest('button.sg-purge')){ask('purge');return}
 var no=e.target.closest('button.opno');if(no){shut();return}
 var go=e.target.closest('button.opdo');
 if(go&&!go.disabled){cast.querySelectorAll('.sg-go button').forEach(function(b){b.disabled=true});var fg=cast.querySelector('input.pg-forget');post(go.dataset.route,{body:body,id:go.dataset.id,forget:fg?fg.checked:true}).then(function(){again('enrich');done()},fail);return}
 var r=e.target.closest('button.row');if(r){pick(r.dataset.sg);return}
 var sa=e.target.closest('button.sgall');
 if(sa){var boxes=cast.querySelectorAll('.tk input[type=checkbox]'),on=!cast.querySelector('.tk input:checked');boxes.forEach(function(b){b.checked=on});label();return}
 var tr=e.target.closest('.cast .cl.tk');
 if(tr&&!e.target.closest('input,a,button')){var bx=tr.querySelector('input');if(bx){if(bx.type==='radio')bx.checked=true;else bx.checked=!bx.checked;label()}return}
 var a=e.target.closest('button.apply');
 if(a&&cur&&!a.disabled){var on=win.querySelector('button.row.on');if(on&&on.closest('.sg-list').dataset.list==='enrich')again('enrich');var picks={},c=cast.querySelector('input[name=cand]:checked');if(c)picks.candidate=+c.value;
  cast.querySelectorAll('select[data-pick]').forEach(function(x){picks[x.name]=x.value});
  if(cast.querySelector('.tk input'))picks.rows=[].map.call(cast.querySelectorAll('.tk input:checked'),function(i){return +i.value});
  cast.querySelectorAll('.sg-go button').forEach(function(b){b.disabled=true});
  post('/suggest/apply',{body:body,id:cur,picks:picks}).then(done,fail);return}
 var d=e.target.closest('button.dismiss');
 if(d&&cur){cast.querySelectorAll('.sg-go button').forEach(function(b){b.disabled=true});post('/suggest/dismiss',{body:body,id:cur}).then(done,fail)}
}
pill.addEventListener('click',onclick);win.addEventListener('click',onclick);
win.addEventListener('submit',function(e){var f=e.target.closest('form.sgq');if(!f||!cur)return;e.preventDefault();var q=f.q.value.trim();if(q)pick(cur,q)});
win.addEventListener('change',function(e){if(e.target.closest('.tk'))label();if(e.target.matches('input.pg-forget'))ask('purge','',e.target.checked)});
/* one band per selection: its document listeners go when its pill and window have gone (charts swap bands) */
function gone(){if(pill.isConnected||win.isConnected)return false;document.removeEventListener('keydown',onkey);document.removeEventListener('mousedown',ondown);return true}
function onkey(e){if(gone())return;if(e.key==='Escape'&&docked())close()}
function ondown(e){if(gone())return;if(!cast.hidden&&!e.target.closest('.sg-win,.act-pill'))shut()}
document.addEventListener('keydown',onkey);document.addEventListener('mousedown',ondown);
/* Chat: the action button's own window (act.js); this pill only holds its icon */
function mount(){if(!window.HydraAct||!HydraAct.pill)return;HydraAct.pill(pill);
 try{var k=sessionStorage.getItem('sg-tab:'+body);if(k){sessionStorage.removeItem('sg-tab:'+body);if(win.querySelector('[data-tab='+k+']'))tab(k)}}catch(_){}}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount);else mount();
})();

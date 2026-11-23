(function(){var S=window.__hydraPrefs,q={},timer=0,ok=true,H=Object.prototype.hasOwnProperty;if(!S||typeof S!=='object')S=window.__hydraPrefs={};
function ls(k){try{return localStorage.getItem(k)}catch(e){return null}}
function cache(k,v){try{if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v)}catch(e){}}
function send(){timer=0;var b=q;q={};if(!ok||(!Object.keys(b.set||{}).length&&!(b.remove||[]).length))return;
 try{fetch('/ui/settings.json',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json','X-Hydra-Review':'1'},body:JSON.stringify({set:b.set||{},remove:b.remove||[]})}).then(function(r){if(r.status===404||r.status===405)ok=false}).catch(function(){})}catch(e){}}
function later(){if(!timer)timer=setTimeout(send,150)}
window.hydraPrefs={
 get:function(k,fb){if(H.call(S,k))return S[k];var v=ls(k);return v===null?(fb===undefined?null:fb):v},
 set:function(k,v){v=String(v);S[k]=v;cache(k,v);q.set=q.set||{};q.set[k]=v;if(q.remove)q.remove=q.remove.filter(function(x){return x!==k});later()},
 remove:function(k){delete S[k];cache(k,null);q.remove=q.remove||[];q.remove.push(k);if(q.set)delete q.set[k];later()}};
/* a choice kept in this browser before the server kept them: sent up once (the server drops keys it does not declare) */
try{if(window.__hydraServerPrefs&&!ls('hydra-prefs-synced')){var up={};for(var i=0;i<localStorage.length;i++){var k=localStorage.key(i),v=localStorage.getItem(k);if(k!=='hydra-prefs-synced'&&!H.call(S,k)&&/^(hydra-|lb:|dm:)/.test(k)&&v.length<65536)up[k]=v}
 localStorage.setItem('hydra-prefs-synced','1');
 Object.keys(up).forEach(function(k){S[k]=up[k]});
 if(Object.keys(up).length)fetch('/ui/settings.json',{method:'POST',headers:{'Content-Type':'application/json','X-Hydra-Review':'1'},body:JSON.stringify({set:up})}).catch(function(){})}}catch(e){}
})();

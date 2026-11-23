/* photo.js: an entry's picture slot (views.py _photo_slot). Drop a picture on it, or click it to choose one; the
   Photo / Logo switch says what the picture is to the entry (POST /photo {body, kind, image}). On a page that has a
   picture the slot is a small button: picking Photo or Logo there opens the file chooser for that kind at once. */
(function(){var s=document.currentScript,z=s&&s.parentNode;if(!z||z.dataset.ready)return;z.dataset.ready=1;
var inp=z.querySelector('input[type=file]'),kinds=z.querySelectorAll('.ph-kind button');
function pick(k){z.dataset.kind=k;kinds.forEach(function(b){b.setAttribute('aria-pressed',String(b.dataset.k===k))})}
function send(f){if(!f)return;z.classList.add('busy');var r=new FileReader();
 r.onload=function(){fetch('/photo',{method:'POST',headers:{'Content-Type':'application/json','X-Hydra-Review':'1'},
  body:JSON.stringify({body:z.dataset.body,kind:z.dataset.kind,image:r.result})}).then(function(x){return x.json().then(function(j){if(!x.ok)throw new Error(j.error||'Not saved');return j})})
  .then(function(){location.reload()},function(e){z.classList.remove('busy');z.classList.add('bad');z.title=e.message})};
 r.readAsDataURL(f)}
kinds.forEach(function(b){b.addEventListener('click',function(e){e.stopPropagation();pick(b.dataset.k);if(z.classList.contains('has'))inp.click()})});
z.addEventListener('click',function(e){if(e.target!==inp&&!e.target.closest('.ph-kind'))inp.click()});
z.addEventListener('keydown',function(e){if((e.key==='Enter'||e.key===' ')&&e.target===z){e.preventDefault();inp.click()}});
inp.addEventListener('change',function(){send(inp.files[0])});
['dragenter','dragover'].forEach(function(n){z.addEventListener(n,function(e){e.preventDefault();z.classList.add('over')})});
['dragleave','drop'].forEach(function(n){z.addEventListener(n,function(e){e.preventDefault();z.classList.remove('over')})});
z.addEventListener('drop',function(e){send(e.dataTransfer.files[0])});
})();

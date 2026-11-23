"""The desktop's Profile page, `/_desktop/profile`, and the routes behind it. Works with or without an archive open.

    GET  /_desktop/profile            the page
    GET  /_desktop/profile.json       the profile (what the window bar's avatar reads)
    GET  /_desktop/profile/<file>     the portrait
    POST /_desktop/profile.json       save (JSON body)
    POST /_desktop/profile/reroll     a new code name
    POST /_desktop/profile/portrait   the image as the body (PNG, JPEG, GIF, WebP; 2 MB)

The data and its checks are profile.py's; the profile never leaves this machine.
"""
from __future__ import annotations

import json
import re

from hydra import desktop_look, profile

CONTENT_TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


def view(root=None) -> dict:
    p = profile.load()
    return {k: p[k] for k in ("codename", "name", "handle", "bio", "portrait", "fields", "badges")}


def get(path: str, root=None, token: str = "", look: dict | None = None):
    """(status, body, content type) for a GET under /_desktop/profile, else None."""
    path = path.split("?")[0]
    if path == "/_desktop/profile":
        return 200, render(root, token, look).encode("utf-8"), "text/html; charset=utf-8"
    if path == "/_desktop/profile.json":
        return 200, json.dumps(view(root)).encode("utf-8"), "application/json"
    m = re.fullmatch(r"/_desktop/profile/(portrait-[0-9a-f]{8}\.\w+)", path)
    if m:
        f = profile.portrait_path(m.group(1))
        if f:
            return 200, f.read_bytes(), CONTENT_TYPES.get(f.suffix[1:], "application/octet-stream")
        return 404, b"Not found", "text/plain"
    return None


def post(path: str, body: bytes, root=None) -> tuple[int, dict]:
    """(status, JSON) for a POST under /_desktop/profile. The caller has checked the token and the size."""
    try:
        if path == "/_desktop/profile.json":
            data = json.loads(body)
            profile.save(data)
            return 200, view(root)
        if path == "/_desktop/profile/reroll":
            return 200, {"codename": profile.reroll()["codename"]}
        if path == "/_desktop/profile/portrait":
            return 200, {"portrait": profile.set_portrait(body)}
    except (ValueError, OSError) as exc:
        return 400, {"error": str(exc)}
    return 404, {"error": "Not found"}


def render(root=None, token: str = "", look: dict | None = None) -> str:
    boot = {"profile": view(root), "kinds": list(profile.KINDS),
            "hosts": profile.HOSTS, "limits": {"name": profile.NAME_MAX, "handle": profile.HANDLE_MAX,
                                               "bio": profile.BIO_MAX, "label": profile.LABEL_MAX,
                                               "value": profile.VALUE_MAX, "fields": profile.FIELDS_MAX}}
    data = json.dumps(boot).replace("</", "<\\/")
    look = look or desktop_look.DEFAULT
    return (PAGE.replace("__BOOT__", data).replace("hydra-token-slot", token).replace("__LOOK__", desktop_look.css(look))
            .replace('<html lang="en">', f'<html lang="en" data-mode="{look["mode"]}">', 1))


PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Profile · Hydra</title>
<style>
:root{--paper:#f6ede7;--bg:var(--paper);--ink:#22201d;--quiet:#74675f;--muted:var(--quiet);--line:#e6d2c6;--accent:#1b5e52;--panel:#fffaf7;--danger:#a83e25;--glow:#d9b6a04a;--radius:12px;--soft:color-mix(in srgb,var(--paper) 60%,var(--panel));--tint:color-mix(in srgb,var(--accent) 8%,var(--panel));--tint-strong:color-mix(in srgb,var(--accent) 14%,var(--panel));--hi:inset 0 1px 0 rgba(255,255,255,.75);--card-shadow:0 1px 2px rgba(34,32,29,.045),0 12px 30px -14px rgba(52,32,18,.1);--ctl-shadow:0 1px 2px rgba(34,32,29,.05),var(--hi);--serif:Georgia,serif;--sans:system-ui,-apple-system,'Segoe UI',sans-serif;color-scheme:light}
@media(prefers-color-scheme:dark){:root:not([data-mode=light]){--paper:#141618;--ink:#ece8e3;--quiet:#9a9fa3;--line:#2c3135;--accent:#84c7bb;--panel:#1a1d20;--danger:#e07a63;--glow:rgba(132,199,187,.07);--hi:inset 0 1px 0 rgba(255,255,255,.05);--card-shadow:0 1px 2px rgba(0,0,0,.38),0 14px 32px -12px rgba(0,0,0,.54);--ctl-shadow:0 1px 2px rgba(0,0,0,.26),var(--hi);color-scheme:dark}}
:root[data-mode=dark]{--paper:#141618;--ink:#ece8e3;--quiet:#9a9fa3;--line:#2c3135;--accent:#84c7bb;--panel:#1a1d20;--danger:#e07a63;--glow:rgba(132,199,187,.07);--hi:inset 0 1px 0 rgba(255,255,255,.05);--card-shadow:0 1px 2px rgba(0,0,0,.38),0 14px 32px -12px rgba(0,0,0,.54);--ctl-shadow:0 1px 2px rgba(0,0,0,.26),var(--hi);color-scheme:dark}
*{box-sizing:border-box}
body{min-height:100dvh;margin:0;background:radial-gradient(circle at 85% 0%,var(--glow),transparent 42%),var(--paper);color:var(--ink);font:16px/1.5 var(--sans);-webkit-font-smoothing:antialiased}
html[data-hydra-desktop] body:has(#profile){grid-template-rows:40px 1fr;padding-bottom:0}
#profile{grid-column:1/-1;width:100%;max-width:44rem;margin:0 auto;padding:.75rem 0 2rem}
html:not([data-hydra-desktop]) #profile{padding:1rem}
button{font:inherit;cursor:pointer}
button:focus-visible,input:focus-visible,textarea:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.card{border:1px solid var(--line);border-radius:var(--radius);background:var(--panel);box-shadow:var(--card-shadow),var(--hi);padding:1.4rem 1.5rem 1.5rem;display:flex;flex-direction:column;gap:1.3rem}
.top{display:flex;gap:1.3rem;align-items:center}
#portrait{flex:none;position:relative;width:6.5rem;height:6.5rem;padding:0;border:1px solid var(--line);border-radius:50%;background:var(--soft);overflow:hidden;color:#fff;font:400 2.3rem/1 var(--serif);letter-spacing:.02em;display:grid;place-items:center;box-shadow:var(--ctl-shadow);transition:border-color .15s ease}
#portrait:hover{border-color:var(--accent)}
#portrait img{width:100%;height:100%;object-fit:cover;display:block}
#portrait .rm{position:absolute;right:.15rem;bottom:.15rem;width:1.5rem;height:1.5rem;border-radius:50%;border:1px solid var(--line);background:var(--panel);color:var(--quiet);display:none;place-items:center;padding:0}
#portrait.has:hover .rm{display:grid}
.who{flex:1;min-width:0;display:flex;flex-direction:column;gap:.35rem}
.line{display:flex;align-items:center;gap:.6rem;min-width:0}
.line input{flex:1;min-width:0}
input,textarea{width:100%;padding:.55rem .75rem;background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:8px;font:inherit;font-size:.93rem;outline:none;box-shadow:inset 0 1px 2px rgba(0,0,0,.03);transition:border-color .15s ease,box-shadow .15s ease}
input:focus,textarea:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 15%,transparent)}
input::placeholder,textarea::placeholder{color:var(--quiet);opacity:.55}
#name{padding:.15rem 0 .4rem;background:none;border:0;border-bottom:1px solid var(--line);border-radius:0;font:400 1.7rem/1.25 var(--serif);letter-spacing:-.01em;box-shadow:none}
#name:focus{border-bottom-color:var(--accent);box-shadow:0 1px 0 0 var(--accent)}
.at{position:relative;display:flex;align-items:center;flex:1;min-width:0}
.at::before{content:"@";position:absolute;left:.75rem;color:var(--quiet)}
.at input{padding-left:1.65rem}
.code{display:flex;align-items:center;gap:.4rem;color:var(--quiet);font-size:.88rem;min-width:0}
.code b{font-weight:550;color:var(--ink);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ib{display:grid;place-items:center;flex:none;width:2.1rem;height:2.1rem;padding:0;border:1px solid color-mix(in srgb,var(--ink) 7%,var(--line));border-radius:8px;background:var(--soft);color:var(--quiet);box-shadow:var(--ctl-shadow);transition:border-color .15s ease,background-color .15s ease,color .15s ease}
.ib:hover,.ib[aria-expanded=true]{border-color:color-mix(in srgb,var(--accent) 55%,var(--line));background:var(--tint);color:var(--accent)}
.ib.s{width:1.7rem;height:1.7rem;border-radius:6px}
.ib.ghost{border-color:transparent;background:transparent;box-shadow:none}
h2{font:600 .73rem/1.2 var(--sans);letter-spacing:.085em;text-transform:uppercase;color:var(--quiet);margin:0 0 .65rem}
textarea{resize:vertical;min-height:4.4rem}
.frow{display:grid;grid-template-columns:auto minmax(0,.4fr) minmax(0,1fr) auto;gap:.45rem;align-items:center;margin-bottom:.45rem;position:relative}
.menu{position:absolute;left:0;top:calc(100% + .25rem);z-index:5;display:grid;grid-template-columns:repeat(auto-fill,minmax(7rem,1fr));gap:.15rem;width:min(22rem,calc(100vw - 3rem));padding:.35rem;border:1px solid var(--line);border-radius:10px;background:var(--panel);box-shadow:var(--card-shadow)}
.menu button{display:flex;align-items:center;gap:.5rem;padding:.38rem .5rem;border:0;border-radius:6px;background:none;color:var(--ink);font-size:.86rem;text-align:left}
.menu button:hover,.menu button[aria-checked=true]{background:var(--tint);color:var(--accent)}
.add{display:inline-flex;align-items:center;gap:.4rem;padding:.4rem .75rem;background:none;border:1px dashed color-mix(in srgb,var(--line) 70%,var(--quiet));border-radius:8px;color:var(--quiet);font-size:.88rem}
.add:hover{border-color:var(--accent);color:var(--accent)}
.add:disabled{opacity:.4;cursor:default}
.bar{display:flex;align-items:center;gap:.8rem;padding-top:1rem;border-top:1px solid color-mix(in srgb,var(--line) 65%,transparent)}
.bar .grow{flex:1}
#err{color:var(--danger);font-size:.88rem}
#err:empty{display:none}
#save{padding:.56rem 1.3rem;background:var(--accent);color:var(--panel);border:1px solid var(--accent);border-radius:8px;font-size:.9rem;font-weight:550;box-shadow:0 1px 2px rgba(0,0,0,.12),inset 0 1px 0 rgba(255,255,255,.18);transition:background-color .15s ease,opacity .15s ease}
#save:hover:not(:disabled){background:color-mix(in srgb,var(--accent) 88%,var(--ink))}
#save:disabled{opacity:.42;box-shadow:none;cursor:default}
svg{flex:none}
@media(max-width:34rem){.top{flex-direction:column;align-items:flex-start}.who{width:100%}.frow{grid-template-columns:auto minmax(0,1fr) auto;grid-template-areas:"i l x" "v v v"}.frow>.ib:first-child{grid-area:i}.frow>.l{grid-area:l}.frow>.v{grid-area:v}.frow>.x{grid-area:x}.card{padding:1.1rem 1rem}}
__LOOK__</style></head><body>
<main id="profile"><form class="card" id="form" autocomplete="off">
<div class="top">
<button type="button" id="portrait" aria-label="Portrait"></button><input type="file" id="file" accept="image/png,image/jpeg,image/gif,image/webp" hidden>
<div class="who">
<div class="line"><input id="name" aria-label="Name" maxlength="80"></div>
<div class="line"><div class="at"><input id="handle" aria-label="Handle" maxlength="40" spellcheck="false"></div></div>
<div class="code"><b id="code"></b><button type="button" class="ib s ghost" id="reroll" aria-label="Re-roll" title="Re-roll"></button></div>
</div></div>
<section><h2>Bio</h2><textarea id="bio" aria-label="Bio" maxlength="500"></textarea></section>
<section><h2>Fields</h2><div id="fields"></div><button type="button" class="add" id="add"></button></section>
<div class="bar"><span id="err" role="alert"></span><span class="grow"></span><button type="submit" id="save" disabled>Save</button></div>
</form></main>
<script>
const BOOT=__BOOT__, TOKEN="hydra-token-slot", KEY='hydra.profile.draft';
const $=id=>document.getElementById(id);
const I=b=>`<svg viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${b}</svg>`;
const ICON={
 text:'<path d="M4 7h16M4 12h16M4 17h10"/>',
 link:'<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
 website:'<circle cx="12" cy="12" r="10"/><path d="M12 2a14.5 14.5 0 0 0 0 20 14.5 14.5 0 0 0 0-20M2 12h20"/>',
 email:'<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
 x:'<path d="M4 4h4l12 16h-4zM4 20l7-8M20 4l-7 8"/>',
 github:'<path d="m8 8-5 4 5 4M16 8l5 4-5 4M14 5l-4 14"/>',
 linkedin:'<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M8 11v5M8 8v.01M12 16v-5M12 13a2.5 2.5 0 0 1 5 0v3"/>',
 mastodon:'<circle cx="12" cy="12" r="4"/><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8"/>',
 bluesky:'<path d="M17.5 19H9a7 7 0 1 1 6.71-9h1.79a4.5 4.5 0 1 1 0 9Z"/>',
 youtube:'<path d="M2.5 17a24.1 24.1 0 0 1 0-10 2 2 0 0 1 1.4-1.4 49.6 49.6 0 0 1 16.2 0A2 2 0 0 1 21.5 7a24.1 24.1 0 0 1 0 10 2 2 0 0 1-1.4 1.4 49.6 49.6 0 0 1-16.2 0A2 2 0 0 1 2.5 17"/><path d="m10 15 5-3-5-3z"/>',
 instagram:'<rect width="20" height="20" x="2" y="2" rx="5"/><circle cx="12" cy="12" r="4"/><path d="M17.5 6.5h.01"/>',
 plus:'<path d="M12 5v14M5 12h14"/>', close:'<path d="M18 6 6 18M6 6l12 12"/>',
 dice:'<rect width="18" height="18" x="3" y="3" rx="3"/><path d="M8 8h.01M16 8h.01M12 12h.01M8 16h.01M16 16h.01"/>',
};
const NAMES={text:'Text',link:'Link',website:'Website',email:'Email',x:'X',github:'GitHub',linkedin:'LinkedIn',mastodon:'Mastodon',bluesky:'Bluesky',youtube:'YouTube',instagram:'Instagram'};
const SOCIAL=new Set(['x','github','linkedin','mastodon','bluesky','youtube','instagram']);
const detect=v=>{v=(v||'').trim();
 if(/^https?:\/\/\S+$/i.test(v)){const h=v.split('//')[1].split('/')[0].toLowerCase().replace(/^www\./,'');
  for(const [k,hs] of Object.entries(BOOT.hosts))if(hs.some(x=>h===x||h.endsWith('.'+x)))return k;return 'website'}
 if(/^@[\w.-]+@[\w-]+(\.[\w-]+)+$/.test(v))return 'mastodon';
 if(/^@[\w-]+(\.[\w-]+)*\.bsky\.social$/.test(v))return 'bluesky';
 if(/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v))return 'email';
 return 'text'};
const hue=s=>{let h=0;for(const c of s)h=(h*31+c.charCodeAt(0))%360;return h};
const initials=(name,code)=>(name||code).split(/\s+/).filter(Boolean).slice(0,2).map(w=>w[0]).join('').toUpperCase();
let saved=BOOT.profile, st=JSON.parse(JSON.stringify(saved));
st.fields.forEach(f=>f.auto=detect(f.value)===f.kind||f.kind==='text');
try{const d=JSON.parse(localStorage.getItem(KEY)||'null');if(d&&d.codename===saved.codename)st=d}catch(e){}
const snap=()=>JSON.stringify({name:st.name,handle:st.handle,bio:st.bio,portrait:st.portrait,badges:saved.badges,fields:st.fields.map(f=>({label:f.label,value:f.value,kind:f.kind}))});
const clean=()=>JSON.stringify({name:saved.name,handle:saved.handle,bio:saved.bio,portrait:saved.portrait,badges:saved.badges,fields:saved.fields.map(f=>({label:f.label,value:f.value,kind:f.kind}))});
const dirty=()=>{$('save').disabled=snap()===clean();try{if($('save').disabled)localStorage.removeItem(KEY);else localStorage.setItem(KEY,JSON.stringify(st))}catch(e){}};
const paint=()=>{
 const p=$('portrait');p.className=st.portrait?'has':'';p.style.background=st.portrait?'':`hsl(${hue(st.codename)} 32% 38%)`;
 p.innerHTML=st.portrait?`<img alt="" src="/_desktop/profile/${st.portrait}"><span class="rm" role="button" aria-label="Remove" title="Remove">${I(ICON.close)}</span>`:initials(st.name,st.codename);
 $('name').placeholder=st.codename;$('code').textContent=st.codename;
};
const rows=()=>{
 const box=$('fields');box.innerHTML='';
 st.fields.forEach((f,i)=>{
  const r=document.createElement('div');r.className='frow';
  const ic=document.createElement('button');ic.type='button';ic.className='ib';ic.setAttribute('aria-label',NAMES[f.kind]);ic.setAttribute('aria-haspopup','menu');ic.title=NAMES[f.kind];ic.innerHTML=I(ICON[f.kind]);
  const l=document.createElement('input');l.className='l';l.value=f.label;l.maxLength=BOOT.limits.label;l.placeholder='Site';l.setAttribute('aria-label','Label');
  const v=document.createElement('input');v.className='v';v.value=f.value;v.maxLength=BOOT.limits.value;v.placeholder='https://example.org';v.setAttribute('aria-label','Value');
  const x=document.createElement('button');x.type='button';x.className='ib ghost x';x.setAttribute('aria-label','Remove');x.title='Remove';x.innerHTML=I(ICON.close);
  const setKind=k=>{f.kind=k;ic.innerHTML=I(ICON[k]);ic.title=NAMES[k];ic.setAttribute('aria-label',NAMES[k])};
  l.oninput=()=>{f.label=l.value;dirty()};
  v.oninput=()=>{f.value=v.value;if(f.auto){const k=detect(v.value);setKind(k);if(!f.label&&k!=='text'){f.label=NAMES[k];l.value=f.label}}dirty()};
  x.onclick=()=>{st.fields.splice(i,1);rows();dirty()};
  ic.onclick=e=>{e.stopPropagation();const open=r.querySelector('.menu');closeMenus();if(open)return;ic.setAttribute('aria-expanded','true');
   const m=document.createElement('div');m.className='menu';m.setAttribute('role','menu');
   for(const k of BOOT.kinds){const b=document.createElement('button');b.type='button';b.setAttribute('role','menuitemradio');b.setAttribute('aria-checked',k===f.kind);b.innerHTML=I(ICON[k])+NAMES[k];
    b.onclick=ev=>{ev.stopPropagation();f.auto=false;setKind(k);closeMenus();dirty()};m.append(b)}
   r.append(m)};
  r.append(ic,l,v,x);box.append(r)});
 $('add').disabled=st.fields.length>=BOOT.limits.fields;
};
const closeMenus=()=>document.querySelectorAll('.menu').forEach(m=>{m.parentNode.querySelector('.ib').removeAttribute('aria-expanded');m.remove()});
document.addEventListener('click',closeMenus);document.addEventListener('keydown',e=>{if(e.key!=='Escape')return;if(document.querySelector('.menu')){closeMenus();return}e.preventDefault();if(history.length>1)history.back();else location.href='/'});
$('add').innerHTML=I(ICON.plus)+'Field';$('reroll').innerHTML=I(ICON.dice);
$('add').onclick=()=>{st.fields.push({label:'',value:'',kind:'text',auto:true});rows();dirty();$('fields').lastChild.querySelector('.l').focus()};
for(const k of ['name','bio'])$(k).oninput=e=>{st[k]=e.target.value;if(k==='name')paint();dirty()};
$('handle').oninput=e=>{st.handle=e.target.value.replace(/^@/,'');dirty()};
$('portrait').onclick=e=>{if(e.target.closest('.rm')){st.portrait='';paint();dirty();return}$('file').click()};
$('file').onchange=async()=>{const f=$('file').files[0];$('file').value='';if(!f)return;$('err').textContent='';
 try{const r=await fetch('/_desktop/profile/portrait',{method:'POST',headers:{'X-Hydra-Token':TOKEN,'Content-Type':f.type||'application/octet-stream'},body:f});
  const d=await r.json();if(!r.ok)throw new Error(d.error||r.status);st.portrait=d.portrait;paint();dirty()}catch(e){$('err').textContent=e.message}};
$('reroll').onclick=async()=>{try{const r=await fetch('/_desktop/profile/reroll',{method:'POST',headers:{'X-Hydra-Token':TOKEN,'Content-Type':'application/json'},body:'{}'});
 const d=await r.json();if(!r.ok)throw new Error(d.error);st.codename=saved.codename=d.codename;paint();dirty()}catch(e){$('err').textContent=e.message}};
$('form').onsubmit=async e=>{e.preventDefault();$('err').textContent='';$('save').disabled=true;
 try{const r=await fetch('/_desktop/profile.json',{method:'POST',headers:{'X-Hydra-Token':TOKEN,'Content-Type':'application/json'},body:snap()});
  const d=await r.json();if(!r.ok)throw new Error(d.error||r.status);
  saved=d;st=JSON.parse(JSON.stringify(d));st.fields.forEach(f=>f.auto=detect(f.value)===f.kind||f.kind==='text');
  try{localStorage.removeItem(KEY)}catch(x){}fill();dirty()}catch(x){$('err').textContent=x.message;dirty()}};
const fill=()=>{$('name').value=st.name;$('handle').value=st.handle;$('bio').value=st.bio;rows();paint()};
fill();dirty();
</script></body></html>
"""

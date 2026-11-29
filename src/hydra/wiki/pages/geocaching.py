"""geocaching.py — Local Geocaching in Settings (Geography): the machine's kept map data (hydra/geo/basemap.py), on or off,
its size cap, and Clear. The section's HTML and the one POST behind it (/geo/geocaching); the setting lives in the
basemap store's basemap.json (`keep`, `cache_cap`), one per machine.
"""
from __future__ import annotations

from html import escape as e

from hydra.geo import basemap

MAX_BODY = 1024


def size(n: int) -> str:
    """A byte count as the section shows it: 312 MB, 1.4 GB."""
    return f"{n / 1024 ** 3:.1f} GB" if n >= 1024 ** 3 else f"{n / 1024 ** 2:.0f} MB"


def section() -> str:
    """The Geography panel of the Settings page, with its script."""
    st = basemap.store().status()
    pressed = lambda on: "true" if on else "false"
    row = lambda name, ctl: f"<div class=setting><div class=lbl><b>{e(name)}</b></div>{ctl}</div>"
    return (
        "<section class=panel id=geocaching><h2>Geography</h2>"
        + row("Local Geocaching",
              "<div class=gc-line><div class=seg role=group aria-label='Local Geocaching'>"
              f"<button type=button data-keep=1 aria-pressed={pressed(st['keep'])}>On</button>"
              f"<button type=button data-keep=0 aria-pressed={pressed(not st['keep'])}>Off</button></div>"
              "<div class=gc-cap><input type=number min=0 step=0.5 name=cap aria-label='Size cap in GB' "
              f"value='{round(st['cache_cap'] / 1024 ** 3, 2):g}'><span>GB</span></div></div>")
        + row("Kept", f"<div class=gc-clear><output aria-label='Kept' style='min-width:4.5rem;font:500 .85rem var(--sans);font-variant-numeric:tabular-nums'>{e(size(st['kept_bytes']))}</output>"
                      "<button type=button class=ask>Clear</button>"
                      "<span class=sure hidden><button type=button class=yes>Clear</button>"
                      "<button type=button class=no>Cancel</button></span></div>")
        + "</section>" + _SCRIPT)


_SCRIPT = """<script>(function(){var s=document.getElementById('geocaching');if(!s)return;
var out=s.querySelector('output'),cap=s.querySelector('input[name=cap]'),ask=s.querySelector('.ask'),sure=s.querySelector('.sure');
function post(b){return fetch('/geo/geocaching',{method:'POST',headers:{'Content-Type':'application/json','X-Hydra-Review':'1'},body:JSON.stringify(b)})
.then(function(r){return r.ok?r.json():null}).catch(function(){return null})}
function show(j){if(!j)return;out.textContent=j.kept;cap.value=j.cap_gb;
[].forEach.call(s.querySelectorAll('[data-keep]'),function(b){b.setAttribute('aria-pressed',String((b.dataset.keep==='1')===j.keep))})}
function close(){sure.hidden=true;ask.hidden=false}
s.querySelectorAll('[data-keep]').forEach(function(b){b.addEventListener('click',function(){post({keep:b.dataset.keep==='1'}).then(show)})});
cap.addEventListener('change',function(){var v=parseFloat(cap.value);if(!(v>=0))return;post({cap_gb:v}).then(show)});
ask.addEventListener('click',function(){ask.hidden=true;sure.hidden=false;sure.querySelector('.no').focus()});
s.querySelector('.no').addEventListener('click',close);
s.querySelector('.yes').addEventListener('click',function(){post({clear:true}).then(function(j){close();show(j)})});
document.addEventListener('keydown',function(ev){if(ev.key==='Escape'&&!sure.hidden)close()})})();</script>"""


def post(data: dict) -> dict:
    """Apply a change ({keep: bool}, {cap_gb: n}, {clear: true}); -> the section's state: keep, cap_gb, kept (as shown)."""
    store = basemap.store()
    if "keep" in data or "cap_gb" in data:
        gb = data.get("cap_gb")
        if gb is not None and (isinstance(gb, bool) or not isinstance(gb, (int, float)) or gb < 0):
            raise ValueError("the cap is a size in GB")
        store.configure(keep=bool(data["keep"]) if "keep" in data else None,
                        cap_bytes=int(gb * 1024 ** 3) if gb is not None else None)
    if data.get("clear") is True:
        store.clear()
    st = store.status()
    return {"keep": st["keep"], "cap_gb": round(st["cache_cap"] / 1024 ** 3, 2), "kept": size(st["kept_bytes"])}

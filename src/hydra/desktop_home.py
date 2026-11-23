"""The desktop's welcome screen: a New project wizard beside the open/recents controls.
Wizard views come from `desktop_new.VIEWS`; themes from `site.THEMES`."""
from __future__ import annotations

import html
import json
from pathlib import Path

from hydra import desktop_look, desktop_new

e = html.escape

def _svg(body: str, size: int = 15, stroke: float = 2) -> str:
    """A Lucide icon (ISC, lucide.dev), inline so it takes the text's colour."""
    return (f"<svg viewBox='0 0 24 24' width='{size}' height='{size}' fill='none' stroke='currentColor' "
            f"stroke-width='{stroke:g}' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>{body}</svg>")


def _fill(body: str, viewbox: str, size: int) -> str:
    """A filled icon (the Wikipedia W is a letterform, not a stroke drawing)."""
    return (f"<svg viewBox='{viewbox}' width='{size}' height='{size}' fill='currentColor' "
            f"aria-hidden='true'>{body}</svg>")


FOLDER = _svg("<path d='M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9"
              "A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z'/>")   # lucide/folder
FOLDER_OPEN = _svg("<path d='m6 14 1.5-2.9A2 2 0 0 1 9.24 10H20a2 2 0 0 1 1.94 2.5l-1.54 6"
                   "a2 2 0 0 1-1.95 1.5H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h3.9a2 2 0 0 1 1.69.9l.81 1.2"
                   "a2 2 0 0 0 1.67.9H18a2 2 0 0 1 2 2v2'/>", 17)          # lucide/folder-open
FILE_ICON = _svg("<path d='M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706"
                 "l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z'/><path d='M14 2v5a1 1 0 0 0 1 1h5'/>", 17)  # lucide/file
FILE_PLUS = _svg("<path d='M4 22h14a2 2 0 0 0 2-2V7l-5-5H6a2 2 0 0 0-2 2v4'/><path d='M14 2v4a2 2 0 0 0 2 2h4"
                 "M3 15h6m-3-3v6'/>", 34, 1.55)                         # lucide/file-plus-2

# the icon washed into a view card's background
WIKIPEDIA_W = ("M640 51.2l-.3 12.2c-28.1.8-45 15.8-55.8 40.3-25 57.8-103.3 240-155.3 358.6H415l-81.9-193.1"
               "c-32.5 63.6-68.3 130-99.2 193.1-.3.3-15 0-15-.3C172 352.3 122.8 243.4 75.8 133.4 64.4 106.7"
               " 26.4 63.4.2 63.7c0-3.1-.3-10-.3-14.2h161.9v13.9c-19.2 1.1-52.8 13.3-43.3 34.2 21.9 49.7"
               " 103.6 240.3 125.6 288.6 15-29.7 57.8-109.2 75.3-142.8-13.9-28.3-58.6-133.9-72.8-160-9.7"
               "-17.8-36.1-19.4-55.8-19.7V49.8l142.5.3v13.1c-19.4.6-38.1 7.8-29.4 26.1 18.9 40 30.6 68.1"
               " 48.1 104.7 5.6-10.8 34.7-69.4 48.1-100.8 8.9-20.6-3.9-28.6-38.6-29.4.3-3.6 0-10.3.3-13.6"
               " 44.4-.3 111.1-.3 123.1-.6v13.6c-22.5.8-45.8 12.8-58.1 31.7l-59.2 122.8c6.4 16.1 63.3 142.8"
               " 69.2 156.7L559.2 91.8c-8.6-23.1-36.4-28.1-47.2-28.3V49.6l127.8 1.1.2.5z")  # FA wikipedia-w, CC BY 4.0
VIEW_ICON = {
    "wiki":      _fill(f"<path d='{WIKIPEDIA_W}'/>", "0 0 640 512", 66),
    "geo":       _fill("<path fill='currentColor' d='M8.904 16.5h3.618q-.021.248-.022.5c0 1.201.457 2.361 1.272 3.488c-.54.959-1.157 1.511-1.772 1.511c-1.197 0-2.4-2.094-3.038-5.204zm-.23-1.5h4.2a5.52 5.52 0 0 1 2.627-2.901v-.098q0-1.03-.076-2h-6.85l-.033.488A26 26 0 0 0 8.674 15M18 11.5a5.48 5.48 0 0 1 3.935 1.658A10.1 10.1 0 0 0 21.802 10h-4.87l.038.657q.022.463.029.934q.488-.09 1.001-.091M3.066 16.501h4.306c.364 2.082.983 3.854 1.792 5.093a10.03 10.03 0 0 1-5.952-4.814zm-.867-6.5h4.87a28 28 0 0 0 .033 4.42l.057.58H2.456a10.05 10.05 0 0 1-.258-5m12.745-7.424l-.108-.17A10.03 10.03 0 0 1 21.373 8.5h-4.59c-.316-2.416-.957-4.492-1.838-5.923m-5.902-.133l.122-.037C8.283 3.757 7.628 5.736 7.28 8.06l-.062.44H2.63a10.03 10.03 0 0 1 6.413-6.057M12 2.002c1.319 0 2.646 2.542 3.214 6.183l.047.315H8.739C9.28 4.691 10.644 2.002 12 2.002M22.5 17a4.5 4.5 0 0 0-9 0c0 1.863 1.42 3.815 4.2 5.9a.5.5 0 0 0 .6 0c2.78-2.085 4.2-4.037 4.2-5.9m-6 0a1.5 1.5 0 1 1 3 0a1.5 1.5 0 0 1-3 0'/>", "0 0 24 24", 64),  # fluent globe-location

    "radial":    _svg("<path fill='none' stroke='currentColor' stroke-linecap='round' stroke-linejoin='round' stroke-width='2' d='M10 19a2 2 0 1 0-4 0a2 2 0 0 0 4 0m8-14a2 2 0 1 0-4 0a2 2 0 0 0 4 0m-8 0a2 2 0 1 0-4 0a2 2 0 0 0 4 0m-4 7a2 2 0 1 0-4 0a2 2 0 0 0 4 0m12 7a2 2 0 1 0-4 0a2 2 0 0 0 4 0m-4-7a2 2 0 1 0-4 0a2 2 0 0 0 4 0m8 0a2 2 0 1 0-4 0a2 2 0 0 0 4 0M6 12h4m4 0h4m-3-5l-2 3M9 7l2 3m0 4l-2 3m4-3l2 3'/>", 64),  # tabler topology-star-3
    "org":       _svg("<rect x='16' y='16' width='6' height='6' rx='1'/><rect x='2' y='16' width='6' height='6' rx='1'/>"
                      "<rect x='9' y='2' width='6' height='6' rx='1'/><path d='M5 16v-3a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1v3'/>"
                      "<path d='M12 12V8'/>", 64),  # lucide network
    "messaging": _fill("<path fill='currentColor' d='M21 7.511a3.25 3.25 0 0 1 1.5 2.739v6c0 2.9-2.35 5.25-5.25 5.25h-9A3.25 3.25 0 0 1 5.511 20H17.25A3.75 3.75 0 0 0 21 16.25zm-1 .599v7.64a3.25 3.25 0 0 1-3.066 3.245L16.75 19H5.25a3.25 3.25 0 0 1-3.245-3.066L2 15.75V8.11l8.65 4.554a.75.75 0 0 0 .7 0zM5.25 4h11.5a3.25 3.25 0 0 1 3.155 2.466L11 11.153L2.095 6.466a3.25 3.25 0 0 1 2.966-2.46z'/>", "0 0 24 24", 64),  # fluent mail-multiple
    "agentic":   _svg("<path d='M12 8V4H8'/><rect width='16' height='12' x='4' y='8' rx='2'/><path d='M2 14h2m16 0h2m-7-1v2m-6-2v2'/>", 64),  # lucide bot
    "blank":     _svg("<rect width='18' height='18' x='3' y='3' rx='2'/>", 64),  # lucide square
}


def _recent_entries(recent: list[str]) -> str:
    entries = []
    for path in recent:
        available = Path(path).is_file() if path.lower().endswith(".hydra") else Path(path).is_dir()
        label = html.escape(Path(path).stem if path.lower().endswith(".hydra") else Path(path).name)
        entries.append(f"""<li><button class="recent" data-path="{html.escape(path, quote=True)}"
            title="{html.escape(path, quote=True)}"{' disabled' if not available else ''}>{FOLDER}
            <span class="recent-name">{label}</span>{'<i class=missing>Not found</i>' if not available else ''}</button></li>""")
    return "".join(entries)


def _view_cards() -> str:
    cards = []
    for key, v in desktop_new.VIEWS.items():
        checked = " checked" if key == "wiki" else ""
        flow = " flow" if v.get("flow") else ""
        cards.append(f"""<label class="vcard{flow}"><input type="radio" name="view" value="{key}"{checked}>
            {VIEW_ICON[key]}<b>{e(v['label'])}</b></label>""")
    return "".join(cards)


def _theme_cards() -> str:
    from hydra.wiki import site
    cards = []
    for name, t in site.THEMES.items():
        dots = "".join(f"<i style='background:{e(c)}'></i>"
                       for c in (t["bg"], t["head"], t["link"], t["warnline"]))
        checked = " checked" if name == site.DEFAULT_THEME else ""
        cards.append(f"""<label class="tcard"><input type="radio" name="theme" value="{name}"{checked}>
            <span class="sw">{dots}</span><b>{e(name)}</b></label>""")
    return "".join(cards)


def render_home(recent: list[str], current: Path | None, token: str, start: str = "/", auto_open: str | None = None,
                look: dict | None = None) -> str:
    active = (f'<a class="current" href="{html.escape(start, quote=True)}">Return to {html.escape(current.stem if current.is_file() else current.name)}</a>'
              if current else "")
    entries = _recent_entries(recent)
    look = look or desktop_look.DEFAULT
    return f"""<!doctype html>
<html lang="en" data-mode="{look['mode']}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Archives · Hydra</title>
<style>
:root{{--paper:#f6ede7;--bg:var(--paper);--ink:#22201d;--quiet:#74675f;--muted:var(--quiet);--line:#e6d2c6;--accent:#1b5e52;--panel:#fffaf7;--danger:#a83e25;--glow:#d9b6a04a;--radius:12px;--soft:color-mix(in srgb,var(--paper) 60%,var(--panel));--tint:color-mix(in srgb,var(--accent) 8%,var(--panel));--tint-strong:color-mix(in srgb,var(--accent) 14%,var(--panel));--hi:inset 0 1px 0 rgba(255,255,255,.75);--card-shadow:0 1px 2px rgba(34,32,29,.045),0 12px 30px -14px rgba(52,32,18,.1);--ctl-shadow:0 1px 2px rgba(34,32,29,.05),var(--hi);--ring-sw:inset 0 0 0 1px rgba(34,32,29,.16);--serif:Georgia,serif;--sans:system-ui,-apple-system,'Segoe UI',sans-serif;color-scheme:light}}
@media(prefers-color-scheme:dark){{:root:not([data-mode=light]){{--paper:#141618;--ink:#ece8e3;--quiet:#9a9fa3;--line:#2c3135;--accent:#84c7bb;--panel:#1a1d20;--danger:#e07a63;--glow:rgba(132,199,187,.07);--hi:inset 0 1px 0 rgba(255,255,255,.05);--card-shadow:0 1px 2px rgba(0,0,0,.38),0 14px 32px -12px rgba(0,0,0,.54);--ctl-shadow:0 1px 2px rgba(0,0,0,.26),var(--hi);--ring-sw:inset 0 0 0 1px rgba(255,255,255,.2);color-scheme:dark}}}}
:root[data-mode=dark]{{--paper:#141618;--ink:#ece8e3;--quiet:#9a9fa3;--line:#2c3135;--accent:#84c7bb;--panel:#1a1d20;--danger:#e07a63;--glow:rgba(132,199,187,.07);--hi:inset 0 1px 0 rgba(255,255,255,.05);--card-shadow:0 1px 2px rgba(0,0,0,.38),0 14px 32px -12px rgba(0,0,0,.54);--ctl-shadow:0 1px 2px rgba(0,0,0,.26),var(--hi);--ring-sw:inset 0 0 0 1px rgba(255,255,255,.2);color-scheme:dark}}
*{{box-sizing:border-box}}
body{{min-height:100dvh;margin:0;background:radial-gradient(circle at 85% 0%,var(--glow),transparent 42%),var(--paper);color:var(--ink);font:16px/1.5 var(--sans);-webkit-font-smoothing:antialiased;scrollbar-width:thin;scrollbar-color:color-mix(in srgb,var(--quiet) 36%,transparent) transparent}}
#welcome{{grid-column:1/-1;align-self:stretch;display:flex;flex-direction:column;gap:.75rem;width:100%;max-width:none;margin:0;padding:0}}
html[data-hydra-desktop] body:has(#welcome){{grid-template-rows:var(--windowbar-row) 1fr;padding-bottom:0}}
html[data-hydra-desktop] #welcome{{min-height:calc(100dvh - var(--windowbar-height));padding-bottom:var(--frame-gap)}}
@media(max-width:63.99rem){{html[data-hydra-desktop] #welcome{{margin-top:var(--frame-gap)}}}}
html:not([data-hydra-desktop]) #welcome{{min-height:100dvh;padding:1rem}}
.actions{{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:.75rem}}
@media(max-width:960px){{.actions{{grid-template-columns:repeat(4,minmax(0,1fr))}}}}
@media(max-width:640px){{.actions{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
#newproj{{display:grid;place-items:center;min-height:6.5rem;padding:1rem;border:1px solid color-mix(in srgb,var(--line) 88%,transparent);border-radius:var(--radius);background:transparent;color:color-mix(in srgb,var(--ink) 68%,var(--quiet));transition:border-color .16s ease,background-color .16s ease,color .16s ease,box-shadow .16s ease,transform .12s ease}}
#newproj svg{{flex:none;transition:transform .16s ease,color .16s ease}}
#newproj:hover{{border-color:color-mix(in srgb,var(--accent) 55%,var(--line));background:color-mix(in srgb,var(--accent) 4%,transparent);color:var(--accent)}}
#newproj:hover svg{{transform:scale(1.05)}}
#newproj:active{{transform:translateY(.5px)}}
#newproj.on{{border-color:var(--accent);background:color-mix(in srgb,var(--accent) 5%,transparent);box-shadow:0 0 0 1px var(--accent);color:var(--accent)}}
.lane{{border:1px solid var(--line);border-radius:var(--radius);background:var(--panel);box-shadow:var(--card-shadow),var(--hi);padding:1.3rem 1.4rem 1.5rem}}
#recent{{margin-top:auto}}
.lane h1{{font:400 1.45rem/1.2 var(--serif);letter-spacing:-.015em;margin:0 0 .9rem}}
button{{font:inherit;cursor:pointer}}
button:focus-visible,a:focus-visible{{outline:2px solid var(--accent);outline-offset:2px}}
.rhead{{display:flex;align-items:center;justify-content:space-between;gap:.75rem;margin-bottom:.6rem}}
.rhead:not(:has(+.dirs)){{margin-bottom:0}}
.rhead h1{{margin:0}}
.current{{display:inline-flex;align-items:center;padding:.34rem .68rem;border-radius:7px;font-size:.84rem;font-weight:500;color:var(--accent);text-decoration:none;border:1px solid transparent;transition:background-color .15s ease,border-color .15s ease}}
.current:hover{{background:var(--tint);border-color:color-mix(in srgb,var(--accent) 24%,transparent);text-decoration:none}}
.ropen{{display:flex;align-items:center;gap:.45rem}}
.tb{{display:grid;place-items:center;width:2.1rem;height:2.1rem;padding:0;border:1px solid color-mix(in srgb,var(--ink) 7%,var(--line));border-radius:8px;background:var(--soft);color:var(--quiet);box-shadow:var(--ctl-shadow);transition:border-color .15s ease,background-color .15s ease,color .15s ease,transform .1s ease}}
.tb:hover,.tb.on{{border-color:color-mix(in srgb,var(--accent) 55%,var(--line));background:var(--tint);color:var(--accent)}}
.tb:active{{transform:translateY(.5px)}}
#error{{color:var(--danger);background:color-mix(in srgb,var(--danger) 8%,var(--panel));border:1px solid color-mix(in srgb,var(--danger) 28%,var(--line));border-radius:8px;padding:.55rem .8rem;font-size:.88rem;margin:.85rem 0 0}}#error:empty{{display:none}}
#created{{color:var(--accent);background:var(--tint);border:1px solid color-mix(in srgb,var(--accent) 28%,var(--line));border-radius:8px;padding:.55rem .8rem;font-size:.88rem;margin:.85rem 0 0}}#created:empty{{display:none}}
h2{{font:400 1.3rem/1.3 var(--serif);margin:0 0 .5rem}}
ul{{list-style:none;padding:0;margin:0}}
.dirs{{display:grid;gap:2px}}
.dirs li+li{{border-top:1px solid color-mix(in srgb,var(--line) 45%,transparent);padding-top:2px}}
.dirs .recent{{display:flex;align-items:center;gap:.62rem;width:calc(100% + .9rem);margin-inline:-.45rem;padding:.52rem .55rem;text-align:left;background:transparent;border:1px solid transparent;border-radius:8px;color:var(--ink);font:inherit;cursor:pointer;transition:background-color .14s ease,border-color .14s ease,color .14s ease}}
.dirs .recent svg{{flex:none;color:color-mix(in srgb,var(--accent) 45%,var(--quiet));transition:color .14s ease}}
.dirs .recent:disabled svg{{color:var(--quiet)}}
.dirs .recent:hover:not(:disabled){{background:var(--tint);border-color:color-mix(in srgb,var(--accent) 20%,transparent);color:var(--accent)}}
.dirs .recent:hover:not(:disabled) svg{{color:var(--accent)}}
.dirs .recent:active:not(:disabled){{background:var(--tint-strong)}}
.dirs .recent:disabled{{opacity:.56;cursor:default}}
.recent-name{{font-weight:580;font-size:.92rem;letter-spacing:-.005em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.missing{{color:var(--quiet);font-size:.72rem;font-style:normal;margin-left:auto;padding:.1rem .48rem;border-radius:99px;background:var(--soft);border:1px solid var(--line)}}
/* the wizard */
#wizard{{background:color-mix(in srgb,var(--paper) 28%,var(--panel));animation:unfold .14s ease-out}}
.steps{{display:flex;gap:.4rem;margin:0 0 1.15rem;padding:0}}
.steps i{{flex:1;height:3.5px;border-radius:99px;background:color-mix(in srgb,var(--line) 88%,var(--ink));transition:background-color .2s ease}}
.steps i.on{{background:var(--accent)}}
.step h2{{font:600 .73rem/1.2 var(--sans);letter-spacing:.085em;text-transform:uppercase;color:var(--quiet);margin:.1rem 0 .8rem}}
.step .note{{color:var(--quiet);font-size:.84rem;margin:.6rem 0 0}}
.vcards{{display:grid;grid-template-columns:1fr 1fr;gap:.7rem}}
.vcard:last-child:nth-child(odd){{grid-column:1/-1}}
.vcards:has(input[value="agentic"]:checked) .vcard:not(.flow),
.vcards:has(input[value="blank"]:checked) .vcard:not(.flow){{opacity:.35}}
.vcard,.tcard{{position:relative;display:flex;flex-direction:column;gap:.2rem;padding:.75rem .85rem;border:1px solid var(--line);border-radius:9px;background:var(--panel);box-shadow:var(--ctl-shadow);cursor:pointer;transition:border-color .15s ease,background-color .15s ease,box-shadow .15s ease,opacity .15s ease}}
.vcard:hover,.tcard:hover{{border-color:color-mix(in srgb,var(--accent) 48%,var(--line));background:color-mix(in srgb,var(--accent) 4%,var(--panel))}}
.vcard input,.tcard input{{position:absolute;opacity:0;pointer-events:none}}
.vcard:has(input:checked),.tcard:has(input:checked){{border-color:var(--accent);background:var(--tint);box-shadow:0 0 0 1px var(--accent),0 3px 10px -3px color-mix(in srgb,var(--accent) 22%,transparent)}}
.vcard:has(input:focus-visible),.tcard:has(input:focus-visible){{outline:2px solid var(--accent);outline-offset:2px}}
.vcard{{min-height:5.4rem;overflow:hidden}}
.vcard>svg{{position:absolute;left:.5rem;top:.55rem;width:3.5rem;height:3.5rem;color:var(--ink);opacity:.12;pointer-events:none;transition:color .15s ease,opacity .15s ease}}
.vcard:hover>svg{{opacity:.18}}
.vcard:has(input:checked)>svg{{color:var(--accent);opacity:.3}}
.vcard b{{position:absolute;right:.9rem;top:50%;transform:translateY(-50%);font-size:.94rem;font-weight:600;letter-spacing:-.005em;transition:color .15s ease}}
.vcard:has(input:checked) b{{color:var(--accent)}}
.frow{{display:flex;gap:.6rem;margin-top:.6rem}}
.frow input{{flex:1;min-width:0;padding:.62rem .82rem;background:var(--panel);color:var(--ink);border:1px solid var(--line);border-radius:8px;font:inherit;font-size:.93rem;outline:none;box-shadow:inset 0 1px 2px rgba(0,0,0,.03);transition:border-color .15s ease,box-shadow .15s ease}}
.frow input:focus{{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 15%,transparent)}}
.frow button,.wizbar button{{padding:.56rem 1.02rem;background:var(--panel);color:var(--ink);border:1px solid color-mix(in srgb,var(--ink) 7%,var(--line));border-radius:8px;font-size:.9rem;font-weight:550;box-shadow:var(--ctl-shadow);transition:border-color .15s ease,background-color .15s ease,color .15s ease,transform .1s ease,opacity .15s ease}}
.frow button:hover,.wizbar button:hover:not(:disabled){{border-color:color-mix(in srgb,var(--accent) 55%,var(--line));background:var(--tint);color:var(--accent)}}
.frow button:active,.wizbar button:active:not(:disabled){{transform:translateY(.5px)}}
label.fl{{display:block;font-size:.78rem;font-weight:550;letter-spacing:.02em;color:var(--quiet);margin:.85rem 0 .3rem}}
#pname{{width:100%;padding:.15rem 0 .45rem;background:none;border:0;border-bottom:1px solid var(--line);border-radius:0;color:var(--ink);font:normal 1.7rem/1.25 var(--serif);letter-spacing:-.01em;outline:none;box-shadow:0 1px 0 0 transparent;transition:border-color .15s ease,box-shadow .15s ease}}
#pname:focus{{border-bottom-color:var(--accent);box-shadow:0 1px 0 0 var(--accent)}}
#pname::placeholder{{color:var(--quiet);opacity:.5}}
.docs{{display:flex;flex-wrap:wrap;gap:.4rem;margin:.7rem 0}}
.docs span{{display:inline-flex;align-items:center;gap:.35rem;background:var(--panel);border:1px solid var(--line);border-radius:99px;padding:.22rem .35rem .22rem .75rem;font-size:.81rem;font-weight:500;box-shadow:0 1px 2px rgba(0,0,0,.03)}}
.docs span button{{display:grid;place-items:center;width:1.25rem;height:1.25rem;border:0;border-radius:50%;background:none;color:var(--quiet);padding:0;font-size:.95rem;line-height:1;transition:background-color .12s ease,color .12s ease}}
.docs span button:hover{{background:color-mix(in srgb,var(--danger) 12%,transparent);color:var(--danger)}}
.tcards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(7.4rem,1fr));gap:.6rem}}
.tcard{{flex-direction:row;align-items:center;gap:.55rem}}
.tcard b{{font-size:.88rem;font-weight:580;text-transform:capitalize}}
.tcard:has(input:checked) b{{color:var(--accent)}}
.tcard .sw{{display:inline-flex;gap:3px;padding:3px 5px;border-radius:99px;background:var(--soft);border:1px solid color-mix(in srgb,var(--line) 75%,transparent)}}
.tcard .sw i{{width:12px;height:12px;border-radius:50%;box-shadow:var(--ring-sw)}}
.wizbar{{display:flex;align-items:center;gap:.6rem;margin-top:1.35rem;padding-top:1rem;border-top:1px solid color-mix(in srgb,var(--line) 65%,transparent)}}
.wizbar .grow{{flex:1}}
.wizbar button:disabled{{opacity:.42;box-shadow:none;cursor:default}}
#wnext{{background:var(--tint);color:var(--accent);border-color:color-mix(in srgb,var(--accent) 38%,var(--line))}}
#wnext:hover{{background:var(--tint-strong);border-color:var(--accent);color:var(--accent)}}
#wcreate{{background:var(--accent);color:var(--panel);border-color:var(--accent);box-shadow:0 1px 2px rgba(0,0,0,.12),inset 0 1px 0 rgba(255,255,255,.18)}}
#wcreate:hover{{background:color-mix(in srgb,var(--accent) 88%,var(--ink));border-color:color-mix(in srgb,var(--accent) 88%,var(--ink));color:var(--panel)}}
/* the loading overlay */
#loading{{position:fixed;inset:0;z-index:2147483500;display:grid;place-items:center;background:radial-gradient(circle at 85% 0%,var(--glow),transparent 42%),var(--paper);text-align:center;padding:2rem;animation:appear .2s ease-out}}
#loading[hidden]{{display:none}}
.loader-content{{width:100%}}
.loader-ring{{display:grid;place-items:center;margin:0 auto 2rem}}
.loader-mark{{display:grid;place-items:center;width:38px;height:38px;border:1px solid var(--line);border-radius:10px;background:var(--panel);color:var(--accent);box-shadow:var(--ctl-shadow);font:600 25px/1 var(--serif)}}
#loading h2{{font:normal clamp(2rem,5vw,3rem)/1.1 var(--serif);letter-spacing:-.03em;margin:0 0 .6rem}}
#loading p{{margin:.4rem 0;color:var(--quiet)}}
#loading-percent{{font-variant-numeric:tabular-nums;font-size:.84rem}}
.loader-bar{{display:grid;grid-template-columns:1fr minmax(6rem,16rem) 1fr;align-items:center;gap:.8rem;width:min(44rem,94vw);margin:1.2rem auto .4rem;color:var(--quiet);font-size:.84rem}}
.loader-track{{flex:1;height:8px;border-radius:4px;background:var(--line);overflow:hidden}}
.loader-fill{{display:block;height:100%;width:0;background:var(--accent);border-radius:4px;transition:width .2s linear}}
#loading-stage{{white-space:nowrap;text-align:right}}
#loading-percent{{text-align:left}}
#loading .loading-name{{color:var(--ink);font-size:.9rem;overflow-wrap:anywhere}}
@keyframes appear{{from{{opacity:0}}to{{opacity:1}}}}
@keyframes unfold{{from{{opacity:0;transform:translateY(-4px)}}to{{opacity:1;transform:none}}}}
@media(prefers-reduced-motion:reduce){{#loading,#wizard,.loader-fill{{transition:none}}*{{transition-duration:0s!important}}}}
@media(max-width:600px){{.frow{{flex-direction:column}}}}
{desktop_look.css(look)}</style></head><body>
<main id="welcome">
<section class="actions" aria-label="Actions">
<button id="newproj" type="button" aria-label="New project" title="New project" aria-expanded="false" aria-controls="wizard">{FILE_PLUS}</button>
</section>
<section class="lane" id="wizard" hidden>
<h1>New project</h1>
<ol class="steps" id="steps"><i class="on"></i><i></i><i></i><i></i><i></i></ol>
<div class="step" data-step="0">
<h2>New project</h2>
<label class="fl" for="pname">Name</label>
<input id="pname" type="text" placeholder="Family papers" autocomplete="off">
</div>
<div class="step" data-step="1" hidden>
<h2>View</h2>
<div class="vcards">{_view_cards()}</div>
</div>
<div class="step" data-step="2" hidden>
<h2>Folder</h2>
<label class="fl" for="pfolder">Folder (new or empty)</label>
<div class="frow"><input id="pfolder" type="text"><button id="browse" type="button">Browse…</button></div>
</div>
<div class="step" data-step="3" hidden>
<h2>Sources</h2>
<div class="frow"><button id="adddocs" type="button">Add documents…</button></div>
<div class="docs" id="docs"></div>
<p class="note">Optional.</p>
</div>
<div class="step" data-step="4" hidden>
<h2>Theme</h2>
<div class="tcards">{_theme_cards()}</div>
</div>
<div class="wizbar"><button id="wback" type="button" disabled>Back</button><span class="grow"></span>
<button id="wnext" type="button">Next</button><button id="wcreate" type="button" hidden>Create project</button></div>
<p id="created" role="status"></p>
</section>
<section class="lane" id="recent">
<div class="rhead"><h1>Recent</h1>
<div class="ropen">{active}
<button id="pack" class="tb" type="button" aria-label="Open .hydra file" title="Open .hydra file">{FILE_ICON}</button>
<button id="folder" class="tb" type="button" aria-label="Open archive folder" title="Open archive folder">{FOLDER_OPEN}</button></div></div>
{f'<ul class="dirs">{entries}</ul>' if entries else ''}
<p id="error" role="alert"></p>
</section>
</main>
<div id="loading" role="status" aria-live="polite" hidden>
<div class="loader-content"><div id="loader-ring" class="loader-ring" aria-hidden="true"><span class="loader-mark"><svg viewBox="0 0 512 512" width="24" height="24" fill="currentColor" aria-hidden="true"><path d="M319.61 20.654c13.145 33.114 13.144 33.115-5.46 63.5 33.114-13.145 33.116-13.146 63.5 5.457-13.145-33.114-13.146-33.113 5.457-63.498-33.114 13.146-33.113 13.145-63.498-5.459zM113.024 38.021c-11.808 21.04-11.808 21.04-35.724 24.217 21.04 11.809 21.04 11.808 24.217 35.725 11.808-21.04 11.808-21.04 35.724-24.217-21.04-11.808-21.04-11.808-24.217-35.725zm76.55 56.184c-.952 50.588-.95 50.588-41.991 80.18 50.587.95 50.588.95 80.18 41.99.95-50.588.95-50.588 41.99-80.18-50.588-.95-50.588-.95-80.18-41.99zm191.177 55.885c-.046 24.127-.048 24.125-19.377 38.564 24.127.047 24.127.046 38.566 19.375.047-24.126.046-24.125 19.375-38.564-24.126-.047-24.125-.046-38.564-19.375zm-184.086 83.88c-1.191.024-2.36.07-3.492.134-18.591 1.064-41.868 8.416-77.445 22.556L76.012 433.582c78.487-20.734 132.97-21.909 170.99-4.615V247.71c-18.076-8.813-31.79-13.399-46.707-13.737a91.166 91.166 0 0 0-3.629-.002zm122.686 11.42c-2.916-.026-5.81.011-8.514.098-12.81.417-27.638 2.215-45.84 4.522V427.145c43.565-7.825 106.85-4.2 171.244 7.566l-39.78-177.197c-35.904-8.37-56.589-11.91-77.11-12.123zm2.289 16.95c18.889.204 36.852 2.768 53.707 5.02l4.437 16.523c-23.78-3.75-65.966-4.906-92.467-.98l-.636-17.805c11.959-2.154 23.625-2.88 34.959-2.758zm-250.483 4.658l-10.617 46.004h24.094l10.326-46.004H71.158zm345.881 0l39.742 177.031 2.239 9.973 22.591-.152-40.855-186.852h-23.717zm-78.857 57.82c16.993.026 33.67.791 49.146 2.223l3.524 17.174c-32.645-3.08-72.58-2.889-102.995 0l-.709-17.174c16.733-1.533 34.04-2.248 51.034-2.223zm-281.793 6.18l-6.924 30.004h24.394l6.735-30.004H56.389zm274.418 27.244c4.656.021 9.487.085 14.716.203l2.555 17.498c-19.97-.471-47.115.56-59.728 1.05l-.7-17.985c16.803-.493 29.189-.828 43.157-.766zm41.476.447c8.268.042 16.697.334 24.121.069l2.58 17.74c-8.653-.312-24.87-.83-32.064-.502l-2.807-17.234a257.25 257.25 0 0 1 8.17-.073zm-326.97 20.309l-17.985 77.928 25.035-.17 17.455-77.758H45.313zm303.164 11.848c19.608-.01 38.66.774 56.449 2.572l2.996 20.787c-34.305-4.244-85.755-7.697-119.1-3.244l-.14-17.922c20.02-1.379 40.186-2.183 59.795-2.193zm-166.606 44.05c-30.112.09-67.916 6.25-115.408 19.76l-7.22 2.053 187.759-1.27v-6.347c-16.236-9.206-37.42-14.278-65.13-14.196zm134.41 6.174c-19.63.067-37.112 1.439-51.283 4.182v10.064l177.594-1.203c-44.322-8.634-89.137-13.17-126.31-13.043zM26 475v18h460v-18H26z"/></svg></span></div>
<h2 id="loading-title">Opening archive</h2>
<div class="loader-bar"><span id="loading-stage"></span><span class="loader-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0"><span id="loading-fill" class="loader-fill"></span></span><span id="loading-percent">0%</span></div>
<p id="loading-name" class="loading-name"></p></div></div>
<script>
const token={json.dumps(token)};
const error=document.getElementById('error');
const welcome=document.getElementById('welcome');
const loading=document.getElementById('loading');
const ring=document.getElementById('loader-ring');
const percent=document.getElementById('loading-percent');
let opening=false;
let selecting=false;
async function request(action,data) {{
    const response=await fetch('/_desktop/'+action,{{method:'POST',headers:{{'Content-Type':'application/json','X-Hydra-Token':token}},body:JSON.stringify(data)}});
    const result=await response.json();
    if (!response.ok) throw result;
    return result;
}}
let shown=0;
function setLoadingProgress({{stage,fraction}}) {{
    if (typeof stage==='string') document.getElementById('loading-stage').textContent=stage;
    if (typeof fraction==='number' && Number.isFinite(fraction)) shown=Math.max(shown,Math.min(1,Math.max(0,fraction)));
    const pct=Math.round(shown*100);
    document.getElementById('loading-fill').style.width=pct+'%';
    document.querySelector('.loader-track').setAttribute('aria-valuenow',pct);
    percent.textContent=pct+'%';
}}
function showLoading(path,build) {{
    document.getElementById('loading-title').textContent=build?'Building archive':'Opening archive';
    shown=0;
    setLoadingProgress({{stage:build?'Preparing to build':'Preparing',fraction:0}});
    document.getElementById('loading-name').textContent=path.replaceAll(String.fromCharCode(92),'/').split('/').pop();
    welcome.inert=true;
    welcome.setAttribute('aria-busy','true');
    loading.hidden=false;
    return performance.now();
}}
function hideLoading() {{
    loading.hidden=true;
    welcome.inert=false;
    welcome.removeAttribute('aria-busy');
}}
async function openArchive(path,rebuild=false) {{
    if (!path || opening) return;
    opening=true;
    error.textContent='';
    async function attempt(build) {{
        const started=showLoading(path,build);
        let watching=true;
        let timer;
        async function poll() {{
            try {{
                const response=await fetch('/_desktop/progress',{{headers:{{'X-Hydra-Token':token}},cache:'no-store'}});
                if (response.ok) {{
                    const status=await response.json();
                    if (watching) setLoadingProgress(status);
                }}
            }} catch (error) {{ /* Opening can finish even if a status poll fails. */ }}
            if (watching) timer=setTimeout(poll,250);
        }}
        timer=setTimeout(poll,100);
        try {{
            const opened=await request('open',{{path,build}});
            watching=false;
            clearTimeout(timer);
            setLoadingProgress({{stage:'Ready',fraction:1}});
            await new Promise(resolve=>setTimeout(resolve,Math.max(0,300-(performance.now()-started))));
            location.assign(opened.start||'/');
        }} finally {{
            watching=false;
            clearTimeout(timer);
        }}
    }}
    try {{
        await attempt(rebuild);
    }} catch (result) {{
        hideLoading();
        if (result.requires_build) {{
            if (confirm(result.error+' This will update files in the selected folder.')) {{
                try {{ await attempt(true); }}
                catch (failure) {{ hideLoading(); error.textContent=failure.error||String(failure); }}
            }}
        }} else error.textContent=result.error||String(result);
    }} finally {{
        opening=false;
    }}
}}
const wizlane=document.getElementById('wizard');
const newbtn=document.getElementById('newproj');
newbtn.onclick=()=>{{
    wizlane.hidden=!wizlane.hidden;
    newbtn.classList.toggle('on',!wizlane.hidden);
    newbtn.setAttribute('aria-expanded',String(!wizlane.hidden));
    if (!wizlane.hidden) document.getElementById('pname').focus();
}};
for (const kind of ['pack','folder']) {{
    document.getElementById(kind).onclick=async () => {{
        if (selecting || opening) return;
        selecting=true;
        try {{
            const chosen=await request('pick',{{kind:kind==='pack'?'file':'folder'}});
            await openArchive(chosen.path);
        }} catch (failure) {{ error.textContent=failure.error||String(failure); }}
        finally {{ selecting=false; }}
    }};
}}
document.querySelectorAll('.recent').forEach(button=>button.onclick=()=>openArchive(button.dataset.path));
{{const want=new URLSearchParams(location.search).get('pick');   /* the window bar's Archives menu: open a file or a folder here, with this page's picker and load bar */
if (want==='file'||want==='folder') {{ history.replaceState(null,'','/_desktop/'); document.getElementById(want==='file'?'pack':'folder').click(); }}}}

/* ---- the new-project wizard ---- */
const stepsEls=[...document.querySelectorAll('.step')];
const dots=[...document.querySelectorAll('#steps i')];
const wback=document.getElementById('wback'), wnext=document.getElementById('wnext'), wcreate=document.getElementById('wcreate');
const created=document.getElementById('created');
const wiz={{step:0,sources:[]}};
function picked(name){{const el=document.querySelector(`input[name=${{name}}]:checked`);return el?el.value:''}}
function showStep(i) {{
    wiz.step=i;
    stepsEls.forEach((s,j)=>s.hidden=j!==i);
    dots.forEach((d,j)=>d.classList.toggle('on',j<=i));
    wback.disabled=i===0;
    wnext.hidden=i===stepsEls.length-1;
    wcreate.hidden=i!==stepsEls.length-1;
}}
function drawDocs() {{
    const box=document.getElementById('docs');
    box.innerHTML='';
    wiz.sources.forEach((p,i)=>{{
        const chip=document.createElement('span');
        chip.append(p.replaceAll(String.fromCharCode(92),'/').split('/').pop());
        const x=document.createElement('button');
        x.type='button';x.textContent='×';x.title='Remove';
        x.onclick=()=>{{wiz.sources.splice(i,1);drawDocs()}};
        chip.append(x);box.append(chip);
    }});
}}
wnext.onclick=()=>{{
    created.textContent='';
    if (wiz.step===2 && !document.getElementById('pfolder').value.trim()) {{created.textContent='Choose a folder for the project.';return}}
    showStep(wiz.step+1);
}};
wback.onclick=()=>showStep(Math.max(0,wiz.step-1));
document.getElementById('browse').onclick=async()=>{{
    if (selecting) return; selecting=true;
    try {{
        const chosen=await request('pick',{{kind:'newfolder'}});
        if (chosen.path) {{
            const f=document.getElementById('pfolder');
            const name=document.getElementById('pname').value.trim();
            f.value=(chosen.path.endsWith('/')||chosen.path.endsWith('\\\\'))&&name?chosen.path+name
                  :chosen.path.replace(/[\\\\/]+$/,'')+(name?'/'+name:'');
        }}
    }} catch (failure) {{ created.textContent=failure.error||String(failure); }}
    finally {{ selecting=false; }}
}};
document.getElementById('adddocs').onclick=async()=>{{
    if (selecting) return; selecting=true;
    try {{
        const chosen=await request('pick',{{kind:'documents'}});
        for (const p of chosen.paths||[]) if (!wiz.sources.includes(p)) wiz.sources.push(p);
        drawDocs();
    }} catch (failure) {{ created.textContent=failure.error||String(failure); }}
    finally {{ selecting=false; }}
}};
wcreate.onclick=async()=>{{
    if (opening) return;
    opening=true;created.textContent='';
    const path=document.getElementById('pfolder').value.trim();
    const name=document.getElementById('pname').value.trim()
        || path.replaceAll(String.fromCharCode(92),'/').replace(/[/]+$/,'').split('/').pop();
    const started=showLoading(path,false);
    document.getElementById('loading-title').textContent='Creating project';
    try {{
        const result=await request('new',{{path,name,view:picked('view'),theme:picked('theme'),sources:wiz.sources}});
        if (result.empty) {{
            hideLoading();
            created.textContent='Created. Add sources, then open it from Recent archives.';
            setTimeout(()=>location.reload(),1600);
            return;
        }}
        setLoadingProgress({{stage:'Ready',fraction:1}});
        await new Promise(resolve=>setTimeout(resolve,Math.max(0,300-(performance.now()-started))));
        location.assign(result.start||'/');
    }} catch (failure) {{
        hideLoading();
        created.textContent=failure.error||String(failure);
    }} finally {{
        opening=false;
    }}
}};
showStep(0);
{('openArchive('+json.dumps(auto_open).replace('</','<'+chr(92)+'/')+',true);') if auto_open else ''}
</script></body></html>"""

"""B137: the owner's Zotero and Calibre as this wiki sees them: Settings, Connections gets one row each (status, address, Test), and
Documents asks which library item a source is. All reading is scribble-zero's `libraries` (one definition, shared with Apollo);
read only, this computer only."""
from __future__ import annotations

from html import escape as e

try:
    from scribble_zero import libraries as lib
except ImportError:                                  # scribble-zero is not installed beside Hydra: no library rows, no matches
    lib = None

NAMES = {"zotero": "Zotero", "calibre": "Calibre"}
INDEX = lib.LibraryIndex() if lib else None


def status(app: str = "") -> dict:
    """{zotero: {...}, calibre: {...}} (or the one named): ok, state, status, address, and for Calibre the library folder."""
    if lib is None:
        return {}
    got = lib.detect()
    return {app: got[app]} if app in got else got


def _meta(s: dict) -> str:
    return s.get("library") or s.get("address") or ""


def rows() -> str:
    """The Libraries rows for the Connections cell, in its own row style: name and address, then the status and Test."""
    return "".join(
        f"<div class=setting><div class=lbl><b>{NAMES[k]}</b><span class=meta>{e(_meta(s))}</span></div>"
        f"<div class='conn libs' data-lib='{k}'><output></output><button type=button class=test>Test</button></div></div>"
        for k, s in (lib.detect(fetch=lambda *a, **k: (0, b"")) if lib else {}).items())   # no probe while the page draws: the script asks right after (a closed port cost ~2 s each on Windows)


SCRIPT = ("<script>(function(){[].forEach.call(document.querySelectorAll('.libs'),function(f){var out=f.querySelector('output');var t=f.querySelector('.test');setTimeout(function(){t.click()},0);"
          "f.querySelector('.test').addEventListener('click',function(){out.textContent='Testing';"
          "fetch('/settings/libraries?app='+f.dataset.lib,{headers:{'X-Hydra-Review':'1'}}).then(function(r){return r.ok?r.json():null})"
          ".then(function(j){var s=j&&j[f.dataset.lib];out.textContent=s?s.status:'Not reachable'}).catch(function(){out.textContent='Not reachable'})})})})();</script>")


def find(d: dict, authors: "list | None" = None, identifiers: "list | None" = None) -> "dict | None":
    """The library item a kept source is ({app, key, href}), by DOI or ISBN in its identifiers, else title and author; None when
    nothing (or no library running) says so."""
    if INDEX is None:
        return None
    doi = isbn = ""
    for v in identifiers or []:
        k, _, val = str(v).partition(":")
        doi = doi or (val if k.lower() == "doi" else "")
        isbn = isbn or (val if k.lower() == "isbn" else "")
    hit = INDEX.find(d.get("title") or "", authors, doi, isbn)
    if not hit:
        return None
    href = lib.open_link(hit)
    return {"app": hit["app"], "key": hit["key"], "href": href} if href else None


_NAME: list = [0.0, ""]


def library_name() -> str:
    """Calibre's name for the running library (what `calibre://show-book/<name>/<id>` needs when no folder is configured), kept 2 minutes."""
    import time
    if lib and time.monotonic() - _NAME[0] > 120:
        _NAME[:] = [time.monotonic(), lib.library_name()]
    return _NAME[1]

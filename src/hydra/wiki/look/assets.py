"""assets.py — the wiki's stylesheet and scripts, read from `assets/` next to this file.

    wiki.css    the stylesheet; every colour, font and radius is a variable, set by the theme (themes.sheet)
    mode.js     light or dark: inlined in <head>, so a page never flashes the other mode
    panel.js    an entry's one-at-a-time views
    search.js   the static site's search page

They are plain files so another shell (a desktop window, a build step) can take them without
importing Python, and so they can be read and linted as what they are.
"""
from __future__ import annotations

import hashlib
import os
import re
from functools import lru_cache
from pathlib import Path

DIR = Path(__file__).parents[1] / "assets"


def dev() -> bool:
    """HYDRA_DEV=1: assets are read from disk on every call (edit CSS or JS, reload, no restart)."""
    return os.environ.get("HYDRA_DEV") == "1"


@lru_cache(maxsize=None)
def _cached(name: str) -> str:
    return (DIR / name).read_text(encoding="utf-8")


def text(name: str) -> str:
    return (DIR / name).read_text(encoding="utf-8") if dev() else _cached(name)


def script(name: str) -> str:
    """A script's source without the file's trailing newline, for inlining in a <script> tag."""
    return text(name).strip()


# ---- shared files, linked instead of inlined: a page names them `hydra-asset:<name>` and frame() turns that into
# /a/<stem>.<hash8><ext> on the live wiki (cached for a year: the hash changes with the content) or a/<name> in the static site.
TOKEN = "hydra-asset:"
SHEETS: dict[str, bytes] = {}          # hash -> the assembled stylesheet (theme variables + wiki.css), registered by the server
USED: set[str] = set()                 # names linked since the last reset: the static export writes these


def digest(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()[:8]


_REF = re.compile(re.escape(TOKEN) + r"([A-Za-z0-9_.-]+)")


def _digest_of(name: str) -> str:
    """The hash of an asset's served bytes. A script that imports another names it `hydra-asset:<name>` (served as that file's
    hashed address), so the other file's hash is part of this one's: a change down the chain gives every importer a new address."""
    src = text(name)
    refs = "".join(_digest_of(n) for n in _REF.findall(src))
    return digest((src + refs).encode("utf-8"))


@lru_cache(maxsize=None)
def _hash_of(name: str) -> str:
    return _digest_of(name)


def stamp(name: str) -> str:
    """The content hash of an asset: kept for the process, but re-read each time under HYDRA_DEV (an edit gets a new address)."""
    return _digest_of(name) if dev() else _hash_of(name)


def tag(name: str, module: bool = False) -> str:
    """`<script src>` for a shared script, where its inline copy used to sit (same place, so the same running order)."""
    USED.add(name)
    return f"<script{' type=module' if module else ''} src='{TOKEN}{name}'></script>"


def sheet(name: str) -> str:
    """`<link rel=stylesheet>` for a shared stylesheet of one component (minirail.css), served and written as `tag()`'s scripts."""
    USED.add(name)
    return f"<link rel=stylesheet href='{TOKEN}{name}'>"


def link(html: str, static: bool, sheet: str = "") -> str:
    """Turn every `hydra-asset:<name>` in a page into its address."""
    if TOKEN not in html:
        return html
    def one(m):
        name = m.group(1)
        if static:
            return "a/" + name
        stem, dot, ext = name.rpartition(".")
        return f"/a/{stem}.{stamp(name)}.{ext}"
    return _REF.sub(one, html)


_NAME = re.compile(r"^([A-Za-z0-9_-]+)\.([0-9a-f]{8})\.(js|css)$")


def resolve(path: str) -> tuple[bytes, str] | None:
    """Body and content type for /a/<stem>.<hash8>.<ext>, None if there is no such file. The hash is not checked
    against the content: a stale address (an older page, a mid-upgrade) still gets the current file."""
    m = _NAME.match(path)
    if not m:
        return None
    stem, h, ext = m.groups()
    if stem == "wiki" and ext == "css" and h in SHEETS:
        return SHEETS[h], "text/css"
    f = DIR / f"{stem}.{ext}"
    if stem == "wiki" or not f.is_file():
        return None
    return link(text(f.name), False).encode("utf-8"), "text/javascript" if ext == "js" else "text/css"      # a module's imports of other assets are linked too

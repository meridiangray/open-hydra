"""uiprefs.py — a reader's interface choices, kept by the server instead of only in the browser (format-gaps G10).

Every key is declared once, with its scope:

    archive   views, folds, filters, map base and layers, review and symbology views: `.hydra/ui/settings.json`
    machine   rail mode and position, theme, side panels, the action button: `<config>/ui.json`

The page loads the server's copy first (`/ui/settings.js` in <head>, before any script reads a choice) and writes
every change back (`/ui/settings.json`); the browser's own storage is only a fast cache (assets/prefs.js).
Values are the strings the scripts always kept, so no key changes its meaning. A key outside the table is dropped.
Not facts, not history, not in the build; a pack leaves `.hydra/ui/` out unless `--with-ui`."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from hydra.machine import userdirs
from hydra.archive import layout

# exact keys, and prefixes ending in ":" or "-" that stand for a family of keys
ARCHIVE = ("hydra-review", "hydra-view", "hydra-lb-fold", "lb:tab", "hydra-sym-view", "hydra-sym-size", "hydra-org-view", "hydra-map-base",
           "hydra-map-layers", "hydra-graph-mode", "hydra-org-layout", "hydra-org-by", "hydra-list", "hydra-favs", "hydra-feat-as", "hydra-hits-h",
           "hydra-refs", "hydra-tl", "hydra-timeline-pins", "hydra-timeline-bands", "hydra-timeline-band", "dm:filter",
           "hydra-notify-seen", "hydra-notify-rebuild", "hydra-wpcard")       # notifications.py: what the reader has seen, the last rebuild behind them; wpcard.js: the Documents card switch
MACHINE = ("hydra-bazaar-lanes", "hydra-map-basemap", "hydra-map-shade", "hydra-map-relief", "hydra-minirail", "hydra-minirail-items", "hydra-pill-folded", "hydra-pal-open","hydra-rail", "hydra-rail:*", "hydra-theme", "hydra-theme-mode", "hydra-mode",   # hydra-mode: the retired light / dark switch, read once by mode.js (B134) and cleared
           "hydra-flag", "hydra-menu", "hydra-bar", "hydra-pins", "hydra-side-shut-d", "hydra-suggestions", "hydra-side-left", "hydra-side-shut",
           "hydra-act-side", "hydra-act-pos", "hydra-chat-pos", "hydra-chat-btn", "hydra-chat-attached", "hydra-barline", "hydra-scrollline",
           "hydra-doc-hl", "hydra-doc-link", "hydra-doc-list", "hydra-doc-view", "hydra-chart-palette", "hydra-card-rows",
           "hydra-links", "hydra-wikipedia", "hydra-wikidata")      # B98: the reader's Hyperlinks, Wikipedia and Wikidata-enrichment views
MAX_VALUE = 65536
MAX_BODY = 262144
_LOCK = threading.Lock()


def scope(key) -> str | None:
    """-> "archive", "machine", or None for a key the table does not declare."""
    if not isinstance(key, str) or not 0 < len(key) <= 100:
        return None
    for name, keys in (("archive", ARCHIVE), ("machine", MACHINE)):
        if any(key == k or (k.endswith("*") and key.startswith(k[:-1])) for k in keys):
            return name
    return None


def _file(which: str, root) -> Path:
    return Path(root) / layout.UI_DIR / "settings.json" if which == "archive" else userdirs.config_dir() / "ui.json"


def _read(which: str, root) -> dict:
    try:
        got = json.loads(_file(which, root).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in got.items() if isinstance(v, str) and scope(k) == which} if isinstance(got, dict) else {}


def _write(which: str, root, data: dict) -> None:
    f = _file(which, root)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, f)


def load(root) -> dict:
    """Every kept choice for this archive on this machine: {key: string}."""
    return {**_read("archive", root), **_read("machine", root)}


def update(root, body) -> dict:
    """Apply {"set": {key: string}, "remove": [key]}; -> the choices after. ValueError for a malformed request; keys the table does not declare are dropped."""
    if not isinstance(body, dict):
        raise ValueError("bad request")
    sets, gone = body.get("set", {}), body.get("remove", [])
    if not isinstance(sets, dict) or not isinstance(gone, list):
        raise ValueError("bad request")
    sets = {k: v for k, v in sets.items() if scope(k)}                 # a key the table does not declare is dropped
    gone = [k for k in gone if scope(k)]
    for k, v in sets.items():
        if not isinstance(v, str) or len(v) > MAX_VALUE:
            raise ValueError(f"{k} must be a short string")
    with _LOCK:
        for which in ("archive", "machine"):
            have = _read(which, root)
            now = {**{k: v for k, v in have.items() if k not in gone}, **{k: v for k, v in sets.items() if scope(k) == which}}
            if now != have:
                _write(which, root, now)
        return load(root)

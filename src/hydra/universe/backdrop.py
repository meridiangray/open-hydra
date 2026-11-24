"""backdrop.py — the universe's backdrop: the reference files an archive's entries are drawn against, kept apart
from the entries themselves.

An archive's entries come from its sources and are reviewed. The backdrop is everything else a universe needs to
show them: the themes it is drawn in, the archetypes its entries are measured against, its icons, and the
reference geometry (boundaries, gazetteers) places resolve to. None of it is an entry, none of it is evidence,
and an entry links to it only by a key (an ISO code, a Wikidata id, a register key), never by a name.

    universe/backdrop/
        backdrop.yaml        what each dataset is: {name: {licence, source, revision, attribution}}
        themes/*.yaml|json   colour themes (wiki/themes.py), VS Code theme files too
        archetypes.yaml      archetype definitions (hydra/archetypes.py), over the shipped ones
        icons/*.svg          icons, over the shipped ones
        geo/                 reference geometry: register layers, GeoJSON (read by the geo register)

The same kinds are looked up in order, the first holding a name wins:

    the archive's own (.hydra/rules, .hydra/resources)  ->  its universe's backdrop  ->  its packages (hydra/packages.py,
    in lock order)  ->  this machine's
    (userdirs.config_dir())  ->  what hydra ships

`dirs(root, kind)` gives that order for one kind; `report(root)` lists what a backdrop holds.
"""
from __future__ import annotations

from pathlib import Path

import yaml

from hydra.machine import packages, userdirs
from hydra.archive import layout, resources

BACKDROP = f"{layout.UNIVERSE_DIR}/backdrop"
KINDS = {"themes": "themes", "icons": "icons", "geo": "geo"}       # kind -> the folder under each place


def home(root) -> Path | None:
    return Path(root) / BACKDROP if root else None


def dirs(root, kind: str) -> list[Path]:
    """The folders that may hold files of `kind`, first wins: the archive's, the universe backdrop's, this
    machine's, hydra's. Only folders that exist. (The packages' part is kept by packages.dirs until a store or the
    lock changes; the rest is a few stat calls, read afresh so a folder just made is seen at once.)"""
    sub = KINDS[kind]
    out = []
    if root:
        own = {"icons": Path(root) / layout.RESOURCES_DIR / "icons"}.get(kind)
        if own:
            out.append(own)
        out.append(Path(root) / BACKDROP / sub)
        out += packages.dirs(root, kind)                    # installed packages, lock order
    out.append(userdirs.config_dir() / sub)
    shipped = {"icons": resources.TEMPLATE / layout.RESOURCES_DIR / "icons",
               "themes": Path(__file__).resolve().parents[1] / "wiki" / "themes"}.get(kind)
    if shipped:
        out.append(shipped)
    return [d for d in out if d.is_dir()]


def manifest(root) -> dict:
    f = Path(root) / BACKDROP / "backdrop.yaml"
    if not f.is_file():
        return {}
    doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    if not isinstance(doc, dict):
        raise ValueError(f"{f}: a mapping of dataset name to {{licence, source, revision, attribution}}")
    return doc


README = """# The universe's backdrop: reference files this universe is drawn against, kept apart from its entries.
# Nothing here is an entry or evidence; an entry links to it by a key, never by a name (universe/backdrop.py).
#
#   themes/*.yaml|json   colour themes (also VS Code theme files)     hydra-ctl wiki themes
#   archetypes.yaml      archetypes, over the shipped ones              hydra-ctl archetypes list
#   icons/*.svg          icons, over the shipped ones
#   geo/                 reference geometry (not read yet: see hydra-docs plans/universes.md)
#
# Each dataset you add gets a line here: where it came from, its licence and which revision you keep.
#   natural-earth-50m: {licence: public domain, source: "https://www.naturalearthdata.com", revision: "5.1.1"}
"""


def init(root) -> Path:
    """Make the backdrop's folders and its manifest (nothing is overwritten)."""
    base = Path(root) / BACKDROP
    for sub in KINDS.values():
        (base / sub).mkdir(parents=True, exist_ok=True)
    f = base / "backdrop.yaml"
    if not f.is_file():
        f.write_text(README + "{}\n", encoding="utf-8")
    return base


def report(root) -> dict:
    """What the backdrop holds: its datasets, and the files of each kind (by name)."""
    base = Path(root) / BACKDROP
    files = {k: sorted(p.name for p in (base / sub).iterdir() if p.is_file()) if (base / sub).is_dir() else []
             for k, sub in KINDS.items()}
    files["archetypes"] = ["archetypes.yaml"] if (base / "archetypes.yaml").is_file() else []
    return {"path": str(base), "exists": base.is_dir(), "datasets": manifest(root), "files": files}

"""api/geolinks.py — linking entities to places on the map: `site` writes GeoLink records (preview first, then with `confirm`).

Moved from hydra-mcp (plans/imports.md I2c); `hydra_mcp.geo` re-exports `site`. Checks dates and quotes before the
geo binder runs."""
from __future__ import annotations

from pathlib import Path

from hydra.api import hooks
from hydra.api import sources as src
from hydra.api.errors import IngestError
from hydra.api.sources import AGENT
from hydra.geo.query import GeoError
from hydra.universe import build as ubuild
from hydra.schema import dates
from hydra.geo import bind

NEXT = "confirm with the person, then call again with confirm=true"


def _geo(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except GeoError as e:
        msg = str(e).replace("install them with `hydra-ctl defaults restore geo`",
                             "install them with `geo_enable`, with the person's agreement")
        raise IngestError(msg) from None
    except SystemExit as e:
        raise IngestError(str(e.code).removeprefix("hydra: ")) from None


def _fresh(root: Path) -> None:
    """The geo output is written with the pages: build them when they are older than what they read."""
    if not ubuild.pages_current(root):
        ubuild.build(root)


def _check_geolink_inputs(root: Path, geolinks: list[dict]) -> list[tuple[int, str]]:
    bad: list[tuple[int, str]] = []
    text_cache: dict[str, str | None] = {}
    for i, it in enumerate(geolinks or ()):
        if not isinstance(it, dict):
            continue
        for field in ("startDate", "endDate"):
            vals = it.get(field)
            if vals in (None, "", []):
                continue
            for v in (vals if isinstance(vals, list) else [vals]):
                if dates.exact(str(v))[0] is None:
                    bad.append((i, f"{field}: '{v}' is not a valid date (use YYYY, YYYY-MM, YYYY-MM-DD, or c./before/after/1950s)"))
        notes = it.get("notes")
        sids = it.get("sources")
        if notes not in (None, "", []) and sids not in (None, "", []):
            sid_list = [str(x).strip() for x in (sids if isinstance(sids, list) else [sids]) if str(x).strip()]
            texts = []
            for sid in sid_list:
                if sid not in text_cache:
                    text_cache[sid] = src.text_of(root, sid)
                if text_cache[sid] is not None:
                    texts.append(text_cache[sid])
            if texts:
                note_list = [str(x).strip() for x in (notes if isinstance(notes, list) else [notes]) if str(x).strip()]
                for n in note_list:
                    if not src.verbatim(n, texts):
                        bad.append((i, f"notes: '{n[:90]}' is not in the linked source(s) word for word (read_source with `find` locates it)"))
    return bad



def site(root: Path, geolinks: list[dict], collection: str = "geo", confirm: bool = False) -> dict:
    _fresh(root)
    pre_errors = _check_geolink_inputs(root, geolinks)
    if pre_errors:
        out = _geo(bind.plan_site, root, geolinks, collection)
        for i, msg in pre_errors:
            out["errors"].append({"item": i, "error": msg})
            if 0 <= i < len(out["geolinks"]) and not out["geolinks"][i].get("error"):
                out["geolinks"][i]["error"] = msg
        return {**out, "written": 0, "next": "fix the items with an error and call again"}
    out = _geo(bind.site, root, geolinks, collection, confirm, AGENT)
    if out["errors"]:
        return {**out, "next": "fix the items with an error and call again"}
    if not confirm:
        return {**out, "next": NEXT}
    for r in out.get("geolinks") or ():
        for sid in r.get("cite_sources") or ():
            hooks.emit("source", root, sid)
    hooks.emit("log", root, f"site ({collection}): {len(out.get('geolinks') or ())} geo link(s)")
    return out


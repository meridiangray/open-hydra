"""layers.py — archive layers: GeoJSON the person adds to an archive that is not entities, drawn on the Atlas.

    add(root, doc, name, attribution="", licence="")   -> {id, name, count, dropped, note, bbox}: takes a FeatureCollection,
                                                          a Feature or a geometry (a dict, text or bytes); one history step
    remove(root, id)                                   -> the layer's name; one history step
    listing(root)                                      -> [{id, name, attribution, licence, count, bbox, kinds}], in the order added
    read(root, id)                                     -> the layer's GeoJSON, or None

A layer is one file, `.hydra/resources/layers/<id>.geojson`, a FeatureCollection in longitude/latitude with its `name`,
`attribution` and `licence` as members of its own. It lives with the archive's other authored resources, so a
snapshot records it, the history panel lists it, and it travels inside a `.hydra` file. Nothing here rebuilds: a layer
is not an entry, and no entry reads it.

Every geometry goes through crs.to_lonlat, then shapes.problems: a feature whose geometry fails is dropped (the count
is in the reply), a file with none left, or in a projection hydra cannot convert, is refused with the reason.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from hydra.archive import layout
from hydra.archive.history import store as history
from hydra.geo import crs, shapes

LAYERS_DIR = f"{layout.RESOURCES_DIR}/layers"
MAX_BYTES = 24 * 1024 * 1024
MAX_TEXT = 200


class Refused(ValueError):
    """The file cannot be taken as a layer; the message is for the person."""


def _dir(root) -> Path:
    return Path(root) / LAYERS_DIR


def _text(value, what: str) -> str:
    out = " ".join(str(value or "").split())
    if len(out) > MAX_TEXT:
        raise Refused(f"The {what} is over {MAX_TEXT} characters.")
    return out


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "layer"


def _features(doc) -> list:
    t = doc.get("type") if isinstance(doc, dict) else None
    if t == "FeatureCollection":
        feats = doc.get("features")
        if not isinstance(feats, list):
            raise Refused("The FeatureCollection has no list of features.")
        return feats
    if t == "Feature":
        return [doc]
    if t in shapes.TYPES or t == "GeometryCollection":
        return [{"type": "Feature", "geometry": doc, "properties": {}}]
    raise Refused("That is not GeoJSON: it should be a FeatureCollection, a Feature or a geometry.")


def clean(doc) -> tuple[dict, int, str]:
    """-> (a FeatureCollection in lon/lat holding the valid features only, how many were dropped, the conversion note).
    Raises Refused when nothing is left, or the data is in a projection hydra cannot convert."""
    if isinstance(doc, (bytes, str)):
        try:
            doc = json.loads(doc)
        except ValueError as exc:
            raise Refused(f"That is not JSON: {exc}") from None
    if not isinstance(doc, dict):
        raise Refused("That is not GeoJSON: it should be a FeatureCollection, a Feature or a geometry.")
    try:
        doc, note = crs.to_lonlat(doc)
    except crs.CRSError as exc:
        raise Refused(str(exc)) from None
    kept, dropped, why = [], 0, ""
    for f in _features(doc):
        g = f.get("geometry") if isinstance(f, dict) else None
        bad = shapes.problems(g) if g is not None else ["a feature without a geometry"]
        if bad:
            dropped += 1
            why = why or bad[0]
            continue
        props = f.get("properties")
        kept.append({"type": "Feature", "geometry": g, "properties": props if isinstance(props, dict) else {}})
    if not kept:
        raise Refused("No feature can be drawn" + (f": {why}." if why else "."))
    return {"type": "FeatureCollection", "features": kept}, dropped, note


def _meta(doc: dict) -> dict:
    kinds = sorted({shapes.KIND[f["geometry"]["type"]] for f in doc["features"]})
    return {"count": len(doc["features"]), "kinds": kinds, "bbox": shapes.bbox_union([shapes.bbox(f["geometry"]) for f in doc["features"]])}


def add(root, doc, name, attribution="", licence="") -> dict:
    name = _text(name, "name")
    if not name:
        raise Refused("Give the layer a name.")
    if isinstance(doc, (bytes, str)) and len(doc) > MAX_BYTES:
        raise Refused(f"The file is over {MAX_BYTES // 2**20} MB.")
    fc, dropped, note = clean(doc)
    attribution, licence = _text(attribution, "attribution"), _text(licence, "licence")
    taken = {x["name"].lower() for x in listing(root)}
    if name.lower() in taken:
        raise Refused(f"A layer named “{name}” is already here.")
    d = _dir(root)
    d.mkdir(parents=True, exist_ok=True)
    lid, n = _slug(name), 1
    while (d / f"{lid}.geojson").exists():
        n += 1
        lid = f"{_slug(name)}-{n}"
    body = {"type": "FeatureCollection", "name": name, **({"attribution": attribution} if attribution else {}),
            **({"licence": licence} if licence else {}), "features": fc["features"]}
    f = d / f"{lid}.geojson"
    tmp = f.with_name(f.name + ".part")
    tmp.write_text(json.dumps(body, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(f)
    history.auto(root, f"Layer added: {name}")
    return {"id": lid, "name": name, "attribution": attribution, "licence": licence, "dropped": dropped, "note": note,
            **_meta(body)}


def _file(root, lid: str) -> Path | None:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", str(lid)):
        return None
    f = _dir(root) / f"{lid}.geojson"
    return f if f.is_file() else None


def read(root, lid: str) -> dict | None:
    f = _file(root, lid)
    if not f:
        return None
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def remove(root, lid: str) -> str:
    f = _file(root, lid)
    doc = read(root, lid)
    if not f or doc is None:
        raise Refused("There is no such layer.")
    f.unlink()
    history.auto(root, f"Layer removed: {doc.get('name') or lid}")
    return str(doc.get("name") or lid)


def listing(root) -> list[dict]:
    out = []
    for f in sorted(_dir(root).glob("*.geojson"), key=lambda p: (p.stat().st_mtime_ns, p.name)) if _dir(root).is_dir() else ():
        doc = read(root, f.stem)
        if doc and doc.get("features"):
            out.append({"id": f.stem, "name": str(doc.get("name") or f.stem), "attribution": doc.get("attribution") or "",
                        "licence": doc.get("licence") or "", **_meta(doc)})
    return out

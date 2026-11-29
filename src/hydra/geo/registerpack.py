"""registerpack.py — pack the register's large layers from their downloads (hydra/geo/register.py reads them).

The downloads are kept under the store's `raw/` (checked against their pins, fetched only when missing), and
packed into per-country shards, so a question about one point loads only the country it falls in:

    boundaries/index.json.gz            every unit, coarsest first: [key, keys, iso3, level, name, alt, bbox]
    boundaries/<ISO3>.json.gz           the country's units, adm0 to adm2, with their outlines (5 decimals, ~1 m)
    settlements/index.json.gz           {geonames id: ISO2}
    settlements/<ISO2>.json.gz          the country's towns: [id, name, alt, lon, lat, feature code, population]

Boundaries are geoBoundaries' global composite (CGAZ: every country's ADM0, ADM1 and ADM2, edges matched,
disputed areas settled once). Its ADM0 is a sovereign with its dependencies, so country keys are not served from it
(the adm0 layer is the one source of `iso3166:XX`; this ADM0 only names the shard holding a country's regions). Its own ids are kept as `geoboundaries:<shapeID>`; a region also gets its ISO
3166-2 code (`iso3166:SA-01`), its English name and alternate names from Natural Earth's 1:10m Admin 1, when
exactly one Natural Earth region's label point lies inside it. A district records the region holding it.
Settlements are GeoNames' cities1000 (every town of 1,000 people or more), `geonames:<id>`.
"""
from __future__ import annotations

import gzip
import io
import json
import re
import struct
import zipfile
from pathlib import Path

from hydra.geo import registerdata, shapes

DECIMALS = 5
LEVELS = ("ADM0", "ADM1", "ADM2")
PLACE_TYPE = {"ADM0": "country", "ADM1": "region", "ADM2": "district"}


def _round(c):
    return [_round(x) for x in c] if isinstance(c[0], list) else [round(c[0], DECIMALS), round(c[1], DECIMALS)]


def _features(path: Path):
    """The features of a GeoJSON FeatureCollection written one feature per line (as CGAZ is), one at a time."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip().rstrip(",")
            if s.startswith("{") and re.search(r'"type"\s*:\s*"Feature"', s[:60]):
                yield json.loads(s)


def _gz(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".part")
    tmp.write_bytes(gzip.compress(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6, mtime=0))
    tmp.replace(path)


def _iso_codes(adm0_packed: bytes) -> dict[str, str]:
    """ISO alpha-3 -> alpha-2, from the packed Natural Earth countries."""
    out = {}
    for f in json.loads(gzip.decompress(adm0_packed))["features"]:
        codes = f["properties"].get("codes") or []
        if len(codes) == 2:
            out[codes[1]] = codes[0]
    return out


def _ne_regions(path: Path) -> dict[str, list[dict]]:
    """Natural Earth 1:10m regions by ISO2: their ISO 3166-2 code, names and label point."""
    out: dict[str, list[dict]] = {}
    for f in json.loads(path.read_text(encoding="utf-8"))["features"]:
        p = f["properties"]
        code, iso2 = str(p.get("iso_3166_2") or ""), str(p.get("iso_a2") or "")
        if not re.fullmatch(r"[A-Z]{2}-[A-Z0-9]{1,3}", code) or iso2 in ("", "-1", "-99"):
            continue
        alt = []
        for k in ("name", "name_alt", "name_local", "gn_name", "woe_name", "name_ar", "name_fr", "name_de", "name_es"):
            for v in str(p.get(k) or "").split("|"):
                v = v.strip()
                if v and v not in alt:
                    alt.append(v)
        out.setdefault(iso2, []).append({"code": code, "name": p.get("name_en") or p.get("name"), "alt": alt,
                                         "type": str(p.get("type_en") or "").strip().lower(),
                                         "wd": str(p.get("wikidataid") or ""),
                                         "at": [float(p["longitude"]), float(p["latitude"])]})
    return out


def pack_boundaries(raw: Path, dest: Path, adm0_packed: bytes, say=print) -> dict:
    """CGAZ ADM0..ADM2 (+ Natural Earth 1:10m regions) -> dest/<ISO3>.json.gz and dest/index.json.gz."""
    iso2_of = _iso_codes(adm0_packed)
    ne = _ne_regions(raw / registerdata.raw_name("boundaries", "ne_adm1"))
    spool = dest / "spool"
    spool.mkdir(parents=True, exist_ok=True)
    handles: dict[str, object] = {}
    counts = {lv: 0 for lv in LEVELS}
    try:
        for lv in LEVELS:
            for f in _features(raw / registerdata.raw_name("boundaries", lv)):
                p, g = f["properties"], f.get("geometry")
                if not g or g.get("type") not in ("Polygon", "MultiPolygon"):
                    continue
                iso3 = str(p.get("shapeGroup") or "").upper()
                if not re.fullmatch(r"[A-Z]{3}", iso3):
                    continue
                h = handles.get(iso3)
                if h is None:
                    h = handles[iso3] = open(spool / f"{iso3}.jsonl", "a", encoding="utf-8")
                h.write(json.dumps({"lv": lv, "id": p.get("shapeID"), "name": p.get("shapeName"),
                                    "g": {"type": g["type"], "coordinates": _round(g["coordinates"])}},
                                   ensure_ascii=False, separators=(",", ":")) + "\n")
                counts[lv] += 1
            say(f"  {lv}: {counts[lv]:,} units")
    finally:
        for h in handles.values():
            h.close()

    index = []
    for i, part in enumerate(sorted(spool.glob("*.jsonl"))):
        iso3 = part.stem
        iso2 = iso2_of.get(iso3) or registerdata.UNIDENTIFIED.get(iso3, "")
        units = [json.loads(x) for x in part.read_text(encoding="utf-8").splitlines() if x.strip()]
        feats = []
        regions = []
        claimed: dict[str, list[int]] = {}
        for u in units:
            if u["lv"] == "ADM1":
                regions.append(u)
        for r_i, r in enumerate(regions):
            box = shapes.bbox(r["g"])
            for n in ne.get(iso2, ()):
                x, y = n["at"]
                if box[0] <= x <= box[2] and box[1] <= y <= box[3] and shapes.contains(r["g"], n["at"]):
                    claimed.setdefault(n["code"], []).append(r_i)
        ne_of = {}
        for code, rs in claimed.items():
            if len(rs) == 1:
                ne_of.setdefault(rs[0], []).append(code)
        region_keys = []
        for r_i, r in enumerate(regions):
            codes = ne_of.get(r_i, [])
            n = next((x for x in ne.get(iso2, ()) if len(codes) == 1 and x["code"] == codes[0]), None)
            keys = ([f"iso3166:{codes[0]}"] if n else []) + [f"geoboundaries:{r['id']}"] + \
                ([f"wikidata:{n['wd']}"] if n and n["wd"].startswith("Q") else [])
            region_keys.append((keys[0], r))
            alt = [a for a in ([r["name"]] + (n["alt"] if n else [])) if a]
            name = (n["name"] if n else None) or r["name"]
            feats.append({"lv": "adm1", "key": keys[0], "keys": keys, "name": name,
                          "alt": [a for a in dict.fromkeys(alt) if a != name], "placeType": (n and n["type"]) or "region",
                          "within": [f"iso3166:{iso2}"] if iso2 else [], "g": r["g"]})
        for u in units:
            if u["lv"] == "ADM1":
                continue
            # CGAZ's ADM0 has no shapeID: a country with no ISO code is keyed by its alpha-3 (never "geoboundaries:None")
            key = f"iso3166:{iso2}" if u["lv"] == "ADM0" and iso2 else f"geoboundaries:{u['id'] or iso3}"
            keys = list(dict.fromkeys([key, *([f"geoboundaries:{u['id']}"] if u["id"] else [])]))
            within = [f"iso3166:{iso2}"] if iso2 and u["lv"] == "ADM2" else []
            if u["lv"] == "ADM2" and region_keys:
                at = shapes.centroid(u["g"])
                hit = next((k for k, r in region_keys if shapes.contains(r["g"], at)), None)
                if hit is None:
                    ring = (u["g"]["coordinates"][0] if u["g"]["type"] == "Polygon" else u["g"]["coordinates"][0][0])
                    votes = {}
                    for pt in ring[:: max(1, len(ring) // 12)]:
                        for k, r in region_keys:
                            if shapes.contains(r["g"], pt):
                                votes[k] = votes.get(k, 0) + 1
                    hit = max(votes, key=votes.get) if votes else None
                if hit:
                    within.append(hit)
            feats.append({"lv": u["lv"].lower(), "key": key, "keys": keys, "name": u["name"], "alt": [],
                          "placeType": PLACE_TYPE[u["lv"]], "within": within, "g": u["g"]})
        order = {"adm0": 0, "adm1": 1, "adm2": 2}
        feats.sort(key=lambda x: (order[x["lv"]], x["key"]))
        _gz(dest / f"{iso3}.json.gz", {"iso3": iso3, "iso2": iso2, "features": feats})
        for x in feats:
            index.append([x["key"], x["keys"], iso3, x["lv"], x["name"], x["alt"], [round(v, 4) for v in shapes.bbox(x["g"])],
                          x["within"]])
        part.unlink()
        if i % 40 == 0:
            say(f"  packed {i + 1} countries")
    spool.rmdir()
    _gz(dest / "index.json.gz", {"version": registerdata.LAYERS["boundaries"]["version"], "units": index})
    return {**counts, "countries": len({u[2] for u in index})}


LINE_TYPES, POLYGON_TYPES = (3, 13, 23), (5, 15, 25)


def _shp_parts(shp: bytes, kinds):
    """The parts of a shapefile's polylines (types 3, 13, 23) or polygons (5, 15, 25), one list of parts [[lon, lat], ...]
    per record, in order (None for a null shape or another type): the format's header, then each record's box, part
    starts and points."""
    pos = 100
    while pos + 8 <= len(shp):
        n = struct.unpack(">i", shp[pos + 4:pos + 8])[0] * 2
        body = shp[pos + 8:pos + 8 + n]
        pos += 8 + n
        if len(body) < 44 or struct.unpack("<i", body[:4])[0] not in kinds:
            yield None
            continue
        parts, points = struct.unpack("<ii", body[36:44])
        starts = list(struct.unpack(f"<{parts}i", body[44:44 + 4 * parts])) + [points]
        xy = struct.unpack(f"<{2 * points}d", body[44 + 4 * parts:44 + 4 * parts + 16 * points])
        yield [[[xy[2 * i], xy[2 * i + 1]] for i in range(a, b)] for a, b in zip(starts, starts[1:])]


def _shp_lines(shp: bytes):
    return _shp_parts(shp, LINE_TYPES)


def _dbf_rows(dbf: bytes, want, encoding: str = "latin-1"):
    """The `want` fields of a dBase file's rows, as strings."""
    n, head, size = struct.unpack("<xxxxIHH", dbf[:12])
    fields, i = [], 32
    while dbf[i] != 0x0D:
        fields.append((dbf[i:i + 11].split(bytes(1))[0].decode("ascii"), dbf[i + 16]))
        i += 32
    for r in range(n):
        rec, p, row = dbf[head + r * size:head + (r + 1) * size], 1, {}
        for name, ln in fields:
            if name in want:
                row[name] = rec[p:p + ln].decode(encoding, "replace").strip(" \x00")
            p += ln
        yield row


MAJOR_ROADS = ("Major Highway", "Beltway", "Bypass")


def pack_roads(raw: bytes) -> bytes:
    """Natural Earth 1:10m roads (the zip of its shapefile) -> lines with their class `c`: "a" a major highway (a
    beltway, a bypass), "b" any other road. Ferry routes are not roads and are left out. Coordinates to 3 decimals."""
    shp, dbf = _shp_zip(raw)
    out = []
    for lines, row in zip(_shp_lines(shp), _dbf_rows(dbf, ("featurecla", "type"))):
        if not lines or row["featurecla"] == "Ferry":
            continue
        lines = [[[round(x, DECIMALS - 2), round(y, DECIMALS - 2)] for x, y in ln] for ln in lines if len(ln) > 1]
        if lines:
            out.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": lines[0]} if len(lines) == 1
                        else {"type": "MultiLineString", "coordinates": lines},
                        "properties": {"c": "a" if row["type"] in MAJOR_ROADS else "b"}})
    return registerdata._doc("roads", out)


def _shp_zip(raw: bytes):
    """A zip's shapefile and dBase file, as bytes."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = {Path(n).suffix.lower(): n for n in z.namelist()}
        return z.read(names[".shp"]), z.read(names[".dbf"])


def _ring_area(r: list) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(r, r[1:])) / 2


def _polygons(parts: list) -> list:
    """A shapefile polygon's rings as polygons [exterior, hole, ...]: a clockwise ring (negative area) is an exterior,
    a counter-clockwise one a hole of the exterior before it."""
    out = []
    for r in parts:
        if len(r) < 4:
            continue
        if _ring_area(r) < 0 or not out:
            out.append([r])
        else:
            out[-1].append(r)
    return out


def _box_of(poly: list) -> list:
    xs, ys = [p[0] for p in poly[0]], [p[1] for p in poly[0]]
    return [min(xs), min(ys), max(xs), max(ys)]


def _same_lake(a: dict, b: dict) -> bool:
    """A lake of a supplement that is one of the 10m set's: the same name over boxes that meet, or a box within 0.01 degree
    of the same."""
    (n0, x), (n1, y) = a, b
    meet = x[0] <= y[2] and y[0] <= x[2] and x[1] <= y[3] and y[1] <= x[3]
    return meet and ((bool(n0) and n0.lower() == n1.lower()) or all(abs(u - v) < 0.01 for u, v in zip(x, y)))


def pack_lakes(*raws: bytes) -> bytes:
    """Natural Earth's lakes (the zips of their shapefiles: the 10m set first, then its supplements) -> polygons with their
    `z`, the map zoom Natural Earth shows the lake from. A supplement's lake that is already in an earlier set is left
    out. Coordinates to 4 decimals."""
    out, seen = [], []
    for raw in raws:
        shp, dbf = _shp_zip(raw)
        got = []
        for parts, row in zip(_shp_parts(shp, POLYGON_TYPES), _dbf_rows(dbf, ("name", "min_zoom"), "utf-8")):
            polys = _polygons(parts) if parts else []
            if not polys:
                continue
            box = [min(b[i] for b in map(_box_of, polys)) if i < 2 else max(b[i] for b in map(_box_of, polys)) for i in range(4)]
            if any(_same_lake((row["name"], box), s) for s in seen):
                continue
            try:
                z = float(row["min_zoom"])
            except ValueError:
                z = 7.0
            polys = [[[[round(x, DECIMALS - 1), round(y, DECIMALS - 1)] for x, y in r] for r in poly] for poly in polys]
            got.append((row["name"], box))
            out.append({"type": "Feature", "geometry": {"type": "Polygon", "coordinates": polys[0]} if len(polys) == 1
                        else {"type": "MultiPolygon", "coordinates": polys}, "properties": {"z": z}})
        seen += got
    return registerdata._doc("lakes", out)


def pack_rivers(*raws: bytes) -> bytes:
    """Natural Earth's rivers (the zips of their shapefiles: the 1:10m centerlines first, then its North America and Europe
    supplements) -> lines with their `z`, the map zoom Natural Earth shows the river from. A lake's centerline and a canal
    are left out (the lakes layer draws the lake; a canal is no river). Coordinates to 3 decimals."""
    out = []
    for raw in raws:
        shp, dbf = _shp_zip(raw)
        for lines, row in zip(_shp_lines(shp), _dbf_rows(dbf, ("featurecla", "min_zoom"), "utf-8")):
            if not lines or not row["featurecla"].startswith(("River", "Intermittent")):
                continue
            try:
                z = float(row["min_zoom"])
            except ValueError:
                z = 7.0
            lines = [[[round(x, DECIMALS - 2), round(y, DECIMALS - 2)] for x, y in ln] for ln in lines if len(ln) > 1]
            if lines:
                out.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": lines[0]} if len(lines) == 1
                            else {"type": "MultiLineString", "coordinates": lines}, "properties": {"z": z}})
    return registerdata._doc("rivers", out)


def pack_settlements(raw: Path, dest: Path, say=print) -> dict:
    """GeoNames cities1000 -> dest/<ISO2>.json.gz and dest/index.json.gz."""
    by_cc: dict[str, list] = {}
    with zipfile.ZipFile(raw / registerdata.raw_name("settlements", "cities")) as z:
        with io.TextIOWrapper(z.open("cities1000.txt"), encoding="utf-8") as f:
            for line in f:
                c = line.rstrip("\n").split("\t")
                if len(c) < 15 or c[6] != "P":
                    continue
                alt = [a for a in dict.fromkeys([c[2], *c[3].split(",")]) if a and a != c[1] and len(a) <= 60]
                by_cc.setdefault(c[8], []).append([int(c[0]), c[1], alt, round(float(c[5]), 5), round(float(c[4]), 5),
                                                   c[7], int(c[14] or 0)])
    index = {}
    for cc, rows in sorted(by_cc.items()):
        rows.sort(key=lambda r: -r[6])
        _gz(dest / f"{cc}.json.gz", {"cc": cc, "rows": rows})
        for r in rows:
            index[str(r[0])] = cc
    _gz(dest / "index.json.gz", {"version": registerdata.LAYERS["settlements"]["version"], "ids": index})
    n = sum(len(v) for v in by_cc.values())
    say(f"  {n:,} towns in {len(by_cc)} countries")
    return {"settlements": n, "countries": len(by_cc)}

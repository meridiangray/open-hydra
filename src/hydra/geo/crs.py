"""crs.py — new geo data into hydra's one coordinate system: WGS 84 longitude/latitude, as GeoJSON (RFC 7946) has it.

Every way a geometry comes in (an agent's or the person's GeoJSON through shapes.parse, a layer file a package or the
register carries) passes through `to_lonlat`, so a file written in another projection is drawn where it belongs and
never as a shape somewhere off Africa.

    to_lonlat(doc)       -> (doc, note): a geometry, Feature or FeatureCollection with its coordinates in lon/lat and
                            its `crs` member gone; note says what was converted ("" when nothing was); raises CRSError
                            for a projection hydra cannot convert
    code(doc)            -> the EPSG code a `crs` member names (4326 for CRS84), or None

Converted: Web Mercator (EPSG 3857 and its old aliases 900913, 102100, 102113, 3785) and UTM on WGS 84 (EPSG 32601-32660
north, 32701-32760 south). EPSG 4326 and CRS84 are taken as they are. A file with no `crs` member is lon/lat by the
standard; one whose numbers are metres (out of the lon/lat range) is refused by shapes.problems, which says so.
"""
from __future__ import annotations

import math
import re

LONLAT = {4326, 4979}
MERCATOR = {3857, 900913, 102100, 102113, 3785}
A, F = 6378137.0, 1 / 298.257223563         # WGS 84


class CRSError(ValueError):
    pass


def code(doc) -> int | None:
    c = doc.get("crs") if isinstance(doc, dict) else None
    if not isinstance(c, dict):
        return None
    name = str((c.get("properties") or {}).get("name") or "")
    if re.search(r"CRS:?84$", name, re.I):
        return 4326
    m = re.search(r"EPSG:+(\d+)$", name, re.I) or re.search(r"(\d+)$", name)
    return int(m.group(1)) if m else -1


def _mercator(p):
    x, y = p[0], p[1]
    return [round(math.degrees(x / A), 7), round(math.degrees(2 * math.atan(math.exp(y / A)) - math.pi / 2), 7), *p[2:]]


def _utm(zone: int, south: bool):
    """Inverse transverse Mercator (Snyder, Map Projections, 1987, eqs. 8-18 to 8-25): metres -> [lon, lat], to well
    under a metre inside a zone."""
    k0, e2 = 0.9996, F * (2 - F)
    ep2 = e2 / (1 - e2)
    e1 = (1 - math.sqrt(1 - e2)) / (1 + math.sqrt(1 - e2))
    lon0 = math.radians(zone * 6 - 183)

    def inv(p):
        x, y = p[0] - 500000.0, p[1] - (10000000.0 if south else 0.0)
        mu = y / k0 / (A * (1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256))
        phi1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
                + (151 * e1 ** 3 / 96) * math.sin(6 * mu) + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
        s, c, t = math.sin(phi1), math.cos(phi1), math.tan(phi1)
        n1 = A / math.sqrt(1 - e2 * s * s)
        t1, c1 = t * t, ep2 * c * c
        r1 = A * (1 - e2) / (1 - e2 * s * s) ** 1.5
        d = x / (n1 * k0)
        lat = phi1 - (n1 * t / r1) * (d ** 2 / 2 - (5 + 3 * t1 + 10 * c1 - 4 * c1 ** 2 - 9 * ep2) * d ** 4 / 24
                                      + (61 + 90 * t1 + 298 * c1 + 45 * t1 ** 2 - 252 * ep2 - 3 * c1 ** 2) * d ** 6 / 720)
        lon = lon0 + (d - (1 + 2 * t1 + c1) * d ** 3 / 6
                      + (5 - 2 * c1 + 28 * t1 - 3 * c1 ** 2 + 8 * ep2 + 24 * t1 ** 2) * d ** 5 / 120) / c
        return [round(math.degrees(lon), 7), round(math.degrees(lat), 7), *p[2:]]
    return inv


def _converter(epsg: int):
    if epsg in MERCATOR:
        return _mercator, "Web Mercator (EPSG 3857)"
    if 32601 <= epsg <= 32660 or 32701 <= epsg <= 32760:
        zone, south = epsg % 100, epsg >= 32700
        return _utm(zone, south), f"UTM zone {zone}{'S' if south else 'N'} (EPSG {epsg})"
    return None, ""


def _map(c, fn):
    if isinstance(c, list) and c and isinstance(c[0], (int, float)) and not isinstance(c[0], bool):
        return fn(c)
    return [_map(x, fn) for x in c] if isinstance(c, list) else c


def _geom(g, fn):
    if not isinstance(g, dict):
        return g
    if g.get("type") == "GeometryCollection":
        return {**g, "geometries": [_geom(x, fn) for x in g.get("geometries") or []]}
    return {**g, "coordinates": _map(g.get("coordinates"), fn)} if "coordinates" in g else g


def to_lonlat(doc):
    """(doc in lon/lat without its crs member, note); doc unchanged and "" when it has no crs or is lon/lat already."""
    epsg = code(doc)
    if epsg is None:
        return doc, ""
    out = {k: v for k, v in doc.items() if k != "crs"}
    if epsg in LONLAT:
        return out, ""
    fn, label = _converter(epsg)
    if not fn:
        raise CRSError(f"the data is in EPSG {epsg}, which hydra cannot convert: save it as GeoJSON in WGS 84 "
                       "longitude/latitude (EPSG 4326), Web Mercator (3857) or a WGS 84 UTM zone (326xx / 327xx)")
    t = out.get("type")
    if t == "FeatureCollection":
        out["features"] = [{**f, "geometry": _geom(f.get("geometry"), fn)} for f in out.get("features") or []]
    elif t == "Feature":
        out["geometry"] = _geom(out.get("geometry"), fn)
    else:
        out = _geom(out, fn)
    return out, f"converted from {label} to longitude/latitude"

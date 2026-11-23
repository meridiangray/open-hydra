"""shapes.py — the little geometry hydra needs, on GeoJSON (RFC 7946: WGS84, [lon, lat]), with no dependency.

Kept small on purpose: hydra reads, checks, measures and queries shapes; it does not do overlay
geometry (union, buffer, dissolve), which needs GEOS. Distances are great-circle (haversine) on a
sphere of the mean Earth radius; areas are on the sphere too (good to well under 1% at estate,
city and country scale).

    parse(value)            -> (geometry, problem): a GeoJSON geometry from a dict or a JSON string
    point(lat, lon)         -> a Point geometry, or None when the numbers are not a place on Earth
    problems(g)             -> what is wrong with a geometry ([] when it is valid)
    kind(g)                 -> "point" | "line" | "area"
    bbox(g)                 -> [west, south, east, north]
    centroid(g)             -> [lon, lat]: the area-weighted centre of an area, the mid of a line, a point's own
    area_km2(g), length_km(g)
    distance_km(a, b)       -> the great-circle distance between two [lon, lat]
    nearest_km(p, g)        -> from a point to the nearest part of a geometry (0 inside an area)
    contains(g, p)          -> is the point inside the area (or on the line or the point)
    intersects_bbox(g, box) -> does the geometry's extent meet the box
    simplify(g, metres)     -> Douglas–Peucker on every line and ring, keeping rings closed
    fix(g)                  -> closed rings, right-hand winding, 7 decimals
    looks_swapped(g)        -> True when every point would be valid only as [lat, lon]
"""
from __future__ import annotations

from hydra.text import a as article

import json
import math

R_KM = 6371.0088
DECIMALS = 7                                    # ~1 cm: more is noise
TYPES = ("Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon")
KIND = {"Point": "point", "MultiPoint": "point", "LineString": "line", "MultiLineString": "line",
        "Polygon": "area", "MultiPolygon": "area"}


# ---- reading ---------------------------------------------------------------------------------

def parse(value) -> tuple[dict | None, str]:
    """A geometry from a dict, a JSON string, or a GeoJSON Feature wrapping one."""
    g = value
    if isinstance(value, str):
        try:
            g = json.loads(value)
        except ValueError as e:
            return None, f"not JSON: {e}"
    if isinstance(g, dict) and "crs" in g:                  # another projection: converted to lon/lat (geo/crs.py)
        from hydra.geo import crs
        try:
            g, _ = crs.to_lonlat(g)
        except crs.CRSError as e:
            return None, str(e)
    if isinstance(g, dict) and g.get("type") == "Feature":
        g = g.get("geometry")
    if not isinstance(g, dict):
        return None, "not a GeoJSON geometry"
    bad = problems(g)
    return (None, bad[0]) if bad else (g, "")


def point(lat, lon) -> dict | None:
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None                             # 0,0 is a placeholder, not a place
    return {"type": "Point", "coordinates": [round(lon, DECIMALS), round(lat, DECIMALS)]}


def _positions(g: dict):
    """Every [lon, lat] of a geometry, in order."""
    t, c = g.get("type"), g.get("coordinates")
    if t == "Point":
        yield c
    elif t in ("MultiPoint", "LineString"):
        yield from c
    elif t in ("MultiLineString", "Polygon"):
        for part in c:
            yield from part
    elif t == "MultiPolygon":
        for poly in c:
            for ring in poly:
                yield from ring


def _lines(g: dict) -> list[list]:
    """The lines a geometry is drawn with: a line's own, every ring of an area."""
    t, c = g["type"], g["coordinates"]
    return {"LineString": lambda: [c], "MultiLineString": lambda: list(c), "Polygon": lambda: list(c),
            "MultiPolygon": lambda: [r for p in c for r in p]}.get(t, lambda: [])()


def _polygons(g: dict) -> list[list]:
    t, c = g["type"], g["coordinates"]
    return [c] if t == "Polygon" else list(c) if t == "MultiPolygon" else []


def _is_pos(p) -> bool:
    return isinstance(p, (list, tuple)) and len(p) >= 2 and all(
        isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in p[:2])


def problems(g) -> list[str]:
    """What is wrong with a geometry, worst first; [] when it is a valid one hydra can draw."""
    if not isinstance(g, dict):
        return ["not a GeoJSON geometry"]
    t, c = g.get("type"), g.get("coordinates")
    if t == "GeometryCollection":
        return ["a GeometryCollection: give each part as its own geometry"]
    if t not in TYPES:
        return [f"unknown geometry type {t!r}"]
    depth = {"Point": 0, "MultiPoint": 1, "LineString": 1, "MultiLineString": 2, "Polygon": 2, "MultiPolygon": 3}[t]

    def shaped(x, d):
        if d == 0:
            return _is_pos(x)
        return isinstance(x, list) and len(x) > 0 and all(shaped(y, d - 1) for y in x)
    if not shaped(c, depth):
        return [f"the coordinates are not shaped as {article(t)}"]
    out = []
    pts = list(_positions(g))
    if any(not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90) for p in pts):
        out.append("a coordinate is out of range (longitude -180..180, latitude -90..90)"
                   + ("; written [lat, lon]? GeoJSON is [lon, lat]" if looks_swapped(g) else
                      "; metres in a projection? name it in a `crs` member (EPSG 3857, a WGS 84 UTM zone) or give lon/lat"
                      if any(abs(x) > 1000 for p in pts for x in p[:2]) else ""))
    if t in ("LineString", "MultiLineString"):
        if any(len(line) < 2 for line in _lines(g)):
            out.append("a line needs at least two points")
    for poly in _polygons(g):
        for ring in poly:
            if len(ring) < 4:
                out.append("a ring needs at least four points (the first repeated last)")
            elif list(ring[0][:2]) != list(ring[-1][:2]):
                out.append("a ring is not closed: its last point must repeat its first")
            elif _self_crosses(ring):
                out.append("a ring crosses itself")
    return out


def looks_swapped(g: dict) -> bool:
    """Every point valid as [lat, lon] and at least one invalid as [lon, lat]: written the wrong way round."""
    pts = [p for p in _positions(g) if _is_pos(p)]
    return bool(pts) and all(-90 <= p[0] <= 90 and -180 <= p[1] <= 180 for p in pts) \
        and any(not -90 <= p[1] <= 90 for p in pts)


def _self_crosses(ring: list) -> bool:
    """Does a closed ring cross itself? O(n²): rings hydra keeps are small (simplify the rest)."""
    n = len(ring) - 1
    if n > 4000:
        return False                            # too big to check here; a simplified copy is checked instead

    def cross(a, b, c, d):
        def o(p, q, r):
            v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
            return (v > 1e-15) - (v < -1e-15)
        return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue                        # the closing segment touches the first
            if cross(ring[i], ring[i + 1], ring[j], ring[j + 1]):
                return True
    return False


def kind(g: dict) -> str:
    return KIND[g["type"]]


# ---- measuring -------------------------------------------------------------------------------

def bbox(g: dict) -> list[float]:
    xs, ys = zip(*((p[0], p[1]) for p in _positions(g)))
    return [min(xs), min(ys), max(xs), max(ys)]


def bbox_union(boxes) -> list[float] | None:
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def distance_km(a, b) -> float:
    (lon1, lat1), (lon2, lat2) = a[:2], b[:2]
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R_KM * math.asin(min(1.0, math.sqrt(h)))


def _ring_area_km2(ring: list) -> float:
    """Signed spherical area of a ring: negative when it runs counter-clockwise (as RFC 7946 winds an
    outer ring), positive clockwise."""
    if len(ring) < 4:
        return 0.0
    total = 0.0
    for (lon1, lat1), (lon2, lat2) in zip((p[:2] for p in ring), (p[:2] for p in ring[1:])):
        total += math.radians(lon2 - lon1) * (2 + math.sin(math.radians(lat1)) + math.sin(math.radians(lat2)))
    return total * R_KM * R_KM / 2


def area_km2(g: dict) -> float:
    return sum(abs(_ring_area_km2(p[0])) - sum(abs(_ring_area_km2(h)) for h in p[1:]) for p in _polygons(g))


def area_text(km2: float) -> str:
    """An area for people: m2 under 1 ha, ha under 100 km2, km2 above; 3 significant figures, thousands separated."""
    def sig(x):
        x = float(f"{x:.3g}")
        s = f"{x:,.0f}" if x >= 100 else f"{x:,.2f}" if x >= 10 else f"{x:,.2f}"
        return s.rstrip("0").rstrip(".") if "." in s else s
    if km2 < 0.01:
        return f"{sig(km2 * 1e6)} m²"
    if km2 < 100:
        return f"{sig(km2 * 100)} ha"
    return f"{sig(km2)} km²"


def length_km(g: dict) -> float:
    if kind(g) != "line":
        return 0.0
    return sum(distance_km(a, b) for line in _lines(g) for a, b in zip(line, line[1:]))


def centroid(g: dict) -> list[float]:
    """An area's area-weighted centre (planar, fine at the scale one shape spans), a line's
    length-weighted middle, a point's own position (several points: their mean)."""
    k = kind(g)
    if k == "point":
        pts = list(_positions(g))
        return [round(sum(p[0] for p in pts) / len(pts), DECIMALS), round(sum(p[1] for p in pts) / len(pts), DECIMALS)]
    if k == "line":
        sx = sy = total = 0.0
        for line in _lines(g):
            for a, b in zip(line, line[1:]):
                w = math.hypot(b[0] - a[0], b[1] - a[1])
                sx, sy, total = sx + w * (a[0] + b[0]) / 2, sy + w * (a[1] + b[1]) / 2, total + w
        if total == 0:
            p = _lines(g)[0][0]
            return [p[0], p[1]]
        return [round(sx / total, DECIMALS), round(sy / total, DECIMALS)]
    sx = sy = total = 0.0                       # each ring's centre weighted by its area, holes subtracted
    for poly in _polygons(g):
        for i, ring in enumerate(poly):
            a, cx, cy = 0.0, 0.0, 0.0
            for (x1, y1), (x2, y2) in zip((p[:2] for p in ring), (p[:2] for p in ring[1:])):
                cr = x1 * y2 - x2 * y1
                a, cx, cy = a + cr, cx + (x1 + x2) * cr, cy + (y1 + y2) * cr
            if not a:
                continue
            area = abs(a) / 2
            mx, my = cx / (3 * a), cy / (3 * a)
            w = area if i == 0 else -area
            sx, sy, total = sx + w * mx, sy + w * my, total + w
    if total <= 0:
        b = bbox(g)
        return [round((b[0] + b[2]) / 2, DECIMALS), round((b[1] + b[3]) / 2, DECIMALS)]
    return [round(sx / total, DECIMALS), round(sy / total, DECIMALS)]


# ---- relating --------------------------------------------------------------------------------

def _in_ring(p, ring) -> bool:
    x, y, inside = p[0], p[1], False
    for (x1, y1), (x2, y2) in zip((q[:2] for q in ring), (q[:2] for q in ring[1:])):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def contains(g: dict, p) -> bool:
    """Is point p ([lon, lat]) in the area (outside its holes); for a line or point: within ~10 m of it."""
    if kind(g) == "area":
        return any(_in_ring(p, poly[0]) and not any(_in_ring(p, h) for h in poly[1:]) for poly in _polygons(g))
    return nearest_km(p, g) <= 0.01


def _seg_km(p, a, b) -> float:
    """Distance from p to segment ab, on a local flat projection around p (fine below a few hundred km)."""
    k = math.cos(math.radians(p[1]))
    ax, ay, bx, by = (a[0] - p[0]) * k, a[1] - p[1], (b[0] - p[0]) * k, b[1] - p[1]
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    qx, qy = ax + t * dx, ay + t * dy
    return distance_km(p, [p[0] + qx / (k or 1e-12), p[1] + qy])


def nearest_km(p, g: dict) -> float:
    """From point p to the nearest part of g: 0 inside an area."""
    k = kind(g)
    if k == "area" and contains(g, p):
        return 0.0
    if k == "point":
        return min(distance_km(p, q) for q in _positions(g))
    return min(_seg_km(p, a, b) for line in _lines(g) for a, b in zip(line, line[1:]))


def box_hits(b, box) -> bool:
    """Do two boxes [w, s, e, n] touch."""
    return not (b[2] < box[0] or b[0] > box[2] or b[3] < box[1] or b[1] > box[3])


def intersects_bbox(g: dict, box) -> bool:
    return box_hits(bbox(g), box)


def bbox_polygon(box) -> dict:
    w, s, e, n = box
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def circle(center, metres: float, sides: int = 48) -> dict:
    """A polygon approximating a circle of `metres` around [lon, lat] (for an approximate place)."""
    lon, lat = center[:2]
    d = metres / 1000 / R_KM
    p1, l1 = math.radians(lat), math.radians(lon)
    ring = []
    for i in range(sides):
        b = 2 * math.pi * i / sides
        p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
        l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
        ring.append([round((math.degrees(l2) + 540) % 360 - 180, DECIMALS), round(math.degrees(p2), DECIMALS)])
    ring.append(ring[0])
    return {"type": "Polygon", "coordinates": [ring]}


# ---- changing --------------------------------------------------------------------------------

def _dp(line: list, tol: float) -> list:
    """Douglas–Peucker with a tolerance in degrees (iterative: no recursion limit on long lines)."""
    if len(line) < 3:
        return line
    keep = [False] * len(line)
    keep[0] = keep[-1] = True
    stack = [(0, len(line) - 1)]
    while stack:
        i, j = stack.pop()
        a, b = line[i], line[j]
        dx, dy = b[0] - a[0], b[1] - a[1]
        norm = math.hypot(dx, dy)
        best, at = -1.0, None
        for k in range(i + 1, j):
            p = line[k]
            d = abs(dy * p[0] - dx * p[1] + b[0] * a[1] - b[1] * a[0]) / norm if norm else math.hypot(p[0] - a[0], p[1] - a[1])
            if d > best:
                best, at = d, k
        if at is not None and best > tol:
            keep[at] = True
            stack += [(i, at), (at, j)]
    return [p for p, k in zip(line, keep) if k]


def simplify(g: dict, metres: float) -> dict:
    """Fewer points, no point moved by more than about `metres`. Rings keep at least four points."""
    tol = metres / 1000 / R_KM * 180 / math.pi
    t, c = g["type"], g["coordinates"]

    def ring(r):
        s = _dp(r, tol)
        return s if len(s) >= 4 else r
    if t == "LineString":
        return {"type": t, "coordinates": _dp(c, tol)}
    if t == "MultiLineString":
        return {"type": t, "coordinates": [_dp(x, tol) for x in c]}
    if t == "Polygon":
        return {"type": t, "coordinates": [ring(r) for r in c]}
    if t == "MultiPolygon":
        return {"type": t, "coordinates": [[ring(r) for r in p] for p in c]}
    return g


def fix(g: dict) -> dict:
    """Close open rings, wind outer rings counter-clockwise and holes clockwise (RFC 7946), round to 7
    decimals, and swap [lat, lon] to [lon, lat] when every point says it was written that way round."""
    swap = looks_swapped(g)
    rnd = lambda p: [round(p[1] if swap else p[0], DECIMALS), round(p[0] if swap else p[1], DECIMALS)]
    t, c = g["type"], g["coordinates"]

    def ring(r, outer):
        r = [rnd(p) for p in r]
        if r[0] != r[-1]:
            r.append(list(r[0]))
        ccw = _ring_area_km2(r) < 0
        return r if ccw == outer else r[::-1]
    if t == "Point":
        return {"type": t, "coordinates": rnd(c)}
    if t in ("MultiPoint", "LineString"):
        return {"type": t, "coordinates": [rnd(p) for p in c]}
    if t == "MultiLineString":
        return {"type": t, "coordinates": [[rnd(p) for p in x] for x in c]}
    if t == "Polygon":
        return {"type": t, "coordinates": [ring(r, i == 0) for i, r in enumerate(c)]}
    if t == "MultiPolygon":
        return {"type": t, "coordinates": [[ring(r, i == 0) for i, r in enumerate(p)] for p in c]}
    return g


def size(g: dict) -> int:
    """The geometry's size as it is kept: compact JSON bytes."""
    return len(json.dumps(g, separators=(",", ":")))


def shift(g: dict, east_m: float, north_m: float) -> dict:
    """The geometry moved by metres east and north (flat approximation at its own latitude), rounded to DECIMALS."""
    import copy
    import math
    lat = centroid(g)[1]
    dlat = north_m / 111_320.0
    dlon = east_m / (111_320.0 * max(math.cos(math.radians(lat)), 1e-6))

    def go(c):
        if c and isinstance(c[0], (int, float)):
            return [round(c[0] + dlon, DECIMALS), round(max(-90.0, min(90.0, c[1] + dlat)), DECIMALS)]
        return [go(x) for x in c]
    out = copy.deepcopy(g)
    out["coordinates"] = go(g["coordinates"])
    return out

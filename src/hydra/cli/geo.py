"""geo: where entities are — places, geometries and the geo links between them (hydra.geo).

    hydra-ctl geo list    [<dir>]                         coverage: what has a place, what has only a country
    hydra-ctl geo check   [<dir>]                         what is wrong or missing (geo.* findings)
    hydra-ctl geo locate  [<dir>] <entity> [--as-of D]    where one entity is: primary, geolinks, reach, members
    hydra-ctl geo query   [<dir>] (--within REF | --within-bbox W,S,E,N | --near REF|LON,LAT --km N |
                                   --containing REF|LON,LAT) [--schema S] [--role R] [--all-geolinks]
                                   [--as-of D] [--context] [--limit N]
    hydra-ctl geo measure [<dir>] <a> [<b>]               distance between two; or one's area and extent
    hydra-ctl geo site    [<dir>] <entity> (--place|--feature|--entity|--address REF | --osm way/N |
                                   --point LON,LAT | --bbox W,S,E,N | --geometry FILE) [--role R]
                                   [--primary] [--from D] [--to D] [--name N] [--confirm]
    hydra-ctl geo primary [<dir>] <entity> <place,place…|auto> [--confirm]

    hydra-ctl geo basemap status                          this machine's basemap: what is installed and kept
    hydra-ctl geo basemap online on|off                   whether the map may fetch tiles it has not kept
    hydra-ctl geo basemap install [<dir>] [--bbox W,S,E,N] [--max-zoom 15] [--no-world]
                                                          keep the tiles of an archive's places (or a box) and the
                                                          world to zoom 6, for use offline
    hydra-ctl geo basemap install --planet [--yes]        the whole planet (about 140 GB; resumes; checked)
    hydra-ctl geo basemap install --assets                every font range and sprite the map's style uses
    hydra-ctl geo basemap clear | prune --gb N | remove-planet
    hydra-ctl geo resolve [<dir>] (--point LON,LAT | --entity X | --name N [--scope KEY]) [--level L]
                                                          the register's places: the country, region, district
                                                          and town holding a point, or at most three a name fits
    hydra-ctl geo site ... --register KEY                 at a register place (the Place is made when missing)
    hydra-ctl geo register status                         the boundary layers kept on this machine
    hydra-ctl geo register install <layer> | remove <layer>   adm0: countries (Natural Earth, public domain);
                                                          boundaries: regions, districts (geoBoundaries, 1.35 GB
                                                          download); settlements: towns (GeoNames, 11 MB)

An entity is named by its H, a key (wikidata:Q…, osm:way/…), a record id or its title. Points are
LON,LAT (GeoJSON order). `site` and `primary` show what they would write; --confirm writes it,
rebuilds, and takes a history snapshot. The places and roles: .hydra/rules/geo.yaml; an archive
made before geo gets its schema with `hydra-ctl defaults restore geo`.

The basemap (hydra/geo/basemap.py) is one per machine, shared by every archive: Protomaps vector tiles,
kept as they are fetched while a map is open, or installed for a region or the whole planet ahead of time.
The register (hydra/geo/register.py) is one per machine too: boundary layers that place a point in its
country without asking anyone; countries come packed with hydra."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from hydra import resources
from hydra.cli import style

SUBS = ("list", "check", "locate", "query", "measure", "site", "primary", "resolve", "basemap", "register")


def _nums(text: str, n: int, what: str) -> list[float]:
    try:
        xs = [float(x) for x in text.split(",")]
    except ValueError:
        raise SystemExit(f"hydra: {what} is {n} numbers separated by commas") from None
    if len(xs) != n:
        raise SystemExit(f"hydra: {what} is {n} numbers separated by commas")
    return xs


def _ref(text: str):
    """LON,LAT as a point; anything else names an entity."""
    try:
        return _nums(text, 2, "a point")
    except SystemExit:
        return {"entity": text}


def _show(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=1))


def main(argv: list[str] | None = None, say=print) -> int:
    from hydra.geo import bind, query
    from hydra.geo.query import GeoError
    args = list(argv or [])
    if not args or args[0] not in SUBS:
        raise SystemExit(__doc__.split("\n\n")[1] if args and args[0] in ("-h", "--help") else
                         f"hydra: say what to do: {', '.join(SUBS)} (hydra-ctl geo --help)")
    sub, rest = args[0], args[1:]
    if sub == "basemap":
        return _basemap(rest, say)
    if sub == "register":
        return _register(rest, say)
    lead = rest.pop(0) if rest and resources.names_archive(rest[0]) else None
    ap = argparse.ArgumentParser(prog=f"hydra-ctl geo {sub}")
    if sub in ("locate", "site", "primary"):
        ap.add_argument("entity")
    if sub == "measure":
        ap.add_argument("a")
        ap.add_argument("b", nargs="?")
    if sub == "primary":
        ap.add_argument("locations")
    if sub in ("locate", "query"):
        ap.add_argument("--as-of")
    if sub == "query":
        ap.add_argument("--within")
        ap.add_argument("--within-bbox")
        ap.add_argument("--near")
        ap.add_argument("--km", type=float)
        ap.add_argument("--containing")
        ap.add_argument("--schema")
        ap.add_argument("--role")
        ap.add_argument("--all-geolinks", action="store_true")
        ap.add_argument("--context", action="store_true", help="include places and geometries themselves")
        ap.add_argument("--limit", type=int, default=50)
    if sub == "resolve":
        for k in ("point", "entity", "name", "scope", "level"):
            ap.add_argument(f"--{k}")
    if sub == "site":
        for k in ("place", "feature", "entity-at", "address", "osm", "point", "bbox", "geometry", "register"):
            ap.add_argument(f"--{k}")
        ap.add_argument("--role")
        ap.add_argument("--primary", action="store_true")
        ap.add_argument("--from", dest="start")
        ap.add_argument("--to", dest="end")
        ap.add_argument("--name")
        ap.add_argument("--precision")
        ap.add_argument("--radius", type=float)
        ap.add_argument("--collection", default=bind.COLLECTION)
    if sub in ("site", "primary"):
        ap.add_argument("--confirm", action="store_true")
    a = ap.parse_args(rest)
    root = resources.archive(lead, read_only=sub not in ("site", "primary"))
    try:
        if sub == "list":
            r = query.report(root)
            say(f"{style.name(root.name)}: {r['located']} entries placed, {r['places']} places, "
                f"{r['geometries']} geometries, {r['chosen']} primary chosen by a person")
            for s, c in r["coverage"].items():
                say(f"  {s:<14} " + ", ".join(f"{n} {k}" for k, n in sorted(c.items())))
            if r["findings"]:
                say("  findings: " + ", ".join(f"{n} {k}" for k, n in r["findings"].items()) + "  (geo check)")
        elif sub == "check":
            fs = query.load(root).findings
            for f in fs:
                where = f.get("title") or ", ".join(f.get("record") or []) or ""
                say(f"{f['level']:<7} {f['code']:<22} {where}: {f['message']}")
            say(f"{len(fs)} finding{'s' if len(fs) != 1 else ''}")
        elif sub == "locate":
            _show(query.locate(root, a.entity, a.as_of))
        elif sub == "measure":
            _show(query.measure(root, _ref(a.a), _ref(a.b) if a.b else None))
        elif sub == "query":
            within = {"bbox": _nums(a.within_bbox, 4, "a bbox")} if a.within_bbox else \
                {"entity": a.within} if a.within else None
            near = None
            if a.near:
                r = _ref(a.near)
                near = {**({"point": r} if isinstance(r, list) else r), "km": a.km or 0}
            containing = _ref(a.containing) if a.containing else None
            _show(query.query(root, within=within, near=near, containing=containing, schema=a.schema, role=a.role,
                              primary_only=not a.all_geolinks, as_of=a.as_of,
                              include_context=True if a.context else None, limit=a.limit))
        elif sub == "resolve":
            _show(bind.resolve(root, point=_nums(a.point, 2, "a point (LON,LAT)") if a.point else None, entity=a.entity,
                               name=a.name, scope=a.scope, level=a.level))
        elif sub == "site":
            loc = {}
            for k, key in (("place", "place"), ("feature", "feature"), ("entity_at", "entity"), ("address", "address"),
                           ("osm", "osm"), ("register", "register")):
                if getattr(a, k):
                    loc[key] = getattr(a, k)
            if a.point:
                loc["point"] = _nums(a.point, 2, "a point (LON,LAT)")
            if a.bbox:
                loc["bbox"] = _nums(a.bbox, 4, "a bbox (W,S,E,N)")
            if a.geometry:
                loc["geometry"] = json.loads(Path(a.geometry).read_text(encoding="utf-8"))
            if a.precision:
                loc["precision"] = a.precision
            if a.radius:
                loc["radius"] = a.radius
            item = {"entity": a.entity, "location": loc, "role": a.role, "primary": a.primary, "name": a.name,
                    "startDate": a.start, "endDate": a.end}
            out = bind.site(root, [{k: v for k, v in item.items() if v not in (None, False)}],
                            collection=a.collection, confirm=a.confirm)
            _show({k: v for k, v in out.items() if k != "records" or not a.confirm})
            if not a.confirm and not out["errors"]:
                say("(nothing written: --confirm to write it)")
            return 1 if out["errors"] else 0
        elif sub == "primary":
            out = bind.set_primary(root, a.entity, "auto" if a.locations in ("auto", "clear") else a.locations.split(","),
                                   confirm=a.confirm)
            _show(out)
    except GeoError as e:
        raise SystemExit(f"hydra: {e}") from None
    return 0


def _register(rest: list[str], say) -> int:
    from hydra.geo import register, registerdata
    acts = ("status", "install", "remove")
    if not rest or rest[0] not in acts or (rest[0] != "status" and len(rest) != 2):
        raise SystemExit(f"hydra: geo register status | install <layer> | remove <layer> "
                         f"(layers: {', '.join(registerdata.LAYERS)})")
    s = register.store()
    try:
        if rest[0] == "status":
            st = s.status()
            say(f"register at {st['home']}")
            for name, x in st["layers"].items():
                where = "installed" if x["installed"] else "packed with hydra" if x["packaged"] else "not installed"
                say(f"  {name:<6} {x['label']}, {x['version']} ({x['licence']}): {where}"
                    + (f", {x['kb']:,} KB" if x["kb"] else "") + (", critical" if x.get("critical") else ""))
        elif rest[0] == "install":
            say(f"installed {s.install(rest[1], say=say)}")
        else:
            say(f"removed {rest[1]}" if s.remove(rest[1]) else f"{rest[1]} is not installed in the store")
    except register.RegisterError as e:
        raise SystemExit(f"hydra: {e}") from None
    return 0


def _basemap(rest: list[str], say) -> int:
    from hydra.geo import basemap
    acts = ("status", "online", "install", "clear", "prune", "remove-planet")
    if not rest or rest[0] not in acts:
        raise SystemExit(f"hydra: geo basemap {' | '.join(acts)}")
    act, rest = rest[0], rest[1:]
    s = basemap.store()
    try:
        if act == "status":
            st = s.status()
            b = st.get("build") or {}
            say(f"basemap at {st['home']}")
            say(f"  {'online: tiles not kept are fetched and kept' if st['online'] else 'offline: only kept tiles are drawn'}")
            say(f"  build {b.get('key', '(none chosen yet)')} (tile schema {b.get('version', '?')})")
            for x in st["planet"]:
                say(f"  planet installed: {x['file']}, {x['gb']} GB")
            for x in st["planet_partial"]:
                say(f"  planet download stopped at {x['gb']} GB ({x['file']}): install --planet --yes resumes it")
            say(f"  {st['tiles_kept']:,} tiles kept, {st['tiles_mb']} MB (pruned past {st['cache_cap_gb']} GB); "
                f"{st['assets_kept']:,} font and sprite files, {st['assets_mb']} MB")
        elif act == "online":
            if rest[:1] not in (["on"], ["off"]):
                raise SystemExit("hydra: geo basemap online on|off")
            s.save_conf(online=rest[0] == "on")
            say(f"basemap {'online: tiles not kept are fetched' if rest[0] == 'on' else 'offline: only kept tiles are drawn'}")
        elif act == "clear":
            s.clear()
            say("kept tiles cleared")
        elif act == "remove-planet":
            gone = s.remove_planet()
            say(f"removed {', '.join(gone)}" if gone else "no planet is installed")
        elif act == "prune":
            ap = argparse.ArgumentParser(prog="hydra-ctl geo basemap prune")
            ap.add_argument("--gb", type=float, required=True)
            a = ap.parse_args(rest)
            cap = int(a.gb * 1024 ** 3)
            s.save_conf(cache_cap=cap)
            say(f"dropped {s.prune(cap):,} tiles; kept tiles stay under {a.gb} GB from now on")
        else:
            ap = argparse.ArgumentParser(prog="hydra-ctl geo basemap install")
            ap.add_argument("dir", nargs="?")
            ap.add_argument("--bbox")
            ap.add_argument("--max-zoom", type=int, default=15)
            ap.add_argument("--no-world", action="store_true")
            ap.add_argument("--margin-km", type=float, default=2.0)
            ap.add_argument("--planet", action="store_true")
            ap.add_argument("--assets", action="store_true")
            ap.add_argument("--yes", action="store_true")
            a = ap.parse_args(rest)
            if not 0 <= a.max_zoom <= 15:
                raise SystemExit("hydra: --max-zoom is 0 to 15 (the map draws deeper zooms from 15)")
            if a.planet:
                b = s.build(refresh=True)
                gb = int(b.get("size") or 0) / 1024 ** 3
                if not a.yes:
                    say(f"The planet build {b['key']} is {gb:.1f} GB, kept at {s.home / 'planet'}. It downloads in one "
                        f"stream, resumes if stopped, and is checked against its md5. Run again with --yes to start.")
                    return 0
                say(f"downloading {b['key']} ({gb:.1f} GB)")
                f = s.install_planet(say=say, build=b)
                say(f"installed {f}; the map now draws offline from it")
                return 0
            if a.assets:
                say(f"{s.install_assets(say=say)} font and sprite files kept")
                return 0
            boxes = []
            if a.bbox:
                boxes.append(_nums(a.bbox, 4, "a bbox (W,S,E,N)"))
            else:
                from hydra.geo import query
                root = resources.archive(a.dir, read_only=True)
                pad = a.margin_km / 111.0
                for r in query.load(root).rows.values():
                    box = r.get("extent") or r.get("bbox")
                    if box:
                        boxes.append([box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad])
                if not boxes:
                    raise SystemExit(f"hydra: {root.name} has no places yet; give --bbox W,S,E,N")
            n = len({t for box in boxes for t in basemap.tiles_for(box, 0, a.max_zoom)})
            if n > 20000 and not a.yes:
                say(f"{n:,} tiles for {len(boxes)} area(s) to zoom {a.max_zoom}: run again with --yes, or a lower --max-zoom")
                return 0
            out = s.install_region(boxes, a.max_zoom, say=say, world=not a.no_world)
            say(f"kept {out.get('fetched', 0):,} new tiles ({out.get('mb', 0)} MB) of {out['tiles']:,}"
                + (f"; {out['failed']} failed, run again to retry" if out.get("failed") else ""))
            say(f"and {s.install_assets(say=lambda *_: None)} font and sprite files")
    except basemap.BasemapError as e:
        raise SystemExit(f"hydra: {e}") from None
    return 0

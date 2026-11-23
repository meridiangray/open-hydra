"""notifications.py — what waits for the reader: the one badge on the chat bubble, its menu and the list of each type
(hydra-docs plans/notifications.md, designs/notifications-v2.html).

Each type is read from data the archive already keeps; nothing here is a fact, and nothing is written but the reader's
"seen" marks and the last background rebuild (`.hydra/ui/settings.json`, uiprefs archive keys):

    err     the background rebuild failed (rebuilder.py calls `rebuilt`)            cleared: list opened, or rebuilt
    ask     a task is blocked: its agent stopped on something (tasks.py)              cleared: list opened, or unblocked
    done    a task closed done, a background rebuild finished                         cleared: list opened
    geo     history steps that added, changed or removed Places, GeoLinks, Features   cleared: list opened
    src     history steps that kept a new source; its records by type (their `sources` name it)
    col     history steps that added a collection file; its records by type
    rev     open questions (reviewqueue.cards) not seen before, per kind
    save    steps since the last save (the window bar's dot: desktop.Desktop.pending)  cleared: saved

`reply` (a chat answer arriving later) has no source yet: the chat answers at once (chatreply.py). Suggestions are
counted by the page's own pill (act.js reads it), never here.

    state(root)            -> {gen, top, order, types: {k: {n, lines: [{t, m, at, u, href}]}}, icons: {token: svg}}
    seen(root, kinds)      the reader opened these lists
    rebuilt(root, result)  a background rebuild ended ("built" | "failed")

`state` is kept per archive and generation (gencache, P2/P4 in plans/responsiveness.md): what a request reads again is
the history head, the marks and the tasks folder; a step's classification never changes and is kept by its id."""
from __future__ import annotations

import json
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from hydra import gencache, layout

SEEN_KEY = "hydra-notify-seen"
REBUILD_KEY = "hydra-notify-rebuild"
BADGE = ("err", "ask", "reply", "done", "geo", "src", "col", "rev")        # the bubble's one badge: the first waiting
MENU = BADGE + ("save",)                                                   # the menu's rows (the page adds `sug` before save)
HISTORY_KINDS = ("geo", "src", "col")
EVENTS = ("ask", "done", "err")
WALK = 60              # history steps looked at, newest first
LINES = 12             # lines a list holds
MINI = 4               # mini counts a line shows, the largest first
GEO = ("Place", "GeoLink", "Feature")
REVIEW_LABEL = {"merge": "Duplicates", "ref": "Mentions", "place": "Places", "arch": "Kinds", "end": "Ends",
                "date": "Dates", "stale": "Changed", "contra": "Conflicts", "broken": "Broken"}      # assets/review.js
TYPE_ICON = {"err": "x", "done": "check", "geo": "map-pin", "src": "file-text", "col": "layers",
             "rev": "circle-dashed", "save": "pencil", "sug": "star"}
EDGE_ICON = {"Membership": "users", "Family": "users", "Associate": "users", "Employment": "users"}
_LOCK = threading.Lock()
_STEPS: dict = {}      # snapshot file -> its classification: a snapshot never changes


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ts(v) -> datetime | None:
    if isinstance(v, datetime):
        return v if v.tzinfo else v.replace(tzinfo=timezone.utc)
    try:
        t = datetime.fromisoformat(str(v or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _iso(v) -> str:
    t = _ts(v)
    return t.isoformat(timespec="seconds") if t else ""


# ---- the marks: the reader's, per archive, in .hydra/ui (uiprefs archive keys) ----------------------------------------

def _pref(root, key: str) -> dict:
    from hydra.wiki import uiprefs
    try:
        got = json.loads(uiprefs.load(root).get(key) or "{}")
    except ValueError:
        return {}
    return got if isinstance(got, dict) else {}


def _put(root, key: str, value: dict) -> None:
    from hydra.wiki import uiprefs
    uiprefs.update(root, {"set": {key: json.dumps(value, separators=(",", ":"), sort_keys=True)}})


def _head(root) -> str:
    from hydra import history
    try:
        return history.head(root)[1] or ""
    except (OSError, SystemExit):
        return ""


def _mark(root, kinds, marks: dict, keys=None) -> dict:
    now, head = _now(), _head(root)
    events = None
    for k in kinds:
        if k == "rev":
            marks["rev"] = {"k": sorted(_review_keys(root) if keys is None else keys)[:3000]}
        elif k in EVENTS:                       # tasks and rebuilds: the lines themselves, so a second never blurs them
            if events is None:
                ask, tdone = _tasks(root, {})
                err, rdone = _rebuild(root, {})
                events = {"ask": ask, "done": tdone + rdone, "err": err}
            marks[k] = {"k": sorted(l["id"] for l in events[k])}
        elif k in MENU:
            marks[k] = {"t": now, "h": head}
    marks["v"] = 1
    return marks


def seen(root, kinds) -> None:
    """The reader opened these lists: what waits in them is read now."""
    kinds = [k for k in (kinds or ()) if k in MENU]
    if not kinds:
        return
    with _LOCK:
        _put(root, SEEN_KEY, _mark(root, kinds, _pref(root, SEEN_KEY)))


def rebuilt(root, result: str) -> None:
    """A rebuild behind the reader ended (rebuilder.py): "built" is Done, "failed" is Failed."""
    if result not in ("built", "failed"):
        return
    with _LOCK:
        _put(root, REBUILD_KEY, {"result": result, "at": datetime.now(timezone.utc).isoformat()})


def _marks(root) -> dict:
    """The reader's marks; the first time an archive is read, everything already there counts as seen."""
    with _LOCK:
        got = _pref(root, SEEN_KEY)
        if got.get("v") != 1:
            got = _mark(root, MENU, {})
            _put(root, SEEN_KEY, got)
        return got


def _new(mark: dict | None, key: str) -> bool:
    return bool(mark) and key not in set(mark.get("k") or ())


def _unread(mark: dict | None, at, sid: str = "", passed: bool = False) -> bool:
    if not mark:
        return False
    if passed or (sid and sid == mark.get("h")):
        return False
    t, m = _ts(at), _ts(mark.get("t"))
    return bool(t and m and t >= m)


# ---- icons -----------------------------------------------------------------------------------------------------------

def _token(schema: str) -> str:
    from hydra.wiki import icons
    try:
        t = icons.token(schema)
    except Exception:
        t = ""
    if t:
        return t
    from hydra import schema as hschema
    hschema.ensure()
    if schema in EDGE_ICON:
        return EDGE_ICON[schema]
    return "link" if (hschema.SCHEMA.get(schema) or {}).get("edge") else "circle-dashed"


def _mini(counts: Counter, add: bool) -> list:
    return _merge_mini([[_token(s), n, add] for s, n in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])) if n])


def _merge_mini(m: list) -> list:
    """Two schemas drawn with one icon are one number; the largest few."""
    out: dict = {}
    for tok, n, add in m:
        k = (tok, add)
        out[k] = out.get(k, 0) + n
    return sorted(([t, n, a] for (t, a), n in out.items()), key=lambda x: -x[1])[:MINI]


# ---- history: what each step did -------------------------------------------------------------------------------------

def _recs(root, sha) -> dict:
    from hydra import history
    if not sha:
        return {}
    try:
        return history._records(history.get(root, sha)) or {}
    except (OSError, SystemExit):
        return {}


def _name(rec: dict | None, rid: str) -> str:
    p = (rec or {}).get("properties") or {}
    n = p.get("name") or p.get("title") or []
    return str(n[0]) if n and n[0] else rid


def _classify(root, s: dict) -> dict:
    """What one snapshot did that a notification names: sources kept, collections added, geo records touched."""
    from hydra import history
    k = (gencache.key(root), s["id"])
    if k in _STEPS:
        return _STEPS[k]
    parent = s["parents"][0] if s.get("parents") else None
    try:
        fa = history.snap(root, parent)["files"] if parent else {}
    except SystemExit:
        fa = {}
    fb = s.get("files") or {}
    src, cols, geo = [], [], []
    for rel in sorted(set(fa) | set(fb)):
        if fa.get(rel) == fb.get(rel) or not rel.endswith(".json"):
            continue
        if rel.startswith(layout.SOURCE_ENTRIES + "/"):
            new, old = _recs(root, fb.get(rel)), _recs(root, fa.get(rel))
            src += [{"id": rid, "t": _name(new[rid], rid)} for rid in new if rid not in old]
            continue
        if not (rel.startswith(layout.COLLECTIONS_DIR + "/") and rel.count("/") == 1):
            continue
        name = PurePosixPath(rel).stem
        try:
            nb = history.get(root, fb[rel]) if rel in fb else b""
            ob = history.get(root, fa[rel]) if rel in fa else b""
        except SystemExit:
            continue
        geo_hit = any(f'"{g}"'.encode() in nb or f'"{g}"'.encode() in ob for g in GEO)     # no geo record in either: not parsed
        new = (history._records(nb) or {}) if rel not in fa or geo_hit else {}
        if rel not in fa:
            cols.append({"name": name})                      # its records are counted as it holds them now (_held)
        if not geo_hit:
            continue
        old = (history._records(ob) or {}) if ob else {}
        added = Counter(r["schema"] for i, r in new.items() if i not in old and r.get("schema") in GEO)
        changed = sum(1 for i, r in new.items() if i in old and r != old[i] and r.get("schema") in GEO)
        removed = sum(1 for i, r in old.items() if i not in new and r.get("schema") in GEO)
        if not (added or changed or removed):
            continue
        touched = [r for i, r in new.items() if r.get("schema") in GEO and (i not in old or r != old[i])] + \
                  [r for i, r in old.items() if r.get("schema") in GEO and i not in new]
        refs = {str(v) for r in touched if r.get("schema") == "GeoLink" for v in (r.get("properties") or {}).get("entity") or ()}
        places = {_name(r, r["id"]) for r in touched if r.get("schema") == "Place"}
        who = ""
        if len(refs) == 1:
            who = _ref_name(root, s["id"], next(iter(refs)))
        elif not refs and len(places) == 1:
            who = next(iter(places))
        m = [[{"Place": "map-pin", "GeoLink": "link", "Feature": "tabler-polygon"}[g], added[g], True] for g in GEO if added[g]]
        m += [["pencil", changed, False]] if changed else []
        m += [["minus", removed, False]] if removed else []
        geo.append({"name": name, "who": who, "m": m})
    got = {"src": src, "col": cols, "geo": geo}
    while len(_STEPS) >= 4096:
        _STEPS.pop(next(iter(_STEPS)), None)
    _STEPS[k] = got
    return got


def _ref_name(root, sid: str, ref: str) -> str:
    """A GeoLink's `entity` ("saud:pos-…") as its record names it in that snapshot, else ""."""
    from hydra import history
    coll, _, rid = ref.partition(":")
    if not rid or "/" in coll:
        return ""
    try:
        rec = history.records_at(root, sid, f"{layout.COLLECTIONS_DIR}/{coll}.json").get(rid)
    except (OSError, SystemExit):
        return ""
    return _name(rec, "") if rec else ""


def _held(root) -> tuple[dict, dict]:
    """In the collections now: ({source id: Counter(schema)} of the records whose `sources` name it,
    {collection: Counter(schema)} of its records)."""
    from hydra import collections_io

    def make():
        out: dict = {}
        held: dict = {}
        for f in sorted((Path(root) / layout.COLLECTIONS_DIR).glob("*.json")):
            try:
                recs = collections_io.read(f)[0] or []
            except (OSError, ValueError):
                recs = []
            for r in recs:
                if not isinstance(r, dict):
                    continue
                held.setdefault(f.stem, Counter())[r.get("schema") or ""] += 1
                for sid in (r.get("properties") or {}).get("sources") or ():
                    out.setdefault(str(sid), Counter())[r.get("schema") or ""] += 1
        return out, held
    stamp = lambda: gencache.files_stamp(sorted((Path(root) / layout.COLLECTIONS_DIR).glob("*.json")))
    return gencache.kept(root, "notify.held", make, authored=stamp)


def _history(root, marks: dict) -> dict:
    from hydra import collmeta, history
    out = {k: [] for k in HISTORY_KINDS}
    if not history.enabled(root):
        return out
    sid, n, passed = _head(root), 0, {k: False for k in HISTORY_KINDS}
    now = None
    while sid and n < WALK and any(len(out[k]) < LINES for k in HISTORY_KINDS):
        try:
            s = history.snap(root, sid)
        except SystemExit:
            break
        n += 1
        got = _classify(root, s)
        for k in HISTORY_KINDS:
            if (marks.get(k) or {}).get("h") == sid:
                passed[k] = True                # the step the reader had seen: it and those before it are read
        href = f"/changes/{sid}"
        if now is None and (got["src"] or got["col"]):
            now = _held(root)
        for x in got["src"]:
            out["src"].append({"t": x["t"], "m": _mini(now[0].get(x["id"], Counter()), True), "at": s["time"], "href": href,
                               "u": _unread(marks.get("src"), s["time"], passed=passed["src"])})
        for x in got["col"]:
            out["col"].append({"t": collmeta.collection_title(root, x["name"]), "m": _mini(now[1].get(x["name"], Counter()), True), "at": s["time"], "href": href,
                               "u": _unread(marks.get("col"), s["time"], passed=passed["col"])})
        for x in got["geo"]:
            out["geo"].append({"t": x["who"] or collmeta.collection_title(root, x["name"]), "m": x["m"], "at": s["time"],
                               "href": href, "u": _unread(marks.get("geo"), s["time"], passed=passed["geo"])})
        sid = s["parents"][0] if s.get("parents") else None
    return {k: v[:LINES] for k, v in out.items()}


# ---- review: the open questions ---------------------------------------------------------------------------------------

def _build_stamp(root):
    return gencache.files_stamp([Path(root) / layout.BUILD_YAML, Path(root) / layout.UNIVERSE_PARSED / "report.json"])


def _review_cards(root) -> list:
    """[(key, kind, schema)] of the open questions: made once per generation (the build raises them)."""
    def make():
        from hydra.wiki import reviewqueue
        try:
            cards = reviewqueue.cards(root)
        except (OSError, ValueError, KeyError, SystemExit):
            return []
        try:
            pages = reviewqueue._pages(Path(root))
        except (OSError, ValueError):
            pages = {}
        out = []
        for c in cards:
            side = c.get("ent") or c.get("a") or {}
            schema = side.get("schema") or ""
            if not schema and c.get("who"):
                schema = (pages.get((c["who"] or {}).get("h")) or {}).get("schema") or ""
            if not schema and c.get("type") == "ref":
                schema = (c.get("in") or {}).get("name") or ""
            out.append((str(c.get("key") or ""), str(c.get("g") or ""), schema))
        return out
    review_dir = Path(root) / layout.INTERNAL / "review"
    authored = lambda: gencache.files_stamp(sorted(review_dir.rglob("*.yaml"))) if review_dir.is_dir() else ()
    return gencache.kept(root, "notify.review", make, built=lambda: _build_stamp(root), authored=authored)


def _short(key: str) -> str:
    import hashlib
    return hashlib.blake2b(key.encode("utf-8"), digest_size=5).hexdigest()


def _review_keys(root) -> set:
    return {_short(k) for k, _, _ in _review_cards(root)}


def _review(root, marks: dict) -> tuple[int, list]:
    cards = _review_cards(root)
    if not cards:
        return 0, []
    seen_ = set((marks.get("rev") or {}).get("k") or ())
    try:
        at = datetime.fromtimestamp((Path(root) / layout.UNIVERSE_PARSED / "report.json").stat().st_mtime, timezone.utc)
    except OSError:
        at = None
    by: dict = {}
    for key, g, schema in cards:
        x = by.setdefault(g, {"all": Counter(), "new": 0})
        x["all"][schema] += 1
        if _short(key) not in seen_:
            x["new"] += 1
    lines = [{"t": REVIEW_LABEL.get(g, g.title()), "m": _mini(x["all"], False), "at": at.isoformat(timespec="seconds") if at else "",
              "u": x["new"] > 0, "href": f"/review#{g}"} for g, x in by.items()]
    lines.sort(key=lambda l: not l["u"])
    return sum(x["new"] for x in by.values()), lines[:LINES]


# ---- tasks, the rebuild, the save ------------------------------------------------------------------------------------

def _tasks(root, marks: dict) -> tuple[list, list]:
    """(Needs you, Done) lines: tasks blocked, tasks closed done."""
    from hydra import tasks
    d = tasks.tasks_dir(root)
    if not d.is_dir():
        return [], []
    ask, done = [], []
    try:
        rows = {r["id"]: r for r in tasks.list_tasks(root)}
    except (OSError, ValueError):
        return [], []
    for p in sorted(d.glob("*.md")):
        try:
            m = tasks.parse_task(p.read_text(encoding="utf-8"))["meta"]
        except (OSError, ValueError, KeyError):
            continue
        r = rows.get(m.get("id") or p.stem) or {}
        st = m.get("status") or "open"
        if st == "blocked" or (st != "done" and r.get("blocked")):
            at = m.get("closed_at") if st == "blocked" else (m.get("last_activity") or m.get("since"))
            mini = [["check", r.get("done", 0), False]] if r.get("done") else []
            mini += [["circle-dashed", r.get("open", 0), False]] if r.get("open") else []
            key = f"{m.get('id') or p.stem}@{_iso(at)}"
            ask.append({"t": m.get("title") or p.stem, "m": mini, "at": _iso(at), "href": "/tasks", "id": key,
                        "u": _new(marks.get("ask"), key)})
        elif st == "done" and m.get("closed_at"):
            key = f"{m.get('id') or p.stem}@{_iso(m['closed_at'])}"
            done.append({"t": m.get("title") or p.stem, "m": [["check", r.get("done", 0), False]] if r.get("done") else [],
                         "at": _iso(m["closed_at"]), "href": "/tasks", "id": key, "u": _new(marks.get("done"), key)})
    key = lambda l: l["at"]
    return sorted(ask, key=key, reverse=True)[:LINES], sorted(done, key=key, reverse=True)[:LINES]


def _rebuild(root, marks: dict) -> tuple[list, list]:
    """(Failed, Done) lines of the last rebuild behind the reader: a failure stays until a rebuild succeeds."""
    r = _pref(root, REBUILD_KEY)
    if r.get("result") not in ("built", "failed") or not r.get("at"):
        return [], []
    k = "err" if r["result"] == "failed" else "done"
    key = f"rebuild@{r['at']}"
    line = {"t": "Rebuild", "m": [], "at": _iso(r["at"]), "href": None, "id": key, "u": _new(marks.get(k), key)}
    return ([line], []) if k == "err" else ([], [line])


def _save(root) -> tuple[int, list]:
    """The steps since the last save, when the window bar's dot is lit (the same check: desktop.Desktop.pending)."""
    from hydra import history
    try:
        if not history.enabled(root):
            return 0, []
        top, last = history.head(root)[1], history.last_save(root)
        moved = bool(top) and (not last or history.snap(root, top)["files"] != history.snap(root, last)["files"])
        if not (moved or history.held_open(root)):
            return 0, []
        out, steps = [], history.steps_since(root, last)
        for s in steps[:LINES]:
            d = history.describe(root, s["id"])
            out.append({"t": d.get("message") or d["headline"], "m": [], "at": s["time"], "href": f"/changes/{s['id']}", "u": False})
        return max(1, len(steps)), out or [{"t": "Save", "m": [], "at": "", "href": None, "u": False}]
    except (OSError, SystemExit, KeyError):
        return 0, []


# ---- the whole ------------------------------------------------------------------------------------------------------

def _make(root, writable: bool) -> dict:
    marks = _marks(root)
    hist = _history(root, marks)
    ask, tdone = _tasks(root, marks)
    err, rdone = _rebuild(root, marks)
    rev_n, rev = _review(root, marks)
    save_n, save = _save(root) if writable else (0, [])
    lists = {"err": err, "ask": ask, "done": sorted(rdone + tdone, key=lambda l: l["at"], reverse=True)[:LINES],
             **hist, "rev": rev, "save": save}
    types = {}
    for k in MENU:
        lines = lists.get(k) or []
        n = rev_n if k == "rev" else save_n if k == "save" else sum(1 for l in lines if l["u"])
        if n:
            types[k] = {"n": n, "lines": lines}
    tokens = {t for x in types.values() for l in x["lines"] for t, _, _ in l["m"]} | {TYPE_ICON[k] for k in TYPE_ICON}
    from hydra.wiki import icons
    return {"gen": gencache.generation(root), "top": next((k for k in BADGE if k in types), ""),
            "order": [k for k in MENU if k in types], "types": types,
            "icons": {t: icons.svg(root, t, 16) or icons.svg(root, "circle-dashed", 16) for t in sorted(tokens)}}


def state(root, writable: bool = True) -> dict:
    """What waits, kept for the generation; read again when the history head, the marks or the tasks move."""
    root = Path(root)
    tdir = root / layout.TASKS_DIR

    def authored():
        from hydra.wiki import uiprefs
        prefs = uiprefs.load(root)
        return (_head(root), prefs.get(SEEN_KEY), prefs.get(REBUILD_KEY),
                gencache.files_stamp(sorted(tdir.glob("*.md"))) if tdir.is_dir() else ())
    return gencache.kept(root, f"notify.state.{int(bool(writable))}", lambda: _make(root, writable),
                         built=lambda: _build_stamp(root), authored=authored)

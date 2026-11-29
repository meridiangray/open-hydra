"""samepages.py: snapshot every page the wiki draws for an archive, and compare two snapshots.

    samepages.py snap DIR [--demo mapsaud | --archive PATH] [--entities N] [--no-static]
    samepages.py diff BEFORE AFTER [--show 3]
    samepages.py snap DIR --sample          # about 15 pages and their timings (the quick check; no static export)
    samepages.py times B1,B2,B3 A1,A2,A3    # median cold/repeat times of the key pages; fails when >10% slower

The check behind each mechanical move (hydra-docs plans/modularization.md §5): snap before, move, snap after, diff.
`snap` copies the archive (`archive-demos/<demo>`, or `--archive`) into a new temp folder (the original is never
touched; `.hydra/cache` is left out), brings the copy's build up to this code the way an open does, writes the static
export (`export.site`, every file), then starts the live wiki in this process (`site.serve(copy, 0)` on a thread, port
0, shut down at the end, the way the tests serve it) and fetches a fixed list of addresses: every page of the router's
GET chain that needs no form (home, the views, the index and admin pages, the JSON the pages ask for), every listed
entry as `/e/` and `/talk/` (`--entities N` caps it), each category, name and year page, the first changes, a
missing page, and every `/a/`, `/flag/`, `/brand/` and `/media/` address those pages name. Writes are not exercised;
the suite covers them. Each body is normalised (`NORMALISE`) and saved under DIR, and DIR/index.json records each
address's status, Content-Type, ETag, Location and SHA-256.

`diff` lists the addresses whose record differs or that only one side has, with a short unified diff of the first
`--show` bodies; it exits 1 when anything differs. Two snaps of unchanged code give no diff: anything that varied
between two runs is in `NORMALISE`, `SNAP_TIME` or `NORMALISE_ETAG` with the reason, or fixed by `SEED`. Machine folders (config,
register) are fresh temp folders, the warm-up is off (`HYDRA_NO_WARM`) and place work runs in place
(`HYDRA_NO_WORKER`), so no background pass races the fetches. Run it under WSL like every other check:

    ~/.venvs/hydra/bin/python scripts/samepages.py snap /home/manager/sp/before
    ~/.venvs/hydra/bin/python scripts/samepages.py diff /home/manager/sp/before /home/manager/sp/after
"""
from __future__ import annotations

import argparse
import datetime
import difflib
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMOS = ROOT / "archive-demos"

# (pattern, replacement, why it varies between two runs of the same code). `{root}`, `{tmp}`, `{pkg}` and `{port}`
# are filled per snap; the archive copy (`{root}`) is inside `{tmp}`, so it goes first.
NORMALISE = [
    (r"{root}", "<ARCHIVE>", "the archive copy lives in a new temp folder each snap"),
    (r"{tmp}", "<TMP>", "the snap's temp folder (machine config and register)"),
    (r"{pkg}", "<HYDRA>", "the hydra package's folder (the Bazaar names its built-in registry): another checkout or a "
                          "frozen copy of src/ sits elsewhere"),
    (r"(?:127\.0\.0\.1|localhost):{port}\b", "<HOST>", "the live wiki listens on a free port (port 0)"),
]
# an ISO time at or after the snap began becomes <SNAP-TIME>: the snap's own build stamps it (/notifications.json's
# review lines carry report.json's mtime); earlier times (the archive's history) are kept
SNAP_TIME = re.compile(r"\b\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?\b")
# the same, for the ETag header only
NORMALISE_ETAG = [
    (r'^"m([0-9a-f]+)-[0-9a-f]+"$', r'"m\1-<MTIME>"', "/media/ ETags are a file's size and mtime; each snap's build "
                                                     "writes universe/.parsed/media afresh"),
]
# Not a pattern: a snap runs with PYTHONHASHSEED=0 (it restarts itself with it), because the wiki orders some ties by
# set iteration, which follows the string hash seed (/collections' bars of equal size, /labelling/types.json, the
# views' side data): without it two runs of the same code differ there.
SEED = "0"

TEXT_TYPES = ("text/", "application/json", "application/javascript", "image/svg+xml")
TEXT_SUFFIXES = {".html", ".css", ".js", ".mjs", ".json", ".svg", ".txt", ".md", ".yaml"}
FIXED = ["/", "/graph", "/org", "/map", "/atlas", "/timeline", "/radial", "/review", "/collections", "/sources",
         "/labelling", "/domains", "/browse", "/maintenance", "/groups", "/current", "/settings", "/settings/archive",
         "/symbology", "/bazaar", "/tasks", "/changes", "/years", "/search?q=a", "/search.json", "/wiki.css",
         "/labelling/types.json", "/review.json", "/notifications.json", "/favorites.json", "/themes.json",
         "/ui/settings.json", "/ui/settings.js", "/chat/options", "/act/find?q=a", "/symbology/icons?q=a",
         "/labelling/places?q=a", "/geo/entries?q=a", "/geo/basemap.json", "/geo/geomap.js", "/geo/geodraw.js",
         "/no-such-page", "/e/no-such-entry"]
PER_ENTRY = ["/card/{b}.json", "/act/entry/{b}.json", "/labelling/card/{b}.json", "/labelling/geo/{b}.json",
             "/labelling/org/{b}.json", "/suggest/{b}.json", "/suggest/{b}.band", "/chat/log?b={b}"]
PER_ENTRY_MAX = 10                       # the JSON an entry's page asks for: the first 10 entries
FOUND = re.compile(r"""(?<![\w/.])/(?:a|flag|brand|media)/[^\s"'<>()\\?#]+""")
# --sample: the owner's "just a few pages" check (2026-11-25); the entries, a talk page and a category are added in _live
SAMPLE = ["/", "/browse", "/collections", "/labelling/types.json", "/org", "/graph", "/timeline", "/symbology", "/tasks",
          "/search.json?q=a"]
# the pages `times` compares (the plan's §3b): the entries are filled in by the snap (times.json names them)
KEY_FIXED = ["/", "/org", "/graph", "/timeline", "/collections", "/labelling/types.json"]
CHANGE = re.compile(r"""/changes/([^\s"'<>/?#]+)""")


def _norm(text: str, subs) -> str:
    for rx, rep in subs:
        text = rx.sub(rep, text)
    return text


def _subs(root: Path, tmp: Path, port: int, since: float):
    import hydra
    pkg, out = Path(hydra.__file__).resolve().parent, []
    for pat, rep, _ in NORMALISE:
        pat = pat.replace("{root}", re.escape(str(root))).replace("{tmp}", re.escape(str(tmp))).replace("{port}", str(port))
        pat = pat.replace("{pkg}", re.escape(str(pkg)))
        out.append((re.compile(pat), rep))

    def snap_time(m):
        try:
            t = datetime.datetime.fromisoformat(m.group(0).replace("Z", "+00:00"))
        except ValueError:
            return m.group(0)
        return "<SNAP-TIME>" if t.astimezone().timestamp() >= since else m.group(0)
    out.append((SNAP_TIME, snap_time))
    return out


ETAG_SUBS = [(re.compile(p), r) for p, r, _ in NORMALISE_ETAG]


def _is_text(ctype: str, name: str = "") -> bool:
    return ctype.startswith(TEXT_TYPES) or Path(name).suffix.lower() in TEXT_SUFFIXES


def _file_name(addr: str) -> str:
    q = urllib.parse.quote(addr.lstrip("/") or "index", safe="")
    return q if len(q) < 150 else q[:110] + "~" + hashlib.sha256(addr.encode()).hexdigest()[:16]


class Snap:
    def __init__(self, out: Path, subs):
        self.out, self.subs, self.index = out, subs, {}

    def keep(self, key: str, body: bytes, status=200, ctype="", etag=None, location=None, name=""):
        if body and _is_text(ctype, name or key):
            body = _norm(body.decode("utf-8", "replace"), self.subs).encode("utf-8")
        if location:
            location = _norm(location, self.subs)
        if etag:
            etag = _norm(_norm(etag, self.subs), ETAG_SUBS)
        f = self.out / "bodies" / _file_name(key)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(body)
        self.index[key] = {"status": status, "type": ctype, "etag": etag, "location": location,
                           "sha256": hashlib.sha256(body).hexdigest(), "file": f.name, "text": _is_text(ctype, name or key)}
        return body


def _copy(src: Path, dst: Path) -> None:
    def skip(d, names):
        rel = Path(d).relative_to(src).as_posix()
        return [n for n in names if n == "__pycache__" or (rel == ".hydra" and n == "cache")]
    shutil.copytree(src, dst, ignore=skip)


def _bring_up_to_date(root: Path) -> str:
    from hydra.build import rebuilder, run as build
    from hydra.universe import build as ubuild
    a, p = rebuilder.stale(root)
    if a:
        build.build_archive(root)
    if a or p:
        ubuild.build(root)
    return "archive and pages" if a else "pages" if p else "nothing"


def _static(root: Path, tmp: Path, snap: Snap) -> int:
    from hydra.wiki import export
    out = tmp / "site"
    export.site(root, out)
    n = 0
    for f in sorted(out.rglob("*")):
        if f.is_file():
            snap.keep("static:" + f.relative_to(out).as_posix(), f.read_bytes(), name=f.name)
            n += 1
    return n


def _rss_mb() -> float:
    """This process's resident memory now, in MB (Linux; 0 where /proc is missing)."""
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return 0.0


def _peak_mb() -> float:
    try:
        import resource
        return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)      # KB on Linux
    except ImportError:
        return 0.0


def _live(root: Path, tmp: Path, snap: Snap, entities: int | None, since: float, times: dict | None = None,
          sample: bool = False) -> int:
    from hydra.wiki import site
    from hydra.wiki.links import Links
    began = time.perf_counter()
    httpd, wiki = site.serve(root, 0, writable=True)
    if times is not None:
        times["startup_s"], times["rss_start_mb"] = round(time.perf_counter() - began, 3), _rss_mb()
        times["pages"] = {}
    threading.Thread(target=httpd.serve_forever, daemon=True, name="samepages").start()
    port = httpd.server_port
    snap.subs = _subs(root, tmp, port, since)
    try:
        L = Links(static=False)
        listed = sorted(wiki.listed)
        # the entries the timings and the sample name, read from the model (not fetched, so no page is warmed first):
        # the most-linked (most pages naming it), a portrait one, and a plain one (no images, the middle of the list)
        most = max(listed, key=lambda b: (len(wiki.back.get(b, ())), b))
        portrait = next((b for b in listed if wiki.pages[b].get("images")), listed[0])
        plain = next((b for b in listed[len(listed) // 2:] if not wiki.pages[b].get("images")), listed[0])
        if sample:
            kind, key = sorted(wiki.cats)[0]
            todo = list(SAMPLE) + [L.page(plain), L.page(most), L.page(portrait), L.talk(plain), L.cat(kind, key)]
        else:
            bodies = listed if entities is None else listed[:entities]
            todo = list(FIXED)
            for b in bodies:
                todo += [L.page(b), L.talk(b)]
            for b in listed[:PER_ENTRY_MAX]:
                todo += [p.format(b=urllib.parse.quote(b, safe="")) for p in PER_ENTRY]
            todo += [L.cat(kind, key) for kind, key in sorted(wiki.cats)]
            todo += [L.name(k) for k, bs in sorted(wiki.names.items()) if len(bs) > 1]
            todo += [L.year(y) for y in sorted(wiki.years)]
        seen, found = set(), set()
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=300)

        def fetch(addr):
            began = time.perf_counter()
            conn.request("GET", addr, headers={"Accept-Encoding": "identity"})
            r = conn.getresponse()
            body = r.read()
            return r, body, time.perf_counter() - began

        def get(addr):
            r, body, cold = fetch(addr)
            ctype = r.getheader("Content-Type") or ""
            kept = snap.keep(addr, body, r.status, ctype, r.getheader("ETag"), r.getheader("Location"))
            if times is not None:                                  # timings only: never part of the byte comparison
                _, again, warm = fetch(addr)                       # a repeat visit, straight after the first
                times["pages"][addr] = {"cold_ms": round(cold * 1000, 2), "warm_ms": round(warm * 1000, 2),
                                        "repeat_same": again == body}
            if _is_text(ctype) and not addr.startswith("/a/"):
                text = kept.decode("utf-8", "replace")
                found.update(FOUND.findall(text))
                if addr == "/changes" and not sample:
                    todo.extend(f"/changes/{c}" for c in sorted(set(CHANGE.findall(text)))[:5])

        while todo:
            addr = todo.pop(0)
            if addr not in seen:
                seen.add(addr)
                get(addr)
            if not todo and not sample:
                todo.extend(sorted(a for a in found if a not in seen))
        conn.close()
        if times is not None:
            times["most_linked"], times["plain_entry"] = L.page(most), L.page(plain)
            times["peak_mb"] = _peak_mb()
    finally:
        httpd.shutdown()
        httpd.server_close()
    return len(seen)


def snap(args) -> int:
    seed = str(args.seed)                                    # --seed N (default SEED): the same code, the same set order
    if os.environ.get("PYTHONHASHSEED") != seed:
        return subprocess.run([sys.executable, __file__, *sys.argv[1:]], env={**os.environ, "PYTHONHASHSEED": seed}).returncode
    began, since = time.monotonic(), time.time() - 2
    out = Path(args.dir)
    if out.exists() and any(out.iterdir()):
        if not (out / "index.json").is_file():
            sys.exit(f"samepages: {out} is not empty and holds no snapshot; name a new folder")
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    src = Path(args.archive) if args.archive else DEMOS / args.demo
    if not (src / "hydra.yaml").is_file():
        sys.exit(f"samepages: {src} is not an archive")
    tmp = Path(tempfile.mkdtemp(prefix="samepages-"))
    for var, sub in (("HYDRA_CONFIG_DIR", "config"), ("HYDRA_REGISTER_DIR", "register")):
        os.environ[var] = str(tmp / sub)
    os.environ["HYDRA_NO_WARM"] = "1"
    os.environ["HYDRA_NO_WORKER"] = "1"
    os.environ.pop("HYDRA_DEV", None)
    root = tmp / "archive"
    try:
        _copy(src, root)
        built = _bring_up_to_date(root)
        s = Snap(out, _subs(root, tmp, 0, since))
        n_static = 0 if args.no_static or args.sample else _static(root, tmp, s)
        timing = {} if args.times or args.sample else None
        n_live = _live(root, tmp, s, args.entities, since, timing, args.sample)
        meta = {"archive": str(src), "built": built, "static": n_static, "live": n_live, "sample": args.sample,
                "seconds": round(time.monotonic() - began, 1)}
        (out / "index.json").write_text(json.dumps({"meta": meta, "pages": s.index}, indent=1, sort_keys=True),
                                        encoding="utf-8")
        if timing is not None:                       # beside the snapshot, never read by `diff`
            (out / "timings.json").write_text(json.dumps(timing, indent=1, sort_keys=True), encoding="utf-8")
        print(f"samepages: {n_static} static files, {n_live} live addresses -> {out} "
              f"(rebuilt {built}; {meta['seconds']} s)")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def diff(args) -> int:
    a_dir, b_dir = Path(args.before), Path(args.after)
    a = json.loads((a_dir / "index.json").read_text(encoding="utf-8"))["pages"]
    b = json.loads((b_dir / "index.json").read_text(encoding="utf-8"))["pages"]
    fields = ("status", "type", "etag", "location", "sha256")
    only_a, only_b = sorted(set(a) - set(b)), sorted(set(b) - set(a))
    changed = [k for k in sorted(set(a) & set(b)) if any(a[k][f] != b[k][f] for f in fields)]
    for k in only_a:
        print(f"- only in {a_dir.name}: {k}")
    for k in only_b:
        print(f"+ only in {b_dir.name}: {k}")
    for k in changed:
        what = [f for f in fields if a[k][f] != b[k][f]]
        print(f"~ {k}: {', '.join(what)}" + "".join(f"  [{f}: {a[k][f]} -> {b[k][f]}]" for f in what if f != "sha256"))
    for k in changed[:args.show]:
        if not (a[k]["text"] and b[k]["text"]) or a[k]["sha256"] == b[k]["sha256"]:
            continue
        old = (a_dir / "bodies" / a[k]["file"]).read_text(encoding="utf-8", errors="replace")
        new = (b_dir / "bodies" / b[k]["file"]).read_text(encoding="utf-8", errors="replace")
        split = lambda s: re.sub(r"(>)(<)", "\\1\n\\2", s).splitlines()       # one tag a line, so a diff of one-line HTML reads
        lines = list(difflib.unified_diff(split(old), split(new), f"{a_dir.name}{k}", f"{b_dir.name}{k}", n=1, lineterm=""))
        print("\n".join(line[:200] for line in lines[:args.lines]))
        if len(lines) > args.lines:
            print(f"... {len(lines) - args.lines} more diff lines")
    n = len(only_a) + len(only_b) + len(changed)
    print(f"samepages: {n} of {len(set(a) | set(b))} addresses differ")
    return 1 if n else 0


def _median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if len(xs) % 2 else (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2


def _runs(arg: str):
    """A comma-separated list of snapshot folders -> their timings.json records."""
    return [json.loads((Path(d) / "timings.json").read_text(encoding="utf-8")) for d in arg.split(",") if d]


def times(args) -> int:
    """Median cold and repeat time of the key pages (and start-up and memory) over each side's runs; exit 1 when a
    median is more than --limit percent slower after, beyond --floor ms (a page of a few ms swings more than that)."""
    before, after = _runs(args.before), _runs(args.after)
    keys = [("home", "/"), ("plain entry", before[0]["plain_entry"]), ("most-linked", before[0]["most_linked"])]
    keys += [(n, a) for n, a in (("org chart", "/org"), ("graph", "/graph"), ("timeline", "/timeline"),
                                 ("collections", "/collections"), ("types.json", "/labelling/types.json"))]
    rows, bad = [], 0
    for name, addr in keys:
        for field, label in (("cold_ms", "cold"), ("warm_ms", "repeat")):
            if not all(addr in r["pages"] for r in before + after):
                continue
            b, a = _median(r["pages"][addr][field] for r in before), _median(r["pages"][addr][field] for r in after)
            slow = a > b * (1 + args.limit / 100) and a - b > args.floor
            bad += slow
            rows.append(f"{name:12} {label:7} {b:9.1f} ms -> {a:9.1f} ms  {(a / b - 1) * 100 if b else 0:+6.1f}%"
                        + ("   SLOWER" if slow else ""))
    for field, label, unit in (("startup_s", "start-up", "s"), ("rss_start_mb", "memory at start", "MB"),
                               ("peak_mb", "peak memory", "MB")):
        b, a = _median(r[field] for r in before), _median(r[field] for r in after)
        slow = field != "rss_start_mb" and a > b * (1 + args.limit / 100) and (a - b) > (args.floor / 1000 if unit == "s" else 1)
        bad += slow
        rows.append(f"{label:20} {b:9.2f} {unit} -> {a:9.2f} {unit}  {(a / b - 1) * 100 if b else 0:+6.1f}%"
                    + ("   SLOWER" if slow else ""))
    print("\n".join(rows))
    print(f"samepages times: {bad} over the limit (medians of {len(before)} before, {len(after)} after)")
    return 1 if bad else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="samepages.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("snap", help="write a snapshot of every page into DIR")
    s.add_argument("dir")
    s.add_argument("--demo", default="mapsaud", help="an archive under archive-demos/ (default mapsaud)")
    s.add_argument("--archive", help="any archive folder instead (it is copied, never written)")
    s.add_argument("--entities", type=int, help="fetch only the first N listed entries live (default: all)")
    s.add_argument("--no-static", action="store_true", help="skip the static export")
    s.add_argument("--seed", type=int, default=int(SEED), help="PYTHONHASHSEED of the snap (default 0)")
    s.add_argument("--sample", action="store_true",
                   help="only about 15 pages (SAMPLE, three entries, a talk page, a category): no static export, no crawl; "
                        "also writes timings.json")
    s.add_argument("--times", action="store_true",
                   help="also write DIR/timings.json: each address's first (cold) and repeat time, start-up time, memory")
    t = sub.add_parser("times", help="compare the key pages' median times of two sides (each a comma-separated list of snapshots)")
    t.add_argument("before")
    t.add_argument("after")
    t.add_argument("--limit", type=float, default=10, help="percent slower that fails (default 10)")
    t.add_argument("--floor", type=float, default=15, help="ignore a rise under this many ms (default 15)")
    d = sub.add_parser("diff", help="list the addresses that differ between two snapshots")
    d.add_argument("before")
    d.add_argument("after")
    d.add_argument("--show", type=int, default=3, help="unified diffs of the first N differing bodies (default 3)")
    d.add_argument("--lines", type=int, default=40, help="lines of each diff shown (default 40)")
    a = ap.parse_args(argv)
    return {"snap": snap, "diff": diff, "times": times}[a.cmd](a)


if __name__ == "__main__":
    raise SystemExit(main())

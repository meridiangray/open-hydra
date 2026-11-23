"""Docs manager: a local web app to edit guide/docs one section at a time and track progress.

    python guide/docsmgr/server.py [--port N] [--no-open]

Pages are the Markdown files under guide/docs, in mkdocs.yml's nav order. Each heading section is
one editable unit. Progress lives in guide/docs-status.yaml, never in the pages:

    status      draft | review | verified   (what a person decided)
    shown as    + "edited"  when a verified section's text changed since it was verified
                + "stale"   when a code file it describes, or an example it embeds, changed since
    code        files (relative to hydra-git) the section describes; their hash is kept at verification
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import segments  # noqa: E402

HERE = Path(__file__).resolve().parent
GUIDE = HERE.parent
ROOT = GUIDE.parent
DOCS = GUIDE / "docs"
STATUS = GUIDE / "docs-status.yaml"
STATES = ("draft", "review", "verified")
LOCK = threading.RLock()
JOB = {"running": False, "log": ""}


# ---- pages ------------------------------------------------------------------------------------

def nav_order() -> list[tuple[str, str]]:
    """[(section, page)] in mkdocs.yml's nav order, then any page the nav does not list."""
    out = []

    def walk(items, section):
        for item in items:
            if isinstance(item, dict):
                for title, v in item.items():
                    if isinstance(v, str):
                        out.append((section, v))
                    else:
                        walk(v, title)
    try:
        cfg = yaml.load((ROOT / "mkdocs.yml").read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        walk(cfg.get("nav") or [], "")
    except Exception:
        pass
    listed = {p for _, p in out}
    for f in sorted(DOCS.rglob("*.md")):
        rel = f.relative_to(DOCS).as_posix()
        if rel not in listed:
            out.append(("Not in nav", rel))
    return [(s, p) for s, p in out if (DOCS / p).is_file()]


def page_path(rel: str) -> Path:
    if rel not in {p for _, p in nav_order()}:
        raise KeyError(f"No such page: {rel}")
    return DOCS / rel


def page_segments(rel: str) -> list[segments.Segment]:
    return segments.split(rel, segments.read_lines(page_path(rel)))


# ---- status sidecar -----------------------------------------------------------------------------

def load_status() -> dict:
    try:
        data = yaml.safe_load(STATUS.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        data = {}
    data.setdefault("sections", {})
    data.setdefault("examples", {"checked_at": None, "changed": []})
    data.setdefault("todos", [])
    return data


def save_status(data: dict) -> None:
    tmp = STATUS.with_suffix(".tmp")
    tmp.write_text("# Docs manager progress. Edit through guide/docsmgr/server.py.\n" +
                   yaml.safe_dump(data, sort_keys=True, allow_unicode=True, width=100), encoding="utf-8")
    tmp.replace(STATUS)


def code_hash(paths: list[str]) -> str | None:
    h = hashlib.sha1()
    for p in sorted(paths):
        f = (ROOT / p).resolve()
        if ROOT not in f.parents or not f.is_file():
            return None
        h.update(p.encode() + b"\0" + f.read_bytes().replace(b"\r\n", b"\n"))
    return h.hexdigest()[:12]


def effective(seg: segments.Segment, rec: dict, examples_changed: set[str]) -> dict:
    state = rec.get("status", "draft")
    flags = []
    if state == "verified":
        if rec.get("hash") != seg.hash:
            flags.append("edited")
        code = rec.get("code") or []
        if code and rec.get("code_hash") != code_hash(code):
            flags.append("stale: code changed")
        if any(n in examples_changed for n in seg.snippets):
            flags.append("stale: example changed")
    return {"id": seg.id, "title": seg.title, "level": seg.level, "status": state, "flags": flags,
            "code": rec.get("code") or [], "note": rec.get("note") or "",
            "verified_at": rec.get("verified_at"), "snippets": seg.snippets,
            "lines": seg.text.count("\n") + 1}


def overview() -> dict:
    data = load_status()
    changed = {Path(n).name for n in data["examples"].get("changed") or []}
    pages, total = [], {"draft": 0, "review": 0, "verified": 0, "flagged": 0}
    for section, rel in nav_order():
        segs = page_segments(rel)
        rows = [effective(s, data["sections"].get(s.id, {}), changed) for s in segs]
        counts = {"draft": 0, "review": 0, "verified": 0, "flagged": 0}
        for r in rows:
            if r["flags"]:
                counts["flagged"] += 1
            else:
                counts[r["status"]] += 1
        for k, v in counts.items():
            total[k] += v
        pages.append({"section": section, "page": rel, "counts": counts, "sections": len(rows),
                      "title": next((r["title"] for r in rows if r["level"] == 1), rel)})
    return {"pages": pages, "total": total, "examples": data["examples"], "orphans": orphans(data)}


def orphans(data: dict) -> list[str]:
    ids = {s.id for _, rel in nav_order() for s in page_segments(rel)}
    return sorted(k for k in data["sections"] if k not in ids)


# ---- rendering ----------------------------------------------------------------------------------

def render(text: str) -> str:
    import markdown
    exts = ["admonition", "def_list", "tables", "toc", "pymdownx.details", "pymdownx.tabbed",
            "pymdownx.superfences", "pymdownx.snippets"]
    cfg = {"pymdownx.snippets": {"base_path": [str(DOCS / "examples")], "check_paths": False},
           "pymdownx.tabbed": {"alternate_style": True}}
    return markdown.markdown(text, extensions=exts, extension_configs=cfg)


# ---- checks -------------------------------------------------------------------------------------

def command_coverage() -> dict:
    """hydra-ctl's commands that no page mentions as `hydra-ctl <command>` or `<command>`."""
    out = subprocess.run([sys.executable, "-m", "hydra", "--help"], capture_output=True, text=True,
                         encoding="utf-8", cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT / "src")})
    cmds = re.findall(r"^  ([a-z][a-z-]*)\s{2,}\S", out.stdout, re.M)
    text = "\n".join(f.read_text(encoding="utf-8") for f in DOCS.rglob("*.md"))
    missing = [c for c in cmds if not re.search(rf"hydra-ctl {re.escape(c)}\b|`{re.escape(c)}`|^#+ {re.escape(c)}\b", text, re.M)]
    return {"commands": cmds, "undocumented": missing, "error": out.stderr.strip()[-300:] if not cmds else ""}


def run_job(name: str, args: list[str], after=None) -> None:
    def work():
        try:
            r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", cwd=ROOT,
                               env={**__import__("os").environ, "NO_MKDOCS_2_WARNING": "1"})
            JOB["log"] = (r.stdout + r.stderr)[-6000:]
            JOB["code"] = r.returncode
            if after:
                after(r)
        except Exception as exc:                       # noqa: BLE001 - shown to the user
            JOB["log"], JOB["code"] = str(exc), 1
        finally:
            JOB["running"] = False
    with LOCK:
        if JOB["running"]:
            raise RuntimeError(f"{JOB.get('name')} is still running")
        JOB.update(running=True, name=name, log="", code=None)
    threading.Thread(target=work, daemon=True).start()


def after_examples(r) -> None:
    changed = re.findall(r"^changed: (\S+)", r.stdout, re.M)
    with LOCK:
        data = load_status()
        data["examples"] = {"checked_at": now(), "changed": changed}
        save_status(data)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---- http ---------------------------------------------------------------------------------------

def make_server(port=0):
    token = secrets.token_urlsafe(24)

    class H(BaseHTTPRequestHandler):
        def send(self, code, body, ctype="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype + ("; charset=utf-8" if "text" in ctype or "json" in ctype else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def host_ok(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_address[1]}"

        def do_GET(self):
            if not self.host_ok():
                return self.send(403, {"error": "Forbidden"})
            from urllib.parse import urlsplit, parse_qs
            u = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/":
                    html = (HERE / "index.html").read_text(encoding="utf-8").replace("__TOKEN__", token)
                    return self.send(200, html.encode("utf-8"), "text/html")
                if u.path == "/api/overview":
                    with LOCK:
                        return self.send(200, overview())
                if u.path == "/api/page":
                    with LOCK:
                        data = load_status()
                        changed = {Path(n).name for n in data["examples"].get("changed") or []}
                        segs = page_segments(q["page"])
                        return self.send(200, {"page": q["page"], "sections": [
                            {**effective(s, data["sections"].get(s.id, {}), changed), "text": s.text,
                             "hash": s.hash} for s in segs]})
                if u.path == "/api/todos":
                    with LOCK:
                        return self.send(200, {"todos": load_status()["todos"]})
                if u.path == "/api/job":
                    return self.send(200, dict(JOB))
                if u.path == "/api/coverage":
                    return self.send(200, command_coverage())
                return self.send(404, {"error": "Not found"})
            except KeyError as exc:
                return self.send(404, {"error": str(exc).strip("'\"")})

        def do_POST(self):
            if not self.host_ok() or self.headers.get("X-Docs-Token") != token:
                return self.send(403, {"error": "Unauthorized"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 <= size <= 1_000_000:
                    return self.send(413, {"error": "Request too large"})
                d = json.loads(self.rfile.read(size) or b"{}")
                with LOCK:
                    return self.send(200, self.dispatch(self.path, d))
            except (KeyError, ValueError, RuntimeError, OSError) as exc:
                return self.send(400, {"error": str(exc).strip("'\"")})

        def dispatch(self, path, d):
            if path == "/api/preview":
                return {"html": render(str(d.get("text", "")))}
            if path == "/api/save":
                page, sid = d["page"], d["id"]
                before = {x.id for x in page_segments(page)}
                new = segments.replace(page_path(page), page, sid, d["hash"], str(d["text"]))
                data = load_status()
                gone = (before - {x.id for x in new})
                added = ({x.id for x in new} - before)
                if len(gone) == 1 and len(added) == 1 and sid in gone and sid in data["sections"]:
                    data["sections"][next(iter(added))] = data["sections"].pop(sid)   # a renamed heading keeps its record
                    save_status(data)
                return {"ok": True, "sections": [s.id for s in new]}
            if path == "/api/status":
                sid, state = d["id"], d["status"]
                if state not in STATES:
                    raise ValueError(f"status must be one of {', '.join(STATES)}")
                segs = {s.id: s for s in page_segments(d["page"])}
                if sid not in segs:
                    raise KeyError("That section no longer exists")
                data = load_status()
                rec = data["sections"].setdefault(sid, {})
                code = [str(c).strip().replace("\\", "/") for c in d.get("code", rec.get("code") or []) if str(c).strip()]
                for c in code:
                    f = (ROOT / c).resolve()
                    if ROOT not in f.parents or not f.is_file():
                        raise ValueError(f"No such code file: {c}")
                rec.update(status=state, code=code, note=str(d.get("note", rec.get("note") or "")).strip())
                if state == "verified":
                    rec.update(hash=segs[sid].hash, verified_at=now(), code_hash=code_hash(code) if code else None)
                else:
                    for k in ("hash", "verified_at", "code_hash"):
                        rec.pop(k, None)
                if state == "draft" and not rec.get("code") and not rec.get("note"):
                    data["sections"].pop(sid, None)
                save_status(data)
                return {"ok": True}
            if path == "/api/check/examples":
                run_job("examples", [sys.executable, str(GUIDE / "scripts" / "examples.py"), "--check"], after_examples)
                return {"ok": True}
            if path == "/api/check/build":
                run_job("mkdocs build --strict", [sys.executable, "-m", "mkdocs", "build", "--strict", "-q", "-d",
                                                  str(Path(__import__("tempfile").gettempdir()) / "hydra-docs-site")])
                return {"ok": True}
            if path.startswith("/api/todo/"):
                data = load_status()
                todos, op = data["todos"], path.rsplit("/", 1)[1]
                if op == "add":
                    text = str(d.get("text", "")).strip()
                    if not text:
                        raise ValueError("Write a note first")
                    page = d.get("page") or None
                    if page:
                        page_path(page)
                    todos.append({"id": secrets.token_hex(4), "text": text[:500], "page": page,
                                  "done": False, "created": now()})
                else:
                    t = next((x for x in todos if x["id"] == d.get("id")), None)
                    if t is None:
                        raise KeyError("That note no longer exists")
                    if op == "toggle":
                        t["done"] = not t["done"]
                        t["done_at"] = now() if t["done"] else None
                    elif op == "delete":
                        todos.remove(t)
                    elif op == "edit":
                        t["text"] = str(d.get("text", "")).strip()[:500] or t["text"]
                    else:
                        raise KeyError("Not found")
                save_status(data)
                return {"todos": data["todos"]}
            if path == "/api/prune":
                data = load_status()
                for k in orphans(data):
                    data["sections"].pop(k, None)
                save_status(data)
                return {"ok": True}
            raise KeyError("Not found")

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), H)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Edit and track guide/docs one section at a time.")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args(argv)
    server = make_server(a.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"Docs manager: {url}  (Ctrl+C stops)")
    if not a.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

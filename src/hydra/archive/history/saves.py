"""history/saves.py — saves: snapshots with `kind: "save"` that fold the steps since the previous one; their
canonical JSON and optional signature; the changes a save holds back; `export_git` (the saves as git commits).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from hydra.machine import userdirs
from hydra.archive import layout
from hydra.archive.history import store, read


# ---------------------------------------------------------------------- saves
# A save is a snapshot with `kind: "save"`; the steps (auto snapshots) since the previous one fold under it.

def is_save(s: dict) -> bool:
    return s.get("kind") == "save"


def last_save(root) -> str | None:
    """The newest save on the current line (first parents from HEAD), or None."""
    sid = store.head(root)[1]
    while sid:
        s = store.snap(root, sid)
        if is_save(s):
            return sid
        sid = s["parents"][0] if s["parents"] else None
    return None


def steps_since(root, since: str | None, top: str | None = None) -> list[dict]:
    """The snapshots from `top` (default HEAD) back to, not including, `since` or the next save down:
    newest first, first parents. A save at `top` itself is not a step."""
    sid, out = top or store.head(root)[1], []
    while sid and sid != since:
        s = store.snap(root, sid)
        if is_save(s):
            break
        out.append(s)
        sid = s["parents"][0] if s["parents"] else None
    return out


def _name_of(rec: dict | None, rid: str) -> str:
    p = (rec or {}).get("properties") or {}
    n = p.get("name") or p.get("title") or []
    return str(n[0]) if n and n[0] else rid


def since_last_save(root) -> dict:
    """What a save made now would cover: {dirty, since, steps: [{id, time, author, message}], entities:
    [{collection, path, id, name, change}], sources: [id], summary}. The entities are the records added,
    changed or removed per collection, read the way `describe` reads a snapshot."""
    since = last_save(root)
    top = store.head(root)[1]
    steps = steps_since(root, since)
    out = {"dirty": False, "since": since, "steps": [{k: s.get(k, "") for k in ("id", "time", "author", "message")}
                                                   for s in steps], "entities": [], "sources": [], "summary": ""}
    if not top:
        return out
    fa = store.snap(root, since)["files"] if since else {}
    fb = store.current_files(root, keep_index=False)          # a preview writes nothing
    out["dirty"] = bool(steps) or fa != fb
    tally = {"added": 0, "changed": 0, "removed": 0}
    for c in read._diff_files(root, fa, fb):
        r = c.get("records")
        if not r:
            continue
        if c["path"].startswith(layout.SOURCE_ENTRIES + "/"):
            out["sources"] += r["added"]
            continue
        now = read._records(store.get(root, fb[c["path"]])) if c["path"] in fb else {}
        before = read._records(store.get(root, fa[c["path"]])) if c["path"] in fa else {}
        for change in ("added", "changed", "removed"):
            src = (before if change == "removed" else now) or {}
            for rid in r[change]:
                out["entities"].append({"collection": read._collection_name(c["path"]), "path": c["path"], "id": rid,
                                        "name": _name_of(src.get(rid), rid), "change": change})
                tally[change] += 1
    bits = [f"{n:,} {'entity' if n == 1 else 'entities'} {k}" for k, n in tally.items() if n]
    if out["sources"]:
        bits.append(f"{len(out['sources']):,} source{'' if len(out['sources']) == 1 else 's'} added")
    out["summary"] = ", ".join(bits)
    return out


def canonical(body: dict) -> bytes:
    """The bytes a save is signed over: its JSON without `signature` (and `id`), keys sorted, no spaces."""
    b = {k: v for k, v in body.items() if k not in ("signature", "id")}
    return json.dumps(b, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def signing_config(settings=None) -> dict | None:
    """This machine's `signing: {method: gpg, key: ID}` or `{method: ssh, key: PATH}` from desktop.json
    (the machine settings), only when the named tool is installed; else None."""
    path = Path(settings) if settings else userdirs.config_dir() / "desktop.json"
    try:
        cfg = (json.loads(path.read_text(encoding="utf-8")) or {}).get("signing")
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(cfg, dict) or cfg.get("method") not in ("gpg", "ssh"):
        return None
    if cfg["method"] == "ssh" and not cfg.get("key"):
        return None
    return cfg if shutil.which("gpg" if cfg["method"] == "gpg" else "ssh-keygen") else None


def sign_bytes(data: bytes, cfg: dict) -> dict:
    """-> {method, key, sig}: a detached, armoured signature of `data`."""
    if cfg["method"] == "gpg":
        cmd = ["gpg", "--batch", "--yes", "--detach-sign", "--armor"] + (["--local-user", str(cfg["key"])] if cfg.get("key") else [])
    else:
        cmd = ["ssh-keygen", "-Y", "sign", "-n", "hydra", "-f", str(cfg["key"])]
    try:
        r = subprocess.run(cmd, input=data, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as ex:
        raise store.HistoryError(f"could not sign: {ex}")
    if r.returncode or not r.stdout.strip():
        raise store.HistoryError("signing failed: " + (r.stderr.decode("utf-8", "replace").strip() or f"exit {r.returncode}"))
    return {"method": cfg["method"], "key": str(cfg.get("key") or ""), "sig": r.stdout.decode("utf-8")}


def verify(body: dict) -> str:
    """'verified' | 'bad' | 'unsigned' | 'no verifier' for a snapshot as `snap` returns it."""
    sig = body.get("signature")
    if not sig:
        return "unsigned"
    method = sig.get("method") if isinstance(sig, dict) else None
    tool = {"gpg": "gpg", "ssh": "ssh-keygen"}.get(method)
    if not tool or not shutil.which(tool):
        return "no verifier"
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "sig"
        f.write_text(sig.get("sig", ""), encoding="utf-8")
        cmd = ["gpg", "--batch", "--verify", str(f), "-"] if method == "gpg" else \
            ["ssh-keygen", "-Y", "check-novalidate", "-n", "hydra", "-s", str(f)]
        try:
            r = subprocess.run(cmd, input=canonical(body), capture_output=True, timeout=60)
        except (OSError, subprocess.SubprocessError):
            return "no verifier"
    return "verified" if r.returncode == 0 else "bad"


def save(root, message: str, description: str = "", entities: list | None = None, sign: dict | bool | None = None,
         *, sources: list | None = None, packages: list | None = None, who: str | None = None,
         hold: dict | None = None) -> str:
    """Make a save: the current files, a message, and what it covers. `entities` / `sources` default to
    everything since the last save (`since_last_save`); `sign` is a signing config (or True: this machine's).
    `hold` {records: [(path, id)], files: [path]} leaves those changes out: the save keeps the last save's version
    of each, the working files keep theirs (they are still to save; `fields.held` says what was left).
    The files may equal the previous snapshot's: a save is allowed to say nothing new. -> the snapshot id."""
    message = (message or "").strip()
    if not message:
        raise store.HistoryError("a save needs a message")
    root = Path(root)
    pending = since_last_save(root)
    cfg = signing_config() if sign is True else sign or None
    if sign and not cfg:
        raise store.HistoryError("signing is not set up on this machine (desktop.json `signing:`, and gpg or ssh-keygen installed)")
    branch, sid = store.head(root)
    scan = store.Scan(root)
    store.refuse_secrets(root, scan)
    files = store.current_files(root, scan)
    held = _held(hold)
    if held["records"] or held["files"]:
        files = _compose_held(root, store.snap(root, pending["since"])["files"] if pending["since"] else {}, files, held)
        keep = {tuple(k) for k in held["records"]}
        pending["entities"] = [e for e in pending["entities"] if (e["path"], e["id"]) not in keep
                               and e["path"] not in held["files"]]
        pending["sources"] = [s for s in pending["sources"] if not any(k[1] == s for k in keep)]
    ents = pending["entities"] if entities is None else entities
    name = who or store.author(root)
    body = {"parents": [sid] if sid else [], "files": dict(sorted(files.items())), "message": message,
            "author": name, "auto": False, "kind": "save",
            "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "fields": {"message": message, "description": (description or "").strip(), "entities": ents,
                       "sources": pending["sources"] if sources is None else sources, "packages": packages or [],
                       "author": name, **({"held": held} if held["records"] or held["files"] else {})}}
    if cfg:
        body["signature"] = sign_bytes(canonical(body), cfg)
    new = store._write_snap(root, body)
    if branch:
        store._set_ref(root, f"heads/{branch}", new)
        store._set_head(root, branch)
    else:
        store._set_head(root, None, new)
    return new


def saves(root, limit: int = 60) -> list[dict]:
    """The saves, newest first, each with its `steps` (the snapshots folded under it) and `verified`.
    The steps not yet in a save come first as {"unsaved": True, "steps": [...]} when there are any."""
    out, sid = [], store.head(root)[1]
    unsaved = steps_since(root, None, sid) if sid else []
    if unsaved:
        out.append({"unsaved": True, "steps": unsaved})
    if unsaved:
        sid = unsaved[-1]["parents"][0] if unsaved[-1]["parents"] else None
    n = 0
    while sid and n < limit:
        s = store.snap(root, sid)
        nxt = s["parents"][0] if s["parents"] else None
        if is_save(s):
            out.append({**s, "steps": steps_since(root, None, nxt) if nxt else [], "verified": verify(s)})
            n += 1
        sid = nxt
    return out


def _held(hold) -> dict:
    """`hold` as save takes it, checked: {records: [[path, id]], files: [path]} of tracked paths."""
    hold = hold if isinstance(hold, dict) else {}
    recs = [[str(k[0]), str(k[1])] for k in hold.get("records") or () if isinstance(k, (list, tuple)) and len(k) == 2]
    files = sorted({str(p) for p in hold.get("files") or () if isinstance(p, str)})
    for rel in [r[0] for r in recs] + files:
        if not store._safe(rel):
            raise store.HistoryError(f"refusing path {rel!r}")
    return {"records": recs, "files": files}


def _lines(data: bytes) -> bool:
    """Whether a collection file is one record per line (as `import` writes it) rather than a JSON array."""
    try:
        json.loads(data.decode("utf-8") or "[]")
        return False
    except ValueError:
        return True


def _records_bytes(recs: list, lines: bool) -> bytes:
    """Records as `collections_io.write` puts them."""
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs) if lines else \
        json.dumps(recs, indent=1, ensure_ascii=False) + "\n"
    return text.encode("utf-8")


def _compose_held(root, base: dict, files: dict, held: dict) -> dict:
    """The files a save records when `held` changes are left out: a held file as the last save had it (or absent),
    a collection with held records as now but for those, which are as the last save had them."""
    out = dict(files)
    for rel in held["files"]:
        if rel in base:
            out[rel] = base[rel]
        else:
            out.pop(rel, None)
    by: dict = {}
    for rel, rid in held["records"]:
        if rel not in held["files"]:
            by.setdefault(rel, set()).add(rid)
    for rel, keep in by.items():
        now_b = store.get(root, files[rel]) if rel in files else None
        was = read._records(store.get(root, base[rel])) if rel in base else {}
        now = read._records(now_b) if now_b is not None else {}
        if now is None or was is None:
            raise store.HistoryError(f"{rel} is not a list of records; leave the whole file out instead")
        recs = [(was[r] if r in keep else rec) for r, rec in now.items() if r not in keep or r in was]
        recs += [was[r] for r in was if r in keep and r not in now]
        if not recs and (rel not in base or rel not in files):
            out.pop(rel, None)
        else:
            out[rel] = store.put(root, _records_bytes(recs, _lines(now_b) if now_b is not None else False))
    return out


def export_git(root, dest) -> int:
    """Write the saves as git commits in `dest` (made if missing) with `git fast-import`: each commit is
    a save's files under the same paths, oldest first. -> the number of commits."""
    git = shutil.which("git")
    if not git:
        raise store.HistoryError("git is not installed")
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    if not (dest / ".git").exists():
        subprocess.run([git, "init", "-q", str(dest)], check=True, capture_output=True)
    chain = [s for s in reversed(saves(root, 10 ** 6)) if not s.get("unsaved")]
    out = bytearray()
    for i, s in enumerate(chain):
        who = re.sub(r"[<>\n]", "", s.get("author") or "hydra").strip() or "hydra"
        when = int(datetime.fromisoformat(s["time"]).timestamp())
        desc = (s.get("fields") or {}).get("description")
        mb = (s["message"] + (("\n\n" + desc) if desc else "")).encode("utf-8")
        out += b"commit refs/heads/hydra\nmark :%d\n" % (i + 1)
        out += f"committer {who} <{who.replace(' ', '.')}@hydra> {when} +0000\n".encode("utf-8")
        out += b"data %d\n" % len(mb) + mb + b"\n"
        if i:
            out += b"from :%d\n" % i
        out += b"deleteall\n"
        for rel, sha in sorted(s["files"].items()):
            data = store.get(root, sha)
            out += f"M 100644 inline {rel}\ndata {len(data)}\n".encode("utf-8") + data + b"\n"
    if chain:
        r = subprocess.run([git, "-C", str(dest), "fast-import", "--quiet", "--force"], input=bytes(out), capture_output=True)
        if r.returncode:
            raise store.HistoryError("git fast-import failed: " + r.stderr.decode("utf-8", "replace").strip())
    return len(chain)

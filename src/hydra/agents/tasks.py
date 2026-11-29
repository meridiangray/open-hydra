"""tasks.py — versioned workflow checklists, session locks, tracked claims, and round-trip checks.

Tasks live inside the archive as `.hydra/tasks/<id>.md` (Markdown with YAML front matter), so
every `history` snapshot and `.hydra` pack preserves what was planned, checked out, claimed, and logged.

    list_tasks(root, ...)
    create_task(root, title, workflow=None, collection=None, views=None, subjects=None, confirm=False, who=None,
                authorized=None, context=None)
    set_context(root, task_id, name, reason, confirm=False, who=None)
    checkout_task(root, task_id, holder, force=False, reason="", model=None, client=None)
    get_task(root, task_id)
    step_task(root, task_id, step, status="done", result="", reason="", claim=None, evidence=None, ..., exit=None)
    add_to_task(root, task_id, subject=None, step=None, block=None, code=None, title=None)
    record_source(root, task_id, source_id, note="")
    log_action(root, task_id, message)
    verify_task(root, task_id)
    release_task(root, task_id, holder=None, force=False)
    close_task(root, task_id, status="done", summary="", holder=None, force=False)
"""
from __future__ import annotations

import json
import os
import random
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml

from hydra.agents import contexts, workflows
from hydra.machine import userdirs
from hydra.sources import citations as hcite
from hydra.archive import layout, resources, manifest, collmeta
from hydra.archive.history import store as history, branches, rewrite
from hydra.geo import query as gquery
from hydra.records.holders import PROCESS_ID, _cli_holder, process_holder  # noqa: F401  (moved down; kept here)
from hydra.records import entities
from hydra.records.recparse import parse_records
from hydra.universe import layer

ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"  # Crockford base32 (matches mint.py)
SIZE = 10
TASK_ID_RE = re.compile(rf"^tsk-[{ALPHABET}]{{{SIZE}}}$")
STATUSES = ("open", "checked-out", "blocked", "done")
STEP_MARKERS = {"open": "[ ]", "done": "[x]", "blocked": "[!]", "skipped": "[-]"}
MARKER_STATUS = {v: k for k, v in STEP_MARKERS.items()}
STEP_RE = re.compile(r"^- (\[[ x!-]\])\s+([A-Za-z0-9._-]+)\s+(.+?)(?:\s+=>\s*(.*))?$")
HEADING_RE = re.compile(r"^##\s+(.+)$")

FRONT_ORDER = ("id", "title", "workflow", "context", "route", "model", "client", "collection", "views", "guides", "authorized",
               "status", "holder", "since", "last_activity", "closed_by", "closed_at", "start_snapshot", "end_snapshot", "sources", "claims")
# the words a step's status may be given in, and the status each means
STEP_WORDS = {"done": "done", "x": "done", "blocked": "blocked", "!": "blocked",
              "skipped": "skipped", "skip": "skipped", "-": "skipped", "na": "skipped", "n/a": "skipped",
              "open": "open"}


class TaskError(ValueError):
    pass


# ---- who is working: holder names (hydra.records.holders) and the lease ---------------------------------------
DEFAULT_STALE = "2h"



def parse_duration(text, default: str = DEFAULT_STALE) -> timedelta:
    """`30m`, `2h`, `1d` (a bare number is minutes) -> timedelta; an unreadable value gives the default."""
    for raw in (text, default):
        m = re.fullmatch(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([mhd]?)\s*", str(raw or ""))
        if m:
            n = float(m.group(1))
            return timedelta(minutes=n * {"": 1, "m": 1, "h": 60, "d": 1440}[m.group(2)])
    return timedelta(hours=2)


def stale_after(root) -> timedelta:
    """`tasks.stale_after` of hydra.yaml (default 2h)."""
    t = manifest.read(root).get("tasks")
    return parse_duration(t.get("stale_after") if isinstance(t, dict) else None)


def human(delta: timedelta) -> str:
    s = max(0, int(delta.total_seconds()))
    if s < 90:
        return f"{s} s"
    if s < 90 * 60:
        return f"{round(s / 60)} min"
    if s < 36 * 3600:
        return f"{round(s / 3600)} h"
    return f"{round(s / 86400)} d"


def _lease(root, m: dict) -> dict:
    """{last_activity, idle, stale} of a task's front matter: only a checked-out task has an idle time."""
    last = m.get("last_activity") or m.get("since")
    if m.get("status") != "checked-out" or not last:
        return {"last_activity": m.get("last_activity"), "idle": None, "stale": False}
    try:
        t = datetime.fromisoformat(str(last).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        d = datetime.now(timezone.utc) - t
    except ValueError:
        return {"last_activity": m.get("last_activity"), "idle": None, "stale": False}
    return {"last_activity": m.get("last_activity"), "idle": human(d), "stale": d >= stale_after(root)}


def _touch(task: dict) -> str:
    now = _now()
    task["meta"]["last_activity"] = now
    return now


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def tasks_dir(root) -> Path:
    return Path(root) / layout.TASKS_DIR


def task_path(root, task_id: str) -> Path:
    tid = str(task_id or "").strip()
    if not tid or "/" in tid or "\\" in tid or ".." in tid:
        raise TaskError(f"invalid task id {task_id!r}")
    return tasks_dir(root) / f"{tid}.md"


def mint_task_id(root, rng=None) -> str:
    rng = rng or random.SystemRandom()
    d = tasks_dir(root)
    used = {p.stem for p in d.glob("*.md")} if d.is_dir() else set()
    while True:
        tid = "tsk-" + "".join(rng.choice(ALPHABET) for _ in range(SIZE))
        if tid not in used:
            return tid


def parse_task(text: str) -> dict:
    """Parse `.hydra/tasks/<id>.md` -> {meta, sections, log, extra_front_keys}."""
    norm = text.replace("\r\n", "\n")
    if not norm.startswith("---\n"):
        raise TaskError("task file missing YAML front matter (`---`)")
    end = norm.find("\n---\n", 4)
    if end < 0:
        raise TaskError("task file has unclosed YAML front matter")
    raw_meta = yaml.safe_load(norm[4:end]) or {}
    if not isinstance(raw_meta, dict):
        raise TaskError("task front matter must be a mapping")
    meta = dict(raw_meta)
    meta.setdefault("views", [])
    meta.setdefault("guides", [])
    meta.setdefault("sources", [])
    meta.setdefault("claims", [])
    body = norm[end + 5:]
    sections: list[dict] = []
    log_lines: list[str] = []
    cur: dict | None = None
    in_log = False
    for raw_line in body.splitlines():
        hm = HEADING_RE.match(raw_line)
        if hm:
            heading = hm.group(1).strip()
            if heading.casefold() == "log":
                in_log = True
                cur = None
            else:
                in_log = False
                cur = {"title": heading, "items": []}
                sections.append(cur)
            continue
        if in_log:
            if raw_line.strip():
                log_lines.append(raw_line)
            continue
        sm = STEP_RE.match(raw_line)
        if sm and cur is not None:
            marker, code, title, result = sm.group(1), sm.group(2), sm.group(3).strip(), (sm.group(4) or "").strip()
            cur["items"].append({
                "kind": "step",
                "status": MARKER_STATUS[marker],
                "code": code,
                "text": title,
                "result": result,
            })
        elif cur is not None:
            cur["items"].append({"kind": "raw", "line": raw_line})
    return {"meta": meta, "sections": sections, "log": log_lines}


def render_task(task: dict) -> str:
    """Serialize a parsed task dict deterministically into Markdown with YAML front matter."""
    raw_meta = task["meta"]
    ordered: dict = {}
    for k in FRONT_ORDER:
        if k in raw_meta:
            ordered[k] = raw_meta[k]
    for k, v in raw_meta.items():
        if k not in ordered:
            ordered[k] = v
    fm = yaml.safe_dump(ordered, sort_keys=False, allow_unicode=True, default_flow_style=False, width=10**6).strip()
    lines = ["---", fm, "---"]
    for sec in task.get("sections") or ():
        lines.append(f"## {sec['title']}")
        for item in sec.get("items") or ():
            if item.get("kind") == "raw":
                lines.append(item["line"])
            else:
                mark = STEP_MARKERS.get(item.get("status", "open"), "[ ]")
                res = str(item.get("result") or "").strip()
                lines.append(f"- {mark} {item['code']} {item['text']} =>" + (f" {res}" if res else ""))
    lines.append("## Log")
    for l in task.get("log") or ():
        lines.append(l)
    return "\n".join(lines).rstrip("\n") + "\n"


def _read(root: Path, task_id: str) -> tuple[Path, dict]:
    p = task_path(root, task_id)
    if not p.is_file():
        raise TaskError(f"no task '{task_id}'")
    return p, parse_task(p.read_text(encoding="utf-8"))


def _write(p: Path, task: dict) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(render_task(task), encoding="utf-8")


def _steps(task: dict) -> list[dict]:
    out = []
    for sec in task.get("sections") or ():
        for it in sec.get("items") or ():
            if it.get("kind") != "raw":
                out.append({**it, "section": sec["title"]})
    return out


def _counts(task: dict) -> dict[str, int]:
    steps = _steps(task)
    return {
        "total": len(steps),
        "done": sum(1 for s in steps if s["status"] == "done"),
        "open": sum(1 for s in steps if s["status"] == "open"),
        "blocked": sum(1 for s in steps if s["status"] == "blocked"),
        "skipped": sum(1 for s in steps if s["status"] == "skipped"),
    }


def _collection_views(root: Path, collection: str | None) -> list[str]:
    if not collection:
        return []
    p = Path(root) / layout.MANIFEST
    doc = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.is_file() else {}
    colls = doc.get("collections") if isinstance(doc, dict) else {}
    spec = colls.get(collection) if isinstance(colls, dict) else None
    raw = spec.get("views") if isinstance(spec, dict) else None
    if not isinstance(raw, dict):
        return []
    return collmeta.enabled_views(raw)


def list_tasks(root, status: str | None = None, workflow: str | None = None,
               collection: str | None = None) -> list[dict]:
    root = Path(root)
    d = tasks_dir(root)
    if not d.is_dir():
        return []
    out = []
    for p in sorted(d.glob("*.md")):
        t = parse_task(p.read_text(encoding="utf-8"))
        m = t["meta"]
        if status and m.get("status") != status:
            continue
        if workflow and m.get("workflow") != workflow:
            continue
        if collection and m.get("collection") != collection:
            continue
        c = _counts(t)
        out.append({
            "id": m.get("id") or p.stem,
            "title": m.get("title") or p.stem,
            "workflow": m.get("workflow"),
            "context": m.get("context"),
            "collection": m.get("collection"),
            "views": list(m.get("views") or ()),
            "status": m.get("status") or "open",
            "holder": m.get("holder"),
            "since": m.get("since"),
            **_lease(root, m),
            "done": c["done"],
            "total": c["total"],
            "open": c["open"],
            "blocked": c["blocked"],
            "sources_count": len(m.get("sources") or ()),
            "claims_count": len(m.get("claims") or ()),
        })
    order = {"checked-out": 0, "blocked": 1, "open": 2, "done": 3}
    out.sort(key=lambda r: (order.get(r["status"], 9), str(r.get("since") or ""), r["id"]))
    return out


def _route_names(workflow, context: dict | None) -> list[str]:
    """The workflows a task runs, in order: `workflow` (a name or a list), else the context's route, else `enrich`."""
    if isinstance(workflow, (list, tuple)):
        names = [str(w).strip() for w in workflow if str(w).strip()]
    elif workflow and str(workflow).strip():
        names = [str(workflow).strip()]
    else:
        names = [str(w) for w in (context or {}).get("route") or ()] or ["enrich"]
    return names


def create_task(root, title: str, workflow=None, collection: str | None = None,
                views: list[str] | None = None, subjects: list[str] | None = None,
                confirm: bool = False, who: str | None = None, authorized: list[str] | None = None,
                context: str | None = None) -> dict:
    """A new task. `workflow` is a name or a list of names (a route: each workflow's blocks follow the last,
    with step codes and section titles prefixed by position and name); none takes the context's route, else
    `enrich`. `context` names the brief the task runs under (see contexts.py): `views` then defaults to its
    charts, else to the collection's switched-on views. `authorized` lists the tools the person lets the
    agent confirm without asking each time (shown in the preview, so the person agrees to it with the task)."""
    root = Path(root)
    if not str(title or "").strip():
        raise TaskError("give a task `title`")
    auth = [str(t).strip() for t in (authorized or ()) if str(t).strip()]
    ctx = None
    if context:
        try:
            ctx = contexts.load_context(context, root)
        except contexts.ContextError as e:
            raise TaskError(str(e)) from None
    names = _route_names(workflow, ctx)
    wfs = [workflows.load_workflow(n, root) for n in names]
    if views is not None:
        use_views = list(dict.fromkeys(views))
    elif ctx is not None:
        use_views = list(ctx.get("charts") or ())
    else:
        use_views = _collection_views(root, collection)
    bad_views = [v for v in use_views if v not in collmeta.VIEWS]
    if bad_views:
        raise TaskError(f"unknown view(s) {', '.join(bad_views)}; valid: {', '.join(collmeta.VIEWS)}")
    blocks, guides = _route_blocks(wfs, use_views, subjects)
    if ctx is not None:
        g = f"context/{ctx['name']}"
        if g not in guides:
            guides.append(g)
    seed = json.dumps([str(title).strip(), names, collection, use_views, list(subjects or ()), auth,
                       ctx["name"] if ctx else None], sort_keys=True)
    tid = mint_task_id(root, random.Random(seed))          # from the inputs: the preview's id is the one confirm creates
    meta = {
        "id": tid,
        "title": str(title).strip(),
        "workflow": wfs[0]["name"],
        "context": ctx["name"] if ctx else None,
        "route": [w["name"] for w in wfs],
        "collection": collection or None,
        "views": use_views,
        "guides": guides,
        "authorized": auth,
        "status": "open",
        "holder": None,
        "since": None,
        "start_snapshot": None,
        "end_snapshot": None,
        "sources": [],
        "claims": [],
    }
    sections = [{"title": b["title"],
                 "items": [{"kind": "step", "status": "open", "code": s["code"], "text": s["text"], "result": ""}
                           for s in b["steps"]]}
                for b in blocks]
    route_text = " > ".join(meta["route"])
    task = {"meta": meta, "sections": sections,
            "log": [f"- {_now()} created ({route_text})" + (f", context {ctx['name']}" if ctx else "")]}
    preview = {
        "id": tid,
        "title": meta["title"],
        "workflow": wfs[0]["name"],
        "route": meta["route"],
        "context": ({"name": ctx["name"], "title": ctx.get("title"), "keep": list(ctx.get("keep") or ()),
                     "drop": list(ctx.get("drop") or ())} if ctx else None),
        "collection": collection,
        "views": use_views,
        "guides": guides,
        "authorized": auth,
        "steps": sum(len(s["items"]) for s in sections),
        "sections": [s["title"] for s in sections],
    }
    if not confirm:
        return {**preview, "written": False,
                "next": "show the person this preview (title, context, route, views, authorized); "
                        "create it with confirm=true once they agree"}
    p = task_path(root, tid)
    _write(p, task)
    snap = history.auto(root, f"task {tid}: created ({route_text})", who=who)
    return {**preview, "written": True, "file": p.relative_to(root).as_posix(), "snapshot": snap}


def _route_blocks(wfs: list[dict], views, subjects) -> tuple[list[dict], list[str]]:
    """The blocks of a route. One workflow keeps its codes and titles. Several: each step code gets its
    workflow's position (`2.A1`) and each section title its workflow's name, so codes never collide. The
    views join the first workflow's blocks."""
    if len(wfs) == 1:
        return workflows.expand_blocks(wfs[0], views=views, subjects=subjects)
    out: list[dict] = []
    guides: list[str] = []
    for i, wf in enumerate(wfs, 1):
        blocks, g = workflows.expand_blocks(wf, views=views if i == 1 else (), subjects=subjects)
        for b in blocks:
            out.append({**b, "title": f"{wf['name']}: {b['title']}",
                        "steps": [{**s, "code": f"{i}.{s['code']}"} for s in b["steps"]]})
        guides += [x for x in g if x not in guides]
    return out, guides


def _route_of(meta: dict) -> list[str]:
    r = [str(x) for x in meta.get("route") or () if str(x).strip()]
    return r or ([str(meta["workflow"])] if meta.get("workflow") else [])


CONTEXT_FIRST = "the context is fixed after the first write; start a new task for another"
NEEDS_CONTEXT = ("this task has no context. Call `contexts` with the task to see the ranked list, then "
                 "`context_checkout` with the person's pick, or `general` when working unattended. Never tick "
                 "steps without a context")
# log lines the task itself writes: anything else on the log is a write somebody made
_SYSTEM_LOG = ("created", "checkout by", "taken over", "release", "unlock", "context ")


def _has_first_write(task: dict) -> bool:
    m = task["meta"]
    if m.get("sources") or m.get("claims"):
        return True
    if any(s["status"] != "open" for s in _steps(task)):
        return True
    for line in task.get("log") or ():
        parts = str(line).split(" ", 2)
        msg = parts[2] if len(parts) > 2 else ""
        if not msg.startswith(_SYSTEM_LOG):
            return True
    return False


def set_context(root, task_id: str, name: str, reason: str, confirm: bool = False, who: str | None = None) -> dict:
    """Set or change the task's context; previews unless `confirm`. Refused after the first write (a step not
    open, a source or claim, or a write on the log)."""
    root = Path(root)
    reason = str(reason or "").strip()
    if not reason:
        raise TaskError("give a `reason` for the context")
    p, task = _read(root, task_id)
    m = task["meta"]
    if m.get("status") == "done":
        raise TaskError(f"task '{task_id}' is done")
    if _has_first_write(task):
        raise TaskError(CONTEXT_FIRST)
    try:
        ctx = contexts.load_context(name, root)
    except contexts.ContextError as e:
        raise TaskError(str(e)) from None
    preview = {"id": m.get("id") or task_id, "from": m.get("context"),
               "context": {"name": ctx["name"], "title": ctx.get("title"), "keep": list(ctx.get("keep") or ()),
                           "drop": list(ctx.get("drop") or ())},
               "route": list(ctx.get("route") or ()), "charts": list(ctx.get("charts") or ()), "reason": reason}
    if not confirm:
        return {**preview, "written": False,
                "next": "show the person this brief; set it with confirm=true once they agree"}
    m["context"] = ctx["name"]
    m["guides"] = [g for g in (m.get("guides") or ()) if not str(g).startswith("context/")] + [f"context/{ctx['name']}"]
    task["log"].append(f"- {_now()} context {ctx['name']}: {reason}")
    _touch(task)
    _write(p, task)
    history.auto(root, f"task {task_id}: context {ctx['name']}", who=who)
    return get_task(root, task_id)


def _baseline_snapshot(root: Path, task_id: str, holder: str) -> str | None:
    if not history.enabled(root):
        return None
    _, cur = history.head(root)
    if cur is None or history.dirty(root):
        cur = history.auto(root, f"task {task_id}: start", who=holder)
    tag_name = f"task/{task_id}/start"
    if cur and tag_name not in history.tags(root):
        branches.tag(root, tag_name, cur)
    return cur


def checkout_task(root, task_id: str, holder: str | None = None, force: bool = False, reason: str = "",
                  model: str | None = None, client: str | None = None) -> dict:
    """Check a task out. `model` and `client` (the agent's model and client names) are kept on the task: the latest holder's."""
    root = Path(root)
    holder = holder or process_holder()
    p, task = _read(root, task_id)
    m = task["meta"]
    cur_holder = m.get("holder")
    if m.get("status") == "done":
        raise TaskError(f"task '{task_id}' is done; start a new task for more work")
    lease = _lease(root, m)
    took = ""
    if m.get("status") == "checked-out" and cur_holder and cur_holder != holder:
        if lease["stale"]:
            took = f" (stale, idle {lease['idle']})"
        elif not force:
            raise TaskError(
                f"task '{task_id}' is already checked out by '{cur_holder}' since {m.get('since')}, idle {lease['idle']}; "
                f"it counts as stale after {human(stale_after(root))} idle. Pick another task, or wait. To take it "
                "now, call again with force=true, but only when that was you in an earlier session or the person "
                "says so")
    if cur_holder and cur_holder != holder:
        why = f" (forced: {str(reason).strip()})" if force and not took and str(reason or "").strip() else ""
        task["log"].append(f"- {_now()} taken over from {cur_holder}{took}{why}")
    sid = _baseline_snapshot(root, task_id, holder)
    now = _now()
    m["status"] = "checked-out"
    m["holder"] = holder
    m["since"] = now
    m["last_activity"] = now
    for k, v in (("model", model), ("client", client)):
        if v and str(v).strip():
            m[k] = str(v).strip()
    if sid and not m.get("start_snapshot"):
        m["start_snapshot"] = sid
    task["log"].append(f"- {now} checkout by {holder}")
    _write(p, task)
    history.auto(root, f"task {task_id}: checkout", who=holder)
    return get_task(root, task_id)


def _cited_sources(root: Path, source_ids: list[str]) -> tuple[list[str], list[str]]:
    """Return (cited_ids, uncited_ids) among `source_ids` across collections, claims, and citations.jsonl."""
    if not source_ids:
        return [], []
    # Map local doc ID -> source URLs and all known aliases (<prefix>:doc-... and doc-...)
    entries_by_id: dict[str, set[str]] = {}
    url_to_ids: dict[str, set[str]] = {}
    for f in resources.record_files(root)[1]:
        try:
            recs = parse_records(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            recs = []
        for r in recs:
            rid = str(r.get("id") or "")
            local = rid.split(":", 1)[-1]
            entries_by_id.setdefault(local, set()).add(local)
            entries_by_id[local].add(rid)
            for u in (r.get("properties") or {}).get("sourceUrl") or ():
                url_to_ids.setdefault(str(u), set()).add(local)
    cited: set[str] = set()
    want = {s.split(":", 1)[-1] for s in source_ids}
    # 1. Collection files (covers unbuilt collections too)
    for f in resources.record_files(root)[0]:
        try:
            recs = parse_records(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            recs = []
        for r in recs:
            props = r.get("properties") or {}
            for s in props.get("sources") or ():
                loc = str(s).split(":", 1)[-1]
                if loc in want:
                    cited.add(loc)
    # 2. Built claims
    claims_path = Path(root) / layout.CLAIMS_JSONL
    if claims_path.is_file():
        for c in resources.read_jsonl(claims_path):
            if c.get("prop") == "sources":
                loc = str(c.get("value") or "").split(":", 1)[-1]
                if loc in want:
                    cited.add(loc)
    # 3. Page/locator citations.jsonl
    for (_, src_id) in hcite.load(root):
        loc = str(src_id).split(":", 1)[-1]
        if loc in want:
            cited.add(loc)
    return [s for s in source_ids if s.split(":", 1)[-1] in cited], [s for s in source_ids if s.split(":", 1)[-1] not in cited]


def get_task(root, task_id: str) -> dict:
    root = Path(root)
    p, task = _read(root, task_id)
    m = task["meta"]
    steps = _steps(task)
    next_open = next((s for s in steps if s["status"] == "open"), None)
    needs = None
    if not m.get("context") and m.get("status") != "done":
        needs = {"contexts": contexts.rank_contexts(root, m)[:4], "do": NEEDS_CONTEXT}
        next_open = None
    if next_open:
        spec = _spec(root, task, next_open["code"]) or {}
        next_open = {**next_open, **{k: spec[k] for k in ("tool", "do", "done", "stop", "verify", "guide") if spec.get(k)}}
    cited, uncited = _cited_sources(root, list(m.get("sources") or ()))
    return {
        "id": m.get("id") or task_id,
        "title": m.get("title"),
        "workflow": m.get("workflow"),
        "context": m.get("context"),
        "route": _route_of(m),
        "model": m.get("model"),
        "client": m.get("client"),
        **({"needs_context": needs} if needs else {}),
        "collection": m.get("collection"),
        "views": list(m.get("views") or ()),
        "guides": list(m.get("guides") or ()),
        "authorized": list(m.get("authorized") or ()),
        "status": m.get("status") or "open",
        "holder": m.get("holder"),
        "since": m.get("since"),
        **_lease(root, m),
        "start_snapshot": m.get("start_snapshot"),
        "end_snapshot": m.get("end_snapshot"),
        "file": p.relative_to(root).as_posix(),
        "counts": _counts(task),
        "next_step": next_open,
        "steps": steps,
        "sources": list(m.get("sources") or ()),
        "cited_sources": cited,
        "uncited_sources": uncited,
        "claims": list(m.get("claims") or ()),
        "log": (task.get("log") or [])[-20:],
    }


def _known_evidence_ids(root: Path) -> set[str]:
    """All valid source, record, canonical H, and history tag/snapshot references in `root`."""
    known: set[str] = set()
    for grp in resources.record_files(root):
        for f in grp:
            try:
                for r in parse_records(f.read_text(encoding="utf-8")):
                    rid = str(r.get("id") or "")
                    if rid:
                        known.add(rid)
                        known.add(rid.split(":", 1)[-1])
            except (ValueError, OSError):
                continue
    claims_p = Path(root) / layout.CLAIMS_JSONL
    if claims_p.is_file():
        for c in resources.read_jsonl(claims_p):
            for k in ("record", "entity"):
                v = str(c.get(k) or "")
                if v:
                    known.add(v)
                    known.add(v.split(":", 1)[-1])
    if layer.is_universe(root):
        for row in entities.built(root).rows:
            for k in ("h", "body"):
                if row.get(k):
                    known.add(str(row[k]))
    known.update(history.tags(root))
    return known


def _validate_evidence(root: Path, evidence: list[str] | None) -> list[str]:
    if not evidence:
        return []
    items = [str(x).strip() for x in (evidence if isinstance(evidence, list) else [evidence]) if str(x).strip()]
    known = _known_evidence_ids(root)
    missing = []
    for item in items:
        if item in known or item.split(":", 1)[-1] in known:
            continue
        try:
            history.resolve(root, item)
            continue
        except history.HistoryError:
            pass
        missing.append(item)
    if missing:
        raise TaskError(f"evidence references unknown archive ID(s): {', '.join(missing)}")
    return items


def _spec(root: Path, task: dict, step_code: str) -> dict | None:
    """The workflow's spec for one of the task's steps (None for a step added by hand)."""
    route = _route_of(task["meta"])
    if not route:
        return None
    views = task["meta"].get("views") or ()
    code = str(step_code)
    m = re.match(r"^(\d+)\.(.+)$", code) if len(route) > 1 else None
    if m and 1 <= int(m.group(1)) <= len(route):
        idx, code = int(m.group(1)), m.group(2)
        wf_name, views = route[idx - 1], (views if idx == 1 else ())
    else:
        wf_name = route[0]
    try:
        return workflows.step_spec(workflows.load_workflow(wf_name, root), views, code)
    except workflows.WorkflowError:
        return None


def _run_verify_hook(root: Path, task: dict, step_code: str, check_view=None) -> dict | None:
    """Run the check a step names (`verify:`) -> {hook, ok, ...}, or None when it names none. `check_view` is the
    wiki's `viewcheck.check_view`, given by the front end; without it a view check reports `skipped`."""
    spec = _spec(root, task, step_code)
    hook = spec.get("verify") if spec else None
    if not hook:
        return None
    coll = task["meta"].get("collection")
    if not layer.is_universe(root):
        return {"hook": hook, "skipped": "no universe layer initialized"}
    if check_view is None and (hook.startswith("view_check:") or hook == "geo_clean"):
        return {"hook": hook, "skipped": "no view check given"}
    if hook.startswith("view_check:"):
        rep = check_view(root, hook.split(":", 1)[1], collection=coll)
        return {"hook": hook, "ok": rep["ok"], "issues": _issues(rep["findings"])}
    if hook == "geo_clean":
        rep = check_view(root, "map", collection=coll)
        bad = {k: v for k, v in (gquery.report(root).get("findings") or {}).items()
               if k in ("geo.invalid", "geo.role-shape", "geo.feature-key")}
        issues = _issues(rep["findings"]) + [{"code": k, "level": "error", "count": v if isinstance(v, int) else len(v)}
                                             for k, v in bad.items()]
        return {"hook": hook, "ok": rep["ok"] and not bad, "issues": issues}
    if hook == "links_left":                           # Suggest links: every open suggestion handled, none sampled
        from hydra.enrich import links  # lazy: cycle
        rep = links.left(root, None, task["meta"].get("id"))
        if not rep["swept"]:
            return {"hook": hook, "ok": False, "hard": True,
                    "issues": [{"code": "links_sweep not run in this task", "level": "error", "count": 1}]}
        return {"hook": hook, "ok": rep["open"] == 0, "hard": True,
                "issues": [{"code": "suggestions left unhandled", "level": "error", "count": rep["open"]}] if rep["open"] else []}
    if hook.startswith("run_left:"):                   # Timeline and Finance: every date or amount finding fixed or asked
        from hydra.structure import runcheck  # lazy: cycle
        name = hook.split(":", 1)[1]
        rep = runcheck.left(root, task["meta"].get("id"), name)
        if not rep["swept"]:
            return {"hook": hook, "ok": False, "hard": True,
                    "issues": [{"code": f"run_check({name}) not confirmed in this task", "level": "error", "count": 1}]}
        return {"hook": hook, "ok": rep["open"] == 0, "hard": True,
                "issues": [{"code": f"{name} findings left", "level": "error", "count": rep["open"]}] if rep["open"] else []}
    return None


def _issues(findings: list[dict]) -> list[dict]:
    """The findings a check fails on (warnings and errors), as {code, level, count}."""
    return [{"code": f["code"], "level": f["level"], "count": f["count"]}
            for f in findings if f.get("level") in ("warning", "error")]


def _locate_step(task: dict, step: str, subject: str | None = None) -> tuple[dict, dict]:
    """Find a step item by code (optionally scoped by `subject` or `<subject>/<code` prefix)."""
    raw = str(step or "").strip()
    if "/" in raw and not subject:
        subject, raw = raw.split("/", 1)
    matches: list[tuple[dict, dict]] = []
    for sec in task.get("sections") or ():
        if subject and subject.casefold() not in sec["title"].casefold():
            continue
        for it in sec.get("items") or ():
            if it.get("kind") != "raw" and it["code"].casefold() == raw.casefold():
                matches.append((sec, it))
    if not matches:
        raise TaskError(f"no step '{step}' in task '{task['meta'].get('id')}'"
                        + (f" for subject '{subject}'" if subject else ""))
    if len(matches) > 1:
        open_m = [m for m in matches if m[1]["status"] == "open"]
        if len(open_m) == 1:
            return open_m[0]
        raise TaskError(f"step '{raw}' appears in multiple sections ({', '.join(s['title'] for s, _ in matches)}); "
                        "pass `<subject>/" + raw + "`")
    return matches[0]


EXIT_KINDS = ("skip", "resume", "goto", "fail", "use")
HARD_HOOKS = ("links_left", "run_left:dates", "run_left:amounts")   # a step checked by one of these ticks only at 0


def _check_exit(exit) -> str | None:
    e = str(exit or "").strip()
    if not e:
        return None
    kind, _, value = e.partition(":")
    if kind not in EXIT_KINDS or not value.strip():
        raise TaskError(f"`exit` is <kind>:<value> with kind one of {', '.join(EXIT_KINDS)} (for example skip:no-key)")
    return f"{kind}:{value.strip()}"


def step_task(root, task_id: str, step: str, status: str = "done", result: str = "", reason: str = "",
              claim: str | None = None, evidence: list[str] | None = None,
              subject: str | None = None, holder: str | None = None, verify: bool = True,
              exit: str | None = None, check_view=None) -> dict:
    """Tick one step. `done` needs a `result` (what you found: counts, ids). A step with a check runs it
    first: when the check fails, the step stays open unless `reason` says why its findings are expected.
    `blocked` and `skipped` need a `reason`. `evidence` ids must exist in the archive. `exit` names the way
    the step was left, `<kind>:<value>` with kind one of skip, resume, goto, fail, use (`skip:no-key`,
    `resume:B2`): it is recorded on the step and in the log, not acted on. A task with no context refuses."""
    root = Path(root)
    exit = _check_exit(exit)
    st = STEP_WORDS.get(str(status or "").strip().lower())
    if st is None:
        raise TaskError("status must be one of: done, blocked, skipped, open")
    p, task = _read(root, task_id)
    if holder and task["meta"].get("holder") and task["meta"]["holder"] != holder:
        raise TaskError(f"task '{task_id}' is held by '{task['meta']['holder']}', not you ('{holder}'). "
                        "Call task_checkout first (force=true only if it was yours in an earlier session)")
    if task["meta"].get("status") == "done":
        raise TaskError(f"task '{task_id}' is done")
    if not task["meta"].get("context"):
        raise TaskError(NEEDS_CONTEXT)
    sec, it = _locate_step(task, step, subject=subject)
    ev = _validate_evidence(root, evidence)
    result, reason = str(result or "").strip(), str(reason or "").strip()
    if st == "done" and not result:
        raise TaskError(f"say what step {it['code']} found: `result` (counts, ids, names)")
    if st in ("blocked", "skipped") and not (reason or result):
        raise TaskError(f"marking step {it['code']} {st} needs a `reason`")
    if st in ("blocked", "skipped") and ((_spec(root, task, it["code"]) or {}).get("verify") in HARD_HOOKS):
        raise TaskError(f"step {it['code']} has a count that must reach 0; it cannot be {st}. Run it, and ask the person "
                        "(ask_person) about what you cannot settle")
    verification = _run_verify_hook(root, task, it["code"], check_view) if verify and st == "done" else None
    if verification and verification.get("ok") is False:
        found = ", ".join(f"{i['code']} ({i['count']})" for i in verification["issues"])
        if verification.get("hard"):                   # a count that must be 0: no reason ticks it
            raise TaskError(f"step {it['code']} is checked by {verification['hook']}, which still finds: {found}. "
                            "It ticks only at 0: handle every one (fix or apply it, ask it, or find it waiting in Review)")
        if not reason:
            raise TaskError(f"step {it['code']} is checked by {verification['hook'].replace(':', ' ')}, which still "
                            f"finds: {found}. Fix them, or tick it again with `reason` explaining why each remaining "
                            "finding is expected")
        result = f"{result}; accepted: {reason} [check: {found}]"
    elif verification and verification.get("ok"):
        result = f"{result} [check passed]"
    elif st in ("blocked", "skipped"):
        result = reason or result
    it["status"] = st
    it["result"] = "" if st == "open" else result
    if exit and st != "open":
        it["result"] = f"{it['result']} [exit: {exit}]".strip()
    now = _now()
    if claim or ev:
        task["meta"].setdefault("claims", []).append({
            "step": it["code"],
            **({"section": sec["title"]} if sec["title"] else {}),
            "claim": str(claim or result or it["text"]).strip(),
            "evidence": ev,
            "by": holder or task["meta"].get("holder") or "unknown",
            "at": now,
        })
    _touch(task)
    task["log"].append(f"- {now} step {it['code']} -> {st}" + (f": {it['result']}" if it["result"] else ""))
    _write(p, task)                       # no snapshot per step: the next write, release or close takes one
    out = get_task(root, task_id)
    out["updated_step"] = {"code": it["code"], "section": sec["title"], "status": st, "result": it["result"]}
    if verification is not None:
        out["verification"] = verification
    return out


def add_to_task(root, task_id: str, subject: str | None = None, step: str | None = None,
                block: str | None = None, code: str | None = None, title: str | None = None) -> dict:
    root = Path(root)
    p, task = _read(root, task_id)
    now = _now()
    if subject:
        route = _route_of(task["meta"]) or ["enrich"]
        blk, pos, wf = None, 0, None
        for i, name in enumerate(route, 1):
            wf = workflows.load_workflow(name, root)
            try:
                blk, pos = workflows.subject_block_for(wf, subject), i
                break
            except workflows.WorkflowError:
                continue
        if blk is None:
            raise workflows.WorkflowError(f"no workflow in the route ({', '.join(route)}) has a subject block")
        prefix = f"{pos}." if len(route) > 1 else ""
        sec = {"title": f"{wf['name']}: {blk['title']}" if len(route) > 1 else blk["title"],
               "items": [{"kind": "step", "status": "open", "code": prefix + s["code"], "text": s["text"], "result": ""}
                         for s in blk["steps"]]}
        task["sections"].append(sec)
        task["log"].append(f"- {now} add subject: {subject}")
    elif step or code:
        step_code = str(code or "").strip()
        step_text = str(step or title or "").strip()
        if not step_code or not step_text:
            raise TaskError("adding a step requires both `code` and `step` text")
        target = None
        if block:
            target = next((s for s in task["sections"] if block.casefold() in s["title"].casefold()), None)
        if target is None:
            if not task["sections"]:
                task["sections"].append({"title": block or "Steps", "items": []})
            target = task["sections"][-1]
        target["items"].append({"kind": "step", "status": "open", "code": step_code, "text": step_text, "result": ""})
        task["log"].append(f"- {now} add step {step_code}: {step_text}")
    else:
        raise TaskError("give `subject` (to repeat the subject block) or `code` + `step`")
    _touch(task)
    _write(p, task)
    return get_task(root, task_id)


def record_source(root, task_id: str, source_id: str, note: str = "") -> dict:
    root = Path(root)
    p, task = _read(root, task_id)
    srcs = list(task["meta"].get("sources") or ())
    sid = str(source_id or "").strip()
    added = False
    if sid and sid not in srcs:
        srcs.append(sid)
        task["meta"]["sources"] = srcs
        added = True
    if note:
        task["log"].append(f"- {_now()} {note}")
    if added or note:
        _touch(task)
        _write(p, task)
    return {"task": task_id, "source_id": sid, "added": added}


def log_action(root, task_id: str, message: str) -> None:
    root = Path(root)
    p, task = _read(root, task_id)
    task["log"].append(f"- {_now()} {message.strip()}")
    _touch(task)
    _write(p, task)


def verify_task(root, task_id: str, check_view=None) -> dict:
    """Comprehensive round-trip verification of a task: checklist, claims, sources, history diff, and view checks
    (`check_view` is the wiki's `viewcheck.check_view`, given by the front end; without it no view is checked)."""
    root = Path(root)
    info = get_task(root, task_id)
    start_ref = info.get("start_snapshot")
    head_sid = history.head(root)[1]
    diff_summary = None
    if start_ref and head_sid:
        try:
            diff_summary = rewrite.describe_range(root, start_ref, head_sid)
        except history.HistoryError:
            diff_summary = None
    view_reports = {}
    if layer.is_universe(root) and check_view is not None:
        check_views = list(info["views"])
        if info.get("workflow", "").startswith("geo-") and "map" not in check_views:
            check_views.append("map")
        for v in check_views:
            try:
                view_reports[v] = check_view(root, v, collection=info.get("collection"))
            except ValueError as e:
                if type(e).__name__ != "ViewError":      # the wiki's own refusal (collectionops.ViewError): skip it
                    raise
    geo_summary = None
    if ("map" in info["views"] or str(info.get("workflow") or "").startswith("geo")) and layer.is_universe(root):
        try:
            geo_summary = gquery.report(root, top=10)
        except gquery.GeoError:
            pass
    return {
        "id": info["id"],
        "title": info["title"],
        "workflow": info["workflow"],
        "status": info["status"],
        "counts": info["counts"],
        "ready_to_close": info["counts"]["open"] == 0,
        "claims": info["claims"],
        "sources": {
            "kept": info["sources"],
            "cited": info["cited_sources"],
            "uncited": info["uncited_sources"],
            "note": "cited: a record's `sources` or a page citation names it; uncited: kept, but no record cites it",
        },
        "changes_since_start": diff_summary,
        "view_checks": view_reports,
        **({"geo_summary": geo_summary} if geo_summary is not None else {}),
    }


def unlock_task(root, task_id: str, reason: str) -> dict:
    """A forced release by the person or an operator: the reason goes in the log."""
    reason = str(reason or "").strip()
    if not reason:
        raise TaskError("unlocking a task needs a `reason`")
    return release_task(root, task_id, force=True, reason=reason)


def release_task(root, task_id: str, holder: str | None = None, force: bool = False, reason: str = "") -> dict:
    root = Path(root)
    p, task = _read(root, task_id)
    m = task["meta"]
    cur_holder = m.get("holder")
    if cur_holder and holder and cur_holder != holder and not force:
        raise TaskError(f"task '{task_id}' is held by '{cur_holder}', not '{holder}' (pass force=true to override)")
    now = _now()
    if m.get("status") == "checked-out":
        m["status"] = "open"
    m["holder"] = None
    m["since"] = None
    task["log"].append(f"- {now} " + (f"unlock: {reason}" if reason else "release")
                       + (f" (was {cur_holder})" if cur_holder else ""))
    m.pop("last_activity", None)
    _write(p, task)
    history.auto(root, f"task {task_id}: released", who=holder or cur_holder)
    return get_task(root, task_id)


def close_task(root, task_id: str, status: str = "done", summary: str = "",
               holder: str | None = None, force: bool = False, check_view=None) -> dict:
    root = Path(root)
    if status not in ("done", "blocked"):
        raise TaskError("close status must be 'done' or 'blocked'")
    p, task = _read(root, task_id)
    m = task["meta"]
    cur_holder = m.get("holder")
    if cur_holder and holder and cur_holder != holder and not force:
        raise TaskError(f"task '{task_id}' is held by '{cur_holder}', not '{holder}'")
    c = _counts(task)
    if status == "done" and c["open"] > 0 and not force:
        open_codes = [s["code"] for s in _steps(task) if s["status"] == "open"]
        raise TaskError(f"task '{task_id}' still has {c['open']} open step(s): {', '.join(open_codes[:8])}")
    now = _now()
    m["status"] = status
    m["closed_by"] = holder or cur_holder or None      # who signed it off: kept after the holder is cleared
    m["closed_at"] = now
    m["holder"] = None
    m["since"] = None
    m.pop("last_activity", None)
    if summary:
        task["log"].append(f"- {now} close ({status}): {summary}")
    else:
        task["log"].append(f"- {now} close ({status})")
    _write(p, task)
    end_sid = history.auto(root, f"task {task_id}: {status}", who=holder or cur_holder)
    if end_sid:
        m["end_snapshot"] = end_sid
        _write(p, task)
        end_sid = history.auto(root, f"task {task_id}: record end_snapshot", who=holder or cur_holder) or end_sid
        tag_name = f"task/{task_id}/{status}"
        if tag_name not in history.tags(root):
            branches.tag(root, tag_name, end_sid)
    rep = verify_task(root, task_id, check_view)
    rep["closed"] = True
    rep["end_snapshot"] = m.get("end_snapshot")
    return rep


def active_task_id(root) -> str | None:
    """If exactly one task is currently `checked-out` in `root`, return its id (CLI convenience)."""
    out = [t["id"] for t in list_tasks(root, status="checked-out")]
    return out[0] if len(out) == 1 else None


MCP_HOLDER: dict = {}           # an MCP server records here the holder names it works under (name -> True)


def status(root) -> dict:
    """What `task status` shows: every checked-out task with its holder, idle time, next step and counts,
    and `mine`: whether this process holds it."""
    root = Path(root)
    out = []
    for t in list_tasks(root, status="checked-out"):
        nxt = get_task(root, t["id"]).get("next_step")
        out.append({"id": t["id"], "title": t["title"], "holder": t["holder"], "since": t["since"],
                    "idle": t["idle"], "stale": t["stale"],
                    "next_step": f"{nxt['code']} {nxt['text']}" if nxt else None,
                    "done": t["done"], "open": t["open"], "blocked": t["blocked"],
                    "mine": t["holder"] == process_holder() or t["holder"] in MCP_HOLDER})
    return {"tasks": out}

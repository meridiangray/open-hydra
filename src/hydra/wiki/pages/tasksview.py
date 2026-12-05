"""tasksview.py — the Tasks page (Editing): Launch (recipes, then the few fields a run asks), Running (every task not done,
one trace line each), Finished (done tasks, with what the run left beside them), and a Recipe | Trace rail.

Phase 1: Launch shows the exact command and run config a recipe would use; nothing is started from the page.

    render(wiki, L)              the page; tasks.js draws it from the data below
    data(root)                   {recipes, problems, models, sources, archives, running, finished}
    launch(root, body)           the command and run config for a recipe and its asked fields (launchers.command)
    trace(root, task_id)         a task's call log, or its page-flow run's trace when the run folder is known
    preview(root, task_id)       what Release would do, in words
    release(root, task_id)       the forced release the page's confirm makes (the log says it came from the page)

A finished task's run folder (report.md, pageflow/state.json, ratings.jsonl) is found by, in order: `run_folder:` in the
task's front matter (the driver can write it with the task), else the testing layout `.../archives/<run>/<archive>` beside
`.../runs/<run>` (the report's **Task:** line must name the task when there is a report). No link, no richness: the task alone.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from hydra.agents import launchers, tasks
from hydra.machine import chatconf
from hydra.sources import catalog as sources, sourceindex
from hydra.wiki.look import assets

POSTS = ("/tasks/preview", "/tasks/release", "/tasks/launch/preview", "/tasks/trace/preview")
LOG_ROWS = 40
_CALLS = re.compile(r"\s*(\{.*|—.*)$")


def _jl(p: Path) -> list[dict]:
    out = []
    try:
        for ln in p.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    out.append(r)
    except OSError:
        pass
    return out


def _parse(root, tid: str) -> dict | None:
    try:
        return tasks.parse_task(tasks.task_path(root, tid).read_text(encoding="utf-8"))
    except (OSError, tasks.TaskError):
        return None


def _calls(root, tid: str) -> list[dict]:
    return _jl(tasks.tasks_dir(root) / f"{tid}.calls.jsonl")


def _t(s) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _recipe_of(meta: dict, recipes: list[dict]) -> str:
    """The label of the recipe a task most likely came from: the page-flow driver's by its client, else the claude-p recipe of its workflow."""
    wf, client = str(meta.get("workflow") or ""), str(meta.get("client") or "")
    for r in recipes:
        if r["runner"] == "pageflow" and (client == "pageflow" or wf == "pageflow"):
            return r["label"]
    for r in recipes:
        if r["runner"] == "claude-p" and not r["readonly"] and wf and r["workflow"] == wf:
            return r["label"]
    return wf


def _log(calls: list[dict], n: int) -> list[dict]:
    """The latest `n` calls, latest first."""
    return [{"at": str(c.get("at") or "")[11:19], "tool": str(c.get("tool") or ""), "step": c.get("step"), "ok": bool(c.get("ok")),
             "ms": c.get("ms")} for c in reversed(calls[-n:])]


def _run_folder(root, meta: dict, tid: str) -> Path | None:
    f = meta.get("run_folder")
    if f and Path(str(f)).is_dir():
        return Path(str(f))
    arc = Path(root).resolve()
    if arc.parent.parent.name != "archives":
        return None
    cand = arc.parent.parent.parent / "runs" / arc.parent.name
    if not cand.is_dir():
        return None
    rep = cand / "report.md"
    if rep.is_file():
        m = re.search(r"\*\*Task:\*\* (\S+)", rep.read_text(encoding="utf-8", errors="replace"))
        return cand if m and m.group(1) == tid else None
    return cand if (cand / "ratings.jsonl").is_file() else None


def _pages(folder: Path) -> list[list]:
    """The run's pages for its strip: [[page, status, records, redaction]], status as the driver writes it (todo, doing, done,
    escalated, empty, redacted). progress.json has the live status, state.json the records and the triage's share of
    redacted lines; redaction is its level ("partial", "mostly", "entire", or "" for none) from `sourceindex.redaction`, the
    rule Apollo's run view draws by. [] when neither file is there."""
    def read(p):
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    pf = folder / "pageflow"
    live = (read(pf / "progress.json").get("pages") or {})
    kept = (read(pf / "state.json").get("pages") or {})
    keys = sorted({*live, *kept}, key=lambda k: int(k) if str(k).isdigit() else 0)
    pdf = bool((read(pf / "state.json").get("profile") or {}).get("pages"))     # a PDF's pages are numbered; a text is read in parts
    out = []
    for k in keys:
        if not str(k).isdigit():
            continue
        p = kept.get(k) or {}
        st = str(live.get(k) or p.get("status") or "todo")
        out.append([int(k), st, int(p.get("records") or 0),
                    sourceindex.redaction((p.get("triage") or {}).get("redacted_share"), "redacted" if st == "redacted" else "", pdf) or ""])
    return out


def _report(folder: Path) -> dict:
    """The richness chips, collection counts, totals and wall time of a page-flow report.md (read only)."""
    try:
        s = (folder / "report.md").read_text(encoding="utf-8")
    except OSError:
        return {}
    out: dict = {}
    m = re.search(r"\*\*Wall time:\*\* ([\d.]+)", s)
    out["wall_min"] = float(m.group(1)) if m else None
    targets = []
    if "## Richness" in s:
        for row in re.findall(r"^\| (.+?) \| (.+?) \| (.+?) \| (.+?) \|$", s.split("## Richness")[1].split("Run:")[0], re.M)[1:]:
            v = row[2]
            targets.append({"name": row[0], "bar": row[1], "value": v.replace("✓", "").replace("✗", "").strip(), "ok": "✓" in v})
    out["targets"] = targets
    out["collections"] = {k: int(v) for k, v in re.findall(r"^- (actors|bodies|events|material|places): (\d+)", s, re.M)}
    out["usd"] = round(sum(float(x) for x in re.findall(r"^\| (?:haiku|sonnet) \| \d+ \| \d+ \|.*\| ([\d.]+) \|$", s, re.M)), 2)
    m = re.search(r"Run: (\d+) records, (\d+) entities", s)
    out["records"], out["entities"] = (int(m.group(1)), int(m.group(2))) if m else (None, None)
    return out


def _ratings(folder: Path) -> dict | None:
    rows = [r for r in _jl(folder / "ratings.jsonl") if isinstance(r.get("score"), int) and 0 <= r["score"] <= 4]
    if not rows:
        return None
    cp = rows[-1].get("checkpoint")
    rows = [r for r in rows if r.get("checkpoint") == cp]
    return {"checkpoint": cp, "scores": [[str(r.get("area") or ""), r["score"]] for r in rows]}


def _next_step(task: dict) -> dict | None:
    nxt = next((s for s in tasks._steps(task) if s["status"] == "open"), None)
    return {"code": nxt["code"], "text": _CALLS.sub("", nxt["text"])[:60]} if nxt else None


def _sources(root) -> list[dict]:
    try:
        return [{"id": x["id"], "title": x["title"], "file": x.get("url") or ""}
                for x in sources.catalog(root).values() if not x["document"]][:200]
    except Exception:                                       # no build yet: the picker is just empty
        return []


def data(root) -> dict:
    rec = launchers.load(root)
    recipes = rec["recipes"]
    running, finished = [], []
    for t in tasks.list_tasks(root):
        task = _parse(root, t["id"])
        if not task:
            continue
        m = task["meta"]
        calls = _calls(root, t["id"])
        row = {"id": t["id"], "title": t["title"], "recipe": _recipe_of(m, recipes), "workflow": t["workflow"] or "",
               "collection": t["collection"] or "", "status": t["status"], "holder": t["holder"] or "", "model": str(m.get("model") or ""),
               "since": t["since"] or "", "done": t["done"], "total": t["total"], "blocked": t["blocked"], "step": _next_step(task),
               "calls": len(calls), "idle": t["idle"] or "", "stale": bool(t["stale"]), "log": _log(calls, LOG_ROWS)}
        if t["status"] != "done":
            folder = _run_folder(root, m, t["id"])
            if folder:
                row["pages"] = _pages(folder)
            running.append(row)
            continue
        first = _t(calls[0].get("at")) if calls else None
        end = _t(m.get("closed_at")) or (_t(calls[-1].get("at")) if calls else None)
        row["wall_min"] = round((end - first).total_seconds() / 60, 1) if first and end else None
        row["closed_at"] = str(m.get("closed_at") or "")
        folder = _run_folder(root, m, t["id"])
        if folder:
            row.update({k: v for k, v in _report(folder).items() if v not in (None, "")})
            row["ratings"] = _ratings(folder)
            row["flow"] = (folder / "pageflow" / "trace.jsonl").is_file()
            row["pages"] = _pages(folder)
        finished.append(row)
    finished.sort(key=lambda r: r["closed_at"], reverse=True)
    return {"recipes": recipes, "problems": rec["problems"],
            "models": [{"id": x["id"], "label": x["label"]} for x in chatconf.models()],
            "sources": _sources(root), "archive": str(root), "running": running, "finished": finished}


def render(wiki, L) -> str:
    blob = json.dumps(data(wiki.root), ensure_ascii=False).replace("</", "<\\/")
    return wiki.frame(L, "Tasks", "<h1>Tasks</h1><div id=tl class=tl></div>"
                      f"<script type=application/json id=tl-data>{blob}</script>"
                      f"<script>window.TASKS_LIVE={json.dumps(not L.static)}</script>{assets.tag('tasks.js')}")


def launch(root, body: dict) -> dict:
    """The command and the run config a recipe would use with the asked fields. Starts nothing."""
    r = launchers.recipe(root, str(body.get("recipe") or ""))
    if not r:
        raise ValueError("no such recipe")
    asked = body.get("asked") if isinstance(body.get("asked"), dict) else {}
    return {"ok": True, **launchers.command(r, asked)}


def trace(root, task_id: str) -> dict:
    """A done task's page-flow trace when its run folder is known, else the task's call log (latest first)."""
    task = _parse(root, task_id)
    if not task:
        raise ValueError(f"no task '{task_id}'")
    folder = _run_folder(root, task["meta"], task_id) if task["meta"].get("status") == "done" else None
    flow = folder / "pageflow" / "trace.jsonl" if folder else None
    if flow and flow.is_file():
        keep = ("t", "stage", "verb", "object", "descriptor", "who", "kind", "page", "n")
        rows = []
        for r in _jl(flow):
            d = {k: r.get(k) for k in keep}
            if r.get("detail"):
                d["detail"] = str(r["detail"])[:170]
            rows.append(d)
        return {"kind": "flow", "rows": rows}
    return {"kind": "calls", "rows": _log(_calls(root, task_id), 400)}


def preview(root, task_id: str) -> dict:
    info = tasks.get_task(root, task_id)
    if info["status"] != "checked-out":
        return {"text": f"{info['title']} is not checked out.", "ok": False}
    c = info["counts"]
    return {"ok": True,
            "text": (f"Release {info['title']} from {info['holder']}? It becomes open again; its {c['done']} done "
                     f"step{'s' if c['done'] != 1 else ''} and its log stay. {info['holder']} can no longer tick its steps.")}


def release(root, task_id: str) -> dict:
    out = tasks.unlock_task(root, task_id, "released from the Tasks page")
    return {"ok": True, "status": out["status"]}

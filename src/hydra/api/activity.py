"""api/activity.py — what hydra kept of the work done in an archive, read for a front end that shows it (Apollo's run view).

    calls(root, window=None)    every call hydra logged in `.hydra/tasks/*.calls.jsonl`, in time order: {at (time of day), stamp,
                                tool, ms, ok, error, args, step, note, task}; a task call (checkout, step, close) carries `task`,
                                the step it ticked ({id, title, result}) or the task's title. `window` (start, end) epoch seconds
                                keeps those inside it (2 s slack).
    tasks(root)                 [{id, title, status, holder, model, steps_done, steps_total, last, created, touched}]: one per
                                `.hydra/tasks/<id>.md`, in file order; `created` and `touched` the first and last log times.
    questions(root)             the questions agents asked the person (`.hydra/review/questions.yaml`), in the order asked.
    epoch(stamp) / in_window(stamp, window)   a log time (UTC "Z", or a naive local one) as epoch seconds / inside a window.

Nothing is written, and nothing is kept between calls."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from hydra.agents import tasks as htasks
from hydra.review import questions as hquestions

TASK_TOOLS = ("task_checkout", "task_step", "task_close")
_STAMP = re.compile(r"^- (\d{4}-\d\d-\d\dT[\d:]+Z?) ")


def epoch(stamp) -> float | None:
    try:
        return datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def in_window(stamp, window) -> bool:
    if not window:
        return True
    t = epoch(stamp)
    return t is not None and window[0] - 2 <= t <= window[1] + 2


def _lines(path: Path) -> list[dict]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    out = []
    for ln in text.splitlines():
        try:
            row = json.loads(ln)
        except ValueError:
            continue
        if isinstance(row, dict):
            out.append(row)
    return out


def _words(root, tid: str) -> dict:
    """One task file's words: {title, steps: {code: {title, result}}}."""
    try:
        task = htasks.parse_task(htasks.task_path(root, tid).read_text(encoding="utf-8"))
    except (OSError, htasks.TaskError):
        return {"title": "", "steps": {}}
    steps = {i["code"]: {"title": i["text"], "result": i["result"]} for s in task["sections"] for i in s["items"] if i["kind"] == "step"}
    return {"title": str(task["meta"].get("title") or "").strip(), "steps": steps}


def _task_note(tool, args, words: dict) -> dict | None:
    if tool == "task_step":
        sid = (args or {}).get("step")
        s = words["steps"].get(sid) if isinstance(sid, str) else None
        return {"id": sid, "title": s["title"], "result": s["result"]} if s else None
    return {"title": words["title"]} if words["title"] else None


def calls(root, window=None) -> list[dict]:
    root = Path(root)
    rows = []
    for f in sorted(htasks.tasks_dir(root).glob("*.calls.jsonl")):
        words = None
        for r in _lines(f):
            if r.get("tool") in TASK_TOOLS:
                words = words or _words(root, f.name.removesuffix(".calls.jsonl"))
                r = {**r, "task": _task_note(r.get("tool"), r.get("args"), words)}
            rows.append(r)
    rows.sort(key=lambda r: str(r.get("at") or ""))
    return [{"at": str(r.get("at") or "")[11:19] or str(r.get("at") or ""), "stamp": r.get("at"), "tool": r.get("tool"), "ms": r.get("ms"),
             "ok": r.get("ok", True), "error": r.get("error"), "args": r.get("args"), "step": r.get("step"),
             "note": r.get("note") if isinstance(r.get("note"), dict) else None, "task": r.get("task")}
            for r in rows if in_window(r.get("at"), window)]


def tasks(root) -> list[dict]:
    out = []
    for f in sorted(htasks.tasks_dir(root).glob("*.md")):
        try:
            task = htasks.parse_task(f.read_text(encoding="utf-8"))
        except (OSError, htasks.TaskError):
            continue
        meta, log = task["meta"], task["log"]
        steps = [i for s in task["sections"] for i in s["items"] if i["kind"] == "step"]
        found = [m.group(1) for m in (_STAMP.match(ln) for ln in log) if m]
        out.append({"id": meta.get("id") or f.stem, "title": meta.get("title") or "", "status": meta.get("status"),
                    "holder": meta.get("holder"), "model": meta.get("model"),
                    "steps_done": sum(s["status"] in ("done", "skipped") for s in steps), "steps_total": len(steps),
                    "last": log[-1].lstrip("- ").strip() if log else "",
                    "created": found[0] if found else None, "touched": found[-1] if found else None})
    return out


def questions(root) -> list[dict]:
    return hquestions.load(root)

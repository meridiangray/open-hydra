"""workflows.py — the step lists a task starts from, and the guide each one renders as.

A workflow is one YAML file: its blocks of steps, each step with a short checkbox `text` and the
instructions an agent follows (`do`, `done`, `stop`, the `tool` to call, an optional `verify` check
that must pass before the step can be ticked). The task file copies the checkbox lines; `guide`
renders the same file as the workflow's guide, so the two never drift.

Built-in workflows live in `hydra/workflows/*.yaml`; an archive may add or override one in
`.hydra/workflows/*.yaml`. `_views.yaml` holds the block each wiki view adds to a task.

    list_workflows(root=None)                  -> [{name, title, use_when, guides, blocks, steps, source}]
    load_workflow(name, root=None)             -> the workflow (an old name in RENAMED loads its new one)
    expand_blocks(wf, views=None, subjects=None) -> (blocks, guides)
    step_spec(wf, views, code)                 -> the step's full spec (tool, do, done, stop, verify, guide)
    render_workflow(name, root=None)           -> the workflow as a Markdown guide
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

from hydra.archive import layout

WORKFLOWS_DIR = Path(__file__).resolve().parents[1] / "workflows"
VIEWS_FILE = WORKFLOWS_DIR / "_views.yaml"
ORDER = ("enrich", "view-prep", "places", "review", "resource", "country-audit", "media",
         "label", "collection-shape", "geo-analysis")
STEP_KEYS = ("code", "text", "tool", "do", "done", "stop", "verify", "guide")
# A built-in renamed: tasks written under the old name still load it (an archive's own workflow of that name wins).
RENAMED = {"links": "wikidata"}                       # 2026-11-26: Links became Wikidata; its merges went to Assemble


class WorkflowError(ValueError):
    pass


@lru_cache(maxsize=1)
def view_blocks() -> dict[str, dict]:
    """{view: {code, title, guide, steps}}: the block each view adds to a task."""
    doc = yaml.safe_load(VIEWS_FILE.read_text(encoding="utf-8")) if VIEWS_FILE.is_file() else {}
    return dict((doc or {}).get("views") or {})


def _load_file(path: Path, source: str) -> dict:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not doc.get("name"):
        raise WorkflowError(f"{path.name}: a workflow is a mapping with a `name`")
    return {**doc, "source": source}


def _catalog(root: Path | None = None) -> dict[str, dict]:
    found: dict[str, dict] = {}
    dirs = [(WORKFLOWS_DIR, "builtin")]
    if root is not None:
        dirs.append((Path(root) / layout.WORKFLOWS_DIR, "archive"))
    for d, source in dirs:
        if d.is_dir():
            for p in sorted(d.glob("*.yaml")):
                if not p.name.startswith("_"):
                    w = _load_file(p, source)
                    found[str(w["name"])] = w
    return found


def _count(w: dict) -> int:
    return sum(len(b.get("steps") or ()) for b in (w.get("blocks") or {}).values())


def list_workflows(root=None) -> list[dict]:
    """Every workflow (built-in, then the archive's), with what it is for."""
    cat = _catalog(Path(root) if root else None)
    rank = {n: i for i, n in enumerate(ORDER)}
    return [{"name": n, "title": cat[n].get("title") or n, "use_when": cat[n].get("use_when") or "",
             "guides": list(cat[n].get("guides") or ()), "blocks": list(cat[n].get("blocks") or {}),
             "steps": _count(cat[n]), "source": cat[n]["source"]}
            for n in sorted(cat, key=lambda n: (rank.get(n, 50), n))]


def load_workflow(name: str, root=None) -> dict:
    cat = _catalog(Path(root) if root else None)
    key = str(name or "").strip()
    if key not in cat and RENAMED.get(key) in cat:
        return cat[RENAMED[key]]
    if key not in cat:
        raise WorkflowError(f"no workflow '{key}' (workflows: {', '.join(sorted(cat))})")
    return cat[key]


def _norm(steps) -> list[dict]:
    out = []
    for s in steps or ():
        if isinstance(s, list):
            out.append({"code": str(s[0]), "text": str(s[1])})
        elif isinstance(s, dict):
            out.append({k: str(s[k]).strip() for k in STEP_KEYS if s.get(k) is not None})
    return out


def _view_spec(wf: dict, view: str) -> dict | None:
    return (wf.get("view_blocks") or {}).get(view) or view_blocks().get(view)


def expand_blocks(wf: dict, views=None, subjects=None) -> tuple[list[dict], list[str]]:
    """The task's blocks, in order: the workflow's (a `repeat: subject` block once per subject, or once
    titled "Subject" when none is named yet), then one block per view. -> (blocks, guides to read)."""
    subj = [str(s).strip() for s in (subjects or ()) if str(s).strip()]
    out: list[dict] = []
    for key, spec in (wf.get("blocks") or {}).items():
        title = str(spec.get("title") or key)
        steps = _norm(spec.get("steps"))
        if spec.get("repeat") == "subject":
            for s in subj or [None]:
                out.append({"code": str(key), "subject": s, "steps": [dict(x) for x in steps],
                            "title": title.replace("{subject}", s) if s else title.split(":")[0].strip()})
        else:
            out.append({"code": str(key), "title": title, "steps": steps})
    guides = list(dict.fromkeys(str(g) for g in (wf.get("guides") or ())))
    for v in views or ():
        spec = _view_spec(wf, v)
        if not spec:
            continue
        out.append({"code": str(spec.get("code") or v.upper()), "title": str(spec.get("title") or f"View: {v}"),
                    "view": v, "steps": _norm(spec.get("steps"))})
        g = str(spec.get("guide") or f"views/{v}")
        if g not in guides:
            guides.append(g)
    return out, guides


def step_spec(wf: dict, views, code: str) -> dict | None:
    """The full spec of step `code` in a task built from `wf` with `views`."""
    blocks, _ = expand_blocks(wf, views=views)
    want = str(code or "").casefold()
    return next((s for b in blocks for s in b["steps"] if s["code"].casefold() == want), None)


def subject_block_for(wf: dict, subject: str) -> dict:
    """One more subject block (for `task_add`)."""
    for key, spec in (wf.get("blocks") or {}).items():
        if spec.get("repeat") == "subject":
            return {"code": str(key), "subject": subject, "steps": _norm(spec.get("steps")),
                    "title": str(spec.get("title") or "Subject: {subject}").replace("{subject}", subject)}
    raise WorkflowError(f"workflow '{wf['name']}' has no subject block")


def _render_step(s: dict) -> list[str]:
    head = f"- [ ] **{s['code']}** {s['text']}" + (f" (`{s['tool']}`)" if s.get("tool") else "")
    lines = [head]
    for key, label in (("do", "Do"), ("done", "Done when"), ("stop", "Stop if")):
        if s.get(key):
            lines.append(f"  - {label}: {s[key]}")
    if s.get("verify") == "links_left" or str(s.get("verify") or "").startswith("run_left:"):
        what = "suggestions" if s["verify"] == "links_left" else s["verify"].split(":", 1)[1] + " findings"
        lines.append(f"  - Checked: the task counts the {what} left unhandled when you tick this step; it ticks only "
                     "at 0, and it cannot be skipped.")
    elif s.get("verify"):
        lines.append(f"  - Checked: the task runs `{s['verify'].replace(':', ' ')}` when you tick this step; "
                     "it must pass, or you give the reason its findings are expected.")
    return lines


def render_workflow(name: str, root=None) -> str:
    """The workflow as a guide: what it is for, what to read, then every block's steps."""
    w = load_workflow(name, root)
    lines = [f"# Workflow: {w['name']}", "", str(w.get("title") or "").strip(), ""]
    if w.get("use_when"):
        lines += [f"**Use when:** {w['use_when'].strip()}", ""]
    if w.get("guides"):
        lines += ["**Read first:** " + ", ".join(f"`guide(\"{g}\")`" for g in w["guides"]), ""]
    if w.get("authorize"):
        lines += ["**The person may pre-approve:** " + ", ".join(f"`{t}`" for t in w["authorize"])
                  + " (set as `authorized` on `task_new`).", ""]
    if w.get("notes"):
        lines += [str(w["notes"]).strip(), ""]
    for key, spec in (w.get("blocks") or {}).items():
        title = str(spec.get("title") or key).replace("{subject}", "<subject>")
        lines += [f"## {key}. {title}", ""]
        if spec.get("repeat") == "subject":
            lines += ["One block per subject. Add another with `task_add(subject=...)`.", ""]
        for s in _norm(spec.get("steps")):
            lines += _render_step(s)
        lines.append("")
    lines += ["## Views", "",
              "Each view switched on for the task (or its collection) adds one block of steps at the end. "
              "See `guide(\"views\")`.", ""]
    return "\n".join(lines).rstrip() + "\n"

"""launchers.py — the recipes the Tasks page launches (CK1 phase 1: they are read and shown, never run).

A recipe says how one kind of run is set up: which runner (the page-flow driver, or Claude Code headless), workflow,
context, model, budgets, the collections and views it builds, what it may do unasked (`authorized`), its brief, and the
few fields the Launch card asks each time (`ask`). Definitions, nearest file wins per `id`:

    <archive>/.hydra/rules/launchers.yaml        the archive's own
    <config dir>/launchers.yaml                  this machine's (userdirs.config_dir())
    hydra's .hydra/rules/defaults/launchers.yaml   what hydra ships (the format is described there)

    load(root)                    -> {"recipes": [recipe], "problems": [{id, file, message}]}
    command(recipe, asked, ...)   -> {"command", "files": [{name, text}], "run", "folder"}: what would run it; nothing runs

An invalid entry is reported in `problems` and skipped (a farther file's valid entry of that id still stands); it never
stops the others. Nothing here starts a process or writes a file.
"""
from __future__ import annotations

import json
import re
import shlex
import sys
from datetime import datetime
from pathlib import Path

import yaml

from hydra.agents import contexts, workflows
from hydra.machine import chatconf, userdirs
from hydra.archive import layout, resources

OWN = f"{layout.RULES_DIR}/launchers.yaml"
SHIPPED = resources.TEMPLATE / layout.RULES_DIR / "defaults" / "launchers.yaml"
RUNNERS = ("pageflow", "claude-p")
ASK = ("source", "pages", "archive", "model", "budget", "agents")
# the keys _read and check read (archive/rulekeys.py); a bare list of recipes has no top level to check
READS = {"": ("launchers",),
         "launchers.*": ("id", "label", "runner", "workflow", "context", "model", "escalate", "budgets", "parallel",
                         "triage", "collections", "authorized", "tools", "toolsets", "brief", "rate", "ask", "readonly",
                         "rubric", "driver", "base", "runs")}
ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,40}$")
DRIVER = str(Path(__file__).resolve().parents[4] / "hydra-mcp-testing" / "pageflow" / "pageflow.py")   # beside hydra-git in the repo; a recipe's `driver:` replaces it
PYTHON = shlex.quote(sys.executable)
MCP = "hydra-mcp"                                                                  # the console script on PATH
READONLY_TOOLS = ["ToolSearch", "Read", "Glob", "Grep", "Write"]


def files(root) -> list[Path]:
    """The definition files that exist, nearest first."""
    out = [Path(root) / OWN] if root else []
    out += [userdirs.config_dir() / "launchers.yaml", SHIPPED]
    return [f for f in out if f.is_file()]


def _read(f: Path) -> list:
    try:
        got = yaml.safe_load(f.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"cannot read: {str(exc).splitlines()[0] if str(exc) else exc.__class__.__name__}")
    if got is None:
        return []
    rows = got.get("launchers") if isinstance(got, dict) else got
    if not isinstance(rows, list):
        raise ValueError("a `launchers:` list of recipes")
    return rows


def _int(v, what: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0 or int(v) != v:
        raise ValueError(f"{what}: a whole number, 0 or more")
    return int(v)


def _list(v, what: str) -> list[str]:
    if v is None:
        return []
    if not isinstance(v, list) or not all(isinstance(x, (str, int)) for x in v):
        raise ValueError(f"{what}: a list of names")
    return [str(x) for x in v]


def _brief(v, base: Path) -> str:
    text = str(v or "").strip()
    if text and "\n" not in text and " " not in text and text.endswith(".md"):
        p = Path(text) if Path(text).is_absolute() else base / text
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError:
            raise ValueError(f"brief: cannot read {text}")
    return text


def check(row, base: Path, root=None, wfs: set | None = None, ctxs: set | None = None, models: set | None = None) -> dict:
    """One recipe, validated and normalised. Raises ValueError saying what is wrong."""
    if not isinstance(row, dict):
        raise ValueError("a mapping")
    rid = str(row.get("id") or "")
    if not ID.match(rid):
        raise ValueError(f"id: lowercase letters, digits, - _ . ({rid!r})")
    wfs = wfs if wfs is not None else {w["name"] for w in workflows.list_workflows(root)}
    ctxs = ctxs if ctxs is not None else {c["name"] for c in contexts.list_contexts(root)}
    models = models if models is not None else {m["id"] for m in chatconf.models()}
    runner = str(row.get("runner") or "")
    if runner not in RUNNERS:
        raise ValueError(f"runner: one of {', '.join(RUNNERS)}")
    wf = str(row.get("workflow") or "")
    if wf and wf not in wfs:
        raise ValueError(f"workflow: no workflow '{wf}'")
    ctx = str(row.get("context") or "")
    if ctx and ctx not in ctxs:
        raise ValueError(f"context: no context '{ctx}'")
    out = {"id": rid, "label": str(row.get("label") or rid), "runner": runner, "workflow": wf, "context": ctx}
    for k in ("model", "escalate"):
        v = str(row.get(k) or "")
        if v and v not in models:
            raise ValueError(f"{k}: no model '{v}' in the chat models")
        out[k] = v
    if not out["model"]:
        raise ValueError("model: needed")
    b = row.get("budgets") or {}
    if not isinstance(b, dict):
        raise ValueError("budgets: a mapping")
    out["budgets"] = {str(k): None if v is None else _int(v, f"budgets.{k}") for k, v in b.items()}    # null: no limit
    out["parallel"] = _int(row["parallel"], "parallel") if row.get("parallel") is not None else 0
    t = row.get("triage") or {}
    if not isinstance(t, dict):
        raise ValueError("triage: a mapping")
    out["triage"] = dict(t)
    cols = row.get("collections") or {}
    if not isinstance(cols, dict) or not all(isinstance(v, list) for v in cols.values()):
        raise ValueError("collections: a mapping of collection to its list of views")
    out["collections"] = {str(k): [str(x) for x in v] for k, v in cols.items()}
    out["authorized"] = _list(row.get("authorized"), "authorized")
    out["tools"] = _list(row.get("tools"), "tools")
    out["toolsets"] = str(row.get("toolsets") or "")
    out["brief"] = _brief(row.get("brief"), base)
    out["rate"] = str(row.get("rate") or "")
    ask = _list(row.get("ask"), "ask")
    bad = [a for a in ask if a not in ASK]
    if bad:
        raise ValueError(f"ask: {', '.join(bad)} not among {', '.join(ASK)}")
    out["ask"] = ask
    out["readonly"] = bool(row.get("readonly"))
    for k in ("rubric", "driver", "base", "runs"):
        out[k] = str(row.get(k) or "")
    return out


def load(root) -> dict:
    """{"recipes": [...], "problems": [...]}: shipped order first, then ids only a nearer file has."""
    fs = files(root)
    wfs = {w["name"] for w in workflows.list_workflows(root)}
    ctxs = {c["name"] for c in contexts.list_contexts(root)}
    models = {m["id"] for m in chatconf.models()}
    got: dict[str, dict] = {}
    problems = []
    for f in reversed(fs):                                   # farthest first, so a nearer file replaces by id
        try:
            rows = _read(f)
        except ValueError as exc:
            problems.append({"id": "", "file": str(f), "message": str(exc)})
            continue
        for row in rows:
            try:
                r = check(row, f.parent, root, wfs, ctxs, models)
            except ValueError as exc:
                problems.append({"id": str(row.get("id") or "") if isinstance(row, dict) else "", "file": str(f), "message": str(exc)})
                continue
            r["file"] = str(f)
            got[r["id"]] = r
    return {"recipes": list(got.values()), "problems": problems}


def recipe(root, rid: str) -> dict | None:
    return next((r for r in load(root)["recipes"] if r["id"] == rid), None)


# ---- the command: what would run it, as text ----

def _asked(r: dict, a: dict) -> dict:
    a = a if isinstance(a, dict) else {}
    pages = a.get("pages") or []
    pages = [int(x) for x in pages if str(x).lstrip("-").isdigit()][:2] if isinstance(pages, (list, tuple)) else []
    budget = a.get("budget")
    budgets = dict(r["budgets"])
    if str(budget or "").isdigit():
        budgets["calls"] = int(budget)
    elif str(budget or "").strip().lower() == "none":                 # the Launch card's No limit
        budgets["calls"] = None
    agents = str(a.get("agents") or "").strip()
    agents = int(agents) if agents.isdigit() and int(agents) >= 1 else r["parallel"]
    return {"source": a.get("source") if isinstance(a.get("source"), dict) else {"title": str(a.get("source") or "")},
            "pages": pages if len(pages) == 2 and pages[0] <= pages[1] else [], "archive": str(a.get("archive") or "") or "new",
            "model": str(a.get("model") or "") or r["model"], "budgets": budgets, "agents": agents}


def _yaml(d) -> str:
    return yaml.safe_dump(d, sort_keys=False, allow_unicode=True, default_flow_style=False, width=100).rstrip("\n")


def command(r: dict, asked: dict | None = None, now: datetime | None = None) -> dict:
    """What would run `r` with the asked fields: {"run", "folder", "command", "files": [{name, text}]}. Starts nothing, writes nothing."""
    a = _asked(r, asked or {})
    now = now or datetime.now()
    run = f"{now:%Y-%m-%d}-{r['id']}-{now:%H%M}"
    runs = Path(r["runs"]).expanduser() if r["runs"] else userdirs.config_dir() / "runs"
    folder = runs / run
    src = a["source"]
    new = a["archive"] == "new"
    arc = str(folder / "archive" / "archive") if new else a["archive"]
    pages = a["pages"]
    if r["runner"] == "pageflow":
        cfg = {"run": run, "run_folder": str(folder),
               "source": {"file": src.get("file") or "<the source's file>", "title": src.get("title") or ""},
               "archive": {"path": arc, "name": f"{src.get('title') or r['label']}" + (f" (pp. {pages[0]}-{pages[1]})" if pages else ""),
                           "prefix": "archive"}}
        if pages:
            cfg["pages"] = {"from": pages[0], "to": pages[1]}
        if r["triage"]:
            cfg["triage"] = r["triage"]
        cfg.update({"context": r["context"], "brief": r["brief"],
                    "collections": {k: {"views": v} for k, v in r["collections"].items()},
                    "authorized": r["authorized"],
                    "models": {"haiku": a["model"], "sonnet": r["escalate"] or a["model"]},
                    "budgets": {"haiku": a["budgets"].get("calls", 0), "sonnet": a["budgets"].get("escalations", 0),   # None: no limit
                                **{k: v for k, v in a["budgets"].items() if k not in ("calls", "escalations")}}})
        if a["agents"]:
            cfg["parallel"] = a["agents"]
        cfg["hydra"] = {"command": MCP, "toolsets": "all", "timeout": 600}
        text = _yaml(cfg)
        if r["base"]:
            text = (f"# card, route and group come from the base config {r['base']}; the fields below are laid over it\n" + text)
        else:
            text = ("# the driver also reads card, route and group sections; this recipe names no `base:` config for them\n" + text)
        path = folder / "config.yaml"
        driver = r["driver"] or DRIVER
        cmd = f"{PYTHON} {shlex.quote(driver)} run {shlex.quote(str(path))}"
        return {"run": run, "folder": str(folder), "command": cmd, "files": [{"name": str(path), "text": text}]}
    # claude-p: one prompt on stdin, the MCP config beside it
    tools = r["tools"] or READONLY_TOOLS
    if a["agents"] > 1 and "Agent" not in tools:
        tools = [*tools, "Agent"]
    mcp = {"mcpServers": {"hydra": {"command": MCP, "args": [],
                                    "env": {"HYDRA_MCP_TOOLSETS": r["toolsets"] or "core"}}}}
    mcp_path, prompt_path = folder / "mcp.json", folder / "prompt.md"
    lines = [f"# {r['label']}", ""]
    if r["readonly"]:
        lines += [f"Read only: change nothing. Rate the run in `{arc}` against the rubric"
                  + (f" `{r['rubric']}`" if r["rubric"] else "") + ".", ""]
    else:
        lines += [f"- Source: {src.get('file') or src.get('title') or '<the source>'}"]
        lines += [f"- Archive: {'create ' if new else ''}`{arc}`"]
        if pages:
            lines += [f"- Pages: {pages[0]}-{pages[1]} only"]
        if r["workflow"]:
            lines += [f"- Workflow: {r['workflow']}"]
        if r["context"]:
            lines += [f"- Context: {r['context']}: make every task with context=\"{r['context']}\"."]
        lines += [f"- At task_checkout pass model=\"{a['model']}\" and client=\"claude-code\"."]
        if a["agents"] > 1:
            lines += [f"- Agents: run up to {a['agents']} subagents at once (the Agent tool), each on its own pages or task."]
        if r["authorized"]:
            lines += ["- Agreed in advance (put these in each task's `authorized` list): " + ", ".join(r["authorized"])]
        if r["collections"]:
            lines += ["- Collections: " + "; ".join(f"{k} ({', '.join(v)})" for k, v in r["collections"].items())]
        lines += [""]
    lines += ["Every hydra call passes `archive` with the path above.", ""]
    if r["brief"]:
        lines += ["## Brief", "", r["brief"], ""]
    prompt = "\n".join(lines).rstrip("\n") + "\n"
    allowed = ["mcp__hydra"] + [t for t in tools if t != "mcp__hydra"]
    plain = [t for t in tools if not t.startswith("mcp__")]
    cmd = (f"cd {shlex.quote(str(folder))} && claude -p --model {shlex.quote(a['model'])} --mcp-config {shlex.quote(str(mcp_path))} "
           f"--strict-mcp-config --tools {' '.join(plain)} --allowedTools {' '.join(allowed)} "
           f"--output-format stream-json --verbose < prompt.md > transcript.jsonl 2> stderr.txt")
    return {"run": run, "folder": str(folder), "command": cmd,
            "files": [{"name": str(mcp_path), "text": json.dumps(mcp, indent=2)}, {"name": str(prompt_path), "text": prompt}]}

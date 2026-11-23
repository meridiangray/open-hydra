"""contexts.py — the brief a task runs under: what to keep and drop, how sure facts are marked, which charts to fit.

A context is one YAML file. Built-in contexts live in `hydra/contexts/*.yaml`; an archive may add or
override one in `.hydra/contexts/*.yaml`. A workflow is the procedure; a context is why and what.

    list_contexts(root=None)               -> [{name, title, use_when, charts, route, source}]
    load_context(name, root=None)          -> the full mapping (refused when it has problems)
    validate(ctx, root=None)               -> [problem, ...]
    rank_contexts(root, task=None, words="") -> [{name, title, score, why}], best first, `general` last
    render_context(name, root=None)        -> the context as a Markdown guide
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from hydra import layout

CONTEXTS_DIR = Path(__file__).resolve().parent / "contexts"
DEFAULT = "general"
LIST_KEYS = ("keep", "drop", "schemas", "charts", "route", "collections", "gate")


class ContextError(ValueError):
    pass


def _read(path: Path) -> dict:
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise ContextError(f"{path.name}: cannot read ({e})") from None
    if not isinstance(doc, dict) or not doc.get("name"):
        raise ContextError(f"{path.name}: a context is a mapping with a `name`")
    return doc


def _catalog(root=None) -> dict[str, tuple[dict, str, str]]:
    """{name: (mapping, source, file name)}: the built-in contexts, then the archive's over them."""
    found: dict[str, tuple[dict, str, str]] = {}
    dirs = [(CONTEXTS_DIR, "builtin")]
    if root is not None:
        dirs.append((Path(root) / layout.CONTEXTS_DIR, "archive"))
    for d, source in dirs:
        if d.is_dir():
            for p in sorted(d.glob("*.yaml")):
                try:
                    doc = _read(p)
                except ContextError:
                    if source == "builtin":
                        raise
                    continue
                found[str(doc["name"])] = (doc, source, p.stem)
    return found


def validate(ctx: dict, root=None, file_name: str | None = None) -> list[str]:
    """The problems of a context: unknown record types, basis words, charts, workflows; a name that is not the file's."""
    from hydra import labels, schema, workflows
    from hydra.wiki import viewcheck
    out: list[str] = []
    name = str(ctx.get("name") or "")
    if not name:
        out.append("no `name`")
    if file_name is not None and name != file_name:
        out.append(f"name '{name}' does not match the file name '{file_name}'")
    for k in ("title", "use_when"):
        if not str(ctx.get(k) or "").strip():
            out.append(f"no `{k}`")
    for k in LIST_KEYS:
        if k in ctx and not isinstance(ctx[k], list):
            out.append(f"`{k}` must be a list")
    if not isinstance(ctx.get("basis") or {}, dict):
        out.append("`basis` must be a mapping of basis word to when to use it")
    schema.ensure()
    for s in ctx.get("schemas") or ():
        if str(s) not in schema.SCHEMA:
            out.append(f"unknown record type '{s}' in `schemas`")
    for b in (ctx.get("basis") or {}) if isinstance(ctx.get("basis") or {}, dict) else ():
        if str(b) not in labels.STATES:
            out.append(f"unknown basis word '{b}' (valid: {', '.join(labels.STATES)})")
    for c in ctx.get("charts") or ():
        if str(c) not in viewcheck.VIEWS:
            out.append(f"unknown chart '{c}' (valid: {', '.join(viewcheck.VIEWS)})")
    for w in ctx.get("route") or ():
        try:
            workflows.load_workflow(str(w), root)
        except workflows.WorkflowError as e:
            out.append(f"route: {e}")
    return out


def list_contexts(root=None) -> list[dict]:
    """Every context (built-in, then the archive's), with what it is for."""
    cat = _catalog(Path(root) if root else None)
    names = sorted(cat, key=lambda n: (n != DEFAULT, n))
    return [{"name": n, "title": str(cat[n][0].get("title") or n), "use_when": " ".join(str(cat[n][0].get("use_when") or "").split()),
             "charts": list(cat[n][0].get("charts") or ()), "route": list(cat[n][0].get("route") or ()),
             "source": cat[n][1]} for n in names]


def load_context(name: str, root=None) -> dict:
    """The context `name`. An unknown name raises ContextError listing the names; one with problems is refused."""
    cat = _catalog(Path(root) if root else None)
    key = str(name or "").strip()
    if key not in cat:
        raise ContextError(f"no context '{key}' (contexts: {', '.join(sorted(cat))})")
    doc, source, fname = cat[key]
    problems = validate(doc, root, file_name=fname)
    if problems:
        raise ContextError(f"context '{key}' is not valid: " + "; ".join(problems))
    return {**doc, "source": source}


# ---- ranking --------------------------------------------------------------------------------------


def _words(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", str(text or "").casefold()) + " "


def _collection_schemas(root: Path, collection: str | None) -> dict[str, int]:
    if not collection:
        return {}
    from hydra import resources
    from hydra.ingest import parse_records
    counts: dict[str, int] = {}
    for f in resources.record_files(root)[0]:
        if f.stem != collection:
            continue
        try:
            recs = parse_records(f.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            recs = []
        for r in recs:
            s = str(r.get("schema") or "")
            if s:
                counts[s] = counts.get(s, 0) + 1
    return counts


def _scope_text(root: Path) -> str:
    try:
        from hydra import scope
        conf = scope.load(root)
    except Exception:
        return ""
    return " ".join(list(conf["seeds"]["collections"]) + list(conf["seeds"]["entities"]) + list(conf["include"]))


def rank_contexts(root, task=None, words: str = "") -> list[dict]:
    """The contexts, best first: [{name, title, score, why}]. `task` is a task id. Evidence: the task
    collection's record types against each context's `signals.schemas`, the task title and `words` against
    `signals.words`, and the archive's scope words. `general` comes last."""
    root = Path(root)
    title, collection = "", None
    if task:
        from hydra import tasks
        try:
            m = tasks._read(root, task)[1]["meta"]
        except tasks.TaskError:
            m = {}
        title, collection = str(m.get("title") or ""), m.get("collection")
    have = _collection_schemas(root, collection)
    said = _words(f"{title} {words}")
    scope_said = _words(_scope_text(root))
    rows = []
    for c in list_contexts(root):
        try:
            ctx = load_context(c["name"], root)
        except ContextError:
            continue
        if c["name"] == DEFAULT:
            continue
        sig = ctx.get("signals") or {}
        score, why = 0, []
        hit = [(s, have[s]) for s in sig.get("schemas") or () if s in have]
        if hit:
            score += sum(min(n, 5) for _, n in hit)
            why.append("the collection holds " + ", ".join(f"{n} {s}" for s, n in hit))
        for label, text in (("your words", said), ("the archive's scope", scope_said)):
            found = [w for w in sig.get("words") or () if _words(w) in text]
            if found:
                score += 3 * len(found)
                why.append(f"{label} mention " + ", ".join(found))
        rows.append({"name": c["name"], "title": c["title"], "score": score, "why": "; ".join(why) or "no evidence"})
    rows.sort(key=lambda r: (-r["score"], r["name"]))
    if any(c["name"] == DEFAULT for c in list_contexts(root)):
        g = load_context(DEFAULT, root)
        rows.append({"name": DEFAULT, "title": str(g.get("title") or DEFAULT), "score": 0, "why": "the cautious default"})
    return rows


# ---- rendering ------------------------------------------------------------------------------------


def render_context(name: str, root=None) -> str:
    """The context as a guide: keep, drop, gap fill, basis, dates, charts, route, collections, gate questions."""
    c = load_context(name, root)
    lines = [f"# Context: {c['name']}", "", str(c.get("title") or "").strip(), ""]
    lines += [f"**Use when:** {' '.join(str(c['use_when']).split())}", ""]

    def bullets(head: str, items):
        if items:
            lines.extend([f"## {head}", ""] + [f"- {i}" for i in items] + [""])

    bullets("Keep", c.get("keep"))
    bullets("Drop", c.get("drop"))
    if c.get("gap_fill"):
        lines += ["## Gap fill", "", str(c["gap_fill"]).strip(), ""]
    if c.get("schemas"):
        lines += ["## Record types", "", "Put these first, in this order: " + ", ".join(f"`{s}`" for s in c["schemas"]) + ".", ""]
    bullets("Basis", [f"`{k}`: {v}" for k, v in (c.get("basis") or {}).items()])
    if c.get("dates"):
        lines += ["## Dates", "", str(c["dates"]).strip(), ""]
    if c.get("charts"):
        lines += ["## Charts", "", "Fit the collections to these, in order; the first wins where two pull apart: "
                  + ", ".join(f"`{v}`" for v in c["charts"]) + ".", ""]
    else:
        lines += ["## Charts", "", "None of its own: fit the collection's switched-on views.", ""]
    if c.get("route"):
        lines += ["## Route", "", "Workflows, in order: " + ", ".join(f"`{w}`" for w in c["route"]) + ".", ""]
    bullets("Collections", [f"`{x.get('name')}`: {x.get('holds')}" if isinstance(x, dict) else str(x)
                            for x in c.get("collections") or ()])
    bullets("Gate 1 questions", c.get("gate"))
    return "\n".join(lines).rstrip() + "\n"

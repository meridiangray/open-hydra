"""guides.py — the agent guide: short topics read one at a time, through the CLI or the MCP.

Topics are Markdown files in `hydra/guides/` (`start`, `rules`, `views/org`...), except `workflow/<name>`,
which is rendered from the workflow's own file (hydra/workflows.py), so a workflow's guide and the
checklist a task copies from it are one text.

    list_guides(root=None)                    -> [{topic, title, summary, sections}]
    read_guide(topic, section=None, root=None) -> {topic, title, summary, sections, content}
"""
from __future__ import annotations

import re
from pathlib import Path

GUIDES_DIR = Path(__file__).resolve().parent / "guides"
ORDER = ("start", "rules", "sources", "identity", "fields", "tasks", "enrich", "labelling", "geo-drawing", "packages", "views", "tools", "limits", "mistakes")
_H2 = re.compile(r"^##\s+(.+)$", re.M)


class GuideError(ValueError):
    pass


def _parse(topic: str, text: str) -> dict:
    text = text.strip()
    title, summary = topic, ""
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("# ") and title == topic:
            title = s[2:].strip()
        elif title != topic and s and not s.startswith("#"):
            summary = s
            break
    h2s = list(_H2.finditer(text))
    return {"topic": topic, "title": title, "summary": summary,
            "sections": [m.group(1).strip() for m in h2s], "text": text, "_h2": h2s}


def _files() -> dict[str, Path]:
    if not GUIDES_DIR.is_dir():
        return {}
    return {p.relative_to(GUIDES_DIR).with_suffix("").as_posix(): p for p in GUIDES_DIR.rglob("*.md")}


def _rank(topic: str) -> tuple:
    group = 0 if "/" not in topic else 1 if topic.startswith("views/") else 2
    return (group, ORDER.index(topic) if topic in ORDER else 99, topic)


def list_guides(root=None) -> list[dict]:
    """Every topic, `start` first: its title, one-line summary and section headings."""
    from hydra import workflows
    out = []
    for topic, p in _files().items():
        d = _parse(topic, p.read_text(encoding="utf-8"))
        out.append({"topic": topic, "title": d["title"], "summary": d["summary"], "sections": d["sections"]})
    for w in workflows.list_workflows(root):
        d = _parse(f"workflow/{w['name']}", workflows.render_workflow(w["name"], root))
        out.append({"topic": d["topic"], "title": d["title"], "summary": w["use_when"] or w["title"],
                    "sections": d["sections"]})
    return sorted(out, key=lambda g: _rank(g["topic"]))


def _slice(parsed: dict, section: str) -> tuple[str, str]:
    """One `##` section, by its number or letter ("4", "B"), its start, or words in it."""
    want = section.strip().casefold()
    hits = []
    for i, m in enumerate(parsed["_h2"]):
        low = m.group(1).strip().casefold()
        code = re.split(r"[\s.:]+", low, maxsplit=1)[0]
        if low == want or code == want or low.startswith(want + ".") or low.startswith(want + " "):
            hits.append((0, i))
        elif want in low:
            hits.append((1, i))
    if not hits:
        raise GuideError(f"guide '{parsed['topic']}' has no section '{section}' "
                         f"(sections: {', '.join(parsed['sections']) or 'none'})")
    _, i = min(hits)
    h2s, text = parsed["_h2"], parsed["text"]
    end = h2s[i + 1].start() if i + 1 < len(h2s) else len(text)
    return h2s[i].group(1).strip(), text[h2s[i].start():end].strip()


def read_guide(topic: str, section: str | None = None, root=None) -> dict:
    """One topic, or one `##` section of it."""
    from hydra import workflows
    norm = str(topic or "").strip().strip("/").removesuffix(".md")
    if not norm:
        raise GuideError("give a topic; guide() with none lists them")
    files = _files()
    if norm in files:
        parsed = _parse(norm, files[norm].read_text(encoding="utf-8"))
    elif norm.startswith("context/"):
        from hydra import contexts
        try:
            parsed = _parse(norm, contexts.render_context(norm.split("/", 1)[1], root))
        except (ValueError, OSError, KeyError) as e:
            raise GuideError(str(e)) from None
    elif norm.startswith("workflow/"):
        try:
            parsed = _parse(norm, workflows.render_workflow(norm.split("/", 1)[1], root))
        except workflows.WorkflowError as e:
            raise GuideError(str(e)) from None
    else:
        known = [g["topic"] for g in list_guides(root)]
        close = [t for t in known if norm.casefold() in t.casefold() or t.split("/")[-1] in norm]
        raise GuideError(f"no guide '{norm}'" + (f"; did you mean {', '.join(close)}?" if close
                                                  else f" (topics: {', '.join(known)})"))
    if section:
        heading, content = _slice(parsed, section)
        return {"topic": parsed["topic"], "title": parsed["title"], "section": heading,
                "sections": parsed["sections"], "content": content}
    return {"topic": parsed["topic"], "title": parsed["title"], "summary": parsed["summary"],
            "sections": parsed["sections"], "content": parsed["text"]}

"""chatconf.py — the chat's models and methods, per machine (CK1).

    <config dir>/chat/models.yaml    [{id, label, provider, model, key, endpoint}]    `key` is a secret's NAME, never its value
    <config dir>/chat/methods.yaml   [{id, label, needs_model, prompt, tools, authorized, guides, workflow}]

The defaults below stand in while a file is absent; only `save_models` writes (Apollo's Settings). `options()` is what the browser gets:
ids, labels and whether each can be used now, with the reason when it cannot. It never carries a key's value.
Phase 1 runs only Built-in with Guided; the tool loop comes later. `models.py` turns a row into a provider's model.
"""
from __future__ import annotations

import os
import re

import yaml

from hydra.machine import secrets, userdirs

PROVIDERS = ("builtin", "anthropic", "openai", "google", "openai-compatible", "local")
LOCAL_ENDPOINT = "http://127.0.0.1:11434/v1"          # Ollama's OpenAI-compatible API; a `local` row without an endpoint
# The hosted providers' own addresses (a row's `endpoint` wins); they need a key. Anthropic speaks its native Messages
# format, every other provider the OpenAI chat-completions one (machine/models.py). Another provider is a row, not code.
HOSTED = {"anthropic": "https://api.anthropic.com/v1", "openai": "https://api.openai.com/v1",
          "google": "https://generativelanguage.googleapis.com/v1beta/openai"}
ARCHIVE_WORKFLOW =r"E:\Documents\development\stable\Archive Workflow\WORKFLOW.md"
_ID = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,40}$")

MODELS = [
    {"id": "builtin", "label": "Built-in", "provider": "builtin", "model": "", "key": "", "endpoint": ""},
    {"id": "claude-opus-5-5", "label": "Claude Opus 5.5", "provider": "anthropic", "model": "claude-opus-5-5", "key": "ANTHROPIC_API_KEY", "endpoint": ""},
    {"id": "claude-sonnet-5-5", "label": "Claude Sonnet 5.5", "provider": "anthropic", "model": "claude-sonnet-5-5", "key": "ANTHROPIC_API_KEY", "endpoint": ""},
    {"id": "claude-haiku-5-5", "label": "Claude Haiku 5.5", "provider": "anthropic", "model": "claude-haiku-5-5", "key": "ANTHROPIC_API_KEY", "endpoint": ""},
    {"id": "gemini", "label": "Gemini", "provider": "google", "model": "", "key": "GEMINI_API_KEY", "endpoint": ""},
    {"id": "openai", "label": "OpenAI", "provider": "openai", "model": "", "key": "OPENAI_API_KEY", "endpoint": ""},
    {"id": "local", "label": "Local", "provider": "openai-compatible", "model": "", "key": "", "endpoint": LOCAL_ENDPOINT},
]
_READ = ["details", "find_entities", "get_records", "explain_entity", "neighbors", "paths", "read_page", "sources", "read_source",
         "collections", "view_check"]
METHODS = [
    {"id": "guided", "label": "Guided", "needs_model": False, "prompt": "Answer from the archive with standard replies and choices.",
     "tools": [], "authorized": [], "guides": [], "workflow": ""},
    {"id": "ask", "label": "Ask", "needs_model": True, "prompt": "Answer the question from the archive, reading only what you need. Quote only text you read, and change nothing.",
     "tools": _READ, "authorized": [], "guides": [], "workflow": ""},
    {"id": "enrich", "label": "Enrich", "needs_model": True, "prompt": "Find what kept sources state that the archive lacks, and propose it for the person to confirm.",
     "tools": _READ, "authorized": [], "guides": ["enrich"], "workflow": "enrich"},
    {"id": "review", "label": "Review", "needs_model": True, "prompt": "Check this entity and its records against its sources, and report what is wrong or missing.",
     "tools": _READ + ["check_records"], "authorized": [], "guides": ["review"], "workflow": "review"},
    {"id": "ingest", "label": "Ingest", "needs_model": True, "prompt": "Bring a new source into the archive by the Archive Workflow, confirming each step with the person.",
     "tools": _READ, "authorized": [], "guides": [], "workflow": ARCHIVE_WORKFLOW},
]


def folder():
    return userdirs.config_dir() / "chat"


def _load(name: str, defaults: list[dict]) -> list[dict]:
    f = folder() / name
    try:
        got = yaml.safe_load(f.read_text(encoding="utf-8")) if f.is_file() else None
    except (OSError, yaml.YAMLError):
        got = None
    rows = got.get(name.split(".")[0]) if isinstance(got, dict) else got
    if not isinstance(rows, list):
        return [dict(d) for d in defaults]
    keep = {d["id"]: d for d in defaults}
    out = []
    for r in rows:
        if isinstance(r, dict) and _ID.match(str(r.get("id") or "")):
            out.append({**keep.get(r["id"], {}), **r})
    return out or [dict(d) for d in defaults]


def models() -> list[dict]:
    out = []
    for r in _load("models.yaml", MODELS):
        out.append({"id": str(r["id"]), "label": str(r.get("label") or r["id"]),
                    "provider": r.get("provider") if r.get("provider") in PROVIDERS else "local",
                    "model": str(r.get("model") or ""), "key": str(r.get("key") or ""), "endpoint": str(r.get("endpoint") or "")})
    return out


FIELDS = ("id", "label", "provider", "model", "key", "endpoint")


def save_models(rows: list[dict]) -> list[dict]:
    """Write the model rows to models.yaml, in order; -> models(). ValueError names the first bad row. A key is a NAME."""
    if not isinstance(rows, list) or not rows:
        raise ValueError("At least one model.")
    out, seen = [], set()
    for r in rows:
        if not isinstance(r, dict) or set(r) - set(FIELDS):
            raise ValueError(f"A model row has the fields {', '.join(FIELDS)}.")
        row = {k: str(r.get(k) or "").strip() for k in FIELDS}
        if not _ID.match(row["id"]) or row["id"] in seen:
            raise ValueError(f"Model id {row['id'] or '(none)'}: lower-case letters, digits, . _ -, once each.")
        if row["provider"] not in PROVIDERS:
            raise ValueError(f"{row['id']}: provider is one of {', '.join(PROVIDERS)}.")
        if row["key"] and not secrets.valid(row["key"]):
            raise ValueError(f"{row['id']}: a key name is letters, digits and underscores.")
        if any(c in row[k] for k in FIELDS for c in "\r\n\0"):
            raise ValueError(f"{row['id']}: one line per field.")
        seen.add(row["id"])
        out.append(row)                                       # every field, so a cleared one is not filled from MODELS
    f = folder() / "models.yaml"
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    tmp.write_text(yaml.safe_dump({"models": out}, sort_keys=False, allow_unicode=True), encoding="utf-8")
    os.replace(tmp, f)
    return models()


def methods() -> list[dict]:
    out = []
    for r in _load("methods.yaml", METHODS):
        lst = lambda k: [str(x) for x in (r.get(k) or []) if isinstance(x, (str, int))] if isinstance(r.get(k), list) else []
        out.append({"id": str(r["id"]), "label": str(r.get("label") or r["id"]), "needs_model": bool(r.get("needs_model")),
                    "prompt": str(r.get("prompt") or ""), "tools": lst("tools"), "authorized": lst("authorized"),
                    "guides": lst("guides"), "workflow": str(r.get("workflow") or "")})
    return out


def key_names() -> list[str]:
    """The secret names some model uses, once each, in order."""
    seen = []
    for m in models():
        if m["key"] and m["key"] not in seen:
            seen.append(m["key"])
    return seen


def options() -> dict:
    """What the picker draws. Phase 1: only Built-in with Guided can run, so every other option says why not."""
    ms = []
    for m in models():
        if m["provider"] == "builtin":
            ok, why = True, ""
        elif m["key"] and not secrets.has(m["key"]):
            ok, why = False, f"Needs a key: {m['key']}"
        elif m["provider"] in ("google", "openai") and not m["model"]:
            ok, why = False, "Needs a model"
        else:
            ok, why = False, "No connector yet"
        ms.append({"id": m["id"], "label": m["label"], "available": ok, "why": why})
    mt = []
    for m in methods():
        ok, why = (True, "") if not m["needs_model"] else (False, "No connector yet")
        mt.append({"id": m["id"], "label": m["label"], "available": ok, "why": why})
    return {"models": ms, "methods": mt}

"""chatstore.py — the mini chat's sessions, kept by the app and not by the browser (AK-chat).

    <config dir>/chats/<archive key>/<session id>.jsonl      this machine's, outside the archive; one JSON line per message
    <archive>/.hydra/chats/<session id>.jsonl                 a copy, made only when a person clicks Attach

A session is one archive and one entity (or the archive's own thread) from a start time: its id is
`<UTC start>-<entity body | archive>`. The archive key is `<folder name>-<8 hex of the folder's full path>`, so two
archives with one folder name do not share a folder. A line is {at, who: me|reply, text, entity, links?, next?}.

    append(root, entity, msg)          -> the session id (the entity's latest session, or a new one)
    current(root, entity)              -> (session id | None, [messages])
    close(root, entity)                -> ends the entity's session (Clear): the file stays, the next append starts another
    attach(root, entity)               -> the archive path written, as one history step
    attached(root, entity)             -> [(session id, [messages])] the archive holds for that entity
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from hydra.machine import userdirs
from hydra.archive import layout
from hydra.archive.history import store as history
from hydra.records import keeping
from hydra.universe import redirects

SUB = "chats"
ARCHIVE_THREAD = "archive"
MAX = 4000                                      # characters kept of one message
_ID = re.compile(r"^\d{8}T\d{6}Z-[A-Za-z0-9_.-]{1,80}$")


class ChatError(ValueError):
    pass


def archive_key(root) -> str:
    p = Path(root).resolve()
    name = re.sub(r"[^A-Za-z0-9_.-]+", "-", p.name).strip("-") or "archive"
    return f"{name}-{hashlib.sha256(str(p).casefold().encode()).hexdigest()[:8]}"


def folder(root) -> Path:
    return userdirs.config_dir() / SUB / archive_key(root)


def _thread(entity) -> str:
    e = str(entity or "") or ARCHIVE_THREAD
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", e):
        raise ChatError("Not an entity")
    return e


def _files(d: Path, thread: str) -> list[Path]:
    return sorted(f for f in d.glob(f"*-{thread}.jsonl") if _ID.match(f.stem)) if d.is_dir() else []


def _read(f: Path) -> list[dict]:
    out = []
    for line in f.read_text(encoding="utf-8").splitlines():
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if isinstance(m, dict) and m.get("who") in ("me", "reply"):
            out.append(m)
    return out


def _closed(d: Path, thread: str) -> str:
    try:
        return (d / f".closed-{thread}").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _live(d: Path, thread: str) -> Path | None:
    got = _files(d, thread)
    return got[-1] if got and got[-1].stem != _closed(d, thread) else None


def current(root, entity) -> tuple[str | None, list[dict]]:
    f = _live(folder(root), _thread(entity))
    return (f.stem, _read(f)) if f else (None, [])


def close(root, entity) -> str | None:
    """Clear: end this entity's session. Its file stays on disk (and any attached copy); the next append starts a new one."""
    thread, d = _thread(entity), folder(root)
    f = _live(d, thread)
    if not f:
        return None
    (d / f".closed-{thread}").write_text(f.stem, encoding="utf-8")
    return f.stem


def append(root, entity, msg: dict) -> str:
    thread = _thread(entity)
    who = msg.get("who")
    if who not in ("me", "reply"):
        raise ChatError("who is me or reply")
    d = folder(root)
    d.mkdir(parents=True, exist_ok=True)
    live = _live(d, thread)
    if live:
        sid = live.stem
    else:
        t = int(time.time())
        name = lambda n: f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(n))}-{thread}"
        while (d / f"{name(t)}.jsonl").exists():          # a session cleared within its first second
            t += 1
        sid = name(t)
    row = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "who": who, "text": str(msg.get("text") or "")[:MAX],
           "entity": None if thread == ARCHIVE_THREAD else thread}
    if who == "reply":
        row["links"] = [{"t": str(x.get("t"))[:80], "href": str(x.get("href"))[:300]} for x in (msg.get("links") or [])[:8] if isinstance(x, dict)]
        row["next"] = [str(x)[:30] for x in (msg.get("next") or [])[:6]]
    with (d / f"{sid}.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return sid


def attach(root, entity, who: str | None = None) -> str:
    """Copy the entity's current session into the archive, one history step. Plain JSONL, a copy: later messages
    stay on this machine until it is attached again."""
    sid, msgs = current(root, entity)
    if not sid or not msgs:
        raise ChatError("There is no chat to attach yet.")
    rel = f"{layout.INTERNAL}/{SUB}/{sid}.jsonl"
    with history.hold(root, "Attach chat", who=who):
        if _thread(entity) != ARCHIVE_THREAD:
            keeping.keep(root, _thread(entity), by="chat")    # the archive keeps it under the entry's body: published first
        dest = Path(root) / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in msgs), encoding="utf-8")
    return rel


def attached(root, entity) -> list[tuple[str, list[dict]]]:
    """The sessions attached to the archive for this entry, oldest first; a merged entry's include those attached under
    the bodies redirected to it."""
    d, thread = Path(root) / layout.INTERNAL / SUB, _thread(entity)
    threads = redirects.gathered(root, thread) if thread != ARCHIVE_THREAD else [thread]
    return [(f.stem, _read(f)) for f in sorted((f for t in threads for f in _files(d, t)), key=lambda f: f.name)]

"""io.py — reading and writing an archive's files, one way (hydra-docs plans/imports.md §5).

    read_json(path, default=None)        read_yaml(path, default=None)
    write_json(path, data)               write_yaml(path, data)          write_atomic(path, text_or_bytes)
    read_jsonl(path)                     append_jsonl(path, rows)
    stamp(*paths)                        sha256_file(path)

Reads: a missing file gives `default`; a file that is there but cannot be parsed raises `ValueError` naming it (a
caller that wrote `default` back over a damaged file would lose what was in it). `read_jsonl` is a log: it skips a
line that does not parse (the half line a crash leaves) and a blank line.

Writes are atomic: the text goes to a temp file in the same folder (`.<name>.<random>.part`, which history
skips), is flushed to disk, and replaces the file in one step (`os.replace`), so a reader sees the old file or
the new one, never half of one. UTF-8, a final newline, the file's own line ending (a new file: the platform's, as
`Path.write_text` gives today). The layout is the one hydra writes today, so a file read and written back has no
diff: JSON with `indent=1`, non-ASCII kept, keys in their order (not sorted, unlike the plan's first note: sorting
would rewrite every existing file); YAML block style, keys in their order, non-ASCII kept. `sort_keys=True` sorts
them where a caller wants that. `append_jsonl` also keeps the log's line ending.

`stamp(*paths)` is the (path, size, mtime) fingerprint the caches compare; `sha256_file` reads in blocks."""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
from pathlib import Path

import yaml

try:                                                  # libyaml's C parser when installed (as yamlcache)
    from yaml import CSafeLoader as _Loader
except ImportError:                                   # pragma: no cover
    from yaml import SafeLoader as _Loader

_REPLACE_TRIES = 20                                   # Windows: a reader holding the file open makes replace fail briefly
_READ_TRIES = 10                                      # ... and a read meeting a replace fails briefly too


# ---- reads ----------------------------------------------------------------------------------------------------------

def _text(path) -> str | None:
    """The file's text, or None when it is missing. A read that meets another process's replace can fail for a moment
    (Windows: access denied; a Windows drive under WSL: "No data available"): it is tried again, briefly."""
    for i in range(_READ_TRIES):
        try:
            return Path(path).read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except (IsADirectoryError, UnicodeDecodeError):
            raise
        except OSError:
            if i == _READ_TRIES - 1:
                raise
            time.sleep(0.02)


def read_json(path, default=None):
    """The parsed JSON at `path`; `default` when the file is missing. A file that does not parse raises ValueError."""
    text = _text(path)
    if text is None:
        return default
    try:
        return json.loads(text)
    except ValueError as e:
        raise ValueError(f"{Path(path).name}: not valid JSON ({e})") from None


def read_yaml(path, default=None):
    """The parsed YAML at `path` (safe loader); `default` when the file is missing or empty. A file that does not
    parse raises ValueError."""
    text = _text(path)
    if text is None:
        return default
    try:
        doc = yaml.load(text, Loader=_Loader)
    except yaml.YAMLError as e:
        raise ValueError(f"{Path(path).name}: not valid YAML ({str(e).splitlines()[0] if str(e) else e})") from None
    return default if doc is None else doc


def read_jsonl(path) -> list:
    """One value per line; [] when the file is missing. Blank lines and lines that do not parse are skipped."""
    text = _text(path)
    out = []
    for line in (text or "").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    return out


# ---- writes ---------------------------------------------------------------------------------------------------------

def _newline(p: Path) -> str:
    """The line ending the file at `p` uses now; for a new file, the platform's (what `Path.write_text` writes)."""
    try:
        with open(p, "rb") as f:
            head = f.read(1 << 16)
    except OSError:
        return os.linesep
    i = head.find(b"\n")
    return os.linesep if i < 0 else "\r\n" if i > 0 and head[i - 1:i] == b"\r" else "\n"


def write_atomic(path, data: str | bytes) -> Path:
    """Replace the file at `path` with `data` in one step; makes the folder if needed. Text is written as UTF-8 with
    the file's own line ending (as `Path.write_text` does, each "\\n" becomes it), so a file an archive shares between
    Windows and WSL keeps the ending it has. Bytes are written as given. The file keeps its permission bits."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        nl = _newline(p)
        raw = (data if nl == "\n" else data.replace("\n", nl)).encode("utf-8")
    else:
        raw = bytes(data)
    tmp = p.with_name(f".{p.name}.{secrets.token_hex(4)}.part")
    fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o666)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(tmp, os.stat(p).st_mode & 0o7777)
        except OSError:
            pass
        for i in range(_REPLACE_TRIES):
            try:
                os.replace(tmp, p)
                break
            except PermissionError:
                if os.name != "nt" or i == _REPLACE_TRIES - 1:
                    raise
                time.sleep(0.05)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    _sync_dir(p.parent)
    return p


def _sync_dir(d: Path) -> None:
    """POSIX: make the rename itself durable. Windows has no directory handles to sync."""
    if os.name == "nt":
        return
    try:
        fd = os.open(d, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def dumps_json(data, *, sort_keys: bool = False) -> str:
    """The text `write_json` writes."""
    return json.dumps(data, indent=1, ensure_ascii=False, sort_keys=sort_keys) + "\n"


def dumps_yaml(data, *, sort_keys: bool = False) -> str:
    """The text `write_yaml` writes."""
    return yaml.safe_dump(data, sort_keys=sort_keys, allow_unicode=True, default_flow_style=False)


def write_json(path, data, *, sort_keys: bool = False) -> Path:
    """Write `data` as JSON (indent 1, UTF-8, keys in order), atomically."""
    return write_atomic(path, dumps_json(data, sort_keys=sort_keys))


def write_yaml(path, data, *, sort_keys: bool = False) -> Path:
    """Write `data` as block YAML (UTF-8, keys in order), atomically."""
    return write_atomic(path, dumps_yaml(data, sort_keys=sort_keys))


def append_jsonl(path, rows) -> Path:
    """Append one JSON line per row in a single write, flushed to disk. A last line left without its newline (a crash
    mid-append) is ended first, so the new rows never join it."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(r, ensure_ascii=False) for r in rows]
    if not lines:
        return p
    with open(p, "ab+") as f:
        f.seek(0, os.SEEK_END)
        size, nl, lead = f.tell(), os.linesep, ""
        if size:
            f.seek(-min(size, 2), os.SEEK_END)
            tail = f.read()
            if tail.endswith(b"\n"):
                nl = "\r\n" if tail.endswith(b"\r\n") else "\n"
            else:
                nl = _newline(p)
                lead = nl
        f.seek(0, os.SEEK_END)
        f.write((lead + "".join(line + nl for line in lines)).encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())
    return p


# ---- fingerprints ---------------------------------------------------------------------------------------------------

def stamp(*paths) -> tuple:
    """((path, size, mtime_ns), ...) for each path, (path, None, None) for a missing one: equal stamps mean nothing
    was seen to change (a same-size edit within one mtime tick is not seen)."""
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append((str(p), st.st_size, st.st_mtime_ns))
        except OSError:
            out.append((str(p), None, None))
    return tuple(out)


def sha256_file(path) -> str:
    """The SHA-256 of the file's bytes, read in 1 MB blocks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()

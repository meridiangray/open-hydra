"""The tracked set as git rules: the `.gitignore` and `.gitattributes` that make `git ls-files` equal
`tracked.tracked()`. Both are written from the definitions in `layout.py`, which stay the only place the set is stated."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from hydra.archive import layout, writelock

LOOSE_MAX = 200                                    # loose objects before a commit packs them
ROOT_FILES = (".gitignore", ".gitattributes")      # the two files at an archive root that version control reads: not archive data
MERGE_DRIVER = f'"{Path(sys.executable).as_posix()}" -m hydra merge-file %O %A %B %P'   # git's merge driver for the files `recordmerge` has rules for: this hydra's own interpreter, so it runs wherever git is run from (the repo config is this machine's)
TIMEOUT = 300                                     # one git call; a bundle of a large archive is the slowest


def ident(name: str) -> tuple[str, str]:
    """(name, email) git records for a person or a program named `name`."""
    return name, re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-").lower() + "@archive.local"


def run(root, *args: str, input: str | None = None, author: str | None = None, committer: str = "hydra",
        check: bool = True, date: str | None = None) -> subprocess.CompletedProcess:
    """One git call in the archive `root`, text in and out (utf-8): the one place hydra and Apollo run git.
    `committer` is the program making the commit (hydra or Apollo), `author` whom it is by (default: the committer).
    Raises RuntimeError with git's own last line when `check` and it fails."""
    git = shutil.which("git")
    if not git:
        raise RuntimeError("git is not installed here")
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
    env["GIT_COMMITTER_NAME"], env["GIT_COMMITTER_EMAIL"] = ident(committer)
    env["GIT_AUTHOR_NAME"], env["GIT_AUTHOR_EMAIL"] = ident(author or committer)
    if date:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
    cmd = [git, "-C", str(root), "-c", "core.quotepath=off", "-c", "core.autocrlf=false", "-c", "commit.gpgsign=false", *args]
    p = subprocess.run(cmd, input=input, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                       timeout=TIMEOUT)
    if check and p.returncode != 0:
        said = (p.stderr or p.stdout).strip()
        raise RuntimeError(f"git {args[0]}: {said.splitlines()[-1] if said else p.returncode}")
    return p


def _glob(pattern: str) -> list[str]:
    """One `layout.SKIP_FILES` alternative (a `.bak$` or `^write.lock$` regex, dots escaped) as a gitignore glob."""
    out = []
    for alt in pattern.strip("()").split("|"):
        exact = alt.startswith("^")
        alt = alt.removeprefix("^").removesuffix("$").replace("\\.", ".")
        if "\\" in alt or any(c in alt for c in "[]()*+?{}^$"):
            raise ValueError(f"skip pattern not expressible as a gitignore glob: {alt!r}")
        out.append(alt if exact else "*" + alt)
    return out


def ignore_text() -> str:
    """The archive's `.gitignore`: nothing at the root but the tracked top entries, minus what history does not record."""
    top = [t for t in layout.TRACKED_TOP]
    lines = ["# Written by hydra from archive/layout.py: git tracks what history tracks.", "/*"]
    for t in top:
        lines.append(f"!/{t}")
    lines += [f"!/{f}" for f in ROOT_FILES]                             # the repo keeps its own rules
    for u in layout.UNTRACKED:
        lines.append("/" + u + ("*" if not u.endswith("/") else ""))   # no slash: also the swap's `.parsed.new-<pid>`
    lines += [f"/{d}" for d in layout.DERIVED_FILES]                    # rebuilt from the source file
    lines += [f"{p}/" for p in sorted(layout.SKIP_PARTS)]
    lines += _glob(layout.SKIP_FILES.pattern)
    return "\n".join(lines) + "\n"


def attributes_text() -> str:
    """The archive's `.gitattributes`: hydra hashes bytes, so git must never convert line endings (Git for Windows does);
    the Media zone goes through Git LFS; the files `recordmerge` has a rule for merge by it."""
    return ("* -text\n" + "".join(f"{p} filter=lfs diff=lfs merge=lfs -text\n" for p in layout.MEDIA_PATTERNS)
            + "".join(f"{p} merge=hydra\n" for p in layout.MERGE_PATTERNS))


def _set_driver(root) -> None:
    run(root, "config", "merge.hydra.name", "hydra's record-by-record merge")
    run(root, "config", "merge.hydra.driver", MERGE_DRIVER)


def _write_rules(root) -> bool:
    """Write the two rule files where they differ from today's; whether any changed."""
    changed = False
    for name, text in ((".gitignore", ignore_text()), (".gitattributes", attributes_text())):
        f = Path(root) / name
        if not f.is_file() or f.read_text(encoding="utf-8") != text:
            f.write_text(text, encoding="utf-8", newline="\n")
            changed = True
    return changed


def _configure(root) -> None:
    """The repository's own settings: LFS, the index for many files, no background gc, bytes as they are, the merge driver."""
    run(root, "lfs", "install", "--local", check=False)
    for key, value in (("feature.manyFiles", "true"), ("gc.auto", "0"), ("core.autocrlf", "false"), ("core.quotepath", "off")):
        run(root, "config", key, value)
    _set_driver(root)


def rules_current(root) -> bool:
    """Do the repository's rule files match today's (`refresh` has nothing to do)?"""
    return all((Path(root) / n).is_file() and (Path(root) / n).read_text(encoding="utf-8") == t
               for n, t in ((".gitignore", ignore_text()), (".gitattributes", attributes_text())))


def refresh(root) -> bool:
    """Bring an existing repository to today's rules: the rule files and settings, then the index to match them (files the
    rules now ignore leave the index, files now tracked or LFS-stored are staged again). The next `commit` records it.
    Whether anything changed."""
    root = Path(root)
    if not (root / ".git").exists():
        return False
    with writelock.hold(root, "commit"):
        changed = _write_rules(root)
        _configure(root)
        if not changed:
            return False
        ignored = [p for p in run(root, "ls-files", "-ci", "--exclude-standard", "-z").stdout.split("\0") if p]
        for i in range(0, len(ignored), 200):
            run(root, "rm", "-q", "--cached", "--ignore-unmatch", "--", *ignored[i:i + 200])
        run(root, "add", "--renormalize", ".")
        run(root, "add", "-A")
        return True


def _message(subject: str, kind: str, body: str, trailers) -> str:
    tail = "\n".join(f"{k}: {v}" for k, v in (("Kind", kind), *trailers) if v)
    return subject.strip() + "\n\n" + (body.strip() + "\n\n" if body.strip() else "") + tail + "\n"


def _pack(root) -> None:
    """Keep `.git` a handful of files: pack loose objects and refs once there are many."""
    got = run(root, "count-objects", "-v", check=False).stdout
    loose = next((int(l.split(":")[1]) for l in got.splitlines() if l.startswith("count:")), 0)
    if loose > LOOSE_MAX:
        run(root, "repack", "-d", "-q", check=False)
        run(root, "pack-refs", "--all", check=False)


def init(root, home: str = "main", author: str = "hydra", message: str = "first commit", committer: str = "hydra", *,
         kind: str = "init", body: str = "", trailers=(), prepare=None) -> str | None:
    """Make the archive at `root` a repository on branch `home`, with its ignore and attribute files, LFS and config, and the first
    commit (`Kind: init`); the sha. On an existing repository only the two rule files are refreshed: None. A caller with its own
    first commit gives `kind`, `body`, `trailers`; `prepare(root)` runs before anything is staged (it may raise to refuse)."""
    root = Path(root)
    if (root / ".git").exists():
        _write_rules(root)
        _set_driver(root)
        return None
    with writelock.hold(root, "commit"):
        _write_rules(root)
        run(root, "init", "-q", "-b", home)
        _configure(root)
        if prepare:
            prepare(root)
        run(root, "add", "-A")
        run(root, "commit", "-q", "--allow-empty", "-F", "-", input=_message(message, kind, body, trailers), author=author, committer=committer)
        return run(root, "rev-parse", "HEAD").stdout.strip()


def commit(root, subject: str, *, kind: str, author: str = "hydra", body: str = "", trailers=(), committer: str = "hydra") -> str | None:
    """Commit the tracked set when anything changed: the sha, or None (nothing changed, or no repository). `trailers` is
    [(key, value)], added after `Kind: <kind>` as git trailers."""
    root = Path(root)
    if not (root / ".git").exists():
        return None
    with writelock.hold(root, "commit"):
        run(root, "add", "-A")
        if run(root, "diff", "--cached", "--quiet", check=False).returncode == 0:
            return None
        run(root, "commit", "-q", "-F", "-", input=_message(subject, kind, body, trailers), author=author, committer=committer)
        sha = run(root, "rev-parse", "HEAD").stdout.strip()
        _pack(root)
        return sha


def sweep(root, idle: float = 60.0, author: str = "wiki", committer: str = "hydra") -> str | None:
    """An `edits` commit when tracked files changed and nothing was written for `idle` seconds."""
    raw = run(root, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames", check=False).stdout   # vcsread.dirty, which sits a layer up
    files = sorted({rec[3:] for rec in raw.split("\0") if len(rec) > 3})
    if not files:
        return None
    newest = 0.0
    for rel in files:
        p = Path(root) / rel
        try:
            newest = max(newest, (p if p.exists() else p.parent).stat().st_mtime)
        except OSError:
            continue
    if time.time() - newest < idle:
        return None
    return commit(root, "Edits", kind="edits", author=author, committer=committer)

"""history: the archive's git history, read-only.

    hydra-ctl history [<dir>] log [REF] [-n N]      the commits, newest first
    hydra-ctl history [<dir>] diff [A] [B]          what B did against A; A default B's parent, B default HEAD

The archive's history is plain git (`.git` at its root). To restore, branch, merge or share it, use git itself."""
from __future__ import annotations

import argparse
import json

from hydra.archive import resources, vcsread
from hydra.cli import style


def _ap() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="hydra-ctl history", description="The archive's git history, read-only.")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("log"); s.add_argument("ref", nargs="?", default="HEAD"); s.add_argument("-n", type=int, default=30)
    s = sub.add_parser("diff"); s.add_argument("a", nargs="?"); s.add_argument("b", nargs="?")
    return ap


_SUBS = {"log", "diff"}


def _split(argv):
    """The archive may come first: `history <dir> log`."""
    argv = list(argv or [])
    if argv and resources.names_archive(argv[0]) and argv[0] not in _SUBS:
        return argv[0], argv[1:]
    return None, argv


def _sha(root, ref: str) -> str:
    got = vcsread.log(root, ref, 1)
    if not got:
        raise SystemExit(f"hydra: no commit '{ref}'")
    return got[0]["sha"]


def main(argv: list[str] | None = None, say=print) -> int:
    where, rest = _split(argv)
    a = _ap().parse_args(rest)
    root = resources.archive(where)
    js = a.format == "json"
    out = lambda obj: say(json.dumps(obj, indent=1, ensure_ascii=False))

    if a.cmd == "log":
        rows = vcsread.log(root, a.ref, a.n)
        if js:
            return out(rows) or 0
        for r in rows:
            kind = r["trailers"].get("Kind")
            mark = style.aside(f" ({kind})") if kind else ""
            merge = style.aside(f" merge of {', '.join(p[:8] for p in r['parents'])}") if len(r["parents"]) > 1 else ""
            say(f"{style.accent(r['sha'][:12])} {r['time']} {r['author']}: {r['subject']}{mark}{merge}")
        if not rows:
            say("no commits yet")
    elif a.cmd == "diff":
        b = _sha(root, a.b or "HEAD")
        if a.a:
            base = _sha(root, a.a)
        else:
            base = (vcsread.log(root, b, 1)[0]["parents"] or [None])[0]
        d = vcsread.describe(root, base, b)
        if js:
            return out(d) or 0
        say(f"{style.accent(b[:12])} {d['time']} {d['author']}" + (f": {d['message']}" if d["message"] else ""))
        say(f"  {d['headline']}")
    return 0

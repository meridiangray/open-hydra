"""safepath.py - map an untrusted name from a URL to a file under a fixed folder, or to nothing."""
from __future__ import annotations

import urllib.parse
from pathlib import Path


def safe_join(root, untrusted: str, *, single: bool = False) -> Path | None:
    r"""`root`/`untrusted` resolved, or None when the name could leave `root`.

    Refuses `\`, drive letters (`:`), `..`, NUL, absolute names and any encoded form of those (decoded
    until stable); with `single` the name must be one filename. The result is resolved and must lie inside
    the resolved root."""
    name = str(untrusted or "")
    for _ in range(3):                                  # %252e%252e and the like
        dec = urllib.parse.unquote(name)
        if dec == name:
            break
        name = dec
    if not name or "\\" in name or ":" in name or "\0" in name or name.startswith("/"):
        return None
    parts = name.split("/")
    if any(p in ("", ".", "..") for p in parts):
        return None
    if single and len(parts) != 1:
        return None
    base = Path(root).resolve()
    try:
        f = base.joinpath(*parts).resolve()
    except (OSError, ValueError):
        return None
    return f if f != base and f.is_relative_to(base) else None

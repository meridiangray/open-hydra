"""secretfiles.py — files that look like secrets never go into a pack or a history snapshot (format-gaps G12).

One list, one check, used by `pack` and by history's `current_files`. A secret never sits in an archive, a pack,
history or an export; API keys and tokens live in the OS credential store or the environment, not in the archive.
"""
from __future__ import annotations

import fnmatch

PATTERNS = ("*.pem", "*.key", "id_rsa*", "id_ed25519*", ".env", ".env.*", "secrets.*", "*.p12", "*.pfx", "credentials.json")


def is_secret(rel: str) -> bool:
    """Does this archive-relative path name a file that looks like a secret (its file name, any case)?"""
    name = str(rel).replace("\\", "/").rsplit("/", 1)[-1].lower()
    return any(fnmatch.fnmatchcase(name, p) for p in PATTERNS)


def refuse(rels, what: str) -> None:
    """Exit with one line naming the first secret-looking file among `rels`, when there is one."""
    for rel in sorted(rels):
        if is_secret(rel):
            raise SystemExit(f"hydra: {rel} looks like a secret and cannot go into {what}; "
                             f"move it out of the archive folder (or rename it) and try again")

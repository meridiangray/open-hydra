"""holders.py: this process's holder name for the write lock and tasks (split out of tasks, which re-exports it)."""
from __future__ import annotations

import os
import random
import re

from hydra.machine import userdirs

PROCESS_ID = "".join(random.SystemRandom().choice("0123456789abcdef") for _ in range(4))   # one per process


def process_holder(client: str | None = None) -> str:
    """This process's holder name: `$HYDRA_HOLDER`, else `<client>·<4 hex>` (an MCP client's name from its
    initialize message, lowercased, spaces as `-`), else `cli·<4 hex>`. Never the person's user name."""
    env = os.environ.get("HYDRA_HOLDER", "").strip()
    if env:
        return env
    if not client:
        return _cli_holder()
    name = re.sub(r"\s+", "-", str(client or "").strip().lower()) or "cli"
    return f"{name}·{PROCESS_ID}"


def _cli_holder() -> str:
    """The command line's holder: one per machine user, kept in the config folder (`holder`), made on first use."""
    p = userdirs.config_dir() / "holder"
    try:
        name = p.read_text(encoding="utf-8").strip()
        if re.fullmatch(r"cli·[0-9a-f]{4}", name):
            return name
    except OSError:
        pass
    name = f"cli·{PROCESS_ID}"
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(name, encoding="utf-8")
    except OSError:
        pass
    return name

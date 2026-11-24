"""userdirs.py — where this machine keeps a person's own Hydra files: themes, archetypes, icons.

    config_dir()   `$HYDRA_CONFIG_DIR`, else `%APPDATA%\\Hydra` on Windows, `$XDG_CONFIG_HOME/Hydra`
                   (else ~/.config/Hydra) elsewhere: the folder desktop.json already lives in

Nothing here is written by a build. A person drops files in; the wiki and the desktop read them.
"""
from __future__ import annotations

import os
from pathlib import Path


def config_dir() -> Path:
    if os.environ.get("HYDRA_CONFIG_DIR"):
        return Path(os.environ["HYDRA_CONFIG_DIR"])
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "Hydra"

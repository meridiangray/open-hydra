"""A small built archive for the checks tests: `make(tmp_path, records)` writes the records as one collection and
builds the universe; `tree(root)` lists every file under it with its size and mtime, to prove a tool wrote nothing."""
import json
import os
import time
from pathlib import Path

from hydra.cli import init as hinit
from hydra.universe import build


def P(i, schema, notes=None, meta=None, **props):
    rec = {"id": i, "schema": schema, "properties": {k: v if isinstance(v, list) else [v] for k, v in props.items()}}
    if notes:
        rec["properties"]["notes"] = [notes]
    if meta:
        rec["_meta"] = meta
    return rec


def make(tmp_path, records, name="chk", built=True) -> Path:
    root = hinit.create(Path(tmp_path) / name, name=name, prefix=name, universe=True)
    (root / "collections" / f"{name}.json").write_text(json.dumps(records), encoding="utf-8")
    if built:
        build.build(root)
    return root


def tree(root) -> dict:
    return {os.path.join(d, f): (os.stat(os.path.join(d, f)).st_size, os.stat(os.path.join(d, f)).st_mtime_ns)
            for d, _, fs in os.walk(root) for f in fs}


def make_stale(root) -> None:
    """Touch a rule file the pages are built from, so the pages are older than their inputs."""
    f = Path(root) / ".hydra" / "rules" / "scope.yaml"
    st = f.stat()
    os.utime(f, ns=(st.st_atime_ns, time.time_ns() + 20_000_000_000))

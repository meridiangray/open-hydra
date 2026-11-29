"""The wiki draws the same page twice: the same code and data give the same order whatever PYTHONHASHSEED is (a set's
iteration follows it). /collections and /labelling/types.json are rendered in two subprocesses with different seeds."""
import json
import os
import subprocess
import sys
from pathlib import Path

from tests.test_wiki import dynasty  # noqa: F401

HELPER = Path(__file__).with_name("_determ_render.py")


def _render(root, seed: int) -> dict:
    env = {**os.environ, "PYTHONHASHSEED": str(seed), "PYTHONPATH": os.pathsep.join(sys.path)}
    got = subprocess.run([sys.executable, str(HELPER), str(root)], env=env, capture_output=True, text=True, timeout=300)
    assert got.returncode == 0, got.stderr[-2000:]
    return json.loads(got.stdout.strip().splitlines()[-1])


def test_collections_and_types_json_do_not_follow_the_hash_seed(tmp_path):
    root = dynasty(tmp_path)
    a, b = _render(root, 1), _render(root, 2)
    assert a["collections"] and a["types"]
    assert a["collections"] == b["collections"]
    assert a["types"] == b["types"]

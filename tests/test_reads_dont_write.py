"""A read writes nothing in `.hydra/cache/` and needs none there (stability audit F8). The yaml cache is saved at exit
by the process that kept something new in it; only a writer (a build, inside the write lock) may do that. The MCP call
log is the one write a read makes."""
import os
import subprocess
import sys

from _paths import SRC as SRC_DIR  # noqa: E402
from hydra.archive import layout, yamlcache  # noqa: E402
from hydra.build import run as build  # noqa: E402
from test_build import NOW, _archive  # noqa: E402

CACHE = layout.INTERNAL + "/cache"
MCP_SRC = SRC_DIR.parents[1] / "hydra-mcp" / "src"

_MCP_READ = '''import sys
sys.path[:0] = [sys.argv[2], sys.argv[3]]
from pathlib import Path
from hydra_mcp import agent
agent.find_entities(Path(sys.argv[1]), "a")
'''


def _snapshot(root):
    return {p.relative_to(root).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes())
            for p in (root / CACHE).rglob("*") if p.is_file()} if (root / CACHE).is_dir() else None


def _run(args, tmp_path):
    env = dict(os.environ, PYTHONPATH=str(SRC_DIR), HYDRA_CONFIG_DIR=str(tmp_path / "cfg"))
    return subprocess.run([sys.executable, *args], capture_output=True, text=True, env=env, cwd=str(tmp_path))


def _reads(root, tmp_path):
    script = tmp_path / "mcp_read.py"
    script.write_text(_MCP_READ, encoding="utf-8")
    runs = [_run(["-m", "hydra", "details", str(root)], tmp_path),
            _run(["-m", "hydra", "check", str(root)], tmp_path)]
    if MCP_SRC.is_dir():
        runs.append(_run([str(script), str(root), str(SRC_DIR), str(MCP_SRC)], tmp_path))
    return runs


def _built(tmp_path):
    root = _archive(tmp_path / "a")
    build.build_archive(root, now=NOW)
    return root


def test_reads_leave_no_cache_behind_when_there_was_none(tmp_path):
    root = _built(tmp_path)
    import shutil
    shutil.rmtree(root / CACHE, ignore_errors=True)
    for r in _reads(root, tmp_path):
        assert "Traceback" not in r.stderr, r.stderr[-800:]
    assert not (root / CACHE).exists()


def test_reads_leave_a_present_cache_untouched(tmp_path):
    root = _built(tmp_path)
    (root / CACHE).mkdir(parents=True, exist_ok=True)
    f = root / CACHE / "yaml.json"
    if not f.exists():
        f.write_text('{"format":3,"files":{},"derived":{}}', encoding="utf-8")   # a cache that knows nothing: a read would fill it
    before = _snapshot(root)
    for r in _reads(root, tmp_path):
        assert "Traceback" not in r.stderr, r.stderr[-800:]
    assert _snapshot(root) == before


def test_a_write_still_saves_the_cache(tmp_path):
    root = _archive(tmp_path / "w")
    r = _run(["-m", "hydra", "build", str(root)], tmp_path)
    assert (root / CACHE / "yaml.json").is_file(), r.stderr[-800:]


def test_only_a_process_in_the_write_lock_marks_its_cache_for_saving(tmp_path):
    from hydra.archive import writelock
    root = _built(tmp_path)
    yamlcache.forget(root)
    yamlcache.remember(root, "x", 1)
    assert yamlcache._store(root)["writer"] is False
    yamlcache.forget(root)
    with writelock.hold(root):
        yamlcache.remember(root, "x", 1)
    assert yamlcache._store(root)["writer"] is True

"""The suite's identity policy.

Most tests here exercise the name-merge engine: exact names merged, scope
deciding for people, generic records specializing, guards against forks. An
archive opts into that engine with `same_name: merge` (hydra.yaml or a type's
param file); the default is `review`, where only proof merges on its own. So
the suite runs with `merge` as the default (set once, before any fixture
builds an archive), and the tests of the default itself are marked `proof`.

Every test process also gets its own empty machine folders (config, geo register): a test must never read or
write the person's real `%APPDATA%/Hydra` or register store (one did, 2026-11-18, and left empty layers that
blanked the Atlas). A test that needs its own sets the variables itself with monkeypatch."""
import atexit
import os
import shutil
import tempfile

import pytest

from hydra.identity import classify

os.environ.setdefault("HYDRA_NO_WARM", "1")      # the live wiki's warm-up requests stay out of tests (test_warm_up turns it on)


def pytest_configure(config):
    config.addinivalue_line("markers", "proof: runs with hydra's default same_name: review")
    config.addinivalue_line("markers", "slow: a heavy test (8 s or more); skip in targeted runs with -m 'not slow'")
    machine = tempfile.mkdtemp(prefix="hydra-test-machine-")
    atexit.register(shutil.rmtree, machine, True)     # each process (the xdist workers too) removes its own at exit
    for var, sub in (("HYDRA_CONFIG_DIR", "config"), ("HYDRA_REGISTER_DIR", "register")):
        os.environ[var] = os.path.join(machine, sub)
    classify.DEFAULT_SAME_NAME = "merge"


@pytest.fixture(autouse=True)
def _same_name_policy(request, monkeypatch):
    if request.node.get_closest_marker("proof") is not None:
        monkeypatch.setattr(classify, "DEFAULT_SAME_NAME", "review")


# The heaviest tests (8-30 s each: full CLI round trips, universe rebuilds). Targeted runs skip
# them with `-m "not slow"`; the full suite at the end of a wave runs everything.
SLOW_FILES = {"test_cli.py"}
SLOW_TESTS = {
    "test_redirect_and_orphan", "test_published_h_survives_a_new_anchor_and_an_upstream_pin",
    "test_pack_carries_both_layers_and_hydra_reads_it", "test_cli_universe_and_wiki", "test_merge_reject_split_and_flags",
    "test_builds_are_identical_across_hash_seeds", "test_builds_are_identical_when_records_are_shuffled",
    "test_the_parse_cache_skips_unchanged_yaml_and_sees_an_edit", "test_the_timeline_draws_inferred_holds_and_unknown",
    "test_an_answer_is_built_as_inferred_and_never_as_endDate", "test_building_a_wiki_never_shows_half_cleared_badge_rules",
    "test_move_round_trip_loses_nothing", "test_every_authored_document_satisfies_its_schema",
}


def pytest_collection_modifyitems(config, items):
    """Mark the heavy tests `slow`. (The desktop tests, kept on one xdist worker here, moved to hydra-desktop.)"""
    for item in items:
        if item.path.name in SLOW_FILES or item.originalname in SLOW_TESTS:
            item.add_marker(pytest.mark.slow)


_TEMPLATES: dict = {}


def built_copy(key, make, dest):
    """An archive built once per test process by `make(root)` (which returns the root it built), copied to `dest` for
    each test that asks: tests write into their copy, the template stays clean. Copy time is milliseconds; a build is
    seconds."""
    from pathlib import Path
    if key not in _TEMPLATES:
        holder = tempfile.mkdtemp(prefix="hydra-tpl-")
        atexit.register(shutil.rmtree, holder, True)
        _TEMPLATES[key] = Path(make(Path(holder) / Path(dest).name))
    shutil.copytree(_TEMPLATES[key], dest)
    return Path(dest)


@pytest.fixture
def built(tmp_path):
    """`built(key, make, name)`: a fresh copy of the archive `make` builds, at `tmp_path / name`."""
    return lambda key, make, name="arch": built_copy(key, make, tmp_path / name)


class _Demos(type(__import__("pathlib").Path())):
    """`archive-demos/` copied lazily: an archive is copied the first time a test reaches it (`demos / "mapsaud"`,
    `demos.iterdir()`), so a worker copies only the demos its tests use (they are 20+ MB each)."""
    _src = None

    def _ensure(self, name):
        import shutil
        from pathlib import Path
        dst, src = Path(self) / name, self._src / name
        if src.is_dir() and not dst.exists():
            for attempt in range(3):              # a read off the Windows drive under WSL can fail briefly under load
                try:
                    shutil.copytree(src, dst)
                    break
                except (shutil.Error, OSError):
                    shutil.rmtree(dst, ignore_errors=True)
                    if attempt == 2:
                        raise
            _current(dst)

    def __truediv__(self, name):
        from pathlib import Path
        self._ensure(Path(str(name)).parts[0])
        return Path(self) / name

    def iterdir(self):
        from pathlib import Path
        for p in self._src.iterdir():
            self._ensure(p.name)
        return Path(self).iterdir()


def _current(root):
    """A demo copy written by an older hydra, moved to this format (`hydra-ctl upgrade --confirm`, in the copy only):
    the owner's demos stay as they are until the owner upgrades them."""
    from hydra.archive import layout, resources, upgrade
    from hydra.archive.history import store as history
    got = resources.archive_format(root) if resources.is_archive(root) else None
    if got is None or got >= layout.FORMAT_VERSION:
        return
    if upgrade.refusal(root) == upgrade.UNSAVED:           # the demo's own unsaved edits: saved in the copy first
        history.snapshot(root, "unsaved edits, before the upgrade")
    said = []
    if upgrade.run(root, confirm=True, say=said.append) != 0:
        raise RuntimeError(f"upgrading the demo copy {root} failed: " + " / ".join(said))


def demo_id(demo: str, old: str) -> str:
    """A demo record's id: `old` (its bespoke id) mapped through `archive-demos/<demo>/.hydra/reminted.json` once the
    demo has been through "Re-mint bespoke ids"; `old` itself when the demo is not re-minted or the id is not in the map."""
    import json
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / "archive-demos" / demo / ".hydra" / "reminted.json"
    try:
        ids = json.loads(f.read_text(encoding="utf-8")).get("ids") or {}
    except (OSError, ValueError):
        ids = {}
    return ids.get(old, old)


@pytest.fixture(scope="session")
def demos(tmp_path_factory):
    """A copy of `archive-demos/`, made once per session and per archive on first use: tests read and build in the
    copy, never in the owner's demos."""
    from pathlib import Path
    root = tmp_path_factory.mktemp("demos") / "archive-demos"
    root.mkdir()
    d = _Demos(root)
    d._src = Path(__file__).resolve().parent.parent / "archive-demos"
    return d

"""The code stamp an archive's build is checked against names only the code a build runs: an edit to the wiki's
scripts, styles or Python does not make every archive ask to be rebuilt. (The desktop window is its own project,
hydra-desktop, outside the hydra package.)"""
from pathlib import Path

import hydra
from hydra.build import freshness


def test_code_stamp_leaves_out_the_wiki(monkeypatch):
    monkeypatch.setattr(freshness, "_CODE", [])
    version, stamps = freshness._code_stamp()
    pkg = Path(hydra.__file__).resolve().parent
    files = [p for d, _dirs, names in __import__("os").walk(pkg) if "__pycache__" not in d for p in (Path(d) / n for n in names)]
    wiki = [p for p in files if (pkg / "wiki") in p.parents]
    assert wiki and (pkg / "build" / "run.py").is_file()
    assert len(stamps) < len(files) - len(wiki) + 1                 # the wiki's files are not stamped
    monkeypatch.setattr(freshness, "_CODE", [])
    assert freshness._code_stamp() == [version, stamps]             # the same files every time


def test_a_build_never_imports_the_wiki():
    """What the stamp leaves out must stay out of the build: no module a build runs imports it at load."""
    import subprocess
    import sys
    code = ("import sys; from hydra.build import run as build; from hydra.universe import build as ub; "
            "print(sorted(m for m in sys.modules if m.startswith(('hydra.wiki', 'hydra_desktop'))))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "[]"

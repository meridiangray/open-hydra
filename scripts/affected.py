"""affected.py [--since FILE_OR_MINUTES] [--run] [--stamp]

Lists the test files that import or name the src/ and asset files changed since a stamp (default: the mtime
of `.hydra-dev-stamp` in the repo root, else the last hour; a number is minutes ago). `--run` runs them with
`pytest -q -n auto --dist loadgroup`; `--stamp` writes a fresh stamp (do it when your tests are green, so the
next list holds only new edits).

A module matches the tests that import it by its dotted name (`hydra.wiki.views.methods`, `from hydra.archive.history
import store`) and `test_<module>.py`; in a subject's package (`hydra/<subject>/<package>/<module>.py`) also
`test_<package>.py`. A change in one of `Wiki`'s mixins (the bases of `class Wiki` in wiki/site.py) or in wiki/server/
also selects the tests that import `site`; a change in a `.d/` part (`wiki.css.d/20-page.css`) also selects the tests
that name its bundle (`wiki.css`).
"""
import argparse
import ast
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAMP = ROOT / ".hydra-dev-stamp"
SITE = ROOT / "src" / "hydra" / "wiki" / "site.py"
SERVER = ROOT / "src" / "hydra" / "wiki" / "server"
KINDS = (".py", ".js", ".css", ".html", ".yaml", ".md", ".json")


def since_time(arg):
    if arg is None:
        return STAMP.stat().st_mtime if STAMP.exists() else time.time() - 3600
    if re.fullmatch(r"\d+(\.\d+)?", arg):
        return time.time() - float(arg) * 60
    return Path(arg).stat().st_mtime


def _module_file(dotted):
    p = ROOT / "src" / Path(*dotted.split("."))
    return next((f for f in (p.with_suffix(".py"), p / "__init__.py") if f.is_file()), None)


def site_parts():
    """The files of `Wiki`'s bases, as wiki/site.py imports them (`from hydra.wiki.model import WikiModel`)."""
    tree = ast.parse(SITE.read_text(encoding="utf-8")) if SITE.is_file() else ast.Module(body=[])
    names = {a.asname or a.name: (n.module, a.name) for n in tree.body
             if isinstance(n, ast.ImportFrom) and n.module and not n.level for a in n.names}
    out = set()
    for cls in (n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Wiki"):
        for head in cls.bases:
            while isinstance(head, ast.Attribute):
                head = head.value
            if isinstance(head, ast.Name) and head.id in names:
                mod, name = names[head.id]
                out.add(_module_file(f"{mod}.{name}") or _module_file(mod))
    return out - {None}


def test_names(f):
    rel = f.relative_to(ROOT / "src").parts
    return {f"test_{f.stem}"} | ({f"test_{rel[-2]}"} if len(rel) >= 4 and f.suffix == ".py" else set())


def patterns(f):
    rel = f.relative_to(ROOT / "src").with_suffix("")
    name, pkg = rel.parts[-1], ".".join(rel.parts[:-1])
    if f.parent.name.endswith(".d"):                         # a part of a bundle: wiki.css.d/20-page.css -> wiki.css
        return [re.escape(f.name), re.escape(f.parent.name[:-2])]
    if f.suffix != ".py":
        return [re.escape(f.name)]
    if name in ("__init__", "__main__"):
        return [rf"\b{re.escape(pkg)}\b"] if pkg else []
    return [rf"\b{re.escape(pkg)}\.{re.escape(name)}\b",
            rf"\bfrom {re.escape(pkg)} import[^\n]*\b{re.escape(name)}\b",
            rf"\bfrom {re.escape(pkg)} import\s*\([^)]*\b{re.escape(name)}\b"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--stamp", action="store_true")
    a = ap.parse_args()
    if a.stamp:
        STAMP.write_text(time.strftime("%Y-%m-%d %H:%M:%S\n"))
        print(f"stamped {STAMP.name}")
        return 0
    t = since_time(a.since)
    changed = [f for f in (ROOT / "src").rglob("*") if f.is_file() and "__pycache__" not in f.parts
               and f.suffix in KINDS and f.stat().st_mtime > t]
    tests = {f: f.read_text(encoding="utf-8", errors="replace") for f in sorted((ROOT / "tests").glob("test_*.py"))}
    hit, site_like = {}, site_parts()
    for f in changed:
        pats, own = patterns(f), test_names(f)
        if f in site_like or SERVER in f.parents:
            pats += patterns(SITE)
        for tf, body in tests.items():
            if tf.stem in own or any(re.search(p, body) for p in pats):
                hit.setdefault(tf, set()).add(f.name)
    print(f"{len(changed)} changed file(s) since {time.strftime('%H:%M:%S', time.localtime(t))}; {len(hit)} test file(s)")
    for tf, why in hit.items():
        names = sorted(why)
        print(f"  tests/{tf.name}  <- {', '.join(names[:4])}{' ...' if len(names) > 4 else ''}")
    if a.run and hit:
        cmd = [sys.executable, "-m", "pytest", "-q", "-n", "auto", "--dist", "loadgroup", *[str(f) for f in hit]]
        return subprocess.run(cmd, cwd=ROOT).returncode
    return 0


sys.exit(main())

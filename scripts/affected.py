"""affected.py [--since FILE_OR_MINUTES] [--run] [--stamp]

Lists the test files that import or name the src/ and asset files changed since a stamp (default: the mtime
of `.hydra-dev-stamp` in the repo root, else the last hour; a number is minutes ago). `--run` runs them with
`pytest -q -n auto --dist loadgroup`; `--stamp` writes a fresh stamp (do it when your tests are green, so the
next list holds only new edits).
"""
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STAMP = ROOT / ".hydra-dev-stamp"
KINDS = (".py", ".js", ".css", ".html", ".yaml", ".md", ".json")


def since_time(arg):
    if arg is None:
        return STAMP.stat().st_mtime if STAMP.exists() else time.time() - 3600
    if re.fullmatch(r"\d+(\.\d+)?", arg):
        return time.time() - float(arg) * 60
    return Path(arg).stat().st_mtime


def patterns(f):
    rel = f.relative_to(ROOT / "src").with_suffix("")
    name, pkg = rel.parts[-1], ".".join(rel.parts[:-1])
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
    hit = {}
    for f in changed:
        pats, stem = patterns(f), f.stem
        for tf, body in tests.items():
            if tf.stem == f"test_{stem}" or any(re.search(p, body) for p in pats):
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

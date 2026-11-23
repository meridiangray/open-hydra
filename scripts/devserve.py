"""devserve.py ARCHIVE --port N [--theme T]: the live wiki with HYDRA_DEV=1, restarted when any src/**/*.py changes.

CSS and JS edits need no restart (HYDRA_DEV=1 reads assets per request); this restarts for Python edits.
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"


def stamp():
    out = {}
    for f in SRC.rglob("*.py"):
        try:
            out[f] = f.stat().st_mtime_ns
        except OSError:
            pass
    return out


def start(a):
    env = dict(os.environ, HYDRA_DEV="1", PYTHONPATH=str(SRC) + os.pathsep + os.environ.get("PYTHONPATH", ""),
               PYTHONUNBUFFERED="1")
    cmd = [sys.executable, "-m", "hydra", "wiki", a.archive, "serve", "--port", str(a.port)]
    if a.theme:
        cmd += ["--theme", a.theme]
    return subprocess.Popen(cmd, env=env)


def kill(p):
    if p.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
    else:
        p.terminate()
    try:
        p.wait(5)
    except subprocess.TimeoutExpired:
        p.kill()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("archive")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--theme")
    a = ap.parse_args()
    seen, p = stamp(), start(a)
    print(f"devserve: started on :{a.port} (HYDRA_DEV=1)", flush=True)
    try:
        while True:
            time.sleep(0.5)
            now = stamp()
            changed = sorted(f for f in now if seen.get(f) != now[f]) + sorted(f for f in seen if f not in now)
            if changed:
                seen = now
                time.sleep(0.3)                      # let a multi-file save settle
                kill(p)
                p = start(a)
                print(f"devserve: restarted ({changed[0].relative_to(SRC)}"
                      f"{f' +{len(changed) - 1}' if len(changed) > 1 else ''})", flush=True)
            elif p.poll() is not None:
                print(f"devserve: server exited ({p.returncode}); waiting for a change", flush=True)
                while stamp() == seen:
                    time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        kill(p)


main()

"""rebuilder.py — an archive rebuilt behind the reader (P5, P6 in hydra-docs plans/responsiveness.md).

The desktop opens a stale archive's last build at once and rebuilds it here; and after a write of the app that does
not rebuild (a dismissal, an archetype answer, a symbology change, a logo), the archive is rebuilt here, quietly, once
the writes stop. The build runs in a child process at below-normal priority (`python -m hydra.rebuilder ROOT`), so the
page server keeps its interpreter; it is the same build (`build.build_archive`, then `universe.build.build`) a
foreground rebuild runs, under the archive's write lock, so a write cannot land halfway through it. Its progress comes
back as JSON lines; when it ends, `done(result)` is called ("built", "fresh": nothing to do, or "failed") (the desktop then reads the new generation: `httpd.reload`).

    r = Rebuilder(root, report=meter_or_None, done=swap)
    r.request(delay=0)        # now (on open), or after `delay` seconds without another request (after writes)
    r.running, r.stage, r.fraction
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from hydra import layout


def stale(root) -> tuple[bool, bool]:
    """(the archive build is stale, the pages build is stale): what a rebuild would do."""
    from hydra import freshness
    from hydra.universe import build as ubuild
    root = Path(root)
    archive = not (root / layout.BUILD_YAML).is_file() or not freshness.up_to_date(root)
    return archive, archive or not ubuild.pages_current(root)


def built_by_this_code(root) -> bool:
    """The last build (archive and pages) was made by this hydra's build code: safe to read while a rebuild runs."""
    from hydra import freshness
    root = Path(root)
    if (root / layout.BUILD_YAML).is_file() and not freshness.built_by_this_code(root):
        return False
    try:
        rep = json.loads((root / layout.UNIVERSE_PARSED / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return rep.get("code_stamp") == freshness.code_id() and (root / layout.UNIVERSE_PARSED / "pages.jsonl").is_file()


class Rebuilder:
    def __init__(self, root, report=None, done=None):
        self.root = Path(root)
        self.report = report                    # report(stage, fraction) while it runs (the open's progress bar), or None: quiet
        self.done = done
        self.running = False
        self.stage, self.fraction = "", 0.0
        self.runs = 0
        self._lock = threading.Lock()
        self._due: float | None = None
        self._again = False
        self._proc: subprocess.Popen | None = None
        self._closed = False

    def request(self, delay: float = 0.0) -> None:
        """Rebuild `delay` seconds after the last request (a burst of writes makes one rebuild); one runs at a time, and
        a request while one runs makes one more after it."""
        with self._lock:
            if self._closed:
                return
            self._due = time.monotonic() + delay
            if self.running:
                self._again = True
                return
            self.running = True
        threading.Thread(target=self._loop, name="hydra-rebuild", daemon=True).start()

    def _loop(self) -> None:
        result = "fresh"
        try:
            while True:
                with self._lock:
                    wait = (self._due or 0) - time.monotonic()
                    self._again = False
                if wait > 0:
                    time.sleep(min(wait, 0.5))
                    continue
                if self._closed:
                    return
                try:
                    got = self._run()
                except Exception:                       # the archive went away, a child could not start: the last build stays
                    got = "failed"
                result = "built" if "built" in (got, result) and got != "failed" else got
                with self._lock:
                    if not self._again or self._closed:
                        self.running = False
                        break
            if result != "fresh":
                try:                                     # the reader's Done or Failed (wiki/notifications.py)
                    from hydra.wiki import notifications
                    notifications.rebuilt(self.root, result)
                except Exception:
                    pass
            if self.done:
                self.done(result)
        finally:
            self.running = False

    def _run(self) -> str:
        a, p = stale(self.root)
        if not (a or p):
            return "fresh"
        import hydra
        env = dict(os.environ)
        env["PYTHONPATH"] = os.pathsep.join(dict.fromkeys(
            [str(Path(hydra.__file__).resolve().parents[1])] + [x for x in env.get("PYTHONPATH", "").split(os.pathsep) if x]))
        flags = 0x08000000 | 0x00004000 if os.name == "nt" else 0          # CREATE_NO_WINDOW | BELOW_NORMAL_PRIORITY_CLASS
        self.runs += 1
        self._proc = proc = subprocess.Popen([sys.executable, "-m", "hydra.rebuilder", str(self.root)], stdout=subprocess.PIPE,
                                             stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, env=env, creationflags=flags)
        ok = False
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if "stage" in msg:
                self.stage, self.fraction = msg["stage"], msg.get("fraction")
                if self.report:
                    self.report(self.stage, self.fraction)
            if "ok" in msg:
                ok = bool(msg["ok"])
        proc.wait()
        self._proc = None
        from hydra import yamlcache
        yamlcache.forget(self.root)             # the child wrote the fingerprint: read it from disk, never save over it
        return "built" if ok and proc.returncode == 0 else "failed"

    def close(self) -> None:
        with self._lock:
            self._closed = True
            proc = self._proc
        if proc and proc.poll() is None:
            proc.kill()


# ---- the child ------------------------------------------------------------------------------------------------------

def main(argv=None) -> int:
    from hydra import build, writelock
    from hydra.universe import build as ubuild
    root = Path((argv or sys.argv[1:])[0])
    out = sys.stdout
    sys.stdout = sys.stderr

    def say(**msg):
        out.write(json.dumps(msg) + "\n")
        out.flush()
    if os.name != "nt":
        try:
            os.nice(5)
        except OSError:
            pass
    try:
        with writelock.hold(root, "rebuild", wait=120):
            a, p = stale(root)
            if a:
                say(stage="Building archive data", fraction=0.0)
                build.build_archive(root, progress=lambda d, t: say(stage="Building archive data", fraction=round(0.3 * d / max(t, 1), 3)))
            if a or p:
                say(stage="Building pages", fraction=0.3)
                ubuild.build(root, progress=lambda d, t: say(stage="Building pages", fraction=round(0.3 + 0.7 * d / max(t, 1), 3)))
        say(stage="Ready", fraction=1.0, ok=True)
        return 0
    except BaseException as exc:                 # the reader keeps the last build; the next open tries again
        say(ok=False, error=f"{type(exc).__name__}: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

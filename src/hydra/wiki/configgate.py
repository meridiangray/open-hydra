"""configgate.py — the gate between requests reading the module-level wiki config and a Wiki re-applying it
(`CONFIG_GATE`)."""
from __future__ import annotations

import threading


class _ConfigGate:
    """Readers (a request rendering) and one writer (a Wiki re-applying the module-level badge, role, flag, icon, section
    and lead config): the writer waits for the readers in flight and holds new ones off, so a GET never sees the
    registries half cleared. A thread already reading does not wait for itself."""
    def __init__(self):
        self._c, self._readers, self._writing, self._local = threading.Condition(), 0, False, threading.local()

    def read(self):
        gate = self

        class _R:
            def __enter__(s):
                if getattr(gate._local, "depth", 0):
                    gate._local.depth += 1
                    return
                with gate._c:
                    while gate._writing:
                        gate._c.wait()
                    gate._readers += 1
                gate._local.depth = 1

            def __exit__(s, *exc):
                gate._local.depth -= 1
                if not gate._local.depth:
                    with gate._c:
                        gate._readers -= 1
                        gate._c.notify_all()
        return _R()

    def write(self):
        gate = self

        class _W:
            def __enter__(s):
                with gate._c:
                    while gate._writing:
                        gate._c.wait()
                    gate._writing = True
                    if not getattr(gate._local, "depth", 0):
                        while gate._readers:
                            gate._c.wait()

            def __exit__(s, *exc):
                with gate._c:
                    gate._writing = False
                    gate._c.notify_all()
        return _W()


CONFIG_GATE = _ConfigGate()

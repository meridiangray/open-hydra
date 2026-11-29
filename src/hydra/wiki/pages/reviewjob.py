"""reviewjob.py — the Review page's answers, taken at once; the rebuild they need runs behind the reader.

    jobs = Jobs(root, after=reload)       # `after()`: the wiki reads the new build (called once per rebuild)
    jobs.answer(key, choice)              -> {"said", "building"}   writes the decision and returns; ValueError/SystemExit if refused
    jobs.state()                          -> {"building", "errors"}

An answer is written under the archive's write lock (a verdict file, a moment's work); the build it makes necessary
(archive, pages, the one history step) is `decide.rebuild`, which takes seconds. The page answers when the write is done and
shows the question as decided; a thread rebuilds, and the page asks `state()` until it is done. Answers that arrive while a
rebuild runs wait in line and are written together before the next one, so a run of answers makes two rebuilds, not one each.
A refused answer from the line, or a rebuild that fails, is kept in `errors` (read once) for the page to show.
"""
from __future__ import annotations

import threading
from pathlib import Path

from hydra.archive import writelock
from hydra.review import decide, questions as Q
from hydra.wiki.pages import reviewqueue


class Jobs:
    def __init__(self, root, after=None):
        self.root = Path(root)
        self.after = after
        self._mu = threading.Lock()
        self._line: list[tuple[str, str]] = []
        self._errors: list[str] = []
        self._building = False

    def answer(self, key, choice) -> dict:
        """Record one answer. Where it needs a rebuild, the rebuild starts (or, when one runs, this answer waits for it)."""
        if isinstance(key, str) and key.startswith(Q.PREFIX):           # a question an agent asked: no record changes
            return {"said": reviewqueue.answer(self.root, key, choice), "building": self.building()}
        with self._mu:
            if self._building:
                self._line.append((key, choice))
                return {"said": None, "building": True}
        with writelock.hold(self.root, "wiki-review"):
            said, builds = decide.record(self.root, key, choice)
        if not builds:
            return {"said": said, "building": self.building(), "reload": True}
        with self._mu:
            self._building = True
        threading.Thread(target=self._run, args=(f"wiki review: answer {key} {choice}",), name="hydra-review-build", daemon=True).start()
        return {"said": said, "building": True}

    def building(self) -> bool:
        with self._mu:
            return self._building

    def state(self) -> dict:
        with self._mu:
            errors, self._errors = self._errors, []
            return {"building": self._building, "errors": errors}

    def _run(self, message: str) -> None:
        while True:
            try:
                with writelock.hold(self.root, "wiki-review"):
                    with self._mu:
                        line, self._line = self._line, []
                    for key, choice in line:
                        try:
                            decide.record(self.root, key, choice)
                        except (ValueError, SystemExit) as e:
                            self._fail(str(e).removeprefix("hydra: "))
                    decide.rebuild(self.root, message if not line else f"wiki review: {len(line) + 1} answers")
                if self.after:
                    self.after()
            except writelock.Busy as e:
                self._fail(f"Busy: {e.payload.get('why', 'another writer is saving')}. {e.payload.get('do', 'Try again.')}")
            except (Exception, SystemExit) as e:                        # the decision stays written; the next build takes it
                self._fail(f"The rebuild failed: {str(e).removeprefix('hydra: ')}")
            with self._mu:
                if not self._line:
                    self._building = False
                    return
            message = "wiki review: answers"

    def _fail(self, why: str) -> None:
        with self._mu:
            self._errors.append(why)

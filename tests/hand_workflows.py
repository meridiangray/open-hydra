"""The seven hand-driven workflows as they were before the page-flow engine took the work over (tests/fixtures/workflows):
a rich checklist with subjects, verifiers and locks, for the tests of the task machinery. The built-in versions are cut to
the steps the engine ticks."""
import shutil
from pathlib import Path

from hydra.archive import layout

FIXTURES = Path(__file__).parent / "fixtures" / "workflows"


def install(root) -> None:
    """Put the full workflows in the archive's own workflow folder, where they override the built-in ones."""
    dest = Path(root) / layout.WORKFLOWS_DIR
    dest.mkdir(parents=True, exist_ok=True)
    for f in FIXTURES.glob("*.yaml"):
        shutil.copy(f, dest / f.name)

"""The docs manager's section splitter: rewriting one section changes nothing else."""
import sys
from pathlib import Path

import pytest

GUIDE = Path(__file__).resolve().parents[1] / "guide"
sys.path.insert(0, str(GUIDE / "docsmgr"))
import segments  # noqa: E402

PAGES = sorted((GUIDE / "docs").rglob("*.md"))


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.relative_to(GUIDE / "docs").as_posix())
def test_unchanged_text_round_trips_byte_for_byte(page, tmp_path):
    rel = page.relative_to(GUIDE / "docs").as_posix()
    copy = tmp_path / page.name
    copy.write_bytes(page.read_bytes())
    for seg in segments.split(rel, segments.read_lines(copy)):
        segments.replace(copy, rel, seg.id, seg.hash, seg.text)
    assert copy.read_bytes() == page.read_bytes()


def test_edit_touches_only_its_section_and_keeps_crlf(tmp_path):
    f = tmp_path / "p.md"
    f.write_bytes(b"# T\r\n\r\nintro\r\n\r\n## A\r\n\r\n```\r\n# not a heading\r\n```\r\n\r\n## A\r\n\r\nsecond\r\n")
    segs = segments.split("p.md", segments.read_lines(f))
    assert [s.id for s in segs] == ["p.md#t", "p.md#a", "p.md#a-2"]
    new = segments.replace(f, "p.md", "p.md#a", segs[1].hash, "## A\n\nchanged\n")
    assert new[0].hash == segs[0].hash and new[2].hash == segs[2].hash
    assert b"\n" not in f.read_bytes().replace(b"\r\n", b"")
    with pytest.raises(ValueError):
        segments.replace(f, "p.md", "p.md#a-2", "stale-hash", "x")

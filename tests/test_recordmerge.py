"""recordmerge: one archive file merged three ways by its own rules, and git using them (`hydra-ctl merge-file` as the merge driver)."""
import json
import shutil
import sys

import pytest
import yaml

from hydra.archive import layout, recordmerge, vcs, vcsread
from hydra.cli import init as hinit, mergefile
from hydra.review import questions
from hydra.sources import citations

COL = f"{layout.COLLECTIONS_DIR}/people.json"
VERDICTS = f"{layout.REVIEW_DIR}/verdicts.yaml"


def rec(i, name):
    return {"id": i, "schema": "Person", "properties": {"name": [name]}}


def col(*recs):
    return (json.dumps(list(recs), indent=1) + "\n").encode()


def qfile(*qs):
    from hydra.archive import io
    return (questions.HEADER + io.dumps_yaml({"questions": list(qs)})).encode()


def names(data):
    return {k: v["properties"]["name"][0] for k, v in vcsread.records(data).items()}


def test_patterns_agree_with_the_files_that_own_the_paths():
    assert recordmerge.PATTERNS[questions.FILE] == "questions" and recordmerge.PATTERNS[citations.PATH] == "citations"
    assert recordmerge.kind(COL) == "collection" and recordmerge.kind(f"{layout.SOURCE_ENTRIES}/a.json") == "collection"
    assert recordmerge.kind("universe/review/verdicts.yaml") == recordmerge.kind(VERDICTS) == "decisions"
    assert recordmerge.kind(layout.CANON) == "canon" and recordmerge.kind(layout.CHANGES) == "changes"
    assert recordmerge.kind(layout.MANIFEST) == "manifest"
    assert recordmerge.kind("collections/sub/a.json") == recordmerge.kind("notes.txt") == "file"


def test_record_added_on_one_side_and_corrected_on_the_other():
    base = col(rec("a", "Ann"))
    out, clash = recordmerge.merge_bytes(COL, base, col(rec("a", "Ann"), rec("b", "Bob")), col(rec("a", "Anne")))
    assert not clash and names(out) == {"a": "Anne", "b": "Bob"}


def test_same_record_both_ways_clashes_and_keeps_ours():
    out, clash = recordmerge.merge_bytes(COL, col(rec("a", "Ann")), col(rec("a", "Ann O")), col(rec("a", "Ann T")))
    assert clash == ["a"] and names(out) == {"a": "Ann O"}


def test_questions_on_both_sides():
    q = lambda i, **k: {"id": i, "text": f"q{i}", **k}
    out, clash = recordmerge.merge_bytes(questions.FILE, qfile(q("1")), qfile(q("1"), q("2")), qfile(q("1", answer="yes"), q("3")))
    got = vcsread.question_rows(out)
    assert not clash and sorted(got) == ["1", "2", "3"] and got["1"]["answer"] == "yes"


def test_changes_log_only_grows():
    row = lambda h, at: json.dumps({"h": h, "at": at}).encode()
    base = row("H-p-1", "2026-01-01") + b"\n"
    out, clash = recordmerge.merge_bytes(layout.CHANGES, base, base + row("H-p-2", "2026-01-03") + b"\n",
                                         base + row("H-p-3", "2026-01-02") + b"\n")
    assert not clash and [json.loads(l)["h"] for l in out.decode().splitlines()] == ["H-p-1", "H-p-3", "H-p-2"]


def test_decisions_settle_by_the_safe_answer():
    y = lambda d: yaml.safe_dump(d).encode()
    out, clash = recordmerge.merge_bytes(VERDICTS, y({"m:a|b": "proposed"}), y({"m:a|b": "accepted"}), y({"m:a|b": "dismissed"}))
    assert clash == ["m:a|b"] and vcsread.decisions(out)["m:a|b"] == "rejected"


def test_a_path_with_no_rule_clashes_when_both_sides_differ():
    assert recordmerge.merge_bytes("x.txt", b"1", b"2", b"3") == (b"2", ["changed on both sides"])


# ---------------------------------------------------------------- merge-file and git

def test_merge_file_command(tmp_path):
    base, ours, theirs = (tmp_path / n for n in ("base", "ours", "theirs"))
    base.write_bytes(col(rec("a", "Ann"), rec("b", "Bob")))
    ours.write_bytes(col(rec("a", "Ann O"), rec("b", "Bob")))
    theirs.write_bytes(col(rec("a", "Ann"), rec("b", "Bobby")))
    assert mergefile.main([str(base), str(ours), str(theirs), COL]) == 0
    assert names(ours.read_bytes()) == {"a": "Ann O", "b": "Bobby"}
    theirs.write_bytes(col(rec("a", "Ann T"), rec("b", "Bob")))
    base.write_bytes(col(rec("a", "Ann"), rec("b", "Bob")))
    assert mergefile.main([str(base), str(ours), str(theirs), COL]) == 1
    assert names(ours.read_bytes())["a"] == "Ann O"
    assert mergefile.main([str(base), str(ours), str(theirs)]) == 2


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
class TestGitMerge:
    def repo(self, tmp_path, files):
        root = hinit.create(tmp_path / "a", name="a", prefix="a")
        vcs.run(root, "config", "merge.hydra.driver", f'"{sys.executable.replace(chr(92), "/")}" -m hydra merge-file %O %A %B %P')
        for rel, data in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(data)
        vcs.commit(root, "base", kind="edits")
        return root

    def branch(self, root, name, files):
        vcs.run(root, "switch", "-q", "-c", name, "main")
        for rel, data in files.items():
            (root / rel).write_bytes(data)
        vcs.commit(root, name, kind="edits")

    def test_different_records_merge_clean(self, tmp_path):
        root = self.repo(tmp_path, {COL: col(rec("a", "Ann"), rec("b", "Bob"))})
        self.branch(root, "one", {COL: col(rec("a", "Anne"), rec("b", "Bob"))})
        self.branch(root, "two", {COL: col(rec("a", "Ann"), rec("b", "Bobby"))})
        vcs.run(root, "switch", "-q", "one")
        vcs.run(root, "merge", "--no-edit", "two")
        assert names((root / COL).read_bytes()) == {"a": "Anne", "b": "Bobby"}

    def test_same_record_both_ways_stops(self, tmp_path):
        root = self.repo(tmp_path, {COL: col(rec("a", "Ann"))})
        self.branch(root, "one", {COL: col(rec("a", "Ann One"))})
        self.branch(root, "two", {COL: col(rec("a", "Ann Two"))})
        vcs.run(root, "switch", "-q", "one")
        got = vcs.run(root, "merge", "--no-edit", "two", check=False)
        assert got.returncode != 0 and "CONFLICT" in got.stdout
        assert vcs.run(root, "ls-files", "-u").stdout.strip()

    def test_decision_file_merges_by_its_rule(self, tmp_path):
        y = lambda d: yaml.safe_dump(d).encode()
        root = self.repo(tmp_path, {VERDICTS: y({"k1": "a", "k2": "a"})})
        self.branch(root, "one", {VERDICTS: y({"k1": "b", "k2": "a"})})
        self.branch(root, "two", {VERDICTS: y({"k1": "a", "k2": "c"})})
        vcs.run(root, "switch", "-q", "one")
        vcs.run(root, "merge", "--no-edit", "two")
        assert yaml.safe_load((root / VERDICTS).read_text(encoding="utf-8")) == {"k1": "b", "k2": "c"}

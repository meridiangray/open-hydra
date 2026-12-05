"""vcs: the `.gitignore` and `.gitattributes` make `git ls-files` equal the history's tracked set."""
import shutil
import subprocess

import pytest

from hydra.archive import layout, vcs
from hydra.cli import init as hinit

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=True, timeout=60).stdout


def put(root, rel, text="x\r\ny\r\n"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode())


def test_git_tracks_what_history_tracks(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    for rel in ("wiki.yaml", "collections/case.json", ".hydra/rules/hints.yaml", ".hydra/sources/citations.jsonl",
                ".hydra/sources/files/c/a.pdf", ".hydra/tasks/t.yaml", ".hydra/articles/h.md", "universe/canon.jsonl",
                "universe/review/verdicts.yaml", ".hydra/schema/ftm/Person.yaml",
                # not tracked
                "notes.txt", "scratch/a.txt", ".hydra/parsed/claims.jsonl", ".hydra/cache/records.jsonl",
                ".hydra/history/x.json", ".hydra/ui/favorites.json",
                "universe/.parsed/geo/a.json", "universe/.parsed.new-12/a.json", "universe/.parsed.old-9/a.json",
                "collections/case.json.bak", "collections/a.part", ".hydra/rules/write.lock", ".hydra-activate",
                ".DS_Store", "collections/.DS_Store", ".hydra/tasks/t.calls.jsonl", ".hydra/rules/__pycache__/a.pyc",
                "collections/__pycache__/b.json"):
        put(root, rel)
    (root / ".gitignore").write_text(vcs.ignore_text(), encoding="utf-8")
    (root / ".gitattributes").write_text(vcs.attributes_text(), encoding="utf-8")
    git(root, "init", "-q")
    git(root, "add", "-A")
    listed = set(git(root, "ls-files", "-z").split("\0")) - {""}
    tracked = {"wiki.yaml", "collections/case.json", ".hydra/rules/hints.yaml", ".hydra/sources/citations.jsonl", ".hydra/sources/files/c/a.pdf",
               ".hydra/tasks/t.yaml", ".hydra/articles/h.md", "universe/canon.jsonl", "universe/review/verdicts.yaml", ".hydra/schema/ftm/Person.yaml"}
    assert tracked <= listed and not {"notes.txt", "scratch/a.txt", ".hydra/parsed/claims.jsonl", ".hydra/history/x.json", ".hydra/ui/favorites.json"} & listed
    assert {rel.split("/")[0] for rel in listed} <= set(layout.TRACKED_TOP) | set(vcs.ROOT_FILES)
    assert {"hydra.yaml", "wiki.yaml", "collections/case.json", ".hydra/sources/files/c/a.pdf"} <= listed


def test_texts_come_from_layout():
    ignore = vcs.ignore_text().splitlines()
    for u in layout.UNTRACKED:
        assert "/" + u.rstrip("/") in "".join(ignore) or "/" + u in ignore
    attrs = vcs.attributes_text().splitlines()
    assert attrs[0] == "* -text"
    assert attrs[1:] == [f"{p} filter=lfs diff=lfs merge=lfs -text" for p in layout.MEDIA_PATTERNS] + [f"{p} merge=hydra" for p in layout.MERGE_PATTERNS]
    assert ".hydra/resources/**" in layout.MEDIA_PATTERNS and ".hydra/sources/files/**/*.pdf" in layout.MEDIA_PATTERNS
    assert "/.hydra/sources/files/**/*.text.txt" in vcs.ignore_text().splitlines()


def test_init_makes_the_repository_and_media_go_through_lfs(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")         # create calls vcs.init
    assert git(root, "symbolic-ref", "--short", "HEAD").strip() == "main"
    assert git(root, "config", "gc.auto").strip() == "0" and git(root, "config", "feature.manyFiles").strip() == "true"
    assert "Kind: init" in git(root, "log", "-1", "--format=%B")
    assert vcs.init(root) is None                                       # an existing repository: files refreshed only
    assert len(git(root, "rev-list", "--all").split()) == 1
    put(root, ".hydra/sources/files/c/a.pdf", "%PDF bytes")
    put(root, ".hydra/sources/files/c/a.pdf.text.txt", "derived")
    put(root, ".hydra/sources/files/c/a.pdf.index.json", "{}")
    put(root, ".hydra/resources/icon.svg", "<svg/>")
    sha = vcs.commit(root, "Add media", kind="command", author="hydra-ctl", body="two files", trailers=[("Run", "r1")])
    assert sha == git(root, "rev-parse", "HEAD").strip()
    files = set(git(root, "ls-files").split())
    assert ".hydra/sources/files/c/a.pdf" in files and ".hydra/resources/icon.svg" in files
    assert not [f for f in files if f.endswith((".text.txt", ".index.json"))]
    assert git(root, "show", "HEAD:.hydra/sources/files/c/a.pdf").startswith("version https://git-lfs")
    msg = git(root, "log", "-1", "--format=%B")
    assert msg.splitlines()[0] == "Add media" and "two files" in msg
    assert "Kind: command" in msg and "Run: r1" in msg
    assert git(root, "log", "-1", "--format=%an|%cn").strip() == "hydra-ctl|hydra"


def test_commit_is_none_when_nothing_changed_or_no_repository(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    assert vcs.commit(root, "Nothing", kind="edits") is None
    plain = tmp_path / "plain"
    plain.mkdir()
    assert vcs.commit(plain, "x", kind="edits") is None


def test_sweep_waits_for_idle_then_commits_edits(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    assert vcs.sweep(root, idle=0) is None
    put(root, "collections/c.json", "[]")
    assert vcs.sweep(root, idle=3600) is None                           # written just now
    sha = vcs.sweep(root, idle=0, author="wiki")
    assert sha and "Kind: edits" in git(root, "log", "-1", "--format=%B")
    assert git(root, "log", "-1", "--format=%an").strip() == "wiki"


def test_lint_does_not_flag_the_root_files(tmp_path):
    from hydra.checks import lint
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    (root / ".gitignore").write_text(vcs.ignore_text(), encoding="utf-8")
    (root / ".gitattributes").write_text(vcs.attributes_text(), encoding="utf-8")
    assert not [i for i in lint.check(root) if i["code"] == "archive.unknown-file"]


def test_init_registers_the_merge_driver_and_attributes_it_to_the_ruled_paths(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    assert git(root, "config", "merge.hydra.driver").strip() == vcs.MERGE_DRIVER
    assert git(root, "config", "merge.hydra.name").strip()
    git(root, "config", "--unset", "merge.hydra.driver")
    assert vcs.init(root) is None                                       # an existing repository: the config comes back too
    assert git(root, "config", "merge.hydra.driver").strip() == vcs.MERGE_DRIVER
    ruled = {l.split()[0] for l in vcs.attributes_text().splitlines() if l.endswith("merge=hydra")}
    assert ruled == set(layout.MERGE_PATTERNS)
    assert git(root, "check-attr", "merge", "collections/a.json").strip().endswith("hydra")
    assert git(root, "check-attr", "merge", "universe/review/verdicts.yaml").strip().endswith("hydra")
    assert git(root, "check-attr", "merge", "collections/a.txt").strip().endswith("unspecified")


def test_refresh_brings_an_older_repository_to_todays_rules(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    (root / ".gitattributes").write_text("* -text\n", encoding="utf-8")       # a repository from before LFS and the derived rule
    (root / ".gitignore").write_text("/.hydra/parsed/\n", encoding="utf-8")
    put(root, ".hydra/sources/files/s/doc.pdf", "%PDF-1.4 bytes")
    put(root, ".hydra/sources/files/s/doc.pdf.text.txt", "the text")
    git(root, "add", "-A")
    vcs.run(root, "commit", "-q", "-m", "old rules")
    assert not vcs.rules_current(root)
    assert vcs.refresh(root) is True
    assert vcs.rules_current(root)
    sha = vcs.commit(root, "Git rules brought up to date", kind="upgrade")
    assert sha
    tracked = git(root, "ls-files").split()
    assert ".hydra/sources/files/s/doc.pdf.text.txt" not in tracked              # derived: left the index, still on disk
    assert (root / ".hydra/sources/files/s/doc.pdf.text.txt").is_file()
    assert ".hydra/sources/files/s/doc.pdf" in git(root, "lfs", "ls-files", "-n")  # media: now an LFS pointer
    assert not git(root, "status", "--porcelain").strip()
    assert vcs.refresh(root) is False                                           # nothing left to do

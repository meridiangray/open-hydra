"""history: snapshots, branches, restore, merge and compare of the authored files."""
import json
import zipfile

import pytest
import yaml

from hydra.archive.history import store as H, read, branches, saves, savedialog, merge
from hydra.archive import layout
from hydra.cli import init as hinit
from hydra.cli import main as cli
from hydra.cli import pack as hpack

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


def write(root, name, recs):
    (root / "collections" / f"{name}.json").write_text(json.dumps(recs, indent=1), encoding="utf-8")


@pytest.fixture
def arch(tmp_path):
    root = hinit.create(tmp_path / "a", name="a", prefix="a")
    write(root, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    return root


def test_snapshot_tracks_authored_files_only(arch):
    sid = H.snapshot(arch, "first")
    files = H.snap(arch, sid)["files"]
    assert "collections/case.json" in files and "hydra.yaml" in files
    (arch / layout.PARSED_DIR).mkdir(parents=True, exist_ok=True)
    (arch / layout.PARSED_DIR / "x.json").write_text("{}", encoding="utf-8")
    assert not any(f.startswith((layout.PARSED_DIR, layout.HISTORY_DIR)) for f in files)
    assert H.snapshot(arch, "again") is None                      # nothing authored changed
    assert not H.dirty(arch)


def test_diff_reads_records_and_decisions(arch):
    H.snapshot(arch, "first")
    write(arch, "case", [P("p1", "Person", name="Ann Lee", birthDate="1970"), P("p3", "Person", name="Cy Vale")])
    (arch / layout.VERDICTS).write_text("merge-abc: rejected\n", encoding="utf-8")
    rows = {r["path"]: r for r in read.diff(arch, "HEAD")}
    assert rows["collections/case.json"]["records"] == {"added": ["p3"], "removed": ["p2"], "changed": ["p1"]}
    assert rows[layout.VERDICTS]["decisions"]["added"] == ["merge-abc"]


def test_branch_switch_restore(arch):
    first = H.snapshot(arch, "first")
    branches.switch(arch, "agent", create=True)
    write(arch, "more", [P("x1", "Person", name="Di Moss")])
    H.snapshot(arch, "agent adds more")
    assert (arch / "collections/more.json").is_file()
    branches.switch(arch, "main")
    assert not (arch / "collections/more.json").exists()          # main never had it
    write(arch, "case", [])
    with pytest.raises(SystemExit):
        branches.switch(arch, "agent")                                     # refuses unsnapshotted changes
    changed, sid = branches.restore(arch, "HEAD", ["collections/case.json"])
    assert changed == ["collections/case.json"] and sid is None and not H.dirty(arch)   # dropped, nothing to record
    write(arch, "case", [P("p9", "Person", name="Gil Hart")])
    H.snapshot(arch, "a mistake")
    changed, sid = branches.restore(arch, first)
    assert changed == ["collections/case.json"] and sid and not H.dirty(arch)
    assert [r["message"] for r in H.log(arch)][1:] == ["a mistake", "first"]   # restore adds, rewrites nothing
    assert H.resolve(arch, "HEAD~2") == first


def test_merge_record_by_record_and_conflicts(arch):
    H.snapshot(arch, "base")
    branches.switch(arch, "agent", create=True)
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant", birthDate="1960"),
                         P("p4", "Person", name="Ed Rowe")])
    H.snapshot(arch, "agent")
    branches.switch(arch, "main")
    write(arch, "case", [P("p1", "Person", name="Ann Lee", nationality="gb"), P("p2", "Person", name="Bo Grant")])
    H.snapshot(arch, "person")
    res = merge.merge(arch, "agent")
    assert res["merged"], res
    recs = {r["id"]: r for r in json.loads((arch / "collections/case.json").read_text(encoding="utf-8"))}
    assert set(recs) == {"p1", "p2", "p4"}
    assert recs["p1"]["properties"].get("nationality") == ["gb"] and recs["p2"]["properties"]["birthDate"] == ["1960"]
    assert len(H.snap(arch, res["snapshot"])["parents"]) == 2
    # the same record changed differently on both sides: a conflict, nothing written
    branches.switch(arch, "agent")
    write(arch, "case", [P("p1", "Person", name="Ann Lee", birthDate="1971")])
    H.snapshot(arch, "agent 2")
    branches.switch(arch, "main")
    write(arch, "case", [P("p1", "Person", name="Ann Lee", birthDate="1972")])
    H.snapshot(arch, "person 2")
    before = (arch / "collections/case.json").read_bytes()
    res = merge.merge(arch, "agent")
    assert not res["merged"] and res["conflicts"]["collections/case.json"] == ["p1"]
    assert (arch / "collections/case.json").read_bytes() == before
    res = merge.merge(arch, "agent", prefer="theirs")
    p1 = next(r for r in json.loads((arch / "collections/case.json").read_text(encoding="utf-8")) if r["id"] == "p1")
    assert res["merged"] and p1["properties"]["birthDate"] == ["1971"]


def test_merge_decisions_takes_the_safe_answer(arch):
    v = arch / layout.VERDICTS
    v.write_text("merge-aaa: confirmed\n", encoding="utf-8")
    H.snapshot(arch, "base")
    branches.switch(arch, "b", create=True)
    v.write_text("merge-aaa: proposed\nmerge-bbb: confirmed\n", encoding="utf-8")
    H.snapshot(arch, "b")
    branches.switch(arch, "main")
    v.write_text("merge-aaa: rejected\ncap-x: Pinned\n", encoding="utf-8")
    H.snapshot(arch, "main")
    res = merge.merge(arch, "b")
    assert res["merged"] and res["settled"][layout.VERDICTS] == ["merge-aaa"]
    assert yaml.safe_load(v.read_text(encoding="utf-8")) == {"merge-aaa": "rejected", "merge-bbb": "confirmed",
                                                               "cap-x": "Pinned"}


def test_compare_builds_both_sides(arch):
    H.snapshot(arch, "base")
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant"),
                         P("p5", "Person", name="Fay Nolan")])
    res = read.compare(arch, "HEAD")
    assert res["entities"]["added"] == ["Fay Nolan"] and res["entities"]["after"] == res["entities"]["before"] + 1


def test_cli_snapshots_after_writing_commands(arch):
    assert cli(["build", str(arch)]) == 0
    rows = H.log(arch)
    assert len(rows) == 1 and rows[0]["auto"] and rows[0]["message"].startswith("hydra-ctl build")
    assert cli(["build", str(arch)]) == 0
    assert len(H.log(arch)) == 1                                    # nothing authored changed


def test_pack_carries_history_unless_asked(arch, tmp_path):
    H.snapshot(arch, "first")
    out, _, _ = hpack.pack(arch, tmp_path / "with.hydra")
    idx = json.loads(zipfile.ZipFile(out).read(hpack.PACK_INDEX))
    assert idx["history"] and any(f.startswith(layout.HISTORY_DIR) for f in idx["files"])
    out, _, _ = hpack.pack(arch, tmp_path / "without.hydra", with_history=False)
    idx = json.loads(zipfile.ZipFile(out).read(hpack.PACK_INDEX))
    assert "history" not in idx and not any(f.startswith(layout.HISTORY_DIR) for f in idx["files"])
    dest, _ = hpack.unpack(tmp_path / "with.hydra", tmp_path / "opened")
    assert H.log(dest)[0]["message"] == "first"


def test_history_off(arch):
    (arch / "hydra.yaml").write_text((arch / "hydra.yaml").read_text(encoding="utf-8") + "history: off\n",
                                     encoding="utf-8")
    assert H.auto(arch, "x") is None and not (arch / layout.HISTORY_DIR).exists()


# ---------------------------------------------------------------- saves

def _steps(arch):
    H.auto(arch, "step one")
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant"), P("p3", "Person", name="Cy Vale")])
    H.auto(arch, "step two")


def test_pending_and_save_fold_the_steps(arch):
    _steps(arch)
    pend = saves.since_last_save(arch)
    assert pend["dirty"] and len(pend["steps"]) == 2
    assert [(e["id"], e["change"], e["name"]) for e in pend["entities"]] == \
        [("p1", "added", "Ann Lee"), ("p2", "added", "Bo Grant"), ("p3", "added", "Cy Vale")]
    sid = saves.save(arch, "Three people", "from the case file")
    s = H.snap(arch, sid)
    assert s["kind"] == "save" and not s["auto"] and s["fields"]["description"] == "from the case file"
    assert [e["id"] for e in s["fields"]["entities"]] == ["p1", "p2", "p3"] and s["fields"]["packages"] == []
    assert saves.last_save(arch) == sid
    assert not saves.since_last_save(arch)["dirty"] and saves.since_last_save(arch)["steps"] == []
    again = saves.save(arch, "Same files, said again")                 # a save may equal the previous snapshot
    assert again != sid and H.snap(arch, again)["files"] == s["files"]
    assert len(H.log(arch)) == 4 and H.log(arch)[0]["id"] == again  # nothing squashed


def test_saves_fold_steps_and_list_unsaved_first(arch):
    _steps(arch)
    first = saves.save(arch, "First")
    write(arch, "case", [P("p1", "Person", name="Ann Lee")])
    H.auto(arch, "step three")
    rows = saves.saves(arch)
    assert rows[0]["unsaved"] and [s["message"] for s in rows[0]["steps"]] == ["step three"]
    assert rows[1]["id"] == first and [s["message"] for s in rows[1]["steps"]] == ["step two", "step one"]
    pend = saves.since_last_save(arch)
    assert [(e["id"], e["change"]) for e in pend["entities"]] == [("p2", "removed"), ("p3", "removed")]
    assert read.describe(arch, first)["kind"] == "save" and read.describe(arch, first)["message"] == "First"


def test_save_needs_a_message(arch):
    with pytest.raises(SystemExit):
        saves.save(arch, "  ")


def test_signing_with_mocked_tools(arch, monkeypatch, tmp_path):
    import subprocess
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw.get("input")))
        out = b"-----SIGNATURE-----\n" if "--detach-sign" in cmd else b""
        return subprocess.CompletedProcess(cmd, 0, out, b"")
    monkeypatch.setattr(saves.subprocess, "run", run)
    monkeypatch.setattr(saves.shutil, "which", lambda n: "/bin/" + n)
    cfg = tmp_path / "desktop.json"
    cfg.write_text(json.dumps({"signing": {"method": "gpg", "key": "ABC123"}}), encoding="utf-8")
    assert saves.signing_config(cfg) == {"method": "gpg", "key": "ABC123"}
    _steps(arch)
    sid = saves.save(arch, "Signed", sign=saves.signing_config(cfg))
    s = H.snap(arch, sid)
    assert s["signature"]["sig"].startswith("-----SIGNATURE") and calls[0][0][:2] == ["gpg", "--batch"]
    assert "--local-user" in calls[0][0] and calls[0][1] == saves.canonical(s)    # signed over the body without `signature`
    assert b'"signature"' not in saves.canonical(s) and b'": ' not in saves.canonical(s)
    assert saves.verify(s) == "verified" and saves.saves(arch)[0]["verified"] == "verified"
    monkeypatch.setattr(saves.subprocess, "run", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, b"", b"bad"))
    assert saves.verify(s) == "bad"
    monkeypatch.setattr(saves.shutil, "which", lambda n: None)
    assert saves.verify(s) == "no verifier" and saves.signing_config(cfg) is None
    assert saves.verify({"signature": None}) == "unsigned"
    with pytest.raises(SystemExit):
        saves.save(arch, "No tool", sign=True)


def test_ssh_signing_command(arch, monkeypatch):
    import subprocess
    seen = []
    monkeypatch.setattr(saves.subprocess, "run", lambda cmd, **kw: seen.append(cmd) or subprocess.CompletedProcess(cmd, 0, b"SSHSIG", b""))
    saves.sign_bytes(b"x", {"method": "ssh", "key": "/k/id"})
    assert seen[0] == ["ssh-keygen", "-Y", "sign", "-n", "hydra", "-f", "/k/id"]


def test_cli_save_pending_log(arch, capsys):
    _steps(arch)
    assert cli(["history", str(arch), "pending"]) == 0
    assert "2 steps since the last save" in capsys.readouterr().out
    assert cli(["history", str(arch), "save", "-m", "Named"]) == 0
    assert cli(["history", str(arch), "log"]) == 0
    assert "(save, unsigned)" in capsys.readouterr().out


def test_export_git(arch, tmp_path):
    import shutil
    import subprocess
    if not shutil.which("git"):
        pytest.skip("git is not installed")
    _steps(arch)
    saves.save(arch, "One", "desc")
    write(arch, "case", [P("p1", "Person", name="Ann Lee")])
    H.auto(arch, "x")
    saves.save(arch, "Two")
    dest = tmp_path / "g"
    assert saves.export_git(arch, dest) == 2
    log = subprocess.run(["git", "-C", str(dest), "log", "--format=%s", "hydra"], capture_output=True, text=True).stdout.split()
    assert log == ["Two", "One"]
    shown = subprocess.run(["git", "-C", str(dest), "show", "hydra:collections/case.json"], capture_output=True, text=True).stdout
    assert "Cy Vale" not in shown and "Ann Lee" in shown


def test_recent_changes_lists_saves_with_steps_folded(arch):
    from hydra.wiki import site
    from hydra.wiki.links import Links
    from test_wiki import dynasty
    root = dynasty(arch.parent / "dyn")
    from hydra.archive.history import store as history, saves
    history.auto(root, "first step")
    col = root / "collections" / "dyn.json"
    recs = json.loads(col.read_text(encoding="utf-8"))
    recs[0]["properties"]["name"] = ["Renamed King"]
    col.write_text(json.dumps(recs), encoding="utf-8")
    history.auto(root, "second step")
    saves.save(root, "Rename the king", "after the new reading")
    recs[0]["properties"]["name"] = ["Renamed Again"]
    col.write_text(json.dumps(recs), encoding="utf-8")
    history.auto(root, "third step")
    from hydra.universe import build as ubuild
    ubuild.build(root)
    html = site.Wiki(root).render_changes(Links(static=False))
    assert html.index("Not saved") < html.index("Rename the king") and "after the new reading" in html
    assert "<details" in html


def test_configured_author_is_never_the_system_user(arch, monkeypatch):
    monkeypatch.delenv("HYDRA_AUTHOR", raising=False)
    assert H.configured_author(arch) == ""
    (arch / "hydra.yaml").write_text("author: The editors\n", encoding="utf-8")
    assert H.configured_author(arch) == H.author(arch) == "The editors"


# ------------------------------------------------------- the Save dialog (plan, hold, discard, amend, restore)

def _two_collections(arch):
    write(arch, "case", [P("p1", "Person", name="Ann Lee"), P("p2", "Person", name="Bo Grant")])
    H.auto(arch, "case")
    first = saves.save(arch, "First")
    write(arch, "case", [P("p1", "Person", name="Ann Lee", notes="seen"), P("p3", "Person", name="Cy Vale", sources="doc-1")])
    write(arch, "deals", [P("c1", "Company", name="Acme"),
                          P("o1", "Ownership", owner="p3", asset="c1", sources="doc-1")])
    H.auto(arch, "edits")
    return first


def test_plan_groups_collections_with_counts(arch):
    _two_collections(arch)
    plan = savedialog.plan(arch)
    assert plan["dirty"] and plan["last"]["message"] == "First" and plan["steps"] == 1
    cols = {c["name"]: c for c in plan["collections"]}
    assert [c["name"] for c in plan["collections"]] == ["deals", "case"]          # new collections first
    d = cols["deals"]
    assert d["new"] and (d["entities"], d["relations"], d["sources"], d["counted"], d["sourced"]) == (1, 1, 1, 2, 1)
    rel = next(i for i in d["items"] if i.get("edge"))
    assert rel["name"] == "Cy Vale → Acme" and rel["ends"] == ["p3", "c1"]
    c = cols["case"]
    assert not c["new"] and (c["added"], c["changed"], c["removed"]) == (1, 1, 1)
    assert {i["id"]: i["change"] for i in c["items"]} == {"p3": "added", "p1": "changed", "p2": "removed"}


def test_save_can_leave_records_and_files_out(arch):
    first = _two_collections(arch)
    hold = {"records": [["collections/case.json", "p3"], ["collections/case.json", "p2"]], "files": ["collections/deals.json"]}
    sid = saves.save(arch, "Only Ann", hold=hold)
    saved = read.records_at(arch, sid, "collections/case.json")
    assert saved["p1"]["properties"]["notes"] == ["seen"] and "p2" in saved and "p3" not in saved
    assert "collections/deals.json" not in H.snap(arch, sid)["files"]
    assert H.snap(arch, sid)["fields"]["held"]["files"] == ["collections/deals.json"]
    assert savedialog.held_open(arch) and saves.since_last_save(arch)["dirty"]                  # still to save
    left = {(e["path"], e["id"]) for e in saves.since_last_save(arch)["entities"]}
    assert ("collections/case.json", "p3") in left and ("collections/deals.json", "c1") in left
    assert json.loads((arch / "collections" / "case.json").read_text(encoding="utf-8"))[1]["id"] == "p3"   # working file untouched
    assert saves.last_save(arch) == sid and H.snap(arch, sid)["parents"][0] != first


def test_record_diff_and_discard(arch):
    _two_collections(arch)
    d = savedialog.record_diff(arch, "collections/case.json", "p1")
    assert d["change"] == "changed" and [(f["field"], f["before"], f["after"]) for f in d["fields"]] == [("notes", [], ["seen"])]
    assert savedialog.record_diff(arch, "collections/deals.json", "o1")["names"] == {"p3": "Cy Vale", "c1": "Acme"}
    out = savedialog.discard(arch, "collections/case.json", "p1")
    assert out["step"] and H.snap(arch, out["step"])["auto"]
    recs = {r["id"]: r for r in json.loads((arch / "collections" / "case.json").read_text(encoding="utf-8"))}
    assert "notes" not in recs["p1"]["properties"]
    savedialog.discard(arch, "collections/case.json", "p2")                                  # a removal undone: back in the file
    assert "p2" in {r["id"] for r in json.loads((arch / "collections" / "case.json").read_text(encoding="utf-8"))}
    with pytest.raises(SystemExit):
        savedialog.discard(arch, "collections/case.json", "p1")                              # nothing left to discard
    savedialog.discard(arch, files=["collections/deals.json"])                               # a new file: gone
    assert not (arch / "collections" / "deals.json").exists()
    assert {i["id"] for c in savedialog.plan(arch)["collections"] for i in c["items"]} == {"p3"}


def test_amend_rewrites_the_newest_save_only(arch):
    _two_collections(arch)
    sid = saves.save(arch, "Typo hre", "why")
    write(arch, "case", [P("p9", "Person", name="Dee")])
    H.auto(arch, "after")
    out = savedialog.amend(arch, "Typo here", None)
    assert out["old"] == sid and saves.last_save(arch) == out["id"]
    s = H.snap(arch, out["id"])
    assert s["message"] == s["fields"]["message"] == "Typo here" and s["fields"]["description"] == "why"
    assert saves.steps_since(arch, None)[0]["message"] == "after"                     # the step after it, written again on top
    assert not H._snap_path(arch, sid).exists()
    branches.tag(arch, "v1", out["id"])
    with pytest.raises(SystemExit):
        savedialog.amend(arch, "Again", None)                                                 # a version holds it


def test_restore_preview_and_restore_to_a_save(arch):
    first = _two_collections(arch)
    pv = savedialog.restore_preview(arch, first)
    assert {c["name"]: (c["added"], c["changed"], c["removed"]) for c in pv["collections"]} == \
        {"case": (1, 1, 1), "deals": (0, 0, 2)}
    out = savedialog.restore_to(arch, first)
    assert out["snapshot"] and H.snap(arch, out["snapshot"])["message"] == "Restored to “First”"
    assert not (arch / "collections" / "deals.json").exists()
    rows = savedialog.recent(arch)
    assert rows[0]["id"] == first and rows[0]["newest"] and rows[0]["tags"] == []

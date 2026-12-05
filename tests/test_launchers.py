"""CK1 phase 1: the Tasks launcher: recipes (launchers.py) merged from three files and validated, the command a recipe
would run (nothing is run), and the Tasks page with and without tasks, Release unchanged."""
import json
import re
import shlex
from pathlib import Path
import threading
import urllib.error
import urllib.request
from datetime import datetime

import pytest
import yaml

from hydra.agents import launchers, tasks
from hydra.wiki import site
from hydra.wiki.links import Links
from hydra.wiki.pages import tasksview
from tests.test_wiki import dynasty


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    return tmp_path / "cfg"


@pytest.fixture
def arch(tmp_path, cfg):
    return dynasty(tmp_path)                       # a built archive, copied: the page needs a build


def _write(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({"launchers": rows}), encoding="utf-8")


def _ids(root):
    return [r["id"] for r in launchers.load(root)["recipes"]]


def test_shipped_defaults_are_four_valid_recipes(arch):
    got = launchers.load(arch)
    assert got["problems"] == []
    assert [r["id"] for r in got["recipes"]] == ["pageflow", "pageflow-smoke", "agentic", "supervisor"]
    pf = got["recipes"][0]
    assert pf["runner"] == "pageflow" and pf["workflow"] == "pageflow" and pf["model"] == "claude-haiku-5-5"
    assert pf["escalate"] == "claude-sonnet-5-5" and pf["budgets"]["calls"] == 900 and pf["parallel"] == 4
    assert pf["collections"]["actors"] == ["graph", "timeline", "links"] and "save" in pf["authorized"]
    assert pf["ask"] == ["source", "pages", "archive", "model", "budget", "agents"]
    assert got["recipes"][3]["readonly"] is True and got["recipes"][2]["runner"] == "claude-p"


def test_nearest_file_wins_per_id_and_adds(arch, cfg):
    _write(cfg / "launchers.yaml", [{"id": "agentic", "label": "Mine", "runner": "claude-p", "workflow": "enrich",
                                     "context": "general", "model": "claude-opus-5-5"},
                                    {"id": "machine-only", "runner": "claude-p", "model": "local"}])
    _write(arch / ".hydra" / "rules" / "launchers.yaml", [{"id": "agentic", "label": "Archive's", "runner": "claude-p",
                                                           "workflow": "review", "model": "claude-haiku-5-5"},
                                                          {"id": "pageflow", "label": "Page flow here", "runner": "pageflow",
                                                           "workflow": "pageflow", "context": "incident", "model": "local"}])
    got = {r["id"]: r for r in launchers.load(arch)["recipes"]}
    assert got["agentic"]["label"] == "Archive's" and got["agentic"]["workflow"] == "review"      # archive beats machine beats shipped
    assert got["pageflow"]["label"] == "Page flow here" and got["pageflow"]["model"] == "local"
    assert "machine-only" in got and got["pageflow-smoke"]["label"] == "Smoke"                      # the rest still stand
    assert _ids(arch)[:4] == ["pageflow", "pageflow-smoke", "agentic", "supervisor"]               # shipped order first


def test_invalid_entries_are_reported_not_fatal(arch, cfg):
    _write(arch / ".hydra" / "rules" / "launchers.yaml", [
        {"id": "pageflow", "runner": "pageflow", "workflow": "no-such-workflow", "model": "claude-haiku-5-5"},   # falls back to the shipped one
        {"id": "bad-ctx", "runner": "claude-p", "workflow": "enrich", "context": "nope", "model": "local"},
        {"id": "bad-model", "runner": "claude-p", "model": "gpt-99"},
        {"id": "bad-runner", "runner": "shell", "model": "local"},
        {"id": "bad-ask", "runner": "claude-p", "model": "local", "ask": ["colour"]},
        {"id": "bad-budget", "runner": "claude-p", "model": "local", "budgets": {"calls": "many"}},
        {"id": "Bad Id", "runner": "claude-p", "model": "local"},
        {"id": "good", "runner": "claude-p", "workflow": "enrich", "context": "general", "model": "local"},
        "not a mapping"])
    got = launchers.load(arch)
    ids = [r["id"] for r in got["recipes"]]
    assert "good" in ids and ids[:4] == ["pageflow", "pageflow-smoke", "agentic", "supervisor"]
    assert not any(i.startswith("bad") for i in ids)
    pf = next(r for r in got["recipes"] if r["id"] == "pageflow")
    assert Path(pf["file"]).as_posix().endswith("defaults/launchers.yaml")
    said = {p["id"]: p["message"] for p in got["problems"]}
    assert "no workflow" in said["pageflow"] and "no context" in said["bad-ctx"] and "no model" in said["bad-model"]
    assert "runner" in said["bad-runner"] and "ask" in said["bad-ask"] and "budgets.calls" in said["bad-budget"]
    assert len(got["problems"]) == 8


def test_a_broken_file_is_a_problem_not_a_crash(arch, cfg):
    cfg.mkdir(parents=True, exist_ok=True)          # building `arch` may already have made it (the CLI's `holder` file)
    (cfg / "launchers.yaml").write_text("launchers: [unclosed", encoding="utf-8")
    got = launchers.load(arch)
    assert len(got["recipes"]) == 4 and got["problems"] and got["problems"][0]["file"].endswith("launchers.yaml")


def test_brief_can_be_a_file_beside_the_recipe(arch):
    d = arch / ".hydra" / "rules"
    d.mkdir(parents=True, exist_ok=True)
    (d / "brief.md").write_text("Only deaths.\n", encoding="utf-8")
    _write(d / "launchers.yaml", [{"id": "deaths", "runner": "claude-p", "workflow": "enrich", "model": "local", "brief": "brief.md"}])
    assert next(r for r in launchers.load(arch)["recipes"] if r["id"] == "deaths")["brief"] == "Only deaths."


NOW = datetime(2026, 11, 22, 9, 30)


def test_pageflow_command_is_the_driver_and_its_config(arch, tmp_path):
    r = next(r for r in launchers.load(arch)["recipes"] if r["id"] == "pageflow")
    c = launchers.command(r, {"source": {"title": "A Report", "file": "/s/report.pdf"}, "pages": [20, 49], "archive": "new",
                              "model": "claude-sonnet-5-5", "budget": "120"}, now=NOW)
    assert c["run"] == "2026-11-22-pageflow-0930"
    cfg_path = str(Path(c['folder']) / 'config.yaml')                      # the run folder is the host's: its separators follow the host
    assert c["command"] == f"{launchers.PYTHON} {shlex.quote(launchers.DRIVER)} run {shlex.quote(cfg_path)}"
    assert c["files"][0]["name"] == cfg_path
    cfg = yaml.safe_load(c["files"][0]["text"])
    assert cfg["source"] == {"file": "/s/report.pdf", "title": "A Report"} and cfg["pages"] == {"from": 20, "to": 49}
    assert cfg["models"] == {"haiku": "claude-sonnet-5-5", "sonnet": "claude-sonnet-5-5"}
    assert cfg["budgets"]["haiku"] == 120 and cfg["budgets"]["sonnet"] == 40 and cfg["budgets"]["calls_per_page"] == 14
    assert cfg["collections"]["actors"] == {"views": ["graph", "timeline", "links"]} and cfg["parallel"] == 4
    assert cfg["archive"]["path"].startswith(c["folder"]) and cfg["run_folder"] == c["folder"]
    assert "card, route and group" in c["files"][0]["text"].splitlines()[0]
    again = launchers.command(r, {"archive": str(arch)}, now=NOW)               # an existing archive is named, not created
    assert yaml.safe_load(again["files"][0]["text"])["archive"]["path"] == str(arch)


def test_no_limit_and_agents_reach_the_run_config(arch, cfg):
    """The Launch card's No limit and Agents: calls without a cap (null), the agents as the driver's parallel; a recipe
    may also ship `calls: null`."""
    r = next(r for r in launchers.load(arch)["recipes"] if r["id"] == "pageflow")
    got = yaml.safe_load(launchers.command(r, {"budget": "none", "agents": "16"}, now=NOW)["files"][0]["text"])
    assert got["budgets"]["haiku"] is None and got["budgets"]["sonnet"] == 40 and got["parallel"] == 16
    same = yaml.safe_load(launchers.command(r, {"budget": "", "agents": "0"}, now=NOW)["files"][0]["text"])
    assert same["budgets"]["haiku"] == 900 and same["parallel"] == 4          # empty or 0: the recipe's own
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "launchers.yaml").write_text("launchers:\n  - {id: fleet, label: Fleet, runner: pageflow, workflow: pageflow, "
                                        "context: incident, model: claude-haiku-5-5, budgets: {calls: null}, parallel: 32}\n", encoding="utf-8")
    fleet = next(r for r in launchers.load(arch)["recipes"] if r["id"] == "fleet")
    assert fleet["budgets"]["calls"] is None and fleet["parallel"] == 32


def test_claude_p_agents_allow_subagents(arch):
    r = next(r for r in launchers.load(arch)["recipes"] if r["id"] == "agentic")
    c = launchers.command(r, {"agents": "6"}, now=NOW)
    assert " Agent " in c["command"] + " " and "up to 6 subagents at once" in c["files"][1]["text"]
    assert " Agent" not in launchers.command(r, {}, now=NOW)["command"]

def test_claude_p_command_has_mcp_config_tools_and_model(arch):
    r = next(r for r in launchers.load(arch)["recipes"] if r["id"] == "agentic")
    c = launchers.command(r, {"source": {"title": "A Report"}, "pages": [1, 5], "model": "claude-haiku-5-5"}, now=NOW)
    cmd = c["command"]
    mcp_cfg = str(Path(c['folder']) / 'mcp.json')
    assert cmd.startswith(f"cd {shlex.quote(c['folder'])} && claude -p --model claude-haiku-5-5 --mcp-config {shlex.quote(mcp_cfg)} --strict-mcp-config")
    assert "--tools ToolSearch Read Glob Grep Write --allowedTools mcp__hydra ToolSearch Read Glob Grep Write" in cmd
    assert cmd.endswith("--output-format stream-json --verbose < prompt.md > transcript.jsonl 2> stderr.txt")
    mcp, prompt = c["files"]
    assert json.loads(mcp["text"])["mcpServers"]["hydra"]["env"]["HYDRA_MCP_TOOLSETS"] == "core"
    assert "Pages: 1-5 only" in prompt["text"] and "Workflow: enrich" in prompt["text"] and "context_checkout" in prompt["text"]
    rate = next(r for r in launchers.load(arch)["recipes"] if r["id"] == "supervisor")
    assert "Read only" in launchers.command(rate, {"archive": "/x/arch"}, now=NOW)["files"][1]["text"]


def test_command_never_runs_or_writes(arch, monkeypatch, tmp_path):
    import subprocess
    import os
    for name in ("run", "Popen", "call", "check_call", "check_output"):
        monkeypatch.setattr(subprocess, name, lambda *a, **k: pytest.fail("a process was started"))
    monkeypatch.setattr(os, "system", lambda *a: pytest.fail("a process was started"))
    before = sorted(p for p in tmp_path.rglob("*"))
    for r in launchers.load(arch)["recipes"]:
        launchers.command(r, {}, now=NOW)
    assert sorted(p for p in tmp_path.rglob("*")) == before


# ---- the page


def _task(arch, title="Check", status=None):
    return tasks.create_task(arch, title, "places", collection="main", views=["map"], confirm=True, context="general")["id"]


def _page(arch):
    w = site.Wiki(arch)
    html = tasksview.render(w, Links(static=False))
    blob = re.search(r"<script type=application/json id=tl-data>(.*?)</script>", html, re.S).group(1)
    return html, json.loads(blob.replace("<\\/", "</"))


def test_the_page_renders_without_tasks(arch):
    html, d = _page(arch)
    assert "<h1>Tasks</h1>" in html and "id=tl " in html and "tasks." in html
    assert d["running"] == [] and d["finished"] == [] and [r["id"] for r in d["recipes"]][0] == "pageflow"
    assert d["problems"] == [] and any(m["id"] == "claude-sonnet-5-5" for m in d["models"])


def test_the_page_lists_tasks_by_state(arch):
    held, idle = _task(arch, "Held one"), _task(arch, "Open one")
    tasks.checkout_task(arch, held, holder="claude-code·1d07", model="claude-sonnet-5-5", client="claude-code")
    (tasks.tasks_dir(arch) / f"{held}.calls.jsonl").write_text(
        "\n".join(json.dumps({"n": i, "at": f"2026-11-22T04:5{i}:00Z", "tool": "get_records", "ok": True, "ms": 120, "step": "A1"})
                  for i in range(3)) + "\n", encoding="utf-8")
    html, d = _page(arch)
    by = {t["id"]: t for t in d["running"]}
    assert set(by) == {held, idle} and d["finished"] == []
    assert by[held]["status"] == "checked-out" and by[held]["holder"] == "claude-code·1d07" and by[held]["model"] == "claude-sonnet-5-5"
    assert by[held]["calls"] == 3 and [c["at"] for c in by[held]["log"]] == ["04:52:00", "04:51:00", "04:50:00"]   # latest first
    assert by[held]["step"]["code"] and by[idle]["status"] == "open" and by[idle]["calls"] == 0
    tasks.close_task(arch, held, status="done", force=True)
    _, d2 = _page(arch)
    assert [t["id"] for t in d2["finished"]] == [held] and [t["id"] for t in d2["running"]] == [idle]
    assert d2["finished"][0]["calls"] == 3 and "targets" not in d2["finished"][0]                    # no linked run folder: the task alone


def test_a_finished_task_with_a_run_folder_shows_richness_and_scores(arch, tmp_path):
    tid = _task(arch, "Page flow: A Report pp. 20-30")
    tasks.checkout_task(arch, tid, holder="pageflow", client="pageflow")
    tasks.close_task(arch, tid, status="done", force=True)
    run = tmp_path / "run-folder"
    (run / "pageflow").mkdir(parents=True)
    (run / "report.md").write_text(
        f"# Report\n\n**Status:** done\n**Task:** {tid}  \n**Wall time:** 18.0 min\n\n## Richness targets, this run beside the demo\n\n"
        "| Target | Bar | This run | Demo |\n|---|---|---|---|\n| Ties per entity | >= 0.9 | 0.43 ✗ | 0.93 ✓ |\n"
        "| Persons with no tie | 0 | 1 ✓ | 0 ✓ |\n\nRun: 114 records, 32 entities, 20 ties, 41 events. Demo: 1 records\n\n"
        "- actors: 25\n- bodies: 32\n- events: 41\n- material: 0\n- places: 13\n", encoding="utf-8")
    (run / "ratings.jsonl").write_text("\n".join(json.dumps(r) for r in (
        {"checkpoint": "gate-1", "area": "coverage", "score": 1}, {"checkpoint": "run", "area": "coverage", "score": 2},
        {"checkpoint": "run", "area": "identity", "score": 3})) + "\n", encoding="utf-8")
    p, t = tasks._read(arch, tid)
    t["meta"]["run_folder"] = str(run)                                           # what the driver can write with its task
    tasks._write(p, t)
    _, d = _page(arch)
    f = d["finished"][0]
    assert f["recipe"] == "Page flow" and f["wall_min"] == 18.0 and f["records"] == 114
    assert [(x["name"], x["ok"]) for x in f["targets"]] == [("Ties per entity", False), ("Persons with no tie", True)]
    assert f["collections"] == {"actors": 25, "bodies": 32, "events": 41, "material": 0, "places": 13}
    assert f["ratings"] == {"checkpoint": "run", "scores": [["coverage", 2], ["identity", 3]]}      # the last checkpoint only
    (run / "report.md").write_text("**Task:** tsk-other\n", encoding="utf-8")                      # a report of another task is not this one's
    p, t = tasks._read(arch, tid)
    t["meta"]["run_folder"] = str(tmp_path / "missing")
    tasks._write(p, t)
    assert "targets" not in _page(arch)[1]["finished"][0]


def test_the_page_is_safe_to_embed(arch):
    _task(arch, "</script><b>x")
    html, d = _page(arch)
    assert "</script><b>x" not in html and d["running"][0]["title"] == "</script><b>x"


def test_the_nav_no_longer_says_soon_for_tasks(arch):
    w = site.Wiki(arch)
    html = w.render_page(Links(static=False), next(iter(w.pages))) if w.pages else w.frame(Links(static=False), "Tasks", "")
    assert "href='/tasks'" not in html and "planned: work tickets" not in html.lower()


# ---- the routes: Release unchanged, the launch preview and the trace read only


@pytest.fixture
def served(arch):
    httpd, w = site.serve(arch, 0, writable=True)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    def post(route, data, headers=None):
        h = {"Content-Type": "application/json", "X-Hydra-Review": "1", **(headers or {})}
        req = urllib.request.Request(f"http://127.0.0.1:{port}{route}", json.dumps(data).encode(), h)
        try:
            r = urllib.request.urlopen(req)
            return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    yield post, port
    httpd.shutdown()


def test_release_with_its_preview_works_as_before(arch, served):
    post, port = served
    tid = _task(arch)
    assert post("/tasks/preview", {"id": tid}) == (200, {"text": "Check is not checked out.", "ok": False})
    tasks.checkout_task(arch, tid, holder="claude-code·1d07")
    code, d = post("/tasks/preview", {"id": tid})
    assert code == 200 and d["ok"] and d["text"].startswith("Release Check from claude-code·1d07? It becomes open again; its 0 done steps")
    assert post("/tasks/preview", {"id": tid}, {"X-Hydra-Review": "0"})[0] == 403
    assert post("/tasks/release", {"id": tid}) == (200, {"ok": True, "status": "open"})
    assert tasks.get_task(arch, tid)["status"] == "open"
    assert post("/tasks/release", {"id": "tsk-nope"})[0] == 400


def test_launch_preview_and_trace_routes_only_read(arch, served):
    post, port = served
    tid = _task(arch)
    tasks.checkout_task(arch, tid, holder="claude-code·1d07")
    (tasks.tasks_dir(arch) / f"{tid}.calls.jsonl").write_text(json.dumps({"at": "2026-11-22T04:50:00Z", "tool": "task_step", "ok": False, "ms": 5}) + "\n", encoding="utf-8")
    before = (tasks.tasks_dir(arch) / f"{tid}.md").read_text(encoding="utf-8")
    code, d = post("/tasks/launch/preview", {"recipe": "pageflow", "asked": {"pages": [20, 30], "source": {"title": "T", "file": "/s.pdf"}}})
    assert code == 200 and d["ok"] and "pageflow.py" in d["command"] and " run " in d["command"] and "from: 20" in d["files"][0]["text"]
    assert post("/tasks/launch/preview", {"recipe": "nope"})[0] == 400
    code, d = post("/tasks/trace/preview", {"id": tid})
    assert code == 200 and d["kind"] == "calls" and d["rows"][0]["tool"] == "task_step" and d["rows"][0]["ok"] is False
    assert post("/tasks/trace/preview", {"id": "tsk-nope"})[0] == 400
    assert post("/tasks/launch/preview", {"recipe": "pageflow"}, {"Host": "evil.example"})[0] == 403
    assert (tasks.tasks_dir(arch) / f"{tid}.md").read_text(encoding="utf-8") == before


def test_a_read_only_wiki_still_previews_a_launch_but_cannot_release(arch):
    httpd, w = site.serve(arch, 0, writable=False)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        def post(route, data):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{route}", json.dumps(data).encode(),
                                         {"Content-Type": "application/json", "X-Hydra-Review": "1"})
            try:
                return urllib.request.urlopen(req).status
            except urllib.error.HTTPError as e:
                return e.code
        assert post("/tasks/launch/preview", {"recipe": "agentic"}) == 200
        assert post("/tasks/release", {"id": "x"}) == 403
    finally:
        httpd.shutdown()


def test_a_run_folder_gives_its_pages_for_the_strip(tmp_path):
    """CY53: [[page, status, records, redaction]] from progress.json (live status) and state.json (records, triage), in page order."""
    from hydra.wiki.pages import tasksview
    pf = tmp_path / "pageflow"
    pf.mkdir()
    (pf / "state.json").write_text(json.dumps({"profile": {"pages": 40}, "pages": {
        "10": {"status": "done", "records": 4}, "9": {"status": "empty"}, "11": {"status": "todo"},
        "12": {"status": "done", "records": 2, "triage": {"redacted_share": 0.1}},
        "13": {"status": "done", "records": 0, "triage": {"redacted_share": 0.4}},
        "14": {"status": "redacted", "triage": {"redacted_share": 0.9}}}}), encoding="utf-8")
    (pf / "progress.json").write_text(json.dumps({"pages": {"11": "doing"}}), encoding="utf-8")
    assert tasksview._pages(tmp_path) == [[9, "empty", 0, ""], [10, "done", 4, ""], [11, "doing", 0, ""], [12, "done", 2, "partial"],
                                          [13, "done", 0, "mostly"], [14, "redacted", 0, "entire"]]
    assert tasksview._pages(tmp_path / "missing") == []


def test_the_strip_reads_levels_by_the_one_redaction_rule(tmp_path):
    """A text read in parts: a share under MIN_SHARE is noise, as in Apollo's run view (hydra.sources.sourceindex.redaction)."""
    from hydra.sources import sourceindex
    from hydra.wiki.pages import tasksview
    pf = tmp_path / "pageflow"
    pf.mkdir()
    (pf / "state.json").write_text(json.dumps({"pages": {"1": {"status": "done", "records": 1, "triage": {"redacted_share": 0.05}},
                                                         "2": {"status": "done", "records": 1, "triage": {"redacted_share": 0.5}}}}), encoding="utf-8")
    assert [r[3] for r in tasksview._pages(tmp_path)] == ["", "mostly"]
    assert sourceindex.redaction(0.5, "", False) == "mostly" and sourceindex.redaction(0.05, "", False) is None

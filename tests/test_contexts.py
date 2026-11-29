"""Contexts (the brief a task runs under), routes of workflows, and the one-context-per-task rule."""
import json

import pytest

from hand_workflows import install
import yaml

from hydra.agents import contexts, tasks
from hydra.archive import layout
from hydra.cli import init as hinit

P = lambda i, s, **p: {"id": i, "schema": s, "properties": {k: v if isinstance(v, list) else [v] for k, v in p.items()}}


@pytest.fixture
def arch(tmp_path):
    root = tmp_path / "case"
    hinit.create(root, name="case", prefix="c")
    install(root)
    (root / layout.COLLECTIONS_DIR / "main.json").write_text(json.dumps([
        P("e1", "Event", name="Arrest"), P("e2", "Event", name="Handover"), P("p1", "Payment", amount="500"),
    ]), encoding="utf-8")
    return root


def test_every_builtin_context_validates():
    names = [c["name"] for c in contexts.list_contexts()]
    assert names[0] == "general" and {"general", "incident", "government", "assets"} <= set(names)
    for n in names:
        ctx = contexts.load_context(n)
        assert contexts.validate(ctx, file_name=n) == []
        assert ctx["gate"] and ctx["keep"] and ctx["route"]


def test_unknown_context_names_the_others():
    with pytest.raises(contexts.ContextError, match="general"):
        contexts.load_context("nope")


def test_rank_uses_collection_words_and_puts_general_last(arch):
    tid = tasks.create_task(arch, "Review the indictment", collection="main", confirm=True)["id"]
    ranked = contexts.rank_contexts(arch, tasks._read(arch, tid)[1]["meta"])     # the caller reads the task (cycles F12)
    assert ranked[0]["name"] == "incident" and "Event" in ranked[0]["why"] and "indictment" in ranked[0]["why"]
    assert ranked[-1] == {"name": "general", "title": "General", "score": 0, "why": "the cautious default"}
    assert contexts.rank_contexts(arch, words="the sale of an estate")[0]["name"] == "assets"


def test_render_has_the_parts():
    text = contexts.render_context("incident")
    for part in ("## Keep", "## Drop", "## Gap fill", "## Basis", "## Dates", "## Charts", "## Route",
                 "## Collections", "## Gate 1 questions", "`estimated`"):
        assert part in text
    assert "None of its own" in contexts.render_context("general")


def test_archive_context_overrides_builtin(arch):
    d = arch / layout.CONTEXTS_DIR
    d.mkdir(parents=True)
    ctx = contexts.load_context("incident")
    ctx.pop("source")
    ctx["title"] = "Our incident"
    (d / "incident.yaml").write_text(yaml.safe_dump(ctx), encoding="utf-8")
    mine = {c["name"]: c for c in contexts.list_contexts(arch)}
    assert mine["incident"]["title"] == "Our incident" and mine["incident"]["source"] == "archive"
    assert contexts.load_context("incident", arch)["title"] == "Our incident"
    assert contexts.load_context("incident")["title"] == "Incident"


def test_bad_context_is_refused(arch):
    d = arch / layout.CONTEXTS_DIR
    d.mkdir(parents=True)
    bad = {"name": "oops", "title": "Oops", "use_when": "never", "schemas": ["NotAType"], "basis": {"guessed": "x"},
           "charts": ["pie"], "route": ["no-such-flow"]}
    (d / "oops.yaml").write_text(yaml.safe_dump(bad), encoding="utf-8")
    (d / "wrongname.yaml").write_text(yaml.safe_dump({**bad, "name": "other", "schemas": []}), encoding="utf-8")
    problems = contexts.validate(bad, arch, file_name="oops")
    assert len(problems) == 4
    with pytest.raises(contexts.ContextError, match="NotAType.*guessed.*pie.*no-such-flow"):
        contexts.load_context("oops", arch)
    with pytest.raises(contexts.ContextError, match="does not match the file name"):
        contexts.load_context("other", arch)


# ---- tasks -----------------------------------------------------------------------------------------


def test_route_of_two_workflows_prefixes_codes(arch):
    out = tasks.create_task(arch, "Two", ["enrich", "close-out"], confirm=True, context="general")
    t = tasks.get_task(arch, out["id"])
    codes = [s["code"] for s in t["steps"]]
    assert len(codes) == len(set(codes)) and all("." in c for c in codes)
    assert t["route"] == ["enrich", "close-out"] and t["workflow"] == "enrich"
    assert all(s["section"].startswith(("enrich: ", "close-out: ")) for s in t["steps"])
    assert any(c.startswith("2.") for c in codes) and "context/general" in t["guides"]
    t = tasks.checkout_task(arch, out["id"], holder="a")
    assert t["next_step"]["code"] == "1.A1" and t["next_step"].get("do")        # spec found through the prefix
    last = next(s for s in t["steps"] if s["code"].startswith("2."))
    assert tasks.get_task(arch, out["id"])["steps"][0]["code"] == "1.A1"
    assert tasks._spec(arch, tasks._read(arch, out["id"])[1], last["code"])


def test_single_workflow_keeps_plain_codes(arch):
    out = tasks.create_task(arch, "One", "enrich", confirm=True, context="general")
    assert tasks.get_task(arch, out["id"])["steps"][0]["code"] == "A1"


def test_context_gives_route_and_charts(arch):
    pre = tasks.create_task(arch, "Pollard", context="incident")
    assert pre["route"] == ["enrich", "label", "close-out"] and pre["views"] == ["timeline", "graph", "links"]
    assert pre["context"]["name"] == "incident" and "context/incident" in pre["guides"]
    assert tasks.create_task(arch, "Plain")["route"] == ["enrich"]


def test_no_context_needs_context_and_refuses_steps(arch):
    tid = tasks.create_task(arch, "Bare", "enrich", confirm=True)["id"]
    t = tasks.checkout_task(arch, tid, holder="a")
    assert t["context"] is None and t["next_step"] is None
    assert t["needs_context"]["contexts"][-1]["name"] == "general" and "context_checkout" in t["needs_context"]["do"]
    assert 1 <= len(t["needs_context"]["contexts"]) <= 4
    with pytest.raises(tasks.TaskError, match="no context"):
        tasks.step_task(arch, tid, "A1", result="x", holder="a")


def test_set_context_before_and_after_first_write(arch):
    tid = tasks.create_task(arch, "Bare", "enrich", confirm=True)["id"]
    tasks.checkout_task(arch, tid, holder="a")
    pre = tasks.set_context(arch, tid, "incident", "an arrest report")
    assert pre["written"] is False and tasks.get_task(arch, tid)["context"] is None
    with pytest.raises(tasks.TaskError, match="reason"):
        tasks.set_context(arch, tid, "incident", "")
    with pytest.raises(tasks.TaskError, match="no context 'nope'"):
        tasks.set_context(arch, tid, "nope", "x", confirm=True)
    t = tasks.set_context(arch, tid, "incident", "an arrest report", confirm=True)
    assert t["context"] == "incident" and "needs_context" not in t and t["next_step"]["code"] == "A1"
    assert "context incident: an arrest report" in t["log"][-1]
    assert tasks.set_context(arch, tid, "assets", "changed my mind", confirm=True)["context"] == "assets"   # still no write
    tasks.step_task(arch, tid, "A1", result="done it", holder="a")
    with pytest.raises(tasks.TaskError, match="fixed after the first write; start a new task for another"):
        tasks.set_context(arch, tid, "general", "later", confirm=True)


def test_a_logged_write_or_source_fixes_the_context(arch):
    a = tasks.create_task(arch, "A", "enrich", confirm=True)["id"]
    tasks.log_action(arch, a, "saved 3 records")
    with pytest.raises(tasks.TaskError, match="fixed after the first write"):
        tasks.set_context(arch, a, "general", "x", confirm=True)
    b = tasks.create_task(arch, "B", "enrich", confirm=True)["id"]
    tasks.record_source(arch, b, "doc-1")
    with pytest.raises(tasks.TaskError, match="fixed after the first write"):
        tasks.set_context(arch, b, "general", "x", confirm=True)


def test_exit_is_recorded_and_checked(arch):
    tid = tasks.create_task(arch, "Exit", "enrich", confirm=True, context="general")["id"]
    tasks.checkout_task(arch, tid, holder="a")
    out = tasks.step_task(arch, tid, "A1", status="skipped", reason="no key", exit="skip:no-key", holder="a")
    assert out["updated_step"]["result"].endswith("[exit: skip:no-key]")
    assert "[exit: skip:no-key]" in out["log"][-1]
    assert "[exit: skip:no-key]" in (arch / layout.TASKS_DIR / f"{tid}.md").read_text(encoding="utf-8")
    with pytest.raises(tasks.TaskError, match="kind one of"):
        tasks.step_task(arch, tid, "A2", result="x", exit="bogus:1", holder="a")


def test_model_and_client_are_stored(arch):
    tid = tasks.create_task(arch, "Who", "enrich", confirm=True, context="general")["id"]
    t = tasks.checkout_task(arch, tid, holder="a", model="claude-sonnet-5-5", client="claude-code")
    assert t["model"] == "claude-sonnet-5-5" and t["client"] == "claude-code"
    t = tasks.checkout_task(arch, tid, holder="b", force=True, reason="test", model="gemini-3")
    assert t["model"] == "gemini-3" and t["client"] == "claude-code"
    raw = (arch / layout.TASKS_DIR / f"{tid}.md").read_text(encoding="utf-8")
    assert tasks.render_task(tasks.parse_task(raw)) == raw


def test_old_task_without_new_keys_parses(arch):
    tid = tasks.create_task(arch, "Old", "enrich", confirm=True, context="general")["id"]
    p = arch / layout.TASKS_DIR / f"{tid}.md"
    task = tasks.parse_task(p.read_text(encoding="utf-8"))
    for k in ("context", "route", "model", "client"):
        task["meta"].pop(k, None)
    p.write_text(tasks.render_task(task), encoding="utf-8")
    t = tasks.get_task(arch, tid)
    assert t["route"] == ["enrich"] and t["context"] is None and "needs_context" in t

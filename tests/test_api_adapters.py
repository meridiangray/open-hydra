"""hydra.api's three doors (MCP tool specs, hydra-ctl subcommands, wiki routes), all from one registry entry."""
import json
import os
import time

import pytest

from api_testops import OPS, arch, fixed_clock, notes_path, tree  # noqa: F401 (arch is a fixture)
from hydra.archive import writelock
from hydra.api import Ctx, cli, http, mcp


def agent(root):
    return Ctx(root, actor="agent:test-client", run="mcp#1", clock=fixed_clock)


# ---- MCP ------------------------------------------------------------------------------------------------------------

def test_tool_specs_come_from_the_models():
    specs = {s["name"]: s for s in mcp.tools(["test"], registry=OPS)}
    assert set(specs) == {"test_count", "test_note"} and mcp.tools(["core"], registry=OPS) == []
    note = specs["test_note"]
    assert note["description"] == "Add a note record to a collection."
    props = note["inputSchema"]["properties"]
    assert list(props)[0] == "archive" and props["confirm"]["type"] == "boolean" and props["confirm"]["default"] is False
    assert props["text"]["description"] == "the note's text" and props["kind"]["enum"] == ["note", "todo"]
    assert note["inputSchema"]["required"] == ["archive", "text"]
    assert note["inputSchema"].get("additionalProperties") is False
    assert "confirm" not in specs["test_count"]["inputSchema"]["properties"]


def test_mcp_call_validates_and_answers_in_todays_shape(arch):
    before = tree(arch)
    bad = mcp.call("test_note", {"archive": str(arch), "text": "x", "confirm": "true"}, agent(arch), registry=OPS)
    assert bad["error"] == "invalid" and "confirm" in bad["why"] and bad["do"]
    assert tree(arch) == before
    assert mcp.call("test_note", {"archive": str(arch), "text": "x"}, agent(arch), registry=OPS)["preview"] is True
    out = mcp.call("test_note", {"archive": str(arch), "text": "x", "confirm": True}, agent(arch), registry=OPS)
    assert out["applied"] and out["result"]["id"] == "n1"
    assert mcp.call("nope", {}, agent(arch), registry=OPS)["error"] == "not_found"


# ---- CLI ------------------------------------------------------------------------------------------------------------

def test_cli_commands_come_from_the_models(arch, capsys):
    out = []
    assert cli.main(["test", "note", str(arch), "--text", "hi", "--tags", "a", "b"], registry=OPS, say=out.append) == 0
    got = json.loads(out[-1])
    assert got["preview"] is True and not notes_path(arch).exists()
    assert cli.main(["test", "note", str(arch), "--text", "hi", "--kind", "todo", "--confirm"], registry=OPS,
                    say=out.append) == 0
    got = json.loads(out[-1])
    assert got["applied"] and got["event"]["actor"] == "cli"
    assert cli.main(["test", "count", str(arch)], registry=OPS, say=out.append) == 0
    assert json.loads(out[-1]) == {"collection": "notes", "records": 1}
    with pytest.raises(SystemExit):                                     # argparse: a choice it does not know
        cli.main(["test", "note", str(arch), "--text", "x", "--kind", "other"], registry=OPS, say=out.append)
    with pytest.raises(SystemExit):                                     # argparse: --text is required
        cli.main(["test", "note", str(arch)], registry=OPS, say=out.append)
    capsys.readouterr()


def test_cli_errors_read_like_hydra_ctl(arch, monkeypatch):
    monkeypatch.setattr(writelock, "WAIT", 0.3)
    p = writelock.path(arch)
    p.write_text(json.dumps({"holder": "far·0001", "pid": 1, "since": "2026-11-23T09:59:00Z", "host": "wsl:Other:box",
                             "token": "y" * 32, "beat": 1.0}), encoding="utf-8")
    os.utime(p, (time.time(), time.time()))
    with pytest.raises(SystemExit, match=r"^hydra: busy: far·0001 is writing .*\. try again$"):
        cli.main(["test", "note", str(arch), "--text", "x", "--confirm"], registry=OPS, say=print)


def test_cli_help_is_the_docstring():
    p = cli.build_parser(registry=OPS)
    sub = p._subparsers._group_actions[0].choices["test"]._subparsers._group_actions[0].choices["note"]
    assert sub.description == "Add a note record to a collection."
    assert "--no-confirm" in sub.format_help() or "--confirm" in sub.format_help()


# ---- HTTP -----------------------------------------------------------------------------------------------------------

def test_routes_come_from_the_registry(arch):
    assert set(http.routes(OPS)) == {("GET", "/test/count"), ("POST", "/test/note")}
    st, body = http.handle("POST", "/test/note", b'{"text": "x"}', agent(arch), registry=OPS)
    assert st == 200 and body["preview"] is True
    st, body = http.handle("POST", "/test/note", '{"text": "x", "confirm": true}', agent(arch), registry=OPS)
    assert st == 200 and body["applied"] is True
    st, body = http.handle("GET", "/test/count", None, agent(arch), registry=OPS)
    assert (st, body) == (200, {"collection": "notes", "records": 1})
    st, body = http.handle("POST", "/test/note", '{"text": "x", "confirm": "true"}', agent(arch), registry=OPS)
    assert st == 422 and body["error"]["code"] == "invalid"
    assert http.handle("POST", "/test/note", "{oops", agent(arch), registry=OPS)[0] == 422
    assert http.handle("POST", "/test/note", "[1]", agent(arch), registry=OPS)[0] == 422
    assert http.handle("GET", "/test/note", None, agent(arch), registry=OPS)[0] == 405
    assert http.handle("GET", "/nowhere", None, agent(arch), registry=OPS)[0] == 404

"""plans/model-providers.md: the chat's own provider client (machine/models.py), both wire formats, against a fake HTTP
server on 127.0.0.1:8886 (no provider is reached). Keys come from the environment."""
import ast
import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from hydra.machine import chatconf, models, secrets

VALUE = "sk-test-VALUE-0123456789abcdef"
PORT = 8886
BASE = f"http://127.0.0.1:{PORT}"
SRC = Path(__file__).resolve().parents[1] / "src" / "hydra"

SCRIPT, SEEN = [], []                   # the replies to give, in order; what was received (path, headers, body)


class Fake(BaseHTTPRequestHandler):
    def do_POST(self):
        n = int(self.headers.get("content-length") or 0)
        SEEN.append((self.path, {k.lower(): v for k, v in self.headers.items()}, json.loads(self.rfile.read(n) or b"{}")))
        status, headers, body = SCRIPT.pop(0) if SCRIPT else (500, {}, b"{}")
        self.send_response(status)
        for k, v in {"Content-Type": "application/json", **headers}.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture(scope="module")
def server():
    """One server on the fixed port; under xdist a file lock keeps two workers from both binding it."""
    lock = None
    try:
        import fcntl
        import tempfile
        lock = open(Path(tempfile.gettempdir()) / "hydra-fake-provider-8886.lock", "w")
        fcntl.flock(lock, fcntl.LOCK_EX)
    except ImportError:
        pass
    ThreadingHTTPServer.allow_reuse_address = True
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()
    if lock:
        lock.close()


@pytest.fixture(autouse=True)
def env(server, tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    monkeypatch.setattr(secrets, "_win", lambda: False)                      # keys are environment variables
    for n in ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "LMSTUDIO_KEY"):
        monkeypatch.delenv(n, raising=False)
    SCRIPT.clear()
    SEEN.clear()
    waits = []
    monkeypatch.setattr(models, "_sleep", waits.append)
    return waits


def reply(body, status=200, headers=None):
    SCRIPT.append((status, headers or {}, json.dumps(body).encode()))


def sse(*events):
    SCRIPT.append((200, {"Content-Type": "text/event-stream"},
                   "".join(f"data: {e if isinstance(e, str) else json.dumps(e)}\n\n" for e in events).encode()))


def _row(provider, model="m1", key="", endpoint="", id="r"):
    return {"id": id, "label": id, "provider": provider, "model": model, "key": key, "endpoint": endpoint}


OA = _row("openai-compatible", "qwen", "LMSTUDIO_KEY", BASE + "/oa")
AN = _row("anthropic", "claude-sonnet-5-5", "ANTHROPIC_API_KEY", BASE + "/an")
ROWS = (OA, AN)
HI = [{"role": "user", "content": "hi"}]
TOOL = {"name": "lookup", "description": "find a thing", "parameters": {"type": "object", "properties": {"q": {"type": "string"}}}}


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("LMSTUDIO_KEY", VALUE)
    monkeypatch.setenv("ANTHROPIC_API_KEY", VALUE)


def _oa_completion(text=None, calls=None, finish="stop"):
    msg = {"role": "assistant", "content": text, **({"tool_calls": calls} if calls else {})}
    return {"choices": [{"index": 0, "message": msg, "finish_reason": finish}], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}


def _an_message(blocks, stop="end_turn"):
    return {"content": blocks, "stop_reason": stop, "usage": {"input_tokens": 7, "output_tokens": 3}}


def test_plain_reply_openai_format(keys):
    reply(_oa_completion("hello"))
    got = models.chat(OA, HI, system="be brief")
    assert (got.text, got.stop, got.usage, got.tool_calls) == ("hello", "end", {"input": 7, "output": 3}, [])
    path, h, body = SEEN[0]
    assert path == "/oa/chat/completions" and h["authorization"] == "Bearer " + VALUE
    assert body["model"] == "qwen" and body["messages"][0] == {"role": "system", "content": "be brief"}
    assert "max_tokens" not in body                                                  # no cap sent


def test_plain_reply_anthropic_format(keys):
    reply(_an_message([{"type": "text", "text": "hello"}]))
    got = models.chat(AN, HI, system="be brief")
    assert (got.text, got.stop, got.usage) == ("hello", "end", {"input": 7, "output": 3})
    path, h, body = SEEN[0]
    assert path == "/an/messages" and h["x-api-key"] == VALUE and h["anthropic-version"] == models.ANTHROPIC_VERSION
    assert body["system"] == "be brief" and body["messages"] == HI and body["max_tokens"] == models.ANTHROPIC_MAX_TOKENS


def test_streaming_openai_format(keys):
    ev = lambda **d: {"choices": [{"index": 0, "delta": d, "finish_reason": d.pop("finish", None)}]}   # noqa: E731
    sse(ev(content="He"), ev(content="llo"), ev(finish="stop"),
        {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}}, "[DONE]")
    got = list(models.stream(OA, HI))
    assert [e["text"] for e in got if "text" in e] == ["He", "llo"]
    r = got[-1]["reply"]
    assert (r.text, r.stop, r.usage) == ("Hello", "end", {"input": 7, "output": 3})
    assert SEEN[0][2]["stream"] is True


def test_streaming_anthropic_format(keys):
    sse({"type": "message_start", "message": {"usage": {"input_tokens": 7}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "He"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "llo"}},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 3}},
        {"type": "message_stop"})
    got = list(models.stream(AN, HI))
    assert [e["text"] for e in got if "text" in e] == ["He", "llo"]
    r = got[-1]["reply"]
    assert (r.text, r.stop, r.usage) == ("Hello", "end", {"input": 7, "output": 3})


def test_tool_call_openai_format_and_its_answer(keys):
    reply(_oa_completion(None, [{"id": "c1", "type": "function", "function": {"name": "lookup", "arguments": '{"q": "x"}'}}], "tool_calls"))
    got = models.chat(OA, HI, tools=[TOOL])
    assert got.stop == "tool" and got.tool_calls == [{"id": "c1", "name": "lookup", "args": {"q": "x"}}]
    assert SEEN[0][2]["tools"] == [{"type": "function", "function": {"name": "lookup", "description": "find a thing", "parameters": TOOL["parameters"]}}]
    reply(_oa_completion("done"))
    models.chat(OA, HI + [{"role": "assistant", "content": "", "tool_calls": got.tool_calls},
                          {"role": "tool", "id": "c1", "content": "found"}])
    sent = SEEN[1][2]["messages"]
    assert sent[1]["tool_calls"][0]["function"] == {"name": "lookup", "arguments": '{"q": "x"}'}
    assert sent[2] == {"role": "tool", "tool_call_id": "c1", "content": "found"}


def test_tool_call_anthropic_format_and_its_answer(keys):
    reply(_an_message([{"type": "text", "text": "looking"}, {"type": "tool_use", "id": "t1", "name": "lookup", "input": {"q": "x"}}], "tool_use"))
    got = models.chat(AN, HI, tools=[TOOL])
    assert got.text == "looking" and got.stop == "tool" and got.tool_calls == [{"id": "t1", "name": "lookup", "args": {"q": "x"}}]
    assert SEEN[0][2]["tools"] == [{"name": "lookup", "description": "find a thing", "input_schema": TOOL["parameters"]}]
    reply(_an_message([{"type": "text", "text": "done"}]))
    models.chat(AN, HI + [{"role": "assistant", "content": "looking", "tool_calls": got.tool_calls},
                          {"role": "tool", "id": "t1", "content": "found"}, {"role": "tool", "id": "t2", "content": "again"}])
    sent = SEEN[1][2]["messages"]
    assert sent[1]["content"][1] == {"type": "tool_use", "id": "t1", "name": "lookup", "input": {"q": "x"}}
    assert sent[2] == {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "found"},
                                                   {"type": "tool_result", "tool_use_id": "t2", "content": "again"}]}


def test_streamed_tool_calls_both_formats(keys):
    sse({"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "lookup", "arguments": '{"q"'}}]}}]},
        {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": ': "x"}'}}]}, "finish_reason": "tool_calls"}]}, "[DONE]")
    r = list(models.stream(OA, HI, tools=[TOOL]))[-1]["reply"]
    assert r.stop == "tool" and r.tool_calls == [{"id": "c1", "name": "lookup", "args": {"q": "x"}}]
    sse({"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", "id": "t1", "name": "lookup", "input": {}}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '{"q": '}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "input_json_delta", "partial_json": '"x"}'}},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 5}})
    r = list(models.stream(AN, HI, tools=[TOOL]))[-1]["reply"]
    assert r.stop == "tool" and r.tool_calls == [{"id": "t1", "name": "lookup", "args": {"q": "x"}}] and r.usage["output"] == 5


def test_a_429_then_success_honours_retry_after(keys, env):
    for row_, ok in ((OA, _oa_completion("hello")), (AN, _an_message([{"type": "text", "text": "hello"}]))):
        env.clear()
        SEEN.clear()
        reply({"error": "slow down"}, 429, {"retry-after": "3"})
        reply({"error": "oops"}, 503)
        reply(ok)
        assert models.chat(row_, HI).text == "hello"
        assert len(SEEN) == 3 and env == [3.0, 2.0]                                 # retry-after, then the backoff


def test_retries_run_out_with_a_plain_line(keys):
    for _ in range(4):
        reply({"error": "slow down"}, 429)
    with pytest.raises(models.ModelError, match="Too many requests"):
        models.chat(OA, HI)
    assert len(SEEN) == 4


def test_a_missing_key_is_a_plain_refusal_naming_it():
    for r in (AN, _row("openai", key="OPENAI_API_KEY"), OA):
        with pytest.raises(models.ModelError) as e:
            models.chat(r, HI)
        assert str(e.value) == f"Needs a key: {r['key']}"
        assert models.test(r) == {"ok": False, "error": f"Needs a key: {r['key']}"}
    with pytest.raises(models.ModelError, match="Needs a key name"):
        models.build(_row("anthropic"))
    assert models.build(_row("local", "llama3")).url == chatconf.LOCAL_ENDPOINT + "/chat/completions"   # a local one needs none
    assert not SEEN


def test_a_401_that_quotes_the_key_gives_a_line_without_it(keys, caplog):
    body = {"type": "error", "error": {"type": "authentication_error", "message": f"invalid x-api-key {VALUE}"}}
    for r in ROWS:
        reply(body, 401)
        with caplog.at_level(logging.DEBUG), pytest.raises(models.ModelError) as e:
            models.chat(r, HI)
        assert str(e.value) == "The key was refused." and VALUE not in str(e.value) and VALUE not in repr(e.value)
        reply(body, 401)
        got = models.test(r)
        assert got == {"ok": False, "error": "The key was refused."}
    assert VALUE not in caplog.text and len(SEEN) == 4                              # a 401 is not retried


def test_other_failures_are_plain_lines(keys):
    reply({}, 404)
    assert models.test(OA) == {"ok": False, "error": "No such model or endpoint at this provider."}
    reply({}, 400)
    assert models.test(OA) == {"ok": False, "error": "The provider refused the request (400)."}
    assert models.test(_row("local", "m", endpoint="http://127.0.0.1:1/v1")) == {"ok": False, "error": "Could not reach the provider."}
    SCRIPT.append((200, {}, b"<html>"))
    assert models.test(OA)["error"] == "The provider's answer was not understood."


def test_the_key_is_read_at_call_time_and_never_shown(monkeypatch, caplog):
    with pytest.raises(models.ModelError):
        models.build(AN)
    for v in (VALUE, VALUE + "-2"):
        monkeypatch.setenv("ANTHROPIC_API_KEY", v)
        reply(_an_message([{"type": "text", "text": "ok"}]))
        with caplog.at_level(logging.DEBUG):
            models.chat(AN, HI)
        assert SEEN[-1][1]["x-api-key"] == v and v not in repr(models.build(AN))
    assert VALUE not in caplog.text


def test_test_scrubs_an_endpoint_that_echoes_the_key(keys):
    reply(_oa_completion("you sent Bearer " + VALUE))
    got = models.test(OA)
    assert got["ok"] and "[key]" in got["reply"] and VALUE not in json.dumps(got) and isinstance(got["ms"], int)
    assert models.test(_row("builtin", model="")) == {"ok": True, "reply": "", "ms": 0}


def test_hosted_rows_resolve_their_own_addresses(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", VALUE)
    monkeypatch.setenv("OPENAI_API_KEY", VALUE)
    monkeypatch.setenv("GEMINI_API_KEY", VALUE)
    assert models.build("claude-haiku-5-5").url == "https://api.anthropic.com/v1/messages"
    assert models.build(_row("openai", "gpt-x", "OPENAI_API_KEY")).url == "https://api.openai.com/v1/chat/completions"
    g = models.build(_row("google", "gemini-3", "GEMINI_API_KEY"))
    assert g.fmt == "openai" and g.url.endswith("/v1beta/openai/chat/completions")
    assert models.build(_row("openai-compatible", "m", endpoint="https://openrouter.ai/api/v1")).url == "https://openrouter.ai/api/v1/chat/completions"


def test_other_refusals():
    cases = [(_row("anthropic", model="", key="ANTHROPIC_API_KEY"), "Needs a model id."),
             (_row("openai-compatible", "m"), "Needs an endpoint."),
             (_row("openai-compatible", "m", endpoint="ftp://host/v1"), "The endpoint is not an http or https address."),
             (_row("nonsense", "m"), "Unknown provider: nonsense")]
    for r, said in cases:
        assert models.test(r) == {"ok": False, "error": said}
    assert models.test("no-such-row") == {"ok": False, "error": "No model no-such-row."}
    with pytest.raises(models.ModelError, match="Needs a model id"):               # the default Gemini row has no model yet
        models.build("gemini")


def test_save_models_writes_rows_and_refuses_bad_ones():
    rows = [_row("anthropic", "claude-x", "ANTHROPIC_API_KEY", id="mine"), _row("local", "llama3", id="ollama")]
    got = chatconf.save_models(rows)
    assert [m["id"] for m in got] == ["mine", "ollama"] and got[1]["endpoint"] == ""            # cleared stays cleared
    assert chatconf.key_names() == ["ANTHROPIC_API_KEY"]
    saved = (chatconf.folder() / "models.yaml").read_text(encoding="utf-8")
    assert "mine" in saved and VALUE not in saved
    for bad in ([], [_row("anthropic", id="Bad Id")], [_row("anthropic"), _row("local")], [_row("nope")],
                [_row("anthropic", key="not a name")], [{**_row("local"), "value": VALUE}], [_row("local", "a\nb")]):
        with pytest.raises(ValueError):
            chatconf.save_models(bad)
    assert [m["id"] for m in chatconf.models()] == ["mine", "ollama"]                           # a refusal writes nothing


def test_cli_env_test_prints_one_json_line(monkeypatch, capsys):
    from hydra.cli import main as cli
    assert cli(["env", "test", "claude-haiku-5-5"]) == 1
    assert json.loads(capsys.readouterr().out) == {"ok": False, "error": "Needs a key: ANTHROPIC_API_KEY"}
    chatconf.save_models([{**AN, "id": "fake"}])
    monkeypatch.setenv("ANTHROPIC_API_KEY", VALUE)
    reply(_an_message([{"type": "text", "text": "ok"}]))
    assert cli(["env", "test", "fake"]) == 0
    assert json.loads(capsys.readouterr().out)["reply"] == "ok"


def test_nothing_imports_pydantic_ai_and_models_py_is_stdlib_only():
    for p in SRC.rglob("*.py"):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            names = ([a.name for a in n.names] if isinstance(n, ast.Import)
                     else [n.module or ""] if isinstance(n, ast.ImportFrom) else [])
            assert not any(x.split(".")[0] == "pydantic_ai" for x in names), p
    tree = ast.parse((SRC / "machine" / "models.py").read_text(encoding="utf-8"))
    mods = {(a.name if isinstance(n, ast.Import) else n.module or "").split(".")[0]
            for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    assert mods <= {"__future__", "json", "time", "urllib", "dataclasses", "hydra"}

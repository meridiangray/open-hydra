"""CK1 phase 1: the chat's models and methods (chatconf.py), keys (secrets.py), Clear (chatstore.close), the routes
/chat/options, /chat/clear, /settings/key and `hydra-ctl env`. No real credential is touched: the keystore calls are faked."""
import json
import threading
import urllib.error
import urllib.request

import pytest

from hydra.machine import chatconf, chatstore, secrets
from hydra.cli import main as cli
from hydra.wiki import site
from tests.test_wiki import dynasty  # noqa: F401

VALUE = "sk-test-VALUE-0123456789"


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setenv("HYDRA_CONFIG_DIR", str(tmp_path / "cfg"))
    for n in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(n, raising=False)
    return tmp_path / "cfg"


@pytest.fixture
def store(monkeypatch):
    """A fake Credential Manager, as if on Windows."""
    kept = {}
    monkeypatch.setattr(secrets, "_win", lambda: True)
    monkeypatch.setattr(secrets, "_cred_read", lambda t: kept.get(t))
    monkeypatch.setattr(secrets, "_cred_write", lambda t, v: kept.__setitem__(t, v))
    monkeypatch.setattr(secrets, "_cred_delete", lambda t: kept.pop(t, None) is not None)
    return kept


def test_defaults_when_no_file(cfg):
    ms = {m["id"]: m for m in chatconf.models()}
    assert list(ms) == ["builtin", "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "gemini", "openai", "local"]
    assert ms["claude-sonnet-5-5"]["model"] == "claude-sonnet-5-5" and ms["claude-sonnet-5-5"]["key"] == "ANTHROPIC_API_KEY"
    assert ms["gemini"]["provider"] == "google" and ms["gemini"]["model"] == "" and ms["gemini"]["key"] == "GEMINI_API_KEY"
    assert ms["local"]["endpoint"] == "http://127.0.0.1:11434/v1" and ms["local"]["key"] == ""
    me = {m["id"]: m for m in chatconf.methods()}
    assert list(me) == ["guided", "ask", "enrich", "review", "ingest"]
    assert not me["guided"]["needs_model"] and me["ask"]["needs_model"] and "details" in me["ask"]["tools"] and me["ask"]["authorized"] == []
    assert me["enrich"]["workflow"] == "enrich" and me["review"]["workflow"] == "review" and me["ingest"]["workflow"].endswith("WORKFLOW.md")
    assert not (cfg / "chat").exists()                       # reading writes nothing
    assert chatconf.key_names() == ["ANTHROPIC_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY"]


def test_files_override_defaults(cfg):
    (cfg / "chat").mkdir(parents=True)
    (cfg / "chat" / "models.yaml").write_text("- {id: mine, label: Mine, provider: anthropic, model: m1, key: MY_KEY}\n- {id: builtin, label: Plain}\n", encoding="utf-8")
    (cfg / "chat" / "methods.yaml").write_text("- {id: ask, label: Q, needs_model: true, tools: [details]}\n", encoding="utf-8")
    ms = chatconf.models()
    assert [m["id"] for m in ms] == ["mine", "builtin"] and ms[1]["label"] == "Plain" and ms[1]["provider"] == "builtin"
    assert chatconf.key_names() == ["MY_KEY"]
    assert [m["id"] for m in chatconf.methods()] == ["ask"] and chatconf.methods()[0]["tools"] == ["details"]
    (cfg / "chat" / "models.yaml").write_text(": : not yaml [", encoding="utf-8")
    assert len(chatconf.models()) == 7                       # a broken file falls back to the defaults


def test_secrets_backend_and_env(cfg, store, monkeypatch):
    assert not secrets.has("ANTHROPIC_API_KEY") and secrets.get("ANTHROPIC_API_KEY") is None
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
    assert secrets.get("ANTHROPIC_API_KEY") == "from-env"
    secrets.set("ANTHROPIC_API_KEY", f" {VALUE} ")
    assert store == {"Hydra:ANTHROPIC_API_KEY": VALUE} and secrets.get("ANTHROPIC_API_KEY") == VALUE      # the keystore wins
    assert secrets.unset("ANTHROPIC_API_KEY") and secrets.get("ANTHROPIC_API_KEY") == "from-env"
    for bad in ("", "a b", "../x"):
        with pytest.raises(secrets.SecretsError):
            secrets.set(bad, "v")
    with pytest.raises(secrets.SecretsError):
        secrets.set("GEMINI_API_KEY", "  ")


def test_non_windows_is_env_only(cfg, monkeypatch):
    monkeypatch.setattr(secrets, "_win", lambda: False)
    monkeypatch.setenv("GEMINI_API_KEY", "e")
    assert secrets.get("GEMINI_API_KEY") == "e"
    with pytest.raises(secrets.SecretsError):
        secrets.set("GEMINI_API_KEY", VALUE)
    with pytest.raises(secrets.SecretsError):
        secrets.unset("GEMINI_API_KEY")


def test_options_never_carry_a_value(cfg, store):
    secrets.set("ANTHROPIC_API_KEY", VALUE)
    o = chatconf.options()
    assert VALUE not in json.dumps(o)
    by = {m["id"]: m for m in o["models"]}
    assert by["builtin"]["available"] and not by["claude-opus-5-5"]["available"] and by["claude-opus-5-5"]["why"] == "No connector yet"
    assert by["gemini"]["why"] == "Needs a key: GEMINI_API_KEY"
    assert [(m["id"], m["available"]) for m in o["methods"]] == [("guided", True), ("ask", False), ("enrich", False), ("review", False), ("ingest", False)]


def test_clear_ends_the_session_and_keeps_the_file(tmp_path, cfg):
    root = tmp_path / "arch"
    root.mkdir()
    first = chatstore.append(root, "abc", {"who": "me", "text": "About"})
    assert chatstore.close(root, "abc") == first and chatstore.current(root, "abc") == (None, [])
    assert chatstore.close(root, "abc") is None
    second = chatstore.append(root, "abc", {"who": "me", "text": "Again"})
    assert second != first and chatstore.current(root, "abc")[0] == second and len(chatstore.current(root, "abc")[1]) == 1
    assert (chatstore.folder(root) / f"{first}.jsonl").read_text(encoding="utf-8").count("\n") == 1


def _serve(root):
    httpd, w = site.serve(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(method, path, data=None, headers=None):
        req = urllib.request.Request(base + path, json.dumps(data).encode() if data is not None else None, headers or {}, method=method)
        try:
            r = urllib.request.urlopen(req)
            return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
    return httpd, base, call


def test_routes(tmp_path, cfg, store):
    root = dynasty(tmp_path)
    httpd, base, call = _serve(root)
    ok = {"Content-Type": "application/json", "X-Hydra-Review": "1", "Origin": base}
    without = lambda k: {a: b for a, b in ok.items() if a != k}
    try:
        code, o = call("GET", "/chat/options")
        assert code == 200 and o["models"][0]["id"] == "builtin"
        # Clear
        assert call("POST", "/chat/log", {"b": "", "who": "me", "text": "Help"}, ok)[0] == 200
        sid = call("GET", "/chat/log?b=")[1]["sid"]
        assert sid and call("POST", "/chat/clear", {"b": ""}, ok)[1] == {"closed": sid}
        got = call("GET", "/chat/log?b=")[1]
        assert got["msgs"] == [] and got["sid"] is None
        assert call("POST", "/chat/clear", {"b": ""}, without("X-Hydra-Review"))[0] == 403
        # the key: set, seen as present, never echoed
        assert call("POST", "/settings/key", {"name": "ANTHROPIC_API_KEY", "value": VALUE}, ok)[1] == {"name": "ANTHROPIC_API_KEY", "present": True}
        page = urllib.request.urlopen(base + "/settings").read().decode()
        assert "Connections" in page and "ANTHROPIC_API_KEY" in page and VALUE not in page and ">Set<" in page
        assert VALUE not in json.dumps(call("GET", "/chat/options")[1])
        assert call("POST", "/settings/key", {"name": "ANTHROPIC_API_KEY", "remove": True}, ok)[1]["present"] is False
        # refused: a foreign or missing origin, a missing header, a name no model uses
        for h in ({**ok, "Origin": "http://evil.example"}, without("Origin"), without("X-Hydra-Review")):
            assert call("POST", "/settings/key", {"name": "ANTHROPIC_API_KEY", "value": VALUE}, h)[0] == 403
        assert call("POST", "/settings/key", {"name": "PATH", "value": VALUE}, ok)[0] == 400
        assert call("POST", "/settings/key", {"name": "ANTHROPIC_API_KEY", "value": VALUE}, {**without("Origin"), "Referer": base + "/settings"})[0] == 200
        assert store == {"Hydra:ANTHROPIC_API_KEY": VALUE}
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_cli_env(cfg, store, monkeypatch, capsys):
    monkeypatch.setattr("getpass.getpass", lambda prompt="": VALUE)
    assert cli(["env", "list"]) == 0
    assert capsys.readouterr().out.split() == ["ANTHROPIC_API_KEY", "not", "set", "GEMINI_API_KEY", "not", "set", "OPENAI_API_KEY", "not", "set"]
    assert cli(["env", "set", "ANTHROPIC_API_KEY"]) == 0
    out = capsys.readouterr().out
    assert VALUE not in out and store["Hydra:ANTHROPIC_API_KEY"] == VALUE
    assert cli(["env", "list"]) == 0
    listed = capsys.readouterr().out
    assert VALUE not in listed and "ANTHROPIC_API_KEY  set" in listed
    with pytest.raises(SystemExit):
        cli(["env", "set", "PATH"])
    assert cli(["env", "unset", "ANTHROPIC_API_KEY"]) == 0 and not store

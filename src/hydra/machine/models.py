"""models.py — talk to a chat model row (chatconf), standard library only (plan model-providers §3).

    build(row)                  the row resolved to a Model (format, url, model id, key), or None for builtin; a row may be given by id
    chat(row, messages, ...)    one reply -> Reply(text, tool_calls, usage, stop)
    stream(row, messages, ...)  the same, as events: {"text": chunk} ..., then {"reply": Reply}
    test(row)                   one tiny call for the Settings "Test" button: {"ok": True, "reply", "ms"} or {"ok": False, "error"}
    ModelError                  a plain refusal or failure; its text never holds a key or a provider's own message

Two wire formats, no others. Every provider that speaks OpenAI's chat-completions (OpenAI, Gemini's compatible endpoint,
Ollama, LM Studio, OpenRouter, Groq, Mistral, DeepSeek, xAI ...) goes through one: a provider is a chatconf row (endpoint +
the NAME of its key), no code. Claude goes through Anthropic's native Messages format, since the compatible endpoint loses
its features. Messages are {"role": "user"|"assistant", "content": str}; an assistant message may carry "tool_calls"
[{id, name, args}] and its answers are {"role": "tool", "id", "content"}. Tools are {name, description, parameters (a JSON
schema)}. Tokens: no cap is sent to an OpenAI-style endpoint; Anthropic requires one, so it gets ANTHROPIC_MAX_TOKENS.
A 429 or 5xx is retried with backoff (retry-after honoured). The key is read from `secrets` each call and goes into one
header; it is not logged, not in a repr, not in an error. A call goes out only when the person asks for it.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from urllib.parse import urlparse

from hydra.machine import chatconf, secrets

TEST_PROMPT = "Reply with the single word: ok"
ANTHROPIC_MAX_TOKENS = 32000          # required by the format; the largest output of the Claude models in chatconf's rows
ANTHROPIC_VERSION = "2023-06-01"
TIMEOUT = 300                         # seconds without a byte
RETRIES = 3
RETRY_STATUS = (429, 500, 502, 503, 504, 529)
_SAID = {401: "The key was refused.", 403: "The key was refused.", 402: "The quota is used up.",
         404: "No such model or endpoint at this provider.", 429: "Too many requests; try again later."}
_sleep = time.sleep


class ModelError(RuntimeError):
    pass


@dataclass
class Model:
    fmt: str                          # "openai" | "anthropic"
    url: str
    model: str
    key: str | None = field(default=None, repr=False)


@dataclass
class Reply:
    text: str = ""
    tool_calls: list = field(default_factory=list)      # [{id, name, args}]
    usage: dict = field(default_factory=lambda: {"input": 0, "output": 0})
    stop: str = ""                                      # end | tool | length | the provider's own word


def row(model_id: str) -> dict:
    for m in chatconf.models():
        if m["id"] == model_id:
            return m
    raise ModelError(f"No model {model_id}.")


def _key(r: dict, required: bool) -> str | None:
    name = r.get("key") or ""
    if not name:
        if required:
            raise ModelError("Needs a key name.")
        return None
    try:
        value = secrets.get(name)
    except secrets.SecretsError as e:
        raise ModelError(str(e)) from None
    if not value:
        raise ModelError(f"Needs a key: {name}")
    return value


def build(r: dict | str) -> Model | None:
    r = row(r) if isinstance(r, str) else r
    provider = r.get("provider")
    if provider == "builtin":
        return None
    if provider not in chatconf.PROVIDERS:
        raise ModelError(f"Unknown provider: {provider}")
    if not r.get("model"):
        raise ModelError("Needs a model id.")
    hosted = provider in chatconf.HOSTED
    key = _key(r, hosted)
    base = r.get("endpoint") or chatconf.HOSTED.get(provider) or (chatconf.LOCAL_ENDPOINT if provider == "local" else "")
    if not base:
        raise ModelError("Needs an endpoint.")
    p = urlparse(base)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise ModelError("The endpoint is not an http or https address.")
    fmt = "anthropic" if provider == "anthropic" else "openai"
    return Model(fmt, base.rstrip("/") + ("/messages" if fmt == "anthropic" else "/chat/completions"), r["model"], key)


# --- the wire -------------------------------------------------------------------------------------------------------
def _open(req, timeout):
    return urllib.request.urlopen(req, timeout=timeout)


def _post(m: Model, body: dict, timeout: float, retries: int):
    """The open response, after retrying 429 / 5xx; a ModelError otherwise."""
    headers = {"Content-Type": "application/json", "User-Agent": "hydra"}
    if m.fmt == "anthropic":
        headers.update({"x-api-key": m.key or "", "anthropic-version": ANTHROPIC_VERSION})
    elif m.key:
        headers["Authorization"] = "Bearer " + m.key
    data = json.dumps(body).encode("utf-8")
    for attempt in range(retries + 1):
        try:
            return _open(urllib.request.Request(m.url, data=data, headers=headers, method="POST"), timeout)
        except urllib.error.HTTPError as e:
            status, wait = e.code, e.headers.get("retry-after") if e.headers else None
            e.close()
            if status in RETRY_STATUS and attempt < retries:
                try:
                    delay = min(float(wait), 60.0)
                except (TypeError, ValueError):
                    delay = float(2 ** attempt)
                _sleep(delay)
                continue
            raise ModelError(_SAID.get(status) or (f"The provider failed ({status})." if status >= 500
                                                   else f"The provider refused the request ({status}).")) from None
        except TimeoutError:
            raise ModelError("No answer in time.") from None
        except (urllib.error.URLError, OSError):
            raise ModelError("Could not reach the provider.") from None
    raise ModelError("Could not reach the provider.")                  # unreachable: the last attempt raises


def _body(m: Model, messages, system, tools, max_tokens, stream) -> dict:
    if m.fmt == "anthropic":
        msgs = []
        for x in messages:
            if x["role"] == "tool":
                block, role = {"type": "tool_result", "tool_use_id": x["id"], "content": x["content"]}, "user"
                if msgs and msgs[-1]["role"] == "user" and isinstance(msgs[-1]["content"], list) \
                        and msgs[-1]["content"][0]["type"] == "tool_result":
                    msgs[-1]["content"].append(block)
                    continue
                msgs.append({"role": role, "content": [block]})
            elif x.get("tool_calls"):
                blocks = ([{"type": "text", "text": x["content"]}] if x.get("content") else []) + \
                         [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c.get("args") or {}} for c in x["tool_calls"]]
                msgs.append({"role": "assistant", "content": blocks})
            else:
                msgs.append({"role": x["role"], "content": x["content"]})
        body = {"model": m.model, "messages": msgs, "max_tokens": max_tokens or ANTHROPIC_MAX_TOKENS}
        if system:
            body["system"] = system
        if tools:
            body["tools"] = [{"name": t["name"], "description": t.get("description", ""),
                              "input_schema": t.get("parameters") or {"type": "object", "properties": {}}} for t in tools]
    else:
        msgs = [{"role": "system", "content": system}] if system else []
        for x in messages:
            if x["role"] == "tool":
                msgs.append({"role": "tool", "tool_call_id": x["id"], "content": x["content"]})
            elif x.get("tool_calls"):
                msgs.append({"role": "assistant", "content": x.get("content") or None,
                             "tool_calls": [{"id": c["id"], "type": "function",
                                             "function": {"name": c["name"], "arguments": json.dumps(c.get("args") or {})}}
                                            for c in x["tool_calls"]]})
            else:
                msgs.append({"role": x["role"], "content": x["content"]})
        body = {"model": m.model, "messages": msgs}
        if max_tokens:
            body["max_tokens"] = max_tokens
        if tools:
            body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                               "parameters": t.get("parameters") or {"type": "object", "properties": {}}}}
                             for t in tools]
    if stream:
        body["stream"] = True
        if m.fmt == "openai":
            body["stream_options"] = {"include_usage": True}
    return body


def _args(raw) -> dict:
    try:
        got = json.loads(raw) if isinstance(raw, str) and raw.strip() else (raw or {})
    except ValueError:
        return {"_invalid": raw}
    return got if isinstance(got, dict) else {"_invalid": raw}


_STOP = {"stop": "end", "end_turn": "end", "stop_sequence": "end", "tool_calls": "tool", "tool_use": "tool",
         "length": "length", "max_tokens": "length"}


def _reply(m: Model, d: dict) -> Reply:
    out = Reply()
    if m.fmt == "anthropic":
        for b in d.get("content") or []:
            if b.get("type") == "text":
                out.text += b.get("text", "")
            elif b.get("type") == "tool_use":
                out.tool_calls.append({"id": b["id"], "name": b["name"], "args": b.get("input") or {}})
        u, stop = d.get("usage") or {}, d.get("stop_reason") or ""
        out.usage = {"input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0)}
    else:
        ch = (d.get("choices") or [{}])[0]
        msg = ch.get("message") or {}
        out.text = msg.get("content") or ""
        for c in msg.get("tool_calls") or []:
            f = c.get("function") or {}
            out.tool_calls.append({"id": c.get("id", ""), "name": f.get("name", ""), "args": _args(f.get("arguments"))})
        u, stop = d.get("usage") or {}, ch.get("finish_reason") or ""
        out.usage = {"input": u.get("prompt_tokens", 0), "output": u.get("completion_tokens", 0)}
    out.stop = _STOP.get(stop, stop)
    return out


def _resolve(r) -> Model:
    m = build(r)
    if m is None:
        raise ModelError("Built-in calls no provider.")
    return m


def chat(r, messages: list[dict], *, system: str | None = None, tools: list[dict] | None = None,
         max_tokens: int | None = None, timeout: float = TIMEOUT, retries: int = RETRIES) -> Reply:
    m = _resolve(r)
    with _post(m, _body(m, messages, system, tools, max_tokens, False), timeout, retries) as resp:
        try:
            d = json.loads(resp.read().decode("utf-8"))
        except TimeoutError:
            raise ModelError("No answer in time.") from None
        except (OSError, ValueError):
            raise ModelError("The provider's answer was not understood.") from None
    if not isinstance(d, dict):
        raise ModelError("The provider's answer was not understood.")
    return _reply(m, d)


def stream(r, messages: list[dict], *, system: str | None = None, tools: list[dict] | None = None,
           max_tokens: int | None = None, timeout: float = TIMEOUT, retries: int = RETRIES):
    """Yield {"text": chunk} as it arrives, then {"reply": Reply} with the whole text, tool calls, usage and stop."""
    m = _resolve(r)
    out, calls = Reply(), {}                                   # calls: index -> {id, name, raw}
    with _post(m, _body(m, messages, system, tools, max_tokens, True), timeout, retries) as resp:
        try:
            for line in resp:
                line = line.decode("utf-8", "replace").strip()
                if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                    continue
                try:
                    d = json.loads(line[5:])
                except ValueError:
                    continue
                chunk = _event(m, d, out, calls)
                if chunk:
                    out.text += chunk
                    yield {"text": chunk}
        except TimeoutError:
            raise ModelError("No answer in time.") from None
        except OSError:
            raise ModelError("The connection broke.") from None
    out.tool_calls = [{"id": c["id"], "name": c["name"], "args": _args(c["raw"])} for _, c in sorted(calls.items())]
    out.stop = _STOP.get(out.stop, out.stop)
    yield {"reply": out}


def _event(m: Model, d: dict, out: Reply, calls: dict) -> str:
    """Fold one stream event into `out` / `calls`; -> the text it carried."""
    if m.fmt == "anthropic":
        t = d.get("type")
        if t == "message_start":
            out.usage["input"] = ((d.get("message") or {}).get("usage") or {}).get("input_tokens", 0)
        elif t == "content_block_start" and (d.get("content_block") or {}).get("type") == "tool_use":
            b = d["content_block"]
            calls[d["index"]] = {"id": b["id"], "name": b["name"], "raw": ""}
        elif t == "content_block_delta":
            x = d.get("delta") or {}
            if x.get("type") == "text_delta":
                return x.get("text", "")
            if x.get("type") == "input_json_delta" and d.get("index") in calls:
                calls[d["index"]]["raw"] += x.get("partial_json", "")
        elif t == "message_delta":
            out.stop = (d.get("delta") or {}).get("stop_reason") or out.stop
            out.usage["output"] = (d.get("usage") or {}).get("output_tokens", out.usage["output"])
        elif t == "error":
            raise ModelError("The provider failed mid-answer.")
        return ""
    if d.get("usage"):
        out.usage = {"input": d["usage"].get("prompt_tokens", 0), "output": d["usage"].get("completion_tokens", 0)}
    ch = (d.get("choices") or [{}])[0]
    out.stop = ch.get("finish_reason") or out.stop
    delta = ch.get("delta") or {}
    for c in delta.get("tool_calls") or []:
        slot = calls.setdefault(c.get("index", 0), {"id": "", "name": "", "raw": ""})
        f = c.get("function") or {}
        slot["id"] = c.get("id") or slot["id"]
        slot["name"] += f.get("name") or ""
        slot["raw"] += f.get("arguments") or ""
    return delta.get("content") or ""


# --- the Settings Test ------------------------------------------------------------------------------------------------
def _scrub(text: str, r: dict) -> str:
    """A reply never carries the key back (an endpoint could echo the request)."""
    try:
        value = secrets.get(r["key"]) if r.get("key") else None
    except secrets.SecretsError:
        value = None
    return text.replace(value, "[key]") if value else text


def test(r: dict | str) -> dict:
    """One tiny call to the row's model; only on the person's click. Never raises."""
    t = time.monotonic()
    try:
        r = row(r) if isinstance(r, str) else r
        if build(r) is None:
            return {"ok": True, "reply": "", "ms": 0}
        got = chat(r, [{"role": "user", "content": TEST_PROMPT}], timeout=30, retries=1)
    except ModelError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "reply": _scrub(got.text, r)[:200], "ms": int((time.monotonic() - t) * 1000)}

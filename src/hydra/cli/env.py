"""env: the API keys this machine keeps for the chat's models (CK1). A value is never printed.

    hydra-ctl env list          each key name a model uses, and whether it is set
    hydra-ctl env set NAME      read the value (hidden) and keep it in Windows Credential Manager
    hydra-ctl env unset NAME    remove it from Credential Manager (an environment variable of that name stays)
    hydra-ctl env test ID       one tiny call to model ID (a network call, only when asked): JSON {ok, reply | error}

NAME is one a model in <config dir>/chat/models.yaml uses (ANTHROPIC_API_KEY, GEMINI_API_KEY, OPENAI_API_KEY by default)."""
from __future__ import annotations

import argparse
import getpass
import json

from hydra.machine import chatconf, models, secrets


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="hydra-ctl env", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("set").add_argument("name")
    sub.add_parser("unset").add_argument("name")
    sub.add_parser("test").add_argument("id")
    a = ap.parse_args(argv)
    if a.cmd == "test":
        got = models.test(a.id)
        print(json.dumps(got, ensure_ascii=False))
        return 0 if got["ok"] else 1
    if a.cmd == "list":
        names = chatconf.key_names()
        width = max([len(n) for n in names] or [0])
        for n in names:
            print(f"{n:<{width}}  {'set' if secrets.has(n) else 'not set'}")
        return 0
    if a.name not in chatconf.key_names():
        raise SystemExit(f"hydra: no model uses {a.name}. Names: {', '.join(chatconf.key_names()) or 'none'}")
    try:
        if a.cmd == "set":
            secrets.set(a.name, getpass.getpass(f"{a.name}: "))
            print(f"{a.name} set")
        else:
            print(f"{a.name} " + ("removed" if secrets.unset(a.name) else "was not stored"))
    except secrets.SecretsError as exc:
        raise SystemExit(f"hydra: {exc}") from None
    return 0

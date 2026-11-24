"""guide: read Hydra's workflow, modeling, and view guides from the terminal.

    hydra-ctl guide                         list all topics and their sections
    hydra-ctl guide <topic>                 print a full guide topic
    hydra-ctl guide <topic> --section S     print one section of a topic
    hydra-ctl guide ... --format json       machine-readable output
"""
from __future__ import annotations

import argparse
import json

from hydra import __version__
from hydra.agents import guides
from hydra.cli import style


def main(argv: list[str] | None = None, say=print) -> int:
    ap = argparse.ArgumentParser(prog="hydra-ctl guide",
                                 description="Guides and checklists for Hydra workflows and views.")
    ap.add_argument("topic", nargs="?", help="guide topic (omit to list all topics)")
    ap.add_argument("--section", "-s", help="only one ## section (code, number, or heading text)")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    a = ap.parse_args(argv)
    try:
        if not a.topic:
            items = guides.list_guides()
            if a.format == "json":
                say(json.dumps({"hydra_version": __version__, "guides": items}, indent=1, ensure_ascii=False))
                return 0
            w = max([len(g["topic"]) for g in items] + [10])
            say(style.name("guides") + style.aside(f"  hydra {__version__}"))
            for g in items:
                t = f"{g['topic']:<{w}}"
                say(f"  {style.accent(t)}   {g['summary']}")
            say("")
            say(style.aside("Read one with: hydra-ctl guide <topic> [--section <name>]"))
            return 0
        got = guides.read_guide(a.topic, a.section)
    except guides.GuideError as e:
        raise SystemExit(f"hydra: {e}") from None
    if a.format == "json":
        say(json.dumps({"hydra_version": __version__, **got}, indent=1, ensure_ascii=False))
        return 0
    say(got["content"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

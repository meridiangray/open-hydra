"""view: inspect view config, set per-collection view toggles, and run per-view checks.

    hydra-ctl view config [<dir>] [--collection C] [--format text|json]
    hydra-ctl view check  [<dir>] <view> [--collection C] [--format text|json]
    hydra-ctl view set    [<dir>] <collection> <view=on|off,...> [--confirm] [--format text|json]
"""
from __future__ import annotations

import argparse
import json

from hydra.archive import resources
from hydra.build.run import open_archive
from hydra.cli import style
from hydra.wiki.views import viewcheck

SUBS = ("config", "check", "set")


def main(argv: list[str] | None = None, say=print) -> int:
    args = list(argv or [])
    if not args or args[0] in ("-h", "--help"):
        say(__doc__.strip())
        return 0
    sub, rest = args[0], args[1:]
    if sub not in SUBS:
        raise SystemExit(f"hydra: unknown view subcommand '{sub}' (one of: {', '.join(SUBS)})")
    lead = rest.pop(0) if rest and resources.names_archive(rest[0]) else None
    root = open_archive(lead, read_only=sub in ("config", "check"))
    try:
        if sub == "config":
            ap = argparse.ArgumentParser(prog="hydra-ctl view config")
            ap.add_argument("--collection")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = viewcheck.view_config(root, a.collection)
            if a.format == "json":
                say(json.dumps(out, indent=1, ensure_ascii=False))
                return 0
            say(f"radial: {out['radial']}")
            say(f"map:    {out['map']}")
            say(f"panel:  {len(out['panel'])} tabs")
            return 0

        if sub == "check":
            ap = argparse.ArgumentParser(prog="hydra-ctl view check")
            ap.add_argument("view", choices=viewcheck.VIEWS)
            ap.add_argument("--collection")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = viewcheck.check_view(root, a.view, a.collection)
            if a.format == "json":
                say(json.dumps(out, indent=1, ensure_ascii=False))
                return 0
            if not out["findings"]:
                say(f"{a.view}: nothing missing ({out['pages_checked']} pages)")
                return 0
            for f in out["findings"]:
                say(f"{f['level']:7} {f['count']:5}  {f['what']}")
                for x in f["examples"][:3]:
                    say(style.aside(f"               {x}"))
                say(f"               do: {f['do']}")
            return 0

        ap = argparse.ArgumentParser(prog="hydra-ctl view set")
        ap.add_argument("collection")
        ap.add_argument("toggles", help="comma list: org=on,map=on,radial=off")
        ap.add_argument("--confirm", action="store_true")
        ap.add_argument("--format", choices=("text", "json"), default="text")
        a = ap.parse_args(rest)
        parsed: dict[str, bool] = {}
        for part in (x.strip() for x in a.toggles.split(",") if x.strip()):
            if "=" not in part:
                raise SystemExit(f"hydra: write view toggle as name=on|off (got {part!r})")
            k, v = part.split("=", 1)
            val = v.strip().lower()
            if val in ("on", "true", "yes", "1"):
                parsed[k.strip()] = True
            elif val in ("off", "false", "no", "0"):
                parsed[k.strip()] = False
            else:
                raise SystemExit(f"hydra: view value must be on/off or true/false (got {v!r})")
        out = viewcheck.set_collection_views(root, a.collection, parsed, confirm=a.confirm)
        if a.format == "json":
            say(json.dumps(out, indent=1, ensure_ascii=False))
            return 0
        say(f"{'Set' if a.confirm else 'Preview'} {a.collection} views -> {out['to']}")
        if not a.confirm:
            say("Pass --confirm to write hydra.yaml.")
        return 0
    except viewcheck.ViewError as e:
        raise SystemExit(f"hydra: {e}") from None


if __name__ == "__main__":
    raise SystemExit(main())

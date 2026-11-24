"""task: manage versioned workflow tasks, checklists, sign-offs, and round-trip claims.

    hydra-ctl task workflows [--format text|json]
    hydra-ctl task list     [<dir>] [--status S] [--workflow W] [--collection C] [--format text|json]
    hydra-ctl task new      [<dir>] --title T [--workflow W ...] [--context NAME] [--collection C] [--views v1,v2] [--subjects s1,s2] [--confirm]
    hydra-ctl task context  [<dir>] <id> <name> --reason R [--confirm]
    hydra-ctl task checkout [<dir>] <id> [--holder H] [--force] [--model M] [--client C]
    hydra-ctl task show     [<dir>] [<id>] [--format text|json]
    hydra-ctl task step     [<dir>] [<id>] <step> [--done|--blocked|--skip|--open] [--result R] [--claim C] [--evidence e1,e2] [--subject S] [--exit KIND:VALUE]
    hydra-ctl task add      [<dir>] [<id>] (--subject S | --code C --step TEXT [--block B])
    hydra-ctl task verify   [<dir>] [<id>] [--format text|json]
    hydra-ctl task release  [<dir>] [<id>] [--holder H] [--force]
    hydra-ctl task close    [<dir>] [<id>] [--blocked] [--summary S] [--holder H] [--force]
    hydra-ctl task status   [<dir>] [--format text|json]
    hydra-ctl task log      [<dir>] [<id>] [--follow] [-n N]
    hydra-ctl task unlock   [<dir>] <id> --reason R
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from hydra.agents import tasks, workflows
from hydra.archive import resources
from hydra.build.run import open_archive
from hydra.cli import style

SUBS = ("workflows", "list", "new", "context", "checkout", "show", "step", "add", "verify", "release", "close", "status", "log", "unlock")


def _check_view():
    """The wiki's view check, handed to the task functions that run a step's `verify:` hook (tasks.py takes it from
    its front ends: it may not import the wiki)."""
    from hydra.wiki.views import viewcheck  # lazy: startup
    return viewcheck.check_view


def _resolve_id(root: Path, given: str | None) -> str:
    if given:
        return given
    tid = tasks.active_task_id(root)
    if not tid:
        raise SystemExit("hydra: give a task id (or have exactly one task checked out)")
    return tid


def _idle(t: dict) -> str:
    if t.get("stale"):
        return f", stale, idle {t.get('idle')}"
    return f", idle {t['idle']}" if t.get("idle") else ""


def _print_json(obj, say) -> int:
    say(json.dumps(obj, indent=1, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None, say=print) -> int:
    args = list(argv or [])
    if not args or args[0] in ("-h", "--help"):
        say(__doc__.strip())
        return 0
    sub, rest = args[0], args[1:]
    if sub not in SUBS:
        raise SystemExit(f"hydra: unknown task subcommand '{sub}' (one of: {', '.join(SUBS)})")
    if sub == "workflows":
        ap = argparse.ArgumentParser(prog="hydra-ctl task workflows")
        ap.add_argument("dir", nargs="?")
        ap.add_argument("--format", choices=("text", "json"), default="text")
        a = ap.parse_args(rest)
        root = open_archive(a.dir, read_only=True) if a.dir and resources.names_archive(a.dir) else None
        items = workflows.list_workflows(root)
        if a.format == "json":
            return _print_json({"workflows": items}, say)
        w = max([len(x["name"]) for x in items] + [8])
        for x in items:
            n = f"{x['name']:<{w}}"
            say(f"  {style.name(n)}   {x['steps']:2} steps   {x['use_when']}")
        return 0

    lead = rest.pop(0) if rest and resources.names_archive(rest[0]) else None
    read_only = sub in ("list", "show", "verify", "status", "log")
    root = open_archive(lead, read_only=read_only)
    try:
        if sub == "list":
            ap = argparse.ArgumentParser(prog="hydra-ctl task list")
            ap.add_argument("--status", choices=tasks.STATUSES)
            ap.add_argument("--workflow")
            ap.add_argument("--collection")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            items = tasks.list_tasks(root, status=a.status, workflow=a.workflow, collection=a.collection)
            if a.format == "json":
                return _print_json({"tasks": items}, say)
            if not items:
                say("no tasks")
                return 0
            for t in items:
                holder = f" ({t['holder']}{_idle(t)})" if t.get("holder") else ""
                say(f"  {style.name(t['id'])}  [{t['status']}{holder}]  {t['done']}/{t['total']}  "
                    f"{t['workflow']}  {t['title']}")
            return 0

        if sub == "new":
            ap = argparse.ArgumentParser(prog="hydra-ctl task new")
            ap.add_argument("--title", required=True)
            ap.add_argument("--workflow", action="append", help="repeat for a route: each workflow follows the last")
            ap.add_argument("--context", help="the brief the task runs under")
            ap.add_argument("--collection")
            ap.add_argument("--views", help="comma list of views (org,links,radial,map,timeline,panel)")
            ap.add_argument("--subjects", help="comma list of initial subject names")
            ap.add_argument("--confirm", action="store_true")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            views = [v.strip() for v in a.views.split(",") if v.strip()] if a.views is not None else None
            subjects = [s.strip() for s in a.subjects.split(",") if s.strip()] if a.subjects else None
            wf = (a.workflow[0] if len(a.workflow) == 1 else a.workflow) if a.workflow else None
            out = tasks.create_task(root, a.title, wf, a.collection, views, subjects, confirm=a.confirm, context=a.context)
            if a.format == "json":
                return _print_json(out, say)
            say(f"{'Created' if out['written'] else 'Preview'} {out['id']}: {out['title']} ({out['steps']} steps)")
            if not out["written"]:
                say("Pass --confirm to write the task.")
            return 0

        if sub == "context":
            ap = argparse.ArgumentParser(prog="hydra-ctl task context")
            ap.add_argument("id")
            ap.add_argument("name")
            ap.add_argument("--reason", required=True)
            ap.add_argument("--confirm", action="store_true")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = tasks.set_context(root, a.id, a.name, a.reason, confirm=a.confirm)
            if a.format == "json":
                return _print_json(out, say)
            if out.get("written") is False:
                say(f"Preview {out['id']}: context {out['context']['name']} ({out['context']['title']})")
                say("Pass --confirm to set it.")
            else:
                say(f"Set {out['id']} context: {out['context']}")
            return 0

        if sub == "checkout":
            ap = argparse.ArgumentParser(prog="hydra-ctl task checkout")
            ap.add_argument("id")
            ap.add_argument("--holder", help="default: cli and 4 hex digits, or $HYDRA_HOLDER")
            ap.add_argument("--force", action="store_true")
            ap.add_argument("--reason", default="", help="why a live lock is taken (logged)")
            ap.add_argument("--model", help="the agent's model name, kept on the task")
            ap.add_argument("--client", help="the agent's client name, kept on the task")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = tasks.checkout_task(root, a.id, holder=a.holder, force=a.force, reason=a.reason,
                                      model=a.model, client=a.client)
            if a.format == "json":
                return _print_json(out, say)
            say(f"Checked out {out['id']} ({out['holder']}): {out['counts']['done']}/{out['counts']['total']} done")
            if out.get("needs_context"):
                say("No context: " + out["needs_context"]["do"])
            if out.get("next_step"):
                say(f"Next: {out['next_step']['code']} {out['next_step']['text']}")
            return 0

        if sub == "show":
            ap = argparse.ArgumentParser(prog="hydra-ctl task show")
            ap.add_argument("id", nargs="?")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = tasks.get_task(root, _resolve_id(root, a.id))
            if a.format == "json":
                return _print_json(out, say)
            say(f"{out['id']}  [{out['status']}]  {out['title']} ({out['counts']['done']}/{out['counts']['total']})")
            if out.get("holder"):
                say(f"  held by {out['holder']} since {out['since']}{_idle(out)}")
            for s in out["steps"]:
                mark = tasks.STEP_MARKERS.get(s["status"], "[ ]")
                res = f" => {s['result']}" if s.get("result") else ""
                say(f"  {mark} {s['code']} {s['text']}{res}")
            if out["uncited_sources"]:
                say(f"Uncited task sources: {', '.join(out['uncited_sources'])}")
            return 0

        if sub == "step":
            ap = argparse.ArgumentParser(prog="hydra-ctl task step")
            ap.add_argument("args", nargs="+", help="[id] step")
            grp = ap.add_mutually_exclusive_group()
            grp.add_argument("--done", action="store_true")
            grp.add_argument("--blocked", action="store_true")
            grp.add_argument("--skip", action="store_true")
            grp.add_argument("--open", action="store_true")
            ap.add_argument("--result", default="")
            ap.add_argument("--reason", default="")
            ap.add_argument("--claim")
            ap.add_argument("--evidence", help="comma list of supporting record/source/H/snapshot IDs")
            ap.add_argument("--subject")
            ap.add_argument("--holder")
            ap.add_argument("--no-verify", action="store_true")
            ap.add_argument("--exit", help="how the step was left: skip|resume|goto|fail|use:VALUE")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            if len(a.args) == 1:
                tid, step_code = _resolve_id(root, None), a.args[0]
            elif len(a.args) == 2:
                tid, step_code = a.args[0], a.args[1]
            else:
                raise SystemExit("hydra: usage: hydra-ctl task step [<dir>] [<id>] <step> ...")
            st = "blocked" if a.blocked else "skipped" if a.skip else "open" if a.open else "done"
            ev = [x.strip() for x in a.evidence.split(",") if x.strip()] if a.evidence else None
            out = tasks.step_task(root, tid, step_code, status=st, result=a.result, reason=a.reason,
                                  claim=a.claim, evidence=ev, subject=a.subject, holder=a.holder,
                                  verify=not a.no_verify, exit=a.exit, check_view=_check_view())
            if a.format == "json":
                return _print_json(out, say)
            u = out["updated_step"]
            say(f"{out['id']} {u['code']} -> {u['status']}" + (f" ({u['result']})" if u.get("result") else ""))
            return 0

        if sub == "add":
            ap = argparse.ArgumentParser(prog="hydra-ctl task add")
            ap.add_argument("id", nargs="?")
            ap.add_argument("--subject")
            ap.add_argument("--code")
            ap.add_argument("--step")
            ap.add_argument("--block")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = tasks.add_to_task(root, _resolve_id(root, a.id), subject=a.subject, step=a.step,
                                    block=a.block, code=a.code)
            if a.format == "json":
                return _print_json(out, say)
            say(f"Updated {out['id']}: {out['counts']['total']} steps")
            return 0

        if sub == "verify":
            ap = argparse.ArgumentParser(prog="hydra-ctl task verify")
            ap.add_argument("id", nargs="?")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = tasks.verify_task(root, _resolve_id(root, a.id), _check_view())
            if a.format == "json":
                return _print_json(out, say)
            say(f"{out['id']} [{out['status']}]: {out['counts']['done']}/{out['counts']['total']} done, "
                f"{len(out['claims'])} claims, uncited sources: {len(out['sources']['uncited'])}")
            return 0

        if sub == "release":
            ap = argparse.ArgumentParser(prog="hydra-ctl task release")
            ap.add_argument("id", nargs="?")
            ap.add_argument("--holder")
            ap.add_argument("--force", action="store_true")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = tasks.release_task(root, _resolve_id(root, a.id), holder=a.holder, force=a.force)
            if a.format == "json":
                return _print_json(out, say)
            say(f"Released {out['id']} -> {out['status']}")
            return 0

        if sub == "status":
            ap = argparse.ArgumentParser(prog="hydra-ctl task status")
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = tasks.status(root)
            if a.format == "json":
                return _print_json({"archive": str(root), **out}, say)
            say(f"{style.name(Path(root).name)}  ({root})")
            if not out["tasks"]:
                say("  no task is checked out")
            for t in out["tasks"]:
                lease = "stale, idle " + t["idle"] if t["stale"] else "idle " + (t["idle"] or "?")
                say(f"  {style.name(t['id'])}  {t['title']}{'   (this process)' if t['mine'] else ''}")
                say(f"      {t['holder']}  since {t['since']}  {lease}")
                say(f"      {t['done']} done, {t['open']} open, {t['blocked']} blocked"
                    + (f"  next: {t['next_step']}" if t["next_step"] else ""))
            return 0

        if sub == "log":
            ap = argparse.ArgumentParser(prog="hydra-ctl task log")
            ap.add_argument("id", nargs="?")
            ap.add_argument("--follow", "-f", action="store_true")
            ap.add_argument("-n", type=int, default=20)
            a = ap.parse_args(rest)
            tid = _resolve_id(root, a.id)
            _, task = tasks._read(root, tid)
            lines = task["log"]
            for l in lines[-max(1, a.n):]:
                say(l)
            seen = len(lines)
            while a.follow:
                time.sleep(1.0)
                try:
                    lines = tasks._read(root, tid)[1]["log"]
                except tasks.TaskError:
                    break
                for l in lines[seen:]:
                    say(l)
                seen = len(lines)
            return 0

        if sub == "unlock":
            ap = argparse.ArgumentParser(prog="hydra-ctl task unlock")
            ap.add_argument("id")
            ap.add_argument("--reason", required=True)
            ap.add_argument("--format", choices=("text", "json"), default="text")
            a = ap.parse_args(rest)
            out = tasks.unlock_task(root, a.id, a.reason)
            if a.format == "json":
                return _print_json(out, say)
            say(f"Unlocked {out['id']} -> {out['status']}")
            return 0

        ap = argparse.ArgumentParser(prog="hydra-ctl task close")
        ap.add_argument("id", nargs="?")
        ap.add_argument("--blocked", action="store_true")
        ap.add_argument("--summary", default="")
        ap.add_argument("--holder")
        ap.add_argument("--force", action="store_true")
        ap.add_argument("--format", choices=("text", "json"), default="text")
        a = ap.parse_args(rest)
        out = tasks.close_task(root, _resolve_id(root, a.id), status="blocked" if a.blocked else "done",
                               summary=a.summary, holder=a.holder, force=a.force, check_view=_check_view())
        if a.format == "json":
            return _print_json(out, say)
        say(f"Closed {out['id']} [{out['status']}]: {len(out['claims'])} claims")
        return 0
    except (tasks.TaskError, workflows.WorkflowError) as e:
        raise SystemExit(f"hydra: {e}") from None


if __name__ == "__main__":
    raise SystemExit(main())

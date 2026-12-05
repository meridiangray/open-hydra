"""The hydra command line: `hydra-ctl <command> ...` (from a working tree: `python3 -m hydra <command>`).

Each command is its own module with a `main(argv)`; this only dispatches.
Commands that read `.hydra/parsed/` never build; `build` writes `.hydra/parsed/`."""
from __future__ import annotations

import re
import sys

# The command list, grouped in the order a person meets the commands. Each entry:
# name -> (module[:function], one-line help). `shown` overrides the name printed.
GROUPS = {
    "Start": {
        "init": ("hydra.cli.init", "Create an archive, or open a .hydra file into one"),
        "activate": ("hydra.cli.activate", "Use this archive when <dir> is left out"),
        "deactivate": ("hydra.cli.activate:deactivate", "Stop using the active archive"),
    },
    "Build": {
        "import": ("hydra.cli.importer", "Load FtM JSON (standard or hydra's), CSV or GraphML as a collection"),
        "wikidata": ("hydra.cli.wikidata", "Read Wikidata items into the archive by its map; find what the map misses"),
        "build": ("hydra.cli.build", "Compile collections/ into .hydra/parsed/"),
        "check": ("hydra.cli.check", "Find problems in the archive's files, without building"),
        "index": ("hydra.cli.index", "Write the source or record index of an archive from before them"),
        "citepages": ("hydra.cli.citepages", "Move a source's PDF pages from a citation's `pages` to `pdfPages` (previews first)"),
    },
    "Explore": {
        "details": ("hydra.cli.details", "Summary: records, types, tree, open questions"),
        "tree": ("hydra.structure.tree", "Show the record tree, from a type or a search"),
        "positions": ("hydra.cli.positions", "Show the position tree and the titles no position takes"),
        "claims": ("hydra.records.claims", "Show where each value of an entity came from"),
        "sources": ("hydra.sources.catalog", "List the sources, and which entities cite each"),
        "node": ("hydra.cli.node", "Find the nodes closest to a value"),
        "geo": ("hydra.cli.geo", "Where entities are: locate, query, measure; site one, choose its primary place"),
    },
    "Decide": {
        "todo": ("hydra.cli.todo", "List what the last build needs a person to decide"),
        "review": ("hydra.cli.review", "Answer the open questions one by one"),
        "answer": ("hydra.cli.answer", "Record one decision, then rebuild"),
        "reset": ("hydra.cli.reset", "Remove decisions (backs them up first)"),
        "stubs": ("hydra.cli.stubs", "List names that link to no record; graduate one into an entity"),
        "archetypes": ("hydra.cli.archetypes", "Kinds of entry and how well each entry fits one; add a sign; say yes or no"),
    },
    "Universe": {
        "universe": ("hydra.cli.universe", "Canonical ids (Hs) across this archive and its members"),
        "wiki": ("hydra.cli.wiki", "Read the universe as a wiki: serve it, or write it as a static site"),
    },
    "History": {
        "history": ("hydra.cli.history", "Read the archive's git history: log, diff"),
        "merge-file": ("hydra.cli.mergefile", "Git's merge driver: merge one archive file by its own rules"),
    },
    "Share": {
        "package": ("hydra.cli.package", "Build, install and share packages of geo layers, icons, archetypes and themes"),
        "pack": ("hydra.cli.pack", "Pack an archive into one portable .hydra file"),
        "unpack": ("hydra.cli.pack:unpack_main", "Unpack a .hydra file into a folder"),
        "export": ("hydra.cli.export", "Export the archive as FtM JSON lines (standard or hydra's), CSV or GraphML"),
    },
    "Settings": {
        "collections": ("hydra.cli.collections", "List collections and their id prefixes; change one"),
        "defaults": ("hydra.cli.defaults", "Check, switch off, or restore the default config files"),
        "hints": ("hydra.cli.hints", "List the image and badge rules; link an image file by one"),
        "env": ("hydra.cli.env", "List, set or remove the API keys this machine keeps for the chat's models"),
        "upgrade": ("hydra.cli.upgrade", "Move an archive to the current format (previews first)"),
    },
    "Workflow": {
        "guide": ("hydra.cli.guide", "Read workflow, modeling, and view guides"),
        "task": ("hydra.cli.task", "Manage tracked workflow tasks, checklists, sign-offs, and claims"),
        "view": ("hydra.cli.view", "Check view readiness and configure per-collection views"),
    },
}
COMMANDS = {name: entry for group in GROUPS.values() for name, entry in group.items()}
SHOWN = {"node": "node find"}
ALIASES = {"position": "positions"}
READ_ONLY = {"merge-file", "check", "details", "tree", "positions", "todo", "node", "claims", "sources", "export", "guide", "env"}   # commands that write no archive file (env keeps keys in this machine's keystore)


# commands that may write authored files: a snapshot follows each that succeeds (none when nothing changed)
SNAPSHOT_AFTER = {"init", "import", "wikidata", "build", "answer", "review", "reset", "stubs", "hints", "collections",
                  "defaults", "universe", "wiki", "geo", "archetypes", "citepages"}

# the subcommand a multi-verb command was run with decides whether it writes:
# these never do (everything else of these commands may)
READ_SUBS = {"universe": {"status", "review", "show"}, "wikidata": {"unread", "prop", "properties"}, "archetypes": {"list", "score"},
             "wiki": {"serve", "check", "edges", "sections", "badges"},
             "collections": set(), "defaults": set(), "stubs": set(), "hints": set(),
             "package": {"build", "list", "verify", "search", "index"},
             "pack": {"list", "verify"},
             "geo": {"list", "check", "locate", "query", "measure", "basemap"},
             "task": {"workflows", "list", "show", "verify", "status", "log"},
             "view": {"config", "check"}}
# and these always do (a `collections` list or bare `defaults` does not)
WRITE_SUBS = {"collections": {"prefix"}, "defaults": {"off", "on", "restore"}, "archetypes": {"decide", "sign"},
              "stubs": {"graduate", "drop"}, "hints": {"set"}, "geo": {"site", "primary"},
              "task": {"new", "checkout", "step", "add", "release", "close", "unlock"},
              "view": {"set"}, "sources": {"structure"}}


def _positional(args: list[str]) -> list[tuple[str, bool]]:
    """The arguments after the command that are no flag, each with whether it names an archive."""
    from hydra.archive import resources  # lazy: startup
    return [(x, resources.names_archive(x)) for x in args[1:] if not x.startswith("-")]


def _sub(args: list[str]) -> str:
    """The subcommand: the first argument that is no flag and no archive name."""
    return next((x for x, arc in _positional(args) if not arc), "")


def _writes(args: list[str]) -> bool:
    """Does this invocation write authored files? The command's subcommand says
    (`universe status` reads, `universe merge` writes; `wiki site` writes only with --publish)."""
    cmd, sub = args[0], _sub(args)
    if cmd == "citepages":
        return "--confirm" in args
    if cmd == "wiki":
        return sub not in READ_SUBS["wiki"] and (sub != "site" or "--publish" in args)
    if cmd in WRITE_SUBS:
        return sub in WRITE_SUBS[cmd]
    return sub not in READ_SUBS.get(cmd, {"__never__"})


def _archive_arg(args: list[str]):
    """The archive the command acts on: its first positional argument that names one, wherever it stands after
    the command and subcommand (`wiki build <dir>`, `task new <dir>`), else None (the archive here)."""
    return next((x for x, arc in _positional(args) if arc), None)


def _snapshot_after(args: list[str]) -> None:
    import hydra.archive.vcs as vcs, hydra.archive.resources as resources  # lazy: startup
    where = _archive_arg(args)
    try:
        root = resources.archive(where)
    except SystemExit:                    # a .hydra file, or no archive here: nothing of ours was written
        return
    names = [re.split(r"[\\/]", x.rstrip("\\/"))[-1] or x if re.match(r"([A-Za-z]:)?[\\/]", x) else x for x in args]   # absolute paths carry user names
    vcs.commit(root, ("hydra-ctl " + " ".join(names))[:200], kind="command", author="hydra-ctl")


def _write_lock(args: list[str]):
    """The archive's write lock for a writing command; nothing when no archive is named yet (`init`, `unpack`)."""
    import contextlib
    from hydra.archive import resources, writelock  # lazy: startup
    where = _archive_arg(args)
    try:
        root = resources.archive(where)
    except SystemExit:
        return contextlib.nullcontext()
    return writelock.hold(root)


def usage() -> str:
    width = max(len(SHOWN.get(n, n)) for n in COMMANDS) + 2
    lines = ["Hydra: compile FtM records into a reviewed archive.", "",
             "usage: hydra-ctl <command> [<dir>] [options]"]
    for title, group in GROUPS.items():
        lines += ["", f"{title}:"]
        lines += [f"  {SHOWN.get(n, n):<{width}}{help_}" for n, (_, help_) in group.items()]
    lines += ["", "Run 'hydra-ctl <command> --help' for a command's options."]
    return "\n".join(lines)


def run() -> int:
    """The installed entry point: main(), with `hydra: …` errors styled."""
    try:
        return main()
    except SystemExit as e:
        if isinstance(e.code, str) and e.code.startswith("hydra: "):
            from hydra.cli import style  # lazy: startup (style pulls in pathlib; --help and completion do not need it)
            style.error(e.code[len("hydra: "):])
            return 1
        raise
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print(usage())
        return 0
    if args[0].rstrip("/") in COMMANDS:
        args[0] = args[0].rstrip("/")           # shell completion inside an archive adds the folder's slash
    args[0] = ALIASES.get(args[0], args[0])
    if args[0] not in COMMANDS:
        from hydra.cli import style  # lazy: startup
        style.error(f"unknown command '{args[0]}'. Run 'hydra-ctl' for the command list.")
        return 2
    import importlib
    mod, _, fn = COMMANDS[args[0]][0].partition(":")
    run_it = getattr(importlib.import_module(mod), fn or "main")
    try:
        writes = _writes(args)
        if (args[0] in READ_ONLY and not (args[0] == "sources" and _sub(args) == "structure")) or not writes:
            from hydra.archive import yamlcache  # lazy: startup
            with yamlcache.frozen():              # changes nothing: each file is looked at once
                return run_it(args[1:])
        with _write_lock(args):                   # one writer at a time per archive
            rc = run_it(args[1:])
            if not rc and args[0] in SNAPSHOT_AFTER:
                _snapshot_after(args)
        return rc
    except Exception as e:                        # any command that builds an archive with no records
        import hydra.archive.writelock as writelock, hydra.build.run as brun  # lazy: startup
        if isinstance(e, writelock.Busy):
            raise SystemExit(f"hydra: busy: {e.payload['why']}. {e.payload['do']}") from None
        if isinstance(e, brun.NothingToBuild):
            raise SystemExit(f"hydra: {e}") from None
        raise

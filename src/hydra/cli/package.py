"""package: shareable packages of geo layers, icons, badges, archetypes and themes (the Bazaar's units).

    hydra-ctl package build DIR [--out FILE]        hash DIR's files into its manifest -> NAME-VERSION.hydrapkg
    hydra-ctl package install PKG|URL|DIR|NAME [--scope machine|universe] [--archive DIR]
    hydra-ctl package remove NAME [--archive DIR]   take it out of this archive's lock; the store keeps the bytes
    hydra-ctl package prune [--archive DIR] [--dry-run]   delete store folders no known archive's lock names
    hydra-ctl package vendor [--archive DIR]        copy the locked packages into the archive so a .hydra pack carries them
    hydra-ctl package list [--archive DIR]          what is installed (and what the archive's lock names)
    hydra-ctl package verify [NAME] [--archive DIR] re-hash what is installed
    hydra-ctl package lock [--archive DIR]          pin installed packages into .hydra/packages/lock.yaml
    hydra-ctl package sync [--archive DIR]          fetch what the lock names and this machine lacks
    hydra-ctl package search [WORDS]                list packages in the registries (machine settings `registries`)
    hydra-ctl package index FOLDER                  write FOLDER/index.yaml for the .hydrapkg files there

--registry R (repeatable) overrides the configured registries. Installs are per archive: the bytes go once into the
machine's store, shared by every archive, and the archive's lock (.hydra/packages/lock.yaml) gets a line; only
packages in an archive's lock take part in its lookups. `remove` deletes that line only. `prune` deletes store
folders that no known archive's lock names (known: the recents in the config folder's desktop.json, and --archive);
packages with a critical map layer stay. Nothing here touches an archive's records."""
from __future__ import annotations

import argparse

from hydra.machine import packages as P
from hydra.archive import resources


def main(argv=None, say=print) -> int:
    ap = argparse.ArgumentParser(prog="hydra-ctl package", description="Packages.")
    ap.add_argument("action", choices=("build", "install", "remove", "prune", "vendor", "list", "verify", "lock", "sync", "search", "index"))
    ap.add_argument("words", nargs="*")
    ap.add_argument("--scope", default="machine", choices=("machine", "universe"))
    ap.add_argument("--archive")
    ap.add_argument("--out")
    ap.add_argument("--registry", action="append")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    def root(required=False):
        try:
            return resources.archive(a.archive, read_only=True)
        except SystemExit:
            if required or a.archive:
                raise
            return None
    try:
        w = a.words
        if a.action in ("build", "install", "remove", "index") and not w:
            raise SystemExit(f"hydra: package {a.action} needs an argument")
        if a.action == "build":
            say(f"Built {P.build(w[0], a.out)}")
        elif a.action == "index":
            say(f"Wrote {P.write_index(w[0])}")
        elif a.action == "install":
            r = P.install(w[0], a.scope, root(a.scope == "universe"), a.registry)
            say(f"Installed {r['name']} {r['version']} ({r['sha256'][:12]}) in {r['path']}")
        elif a.action == "remove":
            n = P.remove(w[0], a.scope, root(True))
            say(f"Removed {w[0]} from this archive" if n else f"{w[0]} is not in this archive's lock")
        elif a.action == "prune":
            got = P.prune([a.archive] if a.archive else [], a.dry_run)
            for x in got["removed"]:
                say(f"{'Would remove' if a.dry_run else 'Removed'} {x}")
            for x in got["skipped"]:
                say(f"skipped {x}: its lock would not read")
            if not got["removed"]:
                say("Nothing to prune")
        elif a.action == "vendor":
            got = P.vendor(root(True))
            say("Vendored " + ", ".join(got) if got else "Nothing to vendor")
        elif a.action == "list":
            rt = root()
            locked = {r["name"] for r in P.read_lock(rt)} if rt else set()
            for p in P.installed(rt):
                say(f"{p['name']}  {p['version']}  {p['sha256'][:12]}  {p['scope']}" + ("  locked" if p["name"] in locked else ""))
        elif a.action == "verify":
            bad = P.verify(root(), w[0] if w else None)
            for b in bad:
                say(b)
            return 1 if bad else 0
        elif a.action == "lock":
            rows = P.lock(root(True))
            say(f"Locked {len(rows)} package(s)")
        elif a.action == "sync":
            got = P.sync(root(True), a.registry)
            say("Fetched " + ", ".join(got) if got else "Nothing to fetch")
        elif a.action == "search":
            for r in P.search(" ".join(w), a.registry):
                say(f"{r['name']}  {r['version']}  {', '.join(r.get('licence') or [])}  {', '.join(r.get('provides') or [])}")
        return 0
    except (P.PackageError, OSError) as exc:
        say(f"hydra: {exc}")
        return 1

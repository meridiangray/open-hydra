"""test_network_guard.py: no new outbound network call site (tracker CC1; plan hydra-docs/docs/plans/network-audit.md).

Hydra's rule: no outside geocoder, names never leave the machine, no request unless the person asks, and adding a
URL never fetches it. This scans every .py in src/hydra and ../hydra-mcp/src/hydra_mcp (including calls inside
functions) for a network call and for an import of a network module. `CALLS` and `IMPORTS` list today's sites, each
with its reason; they only shrink: the test fails on a new site and on a listed site that is gone (delete its row in
the same change). Loopback traffic (the wiki talking to itself) is listed too, marked "loopback".
The page-flow driver's OSM switch lives outside hydra (hydra-mcp-testing/pageflow/osm.py) and is not scanned.
The wiki's JS assets may not name an http(s) address in fetch(), script src, url() or import."""
from __future__ import annotations

import ast
import re
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "hydra"
MCP = ROOT.parent / "hydra-mcp" / "src" / "hydra_mcp"

CALL_NAMES = {"urlopen", "create_connection", "HTTPConnection", "HTTPSConnection", "getaddrinfo", "gethostbyname",
              "FTP", "SMTP", "SMTP_SSL", "build_opener"}
NET_MODULES = {"urllib.request", "http.client", "socket", "requests", "httpx", "aiohttp", "ftplib", "smtplib",
               "webbrowser", "websocket", "websockets"}
SHELL_NETS = {"curl", "wget"}

# (module, function) -> why. Today (2026-11-23).
CALLS = {
    ("hydra.geo.basemap", "_get"): "map: build list + font/sprite assets from protomaps hosts, satellite tiles from the imagery host (basemap.IMAGERY); sends tile/asset paths only; asked only after the person picks Streets, Satellite or Hybrid in the Atlas's Layers tab (the default, Atlas, fetches nothing)",
    ("hydra.geo.basemap", "Store.install_planet"): "person starts `geo basemap` download of the planet file from build.protomaps.com",
    ("hydra.geo.pmtiles", "Source.read"): "map: HTTP range read of the remote tile build; sends byte ranges only; gated by basemap online",
    ("hydra.geo.registerdata", "download_raw"): "person installs a register layer (hydra-ctl geo / bazaar); pinned sha256; sends nothing",
    ("hydra.machine.iconlib", "_get"): "build time: `python -m hydra.machine.iconlib` fetch of the icon libraries; sends nothing",
    ("hydra.machine.packages", "fetch_bytes"): "package install/registry index from a URL the person gave (Install click or hydra-ctl); sends the URL only",
    ("hydra.enrich.suggest", "_src_p18"): "Commons licence lookup for a Wikidata image; runs on the person's Cast click; sends a file name",
    ("hydra.enrich.suggest", "_get_image"): "Portrait download from Commons on the person's Apply click; sends the file address",
    ("hydra.wiki.look.flagdata", "fetch"): "build time: `python -m hydra.wiki.look.flagdata` npm tarballs; sends nothing",
    ("hydra.wiki.look.mapvendor", "fetch"): "build time: `python -m hydra.wiki.look.mapvendor` npm tarballs; sends nothing",
    ("hydra.wiki.site", "serve.warm_up.run"): "loopback: the wiki warms its own pages on 127.0.0.1",
    ("hydra.wikidata.api", "_get"): "Wikidata API; the person's Cast click or `hydra-ctl wikidata`; sends item ids, and the entry name for a search (the Wikidata check)",
    ("hydra.wikidata.api", "wikipedia"): "Rarity flow, wiki-aware mode the person turns on per run; sends the entry name as a Wikipedia title",
    ("hydra.machine.models", "_open"): "a call to a chat model's provider, only when the person asks (a chat turn, a run, the Settings Test click); sends their messages and the row's key",
    ("hydra.wikidata.catalog", "_get"):"Wikidata property catalogue; only `hydra-ctl wikidata properties --fetch`; sends nothing about the archive",
    ("hydra_mcp.pipeline", "_get"): "loopback: the agent tool talks to the wiki it started on 127.0.0.1",
    ("hydra.api.sources", "_get"): "agent tool fetch_source/page/wikipedia: the web page the agent was told to read; sends the URL (and a Wikipedia title); also Documents' Retrieve click (wiki/pages/wikipull.py, the source's own Wikipedia title)",
}

# (module) -> why: modules allowed to import a network module (a new importer must be added with a reason).
IMPORTS = {
    "hydra.geo.basemap": "see CALLS",
    "hydra.geo.pmtiles": "see CALLS",
    "hydra.geo.registerdata": "see CALLS",
    "hydra.machine.iconlib": "see CALLS",
    "hydra.machine.packages": "see CALLS",
    "hydra.machine.models": "urllib, the chat's own provider client; see CALLS",
    "hydra.enrich.suggest": "see CALLS",
    "hydra.wiki.look.flagdata": "see CALLS",
    "hydra.wiki.look.mapvendor": "see CALLS",
    "hydra.wiki.site": "loopback warm-up",
    "hydra.wikidata.api": "see CALLS",
    "hydra.wikidata.catalog": "see CALLS",
    "hydra_mcp.pipeline": "loopback to the wiki it started",
    "hydra.api.sources": "see CALLS",
}


def _files():
    for base, pkg in ((SRC, "hydra"), (MCP, "hydra_mcp")):
        if not base.is_dir():
            continue
        for p in sorted(base.rglob("*.py")):
            parts = [pkg, *p.relative_to(base).with_suffix("").parts]
            if parts[-1] == "__init__":
                parts = parts[:-1]
            yield ".".join(parts), p


def _parse(p: Path):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(p.read_text(encoding="utf-8"))


def _scan():
    calls, imports = set(), set()
    for mod, p in _files():
        tree = _parse(p)

        def walk(node, scope):
            for ch in ast.iter_child_nodes(node):
                if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    walk(ch, scope + [ch.name])
                    continue
                if isinstance(ch, ast.Import):
                    if any(a.name in NET_MODULES for a in ch.names):
                        imports.add(mod)
                elif isinstance(ch, ast.ImportFrom):
                    base = ch.module or ""
                    if base in NET_MODULES or any(f"{base}.{a.name}" in NET_MODULES for a in ch.names):
                        imports.add(mod)
                elif isinstance(ch, ast.Call):
                    f = ch.func
                    name = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
                    root = f
                    while isinstance(root, ast.Attribute):
                        root = root.value
                    if name in CALL_NAMES or (isinstance(root, ast.Name) and root.id in ("requests", "httpx", "aiohttp")):
                        calls.add((mod, ".".join(scope) or "<module>"))
                    if name in ("run", "Popen", "call", "check_output") and any(
                            isinstance(a, ast.Constant) and a.value in SHELL_NETS
                            for arg in ch.args if isinstance(arg, (ast.List, ast.Tuple)) for a in arg.elts):
                        calls.add((mod, ".".join(scope) or "<module>"))
                walk(ch, scope)
        walk(tree, [])
    return calls, imports



def test_no_new_network_call_site():
    calls, _ = _scan()
    found = {(m, f) for m, f in calls}
    allowed = set(CALLS)
    new = sorted(found - allowed)
    gone = sorted(allowed - found)
    assert not new, f"new network call site(s) {new}: hydra makes no request the person did not ask for; if this one is asked for, list it in CALLS with its reason (and update plans/network-audit.md)"
    assert not gone, f"listed network call site(s) no longer there {gone}: delete the row from CALLS"


def test_no_new_network_importer():
    _, imports = _scan()
    new = sorted(imports - set(IMPORTS))
    gone = sorted(set(IMPORTS) - imports)
    assert not new, f"module(s) import a network library {new}: list in IMPORTS with a reason"
    assert not gone, f"listed importer(s) no longer import one {gone}: delete the row from IMPORTS"


JS_BAD = [re.compile(p) for p in (
    r"""fetch\(\s*[`'"]https?:""",
    r"""<script[^>]*\ssrc=["']?https?:""",
    r"""url\(\s*["']?https?:""",
    r"""import\s*\(?\s*["']https?:""",
    r"""\bsrc\s*=\s*["'`]https?:""",
    r"""new\s+(?:WebSocket|EventSource)\(\s*[`'"]""",
    r"""sendBeacon\(\s*[`'"]https?:""",
)]


def test_wiki_assets_name_no_outside_address():
    bad = []
    for p in sorted((SRC / "wiki" / "assets").glob("*.js")) + sorted((SRC / "wiki" / "assets").glob("*.css")):
        text = p.read_text(encoding="utf-8", errors="replace")
        for rx in JS_BAD:
            for m in rx.finditer(text):
                bad.append(f"{p.name}: {m.group(0)[:60]}")
    assert not bad, f"a wiki asset reaches an outside address: {bad}"

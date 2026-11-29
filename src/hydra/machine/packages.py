"""packages.py — shareable packages of styling, geo layers and icons: the standard universe and the Bazaar (D12).

A package is a folder (or a `.hydrapkg` zip of it) holding `hydra-package.yaml` and the files it provides:

    name: owner/name              version: 2026.11.0         licence: [CC0-1.0]       attribution: "..."
    depends: [owner/other]
    provides:
      geo:        [{layer: adm0, file: geo/adm0.json.gz, critical: true}]
      symbology:  {icons: icons/, badges: rules/badges.yaml, hints: rules/hints.yaml, atlas: style/atlas.yaml}
      archetypes: rules/archetypes.yaml
      themes:     [themes/x.yaml]
    files: {path: "sha256:<hex>"}            every file, hashed; the manifest is the package's identity
    title: Bazaar display name   shelves: [insignia, symbology]   summary: one line   publisher: name   tags: [a, b]   category: theme|symbology|icons|geographic-context|archetypes|reference-layers
    card: {cover: cover.png, accent: "#336699", tagline: "One short line"}    optional: cover replaces the generated art (list it in files)
    preview: preview.png                     optional store art; without it the Bazaar draws one from what the package provides

Installed into a content-addressed store, never overwritten:

    machine   <config>/packages/<owner>/<name>/<version>-<sha12>/     (shared by every archive)
    universe  <universe>/universe/backdrop/packages/...               (one universe's backdrop)

where sha12 starts the sha256 of the manifest (which holds every file's hash). The archive records what it uses in
`.hydra/packages/lock.yaml` (name, version, sha256, scope); `sync` resolves the same bytes on another machine from a
registry. Lookup order for icons, themes, archetypes and rules: the archive's own, its universe backdrop, its
packages (lock order, first wins), this machine's config, what hydra ships (universe/backdrop.py).
Removing a package never touches an archive's records.

A registry is a folder or URL holding `index.yaml`: {packages: [{name, version, sha256, path, licence, provides...}]}.
"""
from __future__ import annotations

import copy
import hashlib
import io
import os
import re
import shutil
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

import yaml

from hydra.machine import userdirs
from hydra.archive import layout, yamlcache, writelock
from hydra.geo import registerdata, register, shapes

MANIFEST = "hydra-package.yaml"
LOCK = f"{layout.INTERNAL}/packages/lock.yaml"
VENDOR = f"{layout.INTERNAL}/packages/vendor"
EXT = ".hydrapkg"
NAME = re.compile(r"[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*")
VERSION = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+_-]*")
SHA = re.compile(r"sha256:[0-9a-f]{64}")
TOP = {"name", "version", "description", "licence", "attribution", "depends", "provides", "files",
       "summary", "publisher", "tags", "preview", "category", "card", "title", "shelves"}
CARD = {"cover", "accent", "tagline"}
# the Bazaar's shelves (rows), in their order, each id with its label, defined here once: a manifest's `shelves` lists the ones it sits on
SHELF_LABEL = {"theme": "Themes", "icons": "Icon sets", "insignia": "Insignia", "archetypes": "Archetypes", "symbology": "Symbology",
               "reference-layers": "Reference layers", "geographic-context": "Geographic contexts", "timeline": "Timelines"}
# the Bazaar's second way of grouping, by subject: each id with its label and the package tags that put a package in it (a package lands in every
# subject its tags name); defined here once, next to SHELF_LABEL
SUBJECT_LABEL = {"military": "Military", "country": "Country / Region", "maps": "Maps", "timelines": "Timelines", "classification": "Classification", "interface": "Interface"}
SUBJECT_TAGS = {"military": ("military", "ranks"), "country": ("saudi arabia", "iraq", "kurdistan", "country", "region"), "maps": ("atlas", "map", "boundaries", "osm"),
                "timelines": ("timeline",), "classification": ("classification",), "interface": ("badges", "icons")}
CATEGORIES = ("theme", "symbology", "icons", "geographic-context", "archetypes", "reference-layers", "timeline")
PREVIEW_EXT = (".png", ".jpg", ".jpeg", ".webp", ".svg")
PROVIDES = {"geo", "symbology", "archetypes", "themes", "timeline"}
SYMBOLOGY = {"icons", "badges", "hints", "atlas"}
MAX_FILE = 512 * 2**20
MAX_PACKAGE = 2 * 2**30
KIND_DIR = {"icons": "icons", "themes": "themes", "geo": "geo"}


class PackageError(ValueError):
    pass


# ---- the manifest -----------------------------------------------------------------------------------
def safe_path(p) -> str:
    if not isinstance(p, str) or not p or "\\" in p or p.startswith("/") or re.match(r"^[A-Za-z]:", p):
        raise PackageError(f"not a relative path inside the package: {p!r}")
    if any(part in ("..", "") for part in p.rstrip("/").split("/")):
        raise PackageError(f"not a relative path inside the package: {p!r}")
    return p


def problems(doc) -> list[str]:
    """Every problem with a manifest mapping; [] when it is valid. Unknown keys are refused."""
    if not isinstance(doc, dict):
        return ["the manifest must be a mapping"]
    out = [f"unknown key {k!r}" for k in doc if k not in TOP]
    name = doc.get("name")
    if not isinstance(name, str) or not NAME.fullmatch(name):
        out.append("name: owner/name, lowercase letters, digits and -")
    ver = doc.get("version")
    if not isinstance(ver, str) or not VERSION.fullmatch(ver):
        out.append("version: a string such as 2026.11.0 (quote it)")
    lic = doc.get("licence")
    if not isinstance(lic, list) or not lic or not all(isinstance(x, str) and x for x in lic):
        out.append("licence: a list of at least one licence name")
    if not isinstance(doc.get("attribution", ""), str):
        out.append("attribution: text")
    if not isinstance(doc.get("description", ""), str):
        out.append("description: text")
    if "title" in doc and (not isinstance(doc["title"], str) or not doc["title"].strip() or "\n" in doc["title"]):
        out.append("title: the display name, one line")
    sm = doc.get("summary", "")
    if not isinstance(sm, str) or "\n" in sm or len(sm) > 140:
        out.append("summary: one line of at most 140 characters")
    pub = doc.get("publisher", "")
    if not isinstance(pub, str) or "\n" in pub or len(pub) > 80:
        out.append("publisher: a name on one line")
    tg = doc.get("tags", [])
    if not isinstance(tg, list) or len(tg) > 8 or not all(isinstance(x, str) and re.fullmatch(r"[a-z0-9][a-z0-9 -]{0,23}", x) for x in tg):
        out.append("tags: up to 8 short lowercase words")
    if "category" in doc and doc["category"] not in CATEGORIES:
        out.append(f"category: one of {', '.join(CATEGORIES)}")
    if "shelves" in doc:
        sh = doc["shelves"]
        if not isinstance(sh, list) or not sh or len(set(map(str, sh))) != len(sh) or not all(isinstance(x, str) and x in SHELF_LABEL for x in sh):
            out.append(f"shelves: a list of Bazaar shelves, each one of {', '.join(SHELF_LABEL)}")
    if "preview" in doc:
        try:
            safe_path(doc["preview"])
            if not doc["preview"].lower().endswith(PREVIEW_EXT):
                out.append(f"preview: an image file ({', '.join(PREVIEW_EXT)})")
        except PackageError as exc:
            out.append(f"preview: {exc}")
    if "card" in doc:
        cd = doc["card"]
        if not isinstance(cd, dict) or set(cd) - CARD:
            out.append("card: a mapping of cover, accent, tagline")
        else:
            if "cover" in cd:
                try:
                    safe_path(cd["cover"])
                    if not cd["cover"].lower().endswith(PREVIEW_EXT):
                        out.append(f"card.cover: an image file ({', '.join(PREVIEW_EXT)})")
                except PackageError as exc:
                    out.append(f"card.cover: {exc}")
            if "accent" in cd and not (isinstance(cd["accent"], str) and re.fullmatch(r"#[0-9a-fA-F]{3}|#[0-9a-fA-F]{6}", cd["accent"])):
                out.append("card.accent: a colour such as #336699")
            if "tagline" in cd and (not isinstance(cd["tagline"], str) or not cd["tagline"].strip() or "\n" in cd["tagline"] or len(cd["tagline"]) > 80):
                out.append("card.tagline: one line of at most 80 characters")
    dep = doc.get("depends", [])
    if not isinstance(dep, list) or not all(isinstance(x, str) and NAME.fullmatch(x) for x in dep):
        out.append("depends: a list of owner/name")
    pr = doc.get("provides")

    def path(label, v):
        try:
            safe_path(v)
        except PackageError as exc:
            out.append(f"{label}: {exc}")
    if not isinstance(pr, dict) or not pr:
        out.append("provides: a mapping with geo, symbology, archetypes or themes")
    else:
        out += [f"provides: unknown key {k!r}" for k in pr if k not in PROVIDES]
        geo = pr.get("geo", [])
        if not isinstance(geo, list):
            out.append("provides.geo: a list of {layer, file, critical}")
        else:
            for i, g in enumerate(geo):
                if (not isinstance(g, dict) or set(g) - {"layer", "file", "critical"} or not isinstance(g.get("layer"), str)
                        or not isinstance(g.get("critical", False), bool)):
                    out.append(f"provides.geo[{i}]: {{layer, file, critical}}")
                else:
                    path(f"provides.geo[{i}].file", g.get("file"))
        sy = pr.get("symbology", {})
        if not isinstance(sy, dict) or set(sy) - SYMBOLOGY:
            out.append("provides.symbology: a mapping of icons, badges, hints, atlas")
        else:
            for k, v in sy.items():
                path(f"provides.symbology.{k}", v)
        if "archetypes" in pr:
            path("provides.archetypes", pr["archetypes"])
        if "timeline" in pr:
            path("provides.timeline", pr["timeline"])          # a Timeline kit (wiki/timelinekit.py)
        th = pr.get("themes", [])
        if not isinstance(th, list):
            out.append("provides.themes: a list of files")
        else:
            for t in th:
                path("provides.themes", t)
    files = doc.get("files", {})
    if not isinstance(files, dict):
        out.append("files: a mapping of path to sha256:<hex>")
    else:
        for k, v in files.items():
            try:
                safe_path(k)
            except PackageError as exc:
                out.append(f"files: {exc}")
            if not isinstance(v, str) or not SHA.fullmatch(v):
                out.append(f"files: {k}: sha256:<64 hex digits>")
    return out


def check(doc) -> dict:
    bad = problems(doc)
    if bad:
        raise PackageError("hydra-package.yaml: " + "; ".join(bad))
    return doc


def _refs(doc) -> list[str]:
    pr = doc["provides"]
    cover = (doc.get("card") or {}).get("cover")
    return ([doc["preview"]] if doc.get("preview") else []) + ([cover] if cover else []) + ([g["file"] for g in pr.get("geo", [])] + list((pr.get("symbology") or {}).values())
            + ([pr["archetypes"]] if "archetypes" in pr else []) + ([pr["timeline"]] if "timeline" in pr else []) + list(pr.get("themes", [])))


def load_manifest(text: str | bytes) -> dict:
    try:
        doc = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise PackageError(f"hydra-package.yaml: not YAML ({exc})") from None
    return check(doc)


def manifest_sha(text: bytes) -> str:
    return hashlib.sha256(text).hexdigest()


def sha_file(f: Path) -> str:
    h = hashlib.sha256()
    with open(f, "rb") as x:
        for block in iter(lambda: x.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ---- build ------------------------------------------------------------------------------------------
def _files_of(src: Path) -> list[str]:
    return sorted(p.relative_to(src).as_posix() for p in src.rglob("*")
                  if p.is_file() and p.name != MANIFEST and not p.suffix == EXT
                  and not any(part.startswith(".") for part in p.relative_to(src).parts))


def build(src, out=None) -> Path:
    """Hash the folder's files into its manifest (written back) and zip both into `<name>-<version>.hydrapkg`."""
    src = Path(src)
    mf = src / MANIFEST
    if not mf.is_file():
        raise PackageError(f"{src}: no {MANIFEST}")
    doc = yaml.safe_load(mf.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise PackageError("hydra-package.yaml must be a mapping")
    names = _files_of(src)
    doc["files"] = {n: f"sha256:{sha_file(src / n)}" for n in names}
    check(doc)
    for ref in _refs(doc):
        if not any(n == ref.rstrip("/") or n.startswith(ref.rstrip("/") + "/") for n in names):
            raise PackageError(f"provides {ref}: no such file in the package")
    text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=10**6).encode("utf-8")
    mf.write_bytes(text)
    out = Path(out) if out else src.parent / (doc["name"].replace("/", "-") + "-" + doc["version"] + EXT)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in [MANIFEST] + names:
            zi = zipfile.ZipInfo(n, (2020, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, text if n == MANIFEST else (src / n).read_bytes())
    return out


# ---- reading a package from bytes ------------------------------------------------------------------
def read_zip(data: bytes) -> tuple[dict, bytes, dict[str, bytes]]:
    """(manifest, manifest bytes, {path: bytes}) from a .hydrapkg, refusing traversal, unlisted files and bad hashes."""
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise PackageError("not a .hydrapkg (not a zip file)") from None
    infos = [i for i in z.infolist() if not i.is_dir()]
    if sum(i.file_size for i in infos) > MAX_PACKAGE or any(i.file_size > MAX_FILE for i in infos):
        raise PackageError("the package is too large")
    for i in infos:
        safe_path(i.filename)
    if MANIFEST not in {i.filename for i in infos}:
        raise PackageError(f"no {MANIFEST} in the package")
    text = z.read(MANIFEST)
    doc = load_manifest(text)
    got = {i.filename: z.read(i) for i in infos if i.filename != MANIFEST}
    want = doc.get("files", {})
    extra = sorted(set(got) - set(want))
    if extra:
        raise PackageError(f"files the manifest does not list: {', '.join(extra)}")
    for n, h in want.items():
        if n not in got:
            raise PackageError(f"{n}: listed but missing from the package")
        if "sha256:" + hashlib.sha256(got[n]).hexdigest() != h:
            raise PackageError(f"{n}: does not match its sha256 (refused)")
    missing = [r for r in _refs(doc) if not any(n == r.rstrip("/") or n.startswith(r.rstrip("/") + "/") for n in want)]
    if missing:
        raise PackageError(f"provides files the package does not hold: {', '.join(missing)}")
    return doc, text, got


def fetch_bytes(src: str) -> bytes:
    if re.match(r"https?://", src):
        with urllib.request.urlopen(src, timeout=60) as r:          # noqa: S310 (http/https only, checked above)
            return r.read(MAX_PACKAGE + 1)
    return Path(src).read_bytes()


# ---- the stores -------------------------------------------------------------------------------------
def store(scope: str, root=None) -> Path:
    if scope == "machine":
        return userdirs.config_dir() / "packages"
    if scope == "universe":
        if not root:
            raise PackageError("scope universe needs an archive or universe folder (--archive)")
        return Path(root) / layout.UNIVERSE_DIR / "backdrop" / "packages"
    if scope == "archive":                                   # what `vendor` carries inside the archive (and its .hydra pack)
        if not root:
            raise PackageError("scope archive needs an archive (--archive)")
        return Path(root) / VENDOR
    raise PackageError("scope is machine or universe")


def _dir(scope, root, name, version, sha) -> Path:
    return store(scope, root) / name / f"{version}-{sha[:12]}"


RECHECK = 0.5                            # seconds a lookup trusts what it kept before it looks at the folders again (another process may install)
_GEN = [0]                               # bumped by every install / remove / drop / prune / vendor in this process
_INSTALLED: dict = {}                    # (store folder) -> (stamp, rows): the walk of one store, kept while it is unchanged
_ACTIVE: dict = {}                       # (archive) -> (stamp, rows): `active`, kept while the lock and the stores are unchanged


def invalidate() -> None:
    """Forget what the lookups kept: called by every write to a store or a lock, so the next lookup reads afresh."""
    _GEN[0] += 1
    _INSTALLED.clear()
    _ACTIVE.clear()
    import sys
    ic = sys.modules.get("hydra.wiki.look.icons")           # drawn icons come from the folders above: a new package may add one
    if ic:
        ic._cache.clear()                              # its folders too (icons._dirs keeps them there)


def _store_stamp(base: Path) -> tuple:
    """What changes when a package is added to or taken from a store folder: the times of its folders down to the version
    folders (store/<owner>/<name>/<version>-<sha>). A few directory listings, no file is opened."""
    out = []

    def walk(d: Path, depth: int):
        try:
            out.append((str(d), d.stat().st_mtime_ns))
            if depth < 3:
                for e in sorted(os.scandir(d), key=lambda x: x.name):
                    if e.is_dir():
                        walk(Path(e.path), depth + 1)
        except OSError:
            out.append((str(d), None))
    walk(base, 0)
    return tuple(out)


def _file_stamp(f: Path):
    try:
        st = f.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _installed(scope, root=None) -> list[dict]:
    base = store(scope, root) if (scope == "machine" or root) else None
    if not base or not base.is_dir():
        return []
    stamp = (_GEN[0], _store_stamp(base))
    hit = _INSTALLED.get(base)
    if hit and hit[0] == stamp:
        return [dict(r, manifest=copy.deepcopy(r["manifest"])) for r in hit[1]]
    rows = _installed_read(scope, root, base)
    _INSTALLED[base] = (stamp, rows)
    return [dict(r, manifest=copy.deepcopy(r["manifest"])) for r in rows]


def _installed_read(scope, root, base) -> list[dict]:
    out = []
    for mf in sorted(base.glob(f"*/*/*/{MANIFEST}")):
        got = _manifest_at(mf)
        if got:
            doc, sha = got
            out.append({"name": doc["name"], "version": doc["version"], "sha256": sha, "scope": scope,
                        "path": mf.parent, "manifest": doc})
    return out


_MANIFESTS: dict[str, dict] = {}      # sha256 of a manifest's bytes -> the parsed manifest


def _manifest_at(mf: Path) -> tuple[dict, str] | None:
    """A store manifest, parsed once per content: every icon and theme lookup walks the installed packages, and parsing
    each manifest's YAML on every lookup cost seconds per page. Keyed by the bytes, not the file's times, so a rewrite
    within one clock tick is still seen."""
    try:
        text = mf.read_bytes()
    except OSError:
        return None
    sha = manifest_sha(text)
    if sha not in _MANIFESTS:
        try:
            _MANIFESTS[sha] = load_manifest(text)
        except PackageError:
            return None
    return copy.deepcopy(_MANIFESTS[sha]), sha


def installed(root=None) -> list[dict]:
    return _installed("machine") + (_installed("universe", root) if root else [])


def find(name, scope=None, root=None, sha=None, version=None) -> list[dict]:
    return [p for p in installed(root) if p["name"] == name and (not scope or p["scope"] == scope)
            and (not sha or p["sha256"] == sha) and (not version or p["version"] == version)]


# ---- the lock ---------------------------------------------------------------------------------------
def read_lock(root) -> list[dict]:
    f = Path(root) / LOCK
    if not f.is_file():
        return []
    doc = yamlcache.load(f) or {}          # parsed once per (size, mtime): every icon lookup reads it
    rows = doc.get("packages") if isinstance(doc, dict) else None
    if not isinstance(rows, list) or not all(isinstance(r, dict) and {"name", "version", "sha256", "scope"} <= set(r) for r in rows):
        raise PackageError(f"{f}: a `packages:` list of {{name, version, sha256, scope}}")
    return rows


def write_lock(root, rows: list[dict]) -> None:
    f = Path(root) / LOCK
    f.parent.mkdir(parents=True, exist_ok=True)
    invalidate()
    rows = [{k: r[k] for k in ("name", "version", "sha256", "scope")} for r in rows]
    f.write_text("# What this archive uses: the same bytes resolve on any machine (hydra-ctl package sync).\n"
                 + yaml.safe_dump({"packages": rows}, sort_keys=False), encoding="utf-8")
    invalidate()


def _lock_add(root, p) -> None:
    rows = [r for r in read_lock(root) if r["name"] != p["name"]]
    rows.append({"name": p["name"], "version": p["version"], "sha256": p["sha256"], "scope": p["scope"]})
    write_lock(root, rows)


def lock(root, say=print) -> list[dict]:
    """Pin every package this machine and the universe hold into the archive's lock."""
    rows = read_lock(root)
    have = {r["name"] for r in rows}
    for p in installed(root):
        if p["name"] not in have:
            rows.append(p)
            have.add(p["name"])
    write_lock(root, rows)
    return rows


# ---- install / remove / verify ---------------------------------------------------------------------
def _register_files(doc, files: dict[str, bytes]) -> list[tuple[str, bytes]]:
    out = []
    for g in doc["provides"].get("geo", []):
        spec = registerdata.LAYERS.get(g["layer"])
        if spec and spec.get("file") and g["file"] in files:
            out.append((spec["file"], files[g["file"]]))
    return out


def install(source, scope="machine", root=None, registries=None, say=lambda *_: None) -> dict:
    """Install a .hydrapkg, a package folder, a URL or a registry name. -> the installed package row.
    Geo layers the register knows join its store (machine scope)."""
    src = str(source)
    if NAME.fullmatch(src):
        ent = _from_registries(src, registries)
        got = find(src, scope=scope, root=root, sha=ent.get("sha256"), version=str(ent["version"])) if ent.get("sha256") else []
        if got:                                              # fetched once, shared by every archive: only the lock line is new
            if root and (Path(root) / layout.INTERNAL).is_dir():
                with _write_lock(root):
                    _lock_add(root, got[0])
            return got[0]
        data = fetch_bytes(ent["url"])
    elif Path(src).is_dir():
        with tempfile.TemporaryDirectory() as tmp:
            data = build(src, Path(tmp) / ("p" + EXT)).read_bytes()
    else:
        data = fetch_bytes(src)
    with _write_lock(root):                                  # the network is behind us: only the writing holds the lock
        return _install_write(data, scope, root)


def _write_lock(root):
    import contextlib
    if root and (Path(root) / layout.INTERNAL).is_dir():
        return writelock.hold(root)
    return contextlib.nullcontext()


def _install_write(data: bytes, scope: str, root) -> dict:
    doc, text, files = read_zip(data)
    sha = manifest_sha(text)
    for d in doc.get("depends", []):
        if not find(d, root=root):
            raise PackageError(f"{doc['name']} depends on {d}: install that first")
    dest = _dir(scope, root, doc["name"], doc["version"], sha)
    invalidate()
    if not dest.is_dir():
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = Path(tempfile.mkdtemp(prefix=".part-", dir=dest.parent))
        try:
            (tmp / MANIFEST).write_bytes(text)
            for n, b in files.items():
                f = tmp / n
                if tmp.resolve() not in f.resolve().parents:
                    raise PackageError(f"{n}: outside the package (refused)")
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_bytes(b)
            tmp.rename(dest)
        except BaseException:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    row = {"name": doc["name"], "version": doc["version"], "sha256": sha, "scope": scope, "path": dest, "manifest": doc}
    if scope == "machine":
        home = register.default_home()
        for fname, b in _register_files(doc, files):
            home.mkdir(parents=True, exist_ok=True)
            (home / fname).write_bytes(b)
    if root and (Path(root) / layout.INTERNAL).is_dir():
        _lock_add(root, row)
    invalidate()
    return row


def critical(doc: dict) -> bool:
    """A package with a map layer the Atlas cannot draw without (hydra/standard-geo): installed for the machine."""
    return any(g.get("critical") for g in (doc.get("provides") or {}).get("geo", []))


def _drop(p: dict) -> None:
    """Delete one store folder, and the register copy of its geo layers when it is still the package's own bytes."""
    invalidate()
    shutil.rmtree(p["path"])
    for parent in (p["path"].parent, p["path"].parent.parent):          # the name's folder, then the owner's, when empty
        if parent.is_dir() and not any(parent.iterdir()):
            parent.rmdir()
    if p["scope"] == "machine":
        for g in p["manifest"]["provides"].get("geo", []):
            spec = registerdata.LAYERS.get(g["layer"])
            f = register.default_home() / spec["file"] if spec and spec.get("file") else None
            if f and f.is_file() and "sha256:" + sha_file(f) == p["manifest"]["files"].get(g["file"]):
                f.unlink()
    invalidate()


def remove(name, scope="machine", root=None) -> int:
    """Take the package out of this archive: its lock line goes, the store keeps the bytes (other archives may use
    them; `prune` deletes what no archive names). In the universe scope the store folder is the universe's own and
    goes too. -> how many lock lines (or universe folders) went. Records are not touched."""
    if scope == "universe":
        hits = find(name, scope=scope, root=root)
        for p in hits:
            _drop(p)
        if root and (Path(root) / LOCK).is_file():
            write_lock(root, [r for r in read_lock(root) if not (r["name"] == name and r["scope"] == scope)])
        return len(hits)
    if not root:
        raise PackageError("remove takes the package out of one archive: name it with --archive "
                           "(`package prune` deletes store folders no archive uses)")
    rows = read_lock(root)
    keep = [r for r in rows if r["name"] != name]
    if len(keep) != len(rows):
        write_lock(root, keep)
    return len(rows) - len(keep)


def known_archives(extra=()) -> list[Path]:
    """The archives whose locks count when pruning: the ones given and the desktop's recents (desktop.json in the
    config folder). Only folders that exist are returned."""
    import json
    names = [str(x) for x in extra]
    try:
        names += [p for p in json.loads(settings_file().read_text(encoding="utf-8")).get("recent", []) if isinstance(p, str)]
    except (OSError, ValueError, AttributeError):
        pass
    out = []
    for n in names:
        p = Path(n)
        if p.is_dir() and p not in out:
            out.append(p)
    return out


def prune(extra=(), dry_run=False) -> dict:
    """Delete machine-store folders no known archive's lock names. Packages with a critical map layer stay.
    -> {removed, kept: [name version], archives: [paths read], skipped: [paths whose lock would not read]}"""
    used, read, skipped = set(), [], []
    for a in known_archives(extra):
        try:
            rows = read_lock(a)
        except (PackageError, OSError, yaml.YAMLError):
            skipped.append(str(a))
            continue
        read.append(str(a))
        used |= {(r["name"], r["sha256"]) for r in rows}
    gone, kept = [], []
    for p in _installed("machine"):
        label = f"{p['name']} {p['version']}"
        if (p["name"], p["sha256"]) in used or critical(p["manifest"]):
            kept.append(label)
            continue
        gone.append(label)
        if not dry_run:
            _drop(p)
    return {"removed": gone, "kept": kept, "archives": read, "skipped": skipped}


def vendor(root) -> list[str]:
    """Copy the packages this archive's lock names into the archive (`.hydra/packages/vendor/`), so a `.hydra` pack
    carries them and opens on a machine with no registry. -> the packages copied."""
    done = []
    for r in read_lock(root):
        dest = _dir("archive", root, r["name"], r["version"], r["sha256"])
        if dest.is_dir():
            continue
        got = find(r["name"], scope=r["scope"], root=root, sha=r["sha256"])
        if not got:
            raise PackageError(f"{r['name']} {r['version']}: not in the store; run `package sync` first")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(got[0]["path"], dest)
        done.append(f"{r['name']} {r['version']}")
    invalidate()
    return done


def verify(root=None, name=None) -> list[str]:
    """Re-hash every installed package; -> the problems ([] when all is as installed)."""
    out = []
    for p in installed(root):
        if name and p["name"] != name:
            continue
        mf = p["path"] / MANIFEST
        if manifest_sha(mf.read_bytes()) != p["sha256"] or p["path"].name != f"{p['version']}-{p['sha256'][:12]}":
            out.append(f"{p['name']}: the manifest changed since install")
        for n, h in p["manifest"].get("files", {}).items():
            f = p["path"] / n
            if not f.is_file():
                out.append(f"{p['name']}: {n} is missing")
            elif "sha256:" + sha_file(f) != h:
                out.append(f"{p['name']}: {n} does not match its sha256")
    return out


# ---- the lookup chain --------------------------------------------------------------------------------
def _state(root) -> tuple:
    """What `active` and the lookups on it depend on: this process's write count, the lock, and the three stores."""
    r = Path(root)
    return (_GEN[0], _file_stamp(r / LOCK), _store_stamp(store("machine")), _store_stamp(store("universe", r)),
            _store_stamp(store("archive", r)))


def _kept(root, what):
    """The cached value of `what` ("active", "dirs:icons", ...) for this archive while nothing it depends on changed."""
    key = (str(root), what)
    hit = _ACTIVE.get(key)
    now = time.monotonic()
    if hit and hit[0][0] == _GEN[0] and now - hit[2] < RECHECK:     # looked at a moment ago: a page asks hundreds of times
        return hit[1], hit[0]
    stamp = _state(root)
    if hit and hit[0] == stamp:
        _ACTIVE[key] = (stamp, hit[1], now)
        return hit[1], stamp
    return None, stamp


def active(root) -> list[dict]:
    """The packages an archive uses, in lock order, each resolved in its store (those not installed are skipped)."""
    if not root:
        return []
    got, stamp = _kept(root, "active")
    if got is None:
        got = _active(root)
        _ACTIVE[(str(root), "active")] = (stamp, got, time.monotonic())
    return copy.deepcopy(got)


def _active(root) -> list[dict]:
    try:
        rows = read_lock(root)
    except (PackageError, OSError, yaml.YAMLError):
        return []
    out = []
    for r in rows:
        got = find(r["name"], scope=r["scope"], root=root, sha=r["sha256"]) or _vendored(root, r)
        if got:
            out.append(got[0])
    return out


def _vendored(root, r: dict) -> list[dict]:
    """The lock line's package as the archive carries it (`vendor`), when the store does not hold it."""
    return [p for p in _installed("archive", root) if p["name"] == r["name"] and p["sha256"] == r["sha256"]]


def dirs(root, kind: str) -> list[Path]:
    """Folders of `kind` (icons, themes, geo) from the archive's packages, lock order. Kept until a store or the lock
    changes (the icon lookup asks for it once per icon)."""
    if not root:
        return []
    what = f"dirs:{kind}"
    got, stamp = _kept(root, what)
    if got is None:
        got = _dirs(root, kind)
        _ACTIVE[(str(root), what)] = (stamp, got, time.monotonic())
    return list(got)


def _dirs(root, kind: str) -> list[Path]:
    out = []
    for p in _active(root):
        pr = p["manifest"]["provides"]
        if kind == "icons":
            v = (pr.get("symbology") or {}).get("icons")
            found = [p["path"] / v] if v else []
        elif kind == "themes":
            found = [(p["path"] / t).parent for t in pr.get("themes", [])]
        else:
            found = [(p["path"] / g["file"]).parent for g in pr.get("geo", [])]
        for d in found:
            if d.is_dir() and d not in out:
                out.append(d)
    return out


# ---- geographic contexts: geo layers a locked package carries that the register does not own -----------
_CONTEXT: dict = {}


def context(root) -> list[dict]:
    """[{package, name, label, layer}] for each geo layer of this archive's locked packages that is not a register
    layer (hydra/geo/registerdata.LAYERS): boundary or feature layers to draw and to analyse against, per archive."""
    out = []
    for p in active(root):
        for g in p["manifest"]["provides"].get("geo", []):
            f = p["path"] / g["file"]
            if g["layer"] in registerdata.LAYERS or not f.is_file():
                continue
            k = (str(f), f.stat().st_mtime_ns)
            if k not in _CONTEXT:
                import gzip
                import json
                try:
                    doc = json.loads(gzip.decompress(f.read_bytes()))
                    _CONTEXT[k] = register.Layer(g["layer"], doc, f, False)
                except (OSError, ValueError, KeyError):
                    continue
            lay = _CONTEXT[k]
            out.append({"package": p["name"], "name": g["layer"], "layer": lay,
                        "label": str(lay.meta.get("label") or g["layer"].replace("-", " ").capitalize())})
    return out


def context_chain(root, point) -> list[dict]:
    """The places of the archive's context layers that hold [lon, lat], coarsest first (same shape as register.contains)."""
    lon, lat = float(point[0]), float(point[1])
    hits = []
    for c in context(root):
        for e in c["layer"].entries:
            w, s, east, n = e["box"]
            if w <= lon <= east and s <= lat <= n and shapes.contains(e["g"], [lon, lat]):
                hits.append(register._brief(e["p"], context=c["package"]))
    return sorted(hits, key=lambda h: register.ORDER.get(h["level"], 9))


def context_find(root, ref) -> list[tuple[dict, dict]]:
    """[(brief, geometry)] of the context places a key or a (normalised) name names, in this archive's layers."""
    q = str(ref).strip()
    out = []
    for c in context(root):
        for e in c["layer"].entries:
            if register.norm_key(q) in {register.norm_key(k) for k in e["p"].get("keys") or [e["p"]["key"]]}                     or register.norm_name(q) == register.norm_name(e["p"]["name"]):
                out.append((register._brief(e["p"], context=c["package"]), e["g"]))
    return out


def context_display(root, name: str) -> dict | None:
    """One context layer as GeoJSON for the Atlas: {k: key, n: name, l: level}."""
    for c in context(root):
        if c["name"] == name:
            return {"type": "FeatureCollection", "attribution": c["layer"].meta.get("attribution"),
                    "features": [{"type": "Feature", "geometry": e["g"],
                                  "properties": {"k": e["p"]["key"], "n": e["p"]["name"], "l": e["p"]["level"],
                                                 "up": (e["p"].get("within") or [""])[-1],
                                                 "t": e["p"].get("placeType") or e["p"]["level"]}}
                                 for e in c["layer"].entries]}
    return None


def files(root, kind: str) -> list[Path]:
    """Single files of `kind` (archetypes, timeline, badges, hints) from the archive's packages, lock order."""
    out = []
    for p in active(root):
        pr = p["manifest"]["provides"]
        v = pr.get(kind) if kind in ("archetypes", "timeline") else (pr.get("symbology") or {}).get(kind)
        if v and (p["path"] / v).is_file():
            out.append(p["path"] / v)
    return out


def hint_rules(root) -> list:
    """Badge and hint rules the archive's packages add after its own (the hints.yaml `hints:` list shape)."""
    rules = []
    for kind in ("badges", "hints"):
        for f in files(root, kind):
            doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            rules += (doc.get("hints") if isinstance(doc, dict) else doc) or []
    return rules


def badge_labels(root) -> dict:
    """{badge token: the name a package gives it} from the `labels:` of the archive's packages' badge files, lock order, first wins."""
    out = {}
    for kind in ("badges", "hints"):
        for f in files(root, kind):
            doc = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            for k, v in ((doc.get("labels") if isinstance(doc, dict) else None) or {}).items():
                out.setdefault(str(k), str(v))
    return out


# ---- registries -------------------------------------------------------------------------------------
def settings_file() -> Path:
    return userdirs.config_dir() / "desktop.json"


BUILTIN = str(Path(__file__).resolve().parents[1] / "registry")    # ships with Hydra (hydra/registry): first, always, no network
BUILTIN_NAME = "Hydra"


def configured() -> list[str]:
    """The registries the person added (desktop.json); the built-in one is not among them."""
    import json
    try:
        v = json.loads(settings_file().read_text(encoding="utf-8")).get("registries", [])
    except (OSError, ValueError, AttributeError):
        return []
    return [r for r in v if isinstance(r, str) and r != BUILTIN] if isinstance(v, list) else []


def registries() -> list[str]:
    """The built-in registry first, then the configured ones."""
    return [BUILTIN, *configured()]


def set_registries(rows: list[str]) -> None:
    import json
    f = settings_file()
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data["registries"] = rows
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data, indent=1), encoding="utf-8")


def _join(base: str, rel: str) -> str:
    return base.rstrip("/") + "/" + rel if re.match(r"https?://", base) else str(Path(base) / rel)


def index(registry: str) -> list[dict]:
    """The packages a registry lists: {name, version, sha256, licence, provides, ..., url}."""
    try:
        doc = yaml.safe_load(fetch_bytes(_join(registry, "index.yaml")).decode("utf-8")) or {}
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise PackageError(f"{registry}: no readable index.yaml ({exc})") from None
    rows = doc.get("packages") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        raise PackageError(f"{registry}/index.yaml: a `packages:` list")
    out = []
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("path"), str) or not NAME.fullmatch(str(r.get("name"))):
            raise PackageError(f"{registry}/index.yaml: each package needs name and path")
        safe_path(r["path"])
        out.append({**r, "url": _join(registry, r["path"]), "registry": registry})
    return out


def search(query: str = "", regs=None) -> list[dict]:
    q = query.lower()
    out = []
    for reg in regs if regs is not None else registries():
        for r in index(reg):
            if q in (r["name"] + " " + str(r.get("description", ""))).lower():
                out.append(r)
    return out


def _from_registries(name, regs=None) -> dict:
    got = [r for r in search(name, regs) if r["name"] == name]
    if not got:
        raise PackageError(f"{name}: not in any registry")
    return sorted(got, key=lambda r: str(r["version"]))[-1]


def write_index(folder, featured=()) -> Path:
    """index.yaml for the .hydrapkg files in a folder (a registry to share). `featured`: names the Bazaar leads with."""
    folder = Path(folder)
    rows = []
    for f in sorted(folder.glob("*" + EXT)):
        data = f.read_bytes()
        doc, text, _ = read_zip(data)
        rows.append({"name": doc["name"], "version": doc["version"], "sha256": manifest_sha(text),
                     "description": doc.get("description", ""), "licence": doc["licence"],
                     "attribution": doc.get("attribution", ""), "depends": doc.get("depends", []),
                     "provides": sorted(k for k in doc["provides"] if doc["provides"][k]), "path": f.name,
                     "size": len(data), **{k: doc[k] for k in ("title", "summary", "publisher", "tags", "category", "shelves", "preview") if doc.get(k)},
                     **({"featured": True} if doc["name"] in featured else {})})
    out = folder / "index.yaml"
    out.write_text(yaml.safe_dump({"packages": rows}, sort_keys=False, allow_unicode=True), encoding="utf-8")
    return out


def sync(root, regs=None, say=print) -> list[str]:
    """Fetch what the archive's lock names and this machine lacks, checking each against the locked sha256."""
    done = []
    for r in read_lock(root):
        if find(r["name"], scope=r["scope"], root=root, sha=r["sha256"]) or _vendored(root, r):
            continue
        ent = next((x for x in search(r["name"], regs) if x["name"] == r["name"] and x.get("sha256") == r["sha256"]), None)
        if not ent:
            raise PackageError(f"{r['name']} {r['version']} ({r['sha256'][:12]}): no registry holds these bytes")
        row = install(ent["url"], scope=r["scope"], root=root)
        if row["sha256"] != r["sha256"]:
            raise PackageError(f"{r['name']}: fetched bytes do not match the lock (refused)")
        done.append(f"{r['name']} {r['version']}")
    return done


def state(root=None, regs=None) -> list[dict]:
    """The Bazaar's rows: each registry package with whether THIS archive's lock names it and which version
    (`installed`) and whether the store holds its bytes (`stored`). No archive: nothing is installed."""
    try:
        locked = {r["name"]: r for r in read_lock(root)} if root else {}
    except (PackageError, OSError, yaml.YAMLError):
        locked = {}
    held = {p["name"] for p in installed(root)}
    out = []
    for r in search("", regs):
        l = locked.get(r["name"])
        cur = bool(l) and l["sha256"] == r.get("sha256")
        out.append({**r, "installed": [str(l["version"])] if l else [], "current": cur, "update": bool(l) and not cur,
                    "stored": r["name"] in held})
    return out

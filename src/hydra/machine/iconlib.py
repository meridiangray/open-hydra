"""iconlib.py — the machine's icon library: Tabler Icons and game-icons.net, fetched once, never into an archive.

    python -m hydra.machine.iconlib fetch     download both sets, check them against their pinned hashes, unpack them
    python -m hydra.machine.iconlib status    what is there (sets, counts, sizes)

Nothing is fetched while a page is drawn; only `fetch` goes to the network (as hydra.wiki.look.mapvendor does for the map).

    tabler   MIT           @tabler/icons {TABLER}: the outline set (`tabler:home`) and, where it exists, the filled
                           one (`tabler:home-filled`). The npm tarball, checked against the integrity hash npm publishes.
    game     CC BY 3.0     game-icons.net, the `game-icons/icons` GitHub repository at one commit, checked by sha256.
                           `game:spell-book`. Black-on-white squares there; here each has no background and takes the
                           text colour (fill=currentColor). Credit the author: `author("game:spell-book")`.

They live in `library_dir()` = `<userdirs.config_dir()>/iconlib/` (on Windows `%APPDATA%\\Hydra\\iconlib`):

    iconlib/tabler/<name>.svg, <name>-filled.svg, LICENSE-tabler.txt
    iconlib/game/<name>.svg, authors.json ({name: author}), LICENSE-game-icons.txt
    iconlib/VERSIONS.txt

wiki/icons.py looks a prefixed name up here (the archive's own, its backdrop's and this machine's icons never have a
colon); wiki/symbology.py's picker searches it and copies the chosen file into the archive's resources/icons/
(`import_to`), so an archive stays self-contained: `tabler-home.svg`, `game-spell-book.svg`.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import tarfile
import urllib.request
import zipfile
from pathlib import Path
from hydra.machine import userdirs
from hydra.archive import layout

TABLER = "3.52.0"
TABLER_URL = f"https://registry.npmjs.org/@tabler/icons/-/icons-{TABLER}.tgz"
TABLER_INTEGRITY = "sha512-dldKlJNfO/gZnGLcIY0X2EFFKIMGwL/rEvTqglvBgAPFiwj9pZOCN5V3Sf0Gyjq6foX4VQmLdOmsS4w5FdWKAw=="
GAME_COMMIT = "82d948812bfe3f269ef8f731dcdb07b08160edc4"          # game-icons/icons master, 2026-04-23
GAME_URL = f"https://github.com/game-icons/icons/archive/{GAME_COMMIT}.zip"
GAME_SHA256 = "2b6f10a39898bd4dcb6b5590453821f7d88c5fff4f149de237b7ee183d579f01"   # of that commit's archive zip

PREFIXES = ("tabler", "game")
NAME = re.compile(r"(tabler|game):([a-z0-9][a-z0-9-]*)")
SAFE = re.compile(r"[a-z0-9][a-z0-9-]*")
GAME_NOTICE = "Icons by Lorc, Delapouite and contributors, game-icons.net, CC BY 3.0 (https://creativecommons.org/licenses/by/3.0/)"
_cache: dict = {}


def library_dir() -> Path:
    return userdirs.config_dir() / "iconlib"


def split(name: str) -> tuple[str, str] | None:
    m = NAME.fullmatch(name or "")
    return (m.group(1), m.group(2)) if m else None


def path(name: str) -> Path | None:
    """The library file for `tabler:home` / `game:spell-book`, or None (not fetched, or no such icon)."""
    got = split(name)
    if not got:
        return None
    f = library_dir() / got[0] / f"{got[1]}.svg"
    return f if f.is_file() else None


def available() -> bool:
    return (library_dir() / "VERSIONS.txt").is_file()


def authors() -> dict:
    f = library_dir() / "game" / "authors.json"
    if "authors" not in _cache or _cache.get("authors_at") != str(f):
        try:
            _cache["authors"] = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _cache["authors"] = {}
        _cache["authors_at"] = str(f)
    return _cache["authors"]


def author(name: str) -> str:
    """Who drew a `game:` icon ("" for a Tabler one or an unknown name)."""
    got = split(name)
    return authors().get(got[1], "") if got and got[0] == "game" else ""


def names(prefix: str | None = None) -> list[str]:
    out = []
    for p in ([prefix] if prefix else PREFIXES):
        d = library_dir() / p
        if d.is_dir():
            out += [f"{p}:{f.stem}" for f in sorted(d.glob("*.svg"))]
    return out


def search(query: str, limit: int = 120) -> list[str]:
    """Names matching every word of `query` (both sets; Tabler first, prefix words count: `game spell`)."""
    words = [w for w in re.split(r"[\s:_-]+", (query or "").lower()) if w]
    if not words:
        return []
    if "all" not in _cache or _cache.get("all_at") != str(library_dir()):
        _cache["all"], _cache["all_at"] = names(), str(library_dir())
    out = []
    for n in _cache["all"]:
        hay = n.replace(":", " ").replace("-", " ")
        if all(w in hay for w in words):
            out.append(n)
    out.sort(key=lambda n: (not all(any(t.startswith(w) for t in re.split(r"[:-]", n)) for w in words), len(n)))
    return out[:limit]


def tidy(svg: str, prefix: str) -> str:
    """One library file ready to inline: 24x24 attributes, class `ico`, no comment; a game icon without its black
    square, filled with the text colour."""
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S).strip()
    if prefix == "game":
        svg = re.sub(r"<path d=\"M0 0h512v512H0z\"[^>]*/?>(</path>)?", "", svg)
        svg = re.sub(r"\sfill=\"#fff(fff)?\"", ' fill="currentColor"', svg)
        svg = re.sub(r"<svg\b", '<svg width="24" height="24" fill="currentColor"', svg, count=1) if 'width="' not in svg.split(">", 1)[0] else svg
        svg = re.sub(r"(<svg\b[^>]*?)\sstyle=\"[^\"]*\"", r"\1", svg, count=1)
    return svg


def import_to(root, name: str, source=None) -> str:
    """Copy one library icon into the archive's resources/icons/ as `tabler-home` / `game-spell-book`; returns that
    file name (no .svg). The attribution a licence asks for travels in the file (a comment inlining strips) and, for
    game-icons.net, in a LICENSE-game-icons.txt beside it."""
    got = split(name)
    f = path(name)
    if not got or not f:
        raise ValueError(f"no icon '{name}' in this machine's icon library (python -m hydra.machine.iconlib fetch)")
    token = f"{got[0]}-{got[1]}"
    dest = Path(root) / layout.RESOURCES_DIR / "icons"
    dest.mkdir(parents=True, exist_ok=True)
    text = re.sub(r'\s*<path stroke="none" d="M0 0h24v24H0z" fill="none" ?/>', "", f.read_text(encoding="utf-8")).strip()
    if got[0] == "game":
        who = author(name)
        note = f"<!-- game-icons.net{f', by {who}' if who else ''}, CC BY 3.0 -->\n"
        (dest / "LICENSE-game-icons.txt").write_text(GAME_NOTICE + "\nEach file credits its author in its first line.\n", encoding="utf-8")
    else:
        note = f"<!-- tabler icons {TABLER} - MIT -->\n"
        if not (dest / "LICENSE-tabler.txt").is_file():
            (dest / "LICENSE-tabler.txt").write_text(_tabler_licence(), encoding="utf-8")
    (dest / f"{token}.svg").write_text(note + text + "\n", encoding="utf-8")
    return token


def _tabler_licence() -> str:
    f = library_dir() / "tabler" / "LICENSE-tabler.txt"
    return f.read_text(encoding="utf-8") if f.is_file() else "Tabler Icons, MIT License (https://github.com/tabler/tabler-icons/blob/main/LICENSE)\n"


def _get(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "hydra-iconlib"}), timeout=300) as r:
        return r.read()


def _fetch_tabler(dest: Path) -> int:
    blob = _get(TABLER_URL)
    algo, want = TABLER_INTEGRITY.split("-", 1)
    if base64.b64encode(hashlib.new(algo, blob).digest()).decode() != want:
        raise RuntimeError(f"@tabler/icons {TABLER}: the download does not match its published {algo} hash")
    out = dest / "tabler"
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tf:
        for m in tf.getmembers():
            if not m.isfile():
                continue
            if m.name == "package/LICENSE":
                (out / "LICENSE-tabler.txt").write_bytes(tf.extractfile(m).read())
                continue
            got = re.fullmatch(r"package/icons/(outline|filled)/([a-z0-9-]+)\.svg", m.name)
            if got:
                name = got.group(2) + ("-filled" if got.group(1) == "filled" and not got.group(2).endswith("-filled") else "")
                (out / f"{name}.svg").write_text(tidy(tf.extractfile(m).read().decode("utf-8"), "tabler") + "\n", encoding="utf-8")
                n += 1
    return n


def _fetch_game(dest: Path) -> int:
    blob = _get(GAME_URL)
    digest = hashlib.sha256(blob).hexdigest()
    if GAME_SHA256 and digest != GAME_SHA256:
        raise RuntimeError(f"game-icons {GAME_COMMIT[:8]}: the download's sha256 {digest} is not the pinned {GAME_SHA256}")
    out = dest / "game"
    out.mkdir(parents=True, exist_ok=True)
    who: dict = {}
    n = 0
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        for info in sorted(z.infolist(), key=lambda i: i.filename):
            got = re.fullmatch(r"[^/]+/([^/]+)/([a-z0-9-]+)\.svg", info.filename)
            if got and got.group(2) not in who:
                who[got.group(2)] = got.group(1).replace("-", " ").title()
                (out / f"{got.group(2)}.svg").write_text(tidy(z.read(info).decode("utf-8"), "game") + "\n", encoding="utf-8")
                n += 1
            elif info.filename.count("/") == 1 and info.filename.endswith("/license.txt"):
                (out / "LICENSE-game-icons.txt").write_text(GAME_NOTICE + "\n\n" + z.read(info).decode("utf-8"), encoding="utf-8")
    (out / "authors.json").write_text(json.dumps(who, sort_keys=True), encoding="utf-8")
    if not (out / "LICENSE-game-icons.txt").is_file():
        (out / "LICENSE-game-icons.txt").write_text(GAME_NOTICE + "\n", encoding="utf-8")
    print(f"game-icons sha256 {digest}")
    return n


def fetch(dest: Path | None = None) -> Path:
    dest = Path(dest) if dest else library_dir()
    dest.mkdir(parents=True, exist_ok=True)
    t = _fetch_tabler(dest)
    g = _fetch_game(dest)
    (dest / "VERSIONS.txt").write_text(f"tabler {TABLER} ({t} files, MIT)\ngame-icons {GAME_COMMIT} ({g} files, CC BY 3.0)\n", encoding="utf-8")
    _cache.clear()
    return dest


def status() -> dict:
    base = library_dir()
    out = {"path": str(base), "fetched": available()}
    for p in PREFIXES:
        d = base / p
        fs = list(d.glob("*.svg")) if d.is_dir() else []
        out[p] = {"icons": len(fs), "bytes": sum(f.stat().st_size for f in fs)}
    return out


def main(argv=None) -> int:
    import sys
    args = list(sys.argv[1:] if argv is None else argv)
    cmd = args[0] if args else "status"
    if cmd == "fetch":
        print(f"fetching Tabler Icons {TABLER} and game-icons.net {GAME_COMMIT[:8]} into {library_dir()} ...")
        fetch()
    elif cmd != "status":
        print("usage: python -m hydra.machine.iconlib fetch|status")
        return 2
    s = status()
    print(f"{s['path']}  ({'fetched' if s['fetched'] else 'not fetched: run  python -m hydra.machine.iconlib fetch'})")
    for p in PREFIXES:
        print(f"  {p:7} {s[p]['icons']:6} icons  {s[p]['bytes'] / 1e6:6.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

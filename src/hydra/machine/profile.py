"""profile.py — the person using this machine: a code name, a name, a handle, a bio, a portrait, a few fields, badges.

    load()      the profile (made on first use, with a generated code name and no name)
    author()    "Name (@handle)", else "Name", else the code name: what a save is signed with
    save(data)  checked and written; ValueError says what is wrong
    reroll()    a new code name
    set_portrait(data) / portrait_path(name)   the picture, kept beside the profile

Per machine user, in `userdirs.config_dir()`: `profile.json` and `profile/` (the portrait). It is never part of an
archive, a pack or history, and nothing here reads the network.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from pathlib import Path
from hydra.machine import userdirs

# Code names: a light-and-colour word with a bird, tree, star or stream. Nothing military, secret-service, violent,
# political, religious or bodily, and no word that reads as a rank or a role.
ADJECTIVES = (
    "amber", "azure", "balmy", "breezy", "bright", "bronze", "calm", "chalk", "clay", "cloudy", "cobalt", "copper",
    "coral", "crisp", "dappled", "dawn", "dewy", "dusky", "fawn", "flint", "frosty", "gentle", "glass", "golden",
    "granite", "hazel", "hazy", "indigo", "ivory", "jade", "lilac", "linen", "marble", "mellow", "misty", "mossy",
    "moonlit", "olive", "opal", "pearl", "plum", "quiet", "rainy", "russet", "saffron", "sage", "silver", "slate",
    "snowy", "starlit", "sunny", "teal", "tidal", "umber", "velvet", "violet", "windy", "wintry", "woven", "zesty")
NOUNS = (
    "alder", "altair", "aspen", "avocet", "beck", "birch", "brook", "capella", "cedar", "cove", "crane", "curlew",
    "deneb", "egret", "elm", "estuary", "finch", "fir", "fjord", "glen", "pine", "heron", "ibis", "juniper",
    "kingfisher", "lagoon", "lark", "larch", "linden", "linnet", "lyra", "maple", "martin", "meadow", "mira", "oak",
    "quince", "osprey", "pipit", "plover", "rigel", "rill", "robin", "rowan", "sirius", "sparrow", "spruce", "spring",
    "stream", "swallow", "swan", "tarn", "tern", "thrush", "vega", "willow", "wren", "wood", "brae", "dale")

NAME_MAX, HANDLE_MAX, BIO_MAX = 80, 40, 500
FIELDS_MAX, LABEL_MAX, VALUE_MAX, BADGES_MAX = 20, 40, 300, 12
PORTRAIT_MAX = 2 << 20
KINDS = ("text", "link", "email", "website", "x", "github", "linkedin", "mastodon", "bluesky", "youtube", "instagram")
HOSTS = {"x": ("x.com", "twitter.com"), "github": ("github.com",), "linkedin": ("linkedin.com",),
         "bluesky": ("bsky.app",), "youtube": ("youtube.com", "youtu.be"), "instagram": ("instagram.com",)}
IMAGES = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg", b"GIF87a": "gif", b"GIF89a": "gif"}

_HANDLE = re.compile(r"[A-Za-z0-9_.-]+")
_URL = re.compile(r"https?://[^\s/$.?#][^\s]*", re.I)
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_FEDI = re.compile(r"@[\w.-]+@[\w-]+(?:\.[\w-]+)+")
_PORTRAIT = re.compile(r"portrait-[0-9a-f]{8}\.(?:png|jpg|gif|webp)")
_TOKEN = re.compile(r"[A-Za-z0-9+/_=-]{32,}")
_SECRET = re.compile(r"(?:-----BEGIN [A-Z ]*PRIVATE KEY|\b(?:sk|pk|ghp|gho|xox[bp]|AKIA|AIza)[-_A-Za-z0-9]{16,}"
                     r"|\b(?:password|passwd|secret|api[_ -]?key|token)\s*[:=])", re.I)


def path() -> Path:
    return userdirs.config_dir() / "profile.json"


def folder() -> Path:
    return path().with_name("profile")


def codename(seed: str) -> str:
    """The code name a seed makes, "Amber Heron": the same seed always gives the same name."""
    n = int(seed, 16)
    return f"{ADJECTIVES[n % len(ADJECTIVES)].title()} {NOUNS[(n // len(ADJECTIVES)) % len(NOUNS)].title()}"


def detect(value: str) -> str:
    """The kind a typed value looks like: a network's URL or handle, an email, a website, else text."""
    v = (value or "").strip()
    if _URL.fullmatch(v):
        host = re.sub(r"^www\.", "", v.split("//", 1)[1].split("/", 1)[0].lower())
        for kind, hosts in HOSTS.items():
            if any(host == h or host.endswith("." + h) for h in hosts):
                return kind
        return "website"
    if _FEDI.fullmatch(v):
        return "mastodon"
    if re.fullmatch(r"@[\w-]+(?:\.[\w-]+)*\.bsky\.social", v):
        return "bluesky"
    if _EMAIL.fullmatch(v):
        return "email"
    return "text"


def _blank() -> dict:
    return {"codename": "", "name": "", "handle": "", "bio": "", "portrait": "", "fields": [], "badges": []}


def _write(doc: dict) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".profile-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2, ensure_ascii=False)
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _read() -> dict:
    try:
        doc = json.loads(path().read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else {}
    except (OSError, ValueError):
        return {}


def load() -> dict:
    """The profile; the first call makes the file, with a generated code name and no name."""
    doc = _read()
    seed = doc.get("seed")
    fresh = not (isinstance(seed, str) and re.fullmatch(r"[0-9a-f]{8}", seed))
    if fresh:
        seed = secrets.token_hex(4)
    out = {**_blank(), **{k: v for k, v in doc.items() if k in _blank()}, "seed": seed}
    out["codename"] = codename(seed)
    if fresh or not path().is_file():
        _write(out)
    return out


def _clean(text, limit: int, what: str, multiline: bool = False) -> str:
    if text is None:
        return ""
    if not isinstance(text, str):
        raise ValueError(f"{what} must be text")
    text = text.replace("\r\n", "\n").strip()
    if len(text) > limit:
        raise ValueError(f"{what} is longer than {limit} characters")
    if re.search(r"[\x00-\x08\x0b-\x1f]" if multiline else r"[\x00-\x1f]", text):
        raise ValueError(f"{what} has control characters")
    if _SECRET.search(text) or (_TOKEN.search(text) and not _URL.search(text)):
        raise ValueError(f"{what} looks like a secret")
    return text


def _field(f) -> dict:
    if not isinstance(f, dict):
        raise ValueError("a field is a label and a value")
    label = _clean(f.get("label"), LABEL_MAX, "label")
    value = _clean(f.get("value"), VALUE_MAX, "value")
    if not label and not value:
        return {}
    kind = f.get("kind") or "text"
    if kind not in KINDS:
        raise ValueError(f"unknown kind: {kind}")
    if kind in ("link", "website") and value and not _URL.fullmatch(value):
        raise ValueError(f"{label or 'link'}: a link starts with https://")
    if kind == "email" and value and not _EMAIL.fullmatch(value):
        raise ValueError(f"{label or 'email'}: not an email address")
    if kind in HOSTS and value and not (_URL.fullmatch(value) or re.fullmatch(r"@?[\w.-]+", value)):
        raise ValueError(f"{label or kind}: a handle or a link")
    if kind == "mastodon" and value and not (_FEDI.fullmatch(value) or _URL.fullmatch(value)):
        raise ValueError(f"{label or kind}: @name@server or a link")
    return {"label": label, "value": value, "kind": kind}


def save(data: dict) -> dict:
    """Check `data` and write it; returns the saved profile. The code name and seed are not editable here (reroll)."""
    if not isinstance(data, dict):
        raise ValueError("the profile is an object")
    cur = load()
    handle = _clean(data.get("handle"), HANDLE_MAX + 1, "handle").removeprefix("@")
    if handle and not _HANDLE.fullmatch(handle):
        raise ValueError("a handle is letters, digits, . _ -")
    fields = data.get("fields") or []
    if not isinstance(fields, list) or len(fields) > FIELDS_MAX:
        raise ValueError(f"at most {FIELDS_MAX} fields")
    badges = data.get("badges") or []
    if not isinstance(badges, list) or len(badges) > BADGES_MAX or not all(
            isinstance(b, str) and re.fullmatch(r"[a-z0-9-]+", b) for b in badges):
        raise ValueError(f"at most {BADGES_MAX} badges")
    portrait = data.get("portrait", cur["portrait"]) or ""
    if portrait and not (_PORTRAIT.fullmatch(portrait) and (folder() / portrait).is_file()):
        raise ValueError("unknown portrait")
    doc = {"name": _clean(data.get("name"), NAME_MAX, "name"), "handle": handle,
           "bio": _clean(data.get("bio"), BIO_MAX, "bio", multiline=True), "portrait": portrait,
           "fields": [x for x in (_field(f) for f in fields) if x], "badges": list(dict.fromkeys(badges)),
           "seed": cur["seed"]}
    _write(doc)
    _sweep(portrait)
    return load()


def reroll() -> dict:
    """A new code name (never the same as now)."""
    cur = load()
    seed = cur["seed"]
    while codename(seed) == cur["codename"]:
        seed = secrets.token_hex(4)
    _write({**{k: v for k, v in cur.items() if k != "codename"}, "seed": seed})
    return load()


def author() -> str:
    p = load()
    who = p["name"] or p["codename"]
    return f"{who} (@{p['handle']})" if p["handle"] else who


def set_portrait(data: bytes) -> str:
    """Keep an image (PNG, JPEG, GIF or WebP, up to 2 MiB) as the portrait; the file name goes in the profile on save."""
    if not data or len(data) > PORTRAIT_MAX:
        raise ValueError("a portrait is an image up to 2 MB")
    ext = next((e for magic, e in IMAGES.items() if data.startswith(magic)), "")
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = "webp"
    if not ext:
        raise ValueError("a portrait is a PNG, JPEG, GIF or WebP image")
    name = f"portrait-{secrets.token_hex(4)}.{ext}"
    folder().mkdir(parents=True, exist_ok=True)
    (folder() / name).write_bytes(data)
    return name


def portrait_path(name: str) -> Path | None:
    f = folder() / name
    return f if _PORTRAIT.fullmatch(name or "") and f.is_file() else None


def _sweep(keep: str) -> None:
    """Drop portraits the profile no longer points at (a replaced or removed picture)."""
    for f in folder().glob("portrait-*") if folder().is_dir() else ():
        if f.name != keep:
            f.unlink(missing_ok=True)

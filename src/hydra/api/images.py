"""api/images.py — giving entities an image: `link_image` adds a hints.yaml rule (and a credit beside the image).
Moved from hydra-mcp (plans/imports.md I2c); `hydra_mcp.core` re-exports these names. Image folders and the rule writer are
`hydra.shape.hints`."""

import json
import re
from pathlib import Path

from hydra.archive import history, layout
from hydra.api import hooks
from hydra.api.errors import IngestError
from hydra.api.records import _built
from hydra.api.sources import AGENT
from hydra.shape import hints

ANSI = re.compile(r"\x1b\[[0-9;]*m")


def credit_sidecar(credit: dict | None) -> dict | None:
    """The `<image>.credit.json` a credit {author, licence, url, licence_url?} becomes (the keys the portrait import
    writes and the page's credit line reads: artist, licence, licence_url, commons); None when there is no credit."""
    if not credit:
        return None
    if not isinstance(credit, dict):
        raise IngestError("credit is {author, licence, url}: the image's author, its licence and the page it came from")
    extra = sorted(set(credit) - {"author", "licence", "url", "licence_url"})
    if extra:
        raise IngestError(f"credit has no field {', '.join(extra)}; it is {{author, licence, url, licence_url}}")
    out = {}
    for src, dst in (("author", "artist"), ("licence", "licence"), ("url", "commons"), ("licence_url", "licence_url")):
        v = str(credit.get(src) or "").strip()
        if v:
            if src in ("url", "licence_url") and not re.match(r"https?://\S+$", v):
                raise IngestError(f"credit {src} must be an http(s) address, not {v!r}")
            out[dst] = v
    if not out:
        raise IngestError("credit is empty: give the author, the licence and/or the url the image came from")
    return out


def link_image(root: Path, image: str, kind: str, match: dict, confirm: bool = False, credit: dict | None = None,
               step: bool = True) -> dict:
    """Preview (default) or add a hints.yaml rule giving every entity `match` picks
    an image: `kind` is portrait, thumb (an icon) or logo. Images are never in
    records; this is the one way they get in, and only the archive's owner approves.
    `credit` {author, licence, url}: written beside the image as `<image>.credit.json`, which the page shows under
    the picture. `step`: take the history step (link_images takes one for all)."""
    sidecar = credit_sidecar(credit)
    if kind not in hints.FOLDER:
        raise IngestError(f"kind must be one of: {', '.join(hints.FOLDER)} (thumb is an icon)")
    match = {k: v for k, v in (match or {}).items() if v}
    if not match:
        raise IngestError("say which entities: `entity` (one entry), or schema, position, titled and/or name")
    path = Path(str(image or "").strip())
    if not str(image or "").strip():
        raise IngestError("give the image's full path")
    out = {"image": str(path), "kind": kind, "match": match, "added": False}
    if sidecar:
        out["credit"] = sidecar
    if not confirm:
        try:
            if not path.is_file() and not (root / layout.RESOURCES_DIR / path).is_file():
                raise IngestError(f"{path} not found")
            if path.suffix.lower() not in hints.IMAGE_TYPES:
                raise IngestError(f"{path.name} is not an image ({', '.join(hints.IMAGE_TYPES)})")
        except OSError as e:
            raise IngestError(str(e)) from None
        return {**out, "next": "confirm with the person, then call again with confirm=true"}
    if sidecar:                                            # beside the image, before the build that reads it into the pages
        try:
            rel = hints.place_image(root, path, kind)
        except SystemExit as e:
            raise IngestError(str(e.code).removeprefix("hydra: ")) from None
        side = root / layout.RESOURCES_DIR / f"{rel}.credit.json"
        side.write_text(json.dumps({**_read_credit(side), **sidecar}, ensure_ascii=False, indent=1), encoding="utf-8")
    lines: list[str] = []
    try:
        hints.set_rule(root, kind, path, {**match, **({"titled": {"contains": match["titled"]}} if "titled" in match else {})},
                       not _built(root), lines.append)    # an archive with nothing built has nothing to rebuild
    except SystemExit as e:
        raise IngestError(str(e.code).removeprefix("hydra: ")) from None
    hooks.emit("log", root, f"link_image {kind}: {match}")
    snap = history.auto(root, f"hydra-mcp link_image {kind}", who=AGENT) if step else None
    return {**out, "added": True, "result": [ANSI.sub("", l) for l in lines], **({"snapshot": snap} if snap else {})}


def _read_credit(f: Path) -> dict:
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


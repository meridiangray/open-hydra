"""media/store.py — the S3-shaped interface and its `folder` backend.

A store holds objects named by the SHA-256 of their bytes. `FolderStore(dir)` keeps each as `<dir>/<sha256>.<ext>`
(the extension carries the content type, so the folder stays plain files a person can open) and an optional
`<file>.credit.json` beside it: {artist, licence, licence_url, commons}, which the page shows under the picture."""
from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Iterator

from hydra.archive import layout

KEY = re.compile(r"[0-9a-f]{64}")
CREDIT = ".credit.json"
CHUNK = 1 << 20
TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".svg": "image/svg+xml",
         ".webp": "image/webp", ".pdf": "application/pdf", ".mp4": "video/mp4", ".webm": "video/webm"}


@dataclass(frozen=True)
class Meta:
    key: str            # sha256, hex
    size: int
    type: str           # media type
    name: str           # `<key>.<ext>`: what a page or a URL calls it


def sha256_of(data: bytes | Path) -> str:
    h = hashlib.sha256()
    if isinstance(data, (bytes, bytearray)):
        h.update(data)
    else:
        with open(data, "rb") as f:
            while chunk := f.read(CHUNK):
                h.update(chunk)
    return h.hexdigest()


def _ext(name: str = "", content_type: str | None = None) -> str:
    ext = Path(name).suffix.lower()
    if ext:
        return ext
    return (mimetypes.guess_extension(content_type or "") or "").replace(".jpe", ".jpg")


def type_of(ext: str) -> str:
    return TYPES.get(ext.lower()) or mimetypes.types_map.get(ext.lower()) or "application/octet-stream"


def name_of(data: bytes | Path, name: str = "", content_type: str | None = None) -> str:
    """The name `put` gives these bytes: `<sha256>.<ext>`; a path brings its own extension."""
    return f"{sha256_of(data)}{_ext(name or (data.name if isinstance(data, Path) else ''), content_type)}"


def key_of_name(name: str) -> str | None:
    """The key in `<sha256>.<ext>` (or a bare key); None when `name` is not one."""
    stem = Path(str(name).replace("\\", "/")).name.split(".", 1)[0]
    return stem if KEY.fullmatch(stem) else None


class MediaStore(ABC):
    """put / get / head / list / delete by key. Another backend implements these five and `credit`."""

    @abstractmethod
    def put(self, data: bytes | Path, name: str = "", content_type: str | None = None, credit: dict | None = None) -> Meta: ...

    @abstractmethod
    def get(self, key: str, start: int = 0, end: int | None = None) -> bytes:
        """The bytes, or the byte range [start, end) (like an S3 range read). KeyError when the key is absent."""

    @abstractmethod
    def head(self, key: str) -> Meta | None: ...

    @abstractmethod
    def list(self, prefix: str = "") -> Iterator[Meta]: ...

    @abstractmethod
    def delete(self, key: str) -> bool: ...

    @abstractmethod
    def credit(self, key: str) -> dict: ...


class FolderStore(MediaStore):
    def __init__(self, folder: Path | str):
        self.folder = Path(folder)

    def _file(self, key: str) -> Path | None:
        key = key_of_name(key) or ""
        if not key or not self.folder.is_dir():
            return None
        return next((f for f in sorted(self.folder.glob(f"{key}.*")) if not f.name.endswith(CREDIT)), None) \
            or (self.folder / key if (self.folder / key).is_file() else None)

    def path(self, key: str) -> Path | None:
        """Where the folder keeps this key (for a caller that must hand a file to something else), or None."""
        return self._file(key)

    def put(self, data, name="", content_type=None, credit=None) -> Meta:
        key = sha256_of(data)
        have = self._file(key)
        if have is None:
            have = self.folder / f"{key}{_ext(name or (data.name if isinstance(data, Path) else ''), content_type)}"
            have.parent.mkdir(parents=True, exist_ok=True)
            tmp = have.with_name(f"{have.name}.{os.getpid()}.tmp")
            if isinstance(data, Path):
                with open(data, "rb") as s, open(tmp, "wb") as d:
                    while chunk := s.read(CHUNK):
                        d.write(chunk)
            else:
                tmp.write_bytes(bytes(data))
            os.replace(tmp, have)
        if credit:
            side = have.with_name(have.name + CREDIT)
            side.write_text(json.dumps({**self.credit(key), **credit}, ensure_ascii=False, indent=1), encoding="utf-8")
        return self._meta(have)

    def get(self, key, start=0, end=None) -> bytes:
        f = self._file(key)
        if f is None:
            raise KeyError(key)
        if not start and end is None:
            return f.read_bytes()
        with open(f, "rb") as h:
            h.seek(start)
            return h.read(-1 if end is None else max(0, end - start))

    def head(self, key) -> Meta | None:
        f = self._file(key)
        return self._meta(f) if f else None

    def list(self, prefix="") -> Iterator[Meta]:
        if self.folder.is_dir():
            for f in sorted(self.folder.iterdir()):
                if f.is_file() and not f.name.endswith((CREDIT, ".tmp")) and key_of_name(f.name) and f.name.startswith(prefix):
                    yield self._meta(f)

    def delete(self, key) -> bool:
        f = self._file(key)
        if f is None:
            return False
        f.with_name(f.name + CREDIT).unlink(missing_ok=True)
        f.unlink()
        return True

    def credit(self, key) -> dict:
        f = self._file(key)
        return credit_of(f) if f else {}

    @staticmethod
    def _meta(f: Path) -> Meta:
        return Meta(key_of_name(f.name) or f.name, f.stat().st_size, type_of(f.suffix), f.name)


def archive_store(root: Path | str) -> FolderStore:
    """The archive's own media: `.hydra/resources/media/`."""
    return FolderStore(Path(root) / layout.MEDIA_DIR)


def derived_store(root: Path | str) -> FolderStore:
    """What the build leaves for the wiki to serve: `universe/.parsed/media/` (rebuilt with the pages)."""
    return FolderStore(Path(root) / layout.UNIVERSE_MEDIA)


def resource_path(meta: Meta) -> str:
    """Where a rule in hints.yaml names this object: its path inside `.hydra/resources/` (`media/<sha256>.<ext>`)."""
    return f"{PurePosixPath(layout.MEDIA_DIR).relative_to(layout.RESOURCES_DIR)}/{meta.name}"


def credit_of(file: Path) -> dict:
    """The `<file>.credit.json` beside a media file, as a dict; {} when there is none or it does not read."""
    side = file.with_name(file.name + CREDIT)
    try:
        d = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}

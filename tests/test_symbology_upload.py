"""A dropped .svg / .png becomes an entry's own icon (symbology.upload): sanitised, kept in the archive's resources/icons/."""
import base64
import struct
import zlib

import pytest

from hydra.wiki.look import symbology

DIRTY = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" onload="x()" viewBox="0 0 10 10">'
         '<script>alert(1)</script><foreignObject><div/></foreignObject><style>@import url(http://e.test/a.css)</style>'
         '<g onclick="x()"><path d="M0 0h10v10z" fill="url(http://e.test/p)" stroke="currentColor"/>'
         '<use xlink:href="http://e.test/x.svg#a"/><use href="#ok"/><a href="javascript:x()"><circle r="2"/></a></g>'
         '<image href="http://e.test/i.png"/></svg>')


def png(w=2, h=2):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * w for _ in range(h))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def test_svg_is_sanitised_before_it_is_kept(tmp_path):
    token = symbology.upload(tmp_path, "types", "Person", "mine.svg", DIRTY.encode())
    assert token == "custom-type-person"
    out = (tmp_path / ".hydra" / "resources" / "icons" / f"{token}.svg").read_text(encoding="utf-8")
    for bad in ("script", "foreignObject", "style", "onload", "onclick", "javascript", "e.test", "<a "):
        assert bad not in out
    assert 'href="#ok"' in out and "<path" in out and 'stroke="currentColor"' in out and 'width="24"' in out


def test_png_is_wrapped_as_an_svg(tmp_path):
    token = symbology.upload(tmp_path, "badges", "Mayor of X", "m.png", png())
    out = (tmp_path / ".hydra" / "resources" / "icons" / f"{token}.svg").read_text(encoding="utf-8")
    assert token == "custom-badge-mayor-of-x" and out.startswith("<svg") and "data:image/png;base64," in out


@pytest.mark.parametrize("name,data,why", [
    ("a.gif", b"GIF89a", "drop an .svg or .png"),
    ("a.png", b"not a png", "not a PNG"),
    ("a.png", png() + b"\0" * 200_000, "at most 200 KB"),
    ("a.svg", b"<svg>" + b" " * 100_000 + b"</svg>", "at most 100 KB"),
    ("a.svg", b"<html></html>", "not an SVG"),
    ("a.svg", b'<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg"/>', "entities"),
])
def test_refused(tmp_path, name, data, why):
    with pytest.raises(ValueError, match=why):
        symbology.upload(tmp_path, "types", "Person", name, data)
    assert not (tmp_path / ".hydra" / "resources" / "icons").exists()


def test_needs_an_entry(tmp_path):
    with pytest.raises(ValueError):
        symbology.upload(tmp_path, "nope", "Person", "a.svg", b"<svg/>")

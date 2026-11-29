"""build.py: the Bazaar package hydra/military-insignia-saudi-arabia, made from Wikipedia's "Military ranks of Saudi Arabia".

    ..\\..\\..\\hydra-venv\\Scripts\\python.exe hydra-git/packages/military-insignia-saudi-arabia/build.py [--refresh] [--no-registry]

Fetches the page (Wikipedia API `action=parse`) and the Commons file records once into cache/, then works offline:
  1. reads every rank table (officers, the special appointment, other ranks) into a rank list per branch;
  2. gives each rank its common English name and aliases from ALIASES below (the one alias table);
  3. writes pkg/ (manifest, ranks.yaml, rules/badges.yaml, rules/archetypes.yaml, icons/*.svg, icons/credits.yaml),
     builds pkg/../hydra-military-insignia-saudi-arabia-<version>.hydrapkg into the registry and adds its entry to index.yaml.
The page gives the Arabic names, the transliterations, the branches, the order and the insignia files. It gives no English
names and no NATO codes, so the English names are this script's, checked against the insignia file names the page uses
(17.RSA-LG = Lieutenant General). Every free Commons insignia goes in as an .svg named by its icon token, drawn in its own
colours (root attribute data-colour="full"): an SVG is tidied and flagged; a PNG is scaled down only (longest side at most
PNG_MAX, never up) and wrapped in an SVG <image> by symbology._png_as_svg, the archive's one PNG wrapper.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from html.parser import HTMLParser
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
CACHE, PKG = HERE / "cache", HERE / "pkg"
REGISTRY = HERE.parents[1] / "src" / "hydra" / "registry"
PAGE = "Military_ranks_of_Saudi_Arabia"
UA = "HydraBazaarBuilder/0.1"
NAME, VERSION = "hydra/military-insignia-saudi-arabia", "0.0.1"

# ---------------------------------------------------------------------------------------------- the alias table
# FIRST PASS, to be replaced by an ontology of military ranks later. English aliases match anywhere a title has the rank;
# transliteration aliases only where the title also names a Saudi branch or says Saudi (Amid, Liwa, Naqib are common words).
# Keyed by what the page prints as the transliteration, normalised by key(): lower case, letters only, awwal -> awal.
ENGLISH = {
    # the page's rank -> its English name, per insignia family (Army, Air Defense and Strategic Missile share one set of files)
    "LAND": {"mushir": "Field Marshal", "fariqawal": "General", "fariq": "Lieutenant General", "liwa": "Major General",
             "amid": "Brigadier General", "aqid": "Colonel", "muqaddam": "Lieutenant Colonel", "raid": "Major",
             "naqib": "Captain", "mulazimawal": "First Lieutenant", "mulazim": "Second Lieutenant",
             "rayiysruqaba": "Warrant Officer", "raqibawal": "Sergeant Major", "raqib": "Staff Sergeant",
             "wakilraqib": "Sergeant", "earif": "Corporal", "jundiunawal": "Private First Class", "jundiun": "Private"},
    "AIR": {"fariqawal": "General", "fariq": "Lieutenant General", "liwa": "Major General", "amid": "Brigadier General",
            "aqid": "Colonel", "muqaddam": "Lieutenant Colonel", "raid": "Major", "naqib": "Captain",
            "mulazimawal": "First Lieutenant", "mulazim": "Second Lieutenant",
            "rayiysruqaba": "Warrant Officer", "raqibawal": "Senior Master Sergeant", "raqib": "Master Sergeant",
            "wakilraqib": "Staff Sergeant", "earif": "Senior Airman", "jundiunawal": "Airman First Class", "jundiun": "Airman"},
    "NAVY": {"fariqawal": "Admiral", "fariq": "Vice Admiral", "liwa": "Rear Admiral", "amid": "Commodore", "aqid": "Captain",
             "muqaddam": "Commander", "raid": "Lieutenant Commander", "naqib": "Lieutenant",
             "mulazimawal": "Lieutenant Junior Grade", "mulazim": "Ensign",
             "raqibawal": "Senior Master Sergeant", "raqib": "Master Sergeant", "wakilraqib": "Staff Sergeant",
             "earif": "Corporal", "jundiunawal": "Private First Class", "jundiun": "Private"},
}
# English name -> tier (a rarity archetype below) and aliases; "." and "-" and "(" are ignored, so "Lt. Gen." is Lt Gen.
ALIASES = {
    "Field Marshal": ("field-marshal", ["Field Marshal"]),
    "General": ("general", ["General", "Gen"]),
    "Lieutenant General": ("flag", ["Lieutenant General", "Lt Gen", "Lieut General"]),
    "Major General": ("flag", ["Major General", "Maj Gen"]),
    "Brigadier General": ("flag", ["Brigadier General", "Brigadier", "Brig Gen"]),
    "Colonel": ("field", ["Colonel", "Col"]),
    "Lieutenant Colonel": ("field", ["Lieutenant Colonel", "Lt Col", "Lieut Colonel"]),
    "Major": ("field", ["Major", "Maj"]),
    "Captain": ("company", ["Captain", "Capt"]),
    "First Lieutenant": ("company", ["First Lieutenant", "1st Lieutenant", "1st Lt"]),
    "Second Lieutenant": ("company", ["Second Lieutenant", "2nd Lieutenant", "2nd Lt"]),
    "Admiral": ("general", ["Admiral", "Adm"]),
    "Vice Admiral": ("flag", ["Vice Admiral", "Vice Adm"]),
    "Rear Admiral": ("flag", ["Rear Admiral", "Rear Adm"]),
    "Commodore": ("flag", ["Commodore"]),
    "Commander": ("field", ["Commander", "Cdr"]),
    "Lieutenant Commander": ("field", ["Lieutenant Commander", "Lt Cdr"]),
    "Lieutenant": ("company", ["Lieutenant"]),
    "Lieutenant Junior Grade": ("company", ["Lieutenant junior grade", "Lt jg"]),
    "Ensign": ("company", ["Ensign"]),
    "Warrant Officer": ("enlisted", ["Warrant Officer", "Chief Warrant Officer"]),
    "Sergeant Major": ("enlisted", ["Sergeant Major", "Sgt Maj"]),
    "Staff Sergeant": ("enlisted", ["Staff Sergeant", "Staff Sgt"]),
    "Sergeant": ("enlisted", ["Sergeant", "Sgt"]),
    "Corporal": ("enlisted", ["Corporal", "Cpl"]),
    "Private First Class": ("enlisted", ["Private First Class"]),
    "Private": ("enlisted", ["Private"]),
    "Senior Master Sergeant": ("enlisted", ["Senior Master Sergeant"]),
    "Master Sergeant": ("enlisted", ["Master Sergeant"]),
    "Senior Airman": ("enlisted", ["Senior Airman"]),
    "Airman First Class": ("enlisted", ["Airman First Class"]),
    "Airman": ("enlisted", ["Airman"]),
}
TRANSLIT = {"mushir": ["Mushir"], "fariqawal": ["Fariq awwal", "Fariq awal"], "fariq": ["Fariq"], "liwa": ["Liwa"],
            "amid": ["Amid", "Ameed"], "aqid": ["Aqid", "Aqeed"], "muqaddam": ["Muqaddam", "Muqadam"], "raid": ["Raid", "Ra'id"],
            "naqib": ["Naqib"], "mulazimawal": ["Mulazim awwal", "Mulazim awal"], "mulazim": ["Mulazim"],
            "rayiysruqaba": ["Rayiys ruqaba", "Rais ruqaba"], "raqibawal": ["Raqib awwal", "Raqib awal"], "raqib": ["Raqib"],
            "wakilraqib": ["Wakil raqib"], "earif": ["Earif", "Arif"], "jundiunawal": ["Jundi awwal", "Jundiun awwal"],
            "jundiun": ["Jundi", "Jundiun"]}
# which branch (a page heading) belongs to which insignia family, and the words a title uses for it
FAMILY = {"Saudi Arabian Army": "LAND", "Royal Saudi Air Defense Forces": "LAND", "Royal Saudi Strategic Missile Force": "LAND",
          "Royal Saudi Navy": "NAVY", "Royal Saudi Air Force": "AIR"}
CONTEXT = {"LAND": r"army|land forces|ground forces|air defen[cs]e|strategic missile|missile force",
           "NAVY": r"navy|naval", "AIR": r"air force|rsaf"}
SAUDI = r"saudi|ksa"
# --- the false-positive guards. A rank counts when it opens the title or follows , ; : ( or "as", "rank of", "retired",
# "former", "late", "acting": so "Attorney General", "Secretary-General" and "Director General" never match, because
# General sits after a noun, not at the start of a clause. The rest of the guards cover what can still open a clause:
ANCHOR = r"(?:^|[,;:(–—]\s*|\b(?:as|rank of|retired|retd|ret\.|former|late|acting|then|promoted to|the)\s+)"
NOT_ORG = (r"(?!\s+(?:intelligence|authority|presidency|directorate|commission|staff|organi[sz]ation|investment|sports|assembly|"
           r"secretariat|department|administration|court|corporation|command|council|counsel|prosecution|prosecutor|manager|"
           r"union|conference|board|committee|ministry|office|inspectorate|federation|company|hospital|audit|auditing|"
           r"customs|police|security|service|services|civil|aviation|ports?|post|statistics|survey|supply)\b)")
LONGER = r"(?![\s-]+(?:general|colonel|commander|admiral|marshal|major|sergeant|sgt)\b)"     # a longer rank, not this one
GUARD = {"General": NOT_ORG, "Admiral": NOT_ORG, "Major": r"(?!\s+(?:of|shareholders?|stakeholders?|investors?|donors?|league)\b)",
         "Captain": r"(?!\s+(?:of|in)\b)", "Commander": r"(?!\s*(?:,|of\b|in[\s-]+chief|and\b|for\b))",
         "Lieutenant": r"(?!\s*\(?\s*(?:junior|j\.?\s*g)\b)", "Private": r"(?!\s+(?:sector|equity|secretary|office|bank|jet)\b)"}
SEP = r"[\s.()'’-]+"                                    # between the words of an alias
AWAL = r"(?![\s'’-]*a[w]{1,2}al)"                       # Fariq, Raqib, Mulazim, Jundi: not the "... awwal" above them


def key(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower().replace("awwal", "awal"))


def alias_rx(a: str) -> str:
    """An alias as a pattern: its words joined by dots, spaces, brackets or hyphens, a dot allowed at the end."""
    return SEP.join(re.escape(t) for t in re.findall(r"[A-Za-z0-9]+", a)) + r"\.?(?!\w)"


# ---------------------------------------------------------------------------------------------- fetching
def get(url: str, dest: Path | None = None) -> bytes:
    """The bytes of a URL, kept at `dest` (read from there next time). Waits and tries again when the site says slow down."""
    if dest and dest.is_file():
        return dest.read_bytes()
    waits = (0, 420, 600, 600, 600)       # upload.wikimedia.org lets a few files through, then answers 429 for minutes
    for i, wait in enumerate(waits):
        time.sleep(wait or 1)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=60) as r:
                data = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == len(waits) - 1:
                raise
    if dest:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    return data


def page_json(refresh=False) -> dict:
    f = CACHE / "page.json"
    if refresh:
        f.unlink(missing_ok=True)
    q = urllib.parse.urlencode({"action": "parse", "page": PAGE, "prop": "text|revid", "format": "json", "formatversion": 2})
    return json.loads(get(f"https://en.wikipedia.org/w/api.php?{q}", f))["parse"]


def commons_records(files: list[str]) -> dict:
    """{file name: imageinfo} for Commons files, 40 to a call, cached whole."""
    f = CACHE / "commons.json"
    have = json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    todo = [n for n in files if n not in have]
    for i in range(0, len(todo), 40):
        chunk = todo[i:i + 40]
        q = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, "prop": "imageinfo",
                                    "iiprop": "url|mime|extmetadata", "titles": "|".join("File:" + n for n in chunk)})
        doc = json.loads(get(f"https://commons.wikimedia.org/w/api.php?{q}"))
        by = {p["title"].removeprefix("File:").replace(" ", "_"): p for p in doc["query"]["pages"]}
        for n in chunk:
            p = by.get(n.replace(" ", "_"))
            have[n] = (p.get("imageinfo") or [None])[0] if p else None
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(have, indent=1, ensure_ascii=False), encoding="utf-8")
    return have


# ---------------------------------------------------------------------------------------------- reading the page
class Tables(HTMLParser):
    """Every table as rows of cells {text, imgs: [file names], colspan, rowspan}."""

    def __init__(self):
        super().__init__()
        self.tables, self._t, self._row, self._cell, self._skip = [], [], None, None, 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "table":
            self._t.append([])
        elif tag == "tr" and self._t:
            self._row = []
        elif tag in ("td", "th") and self._t:
            self._cell = {"text": "", "imgs": [], "colspan": int(a.get("colspan") or 1), "rowspan": int(a.get("rowspan") or 1)}
        elif tag == "img" and self._cell is not None:
            src = urllib.parse.unquote(a.get("src", "").split("?")[0])
            parts = src.split("/")
            self._cell["imgs"].append(parts[-2] if "/thumb/" in src else parts[-1])
        elif tag in ("style", "sup"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(self._cell)
            self._cell = None
        elif tag == "tr" and self._row is not None and self._t:
            self._t[-1].append(self._row)
            self._row = None
        elif tag == "table" and self._t:
            self.tables.append(self._t.pop())
        elif tag in ("style", "sup"):
            self._skip -= 1

    def handle_data(self, data):
        if self._cell is not None and not self._skip:
            self._cell["text"] += data


def split_name(text: str) -> tuple[str, str]:
    """(Arabic, transliteration) from a cell such as 'فريق أول‎‎Fariq 'awal'."""
    text = re.sub(r"[‎‏]", "", text).strip()
    m = re.match(r"^([^A-Za-z]+)(.*)$", text)
    return (m.group(1).strip(), m.group(2).strip()) if m else ("", text)


def branch_name(text: str) -> str:
    return re.sub(r"\s*(?:\[\d+\])?\s*(?:v\s*t\s*e|vt)?$", "", re.sub(r"\xa0", " ", text).strip()).strip()


def read_ranks(page: dict) -> list[dict]:
    """Every rank on the page: branch, kind (officer, special, other), order within the branch's row, Arabic, transliteration, insignia file."""
    p = Tables()
    p.feed(page["text"])
    grids = [t for t in p.tables if t and t[0] and t[0][0]["text"].strip() == "Rank group"][:3]
    kinds = ["officer", "special", "other"]
    out = []
    for kind, rows in zip(kinds, grids):
        for i, row in enumerate(rows):
            first = row[0]
            if not (first["imgs"] and re.search(r"[A-Za-z]{4}", first["text"]) and i + 1 < len(rows)):
                continue
            branch = branch_name(first["text"])
            pics = [c for c in row[1:] if not (c["rowspan"] > 1 and not c["imgs"])]       # the tall empty cells are spacers
            names = rows[i + 1]
            for n, c in enumerate(names):
                arabic, translit = split_name(c["text"])
                pic = pics[n] if n < len(pics) else {"imgs": []}
                img = next((x for x in pic["imgs"] if not x.startswith("Blank.")), None)
                out.append({"branch": branch, "kind": kind, "order": n + 1, "arabic": arabic, "translit": translit, "file": img})
    return out


# ---------------------------------------------------------------------------------------------- the insignia files
PNG_MAX = 128                       # a PNG insignia is scaled down to this many pixels on its longer side, never up
FULL = 'data-colour="full"'         # the flag wiki/look/icons.py reads: draw this icon as it is, never recoloured


def read_png(data: bytes) -> tuple[int, int, list[bytes]]:
    """(width, height, rows of RGBA bytes) of a PNG of any colour type, 1 to 16 bits, not interlaced."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    pos, idat, plte, trns, hdr = 8, [], None, None, None
    while pos < len(data):
        n, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        if kind == b"IHDR":
            hdr = struct.unpack(">IIBBBBB", body)
        elif kind == b"PLTE":
            plte = body
        elif kind == b"tRNS":
            trns = body
        elif kind == b"IDAT":
            idat.append(body)
    w, h, depth, ctype, _, _, interlace = hdr
    if interlace:
        raise ValueError("an interlaced PNG")
    chans = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    bpp = max(1, chans * depth // 8)
    stride = (w * chans * depth + 7) // 8
    raw, rows, prev = zlib.decompress(b"".join(idat)), [], bytearray(stride)
    for y in range(h):
        f, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        if f == 1:
            for i in range(bpp, stride):
                line[i] = (line[i] + line[i - bpp]) & 255
        elif f == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 255
        elif f == 3:
            for i in range(stride):
                line[i] = (line[i] + ((line[i - bpp] if i >= bpp else 0) + prev[i]) // 2) & 255
        elif f == 4:
            for i in range(stride):
                a, b, c = (line[i - bpp] if i >= bpp else 0), prev[i], (prev[i - bpp] if i >= bpp else 0)
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        prev = line
        if depth == 16:
            vals = list(line[0::2])
        elif depth == 8:
            vals = list(line)
        else:
            per, mask = 8 // depth, (1 << depth) - 1
            vals = [(line[i // per] >> (8 - depth * (i % per + 1))) & mask for i in range(w * chans)]
            if ctype != 3:
                vals = [v * 255 // mask for v in vals]
        out = bytearray()
        for x in range(w):
            v = vals[x * chans:(x + 1) * chans]
            if ctype == 3:
                i = v[0]
                out += bytes((plte[3 * i], plte[3 * i + 1], plte[3 * i + 2], trns[i] if trns and i < len(trns) else 255))
            elif ctype == 0:
                out += bytes((v[0], v[0], v[0], 255))
            elif ctype == 4:
                out += bytes((v[0], v[0], v[0], v[1]))
            elif ctype == 2:
                out += bytes((*v, 255))
            else:
                out += bytes(v)
        rows.append(bytes(out))
    return w, h, rows


def write_png(w: int, h: int, rows: list[bytes]) -> bytes:
    def chunk(k, b):
        return struct.pack(">I", len(b)) + k + b + struct.pack(">I", zlib.crc32(k + b))
    raw = b"".join(b"\x00" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def scale_png(data: bytes, longest: int = PNG_MAX) -> bytes:
    """The PNG with its longer side at most `longest` pixels: area-averaged (alpha-weighted), colours kept. A PNG that is
    already that small comes back byte for byte: nothing is ever scaled up."""
    w, h, rows = read_png(data)
    if max(w, h) <= longest:
        return data
    k = longest / max(w, h)
    nw, nh = max(1, round(w * k)), max(1, round(h * k))

    def spans(n_src, n_dst):
        f, out = n_src / n_dst, []
        for d in range(n_dst):
            a, b = d * f, (d + 1) * f
            out.append([(i, min(b, i + 1) - max(a, i)) for i in range(int(a), min(n_src, int(b) + 1)) if min(b, i + 1) > max(a, i)])
        return out
    xs, ys = spans(w, nw), spans(h, nh)
    wide = []                                   # per source row, nw cells of (r*a, g*a, b*a, a, weight) sums
    for r in rows:
        line = []
        for sp in xs:
            t = [0.0] * 5
            for i, wt in sp:
                a = r[4 * i + 3] * wt
                t[0] += r[4 * i] * a
                t[1] += r[4 * i + 1] * a
                t[2] += r[4 * i + 2] * a
                t[3] += a
                t[4] += wt
            line.append(t)
        wide.append(line)
    out = []
    for sp in ys:
        row = bytearray()
        for x in range(nw):
            s = [0.0] * 5
            for j, wt in sp:
                for c in range(5):
                    s[c] += wide[j][x][c] * wt
            if s[3] <= 0:
                row += b"\x00\x00\x00\x00"
            else:
                row += bytes((round(s[0] / s[3]), round(s[1] / s[3]), round(s[2] / s[3]), min(255, round(s[3] / s[4]))))
        out.append(bytes(row))
    return write_png(nw, nh, out)


def tidy_svg(text: str) -> str:
    """An SVG drawn as it is: editor leftovers (comments, metadata, inkscape/sodipodi) dropped, long decimals in paths cut
    to two, the root flagged data-colour="full". Colours, gradients and shapes untouched."""
    text = re.sub(r"<\?xml[^>]*\?>|<!--.*?-->|<metadata\b.*?</metadata>|<sodipodi:namedview\b[^>]*?(?:/>|>.*?</sodipodi:namedview>)", "", text, flags=re.S)
    text = re.sub(r"<(inkscape|sodipodi):[\w-]+\b[^>]*?/>|<(inkscape|sodipodi):([\w-]+)\b[^>]*>.*?</\2:\3>", "", text, flags=re.S)
    text = re.sub(r'\s(?:inkscape|sodipodi):[\w-]+="[^"]*"', "", text)
    grad = re.compile(r'<(linearGradient|radialGradient|pattern|filter)\b[^>]*?\bid="([^"]+)"[^>]*?(?:/>|>.*?</\1>)', re.S)
    while True:                                             # a gradient nothing refers to is dropped; dropping one can free another
        gone = [m for m in grad.finditer(text) if f'#{m.group(2)}' not in text[:m.start()] + text[m.end():]]
        if not gone:
            break
        for m in reversed(gone):
            text = text[:m.start()] + text[m.end():]
    text = re.sub(r'\sxmlns:(?:dc|cc|rdf|inkscape|sodipodi)="[^"]*"', "", text)
    text = re.sub(r'(\s(?:d|points)=")([^"]*)"', lambda m: m.group(1) + re.sub(r"(\d)\.(\d\d)\d+", r"\1.\2", m.group(2)) + '"', text)
    text = re.sub(r"\s*\n\s*", " ", text).strip()
    return text.replace("<svg", "<svg " + FULL, 1)


def source_url(name: str, url: str) -> str:
    """Where a file is fetched from. A PNG insignia comes as Wikimedia's own 250 px thumbnail (upload.wikimedia.org answers 429 to
    the full-size originals for minutes at a time and asks clients to use thumbnails); it is scaled down further to PNG_MAX here."""
    if not name.endswith(".png"):
        return url
    base = url.split("?")[0].split("/commons/", 1)[1]
    return f"https://upload.wikimedia.org/wikipedia/commons/thumb/{base}/250px-{base.rsplit('/', 1)[1]}"


def icon_file(src: str, data: bytes) -> str:
    """The text of the package's icon file for one downloaded insignia."""
    if src.endswith(".png"):
        from hydra.wiki.look import symbology
        return symbology._png_as_svg(scale_png(data)) + "\n"
    return tidy_svg(data.decode("utf-8")) + "\n"


# ---------------------------------------------------------------------------------------------- licences
FREE = [(r"public domain|\bpd\b", "Public-domain"), (r"cc0|cc-zero", "CC0-1.0"),
        (r"cc[ -]by[ -]sa[ -]?(\d\.\d)", "CC-BY-SA-{}"), (r"cc[ -]by[ -]?(\d\.\d)", "CC-BY-{}")]


def free_licence(meta: dict) -> str | None:
    short = ((meta.get("LicenseShortName") or {}).get("value") or "").lower()
    for rx, name in FREE:
        m = re.search(rx, short)
        if m:
            return name.format(m.group(1)) if "{}" in name else name
    return None


def plain(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s or "")).strip()


# ---------------------------------------------------------------------------------------------- the rules
def rank_rx(name: str, translit: str, ctx: str | None, others: str | None) -> str:
    """The pattern for one rank in one family. `ctx` set: the title must name that family (and none of `others`)."""
    words = ALIASES[name][1]
    alts = [alias_rx(a) for a in words] + ([alias_rx(a) for a in TRANSLIT[translit]] if ctx else [])
    body = "(?:" + "|".join(alts) + ")" + GUARD.get(name, "") + LONGER + AWAL
    lead = "^" + (f"(?=.*\\b(?:{ctx})\\b)(?!.*\\b(?:{others})\\b)" if ctx else f"(?!.*\\b(?:{others})\\b)") + ".*?"
    return lead + ANCHOR + body


def fallback_translit_rx(name: str, translit: str, others: str) -> str:
    body = "(?:" + "|".join(alias_rx(a) for a in TRANSLIT[translit]) + ")" + LONGER + AWAL
    return f"^(?=.*\\b(?:{SAUDI})\\b)(?!.*\\b(?:{others})\\b).*?" + ANCHOR + body


def token(family: str, name: str) -> str:
    return "sa-" + family.lower() + "-" + re.sub(r"[^a-z]+", "-", name.lower()).strip("-")


NAVY_ONLY = {"Admiral", "Vice Admiral", "Rear Admiral", "Commodore", "Lieutenant Commander", "Lieutenant Junior Grade", "Ensign"}


def rule(title_rx: str, badge: str, **more) -> dict:
    return {"match": {"schema": "Person", "titled": {"contains": title_rx}, **more}, "set": {"badges": [badge]}}


def icon_tokens(ranks: list[dict], usable: set[str]) -> dict[int, str | None]:
    """{row index: the icon token that draws its insignia}. A file is one icon: its first row names it (a branch with an English
    name set: sa-<family>-<rank>; another branch: sa-<branch>-<rank as the page transliterates it>), later rows with that file
    reuse it. A branch that shows one file for two of its own ranks (the page repeats Amid's picture for Naqib) draws neither
    as the other's: the second gets none."""
    out, named, seen = {}, {}, set()
    for i, r in enumerate(ranks):
        f = r["file"]
        if f not in usable:
            continue
        if (r["branch"], r["kind"], f) in seen:
            out[i] = None
            continue
        seen.add((r["branch"], r["kind"], f))
        fam = FAMILY.get(r["branch"])
        if fam:
            out[i] = named.setdefault(f, token(fam, ENGLISH[fam][key(r["translit"])]))
        else:
            out[i] = named.setdefault(f, "sa-" + re.sub(r"[^a-z]+", "-", branch_short(r["branch"]).lower()).strip("-") + "-"
                                      + re.sub(r"[^a-z]+", "-", r["translit"].lower().replace("awwal", "awal")).strip("-"))
    return out


def branch_short(branch: str) -> str:
    return re.sub(r"^(?:Saudi Arabian|Saudi|Royal Saudi)\s+", "", branch)


def build_rules(ranks: list[dict], usable: set[str]) -> tuple[list[dict], list[dict]]:
    """(hint rules, rank rows with english, tier and badge token). Per (family, rank):
      A  the title holds the rank and names the branch                                  -> that branch's insignia
      B  the title holds the rank, names no branch, the entry's notes name one branch   -> that branch's insignia (B and C need nationality sa)
      C  the title holds the rank, no branch anywhere: Army insignia for a rank the Army shares, the Navy's for a navy-only rank."""
    allctx = "|".join(CONTEXT.values())
    sa = {"nationality": "sa"}
    rows, rules, seen = [], [], set()
    toks = icon_tokens(ranks, usable)
    for i, r in enumerate(ranks):
        fam = FAMILY.get(r["branch"])
        k = key(r["translit"])
        english = ENGLISH[fam][k] if fam else None
        row = {**r, "family": fam, "english": english, "tier": ALIASES[english][0] if english else None,
               "aliases": ALIASES[english][1] if english else [], "translit_aliases": TRANSLIT.get(k, []),
               "icon": toks.get(i), "badge": toks.get(i) if fam else None}
        rows.append(row)
        if not row["badge"] or (fam, english) in seen or token(fam, english) != row["badge"]:
            continue
        seen.add((fam, english))
        badge, officer = row["badge"], row["kind"] != "other"
        others = "|".join(v for f, v in CONTEXT.items() if f != fam)
        rules.append(rule(rank_rx(english, k, CONTEXT[fam], others), badge))
        if not officer:
            continue
        plain_rx = rank_rx(english, k, None, allctx)
        rules.append(rule(plain_rx, badge, notes={"contains": rf"^(?=[\s\S]*\b(?:{CONTEXT[fam]})\b)(?![\s\S]*\b(?:{others})\b)"}, **sa))
        if (fam == "LAND" and english not in NAVY_ONLY) or (fam == "NAVY" and english in NAVY_ONLY):
            rules.append(rule(plain_rx, badge, notes={"contains": rf"^(?![\s\S]*\b(?:{allctx})\b)"}, **sa))
            if fam == "LAND":
                rules.append(rule(fallback_translit_rx(english, k, allctx), badge, **sa))
    return rules, rows


ARCHETYPES = {
    "field-marshal": ("Saudi field marshal", 5, "Mushir, the highest rank of the Saudi armed forces, held by almost no one"),
    "general": ("Saudi general or admiral", 4, "Four-star rank at the head of a service; a few officers at a time"),
    "flag": ("Saudi flag officer", 3, "Lieutenant general, major general, brigadier or their naval ranks: command of divisions and services"),
    "field": ("Saudi field-grade officer", 2, "Colonel, lieutenant colonel or major: battalion and regiment command, thousands in the service"),
    "company": ("Saudi company-grade officer", 1, "Captain and lieutenants: the junior officers every unit has"),
    "enlisted": ("Saudi non-commissioned rank", None, None),
}


def build_archetypes(rows: list[dict]) -> dict:
    """One archetype per tier: Positions whose name, and People whose position, is one of the tier's ranks."""
    out = {}
    for tier, (label, level, why) in ARCHETYPES.items():
        names = sorted({n for n, (t, _) in ALIASES.items() if t == tier and any(r["english"] == n for r in rows)})
        if not names:
            continue
        rx = "|".join(alias_rx(a) for n in names for a in ALIASES[n][1])
        rx = ANCHOR + "(?:" + rx + ")" + LONGER + NOT_ORG
        d = {"label": label, "icon": "tabler-shield-chevron", "colour": "#6b6b47", "schema": ["Position", "Person"], "fit": 50,
             "signs": [{"name": rx}, {"prop": "position", "value": rx}]}
        if level:
            d |= {"rarity": level, "rarity_reason": why}
        out["saudi-" + tier + ("-rank" if tier == "enlisted" else "")] = d
    return out


# ---------------------------------------------------------------------------------------------- writing the package
def vet(files: list[str], meta: dict) -> tuple[dict, list[dict]]:
    """({file: credit} for the free SVGs and PNGs, [{file, why}] for the rest): only a free licence goes into the package."""
    credits, skipped = {}, []
    for f in files:
        m = meta.get(f)
        em = (m or {}).get("extmetadata", {})
        lic = free_licence(em) if m else None
        why = "not on Commons" if not m else None if lic else "licence not free"
        if why:
            skipped.append({"file": f, "why": why, "licence": plain((em.get("LicenseShortName") or {}).get("value")) or None})
            continue
        credits[f] = {"licence": lic, "licence_as_given": plain(em["LicenseShortName"]["value"]),
                      "author": plain((em.get("Artist") or {}).get("value")) or None,
                      "credit": plain((em.get("Credit") or {}).get("value")) or None,
                      "source": f"https://commons.wikimedia.org/wiki/File:{f}"}
    return credits, skipped


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="fetch the page again")
    ap.add_argument("--no-registry", action="store_true", help="leave registry/ and its index alone")
    a = ap.parse_args(argv)

    page = page_json(a.refresh)
    ranks = read_ranks(page)
    meta = commons_records(sorted({r["file"] for r in ranks if r["file"]}))
    credits, skipped = vet(sorted({r["file"] for r in ranks if r["file"]}), meta)
    rules, rows = build_rules(ranks, set(credits))
    skipped += [{"file": r["file"], "why": f"the page shows this file for two ranks of {r['branch']}; {r['translit']} gets none",
                 "licence": None} for r in rows if r["file"] in credits and not r["icon"]]

    shutil.rmtree(PKG, ignore_errors=True)
    (PKG / "icons").mkdir(parents=True)
    (PKG / "rules").mkdir()
    for f, c in credits.items():
        data = get(source_url(f, meta[f]["url"]), CACHE / "files" / f)
        c["icons"] = sorted({r["icon"] + ".svg" for r in rows if r["file"] == f and r["icon"]})
        for icon in c["icons"]:
            (PKG / "icons" / icon).write_text(icon_file(f, data), encoding="utf-8")
    (PKG / "icons" / "credits.yaml").write_text(yaml.safe_dump(credits, sort_keys=True, allow_unicode=True, width=200), encoding="utf-8")
    (PKG / "rules" / "badges.yaml").write_text(
        "# generated by build.py from ranks.yaml: a badge on a Person whose position title holds the rank\n"
        + yaml.safe_dump({"labels": {r["badge"]: r["english"] or r["translit"] for r in reversed(rows) if r["badge"]}, "hints": rules}, sort_keys=False, allow_unicode=True, width=10**6), encoding="utf-8")
    (PKG / "rules" / "archetypes.yaml").write_text(
        yaml.safe_dump(build_archetypes(rows), sort_keys=False, allow_unicode=True, width=10**6), encoding="utf-8")
    (PKG / "ranks.yaml").write_text(
        f"# Every rank on the page (revision {page['revid']}) with the English names and aliases this package matches. The alias table is a\n"
        "# first pass, to be replaced by a military-rank ontology; build.py holds the one copy and writes this file.\n"
        + yaml.safe_dump({"source": f"https://en.wikipedia.org/wiki/{PAGE}", "revision": page["revid"], "ranks": rows,
                          "insignia_skipped": skipped}, sort_keys=False, allow_unicode=True, width=200), encoding="utf-8")

    branches = {r["branch"] for r in rows}
    doc = {"name": NAME, "version": VERSION,
           "description": f"The {len(rows)} ranks the Saudi armed forces list across {len(branches)} branches: Arabic and English names, aliases, "
                          "a rank insignia badge on people whose post title holds one, and rarity archetypes by rank tier.",
           "title": "Saudi Arabian Military Insignia",
           "summary": "Saudi military ranks: names, aliases, insignia badges and rarity by tier.",
           "publisher": "Hydra", "category": "symbology", "shelves": ["insignia", "symbology"], "tags": ["military", "ranks", "insignia", "saudi arabia"],
           "licence": sorted({c["licence"] for c in credits.values()} | {"CC-BY-SA-4.0"}),
           "attribution": f"Rank list: Wikipedia, Military ranks of Saudi Arabia, revision {page['revid']} (CC BY-SA 4.0). Insignia: Wikimedia "
                          "Commons; author and licence of each file in icons/credits.yaml.",
           "provides": {"symbology": {"icons": "icons/", "badges": "rules/badges.yaml"}, "archetypes": "rules/archetypes.yaml"}}
    (PKG / "hydra-package.yaml").write_text(yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=10**6), encoding="utf-8")

    sys.path.insert(0, str(HERE.parents[1] / "src"))
    from hydra.machine import packages
    out = packages.build(PKG, HERE / f"hydra-military-insignia-saudi-arabia-{VERSION}.hydrapkg")
    if not a.no_registry:
        shutil.copyfile(out, REGISTRY / out.name)
        add_to_index(REGISTRY / out.name)
    per = {b: sum(r["branch"] == b for r in rows) for b in sorted(branches)}
    print(json.dumps({"ranks": per, "rules": len(rules), "icons": len(list((PKG / "icons").glob("*.svg"))),
                      "skipped": [(s["file"], s["why"], s["licence"]) for s in skipped]}, indent=1, ensure_ascii=False))
    return 0


def add_to_index(pkg: Path) -> None:
    from hydra.machine import packages
    data = pkg.read_bytes()
    doc, text, _ = packages.read_zip(data)
    row = {"name": doc["name"], "version": doc["version"], "sha256": packages.manifest_sha(text), "description": doc.get("description", ""),
           "licence": doc["licence"], "attribution": doc.get("attribution", ""), "depends": doc.get("depends", []),
           "provides": sorted(k for k in doc["provides"] if doc["provides"][k]), "path": pkg.name, "size": len(data),
           **{k: doc[k] for k in ("title", "summary", "publisher", "tags", "category", "shelves") if doc.get(k)}}
    f = REGISTRY / "index.yaml"
    idx = yaml.safe_load(f.read_text(encoding="utf-8"))
    idx["packages"] = [p for p in idx["packages"] if p["name"] != row["name"]] + [row]
    f.write_text(yaml.safe_dump(idx, sort_keys=False, allow_unicode=True), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

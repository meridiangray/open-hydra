"""hydra/military-insignia-saudi-arabia (packages/military-insignia-saudi-arabia/build.py): every rank on the cached page is in the package,
aliases match, and "Attorney General" and its kin do not."""
import importlib.util
import json
from collections import Counter
from pathlib import Path

import pytest
import yaml

from hydra.machine import packages as P
from hydra.shape import archetypes as A
from hydra.shape import rules

SRC = Path(__file__).resolve().parents[1] / "packages" / "military-insignia-saudi-arabia"
PKG = Path(__file__).resolve().parents[1] / "src" / "hydra" / "registry" / "hydra-military-insignia-saudi-arabia-0.0.1.hydrapkg"


@pytest.fixture(scope="module")
def build():
    spec = importlib.util.spec_from_file_location("ranks_build", SRC / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def pkg():
    return P.read_zip(PKG.read_bytes())


def badges(pkg, title, notes=None, nationality="sa"):
    """The badge tokens a Person whose position is `title` (and whose notes say `notes`, by default "Roles as recorded: <title>", as an archive writes them) earns from the package's rules."""
    hints = yaml.safe_load(pkg[2]["rules/badges.yaml"])["hints"]
    props = {"position": [title], "notes": [notes or f"Roles as recorded: {title}"], "nationality": [nationality]}
    return sorted({b for h in hints
                   if rules.hint_match(rules.rule_when(h), props, "Person", titles=[["position", title]])
                   for b in rules.rule_set(h)["badges"]})


def test_every_rank_on_the_page_is_in_the_package(build, pkg):
    page = json.loads((SRC / "cache" / "page.json").read_text(encoding="utf-8"))["parse"]
    want = Counter(r["branch"] for r in build.read_ranks(page))
    got = Counter(r["branch"] for r in yaml.safe_load(pkg[2]["ranks.yaml"])["ranks"])
    assert got == want
    assert want["Saudi Arabian Army"] == 10 + 1 + 7 and want["Royal Saudi Navy"] == 10 + 6 and want["Royal Saudi Air Defense Forces"] == 9 + 7
    assert len(want) == 9 and all(r["arabic"] and r["translit"] for r in yaml.safe_load(pkg[2]["ranks.yaml"])["ranks"])


def test_manifest_and_archetypes_load(pkg):
    assert pkg[0]["name"] == "hydra/military-insignia-saudi-arabia"
    defs = yaml.safe_load(pkg[2]["rules/archetypes.yaml"])
    for aid, d in defs.items():
        A._check(aid, d, Path("archetypes.yaml"))
    assert {d.get("rarity") for d in defs.values()} == {5, 4, 3, 2, 1, None} and all(d["rarity_reason"] for d in defs.values() if "rarity" in d)
    assert all((f"icons/{t}.svg" in pkg[2]) for t in {b for h in yaml.safe_load(pkg[2]["rules/badges.yaml"])["hints"] for b in h["set"]["badges"]})


@pytest.mark.parametrize("title, token", [
    ("Lieutenant General, Royal Saudi Air Force (retired after 40 years)", "sa-air-lieutenant-general"),
    ("Commander of the Royal Saudi Air Force since 2018; Lieutenant General", "sa-air-lieutenant-general"),
    ("Lt. Gen., Royal Saudi Air Force", "sa-air-lieutenant-general"),
    ("Lieutenant-General", "sa-land-lieutenant-general"),
    ("Fariq, Royal Saudi Navy", "sa-navy-vice-admiral"),
    ("Fariq, Saudi Arabian Army", "sa-land-lieutenant-general"),
    ("Fariq awwal, Saudi Arabia", "sa-land-general"),
    ("Brig. Gen. Ahmed Asiri", "sa-land-brigadier-general"),
    ("Rear Admiral, Royal Saudi Navy", "sa-navy-rear-admiral"),
    ("Field Marshal", "sa-land-field-marshal"),
    ("Major General, Royal Saudi Land Forces", "sa-land-major-general"),
    ("Staff Sergeant, Royal Saudi Air Force", "sa-air-staff-sergeant"),
])
def test_aliases_match(pkg, title, token):
    assert badges(pkg, title) == [token]


@pytest.mark.parametrize("title", [
    "Attorney General of Saudi Arabia", "Secretary-General of the National Security Council", "Director General at the Ministry of Interior",
    "Head of General Intelligence", "General Intelligence Presidency", "General Sports Authority", "Chairman of the General Sports Authority",
    "Governor of the Saudi Arabian General Investment Authority", "Major shareholder, Kingdom Holding", "Commander of the National Guard",
    "Commander of the Royal Saudi Land Forces", "Deputy Commander of the National Guard", "Captain of the national football team",
    "Private sector adviser", "Minister of the National Guard", "Amid the crisis", "Chief of the General Staff",
])
def test_false_positives_are_guarded(pkg, title):
    assert badges(pkg, title) == []


def test_a_bare_transliteration_needs_saudi_context(pkg):
    assert badges(pkg, "Liwa") == [] and badges(pkg, "Amid") == []
    assert badges(pkg, "Liwa, Saudi Arabian Army") == ["sa-land-major-general"]


def test_a_bare_rank_takes_its_branch_from_the_notes_and_needs_a_saudi_national(pkg):
    air = "Roles as recorded: Commander of the Royal Saudi Air Force since 2018; Lieutenant General"
    assert badges(pkg, "Lieutenant General", air) == ["sa-air-lieutenant-general"]
    assert badges(pkg, "Lieutenant General", "Roles as recorded: Lieutenant General") == ["sa-land-lieutenant-general"]
    assert badges(pkg, "Lieutenant General", "Roles as recorded: Lieutenant General, Royal Saudi Army and Royal Saudi Air Force") == []
    assert badges(pkg, "Lieutenant General", air, nationality="us") == []
    assert badges(pkg, "Rear Admiral", "Roles as recorded: Rear Admiral") == ["sa-navy-rear-admiral"]


# ---- B132: the insignia are the page's own, in their own colours -----------------------------------------------
def test_each_rank_has_the_insignia_the_page_shows(build, pkg):
    """The mapping is read from the page's table cells (spot checks), and every rank cell with a picture has an icon in the package."""
    ranks = yaml.safe_load(pkg[2]["ranks.yaml"])["ranks"]
    pick = lambda branch, kind, translit: next(r for r in ranks if r["branch"] == branch and r["kind"] == kind and r["translit"] == translit)
    assert pick("Saudi Arabian Army", "officer", "Fariq")["file"] == "17.RSA-LG.svg"           # Army Lieutenant General
    assert pick("Royal Saudi Navy", "officer", "Fariq 'awal")["file"] == "Generic-Navy-12.svg"   # Navy Admiral
    assert pick("Royal Saudi Air Force", "other", "Raqib")["icon"] == "sa-air-master-sergeant"
    assert pick("Saudi Arabian National Guard", "officer", "Liwa")["file"] == "SANG_OF-7.png"
    for r in ranks:
        if r["file"]:
            assert r["icon"] or r["translit"] == "Naqib", r        # the one repeat on the page (Royal Guard Naqib shows Amid's picture) has none
            assert (f"icons/{r['icon']}.svg" in pkg[2]) if r["icon"] else True
    nopic = {(r["branch"], r["kind"], r["translit"]) for r in ranks if not r["file"]}
    assert ("Saudi Arabian Border Guard", "other", "Raqib") in nopic          # the page shows no insignia there


def test_every_icon_is_full_colour_and_a_png_is_never_scaled_up(build, pkg):
    import re
    import struct
    icons = {n: v for n, v in pkg[2].items() if n.startswith("icons/") and n.endswith(".svg")}
    assert len(icons) >= 80
    for n, v in icons.items():
        text = v.decode("utf-8")
        assert 'data-colour="full"' in re.search(r"<svg\b[^>]*>", text).group(), n
        m = re.search(r'<image href="data:image/png;base64,([^"]+)"', text)
        if m:
            import base64
            png = base64.b64decode(m.group(1))
            w, h = struct.unpack(">II", png[16:24])
            assert max(w, h) <= build.PNG_MAX, n
    credits = yaml.safe_load(pkg[2]["icons/credits.yaml"])
    assert sum(f.endswith(".png") for f in credits) == 39 and all(c["licence"] and c["source"] for c in credits.values())


def test_scale_png_only_scales_down(build):
    rgba = lambda w, h: build.write_png(w, h, [bytes((200, 10, 10, 255)) * w for _ in range(h)])
    small = rgba(40, 90)
    assert build.scale_png(small) == small                                   # already small: byte for byte
    big = build.scale_png(rgba(300, 600))
    w, h, rows = build.read_png(big)
    assert (w, h) == (64, 128) and rows[5][:4] == bytes((200, 10, 10, 255))   # smaller, same colour


def test_full_colour_flag_reaches_the_renderer(tmp_path):
    from hydra.wiki.look import bazaar, icons
    svg = '<svg xmlns="http://www.w3.org/2000/svg" data-colour="full" viewBox="0 0 10 10"><path style="fill:#c99e4e" d="M0 0h10v10z"/></svg>'
    assert icons.is_full(svg) and not icons.is_full(svg.replace(' data-colour="full"', ""))
    for html in (icons.full_img(svg, 16), bazaar.clean_svg(svg)):
        assert html.startswith("<img") and 'width="' in html and "data:image/svg+xml;base64," in html
    (tmp_path / ".hydra" / "resources" / "icons").mkdir(parents=True)
    (tmp_path / ".hydra" / "resources" / "icons" / "sa-test.svg").write_text(svg, encoding="utf-8")
    icons._cache.clear()
    assert icons.svg(tmp_path, "sa-test", 14).startswith("<img")
    icons._cache.clear()

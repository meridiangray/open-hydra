"""wikitables.pictures: pictures in a page's tables with the labels below them in their column (spans expanded)."""
from hydra.sources import wikitables as W

IMG = '<img src="//upload.wikimedia.org/wikipedia/commons/thumb/a/ab/{f}/40px-{f}.png" width="{w}" height="40">'
PAGE = f"""<h3>Officer ranks</h3>
<table><tr><th>Group</th><th colspan="2">General officers</th><th>Senior</th></tr>
<tr><td rowspan="2"><img src="//upload.wikimedia.org/wikipedia/commons/thumb/b/bb/Flag.svg/40px-Flag.svg.png" width="23">
 Army<span> v t e</span></td>
 <td>{IMG.format(f="GEN.svg", w=40)}</td><td>{IMG.format(f="LG.svg", w=40)}</td><td>{IMG.format(f="COL.svg", w=40)}</td></tr>
<tr><td>فريق أول&#8206;<br>Fariq awal</td><td>فريق<br>Fariq</td><td>عقيد<br>Aqid</td></tr></table>"""


def test_each_picture_gets_the_labels_below_it_and_the_rows_name():
    t = W.pictures(PAGE)
    assert len(t) == 1 and t[0]["section"] == "Officer ranks"
    got = {p["file"]: (p["labels"], p["row"]) for p in t[0]["pictures"]}
    assert set(got) == {"GEN.svg", "LG.svg", "COL.svg"}              # the 23 px flag is a label, not a picture
    assert got["GEN.svg"] == (["فريق أول", "Fariq awal"], "Army")       # direction mark and the navbox's v t e dropped
    assert got["COL.svg"][0] == ["عقيد", "Aqid"]


def test_a_thumbnail_can_be_asked_for_at_another_width():
    src = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/GEN.svg/40px-GEN.svg.png"
    assert W.thumb(src, 128).endswith("/128px-GEN.svg.png")

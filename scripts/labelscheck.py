"""labelscheck.py --port N [--cdp-port P] [BODY ...]: on the live wiki at localhost:N, open /labelling on each entity (default: a
person, a position and an organization of mapsaud), click every tab of the middle block (Geography, Organization, Post, Tags,
Holdings, Events, Family) and check that each shows its own panel (labgeo.js / laborg.js / labelling.js) with content, and that
the page raised no JS error. Exits 1 on any failure. Uses uicheck.py's headless Edge (always pass your own --cdp-port).

    python scripts/labelscheck.py --port 8187 --cdp-port 9487
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

BODIES = ("4cxp9h50faep", "ts9c1w7vx51k", "88b5f08np25n")     # Mohammed bin Salman (Person), Crown Prince (Position), Kingdom Holding (Company)
KIND = {"Geography": "geo", "Organization": "org", "Post": "post", "Tags": "tag", "Holdings": "own", "Events": "evt", "Family": "fam"}
JS = """(async () => { const w = ms => new Promise(r => setTimeout(r, ms)); await w(1500); const out = {};
for (const b of [...document.querySelectorAll('#lb-tabs button')]) { const t = b.textContent.trim(); if (!KIND[t]) continue; b.click(); await w(700);
  const v = [...document.querySelectorAll('#lb-secs .lb-sec')].filter(x => x.offsetParent);
  out[t] = v.map(x => [x.dataset.kind, x.innerText.trim().length]); }
return JSON.stringify({sel: document.querySelector('.vs-sel h2')?.textContent || '', tabs: out}); })()"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bodies", nargs="*", default=list(BODIES))
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--cdp-port", type=int, required=True)
    a = ap.parse_args()
    js = f"const KIND = {json.dumps(KIND)}; {JS}"
    here = Path(__file__).resolve().parent
    bad = 0
    for b in a.bodies:
        r = subprocess.run([sys.executable, str(here / "uicheck.py"), "--port", str(a.port), "--cdp-port", str(a.cdp_port),
                            f"/labelling?check={b}#sel={b}", "--js", js], capture_output=True, text=True)
        line = (r.stdout.splitlines() or [""])[0]
        m = re.search(r'js=(".*?")(\s|$)', line)
        got = json.loads(json.loads(m.group(1))) if m else None
        errs = "ERRORS" in line
        if not got or errs or not got["tabs"]:
            print(f"{b}: FAIL {line}"); bad += 1; continue
        for tab, secs in got["tabs"].items():
            ok = len(secs) == 1 and secs[0][0] == KIND[tab] and secs[0][1] > 0
            bad += not ok
            print(f"{got['sel'][:32]:32} {tab:13} {'ok' if ok else 'FAIL'} {secs}")
    print("labelscheck: " + ("all tabs render" if not bad else f"{bad} failure(s)"))
    return 1 if bad else 0


sys.exit(main())

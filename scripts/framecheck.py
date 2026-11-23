"""framecheck.py [--attach N | --port N] [--themes a,b|all] [--tol PX]

Regression check for the view frame: on every view (Graph, Radial, Org Chart, Timeline, Atlas) the stage and the right
rail must end where the left nav ends (viewport bottom minus the gutter), and the drawing (svg / canvas / vis-timeline)
must reach the stage's bottom. Run it for each shipped theme in light and dark with --themes all. Exit 1 on any miss.
  desktop:  hydra-desktop ARCHIVE --debug-port 9354   ;  framecheck.py --attach 9354 --themes all
  browser:  devserve.py ARCHIVE --port 8414           ;  framecheck.py --port 8414 --cdp 9354 --themes all
(the Org Chart's drawing is a pan/zoom world inside its stage, so only its stage and rail are asserted.)"""
import argparse, json, subprocess, sys, pathlib

HERE = pathlib.Path(__file__).parent
VIEWS = ["/graph", "/radial", "/org", "/timeline", "/atlas"]
BUILTIN = ["shore", "dune", "tide", "tan", "light", "nord", "solarized"]
JS = r"""(()=>{const r=e=>e?Math.round(e.getBoundingClientRect().bottom):null;
const st=document.querySelector('.vwrap>.vstage,.vwrap>.radial-stage,.vwrap>.org-stage,.vwrap>.geomap-stage,.vwrap>.tl-stage');
const rail=document.querySelector('.vwrap>.vside'),nav=document.querySelector('nav.rail,header.site');
const dr=st&&st.querySelector('svg,canvas,.vis-timeline');
return JSON.stringify({vh:innerHeight,stage:r(st),rail:r(rail),nav:r(nav),draw:r(dr)})})()"""


def uicheck(args, paths, js, wait="1.5"):
    base = [sys.executable, str(HERE / "uicheck.py")]
    base += ["--attach", str(args.attach)] if args.attach else ["--port", str(args.port), "--cdp-port", str(args.cdp)]
    return subprocess.run(base + paths + ["--wait", wait, "--js", js], capture_output=True, text=True).stdout


def setmode(args, theme, mode):
    t = "localStorage.removeItem('hydra-theme')" if theme == "default" else f"localStorage.setItem('hydra-theme','{theme}')"
    uicheck(args, ["/graph"], f"(()=>{{{t};localStorage.setItem('hydra-theme-mode','{mode}');localStorage.setItem('hydra-mode','{mode}');return 1}})()", "0.3")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--attach", type=int)
    ap.add_argument("--port", type=int, default=8414)
    ap.add_argument("--cdp", type=int, default=9354)
    ap.add_argument("--tol", type=int, default=6)
    ap.add_argument("--themes", default="", help="comma list or 'all'; default: the page's own theme")
    args = ap.parse_args()
    themes = BUILTIN if args.themes == "all" else [t for t in args.themes.split(",") if t] or [None]
    bad = 0
    for th in themes:
        for mode in (("light", "dark") if th else (None,)):
            if th:
                setmode(args, th, mode)
            for v in VIEWS:
                out = uicheck(args, [v], JS)
                i = out.find('js="')
                m = json.loads(json.loads(out[i + 3:out.index("\n", i)].strip())) if i >= 0 else None
                tag = f"{th or 'page'}/{mode or '-'}"
                if not m or m["stage"] is None:
                    print(f"{tag:16}{v:10} FAIL no stage", out[-200:]); bad += 1; continue
                ref = m["nav"] if m["nav"] and m["nav"] > m["vh"] * .5 else m["vh"] - 12
                ok = all(abs(m[k] - ref) <= args.tol for k in ("stage", "rail") if m[k] is not None) and \
                    (v == "/org" or m["draw"] is None or m["draw"] >= m["stage"] - args.tol - 2)
                print(f"{tag:16}{v:10} {'ok  ' if ok else 'FAIL'} {m} ref={ref}")
                bad += not ok
    if themes != [None]:
        setmode(args, "default", "light"); uicheck(args, ["/graph"], "(()=>{localStorage.removeItem('hydra-mode');localStorage.removeItem('hydra-theme-mode');return 1})()", "0.3")
    return 1 if bad else 0


sys.exit(main())

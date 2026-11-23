"""uicheck.py --port N [--cdp-port P] PATH [PATH ...] [--shot DIR] [--js EXPR] [--wait S] [--width W] [--height H] [--stop]

Loads each PATH of the wiki on localhost:N in ONE headless Edge that stays alive per --cdp-port (user data dir
%TEMP%/hydra-uicheck-<port>), and prints one line per page: status, load time, JS errors, optional --js result.
Exits 1 if any page raised a JS error or console error. `--stop` kills the Edge for that cdp-port.

`--attach N` drives the desktop app's own window instead of a headless Edge: start it with
`hydra-desktop --debug-port N`, then PATHs are loaded in that window (on whatever loopback address it is serving;
--port is ignored), or with no PATH the page it shows now is inspected (--js / --shot). Nothing is started,
resized or closed, so the window bar (Back, Forward, Save) is checked as the user sees it.
"""
import argparse
import base64
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request

EDGES = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
         r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"]


class WS:
    def __init__(self, url):
        host, path = url[5:].split("/", 1)
        h, p = host.split(":")
        self.s = socket.create_connection((h, int(p)))
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.s.recv(4096)
        self.rest = buf.split(b"\r\n\r\n", 1)[1]
        self.n = 0
        self.events = []

    def _recv(self, n):
        while len(self.rest) < n:
            chunk = self.s.recv(1 << 20)
            if not chunk:
                raise ConnectionError("devtools socket closed")
            self.rest += chunk
        out, self.rest = self.rest[:n], self.rest[n:]
        return out

    def _write(self, data):
        L = len(data)
        head = bytes([0x81])
        head += bytes([0x80 | L]) if L < 126 else bytes([0x80 | 126]) + struct.pack(">H", L) if L < 65536 \
            else bytes([0x80 | 127]) + struct.pack(">Q", L)
        mask = os.urandom(4)
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def read(self):
        payload = b""
        while True:
            b1, b2 = self._recv(2)
            L = b2 & 0x7F
            if L == 126:
                L = struct.unpack(">H", self._recv(2))[0]
            elif L == 127:
                L = struct.unpack(">Q", self._recv(8))[0]
            payload += self._recv(L)
            if b1 & 0x80:
                return json.loads(payload)

    def send(self, method, **params):
        self.n += 1
        want = self.n
        self._write(json.dumps({"id": want, "method": method, "params": params}).encode())
        while True:
            msg = self.read()
            if msg.get("id") == want:
                return msg.get("result", msg)
            if "method" in msg:
                self.events.append(msg)

    def pump(self, seconds):
        """Collect events for up to `seconds`."""
        end = time.time() + seconds
        while time.time() < end:
            if not self.rest:
                self.s.settimeout(max(0.01, end - time.time()))
            else:
                self.s.settimeout(1)
            try:
                self.events.append(self.read())
            except (socket.timeout, TimeoutError):
                break
            finally:
                self.s.settimeout(None)


def edge_path():
    for e in EDGES:
        if os.path.exists(e):
            return e
    sys.exit("uicheck: msedge.exe not found")


def targets(cdp, host="127.0.0.1"):
    try:
        return json.loads(urllib.request.urlopen(f"http://{host}:{cdp}/json", timeout=1).read())
    except (OSError, ValueError):
        return None


def stop(cdp):
    try:
        ver = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{cdp}/json/version", timeout=1).read())
    except Exception:
        ver = None
    # only ever close a headless Edge this script started: the desktop app's own window also answers on a debug port
    # (hydra-desktop --debug-port 9333, this script's default), and closing it ends the owner's app (2026-11-20)
    if ver is not None and "Headless" not in str(ver.get("User-Agent", "")):
        print(f"uicheck: the browser on cdp {cdp} is not a headless Edge (the desktop app?); left running")
        return
    try:
        if ver is not None:
            WS(ver["webSocketDebuggerUrl"]).send("Browser.close")
    except Exception:
        pass
    time.sleep(0.5)
    # belt and braces: kill any Edge still holding this profile
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
                    f"Where-Object {{ $_.CommandLine -like '*hydra-uicheck-{cdp}*' }} | "
                    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"],
                   capture_output=True)
    print(f"uicheck: stopped edge on cdp {cdp}")


def ensure_edge(cdp):
    if targets(cdp) is not None:
        return False
    prof = os.path.join(tempfile.gettempdir(), f"hydra-uicheck-{cdp}")
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0           # DETACHED_PROCESS | NEW_PROCESS_GROUP
    subprocess.Popen([edge_path(), "--headless", f"--remote-debugging-port={cdp}", f"--user-data-dir={prof}",
                      "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--no-first-run",
                      "--disable-extensions", "about:blank"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, creationflags=flags)
    for _ in range(150):
        if targets(cdp):
            return True
        time.sleep(0.1)
    sys.exit("uicheck: edge did not come up")


def check(ws, url, wait, shot_dir, js, attached=False):
    """`url` None: inspect the page as it is, without navigating (attached window only)."""
    ws.events.clear()
    t0 = time.time()
    if url:
        ws.send("Page.navigate", url=url)
    else:
        ws.pump(0.3)
        loaded = True
    inflight, last, loaded = set(), time.time(), not url
    keep, deadline = [], t0 + (wait if wait else 20)
    while url and time.time() < deadline:
        ws.pump(0.15)
        for m in ws.events:
            k, p = m["method"], m["params"]
            if k == "Network.requestWillBeSent":
                inflight.add(p["requestId"]); last = time.time()
            elif k in ("Network.loadingFinished", "Network.loadingFailed"):
                inflight.discard(p["requestId"]); last = time.time()
            elif k == "Page.loadEventFired":
                loaded = True; last = time.time()
            if k in ("Runtime.exceptionThrown", "Log.entryAdded", "Runtime.consoleAPICalled", "Network.responseReceived"):
                keep.append(m)
        ws.events.clear()
        if not wait and loaded and not inflight and time.time() - last > 0.4:     # network idle
            break
    took = time.time() - t0
    errors, status = [], None
    for m in keep:
        k, p = m["method"], m["params"]
        if k == "Runtime.exceptionThrown":
            d = p["exceptionDetails"]
            errors.append((d.get("exception", {}).get("description") or d.get("text", ""))[:160].replace("\n", " "))
        elif k == "Log.entryAdded" and p["entry"]["level"] == "error" and not p["entry"].get("url", "").endswith("/favicon.ico"):
            errors.append(f"{p['entry'].get('text', '')[:100]} {p['entry'].get('url', '')[-60:]}".strip())
        elif k == "Runtime.consoleAPICalled" and p["type"] == "error":
            errors.append("console.error " + " ".join(str(a.get("value", a.get("description", ""))) for a in p["args"])[:140])
        elif k == "Network.responseReceived" and p["type"] == "Document" and status is None:
            status = p["response"]["status"]
    out = f"{status or '?'} {took:4.1f}s"
    if js:
        r = ws.send("Runtime.evaluate", expression=js, returnByValue=True, awaitPromise=True).get("result", {})
        out += f"  js={json.dumps(r.get('value', r.get('description')))[:300]}"
    if shot_dir:
        shown = url or ws.send("Runtime.evaluate", expression="location.href", returnByValue=True)["result"]["value"]
        slug = re.sub(r"[^A-Za-z0-9]+", "-", shown.split("://", 1)[1].split("/", 1)[1]).strip("-") or "home"
        os.makedirs(shot_dir, exist_ok=True)
        path = os.path.join(shot_dir, slug + ".png")
        open(path, "wb").write(base64.b64decode(ws.send("Page.captureScreenshot", format="png")["data"]))
        out += f"  shot={path}"
    if errors or (status or 200) >= 400:
        out += f"  ERRORS({len(errors)}): " + " | ".join(dict.fromkeys(errors))[:400]
    return out, bool(errors) or (status or 200) >= 500


def attach(a):
    pages = [t for t in (targets(a.attach, "localhost") or []) if t.get("type") == "page" and t.get("url", "").startswith("http://127.0.0.1")]
    if not pages:
        sys.exit(f"uicheck: no desktop window answers on {a.attach} (start it with hydra-desktop --debug-port {a.attach})")
    ws = WS(pages[0]["webSocketDebuggerUrl"])
    origin = "/".join(pages[0]["url"].split("/", 3)[:3])
    bad = False
    try:
        for d in ("Runtime", "Page", "Log", "Network"):
            ws.send(d + ".enable")
        for path in a.paths or [None]:
            url = origin + (path if path.startswith("/") else "/" + path) if path else None
            line, err = check(ws, url, a.wait, a.shot, a.js, attached=True)
            print(f"{path or '(current page)':30} {line}")
            bad |= err
    finally:
        ws.s.close()
    print(f"uicheck: attached to the desktop window on {a.attach}{', JS ERRORS' if bad else ''}")
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--cdp-port", type=int, default=9333)
    ap.add_argument("--shot")
    ap.add_argument("--js")
    ap.add_argument("--wait", type=float, default=0)
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--height", type=int, default=1000)
    ap.add_argument("--stop", action="store_true")
    ap.add_argument("--attach", type=int, metavar="N", help="drive the desktop app started with hydra-desktop --debug-port N")
    a = ap.parse_args()
    if a.attach:
        return attach(a)
    if a.stop:
        stop(a.cdp_port)
        return 0
    t0 = time.time()
    cold = ensure_edge(a.cdp_port)
    # one tab per invocation, closed after: the browser (profile, GPU process) is what persists
    tab = json.loads(urllib.request.urlopen(urllib.request.Request(
        f"http://127.0.0.1:{a.cdp_port}/json/new?about:blank", method="PUT")).read())
    ws = WS(tab["webSocketDebuggerUrl"])
    bad = False
    try:
        for d in ("Runtime", "Page", "Log", "Network"):
            ws.send(d + ".enable")
        ws.send("Network.setCacheDisabled", cacheDisabled=True)
        ws.send("Emulation.setDeviceMetricsOverride", width=a.width, height=a.height, deviceScaleFactor=1, mobile=False)
        for path in a.paths:
            line, err = check(ws, f"http://127.0.0.1:{a.port}{path if path.startswith('/') else '/' + path}", a.wait, a.shot, a.js)
            print(f"{path:30} {line}")
            bad |= err
    finally:
        ws.s.close()
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{a.cdp_port}/json/close/{tab['id']}", timeout=2).read()
        except OSError:
            pass
    print(f"uicheck: {len(a.paths)} page(s), {time.time() - t0:.1f}s ({'edge started' if cold else 'edge reused'})"
          f"{', JS ERRORS' if bad else ''}")
    return 1 if bad else 0


sys.exit(main())

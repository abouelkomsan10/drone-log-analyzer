"""Minimal Chrome DevTools Protocol driver used by the QA and screenshot scripts.

Starts a separate Chrome/Edge instance with a temporary profile (the user's own browser
profile is never touched), sends real mouse/keyboard input and records console errors,
uncaught exceptions and downloads.
"""

from __future__ import annotations

import asyncio
import base64
import itertools
import json
import shutil
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets  # installed with Streamlit

CANDIDATES = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe", "google-chrome", "chromium"]


def find_browser() -> str:
    for c in CANDIDATES:
        if Path(c).exists() or shutil.which(c):
            return c
    raise SystemExit("No Chrome/Edge found")


class Browser:
    def __init__(self, port: int = 9340, headless: bool = True, browser: str | None = None) -> None:
        self.port, self.headless, self.exe = port, headless, browser or find_browser()
        self.events: list[dict] = []
        self.ids = itertools.count(1)
        self.download_dir = Path(tempfile.mkdtemp(prefix="dla-dl-"))

    async def __aenter__(self) -> "Browser":
        self.profile = tempfile.mkdtemp(prefix="dla-cdp-")
        args = [self.exe, f"--remote-debugging-port={self.port}", f"--user-data-dir={self.profile}",
                "--no-first-run", "--no-default-browser-check", "--disable-gpu", "--hide-scrollbars",
                "--window-size=1440,900", "about:blank"]
        if self.headless:
            args.insert(1, "--headless=new")
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json").read())
                page = next(t for t in tabs if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        self.ws = await websockets.connect(page["webSocketDebuggerUrl"], max_size=2**28)
        for d in ("Page", "Runtime", "Network", "DOM", "Log"):
            await self.call(f"{d}.enable")
        await self.call("Browser.setDownloadBehavior", behavior="allow", downloadPath=str(self.download_dir),
                        eventsEnabled=True)
        return self

    async def __aexit__(self, *exc) -> None:
        try:
            await self.ws.close()
        finally:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except Exception:
                self.proc.kill()
            shutil.rmtree(self.profile, ignore_errors=True)

    # ------------------------------------------------------------------ protocol
    async def call(self, method: str, **params):
        mid = next(self.ids)
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self.events.append(msg)

    async def pump(self, seconds: float) -> None:
        t0 = time.time()
        while time.time() - t0 < seconds:
            try:
                self.events.append(json.loads(await asyncio.wait_for(self.ws.recv(), 0.25)))
            except asyncio.TimeoutError:
                pass

    async def js(self, expr: str):
        r = await self.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"].get("exception", {}).get("description", "js error"))
        return r.get("result", {}).get("value")

    # ------------------------------------------------------------------ streamlit helpers
    async def wait_idle(self, timeout: float = 90.0, settle: float = 1.5) -> bool:
        t0 = time.time()
        quiet = None
        while time.time() - t0 < timeout:
            busy = await self.js(
                "!document.querySelector('[data-testid=\"stMain\"]') || "
                "!!document.querySelector('[data-testid=\"stStatusWidget\"]') || "
                "!!document.querySelector('.stSpinner, [data-testid=\"stSpinner\"]') || "
                "[...document.querySelectorAll('[data-testid=\"stPlotlyChart\"]')].some(c => !c.querySelector('.main-svg'))")
            if busy:
                quiet = None
            elif quiet is None:
                quiet = time.time()
            elif time.time() - quiet >= settle:
                return True
            await self.pump(0.3)
        return False

    async def goto(self, url: str) -> None:
        await self.call("Page.navigate", url=url)
        await self.pump(1.5)
        await self.wait_idle()

    async def viewport(self, width: int, height: int, mobile: bool = False) -> None:
        await self.call("Emulation.setDeviceMetricsOverride", width=width, height=height,
                        deviceScaleFactor=1, mobile=mobile)
        await self.call("Emulation.setTouchEmulationEnabled", enabled=mobile)

    async def color_scheme(self, scheme: str) -> None:
        await self.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])

    async def rect(self, js_element: str):
        return await self.js(f"(() => {{ const e = {js_element}; if (!e) return null; e.scrollIntoView({{block:'center'}});"
                             f" const r = e.getBoundingClientRect(); return [r.x + r.width/2, r.y + r.height/2, r.width, r.height]; }})()")

    async def click(self, js_element: str, wait: bool = True) -> bool:
        """Real mouse click at the element centre (React/baseweb widgets need real events)."""
        r = await self.rect(js_element)
        if not r or r[2] == 0:
            return False
        await self.pump(0.2)
        r = await self.rect(js_element)
        for t in ("mouseMoved", "mousePressed", "mouseReleased"):
            await self.call("Input.dispatchMouseEvent", type=t, x=r[0], y=r[1], button="left", clickCount=1)
        if wait:
            await self.pump(0.8)
            await self.wait_idle()
        return True

    async def key(self, key: str, code: str | None = None, vk: int | None = None, text: str | None = None) -> None:
        params = {"key": key, "code": code or key}
        if vk:
            params["windowsVirtualKeyCode"] = vk
        await self.call("Input.dispatchKeyEvent", type="keyDown", text=text or "", **params)
        await self.call("Input.dispatchKeyEvent", type="keyUp", **params)

    async def type_text(self, text: str) -> None:
        await self.call("Input.insertText", text=text)

    async def upload(self, files: list[Path], selector: str = "input[type=file]") -> bool:
        for _ in range(60):
            doc = await self.call("DOM.getDocument", depth=-1)
            node = await self.call("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector=selector)
            if node.get("nodeId"):
                await self.call("DOM.setFileInputFiles", nodeId=node["nodeId"], files=[str(Path(f).resolve()) for f in files])
                await self.pump(2.0)
                await self.wait_idle()
                return True
            await self.pump(0.5)
        return False

    async def screenshot(self, path: Path, full: bool = True, width: int = 1440) -> None:
        if full:
            h = await self.js("Math.max(document.querySelector('[data-testid=\"stMain\"]')?.scrollHeight||0, document.body.scrollHeight)")
            await self.viewport(width, int(min(max(h or 900, 900), 4200)))
            await self.pump(1.2)
        d = await self.call("Page.captureScreenshot", format="png")
        Path(path).write_bytes(base64.b64decode(d["data"]))
        if full:
            await self.viewport(width, 900)

    # ------------------------------------------------------------------ diagnostics
    def take_errors(self) -> list[str]:
        out = []
        for e in self.events:
            m = e.get("method")
            if m == "Runtime.exceptionThrown":
                d = e["params"]["exceptionDetails"]
                out.append("exception: " + (d.get("exception", {}).get("description") or d.get("text", ""))[:300])
            elif m == "Runtime.consoleAPICalled" and e["params"]["type"] == "error":
                out.append("console.error: " + " ".join(str(a.get("value", a.get("description", ""))) for a in e["params"]["args"])[:300])
            elif m == "Log.entryAdded" and e["params"]["entry"]["level"] == "error":
                out.append("log.error: " + e["params"]["entry"].get("text", "")[:300] + " " + e["params"]["entry"].get("url", ""))
        self.events = [e for e in self.events if e.get("method") in ("Browser.downloadWillBegin", "Browser.downloadProgress")]
        return out

    async def wait_download(self, timeout: float = 60.0) -> Path | None:
        t0 = time.time()
        while time.time() - t0 < timeout:
            for e in self.events:
                if e.get("method") == "Browser.downloadProgress" and e["params"]["state"] == "completed":
                    guid = e["params"]["guid"]
                    begin = next((x for x in self.events if x.get("method") == "Browser.downloadWillBegin"
                                  and x["params"]["guid"] == guid), None)
                    self.events = [x for x in self.events if x.get("params", {}).get("guid") != guid]
                    p = self.download_dir / guid
                    name = begin["params"]["suggestedFilename"] if begin else guid
                    target = self.download_dir / name
                    if p.exists():
                        p.replace(target)
                    return target if target.exists() else None
            await self.pump(0.3)
        return None

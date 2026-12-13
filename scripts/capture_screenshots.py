"""Capture genuine screenshots of the running app with headless Microsoft Edge / Chrome (CDP).

The app must already be running (Start_DroneLog_Analyzer.bat). The script drives a real
browser through the Chrome DevTools Protocol: it navigates with in-app links (so one
Streamlit session is kept), uploads files through the real file input, clicks buttons
and saves full-page PNGs to screenshots/.

Usage:
    python scripts/capture_screenshots.py [--ulog path/to/log.ulg] [--browser path/to/msedge.exe]
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import itertools
import json
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets  # installed with Streamlit

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "screenshots"
BASE = "http://localhost:8502"
CANDIDATES = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
              r"C:\Program Files\Google\Chrome\Application\chrome.exe", "chromium", "google-chrome"]


class CDP:
    def __init__(self, ws) -> None:
        self.ws = ws
        self.ids = itertools.count(1)

    async def call(self, method: str, **params):
        mid = next(self.ids)
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    async def js(self, expr: str):
        r = await self.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        return r.get("result", {}).get("value")

    async def wait_idle(self, timeout: float = 60.0, settle: float = 2.0) -> None:
        """Wait until Streamlit shows no 'running' indicator for ``settle`` seconds."""
        t0 = time.time()
        quiet_since = None
        while time.time() - t0 < timeout:
            running = await self.js("!!document.querySelector('[data-testid=\"stStatusWidget\"]') || "
                                    "!!document.querySelector('.stSpinner') || "
                                    "!document.querySelector('[data-testid=\"stMain\"]')")
            if running:
                quiet_since = None
            elif quiet_since is None:
                quiet_since = time.time()
            elif time.time() - quiet_since >= settle:
                return
            await asyncio.sleep(0.4)

    async def click_text(self, text: str, selector: str = "button") -> bool:
        return await self.js(
            f"(() => {{ const els=[...document.querySelectorAll({json.dumps(selector)})]"
            f".filter(e => e.innerText.trim().includes({json.dumps(text)})); "
            f"if (!els.length) return false; els[0].click(); return true; }})()")

    async def upload(self, path: Path) -> None:
        for _ in range(60):  # the input exists only once the page has rendered
            doc = await self.call("DOM.getDocument", depth=-1)
            node = await self.call("DOM.querySelector", nodeId=doc["root"]["nodeId"], selector="input[type=file]")
            if node.get("nodeId"):
                break
            await asyncio.sleep(0.5)
        await self.call("DOM.setFileInputFiles", nodeId=node["nodeId"], files=[str(Path(path).resolve())])
        await asyncio.sleep(3)
        await self.wait_idle(timeout=120)

    async def nav(self, slug: str) -> None:
        sel = 'a[href="' + BASE + '/"]' if slug == "overview" else f'a[href$="/{slug}"]'
        await self.js(f"document.querySelector({json.dumps(sel)}).click()")
        await asyncio.sleep(1.0)
        await self.wait_idle()

    async def shot(self, name: str, width: int = 1440, max_height: int = 4200) -> Path:
        # wait until every Plotly container has drawn its SVG (charts render after the script run)
        for _ in range(40):
            pending = await self.js("[...document.querySelectorAll('[data-testid=\"stPlotlyChart\"]')]"
                                    ".filter(c => !c.querySelector('.main-svg')).length")
            if not pending:
                break
            await asyncio.sleep(0.5)
        await asyncio.sleep(1.0)
        h = await self.js("Math.max(document.querySelector('[data-testid=\"stMain\"]')?.scrollHeight || 0, "
                          "document.body.scrollHeight)")
        h = int(min(max(h or 900, 900), max_height))
        await self.call("Emulation.setDeviceMetricsOverride", width=width, height=h, deviceScaleFactor=1, mobile=False)
        await asyncio.sleep(1.5)
        data = await self.call("Page.captureScreenshot", format="png", captureBeyondViewport=False)
        await self.call("Emulation.setDeviceMetricsOverride", width=width, height=900, deviceScaleFactor=1,
                        mobile=False)
        path = OUT / f"{name}.png"
        path.write_bytes(base64.b64decode(data["data"]))
        print(f"saved {path.relative_to(ROOT)} ({width}x{h})")
        return path


async def run(browser: str, ulog: Path | None) -> None:
    OUT.mkdir(exist_ok=True)
    profile = tempfile.mkdtemp(prefix="dla-cdp-")
    port = 9333
    proc = subprocess.Popen([browser, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                             f"--remote-debugging-port={port}", f"--user-data-dir={profile}",
                             "--window-size=1440,900", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json").read())
                page = next(t for t in tabs if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        cdp = CDP(await websockets.connect(page["webSocketDebuggerUrl"], max_size=200 * 1024 * 1024))
        await cdp.call("Page.enable")
        await cdp.call("DOM.enable")

        for scheme in ("dark", "light"):
            await cdp.call("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": scheme}])
            await cdp.call("Page.navigate", url=f"{BASE}/")
            await asyncio.sleep(3)
            await cdp.wait_idle()
            if scheme == "light":
                await cdp.shot("01_overview_synthetic_light")
                continue
            await cdp.shot("01_overview_synthetic_dark")
            await cdp.nav("telemetry")
            await cdp.shot("03_telemetry_timeseries")
            await cdp.click_text("Signal & vibration", "[role='tab']")
            await asyncio.sleep(1)
            await cdp.wait_idle()
            await cdp.shot("04_telemetry_vibration_spectrum")
            await cdp.nav("battery")
            await cdp.shot("05_battery_analysis")
            await cdp.nav("anomalies")
            await cdp.js("document.querySelectorAll('[data-testid=\"stExpander\"] summary')[1]?.click()")
            await asyncio.sleep(1)
            await cdp.shot("06_anomaly_detection_synthetic")
            await cdp.nav("comparison")
            await cdp.shot("07_flight_comparison")
            await cdp.nav("report")
            await cdp.click_text("Generate HTML report")
            await asyncio.sleep(2)
            await cdp.wait_idle(timeout=120)
            await cdp.shot("08_diagnostic_report")
            # CSV upload through the real file input + column mapping + import
            await cdp.nav("upload")
            await cdp.upload(ROOT / "data" / "sample" / "SYNTHETIC_flight_B.csv.gz")
            await cdp.shot("02b_csv_column_mapping")
            await cdp.click_text("Import CSV")
            await asyncio.sleep(2)
            await cdp.wait_idle(timeout=120)
            ok = await cdp.js("document.body.innerText.includes(\"Imported 'SYNTHETIC_flight_B.csv.gz'\")")
            print("CSV import via browser:", "OK" if ok else "FAILED")
            if ulog is not None:
                await cdp.upload(ulog)
                await cdp.click_text("Parse ULog file")
                await asyncio.sleep(2)
                await cdp.wait_idle(timeout=180)
                await cdp.shot("02_upload_real_ulog")
                await cdp.nav("overview")
                await cdp.shot("09_overview_real_px4_log")
                await cdp.nav("battery")
                await cdp.shot("10_battery_real_px4_log")
                await cdp.nav("anomalies")
                await cdp.shot("11_anomalies_real_px4_log")
            # Russian UI
            await cdp.call("Page.navigate", url=f"{BASE}/anomalies?lang=ru")
            await asyncio.sleep(3)
            await cdp.wait_idle()
            await cdp.shot("12_anomalies_russian_ui")
    finally:
        proc.terminate()
        shutil.rmtree(profile, ignore_errors=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ulog", type=Path, default=None)
    ap.add_argument("--browser", default=None)
    args = ap.parse_args()
    browser = args.browser or next((c for c in CANDIDATES if Path(c).exists() or shutil.which(c)), None)
    if browser is None:
        sys.exit("No Edge/Chrome found; pass --browser")
    asyncio.run(run(browser, args.ulog))


if __name__ == "__main__":
    main()

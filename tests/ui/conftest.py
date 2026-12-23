"""Browser tests: a real headless Chrome drives the web page served by a test server.

Each test module gets a fresh server (temporary database, token "ui-token") on a free
port, and a headless Chrome talking the DevTools protocol. Skipped when Chrome or Edge
isn't installed. Screenshots go to tests/ui/artifacts/ (ignored by git).
"""

import base64
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import pytest
import uvicorn
import websocket

from lifemanager.config import Settings
from lifemanager.main import create_app

TOKEN = "ui-token"
ARTIFACTS = Path(__file__).parent / "artifacts"
BROWSERS = [
    os.environ.get("CHROME", ""),
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium",
]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Browser:
    """A minimal DevTools-protocol client for one page."""

    def __init__(self, exe: str):
        self.port = free_port()
        self.profile = tempfile.mkdtemp(prefix="lm-ui-")
        self.proc = subprocess.Popen(
            [exe, "--headless=new", f"--remote-debugging-port={self.port}", f"--user-data-dir={self.profile}",
             "--no-first-run", "--hide-scrollbars", "--disable-gpu", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ws_url = None
        for _ in range(80):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/list") as r:
                    pages = [p for p in json.load(r) if p["type"] == "page"]
                if pages:
                    ws_url = pages[0]["webSocketDebuggerUrl"]
                    break
            except OSError:
                pass
            time.sleep(0.1)
        assert ws_url, "Chrome did not start"
        self.ws = websocket.create_connection(ws_url, timeout=15, suppress_origin=True)
        self.next_id = 0
        self.errors: list[str] = []
        for method in ("Page.enable", "Runtime.enable", "Log.enable"):
            self.send(method)

    def send(self, method: str, params: dict | None = None) -> dict:
        self.next_id += 1
        my_id = self.next_id
        self.ws.send(json.dumps({"id": my_id, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == my_id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})
            self._event(msg)

    def _event(self, msg: dict) -> None:
        m, p = msg.get("method"), msg.get("params", {})
        if m == "Runtime.exceptionThrown":
            self.errors.append(p["exceptionDetails"].get("exception", {}).get("description", "exception"))
        elif m == "Runtime.consoleAPICalled" and p.get("type") == "error":
            self.errors.append(" ".join(str(a.get("value", a.get("description", ""))) for a in p["args"]))
        elif m == "Log.entryAdded" and p["entry"]["level"] == "error":
            self.errors.append(p["entry"]["text"])

    def js(self, expr: str):
        r = self.send("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
        if "exceptionDetails" in r:
            raise RuntimeError(f"JS error in {expr!r}: {r['exceptionDetails'].get('text')}")
        return r["result"].get("value")

    def wait(self, expr: str, timeout: float = 6.0):
        end = time.time() + timeout
        while time.time() < end:
            value = self.js(expr)
            if value:
                return value
            time.sleep(0.1)
        raise AssertionError(f"Timed out waiting for: {expr}")

    def size(self, width: int, height: int, mobile: bool = False) -> None:
        self.send("Emulation.setDeviceMetricsOverride",
                  {"width": width, "height": height, "deviceScaleFactor": 2 if mobile else 1, "mobile": mobile})

    def goto(self, url: str) -> None:
        self.send("Page.navigate", {"url": url})
        self.wait("document.readyState === 'complete'")

    def screenshot(self, name: str) -> None:
        ARTIFACTS.mkdir(exist_ok=True)
        data = self.send("Page.captureScreenshot", {"format": "png"})["data"]
        (ARTIFACTS / f"{name}.png").write_bytes(base64.b64decode(data))

    def close(self) -> None:
        try:
            self.ws.close()
        finally:
            self.proc.kill()
            self.proc.wait(timeout=10)
            shutil.rmtree(self.profile, ignore_errors=True)


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("ui")
    settings = Settings(token=TOKEN, db_path=tmp / "life.db", backup_dir=tmp / "b")
    app = create_app(settings, clock=lambda: datetime(2026, 12, 21, 10, 0))
    port = free_port()
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    srv.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="module")
def browser():
    exe = next((b for b in BROWSERS if b and Path(b).exists()), None)
    if not exe:
        pytest.skip("Chrome or Edge is not installed")
    b = Browser(exe)
    yield b
    b.close()


@pytest.fixture()
def signed_in(browser, server):
    """Desktop-size page with the token saved, on the Today view."""
    browser.size(1440, 900)
    browser.goto(server + "/")
    browser.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    browser.goto(server + "/#today")
    browser.wait("!document.getElementById('view-today').hidden && document.querySelectorAll('.habit-card').length > 0")
    browser.errors.clear()
    return browser

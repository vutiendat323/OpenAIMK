"""Render Robot Trend's fallback pictures and review turns with Wobnimo's `snapshot`.

Run from the repository root: .venv/bin/python -I frontend/scripts/render-pet-snapshots.py

It starts its own Vite dev server on port 5199 (never another session's), opens
scripts/pet-snapshots.html in headless Chromium and writes:
  frontend/public/pet/trend-<state>.webp   the kiosk's fallback pictures (384 px)
  output/trend-robot/turn-<degrees>.png    idle at 0, 45, 90 and 180 degrees (512 px)
  output/trend-robot/face-<state>.png      every state, for reviewing the faces (320 px)
Headless Chromium draws with SwiftShader on the CPU (its Vulkan GPU path loses the context
on Wobnimo's shader); the whole run takes about ten seconds.
"""

import base64
import os
import signal
import subprocess
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "frontend"
PORT = 5199
URL = f"http://127.0.0.1:{PORT}/scripts/pet-snapshots.html"


def wait_for_server(deadline):
    while time.monotonic() < deadline:
        try:
            urllib.request.urlopen(URL, timeout=1)
            return
        except OSError:
            time.sleep(0.5)
    raise RuntimeError(f"Vite did not start on port {PORT}")


def main():
    vite = subprocess.Popen(
        ["npx", "vite", "--port", str(PORT), "--strictPort", "--host", "127.0.0.1"],
        cwd=FRONTEND,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        wait_for_server(time.monotonic() + 60)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path="/usr/bin/chromium-browser")
            page = browser.new_page()
            page.goto(URL)
            page.wait_for_function(
                "window.snapshots || window.snapshotError", timeout=15 * 60 * 1000, polling=2000
            )
            error = page.evaluate("window.snapshotError")
            if error:
                raise RuntimeError(error)
            pictures = page.evaluate("window.snapshots")
            browser.close()
    finally:
        os.killpg(vite.pid, signal.SIGTERM)
    review = ROOT / "output/trend-robot"
    review.mkdir(parents=True, exist_ok=True)
    for name, url in pictures.items():
        data = base64.b64decode(url.split(",", 1)[1])
        folder = FRONTEND / "public/pet" if name.startswith("trend-") else review
        path = folder / (name + (".webp" if name.startswith("trend-") else ".png"))
        path.write_bytes(data)
        print(path.relative_to(ROOT))


if __name__ == "__main__":
    main()

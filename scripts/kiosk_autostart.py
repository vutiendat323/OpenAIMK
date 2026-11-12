#!/usr/bin/env python3
"""Start the kiosk when the machine boots (GNOME auto-login runs this at login).

1. `scripts/kiosk.py start` for every service (already running ones are left as they are).
2. Wait until the API answers.
3. Open the kiosk page in Chromium fullscreen (same as the manager's "Mở kiosk").

Install or remove the login entry:
    .venv/bin/python scripts/kiosk_autostart.py --install
    .venv/bin/python scripts/kiosk_autostart.py --remove
What happened at the last login is in `.runtime/kiosk-autostart.log`.
"""

import argparse
import sys
import time
import urllib.request
from pathlib import Path

try:  # run as `scripts.kiosk_autostart` (tests) or as a script from this folder (at login)
    from scripts import kiosk_manager as core
except ImportError:  # pragma: no cover
    import kiosk_manager as core

ENTRY = Path.home() / ".config/autostart/trend-kiosk-autostart.desktop"
LOG = core.RUNTIME / "kiosk-autostart.log"
API_WAIT = 300  # seconds; the first start after boot loads models


def api_answers(port=core.API_PORT):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
            return r.status == 200
    except OSError:
        return False


def wait_for_api(probe=api_answers, timeout=API_WAIT, clock=time.monotonic, sleep=time.sleep):
    deadline = clock() + timeout
    while True:
        if probe():
            return True
        if clock() >= deadline:
            return False
        sleep(2)


def run(start, ready, open_page, log_path=LOG):
    """Start, wait, open. The page opens even after a failure, so staff see the kiosk state."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a") as log:

        def note(text):
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
            log.flush()

        note("login: starting the kiosk services")
        started, message = start()
        note(("started: " if started else "start failed: ") + (message or "-"))
        api_ready = ready()
        note("API ready" if api_ready else f"API not ready after {API_WAIT} s; opening anyway")
        fullscreen = open_page()
        note("page opened fullscreen" if fullscreen else "page opened in the default browser")
    return 0 if started and api_ready else 1


def autostart_entry(python, script, workdir):
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Trend Kiosk (tự khởi động)\n"
        "Comment=Bật các dịch vụ kiosk Trend và mở trang kiosk toàn màn hình khi đăng nhập\n"
        f"Exec={python} {script}\n"
        f"Path={workdir}\n"
        "Icon=applications-system\n"
        "Terminal=false\n"
        "X-GNOME-Autostart-enabled=true\n"
        # Let the desktop, audio devices and network settle first.
        "X-GNOME-Autostart-Delay=10\n"
    )


def install(target=ENTRY, remove=False):
    if remove:
        if target.exists():
            target.unlink()
            return True
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    python = core.ROOT / ".venv/bin/python"
    target.write_text(autostart_entry(python, Path(__file__).resolve(), core.ROOT))
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--install", action="store_true", help="start the kiosk at every login")
    group.add_argument("--remove", action="store_true", help="stop starting it at login")
    args = parser.parse_args(argv)
    if args.install:
        install()
        print(f"Đã bật tự khởi động: {ENTRY}")
        return 0
    if args.remove:
        print("Đã tắt tự khởi động." if install(remove=True) else "Tự khởi động chưa được bật.")
        return 0
    return run(
        start=lambda: core.run_launcher("start", "all"),
        ready=wait_for_api,
        open_page=core.open_kiosk,
    )


if __name__ == "__main__":
    sys.exit(main())

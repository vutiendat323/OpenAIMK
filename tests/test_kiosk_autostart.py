"""Start at login: services first, then the kiosk page fullscreen once the API answers."""

from scripts import kiosk_autostart as autostart


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def test_waits_until_the_api_answers():
    clock = Clock()
    answers = iter([False, False, True])
    assert autostart.wait_for_api(lambda: next(answers), 60, clock, clock.sleep)
    assert clock.now == 4  # two failed probes, two seconds apart


def test_gives_up_waiting_after_the_timeout():
    clock = Clock()
    assert not autostart.wait_for_api(lambda: False, 10, clock, clock.sleep)
    assert clock.now >= 10


def test_starts_the_services_then_opens_the_page_when_ready(tmp_path):
    calls = []
    log = tmp_path / "autostart.log"
    code = autostart.run(
        start=lambda: calls.append("start") or (True, "api: running"),
        ready=lambda: calls.append("wait") or True,
        open_page=lambda: calls.append("open") or True,
        log_path=log,
    )
    assert code == 0
    assert calls == ["start", "wait", "open"]
    assert "api: running" in log.read_text()


def test_opens_the_page_even_when_a_start_fails_or_the_api_is_slow(tmp_path):
    """Staff then see the kiosk page (or its error) instead of an empty desktop."""
    calls = []
    log = tmp_path / "autostart.log"
    code = autostart.run(
        start=lambda: (False, "avatar: port 8010 is already in use"),
        ready=lambda: False,
        open_page=lambda: calls.append("open") or True,
        log_path=log,
    )
    assert code == 1
    assert calls == ["open"]
    text = log.read_text()
    assert "port 8010 is already in use" in text
    assert "API not ready" in text


def test_the_login_entry_runs_the_autostart_without_a_terminal(tmp_path):
    entry = autostart.autostart_entry(tmp_path / "python", tmp_path / "auto.py", tmp_path)
    assert entry.startswith("[Desktop Entry]")
    assert f"Exec={tmp_path / 'python'} {tmp_path / 'auto.py'}" in entry
    assert "Terminal=false" in entry
    assert "X-GNOME-Autostart-enabled=true" in entry


def test_install_and_remove_the_login_entry(tmp_path):
    target = tmp_path / "autostart" / "trend-kiosk-autostart.desktop"
    autostart.install(target)
    assert target.read_text().startswith("[Desktop Entry]")
    assert autostart.install(target, remove=True) is True
    assert not target.exists()
    assert autostart.install(target, remove=True) is False  # nothing left to remove

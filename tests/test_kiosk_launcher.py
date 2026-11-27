import os
import subprocess
import sys

from scripts.kiosk import identity


def test_ditto_manifest_selects_owned_server_and_source(tmp_path, monkeypatch):
    import json

    from scripts import kiosk

    monkeypatch.setattr(kiosk, "ROOT", tmp_path)
    (tmp_path / "source.mp4").touch()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/ditto_server.py").touch()
    manifest = tmp_path / "avatar.json"
    manifest.write_text(
        json.dumps(
            {
                "engine": "ditto",
                "source": "source.mp4",
                "gpu_budget": 0.8,
                "render_fps": 20,
                "motion_stride_ms": 160,
                "renderer_backend": "tensorrt",
                "expression_mode": "source-relative",
                "lip_opening_limit": 0.035,
                "composite": "full-face",
                "closed_source": True,
                "presentation_lead_ms": 360,
                "reference_frame": 0,
                "lip_factor": 0.5,
                "lip_width": 0.5,
                "whole_head": True,
                "wave": False,
            }
        )
    )
    command = kiosk.avatar_command(["old-server"], manifest)
    assert str(tmp_path / "scripts/ditto_server.py") in command
    assert command[command.index("--source") + 1] == str(tmp_path / "source.mp4")
    assert "old-server" not in command
    assert command[command.index("--gpu-budget") + 1] == "0.8"
    assert command[command.index("--render-fps") + 1] == "20"
    assert command[command.index("--motion-stride-ms") + 1] == "160"
    assert command[command.index("--renderer-backend") + 1] == "tensorrt"
    assert command[command.index("--expression-mode") + 1] == "source-relative"
    assert command[command.index("--lip-opening-limit") + 1] == "0.035"
    assert command[command.index("--composite") + 1] == "full-face"
    assert "--closed-source" in command
    assert command[command.index("--presentation-lead-ms") + 1] == "360"
    assert command[command.index("--reference-frame") + 1] == "0"
    assert command[command.index("--lip-factor") + 1] == "0.5"
    assert command[command.index("--lip-width") + 1] == "0.5"
    assert "--whole-head" in command
    assert "--no-wave" in command


def test_missing_ditto_source_fails_before_start(tmp_path):
    import json

    import pytest

    from scripts import kiosk

    manifest = tmp_path / "avatar.json"
    manifest.write_text(json.dumps({"engine": "ditto", "source": str(tmp_path / "absent.mp4")}))
    with pytest.raises(ValueError, match="source video missing"):
        kiosk.avatar_command([], manifest)


def test_exited_process_is_not_reported_as_running():
    child = subprocess.Popen([sys.executable, "-c", "pass", "trendcoffee"])
    try:
        os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOWAIT)
        assert identity(child.pid) is None
    finally:
        child.wait()


def test_stop_waits_for_exit_after_port_has_closed(monkeypatch, tmp_path):
    from scripts import kiosk

    checks = []
    monkeypatch.setattr(kiosk, "RUNTIME", tmp_path)
    monkeypatch.setattr(sys, "argv", ["kiosk.py", "stop", "--service", "api"])
    monkeypatch.setattr(kiosk, "record", lambda name: {"pid": 123456, "started": "test"})
    monkeypatch.setattr(kiosk.os, "getpgid", lambda pid: pid)
    monkeypatch.setattr(kiosk.os, "killpg", lambda *args: None)
    monkeypatch.setattr(kiosk.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(kiosk, "listening", lambda port: False)

    def identity(pid):
        checks.append(pid)
        return "still_closing" if len(checks) < 4 else None

    monkeypatch.setattr(kiosk, "identity", identity)
    kiosk.main()
    assert len(checks) == 4


def test_avatar_remains_owned_after_changing_into_checkout(monkeypatch, tmp_path):
    from scripts import kiosk

    monkeypatch.setattr(kiosk, "ROOT", tmp_path)
    checkout = tmp_path / ".runtime/LiveTalking"
    checkout.mkdir(parents=True)

    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import time; print('ready', flush=True); time.sleep(10)",
            str(tmp_path / "scripts/livetalking_local.py"),
        ],
        cwd=checkout,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert child.stdout.readline().strip() == "ready"
        assert identity(child.pid) is not None
    finally:
        child.terminate()
        child.wait()


def test_manifest_passes_the_rest_clip_and_head_drive(tmp_path, monkeypatch):
    import json

    from scripts import kiosk

    monkeypatch.setattr(kiosk, "ROOT", tmp_path)
    for name in ("source.mp4", "rest.mp4"):
        (tmp_path / name).touch()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/ditto_server.py").touch()
    manifest = tmp_path / "avatar.json"
    manifest.write_text(
        json.dumps(
            {
                "engine": "ditto",
                "source": "source.mp4",
                "rest_source": "rest.mp4",
                "drive_head": True,
                "head_gain": 0.4,
                "turn_gain": 0.25,
                "composite": "full-face",
            }
        )
    )
    command = kiosk.avatar_command(["old-server"], manifest)
    assert command[command.index("--turn-gain") + 1] == "0.25"
    assert command[command.index("--rest-source") + 1] == str(tmp_path / "rest.mp4")
    assert "--drive-head" in command
    assert command[command.index("--head-gain") + 1] == "0.4"


def test_missing_rest_clip_fails_before_start(tmp_path, monkeypatch):
    import json

    import pytest

    from scripts import kiosk

    monkeypatch.setattr(kiosk, "ROOT", tmp_path)
    (tmp_path / "source.mp4").touch()
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/ditto_server.py").touch()
    manifest = tmp_path / "avatar.json"
    manifest.write_text(
        json.dumps({"engine": "ditto", "source": "source.mp4", "rest_source": "missing.mp4"})
    )
    with pytest.raises(ValueError, match="rest"):
        kiosk.avatar_command(["old-server"], manifest)


def test_local_settings_file_supplies_values_the_shell_did_not_export(tmp_path):
    """2026-11-08: staff should not have to export TREND_STAFF_TOKEN before every start."""
    from scripts import kiosk

    settings = tmp_path / "kiosk.env"
    settings.write_text(
        "# local, never committed\n"
        "TREND_STAFF_TOKEN='from-file'\n"
        'TREND_PRINT_QUEUE="Other-Printer"\n'
        "\n"
        "not a setting\n"
    )
    assert kiosk.local_settings(settings) == {
        "TREND_STAFF_TOKEN": "from-file",
        "TREND_PRINT_QUEUE": "Other-Printer",
    }
    assert kiosk.local_settings(tmp_path / "missing.env") == {}

    env = kiosk.service_environment({"PATH": "/bin"}, settings)
    assert env["TREND_STAFF_TOKEN"] == "from-file"
    assert env["TREND_PRINT_QUEUE"] == "Other-Printer"
    exported = kiosk.service_environment({"TREND_STAFF_TOKEN": "exported"}, settings)
    assert exported["TREND_STAFF_TOKEN"] == "exported", "an exported value wins over the file"
    assert kiosk.service_environment({}, tmp_path / "missing.env")["TREND_PRINT_QUEUE"] == (
        "GP-C180I"
    )


def test_a_record_from_an_earlier_boot_is_never_the_running_service(tmp_path, monkeypatch):
    """2026-11-10 10:43 reboot: a new process got the old API's pid 3003 and the same start tick
    (boots are that regular), so the launcher thought the API ran and never started it."""
    from scripts import kiosk

    monkeypatch.setattr(kiosk, "RUNTIME", tmp_path)
    monkeypatch.setattr(kiosk, "identity", lambda pid: "1772")
    monkeypatch.setattr(kiosk, "boot_id", lambda: "boot-now")
    (tmp_path / "kiosk-api.json").write_text(
        '{"pid": 3003, "started": "1772", "boot": "boot-before"}'
    )
    assert kiosk.record("api") is None
    (tmp_path / "kiosk-api.json").write_text('{"pid": 3003, "started": "1772", "boot": "boot-now"}')
    assert kiosk.record("api") == {"pid": 3003, "started": "1772", "boot": "boot-now"}
    # Records written before boot ids existed are only trusted within the current boot.
    (tmp_path / "kiosk-api.json").write_text('{"pid": 3003, "started": "1772"}')
    monkeypatch.setattr(kiosk, "boot_time", lambda: 2000.0)
    import os

    os.utime(tmp_path / "kiosk-api.json", (1000.0, 1000.0))  # written before this boot
    assert kiosk.record("api") is None
    os.utime(tmp_path / "kiosk-api.json", (3000.0, 3000.0))
    assert kiosk.record("api") is not None


def test_boot_id_reads_the_kernel_boot_id():
    from scripts import kiosk

    value = kiosk.boot_id()
    assert value and value == kiosk.boot_id()


def test_start_all_leaves_the_3d_avatar_off_and_it_starts_only_by_name(monkeypatch, tmp_path):
    # User decision 2026-11-14: the kiosk uses the Pet only; the 3D avatar (port 8010, GPU) must
    # not start with "start" (autostart, Kiosk Manager "all"), only when asked for by name.
    from scripts import kiosk

    started = []

    class Child:
        pid = 4242

    monkeypatch.setattr(kiosk, "RUNTIME", tmp_path)
    monkeypatch.setattr(kiosk, "record", lambda name: None)
    monkeypatch.setattr(kiosk, "listening", lambda port: False)
    monkeypatch.setattr(kiosk, "identity", lambda pid: "1")
    monkeypatch.setattr(kiosk, "boot_id", lambda: "boot")
    monkeypatch.setattr(kiosk.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(kiosk, "service_environment", lambda environ, path: {})
    monkeypatch.setattr(
        kiosk.subprocess, "Popen", lambda command, **kw: started.append(command) or Child()
    )
    monkeypatch.setattr(kiosk.os, "chdir", lambda path: None)
    monkeypatch.setattr(sys, "argv", ["kiosk.py", "start"])
    kiosk.main()
    names = [n for n, (_, command) in kiosk.SERVICES.items() if command in started]
    assert names == ["visual", "api"]

    started.clear()
    monkeypatch.setattr(sys, "argv", ["kiosk.py", "start", "--service", "avatar"])
    kiosk.main()
    assert started and started[0][:3] == kiosk.SERVICES["avatar"][1][:3]

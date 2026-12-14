"""Fail closed at the boundary between AV evidence and native voice."""

import asyncio
import base64
from pathlib import Path

from trendcoffee.av_transport import accepted_pcm
from trendcoffee.codex_voice import CodexVoice


def test_only_current_fusion_approved_audio_can_reach_native_voice():
    pcm = b"\x01\x02" * 1280
    for verdict, reason, locked, fresh in [
        ("unknown", "kept", False, True),
        ("UNCERTAIN", "kept", True, True),
        ("ACCEPT", "kept", True, False),
        ("REJECT", "silenced_reject", True, True),
        ("UNCERTAIN", "kept", False, True),
        ("REJECT", "kept_target_onset", True, True),
        ("ACCEPT", "kept_target_onset", False, True),
        ("ACCEPT", "kept_target_tail", True, False),
    ]:
        assert accepted_pcm(
            pcm, verdict=verdict, reason=reason, locked=locked, fresh=fresh
        ) == bytes(len(pcm))
    assert accepted_pcm(pcm, verdict="ACCEPT", reason="kept", locked=True, fresh=True) == pcm
    assert (
        accepted_pcm(pcm, verdict="UNCERTAIN", reason="separated", locked=True, fresh=True) == pcm
    )
    assert accepted_pcm(pcm, verdict="None", reason="kept_onset", locked=True, fresh=True) == pcm
    for reason in ("kept_target_onset", "kept_target_tail"):
        assert accepted_pcm(pcm, verdict="ACCEPT", reason=reason, locked=True, fresh=True) == pcm


def test_native_voice_uses_filtered_pcm_transport():
    async def run():
        native = CodexVoice(".")
        native.callbacks["thread"] = (None, None)
        sent = []

        async def request(method, params, **kwargs):
            sent.append((method, params))
            if method == "thread/realtime/start":
                if "thread" in native.started:
                    native.started["thread"].set_result({"threadId": "thread"})
                else:
                    native.sdp["thread"].set_result("fixture-answer")
            return {}

        native.request = request
        await native.start_audio("thread")
        assert sent[0][1]["transport"] == {"type": "websocket"}
        for key in ("delegationAckFiller", "codexResponseHandoffMode", "prompt"):
            assert key not in sent[0][1], f"{key}: Codex's own default applies (2026-11-12 A/B)"
        assert sent[0][1]["includeStartupContext"] is False
        await native.append_audio("thread", b"\x01\x00" * 1280)
        method, params = sent[-1]
        assert method == "thread/realtime/appendAudio"
        assert params["audio"]["sampleRate"] == 16000
        assert base64.b64decode(params["audio"]["data"]) == b"\x01\x00" * 1280
        assert await native.start_voice("thread", "fixture-offer") == "fixture-answer"
        params = sent[-1][1]
        assert params["transport"] == {"type": "webrtc", "sdp": "fixture-offer"}
        assert "delegationAckFiller" not in params and "codexResponseHandoffMode" not in params

    asyncio.run(run())


def test_mcp_overrides_are_dotted_keys_not_quoted_literal_names(tmp_path):
    home = tmp_path / ".runtime" / "codex-home"
    home.mkdir(parents=True)
    (home / "config.toml").write_text('[mcp_servers.some-server]\ncommand = "x"\n')
    overrides = [arg for arg in CodexVoice(tmp_path).argv() if arg.startswith("mcp_servers.")]
    assert overrides == ["mcp_servers.some-server.enabled=false"]
    assert all('"' not in arg for arg in overrides)


def test_the_app_server_disables_only_mcp_servers_its_own_home_defines(tmp_path, monkeypatch):
    """2026-11-14: with the kiosk CODEX_HOME, `mcp_servers.codegraph.enabled=false` for a server
    defined only in the owner's config made the app-server exit ("invalid transport"). The project
    .codex/config.toml is not loaded either: the kiosk home does not trust the project."""
    owner = tmp_path / "owner-codex"
    owner.mkdir()
    (owner / "config.toml").write_text('[mcp_servers.codegraph]\ncommand = "x"\n')
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "config.toml").write_text('[mcp_servers.trendcoffee]\ncommand = "x"\n')
    monkeypatch.setenv("CODEX_HOME", str(owner))
    assert not [arg for arg in CodexVoice(tmp_path).argv() if arg.startswith("mcp_servers.")]


def test_the_app_server_is_not_started_with_the_removed_realtime_conversation_flag():
    """Codex 0.167.2 lists `realtime_conversation` as removed; voice listing works without it
    (checked 2026-11-12 against the installed CLI), so the kiosk no longer enables it."""
    args = CodexVoice(".").argv()
    enabled = {args[i + 1] for i, arg in enumerate(args[:-1]) if arg == "--enable"}
    assert "realtime_conversation" not in enabled
    assert "code_mode_host" in enabled, "the flags the kiosk still needs stay"


def test_native_business_tools_keep_required_code_mode_host_available():
    args = CodexVoice(".").argv()
    disabled = {args[i + 1] for i, arg in enumerate(args[:-1]) if arg == "--disable"}
    assert "shell_tool" in disabled
    assert "code_mode_host" not in disabled
    assert "apps" in disabled
    assert "plugins" in disabled


def test_guest_thread_uses_luna_medium_without_fast_or_model_fallback():
    """User decision 2026-11-12: upgrade guest reasoning effort from low to medium."""

    async def run():
        native = CodexVoice(".")
        requests = []

        async def start():
            pass

        async def request(method, params):
            requests.append((method, params))
            return {"thread": {"id": "guest-thread"}}

        native.start, native.request = start, request
        assert await native.create_thread([], None, None) == "guest-thread"
        method, params = requests[0]
        assert method == "thread/start"
        assert params["model"] == "gpt-6-luna"
        assert "serviceTier" not in params
        assert params["config"]["model_reasoning_effort"] == "medium"
        assert params["allowProviderModelFallback"] is False

    asyncio.run(run())


def test_guest_thread_leaves_out_coding_context_codex_would_load():
    """The repo's AGENTS.md and the host's skill list (~26k chars) are not for guests."""

    async def run():
        native = CodexVoice(".")
        requests = []

        async def start():
            pass

        async def request(method, params):
            requests.append((method, params))
            return {"thread": {"id": "guest-thread"}}

        native.start, native.request = start, request
        await native.create_thread([], None, None)
        config = requests[0][1]["config"]
        assert config["project_doc_max_bytes"] == 0
        assert config["skills.include_instructions"] is False

    asyncio.run(run())


def test_native_process_exit_notifies_guest_to_stop_voice():
    async def run():
        events = []

        class Output:
            async def readline(self):
                return b""

        class Process:
            stdout = Output()

        native = CodexVoice(".")
        native.process = Process()

        async def notify(method, params):
            events.append(method)

        native.callbacks["guest"] = (None, notify)
        await native._read()
        assert "thread/realtime/closed" in events

    asyncio.run(run())


def test_codex_is_resolved_when_service_path_omits_user_bin(monkeypatch, tmp_path):
    import shutil
    from pathlib import Path

    binary = tmp_path / ".local/bin/codex"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", "/usr/bin")
    monkeypatch.setattr(shutil, "which", lambda executable: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert CodexVoice(".").argv()[0] == str(binary)
    assert CodexVoice(".", executable="/custom/codex").argv()[0] == "/custom/codex"


def test_fusion_begin_waits_for_matching_worker_session_ready():
    from types import SimpleNamespace

    from trendcoffee.av_transport import FusionProcess

    async def run():
        fusion = FusionProcess(".", None)
        output = asyncio.StreamReader()
        fusion.process = SimpleNamespace(stdout=output)
        sent = asyncio.Event()
        events = []

        async def start():
            pass

        async def write(message):
            assert message["presence_stay_m"] == 1.25
            sent.set()

        async def event(message):
            events.append(message)

        fusion.start, fusion._write = start, write
        reader = asyncio.create_task(fusion._read())
        begin = asyncio.create_task(fusion.begin(7, "fixture", event, 9, 1.25))
        try:
            await sent.wait()
            await asyncio.sleep(0)
            assert not begin.done(), "begin returned before the worker initialized the session"
            output.feed_data(b'{"type":"session_ready","generation":6,"request_id":1}\n')
            await asyncio.sleep(0)
            assert not begin.done()
            output.feed_data(b'{"type":"session_ready","generation":7,"request_id":0}\n')
            await asyncio.sleep(0)
            assert not begin.done()
            output.feed_data(b'{"type":"session_ready","generation":7,"request_id":1}\n')
            await asyncio.wait_for(begin, 1)
        finally:
            begin.cancel()
            reader.cancel()
            await asyncio.gather(begin, reader, return_exceptions=True)

    asyncio.run(run())


def test_the_app_server_uses_a_kiosk_codex_home_without_the_owners_agents_md(tmp_path, monkeypatch):
    """2026-11-14: the owner's ~/.codex/AGENTS.md (coding instructions) reached every guest thread;
    project_doc_max_bytes=0 only limits project files. The kiosk's own CODEX_HOME shares the login
    (auth.json link) and nothing else."""
    owner = tmp_path / "owner-codex"
    owner.mkdir()
    (owner / "auth.json").write_text("{}")
    (owner / "AGENTS.md").write_text("coding rules")
    monkeypatch.setenv("CODEX_HOME", str(owner))
    env = CodexVoice(tmp_path).environment()
    home = Path(env["CODEX_HOME"])
    assert home == tmp_path / ".runtime" / "codex-home"
    assert not (home / "AGENTS.md").exists()
    assert (home / "auth.json").resolve() == (owner / "auth.json").resolve()
    # Running twice keeps the link.
    assert Path(CodexVoice(tmp_path).environment()["CODEX_HOME"]) == home


def test_40ms_audio_packets_are_accepted_by_codex_voice_and_fusion():
    from types import SimpleNamespace

    from trendcoffee.av_transport import FusionProcess

    async def run():
        native = CodexVoice(".")
        native.callbacks["thread"] = (None, None)
        sent = []

        async def request(method, params, **kwargs):
            sent.append((method, params))
            return {}

        native.request = request
        pcm40 = b"\x01\x00" * 640
        await native.append_audio("thread", pcm40)
        method, params = sent[-1]
        assert method == "thread/realtime/appendAudio"
        assert params["audio"]["samplesPerChannel"] == 640
        assert base64.b64decode(params["audio"]["data"]) == pcm40

        fusion = FusionProcess(".", None)
        fusion.generation = 3
        fusion.process = SimpleNamespace(
            stdin=SimpleNamespace(transport=SimpleNamespace(get_write_buffer_size=lambda: 0))
        )
        written = []

        async def write(message):
            written.append(message)

        fusion._write = write
        await fusion.audio(pcm40)
        assert len(written) == 1
        assert written[0]["type"] == "audio"
        assert base64.b64decode(written[0]["data"]) == pcm40

    asyncio.run(run())

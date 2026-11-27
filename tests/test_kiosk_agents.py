"""The kiosk's service rules as a file, and where they reach Codex (spec 2026-11-23 Part 1)."""

import asyncio
import logging
from types import SimpleNamespace


def test_the_rules_are_read_from_the_versioned_file():
    from trendcoffee import codex_voice

    assert codex_voice.RULES_FILE.name == "kiosk_agents.md"
    assert codex_voice.INSTRUCTIONS == codex_voice.RULES_FILE.read_text(encoding="utf-8")


def test_the_rules_file_has_no_coding_instructions():
    from trendcoffee.codex_voice import INSTRUCTIONS

    assert INSTRUCTIONS.startswith("You serve Trend Coffee guests at the kiosk")
    for word in ("git ", "pytest", "commit", "refactor"):
        assert word not in INSTRUCTIONS


ITEM = {"id": "a1b2c3", "name": "Latte", "category": "cà phê", "price_vnd": 45000}


def fake(voice):
    voice.process = SimpleNamespace(returncode=None)  # start() returns at once
    sent = []

    async def request(method, params, *, timeout=None):
        sent.append((method, params))
        return {"thread": {"id": "t1"}} if method == "thread/start" else {}

    voice.request = request
    return sent


def thread_start(voice):
    sent = fake(voice)

    async def tool(params):
        return {}

    async def event(method, params):
        pass

    asyncio.run(voice._create_thread([], tool, event, catalog=[ITEM]))
    return next(params for method, params in sent if method == "thread/start")


def test_agents_md_placement_writes_the_rules_and_sends_only_the_menu(tmp_path):
    from trendcoffee.codex_voice import (
        AGENTS_MARK,
        BASE_INSTRUCTIONS_AGENTS_MD,
        INSTRUCTIONS,
        CodexVoice,
    )

    home = tmp_path / "home"
    voice = CodexVoice(tmp_path, home=home, rules="agents_md")
    voice.sync_agents_md()
    assert (home / "AGENTS.md").read_text(encoding="utf-8") == AGENTS_MARK + "\n" + INSTRUCTIONS
    params = thread_start(voice)
    assert "QR PAYMENT RULE" not in params["developerInstructions"]
    assert ITEM["id"] in params["developerInstructions"]
    assert params["baseInstructions"] == BASE_INSTRUCTIONS_AGENTS_MD
    assert "AGENTS.md" in BASE_INSTRUCTIONS_AGENTS_MD
    assert params["config"]["project_doc_max_bytes"] == 0


def test_developer_placement_is_today_and_removes_a_kiosk_written_agents_md(tmp_path):
    from trendcoffee.codex_voice import AGENTS_MARK, BASE_INSTRUCTIONS, INSTRUCTIONS, CodexVoice

    home = tmp_path / "home"
    home.mkdir()
    (home / "AGENTS.md").write_text(AGENTS_MARK + "\nold rules", encoding="utf-8")
    voice = CodexVoice(tmp_path, home=home, rules="developer")
    voice.sync_agents_md()
    assert not (home / "AGENTS.md").exists(), "the rules would reach Codex twice"
    params = thread_start(voice)
    assert params["developerInstructions"].startswith(INSTRUCTIONS)
    assert params["baseInstructions"] == BASE_INSTRUCTIONS


def test_a_foreign_agents_md_is_kept_aside_with_a_warning(tmp_path, caplog):
    from trendcoffee.codex_voice import AGENTS_MARK, CodexVoice

    home = tmp_path / "home"
    home.mkdir()
    (home / "AGENTS.md").write_text("hand written", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        CodexVoice(tmp_path, home=home, rules="agents_md").sync_agents_md()
    assert (home / "AGENTS.md.replaced").read_text(encoding="utf-8") == "hand written"
    assert (home / "AGENTS.md").read_text(encoding="utf-8").startswith(AGENTS_MARK)
    assert "AGENTS.md.replaced" in caplog.text


def test_a_foreign_agents_md_is_left_alone_in_developer_placement(tmp_path, caplog):
    from trendcoffee.codex_voice import CodexVoice

    home = tmp_path / "home"
    home.mkdir()
    (home / "AGENTS.md").write_text("hand written", encoding="utf-8")
    with caplog.at_level(logging.WARNING):
        CodexVoice(tmp_path, home=home, rules="developer").sync_agents_md()
    assert (home / "AGENTS.md").read_text(encoding="utf-8") == "hand written"
    assert "every guest thread" in caplog.text


def test_an_unknown_placement_falls_back_to_the_default(tmp_path, monkeypatch, caplog):
    from trendcoffee.codex_voice import CodexVoice

    monkeypatch.setenv("TREND_CODEX_RULES", "both")
    with caplog.at_level(logging.WARNING):
        voice = CodexVoice(tmp_path, home=tmp_path / "home")
    assert voice.rules == "developer"
    assert "TREND_CODEX_RULES" in caplog.text


def test_the_placement_comes_from_the_environment(tmp_path, monkeypatch):
    from trendcoffee.codex_voice import CodexVoice

    monkeypatch.setenv("TREND_CODEX_RULES", "agents_md")
    assert CodexVoice(tmp_path, home=tmp_path / "home").rules == "agents_md"
    monkeypatch.delenv("TREND_CODEX_RULES")
    # developer stays the default: the config placement lost the 2026-11-23 gate (68/69, ordering
    # turns 4.52 s vs 4.13 s); output/agents-md-gate-2026-11-23
    assert CodexVoice(tmp_path, home=tmp_path / "home").rules == "developer"


def test_the_home_is_the_one_given(tmp_path, monkeypatch):
    from trendcoffee.codex_voice import CodexVoice

    owner = tmp_path / "owner"
    owner.mkdir()
    (owner / "auth.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("CODEX_HOME", str(owner))
    home = tmp_path / "home"
    voice = CodexVoice(tmp_path, home=home)
    assert voice.environment()["CODEX_HOME"] == str(home)
    assert (home / "auth.json").is_symlink()
    assert not (tmp_path / ".runtime").exists(), "nothing written into the kiosk's default home"
    (home / "config.toml").write_text('[mcp_servers.other]\ncommand = "x"\n', encoding="utf-8")
    assert "mcp_servers.other.enabled=false" in voice.restrictions()


def test_the_default_home_is_the_kiosk_home(tmp_path):
    from trendcoffee.codex_voice import CodexVoice

    assert CodexVoice(tmp_path).home == tmp_path.resolve() / ".runtime" / "codex-home"


def test_an_unchanged_agents_md_is_not_rewritten(tmp_path):
    from trendcoffee.codex_voice import CodexVoice

    voice = CodexVoice(tmp_path, home=tmp_path / "home", rules="agents_md")
    voice.sync_agents_md()
    before = (tmp_path / "home" / "AGENTS.md").stat().st_mtime_ns
    voice.sync_agents_md()
    assert (tmp_path / "home" / "AGENTS.md").stat().st_mtime_ns == before


def test_codex_features_the_kiosk_never_uses_are_off(tmp_path):
    """Codex's own switches (output/multi-agent-block-2026-11-23): `features.goals` (~616 input
    tokens per call), `agents.enabled` (the collaboration tools and a 2,700-char multi-agent
    block, ~1,784 tokens) and `sleep_tool`. Rolled back at 16:35 after a live session with no
    voice delegation, then cleared: the voice delegated 5/6 with them, 5/6 without
    (output/voice-delegation-flags-2026-11-23); re-enabled by the user."""
    from trendcoffee.codex_voice import CodexVoice

    argv = CodexVoice(tmp_path, home=tmp_path / "home").argv()
    pairs = list(zip(argv, argv[1:], strict=False))
    assert ("--disable", "goals") in pairs
    assert ("--disable", "sleep_tool") in pairs
    assert ("-c", "agents.enabled=false") in pairs


def test_the_rules_say_how_to_read_a_kiosk_tool_result():
    """2026-11-23 gate (agents off): in 15 of 76 exec scripts Codex printed only the text items
    of `r.content`; kiosk_checkout's content holds only the QR image, so Codex saw nothing and
    answered "chưa có mã QR khả dụng" (output/agents-md-gate-2026-11-23)."""
    from trendcoffee.codex_voice import INSTRUCTIONS

    assert "text(r)" in INSTRUCTIONS
    assert "never print only r.content" in INSTRUCTIONS


def test_the_kiosk_never_trusts_the_project(tmp_path):
    """2026-11-17 the kiosk home got `trust_level = "trusted"` for the repo (an interactive
    `codex` run there); from then on every guest thread listed the project's `.codex` MCP
    server (`mcp__trendcoffee`: create_guest_session, checkout_order …) as deferred tools.
    Documented: "Untrusted projects skip project-scoped `.codex/` layers"."""
    from trendcoffee.codex_voice import CodexVoice

    voice = CodexVoice(tmp_path, home=tmp_path / "home")
    argv = voice.argv()
    pairs = list(zip(argv, argv[1:], strict=False))
    # the dotted form (projects."<path>".trust_level=…) had no effect; the table form does
    # (output/kiosk-trust-2026-11-23)
    table = "{" + f'"{voice.cwd}"' + '={trust_level="untrusted"}}'
    assert ("-c", f"projects={table}") in pairs


# Documented-only thread setup (user, 2026-11-23: "Chưa deploy, làm luôn bản hoàn toàn theo tài
# liệu"): the config reference documents developer_instructions, model_instructions_file,
# model_reasoning_effort, project_doc_max_bytes and skills.*; the app-server page documents
# thread/start's cwd, model, sandbox, approvalPolicy and thread/inject_items.
# Probe: output/documented-thread-start-2026-11-23.


def test_the_config_placement_puts_the_rules_in_documented_config_keys(tmp_path):
    import json

    from trendcoffee.codex_voice import INSTRUCTIONS, CodexVoice

    voice = CodexVoice(tmp_path, home=tmp_path / "home", rules="config")
    pairs = list(zip(voice.argv(), voice.argv()[1:], strict=False))
    base = voice.home / "kiosk_base_instructions.md"
    for value in (
        "developer_instructions=" + json.dumps(INSTRUCTIONS, ensure_ascii=False),
        "model_instructions_file=" + json.dumps(str(base)),
        'model_reasoning_effort="medium"',
        "project_doc_max_bytes=0",
        "skills.include_instructions=false",
        "skills.bundled.enabled=false",
    ):
        assert ("-c", value) in pairs, value


def test_the_guest_rules_never_reach_the_menu_drafter(tmp_path):
    from trendcoffee.codex_voice import CodexVoice

    flags = CodexVoice(tmp_path, home=tmp_path / "home", rules="config").restrictions(
        code_mode=False
    )
    assert not any(flag.startswith("developer_instructions=") for flag in flags)


def test_the_base_instructions_file_is_written_before_the_app_server_starts(tmp_path):
    from trendcoffee.codex_voice import BASE_INSTRUCTIONS, CodexVoice

    voice = CodexVoice(tmp_path, home=tmp_path / "home", rules="config")
    voice.sync_agents_md()
    text = (voice.home / "kiosk_base_instructions.md").read_text(encoding="utf-8")
    assert text == BASE_INSTRUCTIONS


def test_the_config_placement_starts_a_thread_with_documented_fields_and_injects_the_menu(
    tmp_path,
):
    from trendcoffee.codex_voice import CodexVoice

    voice = CodexVoice(tmp_path, home=tmp_path / "home", rules="config")
    sent = fake(voice)

    async def tool(params):
        return {}

    async def event(method, params):
        pass

    asyncio.run(voice._create_thread([{"name": "kiosk_menu"}], tool, event, catalog=[ITEM]))
    (start,) = [params for method, params in sent if method == "thread/start"]
    assert set(start) == {
        "cwd",
        "model",
        "sandbox",
        "approvalPolicy",
        "dynamicTools",
        "allowProviderModelFallback",
    }
    assert start["allowProviderModelFallback"] is False
    (inject,) = [params for method, params in sent if method == "thread/inject_items"]
    assert inject["threadId"] == "t1"
    (item,) = inject["items"]
    assert item["type"] == "message" and item["role"] == "developer"
    assert ITEM["id"] in item["content"][0]["text"]
    assert "QR PAYMENT RULE" not in item["content"][0]["text"], "rules come from the config"


def test_a_failed_menu_inject_still_gives_the_guest_a_thread(tmp_path, caplog):
    from trendcoffee.codex_voice import CodexVoice

    voice = CodexVoice(tmp_path, home=tmp_path / "home", rules="config")
    fake(voice)
    request = voice.request

    async def failing(method, params, **kwargs):
        if method == "thread/inject_items":
            raise RuntimeError("codex_request_rejected")
        return await request(method, params, **kwargs)

    voice.request = failing

    async def tool(params):
        return {}

    async def event(method, params):
        pass

    with caplog.at_level(logging.WARNING):
        thread = asyncio.run(voice._create_thread([], tool, event, catalog=[ITEM]))
    assert thread == "t1"
    assert "menu" in caplog.text


# Final review 2026-11-23: eval/clip scripts build CodexVoice(ROOT) on the live home; only the
# home's owner (the kiosk API, or a caller that names its own home) may change its AGENTS.md.
def _start_until_spawn(voice, monkeypatch):
    async def no_process(*args, **kwargs):
        raise RuntimeError("no app-server in tests")

    monkeypatch.setattr(asyncio, "create_subprocess_exec", no_process)
    try:
        asyncio.run(voice.start())
    except RuntimeError:
        pass


def test_a_script_on_the_default_home_never_touches_its_agents_md(tmp_path, monkeypatch):
    from trendcoffee.codex_voice import CodexVoice

    voice = CodexVoice(tmp_path, rules="agents_md")
    assert voice.manage_home is False
    _start_until_spawn(voice, monkeypatch)
    assert not (voice.home / "AGENTS.md").exists()


def test_a_caller_that_names_its_home_manages_it(tmp_path, monkeypatch):
    from trendcoffee.codex_voice import CodexVoice

    voice = CodexVoice(tmp_path, home=tmp_path / "home", rules="agents_md")
    assert voice.manage_home is True
    _start_until_spawn(voice, monkeypatch)
    assert (voice.home / "AGENTS.md").exists()


def test_the_kiosk_host_manages_the_kiosk_home(svc):
    from trendcoffee.kiosk import InteractionHost

    host = InteractionHost(svc)
    assert host.codex.manage_home is True
    assert host.codex.home.name == "codex-home"


def test_an_unreadable_agents_md_never_stops_the_start(tmp_path, caplog):
    from trendcoffee.codex_voice import CodexVoice

    home = tmp_path / "home"
    home.mkdir()
    (home / "AGENTS.md").write_bytes(b"\xff\xfe not utf-8")
    for rules in ("developer", "agents_md"):
        with caplog.at_level(logging.WARNING):
            CodexVoice(tmp_path, home=home, rules=rules).sync_agents_md()
    assert "AGENTS.md" in caplog.text


def test_face_id_rule_asks_once_and_names_no_item():
    """Face-ID 2026-11-25: after an order with face_id_offer, ask once; names come through
    kiosk_face_id; forget on request. Rules name no specific item (user, 2026-11-24)."""
    from trendcoffee.codex_voice import INSTRUCTIONS

    start = INSTRUCTIONS.index("FACE-ID:")
    rule = INSTRUCTIONS[start : INSTRUCTIONS.index("\n\n", start)]
    flat = " ".join(rule.split())
    assert "face_id_offer" in flat and "ask once" in flat
    assert "kiosk_face_id action=propose_name" in flat
    assert "kiosk_face_id action=forget" in flat
    assert "Never say it is saved" in flat
    for item in ("Latte", "Cà phê", "Matcha", "Trà", "Bánh"):
        assert item not in rule

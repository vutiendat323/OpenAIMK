# Kiosk voice like Codex CLI `/voice` — inventory and proposal (2026-12-14)

Owner's goal (2026-12-14): make the kiosk's voice part as close to Codex CLI voice mode as possible. The CLI is simple; the kiosk has many components.
Status: inventory only. No code changed. The owner decides each row.

## What Codex CLI `/voice` does (tag `rust-v0.177.4`, `codex-rs/tui/src`)

- **Start:** `thread/realtime/start` with `version: v3`, `clientManagedHandoffs: true`, `includeStartupContext: false`, `backendReasoningStatus: false`, `transport: ExistingCall` (the TUI owns the WebRTC peer). Every other field is unset: no prompt, no initial items, no ack filler, no handoff mode. Startup is retried once on a negotiation timeout.
- **Microphone:** device selection only in `tui/src`. No VAD, gate or other-voice filter there. The WebRTC crate was not read.
- **Delegation:** done by the backend. The TUI creates no turn.
- **Answers:** completed agent messages of voice-delegated turns are sent with `appendSpeech`, word for word.
  - Not sent: commentary, reasoning, `[ANALYSIS]`/`[COMMENTARY]`, empty text, and answers with questions.
  - Limits: over 990 approximate tokens the answer becomes text. Queue of at most 16.
  - Delivery counts only when an assistant caption matches the answer. Unsent speech becomes text at turn end or stop.
- **Barge-in:** a user transcript delta while the voice plays → `suppress_active_realtime_speaker()` plus a 400 ms visual acknowledgment. There is no interrupt RPC.
- **Mute:** local only. **Stop:** close the peer, then `thread/realtime/stop`.
- **Not done:** no check of spoken claims, no retry of undelegated requests, no open-turn timer, no kiosk-started turns, no mid-session reconnect.

## Kiosk voice layers

Legend: **Keep** = the kiosk needs it and the CLI has no such need. **CLI** = replace with the CLI's way. **Remove** = home-made patch the CLI does not have.

| # | Layer (where) | Why it was added | CLI | Proposal |
|---|---|---|---|---|
| 1 | Camera presence opens and closes the session (`PresencePolicy`, `kiosk.py` :163) | Unattended kiosk | user types `/voice` | **Keep** |
| 2 | Voice gate: other voices filtered (`voice_gate.py`, `gate_session.py`, `gate_fade.py`, `gate_console.py`, AV/TSE models in `Audio/`) | Café noise, companions (11-13…12-13) | none in `tui/src` | **Keep** |
| 3 | Own WebRTC peer to Codex (`native_peer.py`) and speaker WebRTC to the browser (`speaker.py`) | Gate sits between mic and Codex; the Pet plays through the server | TUI owns its peer (`ExistingCall`) | **Keep** (same idea) |
| 4 | Business tools, cart, payment, screen (`kiosk.py` `TOOLS`, `merchant.py`) | The shop | none | **Keep** |
| 5 | Café context as one `initialItems` entry (`codex_voice.py` `VOICE_CONTEXT`) | A/B 11-12: delegation 12/12 with it vs CLI default 11/12, first words 3/3 vs 0/3 | none | **Owner** (Keep = measured better; Remove = pure CLI) |
| 6 | Prepared call and greeting clip (`prepare_voice`, boundary clips) | First-word latency | none | **Keep** |
| 7 | Session limits, idle (`kiosk_timing.py`) | Unattended kiosk | none | **Keep** |
| 8 | Codex answers relayed by the server, rewritten by the voice (`_voice_start`, default handoff) | Default since the start | `clientManagedHandoffs` + `appendSpeech` word for word | **CLI** |
| 9 | Stop unbacked result + developer note + recovery turn (`claim_guard.py` `ClaimGuard`, `stop_unbacked_result` `kiosk.py` :1663, `UNVERIFIED_PAID_NOTE`) | The voice said "đã thêm"/"đã thanh toán" with no tool (11-05, 11-23: 8/8 synthetic without the note) | none | **Remove**. With row 8 the voice reads Codex's words; its own speech is only fillers. Measure in the probe. |
| 10 | Wrong pickup card stop + correction turn (`stop_wrong_card` :1704, `wrong_card_turn`) | The voice named a wrong card (11-06) | none | **Remove** (Codex's words carry the real card) |
| 11 | Promise takeover (`take_over_promise` :1750, `recovery_turn`) | The voice promised and did not delegate (11-24) | none | **Remove** |
| 12 | Open guest turn handover (`watch_open_turn` :1794, `open_turn_turn`) | The voice left short turns open, so Trend was silent (11-18) | none (no open-turn timer) | **Remove**. Risk: short words ("Có") may again get no answer, as in the CLI. |
| 13 | Spoken drink names pushed to the screen (`show_spoken_items` :1838) | Drinks named with no tool (11-2x) | none | **Remove** |
| 14 | Barge-in: speaker hold/drop, expired barge, early play of the first reply words (`event` handler :1924–1990) | Lost or cut replies (11-19, 11-23) | suppress the speaker on a user transcript delta while playing | **CLI**: one rule, as the TUI |
| 15 | Kiosk-started Codex turns: paid notice (`_announce_paid`), time warning and idle nudge (`_speak`), known guest (Face-ID, off) (`session_notices.py`) | Trend tells the guest | none | **Remove** the turns. The screen shows paid and warnings (`emit("warning")` exists). With row 8 they would not be spoken anyway. |
| 16 | Mid-session call reconnect on the same thread (`recovery_task`, `_connect_voice`) | Calls dropped mid-session | startup retried once; a failure is shown | **Keep** (unattended kiosk) |
| 17 | Codex thread setup: `kiosk_agents.md` as `developerInstructions`, agents off, untrusted repo | Service rules; MCP leak (11-23) | CLI uses the user's config | **Keep** (Codex's own settings) |

Rough size of the removals (rows 9–15): most of `claim_guard.py` (276 lines), `kiosk.py` :1663–1876 (about 210 lines) plus parts of the event handler, and the turn texts in `session_notices.py`. Estimated at about 500 lines and their tests; not counted exactly.

## Target shape

mic → voice gate (2) → Codex realtime v3, `clientManagedHandoffs` (8) → speaker (3).
Codex answers of delegated turns → `appendSpeech` word for word. Barge-in = suppress the speaker (14).
Presence (1), tools (4), limits (7), reconnect (16) and the thread setup (17) stay.

## Open decisions for the owner

1. Row 5: keep the café context, or send nothing (pure CLI)?
2. Rows 9–13 and 15: remove all, or keep any one?
3. Rollout: a clean cut on a branch, checked with staff live, rolled back by restarting on the old commit; or a `TREND_VOICE_HANDOFF` switch that keeps both paths. The switch doubles the code, which works against the goal.

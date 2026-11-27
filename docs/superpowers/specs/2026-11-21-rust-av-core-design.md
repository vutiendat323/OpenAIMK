# Rust as the kiosk's realtime audio/visual core (replacing av_worker in gate mode)

Date: 2026-11-21. Status: approved by the user on 2026-11-21; next step is the implementation plan.

## Intent and why

The user wants Rust to be the main realtime application of the kiosk's audio/visual path, for
performance, with model inference kept in Python/CUDA ("Rust làm ứng dụng chính"; scope chosen
2026-11-21: the realtime audio/visual core, approach A: Rust replaces the `av_worker` process).

Measured beforehand (`output/voice-gate-rust-bench-2026-11-21/README.md`): the Python logic this
replaces costs about 1 ms per 80 ms packet (gate core 2.5 µs, IPC 28 µs, buffering < 1 µs, the rest
is Silero VAD, which is C++); TSE and TitaNet threads add a few ms to the packet loop's tail through
the GIL. The expected gains are no GIL in the packet loop, steadier tail latency and a typed core;
not a large median change. The user chose to go ahead knowing this.

## Today (what is replaced)

The API (`trendcoffee/av_transport.py` `FusionWorker`) spawns `python -m trendcoffee.av_worker`
(Visual's venv) and talks JSON lines over its stdin/stdout:

- API -> worker: `begin` {generation, request_id, session_id, track_id}, `check_ready`, `audio`
  {data: base64 2560 B = 80 ms 16 kHz mono int16}, `bot_audio` {sample_rate, data}, `playback`
  {playing}, `owner` {track_id}, `end`.
- worker -> API: `ready` (models loaded), `session_ready` / `error` {request_id}, `pcm` {data,
  accepted, reason}, `fusion` (telemetry per decided speech packet), `fatal` {error}. Telemetry is
  dropped when the 16-slot output queue is full; PCM never is.

In gate mode (`TREND_VOICE_GATE=gate`, live since 2026-11-11) `av_worker.begin_gate` builds per
guest: `FaceTrackBuffer` (Audio `domain/evidence.py`), `VisionAudioBridge` (Audio
`infrastructure/vision/asd_bridge.py`: ASD protocol v2 to Visual, pins, pushed ASD windows,
console telemetry), a faces listener (`listen_faces`, live tracks only, 1 s freshness), Trend's
voiceprint (`BotVoiceprint` from Trend's first 3 s of speech via TitaNet), and `GateSession`
(`trendcoffee/gate_session.py`): per packet Silero VAD, the bounded ASD wait (0.12 s), face
signals, voice scores (TitaNet every 4 speech packets on the newest 1 s), lip-sync confidence for
enrolment, `voice_gate.VoiceGate.step` (the pure decision core, `trendcoffee/voice_gate.py`),
enrolment and its resets, TSE requests to MossFormer2 (BSRNN fallback) on one warmed thread,
ordered forwarding of `Out`s, the decision log (`.runtime/voice-gate/gate-HHMMSS-<track>.jsonl`,
30 kept, read by `scripts/kiosk_sessions.py` and `tools/kiosk-monitor`), the staff capture
(`TREND_VOICE_GATE_CAPTURE`), and the console half (`gate_console.py`: telemetry to Visual's
console, staff target-audio playback through `pacat`). `end` is a privacy boundary: queued and
separating audio and the guest voiceprint are dropped, not forwarded.

Fusion mode (`SpeakerStream`, `FusionGate`, `TargetLock`, `FusionPreroll`) is not live; it was
dropped for poor results on 2026-11-11 (`2026-11-11-kiosk-voice-gate-design.md`).

## Goals

1. A Rust program `trend-av` that the API can run instead of `av_worker` in gate mode, speaking the
   same JSON-lines protocol, so `av_transport.py` changes only in which command it spawns.
2. Identical gate behaviour: for the same signals the Rust core returns the same `Out`s (reason,
   accepted, forward, late, order) as today's `voice_gate.py`; the decision log keeps its schema
   and values so every reader keeps working.
3. **One gate core (user decision 2026-11-21):** the decision rules live only in the Rust crate
   `gate-core`. `trendcoffee/voice_gate.py` becomes a thin Python facade over its PyO3 binding,
   keeping today's names (`Signals`, `Out`, `TseRequest`, `Thresholds`, `DEFAULT_THRESHOLDS`,
   `VoiceGate`, constants), so the Python engine, `gate_session.py`, the replay/counterfactual/trace
   scripts and `tests/test_voice_gate.py` run on the same rules as `trend-av`. From then on a gate
   rule changes in Rust, in every session.
4. All per-packet work outside model inference in Rust: framing, buffering, the Visual links
   (faces, ASD v2 bridge), evidence queries, the ASD wait, voice-score scheduling, enrolment, TSE
   request bookkeeping, ordering, logging, event routing, the privacy boundary.
5. Model inference stays Python/CUDA in one sidecar process: Silero VAD, TitaNet embeddings
   (voice scores, enrolment chunks, Trend's voiceprint), MossFormer2/BSRNN separation.
6. A switch and a rollback: `TREND_AV_ENGINE=rust|python` in `.runtime/kiosk.env` (default `python`
   until live acceptance), read by `av_transport.py`; deleting it and restarting the API returns to
   today's worker.
7. Measured: replay parity, then live decision logs against today's baseline.

## Non-goals

- Fusion mode in Rust. `TREND_VOICE_GATE=fusion` keeps the Python `av_worker` whatever
  `TREND_AV_ENGINE` says.
- Model inference in Rust (no `ort`/`tch` in `trend-av`), changes to the Visual service, the API,
  Codex voice or ordering.
- Any change to gate rules, thresholds or timing constants.
- The staff capture (`TREND_VOICE_GATE_CAPTURE=1`) in the first Rust version: when it is set, the API
  uses the Python worker (capture is staff-only and off for guests).

## Anti-goals (a failure even if it runs)

- A guest word dropped or another voice passed that the Python gate would have handled otherwise.
- Audio or voiceprints outliving `end`, or new audio written to disk.
- A stalled packet loop that the API cannot see (today: `fusion_processing_stopped`, `fatal`).
- Behaviour that differs between engines without being measured and written down.

## Approaches considered

- **A. `trend-av` replaces the worker process; inference in Python sidecars (chosen by the user),
  with one Rust gate core shared by both engines (chosen by the user over keeping two cores with a
  drift test, or freezing and then deleting the Python gate).**
  Rust owns the process, the API protocol and every non-model step; it spawns and supervises the
  sidecar. Cost: one local IPC round trip per VAD call (expected well under 0.2 ms) and two
  processes to supervise.
- B. Python keeps the process; Rust is a PyO3 library for the packet loop and core. Least
  disruption, but Rust is not the application and the GIL still frames every call.
- C. Rust embeds CPython for the models in-process. One process, but the build links Visual's
  libpython and model threads still take the GIL.

## Design decisions

### Process layout

```
API (Python) --JSON lines (unchanged)--> trend-av (Rust, tokio)
                                           |-- WebSocket: Visual faces stream (cmd "faces")
                                           |-- WebSocket: Visual ASD v2 (asd_audio_start, pins,
                                           |              pushed windows, console telemetry)
                                           `-- pipes: inference sidecar (Python, Visual venv)
                                                 Silero VAD / TitaNet / MossFormer2 (BSRNN)
```

- Two sidecar processes, both in Visual's venv (my call, from the bench: a model thread delays a
  Python event loop's wake-ups through the GIL, 1.2 -> 4.3 ms p99 with TSE and TitaNet busy; one
  process for everything would carry that into every packet's VAD round trip):
  - `python -m trendcoffee.av_inference vad`: Silero VAD only (CPU ONNX, per packet).
  - `python -m trendcoffee.av_inference models`: TitaNet and MossFormer2 (BSRNN fallback).
  `trend-av` starts both (same environment variables as today's worker), waits for both `ready`,
  then writes `ready` to the API. A sidecar exit is `fatal` for `trend-av` (the API already
  restarts a dead worker).
- Sidecar protocol: length-prefixed binary frames on the sidecar's stdin/stdout (header: request id,
  kind, payload length; payload: raw int16/float32 bytes or a small JSON body). Requests: `vad`
  (VAD sidecar: one packet; Silero's recurrent state lives there per guest, reset on
  `vad_reset`), `embed` (int16 audio -> 192 float32), `separate` (mix + enrolment -> float32),
  `bot_embed` (models sidecar: separation on its warmed TSE thread, embeddings on the existing
  serial embedding thread, as today). A separation still running at `end` finishes in the sidecar
  and its answer is discarded by `trend-av` (as today).
- Logging: `trend-av` writes stderr to `.runtime/av-worker.log` as today (the API opens it).

### Crates and layout (builder's call within these lines)

- Rust workspace `native/trend-av/` at the repo root (beside `tools/kiosk-monitor`): crates
  `gate-core` (pure port of `voice_gate.py`, no I/O), `evidence` (port of `FaceTrackBuffer`),
  `trend-av` (binary: tokio, tokio-tungstenite, serde_json), and `gate-core-py` (PyO3 binding,
  built with maturin; my call: installed into the root `.venv` as a uv path dependency of the root
  `pyproject.toml`, and into `Visual/.venv` through `Visual/requirements.txt`, so both the API's
  tests and the Python worker import it).
- `scripts/voice_gate_counterfactual.py` compares the working tree's core with one from a git ref;
  after the move it builds `gate-core` at that ref (refs before the move keep the Python core).
- `gate-core` exposes a replay CLI (`trend-av replay LOG...`) printing one JSON line per `Out`, so
  `scripts/voice_gate_counterfactual.py`-style comparisons run against both engines.

### Parity and tests

1. **Core:** `tests/test_voice_gate.py` (95) runs unchanged against the facade, and the core's
   behaviours also get Rust unit tests. Before the Python core is replaced, the replay of the
   kiosk's decision logs (30 files, 16 950 packets on 2026-11-21, archived with the result) must
   give the same reason, accepted and order from both cores for every packet.
2. **Evidence and bridge:** the `FaceTrackBuffer` and `asd_bridge` unit cases (Audio
   `tests/domain`, `tests/infrastructure/test_speaker_vision.py`) ported; protocol fixtures recorded
   from today's Python bridge.
3. **Session:** `tests/test_gate_session.py` (26) and `tests/test_gate_console.py` (9) behaviours
   as Rust integration tests with a fake sidecar and a fake Visual.
4. **Sidecar:** Python tests for `av_inference` (frames, lanes, VAD state per guest).
5. **Live acceptance (my call on the bar, since the goal is performance):** first a Python-engine
   baseline of on-time `delay_ms` after the 2026-11-21 TensorRT/ASD-wake/MFCC changes; then
   `TREND_AV_ENGINE=rust` on the kiosk. Pass: the same reason distribution within noise, on-time
   `delay_ms` p50 not worse and p99 better, no ERROR lines, no `fatal`. If p99 is not better the
   result is reported and the default stays `python`; the user decides.

### Delivery order (each step ships alone, switch stays `python` until step 5)

1. `gate-core` + `gate-core-py` + replay parity; then `voice_gate.py` becomes the facade (the live
   Python engine runs the Rust core from its next API restart).
2. `evidence` + Visual clients (faces, ASD v2) with fixtures.
3. `trendcoffee/av_inference.py` sidecar + its tests.
4. `trend-av` binary: API protocol, session loop, logs, console, privacy boundary;
   `av_transport.py` reads `TREND_AV_ENGINE`.
5. Live acceptance, then the default.

## Constraints

- Shared working tree: never commit, revert or reformat other sessions' hunks; restart rules in
  `CLAUDE.md` (files changed since the last start must be the builder's own, or accepted by the user).
- Rust stable 1.98 on the kiosk host. Crates (tokio, tokio-tungstenite, serde_json, ...) are
  fetched once from crates.io and pinned by a committed `Cargo.lock` (my call); later builds run
  offline from Cargo's cache;
  the Visual venv (CUDA 13, torch 2.14, onnxruntime-gpu 1.30) hosts the sidecar.
- Decision-log schema, file names and rotation (30) unchanged.
- Customer audio and face data stay local; no new files with audio.

## Left to the builder

Crate internals, the sidecar frame format details, test harness shape, how parity diffs are
reported, and the exact supervision timeouts (matching today's: 180 s model load, 10 s begin,
3 s check_ready).

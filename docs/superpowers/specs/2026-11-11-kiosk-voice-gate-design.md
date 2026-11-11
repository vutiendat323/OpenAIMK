# Kiosk voice gate: only the current guest's voice reaches Trend

Date: 2026-11-11. Status: approved by the user on 2026-11-11 (with rule 2 and rule 6 decided by
the user); next step is the implementation plan.
Terms follow `GLOSSARY.md` (khách hiện tại, phiên phục vụ, lượt nói của khách, lượt phản hồi
của Trend, nói chen).

## Intent and why

Trend must hear only the **khách hiện tại**. Today other people's speech and Trend's own voice
still reach the native voice when voices overlap, when the guest's face is hidden, and while the
guest is silent. The user's judgement: the stack is over-engineered and the result is poor. The
goal is better voice quality and correct target selection, **live/real-time**, built the way
experienced engineers build a one-guest kiosk, **without over-engineering**, keeping the
components that already work.

### Evidence this design rests on (2026-11-11, `docs/PROGRESS.md`)

- The current gate (`Audio/` `SpeakerStream` + `FusionGate` + `TargetLock`, host `FusionPreroll`)
  binds a voice to a face with ASD/mouth evidence and diarizer slots. Code reading found: any voice
  is accepted when the nearest face "looks like speaking"; a wrong (face, slot) lock persists and
  enrols the wrong voice into the guest voiceprint and TSE; a hidden guest is matched on a stale
  per-slot voice score; Trend's voiceprint was never built (wired today, limited effect).
- Sortformer (diarizer) is the heaviest part: 323 "diarizer behind realtime" drops; after a lock a
  dropped chunk silences the guest. Most of the lock/binder/slot logic exists to repair its output.
- Light-ASD reads the raw microphone mix; Visual runs ASD on **one** face (pinned or nearest).
  Mouth opening (MAR) is measured on the three largest faces.
- The browser already runs Chrome AEC3 (`echoCancellation: true`) and Trend plays from the same
  Chrome in both Pet and Avatar 3D modes, so AEC has its reference. What leaks is **residual echo**.
- BSRNN TSE on the RTX 3060 (idle GPU): 217 ms per call; whole-overlap SI-SDR improved from about
  0 dB to 11.8–16.6 dB (clean TTS voices, no café noise). Streamed in hops with 1.5 s context:
  2 s hops keep quality (+≈2.2 s latency), 1 s hops lose 2–5 dB (+≈1.2 s), 0.5 s hops lose 4–9 dB.
  TSE is a repair for overlapped stretches, not a sub-second gate.

## Goals

1. Other people's speech does not reach Trend while the guest is silent, hidden or talking with
   someone else in frame.
2. Trend's own voice (residual echo) does not reach Trend.
3. When the guest and another person talk at the same time, the guest's words still reach Trend
   (the user rejected "drop it and let Trend ask again"): extracted from the mix once the guest's
   TSE enrolment exists; before that, the unseparated mix is forwarded while the guest's ASD is
   high, so the companion's words can come with it (rule 6, user decision 2026-11-11).
4. Real time: for solo guest speech, microphone → approved PCM adds little delay (target below).
   Overlap repair may add about 1–1.5 s, only for the overlapped stretch.
5. Every decision can be explained afterwards from numbers-only logs.

## Non-goals

- New or retrained models, a causal/streaming TSE, audio-visual (lip-conditioned) TSE.
- A microphone array or other hardware (noted as the later step for crowded hours).
- Changes to Codex, the native voice transport, Avatar 3D, Pet, menu or checkout behaviour.
- Changes inside `Audio/` (its parity rule with OpenJarvis stays intact). The new gate **imports**
  its working adapters unchanged: `VisionAudioBridge` (ASD audio link and pin, protocol v2),
  `FaceTrackBuffer`, `TitaNetEmbedder`, `TseSeparator`, `BotVoiceprint`/`bot_audio_sink`. Only the
  decision machinery (`SpeakerStream`, `FusionGate`, `TargetLock`, Sortformer) leaves the kiosk path.
- Changes to Visual's model set.

## Anti-goals (a failure even if it "works")

- Cutting the guest's own words more often than today (false reject), including short first
  answers ("dạ", "có", "menu"): `docs/evals/customer-short-speech.md` and the 2026-11-03 short
  first answer decision must still hold, or be re-decided by the user explicitly.
- Replacing Fusion on the live kiosk before the replacement is validated (`CLAUDE.md`: "Preserve AV
  Fusion speaker ownership and validate a replacement before deploying it").
- Weakening the greeting/A-V acceptance gate, guest-generation checks or presence lifecycle.
- Any raw audio, transcript or face data leaving the machine, or being kept beyond what this
  document allows.

## Constraints

- Python ≥3.12; the gate runs inside the existing `av_worker` process (Visual's venv, GPU shared
  with Ditto), behind the existing `FusionProcess` IPC and the same `pcm` events to the host.
- Keep: Visual (faces, distance, liveness, MAR, Light-ASD), TitaNet, BSRNN, `PresencePolicy`,
  `speaker.py`, browser capture with Chrome AEC3, `claim_guard`, the native voice path.
- ChatGPT/Codex native login only; no Realtime API key. Tests use fixtures; no real orders.
- Test-first (red test before code), Ruff 100 columns, `ServiceError` style unchanged.

## Design

### Who the guest is

The guest is `PresencePolicy`'s track (the nearest live face that stood within
`presence_distance_m` for `enter_seconds`). It is passed to the worker at `begin` as today
(`owner_track`). The gate never forms its own lock from audio. Visual's ASD is **pinned to that
track for the whole phiên phục vụ** (the existing `asd_track` pin), so ASD always reads the guest,
even when another face is nearer.

*My call — no guest yet, or a new track id:* a touch/manual start can call `begin` before presence
has a track (`owner_track` None). The gate then fails closed (silence) and the host sends a new
`owner` IPC message as soon as presence has a track; the same message moves the guest (pin,
enrolment kept) when presence re-acquires the guest under a new track id near the old one. In
practice the greeting's A/V check already requires a live face within 0.8 m.

### Signals per 80 ms packet

| Signal | Source | Used for |
|---|---|---|
| Speech present | VAD on the microphone PCM | nothing is accepted without speech |
| Guest ASD probability | Light-ASD pinned to the guest | guest is talking now |
| Guest visible | Visual faces (`is_live`, track present) | choose face or voice evidence |
| Other faces talking | Visual MAR on the other large faces | overlap / companion detection |
| Trend playing | existing `playback` messages | residual-echo rule, no enrolment |
| Guest voice match | TitaNet embedding of recent speech vs the guest voiceprint | identity |
| Trend voice match | TitaNet vs Trend's voiceprint (wired 2026-11-11) | residual-echo rule |

VAD: a small community-standard VAD running on the CPU (my call: Silero VAD ONNX via the
`onnxruntime` already in Visual's venv; one ~2 MB model file under `.runtime/models/`). The builder
may choose another VAD if it measures better on our microphone.

### Guest voiceprint

Built in each phiên phục vụ from the guest's first speech that is unambiguous: VAD speech, guest
ASD ≥ accept threshold, no other face talking (MAR), Trend not playing. About 1.5 s makes the
voiceprint usable; it keeps growing to 3 s, which is also the TSE enrolment. Speech that fails any
of those conditions is never enrolled. Reset at every new guest.

*Added 2026-11-11 (user decision):* the conditions above are also true when the guest's lips move
over somebody else's voice, so a voiceprint can be another person's. It is discarded, and
enrolment starts over, when (a) the second 1.5 s chunk scores ≤ `voice_reject` against the first,
or (b) 12 packets match the voiceprint (≥ `voice_match`) while the guest's visible face is
clearly silent (ASD ≤ reject, Trend not playing). The decision log counts these as `enrol_resets`.

### Decision for each speech packet

1. **Trend is playing** (residual-echo window, including the existing tail): accept only when the
   guest ASD is high **and** the speech does not match Trend's voiceprint **and** (once ready) it
   matches the guest's. This is how nói chen still works while echo is blocked.
2. **Guest voiceprint not ready yet** (start of the phiên phục vụ). *User decision 2026-11-11:* the
   2026-11-03 short-first-answer rule now applies to **every** utterance until the voiceprint is
   ready, not once per guest. The gate holds the speech VAD marks; when at least 2 packets (80 ms)
   are ASD-confirmed (≥ accept threshold) on the guest's face and no other face is talking, it
   releases the whole utterance from its first word onward, then passes the rest live until VAD
   ends. Word onsets are not cut (measured "dạ": ASD 0.40 → 0.96 over the word); the first word
   arrives about 0.2–0.5 s later. Released onset packets are reported separately from the live
   delay target below.
3. **Voiceprint ready, guest visible**: accept when the speech matches the guest's voice; a visible
   guest whose ASD is clearly low (explicit negative) vetoes the packet even if the voice score is
   high (protects against similar voices). *My call:* when the voice score is uncertain (short words
   such as "dạ", where TitaNet is weak) but guest ASD is high, no other face is talking and Trend is
   not playing, the speech is accepted on ASD; the uncertain band goes to TSE only when another face
   is talking.
   *Changed 2026-11-11 after the first live test (user decision):* lip movement alone no longer
   opens an utterance. Light-ASD is high when the guest's mouth moves over anybody's voice, and
   the live gate passed the first 0.32 s of every such utterance. Now:
   - A voice score exists only after 12 speech packets (≈1 s) of a phrase. A phrase runs on
     through pauses of up to 4 packets (0.32 s), because VAD cuts sentences into runs shorter
     than that; the score carries over those pauses. Measured: a score on 0.32 s of speech
     rejected the guest's own voice 22 % of the time; on ≥ 1 s, 2 %.
   - Until the score exists the onset is held, pauses included. Then: reject → the whole onset
     is silence; match → released; uncertain → released on 2 ASD-confirmed packets.
   - A phrase that ends before a score exists ("dạ", "Kem") is released on 2 ASD-confirmed
     packets, 0.32 s after it ends (user decision: short words pass on ASD).
   - After an onset is dropped on a voice reject although the guest's lips moved, those short
     ASD-only releases stop for 10 s (the other person's short phrases would pass on the same
     lips; in the live lip test 25 of 112 packets were such phrases).
   - No score after 18 held speech packets (embedder failed or slow): ASD decides, as before.
   - `voice_reject` is 0.35 (was 0.45). Live logs: the guest's own 1 s score has p5 0.42 and
     median 0.60; other voices reached 0.32. Small sample (a few staff voices): re-measure.
   - Rule 1 with a voiceprint changed too (second live lip test, session 16:56:57: lips moving
     over Trend's voice or another voice gave high ASD and 28 packets passed before a score).
     A barge-in onset waits for the score like any onset and passes when the score is not a
     reject; after the release each packet needs a score above `voice_reject` (it needed
     ≥ `voice_match`; the guest's own barge-ins scored 0.52–0.61 against Trend's echo and were
     silenced). An onset that starts in Trend's playback tail also waits for the score after
     Trend stops. Without a voiceprint, rule 1 still decides on ASD.
   Cost: the first word of a phrase reaches Trend about 1 s late; a short word 0.32 s after it
   ends; a barge-in (ngắt lời) starts about 1 s after the guest starts to talk.
4. **Voiceprint ready, guest hidden or turned away**: accept on voice match alone.
5. **Overlap** (guest ASD high while another face is talking, or the voice score falls in the
   uncertain band during speech): send the stretch to BSRNN with the guest enrolment and at least
   1–2 s of context; forward only the extracted guest audio. Speech without overlap is never sent
   to TSE. *My call — order:* output keeps the microphone order (first in, first out); speech right
   after a repaired stretch waits behind it until the next pause, then the gate is live again. Risk:
   native turn detection may close the guest's turn during the ≈1.2 s repair; scenario (d) measures
   it, and the builder may shorten the hop (measured quality cost) if it happens.
6. **Overlap before TSE enrolment exists** (*user decision 2026-11-11*): while another face is
   talking and the guest ASD is high, the unseparated mix is forwarded, so the guest's words still
   reach Trend; the companion's words may come with them. Without high guest ASD the overlap is
   silence. Speech in an overlap is never enrolled.
7. Everything else is silence (fail closed), exactly as the host expects today.

Thresholds (ASD accept/reject, voice match/reject bands, Trend-voice match) start from the current
settings (`asd_accept_prob` 0.7, `asd_reject_prob` 0.3, `voice_match` 0.65, `voice_reject` 0.45,
`bot_match` 0.70) and are tuned only with the validation data below. (`voice_reject` became 0.35
on 2026-11-11, from the live decision logs; see rule 3.)

### Timing

- Solo guest speech is released as soon as VAD + guest ASD (+ voice match once ready) agree; for
  the held start of an utterance (rule 2) the delay is counted separately. The
  fixed 0.7 s hold of the current stream is not carried over. Target (my proposal): added delay
  p50 ≤ 0.35 s, p90 ≤ 0.6 s, measured microphone packet in → approved packet out.
- Voice match runs on a rolling window of recent speech; how often and how long is the builder's
  call, as long as the targets hold on the shared GPU.
- Overlap repair: about hop + 0.22 s for the overlapped stretch only (measured 1–2 s hops).

### What leaves the kiosk path

Sortformer, `TargetLock`/`SlotTrackBinder`, the Audio `SpeakerStream` release machinery and host
`FusionPreroll` stop being used by the kiosk once the new gate is switched on. Their code stays in
place (and the `Audio/` package is untouched) so a switch back is one setting.

### Switch and rollback

One setting selects the gate: `fusion` (today) or `gate` (the new gate). Default stays `fusion` until
validation passes and the user approves the switch. Rollback = set it back and restart the API.

*My call — no shadow mode:* Visual runs ASD on one pinned face per stream, so both gates cannot get
the ASD input they need at once; a shadow would be biased exactly in the scenarios that matter.
Validation is a live A/B instead: the same staff scenarios run once per setting.

### Logs (numbers and labels only)

One line per decided packet in a rotating file under `.runtime/` (keep the last 30 phiên phục vụ):
time, decision and reason, VAD, guest ASD, guest visible, other faces talking, playing, guest and
Trend voice scores, overlap/TSE used, added delay. Never PCM, transcripts or embeddings. The existing `/api/kiosk/status` counters stay.

## Validation before switching

1. **Unit/fixture tests** for every rule above with synthetic signals (red first).
2. **Offline replay for tuning the new gate**: with the staff's consent, a capture mode records
   microphone PCM + Visual's numeric face/ASD events (no face crops) + playback flags of staff-only
   runs with `gate` selected, into `.runtime/` (git-ignored, deleted after use). Replaying them tunes
   thresholds exactly; it is not used to score the old gate. Never enabled while a real guest is served.
3. **Live A/B** on the kiosk with staff scenarios, each about 30 s, once with `fusion` and once with
   `gate`: (a) guest silent, companion
   talks; (b) guest hidden, companion talks; (c) guest talks over Trend (nói chen); (d) guest and
   companion talk together, after and before the voiceprint exists; (e) short answers "dạ", "có",
   "menu"; (f) a normal order.
4. **Pass criteria (my proposal, the user decides):** companion speech passed in (a)/(b): fewer than
   today's gate, target near zero; Trend echo passed: fewer than today; guest words lost in (c)–(f):
   not more than today; (d) the guest's order is understood without repeating; solo-speech delay
   meets the timing target with Ditto running.

## Left to the builder

File and class layout (a pure, testable gate module in `trendcoffee/` driven by `av_worker`), VAD
choice and frame size, embedding window/cadence, overlap detection details, TSE hop/context within
the measured range, log format details, and threshold tuning procedure.

## Risks and open points

- Chrome AEC3's residual echo level in the café is unmeasured; if rule 1 is not enough, a second
  echo suppressor on the server with Trend's PCM as reference is the next step (not in this design).
- TitaNet on very short Vietnamese words may be unreliable; rule 2 covers the start of the phiên
  phục vụ, but a guest who only says short words relies on ASD all session.
- BSRNN was measured on clean TTS voices; real café noise will lower the 11–16 dB.
- MAR on other faces may miss a companion who talks with little mouth movement or off camera; an
  off-camera speaker is handled only by the voice match (after enrolment) and rule 2's ASD.

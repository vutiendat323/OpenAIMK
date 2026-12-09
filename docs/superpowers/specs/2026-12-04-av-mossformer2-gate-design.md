# AV-MossFormer2 in the voice gate: the guest's lips pick their words out of overlapped speech

Date: 2026-12-04. Status: approved by the owner on 2026-12-04. Evidence: `docs/PROGRESS.md` entry
"Separation offline: AV-MossFormer2 (lips) beats the live MossFormer2 pick; scored by the
realtime voice — 2026-12-04" and `output/av-tse-2026-12-04/` (git-ignored: scripts, results,
`listen.html`).

## Intent

When the current guest (khách hiện tại) and another person talk at the same time, Trend must
receive the guest's words. Today the voice gate separates overlapped speech with MossFormer2 and
picks the guest's stream by voiceprint. That needs 3 s of the guest's clear solo speech first, so
at a session's start the gate can only pass the raw mix or silence. On 2026-12-03/04 about a third
of the overlapped packets came before that enrolment (88 left as the mix, 255 silenced).

AV-MossFormer2 (ClearVoice `AV_MossFormer2_TSE_16K`) extracts the speaker whose lips it is shown.
It needs no voiceprint, so it works from the guest's first word, and it does not depend on the two
voices sounding different.

### What the evidence says (offline, ViCocktail, 82 utterances at 0 and −5 dB)

- SI-SDR median, 0 / −5 dB: live-gate replica 4.7 / 3.4; AV in gate windows with 0.48 s look-ahead
  10.1 / 8.0; AV whole utterance 12.4 / 11.1. Lips frozen: −3.3 dB (the lips are used); clean audio
  in: 52 dB out (clean speech is not harmed).
- Understood by the kiosk's realtime voice (≥ 80 % of the label's words, ≤ 20 % extra), paired
  75 / 70 cases: mix 0.43 / 0.29; live-gate replica 0.37 / 0.46; AV with 0.48 s look-ahead
  0.48 / 0.56; AV whole utterance 0.63 / 0.67.
- With an ideal voiceprint and real past audio the AV gain is small (after the first 1.56 s:
  replica 11.2 / 10.1 dB, AV look-ahead 11.9 / 10.3). The clear gain is where no voiceprint exists:
  there the gate passes the mix (0.29 at −5 dB) and AV reaches 0.56.
- Not measured: two similar voices (ViCocktail interferers are other speakers), real kiosk audio
  with a talking companion (the owner declined two-person staff captures).

## Decisions taken with the owner (2026-12-04)

1. Models are chosen by quality and speed; licence and training language are not criteria.
2. Video goes in at the model's own rate: Visual crops 25 real face frames per second or more (the
   track loop is capped at 15 fps today; the C920 delivers 30).
3. Look-ahead 0.48 s (option B): overlapped speech reaches Trend 0.48 s later than without it;
   solo speech is unchanged.
4. Approach 1 (below): separation stays in the audio worker; Visual sends the guest's face crops.
5. AV-MossFormer2 is the separator whenever usable face crops of the guest exist, with or without
   a voiceprint; MossFormer2 with the voiceprint pick stays as the fallback.
6. Overlap is fixed in the audio path, never by Trend reading the order back (2026-11-14).
7. Before a voiceprint exists, the AV output is judged packet by packet (option A, below).
8. Light-ASD also reads the 30 fps crops (option B): solo-speech decisions change input, so a
   one-person staff check comes before real guests.

## Goals, non-goals, anti-goals

Goals
- Overlapped guest speech is separated from the first word of a session, with the guest's lips.
- Where AV cannot run (no face crops, model not loaded, clocks out of step), behaviour is today's.
- The decision log tells which separator served each stretch and why AV was not used.

Non-goals
- No change to the solo-speech rules (hold/release, echo handling), Codex or the realtime voice.
  Light-ASD's input rate does change (decision 8); its thresholds change only if the staff check
  shows they must, with the owner told.
- No change to Fusion mode (it keeps BSRNN), Face-ID, or the microphone chain.
- No new hardware (a microphone array is a separate question).

Anti-goals (a failure even if it runs)
- A companion's words reach Trend as the guest's (worse than today's `silenced_other_voice`).
- Visual being slow or restarting makes the gate stall or drop the guest's solo speech.
- Solo speech gets later, or the overlapped path regularly exceeds the gate's wait limits and
  falls back on every stretch.
- Face crops leave memory (written to disk, logged, or kept after the session).

## Approaches

1. **Separate in the audio worker; Visual streams the guest's crops (chosen).** All audio decisions
   stay in `av_worker`; a missing crop stream falls back to MossFormer2 in the same process. Cost: a
   new local stream (≈ 30 × 12.5 KB/s) and a clock check between crop times and audio times.
2. **Separate inside Visual next to Light-ASD.** Visual already holds aligned audio and crops, but it
   would sit in the audio path: a slow or restarting Visual stops separation, every stretch makes a
   round trip, and separation logic is split over two processes. Rejected.
3. **AV only before the voiceprint, MossFormer2 after.** Rejected: AV is equal or better also with
   a voiceprint, and one primary path is simpler to reason about and to log.

## Design

### 1. Visual: real 25+ fps face crops of the guest

- `Visual/config.py` `track_max_fps`: 15 → 30 (the camera rate). `_track_loop` already pushes one
  Light-ASD crop (grey 224, centre 112×112, `prepare_face_crop`) per tracked frame for the selected
  track (`state.asd`, pinned to the gate's owner by `asd_track`). Light-ASD's `next_window` keeps
  picking the nearest crop per 40 ms bin; with 30 real frames it no longer repeats frames.
- New subscription on the Visual websocket (beside `faces` and `asd_audio`): a client asks for the
  crops of the ASD stream it owns; Visual sends each new crop of the selected track as a binary
  message: track id, camera timestamp (`frame_ts`, the clock Light-ASD uses), frame sequence and the
  112×112 uint8 crop. Only while that ASD stream is active; never written or logged.
- Measure the track loop with a face in view at 30 fps (`timing_ms.track` on the monitor feed);
  if it cannot hold 30, the cap is set to the highest rate that holds ≥ 25 and the reason recorded.
- Light-ASD reads the same 30 fps crops (owner, option B). Its thresholds (`asd_accept` 0.7,
  `asd_reject` 0.3) and the ASD lag behind `ASD_LAG_PACKETS` were tuned on ≈ 15 fps crops with
  repeated frames; any retune found by the staff check below is reported to the owner before it
  ships.

### 2. Audio worker: a crop buffer per session

- `av_worker` opens the crop subscription for the session's ASD stream (as `listen_faces` opens
  `faces`), keeps the last 3 s of the owner's crops, and clears them on owner change, session end
  and stream change. Crops of another track are dropped.
- Lookup for a span of audio: one crop per 40 ms bin (25 Hz), nearest crop within 40 ms; the span
  is usable when at least 90 % of its bins have one (my call; the builder may tune it with the
  equivalence test below). The bin times are the gate's audio times (`span.start`/`span.end` from
  `VisionAudioBridge.offer`, the times Light-ASD's windows are built on).

### 3. The separator

- New `AvMossFormer2Separator` in `Audio/src/audio/infrastructure/tse/`, the model code vendored
  from ClearVoice 0.1.2 (`models/av_mossformer2_tse`, Apache-2.0) as MossFormer2 was. Checkpoint
  `.runtime/models/av_mossformer2_tse_16k/last_best_checkpoint.pt` (734 MB, from Hugging Face
  `alibabasglab/AV_MossFormer2_TSE_16K`; a copy is in `output/av-tse-2026-12-04/models/`) with a
  sha256 manifest beside it (`check_manifest`, as MossFormer2).
- Window as evaluated (arm `avmf2_gate3_look480`): 3.0 s = 1.56 s of earlier audio + the 0.96 s
  stretch + 0.48 s look-ahead, peak-normalised; 75 crops for the same span,
  `(x / 255 − 0.4161) / 0.1688`.
- The crop is Visual's Light-ASD crop (`prepare_face_crop`: the face box widened by 0.4, 224 grey,
  centre 112), the same cut as ClearVoice's own pipeline (`utils/video_process.py` `crop_video`), so
  it is the model's training framing. The offline figures came from ViCocktail's tighter
  nose-to-chin crops, so they do not carry over as such: see Verification (kiosk crops). Output: the stretch's 0.96 s, scaled by least squares onto the
  mix. fp32 (fp16 autocast hit a CUDA device assert). 402–503 ms per call median on the RTX 3060
  with the kiosk running (two runs, `av_stitch.json`, `avmf2_gate3_look480.json`); about 650 MB of
  GPU memory. The builder measures it in place before fixing the wait limit.
- Loading: `TREND_TSE=av_mossformer2` becomes the gate default; MossFormer2 is loaded too, as the
  fallback. A load failure of the AV model logs an ERROR and the gate runs today's path. Both use
  the one warmed TSE thread (`tse_executor`), warmed for each model.

### 4. The gate core and session

- `voice_gate.py`: an overlapped packet opens or extends a stretch when either separator can serve
  the owner: `av_ready` (crops usable now, AV model loaded, clocks in step) or `tse_ready`
  (enrolment, as today). Without either, rule 6 is unchanged (mix on high ASD, else silence).
- Look-ahead: a closed stretch's request is sent once 6 more packets (0.48 s) have arrived after
  it. An owner change and the session's end keep today's privacy boundary: queued stretches leave as
  silence (`silenced_owner_changed`) or are dropped, and their requests and crops are discarded.
  `TSE_MAX_WAIT_PACKETS` (14 today) grows to cover look-ahead plus the call (≈ 6 + 7 packets plus
  margin) and must keep a release (one stretch of 12 plus what waits behind it) under the native
  input's cap, `native_peer.FilteredTrack.MAX_PENDING` (32 packets): my call is 18, so 12 + 18 = 30.
  If measured call times do not fit, raising `MAX_PENDING` is allowed (it is the kiosk's own
  transport code, not the realtime voice's behaviour). One request at a time stays.
- `gate_session._request_tse` chooses per request: AV when the crops cover the whole 3 s window,
  else MossFormer2 with the voiceprint pick when enrolled, else the stretch fails as today
  (`_separated_outs(None)`). The chosen kind travels with the request into the decision log.
- Guarding the AV output (the model does not output silence for still lips: frozen lips gave
  −3.3 dB, not silence):
  - with a voiceprint (my call): the separated audio's TitaNet cosine to the enrolment must exceed
    0.25, the rule MossFormer2Separator applies to its streams; otherwise the stretch leaves as
    silence;
  - before a voiceprint (owner, option A): packet by packet. A packet whose guest ASD is below
    `asd_reject` (0.3; the face is seen not speaking, with the gate's ASD lag allowance,
    `ASD_LAG_PACKETS`) or that `_other_voice` flags leaves as silence (`silenced_overlap`); the
    others leave with the AV audio. Today only packets with ASD ≥ `asd_accept` (0.7) pass, as the
    raw mix.
- Clock check: the session compares the bridge's sample clock with the arrival wall clock of each
  packet; when they differ by more than 80 ms (two frames; healthy sessions stay within 20 ms, the
  2026-12-03 bursts reached 171–230 ms) AV is off for the session's remaining stretches, with one
  av-worker.log line. Fallback is MossFormer2.

### 5. Timing

- A separated stretch leaves after its last packet + 0.48 s look-ahead + ≈ 0.4 s call: its first
  packet about 1.8 s late, its last about 0.9 s (today: median 0.67 s, p90 1.09 s over all
  separated packets). Solo speech: unchanged.

### 6. Logs and telemetry

- Decision log: `tse_kind` (`av`, `voiceprint`, `none`) for separated packets, `crops_coverage`
  and, when AV was not used, why (`no_crops`, `clock`, `not_loaded`).
- av-worker.log, per guest: AV calls, failures, run and queue times (beside today's TSE line);
  crops received per second; the clock check's largest difference.
- Visual: the crop subscription's sent rate on its monitor telemetry.

### 7. Privacy

Face crops are pictures of a guest: memory only, 3 s, dropped at owner change and session end,
never in logs, the decision log, gate captures or Codex.

## Verification

- Tests first (`superpowers:test-driven-development`): gate core (stretch without voiceprint when
  `av_ready`; look-ahead wait; stretches and crops dropped at owner change and session end; fallback order;
  both AV guards; one request at a time with look-ahead; wait limit), crop buffer (track filter,
  clearing, coverage), separator wrapper (frozen lips give a much lower SI-SDR than real lips, clean
  audio passes, non-finite output fails), Visual crop subscription (only the owning stream, only the
  selected track, nothing persisted).
- Equivalence: the real `AvMossFormer2Separator` driven through the gate's request shape on the 164
  ViCocktail cases reproduces `avs480_ls` (SI-SDR median 10.1 / 8.0 dB, ±0.3) with
  `output/av-tse-2026-12-04/sisdr.py`.
- Guest-silent leak (option A): built offline from ViCocktail, the other voice alone over the
  guest's still lips (frozen frames) and over lips speaking other words; the level of what the AV
  output lets through, with and without the per-packet rule (ASD from Light-ASD run offline on the
  same crops). The builder sets the pass level from these numbers and reports it to the owner
  before live.
- Kiosk crops: the separator on Light-ASD crops from the existing one-person staff captures in
  `.runtime/asd-capture/` (≈ 15 fps), with ViCocktail speech mixed in as the other voice at 0 and
  −5 dB, against MossFormer2 with an enrolment from the same capture; SI-SDR and the realtime voice
  as in `output/av-tse-2026-12-04/`. AV must beat the mix and not fall below MossFormer2.
- Visual at 30 fps with a face in view: camera fps stays ≈ 30, Light-ASD's replay and tests pass,
  `timing_ms.track` p90 recorded.
- Light-ASD at 30 fps, before real guests: a one-person staff check (no second speaker) comparing
  ASD scores and gate decisions at 15 and 30 fps: speaking and silent phases, word starts (the
  ASD lag) and the share of `kept_*` / `silenced_guest_silent` packets.
- Live, after a restart on the owner's word: GPU memory, AV call times and failures from the
  worker log; in the decision logs, overlapped packets before the voiceprint become `separated`
  with `tse_kind=av`; review real guest sessions (`scripts/kiosk_sessions.py`). No two-person staff
  capture (owner's rule); a one-person staff check covers the path, real guests cover overlap.
- Suites: root, `Audio/`, `Visual/` (its own venv and Git repository), Ruff.

## Rollback

`TREND_TSE=mossformer2` in `.runtime/kiosk.env` and an API restart restores today's separator;
`track_max_fps` back to 15 restores Visual's rate.

## Settled with the owner after the review

- No new capture: the kiosk-crop check uses the existing ≈ 15 fps one-person captures in
  `.runtime/asd-capture/` (owner, 2026-12-04). The Light-ASD staff check above still needs a staff
  session before real guests.

## Left to the builder

Message layout of the crop subscription; whether it shares the `faces` connection; class and
module names; the wait-limit constant from measured times; how the clock difference is computed
from the bridge's anchor; ordering of the work. The working tree is shared with other sessions:
exact-string edits only, and `Visual/` changes must be checked in both Git repositories.

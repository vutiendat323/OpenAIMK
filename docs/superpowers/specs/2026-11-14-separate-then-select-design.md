# Separate, then select the guest's stream — overlap handling for the voice gate

Date: 2026-11-14. Status: design for approval. Builds on
`docs/research/av-tse-deep-dive-2026-11-14.md` (direction 1) and
`docs/research/tse-replacement-models-2026-11-13.md` (candidates and two offline tests).

## Intent

When the current guest (khách hiện tại) and another person talk at the same time, Trend must
receive the guest's words, so that Trend understands the order. The user's measure is how well
Trend understands the guest ("communication rated high"), not signal metrics.

Why now:
- Overlap today nearly always reaches Trend as the raw mix. On 2026-11-12, of 516 packets with
  another face talking, 2 were separated. The current path (WeSep BSRNN target speaker
  extraction) runs only when another *visible* face talks, needs 3 s of the guest's clean voice
  first, and adds about 1.2 s.
- Offline, on the staff member's real order sentences (`output/falcon-eval-2026-11-13/`, 34
  cases): "Trend understood" rate mix 21 %, BSRNN 29 %, Falcon small 15–18 %, Falcon-Big 38 %.
  No method handled a same-voice talker; drink names were misheard under overlap by all.
- The leading systems of the ISCSLP 2026 real-world AV challenge separate blind (audio only)
  and use video only to pick the target stream; they lost < 0.5 dB with degraded video.

## Decisions taken with the user

- **Hybrid (C):** the separator and the stream selector run continuously; their output is used
  only while overlap is detected. Solo guest speech goes to Trend as today. (User, 2026-11-14.)
- **Continuous GPU use is accepted.** (User.)
- **Components that do not earn their place are cut or replaced**, judged by quality, latency,
  real-time behaviour and cost. (User.) This applies to BSRNN too.
- **No recording of a two-person session** for evaluation. (User, 2026-11-13; memory
  `no-two-person-staff-capture`.) Evaluation uses existing material and, later, numbers-only live
  logs.

## Goals

1. Overlap from any other talker, visible or off camera, is detected and the guest's stream is
   sent to Trend.
2. Solo guest speech is unchanged (no separator artefacts reach Trend when nobody else talks).
3. Added delay only during overlap, smaller than today's ~1.2 s (target ≤ 0.6 s, set by Stage 0).
4. Works before the guest voiceprint exists (lip cue) and with the face lost (voice cue); with
   neither cue, today's rules apply.
5. Code and weights under licences that allow commercial use; training data terms documented.

Non-goals: microphone arrays or other hardware; local speech recognition or lip reading (AVSR);
training or fine-tuning models; changing the hosted realtime voice.

Anti-goals (a failure even if it "works"):
- Sending the **other person's** stream as the guest's. Trend answering the companion is worse
  than the raw mix. The selector must abstain rather than guess.
- Degrading solo speech, or adding delay to every turn.
- Asking the guest to repeat because of overlap (user decision 2026-11-11).

## Constraints

- Runs in `av_worker` (perception venv `Visual/.venv`, PyTorch, CUDA) next to `GateSession`;
  RTX 3060 12 GB shared with the avatar (~3.8 GB) and Visual (~1.6 GB). The gate decides per
  80 ms, 16 kHz mono packet from the C920 mic; Vietnamese speech; café noise; residual echo of
  Trend's own voice after Chrome AEC3.
- Cues available in `av_worker` without images: guest and Trend TitaNet voiceprints
  (`GateSession._embed`, `trend_voiceprint`), the guest's Light-ASD score and every face's mouth
  activity via `FaceTrackBuffer` (numbers pushed by Visual), SyncNet lip sync for the *mic*
  audio only. SyncNet on other audio (a separated stream) needs the face images, which live in
  Visual.
- Gate rules decided by the user stay: lip-sync threshold 2.5, voice thresholds, rule 2/3
  behaviour, "never make the guest repeat".
- Privacy: no new audio storage. Shadow logs are numbers only (as `gate-*.jsonl`).
- Project rule: no AV-SepFormer for now.

## Approaches considered

When to separate (user picked C):
- A. Only when another visible face talks (today's trigger). Simple; misses off-camera talkers.
- B. Always separate and always send the selected stream. Catches everything; separator
  artefacts and wrong picks hit every turn, and every turn waits for the separator.
- **C. Always compute, use only during detected overlap** (as Google's VoiceFilter-Lite scales
  its suppression up only on detected overlap, to avoid hurting clean speech).

Where the guest's stream is picked (decided by Stage 0, starting point 1):
1. **In `av_worker`, numbers only:** per stream, voiceprint similarity to the guest (and to
   Trend, to drop echo) and the correlation of the stream's loudness with the guest's mouth
   activity/ASD timeline. No images cross processes. Coarser lip cue.
2. In Visual: send each stream to Visual and score it with SyncNet / Light-ASD on the guest's
   face. Strongest lip cue, but SyncNet needs 1.52 s windows (slow at phrase starts) and new
   audio traffic between processes.
3. Both: decide fast with 1, confirm or correct with 2.

Separators (decided by Stage 0):
- pyannote PixIT `separation-ami-1.0`: MIT model licence (gated download), trained on real
  far-field meeting audio (AMI single distant mic), up to 3 speakers, outputs who speaks when as
  well — a ready overlap detector. 5 s windows; latency to measure. AMI licence to confirm.
- TIGER-speech: Apache-2.0 weights, very small, simulated reverberant/noisy training data
  (EchoSet, licence to confirm). DAVE's backbone.
- MossFormer2_SS_16K: excluded until its weights' licence is found (trained partly on private
  data).
- Baselines kept for comparison: today's BSRNN path, Falcon-Big, the raw mix.

## Design

### Stage 0 — offline decision (no kiosk change)

Extend `output/falcon-eval-2026-11-13/` (harness, data and scorer already exist):
- Material: the 12 staff utterances from all three 2026-11-11 captures (`data2/`), all of them
  this time; other voices: kiosk TTS, real people (`sample.wav`), the same person; 0 and +6 dB.
  For false alarms: the captures' solo speech (about 211 s with the face) and their silence/noise.
- Run each separator on rolling windows the way it would run live (window W, hop H, kept output
  ending L before the window end), stitch streams across windows (permutation by correlation on
  the overlapping part), detect overlap, and pick the guest's stream with: voiceprint only, mouth
  correlation only, both, and SyncNet per stream (computable offline: the capture has the face
  images).
- Measure: Trend-understood rate (`ok`), CER, words kept, other voice leaked, **wrong-stream
  rate** (the picked stream correlates more with the mix's known other voice than with the known
  guest audio), abstain rate, false overlap on solo speech,
  call time on the RTX 3060 with the kiosk running, and the resulting delay (H + L + call).

Go / no-go for Stage 1 (all of them):
- Best configuration's `ok` ≥ BSRNN's + 10 points on the same cases.
- Wrong-stream rate ≤ 5 % of overlap cases (abstaining is allowed).
- False overlap on solo speech ≤ 2 % of speech packets.
- Added delay during overlap ≤ 0.6 s; GPU time per second of audio low enough that the avatar's
  frame rate does not drop (checked live in Stage 1).
If not met: stop, record the result in the research note, and report. No kiosk change.

Stage 0 also fixes: the separator, W/H/L, the selector (1, 2 or 3), the overlap detector
(separator's own speaker activity vs per-stream VAD), and whether BSRNN is removed.

### Stage 1 — shadow mode on the kiosk

- New module (proposed `trendcoffee/overlap_separator.py`) owned by `av_worker`: one warmed GPU
  thread shared by all guests (as `tse_executor`), a per-guest tracker fed the same 80 ms packets
  as `GateSession`, producing per packet: overlap detected (yes/no), selected stream, confidence,
  and the per-cue scores.
- `GateSession` writes these into its decision records and the Visual console snapshot (numbers
  only). **The audio sent to Trend does not change.**
- Switch: `TREND_OVERLAP_SEPARATOR=off|shadow|on` (default `off`; `shadow` for Stage 1).
- `scripts/voice_gate_trace.py` reports, per session: overlap detected (by audio, by face, both),
  the selector's choice and confidence, and what today's path did with the same packets.

### Stage 2 — on

Starts only when the user approves it after reading a Stage 1 shadow report (overlaps seen,
the selector's choices, abstains, GPU and avatar frame rate).

- Overlap trigger in the gate: `others_talking` **or** audio overlap from the tracker.
- During overlap the gate forwards the selected stream's audio for those packets. Packets wait
  only until the window covering them is separated (the existing late-release queue: `_Stretch`,
  `separated`, silence pay-back). Low confidence → today's fallback (the mix when the guest's ASD
  is high and lip sync does not veto, otherwise silence).
- Solo speech and all other gate rules are unchanged.
- BSRNN TSE and its 3 s TSE enrolment are removed if Stage 0 shows the new path beats them; the
  TitaNet voiceprint enrolment stays (the selector uses it).

## Calls made by Claude (for the user to check)

- The go/no-go numbers of Stage 0 (+10 points over BSRNN, ≤ 5 % wrong stream, ≤ 2 % false
  overlap, ≤ 0.6 s added delay).
- Starting the selector in `av_worker` with numbers only (approach 1), upgraded only on Stage 0
  evidence.
- The `off|shadow|on` switch, default `off`.

## Left to the builder

Window, hop and look-ahead values; stream stitching; score weights and thresholds (tuned in
Stage 0 on the offline set, then confirmed in shadow); module structure and tests; how the
console shows the new numbers.

## Open items

- pyannote PixIT is gated: the user must accept its conditions with their Hugging Face account
  before it can be downloaded (only the user can do this).
- Licences to confirm before Stage 1: the AMI corpus (PixIT's training data), EchoSet (TIGER's),
  TIGER's code licence (MIT and Apache-2.0 both shown).
- The offline set has one speaker and no live café crowd; Stage 1's shadow logs are the first
  real overlap evidence.

# Voice gate reduction — design (2026-11-16)

## Intent

The kiosk voice gate (`trendcoffee/voice_gate.py` 728 lines, `trendcoffee/gate_session.py` 839 lines) decides
per 80 ms packet what the native voice (Codex) hears. It grew rule by rule and now delays and drops the guest's
own words: in the 2026-11-14 decision logs (64 s of guest-side speech, Trend silent) 14 % of speech packets were
dropped whole as `silenced_unconfirmed`, 28 % of kept packets reached Codex late (p90 0.5 s), while holes inside
a sentence were only ~2 %. The user wants the gate reduced to the components that are needed, so Codex hears the
guest's sentences whole and on time, while the gate still blocks everyone else.

## Goals

1. Keep blocking other people when the guest is silent (user, 2026-11-16: a companion's "lấy cho tao ly trà
   sữa" while the guest is silent must not reach Trend).
2. Keep blocking Trend's own echo; keep the guest's barge-in while Trend speaks.
3. Fewer of the guest's words dropped, less delay: hold an unconfirmed onset at most ~0.5 s (was 1.9 s), release
   on the first decisive evidence, verify continuously after the release.
4. Overlapped speech is fixed in the audio path by separation (memory `overlap-no-dialogue-fallback`).
5. Fewer rules and constants; every remaining rule has a measured reason.

## Non-goals

- No conversation-layer handling of overlap (no read-back, never ask the guest to repeat).
- No change to Visual's face tracking, Light-ASD or TitaNet models, to the Fusion path (`TREND_VOICE_GATE=fusion`),
  to enrolment timing (1.5 s voiceprint, 3 s TSE enrolment) or to the echo tail.
- No new overlap detector for off-camera talkers (known limit below).

## Anti-goals (a failure even if it works technically)

- A companion's sentence reaches Codex while the guest is silent and visible.
- The guest has to repeat because the gate dropped their first words.
- Trend answers its own echo.

## Constraints and evidence

- ASD (Light-ASD) is high whenever the guest's mouth moves while anybody is heard: on the 2026-11-11 staff capture it
  rejected only 20 % of moving-lip negatives (lips moving over another voice). Something else must cover that case:
  the voiceprint (TitaNet, needs ~1 s of a phrase: `MIN_SCORE_PACKETS` 12) and/or SyncNet.
- SyncNet today: 1.52 s window, scores on 37 % of logged packets, decisive on 6 of 2,495 logged packets
  (`silenced_lip_sync`). Its confidence needs >20 positions (±10-frame offset search); the kiosk offset is fixed
  (−1 frame), so a ±4 search could shorten the window. Measured before (2026-11-11, `output/voice-gate-sync-2026-11-11/`):
  window 1.0 s rejects 87 % of moving-lip negatives, 1.5 s 93 %, both keeping 95 % of guest speech.
- Separation on ViCocktail (164 real two-speaker Vietnamese cases, scored by measured SNR,
  `output/blind-sep-2026-11-16/`): with no or little overlap every separator hurts (mix ok 0.95, BSRNN 0.55,
  MossFormer2 0.78); with the other talker at or above the guest MossFormer2 doubles BSRNN (0.43 vs 0.20). MossFormer2
  fp16 on a 2 s window: 218 ms per call (BSRNN ~255 ms), ~0.5 GB GPU. Gate-mode run (0.96 s hop, 2 s window, guest
  stream picked per hop by voiceprint, 85 % per-hop agreement with oracle), ok share by measured SNR: 0..5 dB 0.55
  (BSRNN 0.39, mix 0.32), below −2.5 dB 0.42 (BSRNN 0.20, mix 0.11); solo/small overlap it still hurts (0.60/0.53 vs
  mix 0.95/0.89). Continuity picking failed (56 % agreement). **Step 4 passes: MossFormer2 replaces BSRNN.**
- Decision-log fields available for an offline counterfactual: `vad, guest_asd, guest_visible, others_talking,
  playing, guest_voice, trend_voice, guest_sync` per packet (30 newest sessions, 2,495 packets; no audio).

## Approaches considered

- **A. Lips decide, no hold.** Lowest delay, least code; reopens the lips-over-companion leak (ASD rejects 20 %).
- **B. Voice decides.** Needs ~1 s per phrase before any decision, so the onset is still held; similar voices mix up.
- **C. Lips + voice, cut the rest (chosen by the user, 2026-11-16).** Keeps both ways of blocking a companion,
  removes the patch rules that cause delay and drops.

## Design (approach C)

### Kept

- VAD (Silero) per packet; `PHRASE_GAP_PACKETS` pauses do not end a phrase.
- Lead-in (user decision 2026-11-16, commit 5ace7a8; corrected into this design the same day — the first
  version listed it as removable without knowing it was a same-day user decision): up to `LEAD_IN_PACKETS` (2)
  non-speech packets with VAD ≥ `lead_vad` (0.03) before an onset, Trend silent and nobody else talking, leave
  with the utterance as `kept_lead_in` when it is released, as late silence otherwise.
- Rule 1, echo: while Trend plays (+0.3 s tail) a packet passes only as a barge-in: high guest ASD, not Trend's
  voice (`trend_match`), and, with a voiceprint, not a voice reject.
- Ownership by face: no guest → silence; guest visible with ASD ≤ `asd_reject` → silence (silent-face veto).
- Voiceprint (TitaNet): enrolment as today; per-packet `guest_voice` once a phrase has `MIN_SCORE_PACKETS`.
- `others_talking` (another face's mouth active) marks overlap.
- Separation for overlap only, through the existing stretch/queue/timeout machinery.

### Changed

1. **Onset release.** A new utterance is held until the first of:
   - voice match (`guest_voice ≥ voice_match`) → release;
   - `confirm_packets` (2) packets of high guest ASD with nobody else talking and no lip-sync veto (see 3) → release;
   - voice reject or `_VETO_PACKETS` silent-face vetoes → drop;
   - **hold limit `HOLD_MAX_PACKETS` = 6 (0.48 s)** with neither → release if the held speech has high guest ASD on
     any packet and no veto, otherwise drop.
   Gone: waiting for a voice score before an ASD release (`SCORE_WAIT_PACKETS`, `_awaits_score` gating), the
   `kept_asd_short` path, the preroll machinery (`_PREROLL_PACKETS`). The lead-in stays (see Kept).
2. **After the release: continuous check.** Each packet passes unless: silent-face veto; voice reject
   (`guest_voice ≤ voice_reject`, available from ~1 s into the phrase); companion over a low-ASD guest face
   (`others_talking` and ASD ≤ `asd_reject`); lip-sync veto (see 3). A rejected packet becomes silence; a voice
   reject also ends the utterance (the next speech starts a new held onset).
3. **SyncNet: measured first, then kept as one rule or removed.** Measurement (approved by the user, 2026-11-16):
   extend `output/voice-gate-sync-2026-11-11/sync_capture_roc.py` on `.runtime/asd-capture` (labelled staff capture,
   colour views) to windows 0.6 / 0.8 / 1.0 / 1.52 s with offset search ±4 and ±10 frames around −1.
   - If a window ≤ 0.8 s keeps ≥ 95 % of guest speech and rejects ≥ 85 % of moving-lip negatives: Visual scores that
     window; the gate keeps exactly one lip rule, "score below `sync_accept` → silence / no ASD release / no enrolment".
   - Otherwise SyncNet leaves the gate: no lip rule; the voiceprint alone covers lips-over-companion after ~1 s
     (accepted leak: up to ~1 s of a companion's words when the guest's lips move at the same time).
   **Result (2026-11-16, `output/voice-gate-sync-2026-11-11/sync_window_roc.py`, `result-window-2026-11-16.txt`):
   no pass.** Keeping 95 % of guest speech, the share of moving-lip negatives rejected was 0.6 s ±4: 16 %, 0.8 s ±4:
   49 %, 1.0 s ±4/±10: 68/87 %, 1.52 s ±4/±10: 73/93 % (the ±10 rows reproduce the 2026-11-11 numbers). A narrow
   search does worse: the median over far offsets is the reference. **So SyncNet leaves the per-packet decisions**;
   enrolment keeps the 1.52 s ±10 check (call 2 below).
   Either way gone: `ASD_DISTRUST_PACKETS`, `RECHECK_ACCEPT`, `SYNC_CARRY_PACKETS`, the lip-sync window rules in
   `GateSession._lip_sync`, `_covered`, `_recent_low_sync`, `_stretch_vetoed`, `_overlap_vetoed`.
4. **Separator.** If the pending gate-mode MossFormer2 run beats BSRNN in the two overlap buckets (measured SNR ≤ 5 dB)
   with the per-hop voiceprint pick: MossFormer2_SS_16K (fp16, 2 s window = 1.04 s context + 0.96 s stretch) replaces
   BSRNN behind the same request/timeout interface; the guest stream is picked per request with the gate's TitaNet
   enrolment (cosine against the guest voiceprint), not WeSpeaker. Otherwise BSRNN stays. Separation still runs only on
   overlap stretches, never on solo speech.
5. **Late delivery.** Unchanged mechanism (late accepted packets are forwarded), but with the shorter hold the
   expected p90 lateness drops from 0.5 s to ≤ 0.48 s + one ASD wait.

### Calls made for the builder (author's calls, 2026-11-16; the user may overrule)

1. **One core for both phases.** The onset/after-release rules above apply before and after the voiceprint exists;
   before it, the voice conditions are simply absent (no match, no reject). This keeps the user decision "rule 2
   holds every utterance until it is confirmed" — only the hold is shorter. `silenced_unconfirmed` comes from this
   pre-voiceprint path, so the counterfactual must report both phases separately.
2. **Enrolment keeps a lip-sync check.** Enrolment is not latency-critical, so `may_enroll` keeps today's 1.52 s
   SyncNet condition (≥ `sync_accept`) even if SyncNet leaves the per-packet decisions: a voiceprint learnt from lips
   moving over a companion would disable the only remaining defence. Visual keeps computing the 1.52 s score for this.
3. **Overlap during the hold** works as today: a held onset that meets `others_talking` with high guest ASD (or no
   decisive voice) goes, with the packet, to separation (`_overlap_held`). Every release path (confirmation, hold
   limit, phrase end) requires that no other face was talking on the releasing packets.
4. **Barge-in is unchanged:** with a voiceprint a barge-in onset still waits until its voice score is not a reject
   (commit 34c0355, lips-over-Trend test); rule 1 per packet after that. Echo safety outranks barge-in delay.
5. **Hidden guest is unchanged:** a tracked guest out of view passes only on a voice match (`kept_voice_hidden`).
6. **A phrase that ends undecided** before the hold limit is released, not dropped, when one of its packets had high
   guest ASD, none had a veto, a voice reject or another face talking (replaces `kept_asd_short`); otherwise dropped.
7. **Order:** the SyncNet window measurement and the gate-mode MossFormer2 result came first (both done
   2026-11-16). Visual's lip-sync window stays 1.52 s ±10 (used only for enrolment); face tracking and the ASD
   model are out of scope.

### Verification

- Offline counterfactual on the decision logs: a script feeds the logged `Signals` of every packet to the old and new
  cores and reports, per session and in total: packets the new core accepts that the old one cut (by old reason), packets
  it cuts that the old one kept (by new reason), hold delay distribution, and every newly accepted packet with
  `guest_asd ≤ asd_reject` or a voice reject (must be 0). No audio is needed.
- `tests/test_voice_gate.py` rewritten to the new rule set (red first for each changed rule); the existing rule-1,
  silent-face, overlap-queue and owner-change tests keep passing.
- Root suite and ruff as in `CLAUDE.md`.
- Live staff check (one guest; no two-person capture: memory `no-two-person-staff-capture`): read with
  `scripts/voice_gate_trace.py`; compare `silenced_unconfirmed`, `late` share and p90 delay with the 2026-11-14 logs.

### Known limits

- An off-camera talker over the guest is not detected as overlap (no `others_talking`), so it is not separated; the
  voiceprint may silence those packets. Unchanged from today.
- The counterfactual replays decisions on logged signals; it cannot tell whether a newly accepted packet was the guest
  (no labels) — the anti-goal check relies on ASD/voice fields, the live check on a person listening.

## Left to the builder

- Exact names and module layout; whether the new core replaces `VoiceGate` in place (preferred: in place, the
  driver interface `step/set_owner/separated/take_tse_requests/may_enroll` unchanged).
- The counterfactual script's location (`scripts/`) and output format.
- How MossFormer2 is loaded in the perception venv (ClearVoice package or the model class alone).

## Docs to update with the change

`docs/workflows/kiosk-project-rules.md` (voice-gate section: rule 3 and the SyncNet decisions change by user decision
2026-11-16), `docs/PROGRESS.md`, `docs/workflows/kiosk-voice.md` where it names removed rules.

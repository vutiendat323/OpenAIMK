# Kiosk behavior and operating rules

Read before changing ordering, voice, perception, avatar or kiosk UI behavior.
The sections below were moved verbatim from the existing root `CLAUDE.md` during
onboarding on 2026-11-12, preserving project-specific instructions. Subsequent
dated user decisions are reflected in the rules below.
Paths in backticks are relative to the repository root.

Read the latest [progress entries](../PROGRESS.md) before applying dated rules;
later user decisions supersede earlier instructions. In particular, the
2026-11-11 SyncNet GPU entry records authorization for that trial and removes
the earlier mandatory no-guest restart check. Historical process IDs, availability
and test counts describe their recorded runs, not current runtime state.

## Avatar and character decisions

- Avatar: `avatarPlayer.ts` → `/api/avatar` proxy → `ditto_server.py` →
  `ditto_realtime.py`; mouth generation and video presentation run separately.
  Read `docs/evals/avatar-opening-limit.md` for current evidence and rollback.
  Talking head: on 2026-11-02 the user dropped the `Tạo_video…` clip as the Ditto source (its winks and head
  gestures showed as droopy eyes, torn lips and a bust/full-body framing jump at rest) and chose
  `output/Female_staff_member_clean_v2.mp4` (new AI-generated near-still clip; the older standing clip is superseded) as both Ditto source and silent rest clip (`source`,
  `rest_source`, no GPU in silence). Whole-face Ditto only; never paste a mouth over video. See latest `docs/PROGRESS.md`.
  Use `GLOSSARY.md` terms; make no success claim without measurement; stop before GPU trials.
- 2D character mode was cancelled by the user on 2026-11-01; do not restore its model path. Its code, assets,
  tests and scripts are preserved in `output/avatar-quality-review/cancelled-2d/`.
  On 2026-11-03 the user added a separate code-driven Pet from OpenJarvis. Settings →
  Nhân vật selects Pet / Avatar 3D; turn off the microphone before changing. Since 2026-11-14
  (user decision) the kiosk uses the Pet only: it is the default character, and the 3D avatar's
  service (port 8010, ~3.8 GB GPU) no longer starts with `scripts/kiosk.py start` (autostart,
  Kiosk Manager "all"); it starts only by name (`--service avatar`).
  Pet uses browser Wobnimo (WebGL2), bypasses AvatarPlayer and `/api/avatar`, and keeps native voice/Fusion.
  It does not restore the cancelled 2D model path.

## Behavior to preserve

- Voice tone (updated 2026-12-15). Realtime answers greetings, small talk and mic checks directly.
  Leave room for unfinished thoughts. Use a short listening cue when helpful. Send café requests,
  corrections and short ordering answers to Codex. In client mode, follow Codex CLI's
  `input_generation`. A new guest transcript supersedes pending speech even for “Dạ, ok”.
  Count each transcript once, including when its final text arrives after delegation.
  Avoid a routine “Dạ” before answers.
  Use `say` as guidance and preserve all amounts and the next question. Prefer one short sentence
  for the answer and use more when the guest needs detail. Keep “em” and “anh chị” in Vietnamese.
  For discounts, say the percentage, points used and amount due when relevant. The screen shows the
  voucher name. Locked rules remain: exact QR payment sentence
  ('Anh chị quét QR trên màn hình để thanh toán nhé, thẻ của anh chị là số N.' with the order's pickup
  card, from the tool's `qr_reply`; user decision 2026-11-06; orders without a card keep
  'Anh chị quét QR trên màn hình để thanh toán nhé.'). The paid result is NOT a fixed sentence (user decision
  2026-11-05; amended 2026-11-14): only after a tool reports paid, Trend confirms naturally, may
  mention at most two drinks and "tại bàn"/"mang đi", but never speaks a table number or label.
  Every verified-paid reply ends with "Anh chị lấy thẻ và nhận nước tại quầy bên trong giúp em nhé."
  Do not promise table delivery or that drinks are ready. Applies to automatic notices and payment questions;
  `claim_guard.PAID` recognises free wording;
  ask whether the guest wants to pay before placing an order (user decision 2026-11-13, replacing "no order
  confirmation questions"); at most two drink names spoken; never claim checkout/payment success before tool verification.
- Speaker playout (added 2026-11-03): Pet character uses browser WebRTC audio via `SpeakerTrack`
  (`trendcoffee/speaker.py`) with a steady 20ms clock and ~500ms startup playout buffer to prevent
  NetEQ time-stretching and concealment inside words. Buffer is corrected only during ≥60ms pauses;
  speech frames are never skipped or altered. WebSocket PCM fallback is retained. Avatar 3D continues using
  its existing Ditto WebSocket PCM transport.
- First short answer (user decision 2026-11-03): released after it ends when it has ≥3 ACCEPT rows,
  ≥2 of them ASD-confirmed on the guest's face, no other face speaking; once per guest (`FusionPreroll`).
  Later turns keep the 6-row lock.
- Short completed customer turns (hello/yes/menu) must not require two seconds of speech.
  Keep native prompt and role-bearing startup instructions aligned; see
  `docs/evals/customer-short-speech.md` for verified behavior and cold-start limitations.
- Keep one captured voice for greeting, conversation and farewell; changes during a
  guest apply to the next guest. Maple defaults only when no browser preference exists.
- Voice assets: `frontend/public/voice/` → build → `trendcoffee/static/voice/`.
  Read the consistency evaluation before preparing clips; context recovery needs no render.
- Baseline: `gpt-6-luna`, medium reasoning (user decision 2026-11-12; low tried on 2026-12-03), Fast/priority disabled (user decision 2026-11-03). The user authorized model/
  configuration trials for latency on 2026-10-24; see `docs/evals/native-input-latency.md`.
  Preserve AV Fusion speaker ownership and validate a replacement before deploying it.
- Greeting requires a fresh microphone packet, visual worker readiness and a ready
  native connection. Preserve the A/V acceptance gate and guest-generation checks.
- Voice latency work must stay on ChatGPT/Codex native login. The user declined
  a separate Realtime API/key path on 2026-10-24; do not request API credentials.
- Keep the complete menu available for reasoning; only real tool results authorize
  business success. Enforce freshness, backend pricing and guest capability boundaries.
- Ask before paying (user decision 2026-11-13, replacing "place a specified order without a second
  confirmation"): every add or change of drinks, quantities, notes or fulfillment puts the drinks in
  the cart only (`kiosk_checkout` hold=true) and Trend asks whether the guest wants to pay
  ("Bạn có muốn thanh toán luôn không ạ?"); the order is placed only on a yes, or on a request to pay.
  A placed order is locked: a change or addition gets "Dạ, đơn này đã chốt rồi ạ. Bạn có muốn thanh
  toán đơn này trước không ạ?" and added drinks go into a new order, asked about the same way.
  Before a new guest's first order Trend still asks once, in one question, for what is not yet said
  of fulfillment (tại quán/mang đi) and a drink note (user, 2026-11-12), then asks about paying;
  later orders reuse the fulfillment. “chọn giúp/chọn cho mình …” authorizes choosing a fitting real
  item; advice-only/view-only stays read-only.
- Dine-in default (owner 2026-12-10): the screen lights "Tại quán" before the guest answers. Trend
  still asks; a yes (or a tap on Đặt đơn) with no answer places the order as `at_table`, the kiosk
  picking the table. The host keeps `fulfillment` empty until the guest chooses, so the question stays
  owed. Without the merchant connection nothing can pick a table, so the choice is still required.
- `kiosk_checkout` lines name each drink in full (2026-11-13): a drink already waiting in the cart is
  replaced (new total quantity, note), other drinks stay; resends no longer order a drink twice.
  When the requested order has a pending QR, final speech is only the tool's `qr_reply`
  (“Anh chị quét QR trên màn hình để thanh toán nhé, thẻ của anh chị là số N.”). Verified paid status
  gets a paid answer. Pickup cards: every new order gets card 1–10 (16 until the user's 2026-11-16 decision), rotating, advancing only past a paid order (an unpaid order, even with a live QR, leaves the number for the next order); it is in the merchant
  order description (no card header on the printed invoice, user decision 2026-11-06); see `docs/superpowers/specs/2026-11-06-vibrating-card-design.md`.
  See `docs/evals/qr-checkout-flow.md` for the payment contract and fixture evidence.
  The kiosk itself has the realtime voice say `qr_reply` (`append_speech`) when the tool returns
  (2026-11-10); Codex still ends with qr_reply and the voice's repeat is stopped (`QR_REPEAT_WINDOW`).
  Keep QR inline and stable checkout IDs on retries; preserve per-cup and whole-order notes.
- Guest presence (user decision 2026-11-16): while a session is active the guest stays while their
  face track is near; when that track is gone, exactly one face nearer than the presence distance
  becomes the guest (Visual gives a face hidden over ~1 s a new id), and with none or several a
  near body keeps the session; nothing near for `leave_seconds` ends it. A nearer face never takes
  over while the owner is still tracked. Once in a session the guest's own face may be up to
  `presence_stay_m` (1.0 m, staff setting) away, for the QR step-back; starting, re-binding and
  the body fallback keep `presence_distance_m`. Leave time is 3 s (staff setting; 2 s from
  2026-11-16, back to 3 s on 2026-11-28). While the kiosk waits for a code from the C920 (a Xu
  order awaiting the guest's own Xu QR, or the Tích điểm keypad), an absence ends the session only
  after `SCAN_LEAVE_SECONDS` (10 s): the phone on the lens hides face and body (owner 2026-11-28,
  `docs/superpowers/specs/2026-11-28-kiosk-presence-qr-hold-design.md`).
  See `docs/PROGRESS.md` (2026-11-16 and 2026-11-28, presence).
- Invite (user decision 2026-11-18): a person facing the kiosk (a measured face, not a body) at
  1.2-2.0 m for 1 s hears "Bạn ơi, ghé Trend chọn món yêu thích nhé!" once per track, at most once a
  minute, never in or just after a session and never opening one (`invite.py`). It is a prerecorded
  clip in the selected voice, not a native voice session. A voice is selectable without its clip.
- Table number (user decision 2026-11-18): never shown to or said to the guest; "Tại quán" only.
  The kiosk still selects a table for the merchant order (staff picker unchanged).
- Language (user decision 2026-11-18): Trend answers in the guest's language, Vietnamese or English;
  the kiosk's own fixed sentences stay Vietnamese.
- QR presence does not prove payment. Tests/probes use fixtures without real merchant
  orders, payment actions or printer jobs.
- Separate early speech, useful-result latency, prepared-call handoff and cold startup
  measurements. Passing fixtures do not establish physical acoustic performance.
- Preserve the warm source appearance; the bounded mouth opening is not yet
  visually accepted. Distinguish displayed FPS, generated mouth FPS and changed-pose
  rate; latest RTC trials did not reach the 15–20 generated FPS target.
- Kiosk UI & popup: Fullscreen idle assistant when inactive; General settings uses Radix Select.
  Product details open in a viewport-fitted popup (KFC style) sourced from synchronized public
  catalog; show real description/options, uppercase pill chips, localized quantity (VI: Số lượng,
  EN: Quantity), and close X only (no back button, no category badge, no synthetic notes).
- Keep requested UI changes in the existing kiosk. The checkout dock stays full width;
  cart and checkout results remain in the sidebar. Build frontend changes before viewing them.
- Member, points and Xu (2026-11-26): a guest may give a Trend account phone (voice or keypad) before
  ordering, spend points, and pay by VietQR or Xu QR; the order is placed under the member and the
  phone is never shown or logged. Rules and live results: `docs/superpowers/specs/2026-11-26-kiosk-loyalty-xu-design.md`.

## Voice gate (2026-11-11, live on the kiosk)

- `trendcoffee/voice_gate.py` (pure per-80 ms-packet decision core), `gate_session.py` (driver, TSE, logs), `vad.py`
  (Silero), wired in `av_worker.py` / `av_transport.py` / `kiosk.py`. Design, plan and 6 rules:
  `docs/superpowers/specs/2026-11-11-kiosk-voice-gate-design.md`, `docs/superpowers/plans/2026-11-11-kiosk-voice-gate.md`.
- Switch: `TREND_VOICE_GATE=gate` in `.runtime/kiosk.env` (default `fusion`). To roll back, delete the line, then
  `scripts/kiosk.py stop --service api` and `start --service api`. Never restart while `session_active` is true
  (`curl -s http://127.0.0.1:8080/api/kiosk/status`). `TREND_VOICE_GATE_CAPTURE` stays off while real guests are served.
  Separator recovery (gate mode): if `av-worker.log` shows `gate separator: MossFormer2 ... failed to load` or the
  separator misbehaves, set `TREND_TSE=bsrnn` in `.runtime/kiosk.env`, then restart the API as above. If it shows
  `gate separator: AV-MossFormer2 from ... failed to load`, MossFormer2 already serves without lips; to leave AV off set
  `TREND_TSE=mossformer2` (2026-12-04, live after restart).
  Light-ASD runs on TensorRT fp32 (2026-11-21, 3.5 ms against 8.6 ms per window; engine cache
  `.runtime/models/light_asd_trt/`). A TensorRT load failure falls back to the CUDA EP by itself; to force
  the CUDA EP, set `TREND_ASD_TENSORRT=0` in `.runtime/kiosk.env`, then stop and start `--service visual`.
  SCRFD, the face embedder and the landmark model run on TensorRT fp16 (2026-12-06, engines
  `.runtime/models/face_trt16/`); `TREND_FACE_TENSORRT=0` keeps the CUDA EP (restart `--service visual`). After
  replacing one of those ONNX files under the same name, delete its engine directory (the cache is not keyed by weights).
  AV-MossFormer2 is compiled in fp16 while the worker loads (2026-12-06; ~40 s more before the voice is ready, ~2 min
  with a cold `.runtime/torchinductor`), never in the background (it deadlocked) and never again at run time;
  `TREND_AV_COMPILE=0` keeps TF32 (restart the API). AV and MossFormer2 must stay on the one TSE thread: `rotary_embedding_torch`
  shares one `autocast(enabled=False)` object between threads, so two at once leak autocast state into each other
  (2026-12-06: "Float but found Half", then a cuDNN error); dynamo's stance is process-wide too.
- User decisions (2026-11-11): never make the guest repeat on overlap; keep Visual/ASD/TitaNet, no Sortformer, no
  AV-SepFormer for now. Rule 2 (every utterance held until confirmed) stays, with a shorter hold (below).
- Tests: `.venv/bin/python -m pytest -q -p no:cacheprovider --continue-on-collection-errors --ignore-glob='tests/*_browser.py'`;
  root `.venv` lacks numpy/cv2/torch (13 collection errors), `Visual/.venv/bin/python` has them. Run from the tree you edit.

### Reduction (2026-11-16, live since the API restart at 12:24)

- Reduction, approach C (user decisions 2026-11-16; spec `docs/superpowers/specs/2026-11-16-voice-gate-reduction-design.md`):
  an onset is held at most 0.48 s (`HOLD_MAX_PACKETS` 6), counted from its first packet with a guest ASD value; before
  any evidence it waits up to 1.9 s (`HOLD_WAIT_MAX_PACKETS` 24). It is released by the first of: voice match, 2 ASD
  confirmations (nobody else talking), phrase end (`kept_phrase_end`) or the hold limit (`kept_hold_limit`, needs high ASD
  on some packet). After the release each packet is checked (silent face, voice reject, companion over a low-ASD face).
  Replaces the 2026-11-11 rule 3 (voice score on ≥ 12 packets before an ASD release), `kept_asd_short`, the pre-roll, the
  lip-sync veto and ASD distrust; gone reasons: `silenced_lip_sync`, `silenced_preroll_limit`, `silenced_uncertain`.
- SyncNet leaves the per-packet decisions: short windows failed (0.6 s ±4 rejects 16 % of moving-lip negatives, 0.8 s 49 %;
  `output/voice-gate-sync-2026-11-11/result-window-2026-11-16.txt`). It is scored only for enrolment (`may_enroll`: 1.52 s,
  ≥ 2.5; since 2026-12-05 a packet without a score because Vision's fresh window was mostly pause, `sync_short_phrase`,
  enrols on ASD; a low score, a stale or failed read, or a window over audio the session never heard blocks); the decision log's
  `guest_sync` is that enrolment score. Off: `TREND_LIP_SYNC=0`. SyncNet still runs in Visual
  for enrolment with weights `.runtime/models/syncnet_v2.model` (licence of the weights unstated, accepted by the user
  2026-11-11); the voice reject threshold `voice_reject` stays 0.25.
- Onset ASD lag (owner decisions 2026-11-30, 2026-12-05): in a held onset a silent guest face is no veto while one of
  the next 6 packets (`ONSET_ASD_LAG_PACKETS`) shows moving lips, and silent-face vetoes drop the onset after 2 + 6 (2 + 2
  while another face talks; the hold limit often comes first). Accepted worst case: up to 0.48 s of a companion right
  before the guest's lips, with no pause, leaves with the guest's words (0.16 s before). AV's per-packet check keeps 2.
  A voice reject scored before the speech run over the guest's silent face (`voice_silent_face`) neither drops nor cuts
  the guest's run; one scored over moving lips still does. Since 2026-12-07 (owner's go-ahead, built, not live until the
  API restart) a reject whose window heard moving lips on under half its packets (`voice_lips` < 0.5) neither drops nor
  cuts a packet whose lips move while Trend is silent and nobody else talks: the onset waits for the next score, up to 5
  packets past the hold limit, then the reject counts (replay of 17 logs: 14 packets of four onsets kept, none newly cut;
  a companion talking on as the guest's lips begin to move does not leak). The forwarded audio fades over
  5 ms where the gate opens or closes (`gate_fade.EdgeFader`). A carried voice match scored over the guest's silent face
  counts against the voiceprint. A visible guest's packet without ASD leaves with an onset, unless a fresh voice
  match's 1 s window heard it (`voice_from`), only when moving lips follow within 6 or its next scored speech packet
  shows them (else `silenced_unscored`); a pause's score does not count. Not a hard bound: a first ASD between 0.3 and
  0.7 counts as moving lips.
- Lead-in (user decision 2026-11-16, 5ace7a8) stays, with a silent-face check. A held packet Trend played over leaves with a
  released onset only if it passes rule 1 (else `silenced_echo`). Hidden guest before the voiceprint after a release is
  `silenced_hidden_unknown`.
- Overlap (2026-12-04, live after restart): AV-MossFormer2 (ClearVoice 0.1.2, vendored; checkpoint
  `.runtime/models/av_mossformer2_tse_16k/last_best_checkpoint.pt`, `TREND_AV_TSE_MODEL` overrides) separates a stretch from the guest's
  lips (3 s window: 1.56 s context + 0.96 s stretch + 0.48 s look-ahead) when the crops cover it, before and after the TSE
  enrolment (3 s of solo speech; owner's pick ③, 2026-12-05, live after the API restart). After it AV gets the enrolment: its
  output is silence unless the TitaNet cosine of the 2.0 s of AV output ending at the stretch's end is > 0.25, and the core
  still checks every AV packet against the re-read ASD, but not on the mix's own voice score (acceptance.md §6 check 5; final
  review C1's stretch-only check lost the guest's short phrases).
  Before the enrolment an AV failure (head turn, clock off, failed call or ASD re-read, AV not loaded) takes today's failure
  path (the mix on high ASD, else silence). Once enrolled, a stretch AV cannot take (no lips, crops short, AV off or not
  loaded) goes to MossFormer2 + voiceprint below; a failed or timed-out AV call takes the failure path.
  `TREND_TSE=av_mossformer2|mossformer2|bsrnn`, default av_mossformer2.
  MossFormer2 (ClearVoice 0.1.2 model, vendored, Apache-2.0) is the gate separator otherwise (`TREND_TSE_MODEL` overrides the checkpoint
  `.runtime/models/mossformer2_ss_16k/last_best_checkpoint.pt`);
  context 1.04 s + 0.96 s stretch, the guest stream picked by TitaNet cosine. Fusion mode still uses BSRNN. It needs
  `rotary-embedding-torch` (0.8-0.9, tested 0.9.2) and `einops` in `Visual/requirements.txt`. Never separate solo speech.
  The checkpoint is checked against `<checkpoint>.json` (sha256) when that manifest exists; a load failure logs an ERROR
  and falls back to BSRNN. No stream with TitaNet cosine > 0.25 (`voice_reject`) to the enrolment: silence. An overlapped
  packet that would leave as the raw mix (no TSE yet, or a failed separation) is `silenced_other_voice` when its
  `guest_voice` <= 0.25 (final review 2026-11-16).
- Barge-in over Trend (user decision 2026-11-19, direction 2; live 16:17:45, a ~0.8 s guest phrase was lost): while a
  held barge-in waits for its voice score, a still face in a pause (VAD < 0.5) is no veto, so the score that comes with
  the phrase's last packets can still release it. Once the guest's voice score is at least 0.45 (`voice_lips`; Trend's
  echo scored up to 0.435 against the guest's voiceprint), a packet Trend played over passes on heard words (VAD >= 0.5),
  ASD >= 0.5 (`asd_lips`) and a Trend score below the guest's, instead of ASD >= 0.7 on every packet. A barge-in that
  never gets a score (under 12 speech packets) is still dropped. Superseded 2026-12-07 (owner's four layers, built, not live
  until the API restart): while Trend plays the camera alone decides (high ASD; Trend's own voice and a still face
  stay out), no voice score is waited for and a reject does not cut; ChatGPT Realtime decides the barge-in. A turn the
  camera opened goes on over Trend while ASD >= 0.5 under heard words. PROGRESS 2026-12-07 afternoon.
  One AEC since 2026-12-07 (live): Chromium `echoCancellation` false, Easy Effects' canceller first in the mic chain. Replay of 30 logs (8023 packets): 3 packets newly kept,
  all the guest's ("xóa hết đi" 15:35:26), none newly cut (`output/voice-gate-counterfactual-2026-11-19.json`).


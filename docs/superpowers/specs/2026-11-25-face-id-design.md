# Face-ID: greet returning guests by name, with consent — 2026-11-25

Approach A′ chosen by the user 2026-11-25. A project: Visual, kiosk, screen and storage.
**Approved by the user 2026-11-25** ("duyệt bản thiết kế"); the recognition model waits for the
on-kiosk measurement.

## Why

The user wants Trend to **greet a returning guest by name and suggest the items they usually
order**. On the way, the same face evidence replaces today's guess when a guest's face is lost:
Visual keeps a lost face for `track_buffer = 15` frames (~1 s at ~15 fps), then gives it a new
track id; the kiosk then guesses the guest again by distance (`PresencePolicy._reacquire`: exactly
one face nearer than 0.6 m) and tells the voice gate the new owner (`_follow_owner` →
`fusion.owner`). Until then the gate fails closed and drops the guest's speech, and it cannot tell
"the guest came back" from "someone else stepped in".

## Decisions made with the user

- Purpose: greet by name + suggest usual items (2026-11-25).
- Consent: asked **after the guest places an order**. Trend asks by voice; the screen shows a card
  (what is stored, how long, how to delete) with **Đồng ý / Không**; the guest confirms the name
  on screen. A touch is the consent record.
- Guests who do not consent: their face is still matched **inside the session** to keep their
  identity, then dropped when the session ends (as voiceprints are today).
- **Focus is recognition. Liveness is out of Face-ID** (user, 2026-11-25: "Kiểm tra người thật (not
  care) … not use 'Kiểm tra người thật' to limit, constrain 'Nhận dạng'"): no liveness gate on
  greeting, matching or enrolment, and no liveness model change. Visual's existing MiniFASNet stays
  as it is, unused by Face-ID.
- Open-source models only (no paid SDK).
- **Models are chosen by accuracy only; licences are not a criterion** (user, 2026-11-25: "không
  quan tâm rủi ro giấy phép … áp dụng độ chính xác"). Research-only weights (InsightFace, EdgeFace,
  ...) are candidates.
- Approach A′ (below).
- Everyone is treated the same: no distinction by age, children included; the kiosk does not ask
  or guess age (2026-11-25). Legal note kept under Risks.
- A guest who declined is asked again on every visit, by voice and with the screen card (the kiosk
  cannot remember a "Không" without keeping their face) (2026-11-25).

## Proposed by Claude, not yet contested by the user (correct if wrong)

- Forget: the guest says "xóa dữ liệu của tôi" or taps **Quên tôi**; face, name and history go at
  once. Automatic deletion after **12 months** without a visit. Staff can delete one guest or all.
- Greet by name only when the match is **very confident**; any doubt means a new guest.
  Thresholds come from measurement, never by feel.
- Stored on the kiosk only, encrypted, never sent over the network; templates (numbers), never
  images.
- Suggestions: from placed orders only; 2–3 items, most frequent and recent; Codex words them.
- Face-ID runs on the local C920 only, never on the `device` camera (a browser camera can be a
  virtual camera).
- Legal basis: Luật Bảo vệ dữ liệu cá nhân 2025 (91/2025/QH15) and Nghị định 356/2025, in force
  since 2026-01-01 (Nghị định 13/2023 no longer applies). Biometric data is sensitive; a leak must
  be reported to the Ministry of Public Security within 72 h. The consent text must be reviewed by
  someone qualified before go-live; Claude does not give legal sign-off.

## Goals

1. A face that reappears within a session keeps its track id (no rebind guess, no gate gap).
2. A consenting guest is recognised on a later visit and greeted by name with 2–3 usual items.
3. Every guest can withdraw at any time; data expires on its own.

## Non-goals

Paying or authenticating by face; cloud processing; recognising non-consenting people across
sessions; staff analytics or footfall counts; storing face images; Face-ID on the `device` camera.

## Anti-goals (a failure even if it "works")

- Trend says a wrong name to a stranger (worst outcome; tuned for zero at the cost of misses).
- Any biometric of a non-consenting guest outlives the session.
- Session start or the first reply gets slower than today.
- The voice gate drops more guest speech than today.
- A home-made layer around Codex where Codex's own mechanism exists (project rule: "chế cháo
  thì bỏ"; memory `codex-own-features-ok`).

## Approaches considered

| | What | Trade-off |
|---|---|---|
| A | Visual measures (embeddings); kiosk decides and stores | Privacy in one place; rebind still a hop through the kiosk to the gate |
| B | Everything in Visual, incl. the store | Fewer kiosk edits, but Visual would own personal data and still ask the kiosk for usual items; consent and deletion split over two processes |
| C | A separate Face-ID service | A fourth process; too heavy |
| **A′ (chosen)** | Visual keeps track ids stable by appearance and reports evidence; kiosk owns consent, store, cross-visit match, name and items | Rebind costs nothing downstream (kiosk, gate, ASD keep the same id); persistent personal data in one place |

Latency (measured from code, 2026-11-25): A and B differ by ~1 ms (one local WebSocket hop plus a
cosine over a few templates). Embeddings are already computed every frame (`embedder ready` in
`kiosk-visual.log`; ByteTrack ReID). Matching runs during the 2 s presence window, so it does not
add to session start. The latency the guest feels is the name: the greeting is a prerecorded clip
(`boundary_speech("greeting")`), so the name must come from Trend's first live sentence.

## Design (A′)

### Visual (`Visual/`) — most of the new code

1. **Identity-preserving tracking.** When a track is lost, keep its appearance gallery in memory
   for a session-scoped window (longer than `track_buffer`). A new face whose embedding matches a
   kept gallery above a strict threshold resumes the old track id instead of a new one. Lives in
   the tracker/application layer; follows `Visual/CLAUDE.md` layering (ports, structural adapters,
   architecture test). A kept gallery has a hard age limit even with no session (bystanders: tens
   of seconds), so no face is held in memory without bound. The kiosk's distance rebind
   (`_reacquire`) stays as the fallback when no gallery matches (a face back at a bad angle), and
   **may be removed** once recognition meets the standard (user, 2026-11-25): on the clips and in
   live sessions, face rebinds cover the guest's returns at least as often as the distance guess
   did, with no wrong rebind. Both kinds of rebind are counted (without personal data) so the
   decision is made from numbers, with the user.
2. **Recognition model.** The embedder used for (1) and for cross-visit matching, chosen by the
   measurement for accuracy against the current `face_embedder.onnx`. One model serves both
   uses if it fits the 15 fps loop for every face; if the most accurate model is too heavy for
   that (ResNet100 class), the light embedder keeps frame-to-frame tracking and the accurate one
   runs only on demand (session open, enrolment, re-matching a lost face).
3. **Evidence out, on request.** Visual does not know the session's owner, and a stream of
   embeddings would send bystanders' faces out of Visual. So the kiosk asks for one track
   (new command, e.g. `face_embedding {track_id}`) at session open and at enrolment, and Visual
   answers with that track's averaged embedding (ByteTrack already keeps a 10-entry gallery and a
   `gallery_centroid` per track), the number of frames behind it and a quality figure. Only from
   the local C920; never for the `device` camera. A request/response on the local WebSocket costs
   milliseconds.
4. **Session boundary.** All kept galleries are dropped when the kiosk's session ends; the kiosk
   tells Visual (existing command such as `asd_audio_stop`, or a new one — builder's call).

### Kiosk (`trendcoffee/`)

5. **Store.** New tables in the existing SQLite store: a guest profile (id, name, consent time,
   last visit) with one or more encrypted templates, and a link from orders placed after consent
   to the profile. Field-level encryption with a key kept in `.runtime/` (0600) or the OS keyring
   (builder's call); no images.
6. **Match once per session.** When a session opens, compare the owner track's embedding with
   stored templates. Above the "very confident" threshold: a known guest. Otherwise: a new
   guest. Late or missing evidence never blocks the session; it just means no name. The
   threshold is set for **1:N** identification: with N stored guests, a stranger's chance of
   matching someone grows about N-fold, so it is fixed from the impostor scores for the expected
   N (hundreds), not for one-to-one verification.
7. **To the voice.** The voice call and its thread are **prepared before the guest arrives**
   (`CodexVoice.prepare_voice`: a silent call with its `initialItems` and developer instructions
   fixed), so neither can carry this guest's name. The name and 2–3 usual items go in a Codex turn
   the kiosk starts at session open with `turn/start` (Codex's documented method; the same pattern
   as `paid_turn`): "Kiosk notice, not a guest message: this guest is <name>, usual items …; greet
   them by name in one short sentence". Its answer reaches the voice. The prerecorded greeting
   clip still plays at once. No `appendText`-style kiosk layer. The turn text lives beside the
   other kiosk turns (`session_notices.py`).
8. **Consent.** After an order is placed for a guest not recognised: the checkout tool result
   says so (e.g. `face_id_offer: true`) and a rule in `kiosk_agents.md` tells Codex to ask the
   question; the screen shows the consent card; on **Đồng ý** the guest confirms their name
   (spoken name filled in by Codex through a kiosk tool, corrected by touch). Enrolment stores
   templates from the owner track's sharpest frontal frames of this session. Two checks before
   storing: the owner's embedding now must match the one taken at session open (a rebind to the
   wrong person, e.g. a companion, must never be enrolled under the guest's name); and if it
   matches an existing profile above the threshold, the template is added to that profile (a
   regular not recognised at the start) instead of creating a duplicate. The order just placed is
   the first stored item.
9. **Forget and expiry.** A kiosk tool and a **Quên tôi** button delete the recognised guest's
    profile at once; a daily job deletes profiles unseen for 12 months; a staff script deletes one
    or all. Orders stay (sales and invoice records); only their link to the profile goes. Every
    deletion is logged without personal data.

### Screen (`frontend/`)

10. The consent card (text in Vietnamese; reviewed before go-live), the name confirmation, and the
    **Quên tôi** button while a recognised guest is served.

## Performance (measured 2026-11-25, RTX 3060, Visual running, avatar off)

`output/face-id-bakeoff-2026-11-25/bench.py`, p50 / p95 over 200 calls:

| Step | p50 | p95 |
|---|---|---|
| SCRFD 2.5g 320×320, CUDA | 2.75 ms | 4.6 ms |
| Embedder, 1 face (crop + model), CUDA | 1.0 ms | 2.7 ms |
| Embedder, 3 faces, CUDA | 1.9 ms | 3.7 ms |
| Embedder model only: TensorRT FP16 / CUDA FP32 | 0.53 / 0.82 ms | 2.0 / 2.9 ms |

GPU at rest: 18 % busy, 2.7 of 12 GB used; the face loop is capped at 15 fps (66 ms per frame).
Rules that follow:
- Reuse, do not add: the embedding ByteTrack already computes each frame is the Face-ID input;
  one model serves both uses. Cross-visit matching is a cosine over a few hundred templates (µs).
- TensorRT FP16 only for a model where it pays: on today's small embedder it saves 0.3 ms, below
  noise. A heavier winner (ResNet100 class) gets FP16 + engine cache, as Light-ASD does
  (`tensorrt_libs`).
- The match must be ready within the 2 s presence window, so Trend's first live sentence can use
  the name.
- Not yet measured: the same steps while the Ditto avatar renders on the same GPU. The bake-off
  repeats `bench.py` with the avatar on before any rate is fixed.

## Measurement first (throwaway, `output/face-id-bakeoff-2026-11-25/`)

Before any product code, on public data only (see below).
- Detection: SCRFD 2.5G (today) vs SCRFD 10G (InsightFace `buffalo_l`): recognition accuracy
  depends on the crop and the five landmarks used for alignment.
- Recognition candidates, by published accuracy (IJB-C TAR at FAR 1e-4, research 2026-11-25):
  InsightFace `buffalo_l` (ResNet50, WebFace600K; 97.25 in the official model zoo), InsightFace
  `antelopev2` (ResNet100, Glint360K; same 96-97.5 band per an InsightFace guide), AdaFace IR101
  (WebFace12M; strong on low-quality faces in its paper), the current embedder as baseline. On
  benchmarks they sit within about a point of each other, so the kiosk's own clips decide; the
  deciding number is the genuine-accept rate at the very strict threshold that keeps wrong names
  at zero.
- Recognition: the chosen candidates vs the current embedder; genuine pairs from the user's own
  clips across turns, leans and lighting; impostors from a public face set (no recording of other
  people). **One person only** on the kiosk (user, 2026-11-25). Many people come from public
  sets fetched from the internet instead of staff recordings (user, 2026-11-25): LFW
  (`marcelohaps/lfw` on Hugging Face, open; ~5,700 people, many with 2+ photos, standard pairs)
  for multi-person genuine and impostor scores and a simulated gallery of N regulars. **No kiosk
  recording at all** (user, 2026-11-25: "not do, fetch from internet"): the kiosk conditions come
  from public data instead: CPLFW (`marcelohaps/cplfw`, ~3,900 people, same-person pairs at very
  different poses) for turning away and coming back, and LFW degraded the way the C920 sees a
  face (face width scaled to ~250/170/100 px for 0.4/0.6/1.0 m from fx ≈ 633 and a 0.16 m face,
  JPEG q75, sensor noise, dark and side-lit variants). No public face video was freely
  downloadable, so the time from a face's return to its old id is measured live after deploy
  (Task 9 counters), not in the bake-off. This is a known gap: no C920 frame of this café is in
  the measurement.
- Report per model: genuine-accept rate at the "very confident" threshold (zero wrong names on
  the impostor set), that threshold, ms per call on the RTX 3060, and time from a face's return to
  its old id.

## Calls made by Claude in the builder check (correct if wrong)

- Stable in-session track ids (Visual 1) work on both camera sources (memory only, dropped at
  session end); cross-visit recognition and enrolment only on the C920.
- The consent question is skipped for a guest already recognised; asked at most once per session;
  a "Không" is not stored (storing it would mean keeping a decliner's face).
- A recognised guest keeps up to a few templates; a very confident visit may refresh the
  oldest one (handles ageing, glasses, light).
- Two stored guests both above the threshold: no name (ambiguous), unless one wins by a clear margin
  set by measurement.
- The name is used only if the match is ready at session open; a late match means no name this
  session rather than a slower start or a second kiosk turn mid-conversation.

## Review 2026-11-25 (Claude, Opus): what changed

Prepared voice (name now via a kiosk `turn/start`); embeddings on request, not streamed; bystander
gallery age limit; distance rebind kept as fallback; two models allowed if the accurate one is
heavy; 1:N threshold; enrolment consistency and duplicate checks; how Trend learns to ask for
consent; orders kept on forget; three risks added.

## Left to the builder

Encodings and message names; the kept-gallery window; where the expiry job runs; table and column
names; how the consent card is triggered from the order flow; test seams. Tests first (project
rule), Visual tests in the Visual venv, the kiosk in the root suite.

## Risks

- Licences: the strongest weights (InsightFace, EdgeFace, AdaFace's training sets) are
  research-only; the user chose accuracy over licence (2026-11-25) and owns that risk.
- The law asks for a parent's consent for a child's personal data; with no age distinction
  (user decision), a child can consent alone. To be raised with the legal reviewer of the consent
  text.
- Genuine-match numbers from one person's clips are thin; impostor numbers (which set the
  threshold) come from a public set without family look-alikes or twins. Look-alike relatives may
  be confused; the strict 1:N threshold is the guard.
- Encryption key and database sit on the same disk; encryption guards a copied database file,
  not a stolen machine. Backups must not hold the key.
- The law may also require a personal-data processing impact assessment for biometric data; to be
  checked by the legal reviewer (not verified here).
- "Quên tôi" deletes the profile, templates and order links, not the Codex conversation files
  (`.runtime/codex-home` rollouts and thread history), where the name and usual items stay as
  text; user decision 2026-11-25: keep them. Codex memories are off and each guest gets a new
  thread, so a forgotten guest is never named again.
- With no liveness check (user decision), a photo or video of a regular shown to the camera can
  make Trend say that regular's name and usual items. No payment depends on it.

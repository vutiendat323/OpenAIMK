# Greeting that tells guests they can order by talking — design (2026-11-18)

## Intent
Guests do not know they can talk to Trend to order. The greeting played when a session opens
("Chào bạn, Trend có thể giúp bạn chọn món gì?") should say so (user request 2026-11-18).

## Decision (user)
New greeting, the question last so the guest answers after the clip ends:
"Trend xin chào bạn! Cứ nói với mình, mình sẽ giúp bạn gọi món nhé. Hôm nay bạn muốn uống gì
nhỉ?" (the kiosk's name added first, user 2026-11-18)
Only the greeting changes; goodbye, invite and the screen stay as they are.

## Constraint found
A prerecorded clip was capped at 450,000 PCM bytes (4.69 s at 48 kHz mono 16-bit):
`MAX_PCM_BYTES` in `scripts/prepare_voice_clips.py` and the 600,000 base64-character check in
`frontend/src/voiceAudio.ts` (browser fallback when the kiosk speaker is not connected). The
number dates from the initial commit with no recorded reason; the new greeting is about 7 s.

## Approaches
- Raise the cap to 10 s (960,000 PCM bytes, 1,280,000 base64 characters) in the script, the
  browser check and the test; keep the format checks. Chosen: the user asked why the cap exists
  at all; it guards nothing a 10 s clip would break.
- Split long clips into several browser packets: more code for the same result. Not chosen.
- Shorten the sentence to fit 4.7 s: drops part of the user's sentence. Not chosen.

## How
- `BOUNDARY_TEXT["greeting"]` = the new sentence; render it with the reader thread (`SPOKEN`),
  because the exact-repeat recipe paraphrases on Codex 0.169. All 24 usable voices, each checked
  against the text (`validate_capture`); `catalog.json` and clips copied to `trendcoffee/static/voice/`.
- Apply: frontend build (kiosk F5) and API restart, after checking which files changed since the
  last start (shared tree).

## Left to the builder
- The obsolete source recording `frontend/public/voice/greeting.wav` (old sentence) may stay
  unused or be removed; `docs/evals/consistent-kiosk-voice.md` gets a line on the new recipe.

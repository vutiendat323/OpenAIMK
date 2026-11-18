# Kiosk invite line for passers-by (2026-11-18)

Approved by the user on 2026-11-18 ("Duyệt").

## Intent

Draw people who stand 1.2–2.0 m from the kiosk closer: Trend says one prerecorded line,
**"Bạn ơi, ghé Trend chọn món yêu thích nhé!"** (the user's wording). It never opens a session;
a session still opens only under `presence_distance_m` (0.6 m) for `enter_seconds`.

## Goals, non-goals, anti-goals

- Goal: one short invite, in Trend's own voice, to a person facing the kiosk at 1.2–2.0 m.
- Non-goal: a conversation, a Codex thread or any order action for that person.
- Non-goal (for now): staff settings for the band or the cooldown; constants first.
- Anti-goal: nagging. A guest at a nearby table, staff walking past, or a companion waiting must
  not hear it again and again. Anti-goal: any change to how sessions open or stay.

## Approaches

1. **Prerecorded clip in Trend's voice (picked).** Same path as the greeting and goodbye clips
   (`BOUNDARY_TEXT`, `scripts/prepare_voice_clips.py`, `static/voice/<voice>/<kind>.wav`,
   `boundary_speech`, `_announce`). Same voice as Trend; no thread, no delay, no quota per passer-by.
2. A native Codex voice session per passer-by: a thread and seconds of connection per person,
   quota use, noise in the session list. Rejected.
3. Browser text-to-speech: a different voice, against the kiosk rule "one captured voice for
   greeting, conversation and farewell". Rejected.

## Design (as approved)

- Text: `BOUNDARY_TEXT["invite"] = "Bạn ơi, ghé Trend chọn món yêu thích nhé!"`.
- Clips: `invite.wav` for every voice through `scripts/prepare_voice_clips.py` (it checks the
  transcript against the text), into `frontend/public/voice/`, copied to `trendcoffee/static/voice/`
  without a frontend build.
- Trigger, in the API (`kiosk.py`), from the camera events the kiosk already receives:
  - a **face** track (not a body: a face means the person looks at the kiosk) whose distance is
    within **1.2–2.0 m** for **1 s**;
  - **no session** is active and nobody is in the 2-second wait to open one;
  - **each track is invited once**; the kiosk invites at most **once per 60 s**.
- Playback: through the kiosk speaker as the greeting is, in the kiosk's current voice. One log
  line per invite: `Kiosk invited track N at X m at HH:MM:SS`.
- Constants in code: 1.2 m, 2.0 m, 1 s, 60 s.
- Tests: the decision (band, dwell, once per track, cooldown, none during a session or an
  opening wait). Then render the clips and restart the API.

## Left to the builder

- Where the decision object lives and how it is fed (alongside `PresencePolicy`), as long as the
  presence policy's behaviour is unchanged.
- What to do when the speaker is not connected: skip the invite (do not queue it).
- Face distance at 2 m is about ±5 %: the band edges are approximate.

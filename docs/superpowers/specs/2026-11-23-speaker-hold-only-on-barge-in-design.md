# Speaker: hold Trend's audio only when the guest cut Trend off — 2026-11-23

Approved by the user 2026-11-23 ("(b′)"). Small change.

## Why

Live 16:28 (rollout `…16-28-14…`): four of Trend's replies were never heard ("Dạ, em ghi nhận mang
đi ạ." after "Mang đi", and after "Mua mang đi", "Matcha", "Có"); the guest repeated "Mang đi" 24 s
later. In all four the guest spoke after Trend had finished. Today every guest turn
(`thread/realtime/userTurn/started`) stops the server speaker *and* mutes the browser
(`voice_turn` role user → `player.interrupt()`); the browser unmutes only on `voice_turn` role
assistant (`assistantTurn/started`), which the native voice announces after a short reply has
already played. 16 such losses in the 13:39-16:17 run.

Measured (`output/barge-in-speaker-2026-11-23/`): when the guest does cut Trend off, Codex keeps
sending the cut sentence for 1-3 s in 3 of 5 trials, often under the same turn id as its next
reply. So the hold is needed then, and only then.

## Design

- Guest turn while Trend is audible or its reply is still streaming (`playing`, audible audio
  queued, or a reply with words not yet done — today's `not early_resume`): unchanged — the
  server speaker is suspended and the browser mutes until Trend's next turn.
- Guest turn while Trend is silent: only drop what is queued (server `SpeakerTrack.flush()`,
  browser `player.stop()`); nothing is suspended or muted, so the next reply plays at once.
- Kiosk stops of a bad reply (`stop_unbacked_result`, `stop_wrong_card`): unchanged, they hold.
- The `voice_turn` event gains `hold: bool`; the browser holds when `hold` is not `false`
  (an older server keeps today's behaviour).

## Approaches

- (a) never hold, rely on Codex's own interruption: rejected by measurement (cut sentence
  continues 1-3 s in 3/5 barge-ins).
- (b′) hold only on a real cut-off: chosen.
- (b) keep holding, resume on first words: does not reach the browser mute, and the first
  words arrive as audio before any transcript.

## Verification

Server tests (`tests/test_speaker.py`, kiosk event tests), a frontend unit test for the
`voice_turn` decision, root suite, `npm test`/typecheck/lint/format/build; live: no
"reply audio arrived … while the speaker was stopped" after guest turns that cut nothing.

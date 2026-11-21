# Warm Codex's prompt cache while the guest's voice connects — design (2026-11-21)

Approved by the user 2026-11-21 (approach A). Small change; short design.

## Intent

The guest's first answer is slow because Codex's first model call on a new guest thread reads
the instructions and menu (~12.8k input tokens) with nothing cached. Later calls on the same
thread cache ~95%. Run one throwaway Codex turn on the guest's thread while the voice connects
and the greeting plays, so the guest's first request finds the cache warm.

Evidence (`output/codex-warm-cache-2026-11-21/README.md`, 6 pairs, same first question):
Codex turn start -> final answer median 4.7 s cold vs 3.5 s warm; by the guest call's own cache
state 4.3 vs 3.85 s. Expected gain 0.5–1.2 s on the first answer only. Cache is per thread
(first calls on new threads cached 0 tokens in 13 of 14 threads), so the warm-up must run on the
guest's own thread.

## Goals, non-goals, anti-goals

- Goal: a warm cache before the guest's first request, with no delay added to the greeting.
- Non-goals: later turns (already warm); reasoning effort; reviving idle voice preparation
  (`CodexVoice.prepare_voice` has no caller since the initial commit — a separate topic).
- Anti-goals: the guest hears anything from the warm-up; the warm-up delays or blocks the
  guest's first request; the kiosk's safety layers mistake the warm-up for the guest's request.

## Approaches

- **A (chosen):** right after `InteractionHost` creates a new guest thread (`kiosk.py`, the
  `created` branch before `start_filtered_voice`), start one warm-up turn in the background and
  do not wait for it. It overlaps the voice handshake (2.6–7 s) and the greeting (6–9 s); the
  warm-up takes 2.0–3.8 s.
- B: warm the prepared call before a guest arrives — rejected: preparation is not wired, and a
  prepared call renews every 60 s, so an idle kiosk would pay ~12.6k tokens a minute.
- C: wait for the warm-up before starting the voice — rejected: can delay the greeting.

## Design

- Only for a newly created thread; a reconnect that resumes the guest's thread does not warm.
- Warm-up text (from the probe): tells Codex no guest request exists yet, to call no tool and
  reply exactly "OK".
- The kiosk ignores the warm-up's events: its `turn/started` does not set `codex_turn_at` (so a
  later promise is not treated as delegated), and its final "OK" is not treated as an unheard
  answer (`relay_unheard`), nor as a tool result for `ClaimGuard`.
- Failure-safe: an error or a slow warm-up is logged and dropped; the session continues as today.
- Logged per session (when, never what): warm-up started, finished in N s or failed.

## Risks to check first (spike before the plan's code)

1. The warm-up is still running when the realtime voice starts: does the voice say "OK" or
   anything else?
2. The guest's request is delegated while the warm-up still runs: is it queued, rejected or
   merged by the app-server, and how long does the guest wait?

If either makes the guest hear something or lose a request, stop and bring it back to the user.

## Left to the builder

How the warm-up's events are told apart (turn id from the `turn/start` response, or ordering);
the test layout; the log wording.

## Outcome (2026-11-21): abandoned

The spike gate failed (`output/codex-warm-cache-2026-11-21/README.md`, section "Spike"): a warm-up
answer that reaches a live voice makes it speak before the guest (4/4: "Dạ, em nghe rồi ạ, để em
kiểm tra ngay nhé.") and left the guest's next request undelegated (2/2). Warming before the voice
starts (approach C) is safe but delays the greeting about as much as it saves. The user chose to drop
the warm-up; no product code was written.

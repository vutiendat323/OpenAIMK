# Stage 0 (offline decision) — separate, then select — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Decide offline, on the kiosk's own capture, whether "blind separation + picking the guest's stream" beats today's overlap handling enough to build Stage 1, and with which separator, windowing, overlap detector and selector.

**Architecture:** A throwaway evaluation harness in the git-ignored `output/separate-select-2026-11-14/`. It reuses the 2026-11-13 harness data (`output/falcon-eval-2026-11-13/data2/`: 12 staff utterances with 25 fps mouth crops) and its mixing and scoring. TIGER separates every mix on rolling windows; streams are stitched across windows; a per-packet overlap detector and several selectors pick the guest's stream; the picked audio replaces the mix only on detected overlap (design C); PhoWhisper scores what Trend would understand. No kiosk code changes.

**Tech Stack:** Python 3.12 in `Visual/.venv` (torch 2.14, numpy, librosa, transformers, nemo, opencv, onnxruntime, pytest); TIGER (`JusperLee/TIGER` code MIT, `JusperLee/TIGER-speech` weights Apache-2.0, cloned at `output/separate-select-2026-11-14/tiger-src`); the kiosk's own `TseSeparator` (BSRNN), `TitaNetEmbedder`, Visual's `SyncNet` adapter and `trendcoffee/vad.py`; PhoWhisper-large (local cache).

**Spec:** `docs/superpowers/specs/2026-11-14-separate-then-select-design.md` (section "Stage 0").

## Global Constraints

- No change to kiosk code or services. Everything runs from `output/separate-select-2026-11-14/` with `Visual/.venv/bin/python -I`.
- No recording of people; material = the 2026-11-11 captures (`.runtime/asd-capture/`), kiosk TTS clips, `~/.cache/openjarvis-test-assets/sample.wav`.
- Third-party code (TIGER) is run by the user with `!` when auto mode refuses it; the assistant runs its own scripts (cues, selection, scoring).
- pyannote PixIT is gated (HTTP 403 on 2026-11-14): it is evaluated only if the user accepts its conditions on Hugging Face; otherwise Stage 0 decides with TIGER.
- Go / no-go limits, copied from the spec: best configuration `ok` ≥ BSRNN `ok` + 10 points on the same cases; wrong-stream rate ≤ 5 % of overlap cases (abstaining allowed); false overlap on solo speech ≤ 2 % of speech packets; added delay during overlap ≤ 0.6 s.
- Delay of a configuration = hop H + look-ahead L + median call time on the RTX 3060 with the kiosk running.
- Results are numbers and transcripts only; generated audio stays in the git-ignored folder.

## Review Focus

- A mix where one stream is silent most of the time (the other voice pauses): the overlap detector must not fire there, and the selector must not pick the near-silent stream.
- A "same" case (the other voice is the guest's own voice): voiceprint scores tie; the selector must abstain or follow the lips, never flip between streams every hop.
- Stream permutation flips between consecutive windows: stitched streams must stay with one talker (checked by correlation with the known target and other voice).
- Solo speech with café noise or a background video (`5_speaking_video`): no false overlap, so the audio passes unchanged.
- A window where the mouth crops are stale or the face is missing: the mouth and SyncNet cues return "no score", not 0, and the selector falls back to the voice cue or abstains.

---

### Task 1: Cue data per utterance (mouth opening, colour views) and complete baselines

**Files:**
- Create: `output/separate-select-2026-11-14/prepare3.py`
- Create: `output/separate-select-2026-11-14/baselines.py`

**Interfaces:**
- Consumes: `output/falcon-eval-2026-11-13/data2/u*.npz` (`audio` int16, `mouth` uint8 (N,96,96) at 25 fps, `t_start`, `lead`), `utterances.json`; `separate.py` helpers `active_rms`, `run_bsrnn`, `write`; `separate2.py` mixing (`looped`, other-voice sources).
- Produces: `data3/u*.npz` adding `opening` float32 (N,) — MediaPipe inner-lip opening (13/14 over 78/308) per 25 fps frame, NaN when no face — and `views` uint8 (N,224,224,3) colour face views at 25 fps (nearest view within 80 ms, as `prepare2.py`); `data3/solo.npz` with the captures' solo-speech stretches (VAD speech, lips moving, no mix) for false-overlap counting; `data3/mixes/<case>__{clean,other,mix,bsrnn}.wav` for all 72 cases (12 utterances × tts/human/same × 0/+6 dB) with the same mixing as `separate2.py`.

- [ ] **Step 1:** Write `prepare3.py` reusing `prepare2.py`'s capture reading and landmark model; save `opening` and `views` per utterance and `solo.npz` (all solo speech stretches ≥ 1.5 s from the three captures, audio + views + opening).
- [ ] **Step 2:** Run `Visual/.venv/bin/python -I output/separate-select-2026-11-14/prepare3.py`; expected: 12 utterance files whose `views`/`opening` lengths equal their `mouth` length, and a solo set ≥ 100 s.
- [ ] **Step 3:** Write `baselines.py`: the 72 mixes and today's BSRNN outputs (the kiosk's `TseSeparator`, as `separate2.py`); no third-party code.
- [ ] **Step 4:** Run it; expected: 72 × 4 wav files and a `baselines.json` with BSRNN call times.

### Task 2: Stitching, overlap detection and selection logic (pure functions, tested)

**Files:**
- Create: `output/separate-select-2026-11-14/stage0lib.py`
- Test: `output/separate-select-2026-11-14/test_stage0lib.py`

**Interfaces:**
- Produces:
  - `stitch(prev: np.ndarray | None, new: np.ndarray, overlap: int) -> np.ndarray` — `prev` (S, T_prev) stitched so far, `new` (S, W) one window's streams; returns `new` reordered so each stream best correlates with `prev` over the `overlap` samples they share (all permutations of S ≤ 3).
  - `overlap_mask(streams: np.ndarray, sr: int = 16000, packet: int = 1280, rel_db: float = -10.0, floor_dbfs: float = -45.0) -> np.ndarray[bool]` — per 80 ms packet: True when at least two streams are above `floor_dbfs` and the second loudest is within `rel_db` of the loudest.
  - `envelope_corr(stream: np.ndarray, opening: np.ndarray, fps: int = 25) -> float | None` — Pearson correlation of the stream's 25 fps RMS envelope with the mouth-opening activity over the same frames; None when < 70 % of frames have a face.
  - `select(scores: dict[str, np.ndarray | None], weights: dict[str, float], margin: float, previous: int | None) -> int | None` — per decision: z-free weighted sum of the available cues per stream; returns the best stream, `previous` unless another stream beats it by `margin`, or None (abstain) when the best two are within `margin` and `previous` is None.
  - `wrong_stream(picked: np.ndarray, target: np.ndarray, other: np.ndarray) -> bool` — True when |corr(picked, other)| > |corr(picked, target)|.

- [ ] **Step 1: Write the failing tests**

```python
def test_stitch_undoes_a_permutation_flip():
    a, b = sine(220), sine(330)
    prev = np.stack([a[:32000], b[:32000]])
    new = np.stack([b[16000:48000], a[16000:48000]])  # same talkers, swapped
    out = stitch(prev, new, overlap=16000)
    assert np.allclose(out[0], a[16000:48000]) and np.allclose(out[1], b[16000:48000])

def test_overlap_mask_ignores_a_near_silent_second_stream():
    loud, quiet = speechlike(-20), speechlike(-70)
    assert not overlap_mask(np.stack([loud, quiet])).any()
    assert overlap_mask(np.stack([loud, speechlike(-24)])).all()

def test_envelope_corr_is_none_without_enough_face():
    opening = np.full(50, np.nan); opening[:10] = 0.2
    assert envelope_corr(speechlike(-20, n=32000), opening) is None

def test_select_abstains_on_a_tie_and_keeps_its_choice_on_small_changes():
    assert select({"voice": np.array([0.50, 0.49])}, {"voice": 1.0}, margin=0.05, previous=None) is None
    assert select({"voice": np.array([0.48, 0.52])}, {"voice": 1.0}, margin=0.05, previous=0) == 0
    assert select({"voice": np.array([0.30, 0.60])}, {"voice": 1.0}, margin=0.05, previous=0) == 1

def test_select_uses_the_cues_that_exist():
    assert select({"voice": None, "mouth": np.array([0.1, 0.7])}, {"voice": 1.0, "mouth": 1.0},
                  margin=0.05, previous=None) == 1

def test_wrong_stream_compares_with_both_sources():
    t, o = sine(220), sine(330)
    assert wrong_stream(o + 0.1 * t, t, o) and not wrong_stream(t + 0.1 * o, t, o)
```

- [ ] **Step 2:** Run `Visual/.venv/bin/python -m pytest -q output/separate-select-2026-11-14/test_stage0lib.py`; expected: fail on import.
- [ ] **Step 3:** Implement the five functions in `stage0lib.py` (numpy only).
- [ ] **Step 4:** Rerun; expected: 6 passed.

### Task 3: TIGER separation on rolling windows (run by the user)

**Files:**
- Create: `output/separate-select-2026-11-14/separate_tiger.py`

**Interfaces:**
- Consumes: `data3/mixes/*__mix.wav`, `data3/solo.npz`, `stage0lib.stitch`, TIGER via `look2hear.models.TIGER.from_pretrained("JusperLee/TIGER-speech")` from `tiger-src` (input (1,1,T) float32, output (1,2,T)).
- Produces: per configuration `cfg` and case: `data3/tiger/<cfg>/<case>__s0.wav`, `__s1.wav` (stitched streams, live-style: each hop keeps the H samples ending L before the window end), the same for solo stretches, and `data3/tiger/timings.json` (median/p90 call ms per configuration, GPU name).
- Configurations: `w2_h024_l012` (W 2.0 s, H 0.24 s, L 0.12 s), `w2_h048_l024`, `w4_h048_l024`.

- [ ] **Step 1:** Write `separate_tiger.py` (rolling windows as `separate.py`'s `run_falcon`, with `stitch` across consecutive windows on the shared W − H samples).
- [ ] **Step 2:** Ask the user to run `! cd /home/metek/Projects/OpenAIMK && Visual/.venv/bin/python -I output/separate-select-2026-11-14/separate_tiger.py`; expected: 3 configurations × (72 cases + solo stretches) × 2 streams and `timings.json`.

### Task 4: Cues, overlap detection and selection per configuration

**Files:**
- Create: `output/separate-select-2026-11-14/select_streams.py`

**Interfaces:**
- Consumes: Task 1 data, Task 3 streams, `stage0lib` functions, the kiosk's `TitaNetEmbedder` (guest voiceprint = the staff member's other utterances, 3 s; Trend voiceprint = the kiosk TTS voice clips), Visual's `SyncNet` adapter (`.runtime/models/syncnet_v2.model`, `offset_frames=-1`, 1.52 s windows of `views`).
- Produces: `data3/selected/<cfg>/<policy>/<case>.wav` — the audio Trend would get: the mix outside detected overlap; during overlap the picked stream, or on abstain the mix when the guest's mouth moves, else silence (today's fallback); and `data3/selected/decisions.json` with, per case and decision, the cue scores, pick, abstain and wrong-stream flag; and `false_overlap.json` (share of solo speech packets flagged).
- Policies: `voice`, `mouth`, `voice+mouth`, `syncnet`, `voice+mouth+syncnet`; decision every hop H on the newest 1.0 s (voice, mouth) or 1.52 s (SyncNet); margin and weights picked on the `tts` cases and then held fixed for `human` and `same`.

- [ ] **Step 1:** Write `select_streams.py`.
- [ ] **Step 2:** Run `Visual/.venv/bin/python -I output/separate-select-2026-11-14/select_streams.py`; expected: 3 × 5 × 72 outputs, `decisions.json`, `false_overlap.json`.

### Task 5: Score, decide and record

**Files:**
- Create: `output/separate-select-2026-11-14/score3.py`
- Modify: `docs/research/av-tse-deep-dive-2026-11-14.md` (append "Stage 0 result")
- Modify: `docs/PROGRESS.md` (append an entry)

**Interfaces:**
- Consumes: `output/falcon-eval-2026-11-13/score2.py` scoring (`ok`, `cer`, `kept`, `leak`, PhoWhisper-large), Task 1 baselines, Task 3 timings, Task 4 outputs and decisions; the 34 existing Falcon-Big outputs in `output/falcon-eval-2026-11-13/data2/out/` for reference.
- Produces: `data3/score.json` and a printed table per configuration × policy: `ok`, CER, kept, leak, wrong-stream rate, abstain rate, false overlap, delay; and the go/no-go verdict against the four limits.

- [ ] **Step 1:** Write `score3.py` (reuses `score2.py`'s functions by import; adds wrong-stream, abstain, false overlap and delay).
- [ ] **Step 2:** Run it; expected: the table and a verdict line "GO: <cfg>/<policy>" or "NO-GO: <which limits failed>".
- [ ] **Step 3:** Append the result (table, verdict, limits of the evidence) to the research note and a `docs/PROGRESS.md` entry.
- [ ] **Step 4:** Commit only those two docs (plus this plan and the spec if not yet committed), building the index without the other session's hunks of `docs/PROGRESS.md`.

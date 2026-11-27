# Target-speaker VAD options for the voice gate — 2026-11-20

Question: which existing personal VAD (pVAD), target-speaker VAD (TS-VAD) or audio-visual TS-VAD
models could the kiosk voice gate (`trendcoffee/voice_gate.py`, `trendcoffee/gate_session.py`) use
now, and how would each compare with the hand-written gate? Research only: nothing was installed,
downloaded or run. Sources are primary (papers, official repos, model cards, plugin source). GitHub
and Hugging Face figures were read on 2026-11-20 via `gh api` and the Hub API. Numbered links are at
the end. **[unverified]** marks claims taken from a secondary listing or that could not be opened.

## 1. Summary

**No candidate can replace the gate now, and none is ready to drop in.** Two or three are worth
an offline trial as one extra per-packet signal next to (or in place of) the TitaNet score:

- **No streaming candidate with weights takes a face.** The audio-visual systems are offline
  diarizers, have no licence or have no weights (MISP 2022 baseline, MIMO-TSVAD, 3D-Speaker
  multimodal). Light-ASD stays the only visual signal. A pVAD can only stand in for the
  voice-score part of the rules.
- **Adoption is thin.** Every streaming pVAD with released weights is a 2025–2026 project with
  tens of stars or likes. Their results come from the authors' own synthetic or dev sets. None
  compares with Silero VAD (10.7k stars [33]) or pyannote (10.8k stars [34], 409 M downloads of
  segmentation-3.0 [24]). Adoption figures in this document were read with `gh api` and the Hub API
  on 2026-11-20 from the cited repositories.
- **Worth a trial (ranked):**
  1. **FireRedChat pVAD** [8][9][10]: Apache-2.0, 3.9 MB ONNX on CPU, one decision per 10 ms.
     It enrols from the guest's first utterance (capped at 5 s) with SpeechBrain ECAPA. It is the
     only pVAD with released weights that has a measured barge-in result: false barge-ins 10.2 %
     against 33.4 % for a LiveKit pipeline with Silero, with 170 ms against 140 ms time to 90 %
     barge-in. That result is a whole-system comparison on a synthetic noise-plus-second-speaker
     set, not on echo.
  2. **nomo-pvad (Tuya)** [11]: Apache-2.0, 18.16 M parameters, one probability per 160 ms (two
     gate packets), ERes2NetV2 enrolment. The card recommends ≥10 s of enrolment and publishes
     no accuracy figures. The linked technical report returned 404.
  3. **`personal_vad` (wq2012)** [3][4] as a reference recipe rather than a model: an Apache-2.0
     reproduction of Personal VAD 1.0/2.0 with 13 streaming TFLite checkpoints. They are trained
     on only 98 MLS speakers with a non-neural speaker embedding, and the best noisy-condition
     mAP is 0.72.
- **What a pVAD could fix:** the short barge-in loss. A pVAD scores every 10–160 ms frame against
  an enrolment, so it removes the 12-packet (≈1 s) voice-score window. That gain is untested on
  0.3–1 s phrases.
- **What it would not fix:**
  - **Echo:** no candidate is shown to block the kiosk's residual echo. Two published echo
    figures exist, both on synthetic echo:
    - A proprietary 8 kHz pVAD flags only 56.7 % of agent-echo utterances [12].
    - fclearner's non-commercial checkpoint leaves 4.9 % of TTS-echo frames active after its
      state machine, with 5 false activations (dev set only) [36].
  - **Late onsets under music:** there is no evidence either way.
  - **Overlap:** a VAD does not separate, so MossFormer2 stays.

## 2. Candidates

### 2a. Streaming pVAD with released weights

| Candidate | Decides / inputs / enrolment | Weights, licence | Streaming, frame, compute | Reported results (data) | Adoption (2026-11-20) | Fit for the kiosk |
|---|---|---|---|---|---|---|
| **FireRedChat pVAD** (Xiaohongshu, 2025) | P(primary speaker speaking) per 10 ms. Audio only. Mel → causal conv → concat ECAPA embedding → GRU [9 §2.2.1]. Embedding set once by `update_speaker` from the first user utterance, up to 80 000 samples (5 s; the code comment says "1 second"); zero vector before that [10] | `pvad.onnx` 3.94 MB + SpeechBrain `spkrec-ecapa-voxceleb`, Apache-2.0 [8] | 160-sample (10 ms) call with mel/GRU state, `CPUExecutionProvider` [10]. Per-call cost not reported | Trained on 2000 h of clean zh+en, mixed with one interferer or noise at 0–30 dB SNR [9]. Test: 1000 utterances per language, noise at 5 dB, second speaker at 20 dB near the utterance end. False barge-in 10.2 % vs LiveKit 33.4 % vs Ten 78.1 %; T90 170 / 140 / 90 ms [9 Table 2] | FireRedChat repo 606★, last push 2025-09-28 [35]; plugin 24★, 2025-09-16 [10]; HF 23 likes [8] (the download counter shows 0 for this ONNX repo, which is no evidence of use) | Best match to the barge-in use. Behaviour before enrolment is unspecified. One-shot enrolment from the first utterance can capture a companion's or Trend's voice. No echo or music test |
| **nomo-pvad** (Tuya, 2026) | P(target) per 160 ms chunk. Audio only. ERes2NetV2 trunk + FiLM + causal conv [11]. Enrolment: 192-d ERes2NetV2 vector, "enroll (≥10s)"; worse under 1 s [11] | `nomo_pvad.pt` (36.6 MB FP16) bundled, Apache-2.0. The enrolment model downloads from ModelScope at first run [11] | 2560-sample chunks, CPU or CUDA; 18.16 M parameters. Latency and real-time factor are in a technical report that returned 404 | None in the card. It suggests a 0.7–0.85 threshold for gating [11] | HF 1 like; created 2026-08-19, updated 2026-09-10 | 160 ms fits the 80 ms packet clock (one value per two packets). The ≥10 s enrolment is far above what the gate collects (§3). Accuracy unknown |
| **`personal_vad`** (wq2012; the profile names Quan Wang, Google, which matches a co-author of [1][2]; the README says "not an officially supported Google product") | 3 classes per frame (target / non-speech / other speaker). PVAD 1.0 LSTM variants and a PVAD 2.0 causal Conformer with FiLM, 30 ms output frames [3]. Enrolment: its own 256-d LDA/WCCN/PCA embedding of log-Mel statistics [3] | 13 checkpoints on HF (safetensors, Keras, stateful FP32/INT8 TFLite), Apache-2.0 [3][4] | Stateful TFLite `stream_step`. PVAD 2.0 E3 model 1.09 M parameters, 1.37 MB INT8 [3] | Trained on 98 MLS speakers / 1,159 utterances. E3: clean concat mAP 0.883, multistyle (noise and reverb) 0.722. Speaker embedding ROC-AUC 0.945 on unseen speakers [3] | 9★, created 2026-10-04, 8 commits; top HF model 221 downloads | A clean, testable implementation, but too little training data for café use as shipped. Retraining is possible (§4) |
| **Personal-vad-2.0 pilot4k** (fclearner) | 3 classes per frame. PVAD 2.0 Conformer, 435,843 parameters, CAM++ 192-d enrolment from two clips [5][6] | `best_inference.pt` 1.8 MB. Code Apache-2.0, but the training noise is WHAM! (CC BY-NC 4.0): "research/evaluation" only [6] | Causal streaming adapter, 30 ms frames (factor-3 subsampled stack) [5] | Dev only (test speakers never evaluated): target F1 0.863. FSM median detection 90 ms, P95 393 ms. **Near-field non-target active 33.42 %** (product goal ≤2 %); high-noise non-speech active 15.45 % [6]. Synthetic TTS-echo slice after the FSM: 4.9 % of 2,260 echo frames active, 5 false activations; at raw threshold 0.5, false-interruption rate 0.25 [36] | 19★, 4 forks, last push 2026-08-26 | The only open checkpoint trained with **assistant TTS playback as a non-target class** [6]. Not usable commercially, and its own card says it fails near-field rejection |
| **personalVAD** (pirxus, BUT thesis) | PVAD 1.0 (ET/ST/SET), 3 classes. d-, x- or i-vector enrolment [7] | Trained models in an ~800 MB bundle on BUT Nextcloud. GPL-3.0 [7] | LSTM, frame-level; no streaming figures | LibriSpeech, clean and augmented; results in the repo's `doc/` [7] | 93★, 17 forks, last push 2022-09-22 | Old, LibriSpeech-only, GPL |
| **telenow pVAD v1/v2** | 3 classes per 10 ms: silence / caller / other (bystander, TV, **agent echo**). 192-d WeSpeaker ECAPA enrolment of 1.5–3 s [12] | ONNX + PyTorch. **Proprietary licence**, 8 kHz telephony [12] | One 10 ms frame per call with state; 171 k parameters [12] | v2, synthetic held-out: flags 56.7 % of agent-echo utterances, 7.5 % of same-gender near-field speakers; drops ≤1.2 % of caller utterances. Real calls: not better than v1 [12] | HF ~19–25 downloads, 2 likes | Not usable (licence, 8 kHz). Cited because it is the only pVAD with a published echo figure |

### 2b. Methods without usable weights, and diarization or audio-visual systems

| Candidate | What / inputs | Weights, licence | Streaming | Reported results | Adoption | Fit |
|---|---|---|---|---|---|---|
| Personal VAD (Google, Odyssey 2020) [1] | 3 classes per frame, conditioned on a d-vector or a verification score | None released | Yes (on-device) | "only 130K parameters", beats separate VAD + speaker verification [1] | Foundational paper | Defines the task; no model |
| Personal VAD 2.0 (Google, Interspeech 2022) [2] | Conformer with FiLM / speaker pre-net; enrolled and enrollment-less in one model | None released | Yes | E5: 1.0 MB, 9.58 MFLOPs; enrolled WER 12.4 / 32.7 on internal sets [2 Table 2] | Reproduced by [3][5] | Recipe only |
| HyWA (2025–26) [13] | Hypernetwork that turns an existing VAD (FSMN, MarbleNet) into a pVAD; aimed at full-duplex barge-in | No code or weights; abstract under CC BY-NC-ND | Not in the abstract | False-interruption detections 88.9 % → 9.9 % in a barge-in pipeline (synthetic and real-user data) [13] | Preprint | Closest problem statement; nothing to run |
| EEND-SAA (2025) [14] | "Main speaker" VAD without enrolment | No code link | "streaming-compatible", causal masking [14] | Main-speaker DER 6.63 → 3.61 % on LibriSpeech mixtures [14] | Preprint | Interesting (no enrolment); nothing to run |
| ASE-PVAD (ICASSP 2026) [15] | pVAD with short (wake-word-length) enrolment | Anonymous code link, no weights | Not in the abstract | No numbers in the abstract | — | Targets the short-enrolment gap |
| DN-APC TS-VAD (Aalborg/Oticon, 2025) [16] | Self-supervised pretraining for noise robustness; FiLM best | No code link in the abstract | "causal" pretraining | ≈2 % gain in noise [16] | — | Nothing to run |
| Kumar et al. (Apple, Interspeech 2024) [17] | Benchmark of pVAD fusion variants, including detection latency | — | — | Abstract level only | — | Useful metrics for §4 |
| TS-VAD (STC, CHiME-6) [18] | Multi-speaker activity from MFCC + per-speaker i-vectors | Kaldi model m12 [19] **[unverified, not opened]** | No (offline diarization) | >30 % absolute DER gain over an x-vector baseline on CHiME-6 [18] | Widely cited lineage | Offline, multi-speaker |
| Online TS-VAD / OTS-VAD (DKU) [20] | Online TS-VAD with self-generated speaker embeddings | No code found | Online, block-wise | Beats offline clustering on DIHARD III and AliMeeting (abstract) | — | No weights |
| AED-TSVAD [21] | WavLM-based TS-VAD for diarization | Google Drive checkpoints; no licence file | Offline | AMI, AISHELL-4, AliMeeting, CHiME-6, DIHARD, VoxConverse, NOTSOFAR-1 [21] | 36★, last push 2025-09-22 | Offline, heavy (WavLM) |
| Chunk-level TS-VAD (NTT, ICASSP 2026) [22] | TS-VAD with chunk-level speaker queries | "weights … not publicly released" [22] | — | — | 2★ | Nothing to run |
| NeMo Streaming Sortformer v2.1 [23] | 4-speaker activity per 80 ms; **no enrolment** | NVIDIA Open Model License | 1.04 s latency config; RTF 0.093 on an RTX 6000 Ada [23] | CALLHOME 2-speaker DER 6.65 % at 1.04 s [23] | NeMo 18.8k★ [37] | Already removed here: 323 drops on the shared 3060 outrank the vendor RTF |
| pyannote segmentation-3.0 / DiariZen / 3D-Speaker audio pipeline [24][25][32] | Speaker-agnostic segmentation, diarization by clustering | MIT / MIT / Apache-2.0 | Windowed or offline | 3D-Speaker README: DER tables; "may not perform well" under 30 s of audio [25] | 10.8k★ [34] / 572★ [32] / 3.2k★ [25] | No enrolment conditioning |
| FunASR SOND [26] | Speaker-overlap-aware diarization with speaker profiles (code in `funasr/models/sond`) | ModelScope weights **[unverified]** | Offline | — | FunASR 21k★ [26] | Offline |
| WeSpeaker, SpeechBrain, ESPnet, NeMo | No TS-VAD or pVAD files found (filename search of full trees; non-exhaustive) | — | — | — | — | — |
| MISP 2022 AVSD baseline [27] | Audio-visual diarization: 96×96 lip ROI + FBANK + i-vectors | Google Drive models; page says "All rights reserved" | No information | Winning system 8.82 % DER (Seq2Seq-TSVAD, AV) [29] **[unverified]** | 33★, last push 2023-06-26 | Offline, multi-channel far-field, unlicensed |
| MIMO-TSVAD (DKU, TASLP 2025) [28] | One framework for audio, video or audio-visual diarization, from an acoustic footprint or lip track | No code link | Not in the abstract | DER: VoxConverse 4.18 %, DIHARD-III 10.10 %, MISP 2022 8.15 % [28] | Journal paper; no repo found | Closest AV-TSVAD; nothing to run |
| 3D-Speaker multimodal diarization [25] | Audio + video (TalkNet visual encoder in the code) | Apache-2.0 | Offline | DER 5.3 % audio-only → 3.7 % multimodal on an internal video set [25] | 3.2k★, last push 2025-12-08 | Offline |
| Picovoice Eagle [30] | Streaming speaker recognition against enrolled profiles | Repo Apache-2.0; needs an AccessKey validated online against Picovoice licence servers, with account usage limits [30] | Real-time (vendor) | Vendor benchmark only | 59★ | Online licence check; a recogniser, not a VAD |

## 3. Comparison with the current gate, weakness by weakness

What the gate does today (source): `gate_session.py` scores the guest voice with TitaNet on the newest
1 s of a phrase (`EMBED_WINDOW_S`), only after `MIN_SCORE_PACKETS` = 12 speech packets, then every
4 packets. The guest voiceprint is usable after `VOICEPRINT_S` = 1.5 s of enrolled audio. Enrolment
stops at `ENROL_S` = 3.0 s. Enrolment audio is only "clear solo guest speech" (`may_enroll`:
speech, guest visible, nobody else, Trend silent, ASD ≥ 0.7, SyncNet ≥ 2.5).

| Weakness | Would a pVAD help? | Cost |
|---|---|---|
| **< 1 s barge-ins never get a voice score** | Plausibly yes: frame-level output (10 ms FireRed, 30 ms wq2012/fclearner, 160 ms nomo) needs no 12-packet window. No source reports accuracy on sub-second phrases. | The enrolment must come from the candidate's own encoder (ECAPA, ERes2NetV2, CAM++ or the LDA subspace), not from TitaNet. FireRed takes one shot of at most 5 s from the first utterance, which may hold a companion or Trend. nomo's recommended ≥10 s far exceeds the gate's 1.5–3 s of verified solo speech. The gate's existing `may_enroll` audio could feed the encoder instead (an integration choice, untested). |
| **Many interacting thresholds; silent-face veto bug** | Partly. A pVAD probability could replace `guest_voice`, `voice_lips`, `MIN_SCORE_PACKETS` and the awaiting-score path. The ASD, veto, hold and lead-in rules stay, because no pVAD sees the face. | Adds its own threshold and hysteresis (fclearner: 3 thresholds + frame counts [6]; nomo recommends hysteresis [11]). Fewer rules only if it really subsumes the voice score. |
| **Echo: Trend scores up to 0.435 against the guest voiceprint** | Unproven on real echo. FireRed's test has no echo. fclearner trains on TTS as non-target; on its synthetic dev echo slice 4.9 % of frames stay active after the FSM, with 5 false activations [36], while it admits 33 % near-field non-target activity [6]. telenow v2 flags only 56.7 % of echo even with echo in training [12]. None of these is residual AEC3 echo through a café speaker. | The structural options are not VADs. (a) Reference-based residual-echo suppression with Trend's PCM, already named as the next step in the 2026-11-11 design spec. (b) An idea, untested and not from any source: run a second pVAD instance conditioned on Trend's own enrolment to get a per-frame "Trend" probability. |
| **Late Silero onsets under music (74–95 % off, 16–26 % with RNNoise)** | Unknown. FireRed trains with noise at 0–30 dB and tests at 5 dB [9]. No candidate reports music or onset delay against labels (fclearner: dev median 90 ms detection [6]). | Would need its own onset trace. RNNoise or the mic chain may matter more than the VAD. |
| **Overlap (guest + companion)** | No. TS-VAD detects; it does not separate. The user's rule (separate, never ask to repeat) keeps MossFormer2. | A 3-class pVAD could at most help decide when to call the separator. |
| **Real time on the shared 3060 (Sortformer: 323 drops)** | FireRed runs on CPU ONNX with 10 ms steps (100 calls/s); nomo has 18 M parameters per 160 ms; wq2012 is TFLite on CPU. No candidate reports per-call time on comparable hardware. | Must be benchmarked with Visual and MossFormer2 loaded before any other test (§4). Parameter counts are not real-time evidence. |

**Integration cost of the shortlist** (from the cited code and cards; not tried):

- **FireRedChat pVAD:** the wrapper is a LiveKit Agents plugin [10]. The kiosk would call
  `pvad.onnx` directly: 160 samples plus three state tensors per call, so eight calls per gate
  packet. It also needs SpeechBrain ECAPA (PyTorch, torchaudio) for the enrolment embedding.
- **nomo-pvad:** a PyTorch wrapper [11]. Its requirements include `modelscope`, and it downloads
  the ERes2NetV2 enrolment model at first run, even when a precomputed vector is passed. Offline
  use needs a pre-cached model directory.
- **wq2012 `personal_vad`:** TensorFlow/Keras with TFLite [3]. That is a new runtime in a
  PyTorch/ONNX stack. Retraining on kiosk-like data is likely before any use.

All three would run inside `gate_session.py` (per packet, like `_voice_scores`) and add one
`Signals` field. The rule core keeps its structure.

**Explainability cost.** Today every packet leaves with a rule reason (`kept_voice`,
`silenced_echo`, …) and the inputs (ASD, VAD, guest/Trend cosine) in the log. A pVAD adds one
opaque probability per packet. If it enters `Signals` as a new field, decisions stay rule-based
and logged, but *why* the probability was high cannot be inspected. The counterfactual replay
(`scripts/voice_gate_counterfactual.py`) cannot score it on existing logs, because the logs hold no
audio.

## 4. What a fair trial would need

**Existing material.**

- `.runtime/asd-capture/` holds the 2026-11-11 single-staff C920 capture: 599 s of audio with
  colour face views and labelled phases (`speaking`, `silence`, `head_motion`, `silent_video`,
  `lip_other_voice`, `speaking_video`).
- `output/asr-eval-2026-11-14/clips/` holds the 60 labelled clips: synthetic TTS voices (`cove`,
  `ember`, `maple`), so they show no real-voice behaviour.
- `frontend/public/voice/*/greeting.wav` holds Trend's voices.
- `.runtime/voice-gate/` holds 30 decision logs: signals only, no audio.
- `output/falcon-eval-2026-11-13/` (present) has a precedent protocol that mixes the staff capture with
  other voices at 0 / +6 dB (`docs/research/tse-replacement-models-2026-11-13.md`).
- `scripts/voice_gate_replay.py` replays capture files that hold PCM + ASD + `playing`. It does not
  recompute TitaNet, so a fair baseline needs TitaNet scoring added to the replay.

**Steps, in order of cost:**

1. **Compute gate (no data needed).** Run each candidate on a synthetic 16 kHz stream in the
   perception venv while the kiosk's Visual and MossFormer2 are loaded. Record per-packet
   p50/p99 time and missed 80 ms deadlines. Drop any candidate that misses deadlines. This is the
   Sortformer lesson.
2. **Echo set (no person recorded).** Record Trend speaking through the real chain
   (speaker → Generalplus mic → Easy Effects → Chromium AEC3) with the shop's music on and nobody
   in front. The gate capture is opened per `GateSession` and `_record` writes every packet, so a
   staff-started voice session with `TREND_VOICE_GATE_CAPTURE=1` and nobody in front would record
   it. Because no guest is present, the capture-off rule is not broken. Enabling the setting and
   running it outside opening hours are user decisions. Metric: share of echo packets each method
   passes.
3. **Single-staff barge-in set.** One staff member, as in the 2026-11-11 capture. That capture
   needed the user's go, and so would this one (the user declined only a *two-person* capture). Short phrases of 0.3–1.2 s ("thôi", "xóa đi",
   "không", "đúng rồi") said over Trend's playback and in silence, with music on and off, at two
   distances. Labels come from the scripted phases.
4. **Other-voice set (synthetic).** Mix steps 2–3 with other speakers' audio at 0 / +6 dB, as in
   the Falcon evaluation. Public multi-speaker corpora serve for companions (language is not a
   criterion). Same-gender cases are needed: nomo and telenow both name them as the weak case.
   Synthetic mixes miss real companion acoustics; state that limit.
5. **Arms on identical audio:**
   - (a) current gate with TitaNet recomputed;
   - (b) gate with the pVAD probability replacing `guest_voice`, enrolled from the same
     `may_enroll` audio (1.5–3 s);
   - (c) pVAD alone with its own FSM.

   The cosine thresholds do not transfer to a probability. Fix each pVAD's threshold in advance
   (the card's default) or tune it on a held-out split, never on the scored set.
6. **Metrics, per 80 ms packet and per phrase:**
   - sub-second barge-ins kept;
   - echo packets passed;
   - other-voice packets passed;
   - onset delay against labels;
   - guest words lost;
   - enrolment seconds needed.

   Report detection latency as Kumar et al. [17] and FireRed (T90) [9] do.
7. **Only then a live shadow run.** Log the pVAD probability next to the existing signals without
   it deciding anything, so later replays can use it. No audio is stored, which fits the
   capture-off rule.

## 5. Open questions and unverified items

- Each candidate's accuracy on sub-second phrases is not reported anywhere.
- FireRed pVAD behaviour with a zero embedding (before `update_speaker`) is not documented.
- The 1 s comment vs the 80 000-sample (5 s) slice in the plugin is inconsistent [10].
- nomo-pvad's technical report (tuya.com/model/doc/pvad) returned 404, so its latency and
  accuracy are unknown.
- The licence of the SpeechBrain ECAPA weights bundled with FireRed was not checked beyond the
  repo's Apache-2.0 statement.
- Whether wq2012 checkpoints can take a neural 256-d embedding without retraining: the README
  says the engine "accepts any external 256-D … embedding", but the models were trained on its
  LDA subspace, so retraining is likely needed (my inference).
- **[unverified]**: the MISP 2022 winning DER (8.82 %) [29]; Kaldi TS-VAD model m12 [19]; FunASR
  SOND weights [26].
- arXiv items in §2b were read at abstract level only. "Not in the abstract" does not mean absent
  from the paper.
- HyWA has two titles across versions (v1–v3) [13]. The 88.9 % → 9.9 % figure is from the current
  abstract.
- The toolkit absence claims (WeSpeaker, SpeechBrain, ESPnet, NeMo) come from a filename search
  of full repository trees, not from reading docs.
- The only open echo figure (fclearner [36]) is on synthetic Qwen3-Omni TTS echo, dev set only.
  The kiosk's residual AEC3 echo level is still unmeasured (design spec 2026-11-11).
- Seen but not examined:
  - chenCFD/Personal_VAD (MIT, 4★, PVAD 1.0 ET with Resemblyzer);
  - arXiv:2312.16613 (self-supervised pVAD), whose linked repo `HolgerBovbjerg/SelfSupervisedPVAD`
    returned 404;
  - arXiv:2501.03612 (embedding-free TSE + pVAD);
  - SoulX-Duplug (a semantic full-duplex state module, listed in a curated list; not
    speaker-conditioned as far as seen);
  - Personal VAD with ultra-short reference (APSIPA 2025).

## References

1. Personal VAD, arXiv:1908.04284 — https://arxiv.org/abs/1908.04284
2. Personal VAD 2.0, arXiv:2204.03793 (Table 2 checked in the PDF) — https://arxiv.org/abs/2204.03793
3. wq2012/personal_vad — https://github.com/wq2012/personal_vad
4. wq2012 models on the Hub, e.g. https://huggingface.co/wq2012/personal-vad-v2-conformer-film-dvector-cos
5. fclearner/Personal-vad-2.0 — https://github.com/fclearner/Personal-vad-2.0
6. pilot4k checkpoint card — https://github.com/fclearner/Personal-vad-2.0/blob/main/checkpoints/pilot4k_speaker_aware_epoch38/README.md
7. pirxus/personalVAD — https://github.com/pirxus/personalVAD
8. FireRedChat-pvad model card — https://huggingface.co/FireRedTeam/FireRedChat-pvad
9. FireRedChat, arXiv:2509.06502 (§2.2.1, §3.1, Table 2) — https://arxiv.org/abs/2509.06502
10. FireRedChat pVAD LiveKit plugin, `vad.py` — https://github.com/fireredchat-submodules/livekit-plugins-fireredchat-pvad
11. TuyaNomo/nomo-pvad model card — https://huggingface.co/TuyaNomo/nomo-pvad
12. telenow-pvad-v2 model card — https://huggingface.co/telenow/telenow-pvad-v2
13. HyWA, arXiv:2510.12947 — https://arxiv.org/abs/2510.12947
14. EEND-SAA, arXiv:2509.11957 — https://arxiv.org/abs/2509.11957
15. ASE-PVAD, arXiv:2601.12769 — https://arxiv.org/abs/2601.12769
16. DN-APC TS-VAD, arXiv:2501.03184 — https://arxiv.org/abs/2501.03184
17. Kumar et al., arXiv:2406.09443 — https://arxiv.org/abs/2406.09443
18. TS-VAD, arXiv:2005.07272 — https://arxiv.org/abs/2005.07272
19. Kaldi CHiME-6 TS-VAD model m12 (listed in https://github.com/wq2012/awesome-personal-vad) — https://kaldi-asr.org/models/m12
20. Online TS-VAD, arXiv:2207.05920 and arXiv:2310.08696 — https://arxiv.org/abs/2310.08696
21. AED-TSVAD — https://github.com/Clovermax/AED-TSVAD
22. NTT chunk-level TS-VAD — https://github.com/nttcslab-sp/chunk-level_TS-VAD
23. NVIDIA Streaming Sortformer v2.1 — https://huggingface.co/nvidia/diar_streaming_sortformer_4spk-v2.1
24. pyannote segmentation-3.0 — https://huggingface.co/pyannote/segmentation-3.0
25. 3D-Speaker diarization recipe — https://github.com/modelscope/3D-Speaker/tree/main/egs/3dspeaker/speaker-diarization
26. FunASR (SOND under `funasr/models/sond`) — https://github.com/modelscope/FunASR
27. MISP 2022 track 1 software — https://mispchallenge.github.io/mispchallenge2022/task1_software.html
28. MIMO-TSVAD, arXiv:2401.08052 — https://arxiv.org/abs/2401.08052
29. WHU-Alibaba MISP 2022 system — https://mispchallenge.github.io/mispchallenge2022/papers/task1/Track1_WHU-ALIBABA.pdf
30. Picovoice Eagle — https://github.com/Picovoice/eagle
31. Awesome Personal VAD (index only) — https://github.com/wq2012/awesome-personal-vad
32. DiariZen — https://github.com/BUTSpeechFIT/DiariZen
33. Silero VAD — https://github.com/snakers4/silero-vad
34. pyannote-audio — https://github.com/pyannote/pyannote-audio
35. FireRedChat — https://github.com/FireRedTeam/FireRedChat
36. fclearner dev metrics, slices `tts_echo` / `tts_playback` — https://github.com/fclearner/Personal-vad-2.0/blob/main/metadata/DEV_METRICS.json
37. NVIDIA NeMo speech (repo now `NVIDIA-NeMo/Speech`) — https://github.com/NVIDIA-NeMo/Speech

## Result on the kiosk's own audio (2026-11-21)

Speed (2026-11-20, `output/pvad-bench-2026-11-20/result.json`): 7.5 ms per 80 ms packet on one
CPU core, 12.3 ms p99 with 16 of 20 cores busy; it fits.

Accuracy, on four staff and guest sessions recorded with `TREND_VOICE_GATE_CAPTURE=1` on
2026-11-21 (07:56, 08:32, 08:33, 08:35; 637 s of audio). The run follows the plugin's own code:
- 10 ms frames of int16 / 32767;
- an ECAPA embedding of the first 5 s of the guest's solo speech, L2-normalised.

There is no hand labelling. Speech packets (Silero) were grouped by the face signals in the
capture, which the gate also reads, so the gate's rates on the guest groups are biased upwards.
Script: `output/pvad-bench-2026-11-20/analyze_captures.py`; numbers in
`capture-analysis-2026-11-21.json`.

| Group (speech packets) | Packets | Gate kept | pVAD mean ≥ 0.5 | pVAD max ≥ 0.3 (most lenient) |
|---|---|---|---|---|
| Trend's echo, guest face still | 226 | 0 % | 20.8 % (false) | 41.2 % (false) |
| Guest alone, lips moving | 847 | 99.5 % | 47.1 % | 69.2 % |
| Guest over Trend (barge-in) | 460 | 73.3 % | 41.7 % | 67.0 % |

**Verdict: FireRedChat pVAD is not usable as it ships on this kiosk's audio.**
- It misses 30–53 % of the guest's own speech.
- It fires on 21–41 % of Trend's echo.
- The current gate keeps all echo out and passes more of the guest.

Possible reasons, not tested:
- It was trained on Chinese and English.
- The audio has already passed AEC3, Easy Effects AEC and RNNoise.
- The enrolment comes through the same chain.

Retraining would be the only route, and the spec rules that out.

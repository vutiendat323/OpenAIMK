# Target speaker extraction: replacement candidates — 2026-11-13

Which published target speaker extraction (TSE) models could replace the kiosk's WeSep BSRNN
checkpoint (`bsrnn_spk_emb_100`, non-causal, 8 s window, ~1.2 s added latency, trained on
Libri2Mix)? Two kinds of model were checked: causal or streaming audio-only TSE conditioned on
an enrolment clip, and audio-visual (AV) TSE conditioned on lip video. For each, the note records
latency, reported quality and its dataset, whether weights are public, the licences for code and
weights (commercial use is required), and fit with a far-field C920 mic, café noise, Vietnamese
speech and 15 fps colour face crops. Sources are papers, the authors' repositories, model cards
and LICENSE files only, read on 2026-11-13. No code was changed.

## Bottom line

- **Most direct swap: the causal siblings of the current checkpoint.** The REAL-TSE baseline
  release that contains `spk_emb_100` also ships `spk_emb_causal_100`, `tfmap_context_100` and
  `tfmap_context_causal_100`. The README releases the code and weights under Apache-2.0 [1].
  The models were scored on real far-field Mandarin/English conversations, including new café
  recordings (EVAL-2). On that real data the causal versions match or beat the non-causal
  ones: EVAL-2 TER is 0.751 (EMB causal) against 0.773 (EMB), and 0.742 for TFMAP causal [2].
- **Blockers for that swap.** All four models were trained only on fully overlapped
  Libri2Mix-100. The challenge paper calls them lower bounds: TER is about 0.7 on real data [2].
  Their algorithmic latency is not stated, and the README shows only whole-file inference [1].
  The EMB models need an ECAPA-TDNN embedding (WeSpeaker, CC BY 4.0 [3]); TitaNet embeddings
  will not fit.
- **Best quality lever: fine-tune a causal model on real data.** WeSep master has `causal=True`
  for its BSRNN and TF-GridNet separators [5]. The REAL-TSE paper says real-data adaptation
  always beat synthetic-only training, and the top three teams trained with real recordings [2].
  In the online track, most systems reported 20–100 ms latency, under a 100 ms cap that covers
  STFT and look-ahead [2]. That cap fits this kiosk's < 200 ms target.
- **Best AV option, offline only: ClearVoice `AV_MossFormer2_TSE_16K`.** Its code and weights
  are both labelled Apache-2.0 [18][21]. It needs lip video only, with no voice enrolment. Its
  training data includes noise (FSD50K/WHAM/MUSAN) and MISP, a far-field Chinese home-TV corpus
  [24][53]. Reported SI-SDRi is 14.6 dB on VoxCeleb2 2-mix [19]. Blockers: it is non-causal, and
  it expects 25 fps, 112×112 greyscale lip crops [22][23].
- **Frame rate matters for AV.** One causal AV model dropped from 9.1 to 6.3 dB SI-SNRi at
  12.5 fps and to 0.03 dB at 5 fps [25]. The kiosk's 15 fps colour face views would need
  resampling and a greyscale mouth crop. Quality at 15 fps has not been measured.
- **Excluded by licence.** USEF-TSE [26], SoloSpeech [37], VisualVoice [40] and Look Once to
  Hear [38] are non-commercial. BUT SpeakerBeam has an evaluation-only licence [12]. Dolphin's
  authors do not clear its weights for commercial use [44]. X-TF-GridNet, MuSE, MoMuSE, USEV
  and AV-SepFormer have no LICENSE file [27][47][48][39].
- **No public weights.** VoiceFilter-Lite, pDCCRN, Personalized PercepNet, TEA-PSE 3.0,
  pDeepFilterNet2, SpeakerBeam-SS, RT-LA-VocE and MeMo have none
  [29][30][31][33][34][14][50][49].
  AV-SepFormer is excluded by project rule.
- **No Vietnamese evaluation was found for any candidate.** The only tonal-language data are
  Mandarin: REAL-T [2] and MISP in AV-MossFormer2's training set [24].

## Comparison table

Abbreviations: NC = non-commercial; "none" = no LICENSE file (all rights reserved by default).

| Model | Type | Causal? latency | Reported quality (metric, dataset) | Weights public? | Code licence | Weights licence | Fit notes |
|---|---|---|---|---|---|---|---|
| REAL-TSE BSRNN_EMB_CAUSAL (`spk_emb_causal_100`) | audio, ECAPA emb | yes; latency not stated [2] | TER 0.703 DEV / 0.751 EVAL-2, SIM 0.492 / 0.370 (real meetings, cafés) [2] | yes, Google Drive [1] | README: Apache-2.0; no LICENSE file [1] | Apache-2.0; ECAPA part CC BY 4.0 [1][3] | Sibling of current model; trained on Libri2Mix-100 [2] |
| REAL-TSE BSRNN_TFMAP_CAUSAL (`tfmap_context_causal_100`) | audio, TF-map + context | yes; not stated [2] | TER 0.651 DEV / 0.742 EVAL-2, SIM 0.535 / 0.391 [2] | yes [1] | as above [1] | Apache-2.0 [1] | Best baseline row on all three sets [2] |
| WeSep master causal BSRNN / TF-GridNet | audio | `causal=True` option [5] | no causal numbers published | no ("coming soon") [4] | Apache-2.0 [4] | — | Training recipes for Libri2Mix, VoxCeleb1 and spatial data [4] |
| ESPnet TD-SpeakerBeam (LibriMix) | audio, enrolment wav | released model non-causal; code has `causal` flag [10][11] | SI-SNR 10.74 dB (mixture −1.93), PESQ-WB 1.73, Libri2Mix + WHAM! noise [9] | yes, HF [10] | Apache-2.0 [11] | CC BY 4.0 [10] | Noisy training data; must be retrained to be causal |
| SpeakerBeam-SS | audio | yes; 20 ms algorithmic latency (60/140 ms with look-ahead) [14] | SDR 11.58 dB, LibriSpeech + DNS4 noise; RTF 0.36 on one CPU core; 7.93 M params [14] | no author release found | BUT SpeakerBeam code: evaluation only [12] | — | Shows the latency target is reachable |
| SpEx+ | audio | no [19] | SI-SDRi 17.1 dB, WSJ0-2mix (ClearerVoice checkpoint) [19] | yes, HF [19]; Baidu [17] | Apache-2.0 [18]; MIT [17] | apache-2.0 card [19] | Clean 8 kHz WSJ0 only [19] |
| USEF-TSE | audio | not stated | not checked | yes, HF (WHAM!, WHAMR!) [26] | CC BY-NC 4.0 [26] | CC BY-NC (repo) | **Excluded: NC** |
| X-TF-GridNet | audio | not stated | SI-SDR 19.7 dB, WSJ0-2mix; 7.79 M params, 68.3 G MACs/s [27] | yes, WHAMR! checkpoint (94 MB) [27] | none [27] | none | **Blocked: no licence** |
| VoiceFilter-Lite | audio | streaming, uni-LSTM [29] | WER only; 2.2 MB model [29] | no release in paper | — | — | Outputs ASR features, not audio [29] |
| pDCCRN / pDCATTUNET | audio PSE | causal [30] | WER, DNSMOS, TSOS on reverberant ICR/VCTK sets [30] | no release in paper | — | — | Reference only |
| AV-MossFormer2 (`AV_MossFormer2_TSE_16K`) | AV, lip | non-causal (`causal: 0`) [23] | SI-SDRi 14.6 dB VoxCeleb2 2-mix, 15.5 dB LRS2 2-mix [19] | yes, HF [21] | Apache-2.0 [18] | apache-2.0 card [21] | 25 fps, 112² grey; trained on noisy + MISP data [22][24] |
| AV-TFGridNet / AV-TFGridNet-ISAM (ClearerVoice) | AV, lip | non-causal [19] | SI-SDRi 13.7 / 14.5 dB, VoxCeleb2 2-mix [19] | yes, HF [19] | Apache-2.0 [18] | apache-2.0 (TF-GridNet card checked; ISAM card not) | ISAM handles co-occurring faces [52] |
| AV-ConvTasNet / online AV-SkiM (ClearerVoice) | AV, lip | causal option in training code [19]; online SkiM [25] | 11.6 dB LRS2 (released, non-causal) [19]; online 9.1–10.0 dB LRS3 [25] | non-causal only [23]; online: not mentioned [25] | Apache-2.0 [18] | apache-2.0 | Streaming AV route; needs training |
| IIANet | AV separation | not stated | SI-SNRi 16.0 LRS2, 13.6 VoxCeleb2; 3.1 M params, 18.6 G MACs, 110 ms GPU [42] | yes, GitHub releases [42] | Apache-2.0 [42] | not stated separately | 88² grey, 25 fps [42] |
| RTFS-Net | AV separation | not stated (bi-SRU) [41] | SI-SNRi 11.5–12.4 dB VoxCeleb2; 0.7 M params excl. video [41] | yes, Google Drive (LRS2) [41] | MIT [41] | not stated | 96² grey, 25 fps; CTCNet lip encoder [41] |
| Dolphin | AV separation | not stated | SI-SNRi 14.6 dB VoxCeleb2 [44] | yes, HF [44] | Apache-2.0 [44] | "other": not cleared for commercial use [44] | **Blocked**: AV-HuBERT-derived [44][46] |
| MoMuSE | AV, lip + memory | online 1 s init, 0.2 s shift [48] | 6.13 vs 3.46 dB (MuSE), missing visual, VoxCeleb2 [48] | Drive folder holds only a log [48] | none [48] | — | Built for a missing face |
| AV-SepFormer | AV | not checked | not checked | Drive checkpoint [39] | none [39] | — | **Excluded by project rule** |

## Per-candidate notes

**REAL-TSE baselines (WeSep fork).** The README gives one Google Drive archive containing
`spk_emb_100`, `spk_emb_causal_100`, `tfmap_context_100` and `tfmap_context_causal_100`. It
releases the inference code and the parameters trained by Ke Zhang under Apache-2.0, "permitting
commercial use". It notes that WeSpeaker ECAPA-TDNN weights keep their upstream licence [1].
WeSpeaker says its VoxCeleb models follow the dataset's CC BY 4.0 licence [3]. The repo itself has
no LICENSE file; the grant is in the README text [1].

The causal variants replace global normalisation with feature-axis normalisation and
bidirectional LSTMs with unidirectional ones [2]. Real-data evaluation sets:
- DEV: AISHELL-4, AliMeeting, AMI, DipCo and CHiME-6.
- EVAL-2: newly recorded meetings, cafés, homes and cars, on H1/H2 mics, a phone and headsets [2].

The DEV set uses at least 5 s of enrolment [2]; the kiosk has 3 s. WeSep's default STFT is a
512-sample window with a 128-sample hop at 16 kHz [5]. If the causal checkpoint uses that
default, its algorithmic latency is one window, 32 ms. This is derived, not measured: the
checkpoint config was not downloaded.

**WeSep (master).** Apache-2.0 [4]. The BSRNN separator takes `causal`, which makes the time LSTM
unidirectional and uses cLN [5]. TF-GridNet has a causal mode with optional `attention_context`
[5]. Official pretrained models are "coming soon", and ONNX/TorchScript export is "to be updated"
[4]. The 2024 branch ships an English BSRNN + ECAPA model (VoxCeleb1) through the `wesep` CLI [6].
The 2026 paper adds visual, spatial and text cues; its abstract does not mention streaming [8].

**ESPnet TD-SpeakerBeam.** The LibriMix TSE recipe uses the `mix_both` (WHAM!-noise) lists [9].
The released model scores SI-SNR 10.74 dB, STOI 87.4 and DNSMOS OVRL 2.99 on test [9]. The model
card is CC BY 4.0, with `causal: false` [10]. The extractor accepts `causal=True` [11]. ESPnet is
Apache-2.0 [11]. The original BUT/NTT SpeakerBeam repo allows internal evaluation only [12].

**SpeakerBeam-SS.** This is a causal Conv-TasNet with S4D layers [14]:
- Latency: 20 ms window and 10 ms shift, 20 ms algorithmic latency.
- Quality: SDR 11.58 dB against 11.10 dB for causal Conv-TasNet, on LibriSpeech with DNS4 noise.
- Speed: RTF 0.36 against 1.67 on one EPYC core.

No author code was found. A community MIT reimplementation reports a test loss of −5.89 dB
SI-SNR [15]; it is not the authors' work.

**Personalised speech enhancement (PSE).** pDCCRN and pDCATTUNET are causal. They were tested
on reverberant conversational and VCTK sets, and only a samples page is linked [30].
VoiceFilter-Lite outputs enhanced filterbanks for ASR. Its smallest model is 2.2 MB [29].
Personalized PercepNet [31], TEA-PSE 3.0 (1st in DNS 2023 tracks 1–2) [33] and pDeepFilterNet2
[34] link no code or weights. The ICASSP 2022 DNS challenge added the personalised track [32].

**Newer streaming work (2026).** The anchored fast-weight paper (AFW) uses a causal
FiLM-conditioned TCN on 250 ms chunks. It runs at RTF 0.074 on an A100 and was trained on clean
LibriSpeech [35]. Its code is MIT, but checkpoints are not included [35]. A generative streaming
Conformer TSE uses 560 ms chunks and mentions no release [36].

**AV-MossFormer2 and ClearerVoice AV recipes.** The released checkpoint configs set
`ref_sr: 25`, `causal: 0` and a ResNet-18 lip encoder [23]. The lip loader converts frames to
grey, resizes them to 224 and centre-crops 112×112 [22]. Inference re-encodes video at 25 fps
with ffmpeg and uses an S3FD face tracker [22]. The model is lip-cued only; no enrolment is
mentioned [24]. Its training data [24]:
- Speech: GRID, TCD-TIMIT, LRS2, LRS3, VoxCeleb2 and MISP.
- Noise: FSD50K, WHAM and MUSAN.

The paper lists real-time processing only as future work [24]. ClearerVoice's online AV paper
(AV-SkiM, BlazeNet64 lip encoder: 0.13 M params, 2.1 G MACs/s) reports these SI-SNRi results on
LRS3 [25]:
- 9.1 dB online, 10.0 dB with the autoregressive cue, 12.8 dB offline.
- 9.1 dB at 25 fps, 6.3 dB at 12.5 fps and 0.03 dB at 5 fps.
- The paper does not say how the lower rates were made, or whether the model was retrained.

**IIANet, CTCNet, RTFS-Net, Dolphin (Tsinghua AV separation).** These separate every visible
speaker, using a lip stream per speaker. IIANet's lip pipeline is 96×96 crops from 68-point
landmarks, then an 88×88 centre crop in greyscale, at 25 fps [42]. CTCNet's pretrained video
model is a lip-reading model at 84 % on LRW [43]. Two licence flags:
- The common LRW lip-reading code base (mpc001) restricts use to non-commercial benchmarking and
  forbids training commercial models on BBC content [45]. Whether these checkpoints derive from
  it was not verified.
- Dolphin distils from AV-HuBERT, whose licence is non-commercial research [46]. Its authors
  "do not represent the current checkpoint as cleared for commercial or production use" [44].

**Missing face.** MoMuSE keeps a speaker-identity memory. With no face after the first second,
it holds 7.2–12.3 dB where MuSE falls to −6.8 dB [48]. It has no LICENSE file, and its Drive
folder holds only a training log [48]. MeMo claims at least 2 dB SI-SNR gains and links no code
[49]. RT-LA-VocE is causal, with 40 ms algorithmic latency and 28.15 ms processing per frame;
no code link was found [50].

## Training-data fit

| Candidate | Training/eval data | Noisy | Reverb/far-field | Real recordings | Tonal language |
|---|---|---|---|---|---|
| REAL-TSE baselines | train: clean Libri2Mix-100; eval: REAL-T [2] | eval only | eval only | eval [2] | Mandarin eval [2] |
| ESPnet TD-SpeakerBeam | Libri2Mix + WHAM! [9] | yes | no | no | no |
| SpEx+ (ClearerVoice) | WSJ0-2mix 8 kHz [19] | no | no | no | no |
| USEF-TSE (NC) | WSJ0-2mix, WHAM!, WHAMR! checkpoints [26] | yes | WHAMR! | no | no |
| X-TF-GridNet (no licence) | WHAMR! checkpoint [27] | yes | yes | no | no |
| SpeakerBeam-SS | LibriSpeech + DNS4 noise [14] | yes | not stated | no | no |
| AV-MossFormer2 | GRID, TCD-TIMIT, LRS2/3, VoxCeleb2, MISP + noise [24] | yes | MISP far-field [53] | yes (MISP, VoxCeleb2) | Mandarin (MISP) [53] |
| IIANet / RTFS-Net / Dolphin | LRS2, LRS3, VoxCeleb2 mixes [42][41][44] | no | no | in-the-wild video | no |

No candidate reports a Vietnamese evaluation. None reports results with a TTS echo residual
after a browser AEC.

## Toolkits

| Toolkit | TSE recipes / pretrained | Licence | Fine-tuning |
|---|---|---|---|
| WeSep (master) | Recipes for BSRNN, SpEx+, DPCCN and TF-GridNet with speaker, spatial, visual and text cues; no official weights yet [4] | Apache-2.0 [4] | Full training recipes; causal flags [4][5] |
| WeSep 2024 / REAL-TSE fork | English BSRNN + ECAPA CLI model [6]; four REAL-TSE checkpoints [1] | Apache-2.0 [1][4] | Libri2Mix and VoxCeleb online-mix recipes [1] |
| ClearerVoice-Studio | AV TSE (MossFormer2, TF-GridNet, ConvTasNet, DPRNN), SpEx+ (WSJ0) [19][20] | Apache-2.0 code [18]; HF cards apache-2.0 [21] | Training scripts with `init_from` [19][23] |
| ESPnet-SE | `egs2/librimix/tse1` TD-SpeakerBeam; HF models [9][10] | Apache-2.0 code; CC BY 4.0 weights [10][11] | Standard ESPnet recipe [9] |
| SpeechBrain | No TSE recipe in `recipes/` (only separation, e.g. LibriMix SepFormer) [54] | Apache-2.0 [54] | — |
| Asteroid | No TSE recipe; `egs/avspeech/looking-to-listen` AV separation [55] | MIT [55] | — |
| NeMo (now NVIDIA-NeMo/Speech) | Audio models are enhancement only (`EncMaskDec`, predictive, score-based, flow matching, Schrödinger bridge); no TSE class [56] | Apache-2.0 [56] | — |

## Addendum: Falcon (streaming AV-TSE, added 2026-11-13)

Falcon was published after the first pass of this note (arXiv v1, 23 Oct 2026) [57]. It is the
closest published match to the kiosk's needs found so far, with open licence questions.

- **Licence.** Code: `LICENSE` is Apache-2.0 [58]. Weights: the README says "the code and the
  released weights are licensed under the Apache License 2.0", and the Hugging Face card is tagged
  apache-2.0 [58][59]. The frozen lip encoder (FRCNN, from CTCNet) was initialised from "a
  publicly released lipreading-pretrained checkpoint" whose origin and licence are not stated
  [57][58]. Training used LRS2, LRS3 and VoxCeleb2, whose own terms apply [58]. Both points need a
  legal check before commercial use (see the CTCNet/mpc001 flag above).
- **Weights.** `falcon.pt` 47.2 MB plus `config.yaml`, loaded with
  `FalconRuntime.from_pretrained("JusperLee/Falcon")` [59][58]. A larger `Falcon-Big` is listed;
  its size and licence were not checked [58].
- **Causal.** Block-causal self-attention, unidirectional time LSTM, no temporal audio look-ahead
  in the time path; STFT window 256 / hop 128 at 16 kHz (16 ms / 8 ms); the visual stream buffers
  3 future frames (120 ms); audio look-ahead at most 15 frames [57, Sec. 4.2, 5.2, 6.4, App. E].
  A single algorithmic-latency figure and end-to-end latency are not stated [57]. The released
  streaming runtime processes 2 s windows and outputs 0.5 s per hop [58].
- **Cost.** 0.5 M trainable parameters (11.72 M with the frozen 11.2 M lip encoder), 10.6 G MACs,
  51.3 ms on an RTX 3090 and 1361.2 ms on one Xeon thread for a 2 s, 50-frame input, 364.7 MB GPU
  memory; causal AV-TF-GridNet: 6.2 M, 213.8 G MACs, 567.8 ms [57, Table 5][58].
- **Inputs.** Mono 16 kHz audio and 25 fps grey 96x96 mouth crops around the lip centroid (88x88
  centre crop inside the runtime) [57, App. B][58]. Lips only: no voice enrolment [57, Sec. 1].
- **Quality (causal methods, SI-SNRi dB).** RealSSA-Sim 7.7, LRS2-2Mix 14.1, LRS3-2Mix 16.4,
  VoxCeleb2-2Mix 10.5 (AV-TF-GridNet causal: 7.6, 12.7, 14.3, 5.8) [57, Table 3]. On the
  real-recorded RealSSA-Real set (10 participants, 8 environments, one phone, evaluation only):
  WER 32.74 % (AV-TF-GridNet 34.95 %), speaker similarity 0.42, NISQA 3.615 [57, Tables 4, 6].
  RealSSA-Sim mixes near-field and far-field interferers with WHAM! and sound-event noise
  [57, Tables 10-11]. The language of the data is not stated; no Vietnamese evaluation.
- **Missing lips.** Randomly dropping half of the visual frames: 7.48 -> 6.75 dB; dropping a
  block of half: 3.46 dB; no video: -9.91 dB [57, App. M, Table 21; read from a summary, not
  verbatim]. No experiment at a lower native frame rate [57].
- **Fit for the kiosk.** Lip-only cue works before any voiceprint exists; latency and memory fit
  the shared RTX 3060 on paper. Gaps: 15 fps colour face views must become 25 fps grey mouth crops
  (frame repetition or interpolation, untested); no face means no extraction, so the gate needs
  its current fallback; preprint v1, not peer reviewed.

## Offline test on the kiosk's own capture (2026-11-13)

Scripts and outputs: `output/falcon-eval-2026-11-13/` (`prepare.py`, `separate.py`, `score.py`; git-ignored).
Material: two 14.9 s phases of one staff member reading "xin chào (bạn)" in the 2026-11-11 C920
capture (café noise), each mixed with the kiosk's Vietnamese TTS clips at 0 dB and +6 dB; one
phase with a real video playing behind the speaker. Falcon got 96x96 grey mouth crops cut the
Falcon Studio way from the capture's 14.7 fps colour face views, repeated to 25 fps. BSRNN ran
as `GateSession` does (0.96 s stretches, 1.5 s context, 3 s enrolment from the other phase).
Score: PhoWhisper-large transcripts against the transcript of the clean phase.

- Call time on the RTX 3060 with the kiosk running: BSRNN median 251 ms (p90 284); Falcon 2 s
  window median 73 ms (p90 83, max 105). Estimated latency: BSRNN ~1.2 s; Falcon 0.43 s (0.24 s
  hop + 120 ms look-ahead + call) to 0.67 s.
- What the ASR heard (CER, lower is better; values > 1 are Whisper repetition loops):

  | Case | mix | BSRNN | Falcon 0.48 s | Falcon 0.48 s +120 ms | Falcon 0.24 s +120 ms |
  |---|---|---|---|---|---|
  | phase 1, other voice 0 dB | 0.75 (other voice only) | 0.39 (target, then other voice) | 0.33 | 0.25 | 0.28 |
  | phase 1, other voice +6 dB | 0.91 (other voice) | 0.88 (other voice) | 0.41 | 1.56 (loop) | 0.46 |
  | phase 6, other voice 0 dB | 2.34 (other voice) | 7.38 (target words, loop) | 6.50 (loop) | 0.82 (**other voice's words**) | 0.80 (**other voice's words**) |
  | phase 6, other voice +6 dB | 2.07 (other voice) | 1.21 (other voice) | 0.61 | 0.48 | 0.48 |

  Falcon kept the guest's words where the mix and BSRNN gave the other voice in 3 of 4 cases,
  including both cases with the other voice 6 dB louder. In phase 6 at 0 dB Falcon output the
  other voice's sentence while BSRNN kept the guest. With a real video behind the speaker, all
  methods gave the clean transcript (no damage to the guest's speech).
- Limits: one speaker, 30 s of target, a repeated greeting whose words also occur in the
  interfering TTS ("chào bạn"), synthetic interferers, Whisper repetition loops; SI-SDR against
  the noisy capture was negative for every method and is not informative here. Not a basis for a
  decision: it says Falcon is worth a real staff test, not that it is ready.

### Extended offline test (2026-11-14): real order sentences

`prepare2.py`, `separate2.py`, `score2.py` in the same folder. Material: the staff member's
utterances in all three 2026-11-11 captures where VAD speech and moving lips coincide (12
utterances, 33 s, mostly real orders such as "cho mình hai cà phê mang đi"); the run was stopped
after 6 minutes, so 34 cases from 6 utterances were scored. Other voice: kiosk TTS, real people
(`sample.wav`, English), or the same staff member's other utterances; at 0 dB and +6 dB. Scores:
`ok` = at least 80 % of the guest's words kept and at most 20 % of the output from the other
voice; CER capped at 1.

| Method | ok (all 34) | CER | words kept | other voice leaked |
|---|---|---|---|---|
| mix (sent as is) | 0.21 | 0.56 | 0.39 | 0.33 |
| BSRNN (today) | 0.29 | 0.45 | 0.52 | 0.16 |
| Falcon small, 0.24 s hop | 0.15 | 0.51 | 0.46 | 0.18 |
| Falcon small, 0.48 s hop | 0.18 | 0.52 | 0.47 | 0.18 |
| Falcon-Big, 0.24 s hop | 0.38 | 0.44 | 0.54 | 0.17 |
| Falcon small, video 1 frame later / earlier | 0.18 / 0.12 | 0.47 / 0.59 | 0.49 / 0.37 | 0.17 / 0.17 |

- The first test's lead for Falcon small did not hold with real sentences: it scored below BSRNN.
  Falcon-Big scored best overall (0.38 vs 0.29) with nearly the same CER; with real people at
  +6 dB it kept 0.67 of cases against 0.50, with louder TTS it fell behind BSRNN (0.17 vs 0.33).
- No method separated the same staff member from their own other utterances (ok 0-0.2): the
  lip cue did not make up for one voice.
- Order item names ("tiramisu", "trà vải đào") were misheard by every method under overlap.
- A one-frame video shift did not change the picture: the 15 fps capture is not obviously
  misaligned.
- Falcon-Big's call time was not recorded (the run was interrupted); it is slower than the small
  model. Limits as above: one speaker, 6 utterances, ASR transcripts as reference.

## Not found / uncertain

- Algorithmic latency of the REAL-TSE causal checkpoints, and whether they meet the 100 ms
  online-track cap [2]. The 32 ms figure above is derived from WeSep defaults, not measured.
- Whether `wesep-real-tse` offers stateful frame-by-frame inference. The README shows whole-file
  `evaluate.py` only [1].
- Table V column order in [2] comes from extracted HTML; the TER/SIM values matched across
  two reads.
- Causality of SpEx+ (abstract silent [16]), USEF-TSE, X-TF-GridNet, IIANet, CTCNet and
  Dolphin: not stated at the sources read.
- Licence of the SpEx+ Baidu weights [17], the RTFS-Net and IIANet weights apart from the repo
  licence [41][42], and the AVLiT weights [51].
- DPCCN: the MIT repo covers separation only, with no TSE weights [28]. Its noisy/reverberant
  numbers were seen only on mirrors, so they are not cited.
- Terms of the datasets behind the AV weights (LRS2/LRS3/VoxCeleb2/MISP) were not reviewed.
  MISP is listed under a non-commercial data agreement on a secondary site only.
- Whether any AV model keeps quality at 15 fps. Only the 12.5 and 5 fps results in [25] exist.
- Diffusion AV TSE (an "AV-Gen" TSE model): none found. AVDiffuSS and similar were not checked.

## References

1. REAL-TSE/wesep-real-tse README (checkpoints, licence text): https://github.com/REAL-TSE/wesep-real-tse
2. SLT 2026 REAL-TSE Challenge, arXiv 2607.15198 (Sec. III-A, Table V): https://arxiv.org/abs/2607.15198
3. WeSpeaker pretrained-model licence: https://github.com/wenet-e2e/wespeaker/blob/master/docs/pretrained.md
4. WeSep master README and LICENSE: https://github.com/wenet-e2e/wesep
5. WeSep separators: https://github.com/wenet-e2e/wesep/blob/master/wesep/modules/separator/bsrnn.py, https://github.com/wenet-e2e/wesep/blob/master/wesep/modules/separator/tfgridnet.py
6. WeSep 2024 branch README and hub: https://github.com/wenet-e2e/wesep/tree/wesep_2024
7. WeSep Interspeech 2024 paper: https://arxiv.org/abs/2409.15799
8. WeSep 2026 paper: https://arxiv.org/abs/2607.27436
9. ESPnet LibriMix TSE results and data prep: https://github.com/espnet/espnet/blob/master/egs2/librimix/tse1/README.md, https://github.com/espnet/espnet/blob/master/egs2/librimix/tse1/local/data.sh
10. ESPnet TD-SpeakerBeam model card: https://huggingface.co/espnet/Wangyou_Zhang_librimix_train_enh_tse_td_speakerbeam_raw
11. ESPnet extractor and LICENSE: https://github.com/espnet/espnet/blob/master/espnet2/enh/extractor/td_speakerbeam_extractor.py, https://github.com/espnet/espnet/blob/master/LICENSE
12. BUT SpeakerBeam licence: https://github.com/BUTSpeechFIT/speakerbeam/blob/main/LICENSE.txt
13. TD-SpeakerBeam paper: https://arxiv.org/abs/2001.08378
14. SpeakerBeam-SS paper: https://arxiv.org/abs/2407.01857
15. OpenSpeakerBeam-SS (community reimplementation): https://github.com/helloooideeeeea/openspeakerbeam-ss
16. SpEx+ paper: https://arxiv.org/abs/2005.04686
17. SpEx_Plus repo (MIT, weight link): https://github.com/gemengtju/SpEx_Plus
18. ClearerVoice-Studio README and LICENSE: https://github.com/modelscope/ClearerVoice-Studio
19. ClearerVoice TSE training README: https://github.com/modelscope/ClearerVoice-Studio/blob/main/train/target_speaker_extraction/README.md
20. ClearVoice model list: https://github.com/modelscope/ClearerVoice-Studio/blob/main/clearvoice/README.md
21. AV_MossFormer2_TSE_16K card: https://huggingface.co/alibabasglab/AV_MossFormer2_TSE_16K
22. ClearerVoice lip loader and video pipeline: https://github.com/modelscope/ClearerVoice-Studio/blob/main/train/target_speaker_extraction/dataloader/dataset_lip.py, https://github.com/modelscope/ClearerVoice-Studio/blob/main/clearvoice/clearvoice/utils/video_process.py
23. ClearerVoice checkpoint configs: https://huggingface.co/alibabasglab/log_VoxCeleb2_lip_mossformer2_2spk, https://huggingface.co/alibabasglab/log_LRS2_lip_convtasnet_2spk
24. ClearerVoice-Studio paper: https://arxiv.org/abs/2506.19398
25. Online AV autoregressive speaker extraction: https://arxiv.org/abs/2506.01270
26. USEF-TSE repo, licence and weights: https://github.com/ZBang/USEF-TSE, https://huggingface.co/ZBang/USEF-TSE
27. X-TF-GridNet repo: https://github.com/HaoFengyuan/X-TF-GridNet
28. DPCCN paper and repo: https://arxiv.org/abs/2112.13520, https://github.com/jyhan03/dpccn
29. VoiceFilter-Lite: https://arxiv.org/abs/2009.04323
30. pDCCRN / pDCATTUNET: https://arxiv.org/abs/2110.09625
31. Personalized PercepNet: https://arxiv.org/abs/2106.04129
32. ICASSP 2022 DNS Challenge: https://arxiv.org/abs/2202.13288
33. TEA-PSE 3.0: https://arxiv.org/abs/2303.07704
34. pDeepFilterNet2: https://arxiv.org/abs/2404.08022
35. AFW streaming TSE paper and code: https://arxiv.org/abs/2609.20463, https://github.com/ym2976/anchor-fast-weight
36. Streaming generative TSE with DPO: https://arxiv.org/abs/2607.10191
37. SoloSpeech (CC BY-NC 4.0): https://github.com/WangHelin1997/SoloSpeech
38. Look Once to Hear licence: https://github.com/vb000/LookOnceToHear/blob/main/LICENSE
39. AV-SepFormer paper and repo: https://arxiv.org/abs/2306.14170, https://github.com/lin9x/AV-Sepformer
40. VisualVoice licence: https://github.com/facebookresearch/VisualVoice/blob/main/LICENSE
41. RTFS-Net paper and repo: https://arxiv.org/abs/2309.17189, https://github.com/spkgyk/RTFS-Net
42. IIANet repo and preprocessing: https://github.com/JusperLee/IIANet, https://github.com/JusperLee/IIANet/blob/main/look2hear/datas/transform.py
43. CTCNet repo: https://github.com/JusperLee/CTCNet
44. Dolphin repo, weights card and paper: https://github.com/JusperLee/Dolphin, https://huggingface.co/JusperLee/Dolphin, https://arxiv.org/abs/2509.23610
45. Lipreading TCN licence: https://github.com/mpc001/Lipreading_using_Temporal_Convolutional_Networks/blob/master/LICENSE
46. AV-HuBERT licence: https://github.com/facebookresearch/av_hubert/blob/main/LICENSE
47. MuSE repo and paper: https://github.com/zexupan/MuSE, https://arxiv.org/abs/2010.07775
48. MoMuSE paper and repo: https://arxiv.org/abs/2412.08247, https://github.com/mrjunjieli/MoMuSE
49. MeMo: https://arxiv.org/abs/2507.15294
50. RT-LA-VocE: https://arxiv.org/abs/2407.07825
51. AVLiT repo (MIT): https://github.com/hmartelb/avlit
52. AV-TFGridNet-ISAM: https://arxiv.org/abs/2505.20635
53. MISP2021 dataset paper: https://www.isca-archive.org/interspeech_2022/chen22o_interspeech.html
54. SpeechBrain recipes: https://github.com/speechbrain/speechbrain/tree/develop/recipes
55. Asteroid recipes: https://github.com/asteroid-team/asteroid/tree/master/egs
56. NeMo audio models: https://github.com/NVIDIA-NeMo/Speech/tree/main/nemo/collections/audio/models
57. Falcon paper, arXiv 2610.32749 v1: https://arxiv.org/html/2610.32749 (abstract: https://arxiv.org/abs/2610.32749)
58. Falcon code, README and LICENSE: https://github.com/JusperLee/Falcon (project page https://cslikai.cn/Falcon)
59. Falcon weights: https://huggingface.co/JusperLee/Falcon

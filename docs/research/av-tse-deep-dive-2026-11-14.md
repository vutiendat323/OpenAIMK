# Audio-visual approaches to the current guest under overlap: deep dive — 2026-11-14

Question: beyond the candidates already checked, which audio-visual (AV) methods could make the
kiosk understand the current guest while other people talk? The kiosk has one far-field C920
mic (16 kHz mono), Vietnamese speech, café noise, ~15 fps face views and ~6 GB free on an
RTX 3060. Code and weights must allow commercial use. The earlier note [1] already covers:
- Audio-only TSE options and their licences: the REAL-TSE causal BSRNN siblings and WeSep.
- AV-TSE options: ClearVoice AV-MossFormer2, IIANet, RTFS-Net, Dolphin, MoMuSE and Falcon.
- One frame-rate data point: 9.1 → 6.3 dB at 12.5 fps.
- Two offline tests on the kiosk's own capture. On real Vietnamese orders, Falcon small did
  worse than BSRNN (15–18 % vs 29 % ok); Falcon-Big did best at 38 %. No method separated a
  speaker from their own other utterances. Drink names were misheard under overlap.

This note does not repeat those findings. It covers newer challenge results, recognition with
lip input (AVSR), camera-guided microphone arrays, Vietnamese AV data, similar voices and frame
rate. Sources were read on 2026-11-14. No code was changed.

## Bottom line (ranked for this kiosk)

1. **Separate first, then pick the guest's stream with the camera.** In the 2026 real-world
   AVSE challenge, "the leading systems use video mainly for speaker attribution rather than
   signal reconstruction". The tied-first AITD system separates blind, with audio only, then
   matches streams to lip video. It scored the best SI-SDR (12.72 dB) on natural Chinese
   mixtures and lost < 0.5 dB with degraded video [2]. DAVE, an open system built this way,
   uses the cues the kiosk already has: a voiceprint, SyncNet and lip landmarks [6].
   Separation never sees the video, so a low frame rate cannot damage the audio [7].
   **Blockers:** DAVE's weights are tagged Apache-2.0, but its training pool includes
   MISP-Meeting, which is under a non-commercial agreement [6][7]. Causality and latency are not
   stated [5][7]. It is trained on Mandarin only [7].
2. **A $55–64 USB mic array, steered by the face the camera sees.** On real far-field MISP 2023
   data, beamforming with guided source separation (GSS) cut CER from 43.0 to 26.4 %. The AV-TSE
   model on top added only 0.1 point [12]. In simulation, a direction cue alone cut WER from
   48.8 to 11.3 %, against 19.6 % for lips alone. Lips helped most when the speakers were less
   than 15° apart [21]. **Blockers:** new hardware and camera-to-array calibration. Browser AEC3
   would no longer apply; the array's own AEC replaces it [25]. The XVF3800's USB channel
   layout is not documented [25].
3. **Keep Falcon-Big in the running and add frame-drop training ([1]).** None of the new
   causal AV-TSE models found has both weights and a commercial licence (table below).
4. **Recognition that uses the lips (AVSR) gives the largest gains under overlap, but none is
   licensed for commercial use.**
   - The Vietnamese AVSR baseline cut WER with two interfering voices at −5 dB from 70.0 %
     (audio only) to 18.4 % [27].
   - Blockers: it derives from AV-HuBERT/MuAViC, which are non-commercial [32][33], and no
     licence is stated for the model or the data [27].
   - It would also need a local recogniser and text injection in front of the hosted voice
     model.
5. **Add a voice cue to the lip cue to fix the "similar voice" failure.** Lips plus voice beat
   either cue alone on same-gender mixtures [17]. Negative enrolment from the other speaker
   helps slightly [20]. No commercially licensed model that takes both cues was found.
   **Blocker:** training is needed.
6. **Do not expect a frame-rate fix from the literature.** Every model found assumes 25 fps.
   The only evidence below 25 fps is the 12.5 fps point already in [1]. Frame-drop and freeze
   augmentation is now standard in challenge baselines [3].
7. **Vietnamese data exists, but only for AVSR:** ViCocktail has 269 h for training and a 2 h
   hand-labelled test set [27]. Its licence is not stated. No Vietnamese AV-TSE data was found.
8. **AVSEC-1…4 offer little for this kiosk.** Its data is synthetic English from LRS3, its
   systems are mostly hearing-aid enhancement, and no weights with a commercial licence were
   found [10][11].

## 1. More AV-TSE / AV enhancement models (2024–2026)

| Model | Type | Causal / latency | fps / crop | Results + dataset | Weights | Code licence | Weights licence | Notes |
|---|---|---|---|---|---|---|---|---|
| ISCSLP 2026 baseline AV-ConvTasNet [3] | AV-TSE, frozen ResNet-34 lips | not stated | 25 fps, 88×88 grey [3] | scores not read; Chinese natural mixtures [2][4] | HF, **gated/private** [3] | Apache-2.0 [3] | not stated | Trained on VoxCeleb2 remixes; Track 2 adds video degradation [3] |
| AITD (ISCSLP T1 tied 1st, T2 1st) [2] | blind audio sep. + AV selector | not stated | auto-AVSR encoders in selector [2] | remix SI-SDR 12.72 dB, CER 9.2 %; natural-mix CER 18.3 % [2] | not found | not found | — | Best SI-SDR; video only picks the stream |
| audioman (ISCSLP T1 tied 1st) [2] | AV-HuBERT → TF-GridNet | not stated | AV-HuBERT input | remix 10.70 dB, CER 9.0 %; mix CER 14.7 % [2] | not found | — | — | AV-HuBERT is non-commercial [33] |
| DAVE (T1 4th of 17, T2 3rd of 13) [5][7] | TIGER-M audio sep. + 4-cue attribution | not stated; win 640 / hop 160 samples [7] | cues: WeSpeaker, StableSyncNet, SyncNet, FAN [6] | T1 SI-SDR 10.23, CER 17.1 %; T2 8.93, CER 22.0 % [7] | yes, HF 2.56 M params [7] | Apache-2.0 [6] | Apache-2.0 tag, **but MISP-Meeting in training pool** [7] | Zh only; cue licences not stated [6] |
| Separate-then-associate (Ling & Wang) [9] | audio sep. + AV-CLIP selector | not stated | — | no numbers in abstract [9] | not found | — | — | Same design as AITD/DAVE |
| RAVEN [14] | AV enhancement, late fusion | 120 ms algorithmic (40 ms + 2-frame look-ahead) [14] | 25 fps; 96² mouth or 112² face [14] | 1 interferer −5 dB: SI-SDR 3.6–3.9 dB (best encoders); VoxCeleb2+MUSAN [14] | not stated [14] | **no LICENSE** (repo) [14] | — | Runs live on CPU with a webcam [15]; encoders incl. AV-HuBERT, VSRiW |
| Swift-Net [16] | causal AV separation | causal; latency not stated | not stated | LRS2/LRS3/VoxCeleb2, no numbers in abstract [16] | not found | — | — | Gives a recipe to make non-causal AV models causal [16] |
| AVSEMamba (AVSEC-4) [10] | AV enhancement, full face | not stated | 25 fps full face, frozen 3D ResNet-18 [10] | blind PESQ 2.31, STOI 0.77 vs baseline 1.25 / 0.33 [10] | not found | — | — | Synthetic English (LRS3 targets) [10] |
| TIGER-speech [8] | audio-only separation | not stated | — | EchoSet, LRS2-2Mix [8] | yes, HF 3.4 MB [8] | MIT sidebar / Apache badge (inconsistent) [8] | Apache-2.0 card [8] | Backbone of DAVE; English card |

Notes:
- **ISCSLP 2026 Real-World AVSE** [2][4]. Data:
  - Fourteen Chinese speakers in pairs; natural two-talker mixtures plus remixes; 16 kHz mono;
    256² face video at 25 fps.
  - Track 2 adds 3 m far-field audio and five video degradations: noise or blur, occlusion,
    frozen frames, A/V desync and blackout [2].
  - Frame-rate reduction is not among the degradations [2].
  - Natural mixtures were harder than remixes: the best CER rose from 9.0 to 14.7 % [2].
  - The organisers say it "remains an open question" whether video helps separation when
    voices are similar [2].
- **MISP 2023 (AV-TSE track)** [12]: Chinese, a 6-channel far-field array, middle-field video
  and oracle diarization. Dev CER [12]:

  | Beamforming | GSS | GSS + MEASE (AV) | GSS + MEASE + fine-tune |
  |---|---|---|---|
  | 43.0 % | 26.4 % | 27.0 % | 26.3 % |

  The second-place system (NPU) reached 33.2 % eval CER against GSS 37.6 % and MEASE
  36.1 % [13]. It routed audio by quality and reported no video ablation [13]. No baseline
  code URL is given in the paper [12].
- **AVSEC-3 (2024)**: one AV-TSE entry (Jin et al.) and two "real-time" papers, with no
  latency figure on the abstract pages [11]. The official challenge site
  (challenge.cogmhear.org) did not resolve, so AVSEC rankings are taken from participant
  papers only [10].
- **Missing face.** The decoupled systems cannot be corrupted by bad video, by design [7]. The
  top two ISCSLP systems lost < 0.5 dB on degraded video [2]. AV-fused models lose much more
  when video is missing ([1]: Falcon −9.91 dB with no video; MoMuSE).

## 2. AV speech recognition instead of separation

| Model | Languages | Streaming | Overlap / cocktail result | Weights | Code licence | Weights / data licence |
|---|---|---|---|---|---|---|
| ViCocktail AV-HuBERT CTC/Att [27] | **Vietnamese** | no | 2 interferers −5 dB: A 70.01 → AV 18.39 % WER; clean 7.53 vs 9.40 [27] | HF, 0.4 B, 1.68 GB [27] | no LICENSE file [27] | none stated; AV-HuBERT/MuAViC-initialised [27][32][33] |
| AVSRCocktail (Nguyen, Pham, Waibel) [28] | English | no (ASD or 10 s chunks) [28] | AVCocktail real table talk: 22.6 % (ASD) vs 35.6 % best prior; LRS2 + 2 interferers [28] | HF, 0.4 B [28] | **CC BY-NC 4.0** [28] | AV-HuBERT encoder [28][33] |
| Auto-AVSR [30] | English | no | LRS3 VSR 20.3 %, ASR 1.0 % WER [30] | Google Drive [30] | Apache-2.0 [30] | "may have their own licenses … derived from the dataset" [30] |
| Whisper-Flamingo / mWhisper-Flamingo [31] | En + Ar, De, El, Es, Fr, It, Pt, Ru | no | 0 dB babble, non-En avg: Whisper-medium FT 48.0 → 43.7 % [31] | yes [31] | BSD-3 [31] | AV-HuBERT video encoder; MuAViC CC BY-NC [32][33] |
| Streaming AVSR (Ma et al.) [37] | English | yes, chunk-wise Conformer | LRS3 2.6 % online vs 2.0 % offline [37] | not found | — | — |
| Llama-AVSR [34] | English (LRS3) | no | LRS3 AVSR 0.77 % [34] | — | no licence on GitHub [34] | — |
| MMS-LLaMA [35] | English (LRS3) | no | LRS3 0.72 % [35] | — | **CC BY-NC 4.0** [35] | — |
| Zero-AVSR [36] | 82 langs incl. Vietnamese (32.9 h in MARC), no Vi result [36] | no | — | — | **CC BY-NC 4.0** [36] | — |

- ViCocktail's English initialisation beat its multilingual one, and training from scratch
  failed to fit [27]. Its training labels are wav2vec2 pseudo-labels; its test set is
  hand-labelled [27].
- AVSRCocktail's training additions (interferers, talking and silent faces, dialogue) cut
  its WER on real table talk from 58.8 % to 22.6 % [28]. Silent faces still cause hallucinations [28].
- The CHiME-9 MCoRec benchmark (real group chats, up to 100 % overlap) reports audio-only
  baselines above 100 % WER and about 50 % improvement with video [29].
- **What it would take for the kiosk:**
  - The hosted realtime model receives audio only. Using AVSR means running a local recogniser
    on the guest's audio and lips, then sending its text into the session. Turn-taking and
    prosody would then no longer come from the hosted model.
  - None of the models above streams with a commercial licence. Streaming AVSR exists only as a
    paper [37].

## 3. Camera-steered arrays and directional pickup

- **Gu et al. (JSTSP 2020)** [21] use a target direction "estimated by a face detection and
  tracking system", plus lips and a voiceprint. Data is simulated multi-channel. 2-speaker
  SI-SDR and WER:

  | Cue | SI-SDR | WER |
  |---|---|---|
  | Direction only | 10.2 dB | 11.3 % |
  | Lips only | 9.5 dB | 19.6 % |
  | Voiceprint only | 6.9 dB | 14.7 % |
  | All three | 10.9 dB | 10.0 % |
  | Mixture | — | 48.8 % |

  Below 15° of separation, the direction cue drops to 7.2 dB and lips give 7.7 dB. The full
  model runs at RTF 0.009 [21]. No code was released [21].
- **IsoNet (2026)** [22]: the user picks a face; a 4-mic array with a 9.4 cm aperture returns
  that person's speech. Results:
  - +4.85 dB SI-SDR over the mixture, +9.7 dB over oracle-steered delay-and-sum and
    +10.9 dB over oracle-steered MVDR.
  - The audio-spatial variant comes within 0.16 dB of the full model.
  - Simulation only; no code link [22].
- **3S-TSE** [23]: audio direction estimation, then a GSC beamformer, then a small network, for
  low compute. No numbers or code on the abstract page [23].
- **Toolkits (MIT):** `gss` (guided source separation driven by speaker-activity timing) and
  `pb_chime5`; `pyroomacoustics` (delay-and-sum/MVDR) [24]. The kiosk's Light-ASD activity
  could serve as GSS's activity input in the way MISP used oracle diarization [12]. This is a
  design inference and has not been tested.
- **Hardware (manufacturer pages):**
  - Seeed ReSpeaker XVF3800 USB 4-mic array: US$54.90 [25]. Circular 4-mic, AEC, DoA,
    "multi-beamforming", up to 5 m; firmware images for 16 kHz/6-channel or 48 kHz/2-channel
    [25]. No host command to steer a beam is documented [25].
  - ReSpeaker Mic Array v3.0 (the v2.0 URL redirects to it): US$64 [26].
  - miniDSP UMA-8/UMA-16 pages returned HTTP 403, so no price is given.
  - No manufacturer page for a shotgun mic was checked.

## 4. Vietnamese AV data and lipreading

- **ViCocktail** (Interspeech 2025) [27]:
  - 269 h of training video from YouTube talk shows and vlogs, from 2,375 speakers (2,475 in
    the text), plus a 2 h test set from 36 speakers.
  - 96×96 Dlib mouth crops; frame rate not stated.
  - Test splits at −5…10 dB with 1–2 interfering speakers.
  - The HF dataset card and the model card state no licence [27].
- **Sentence-level Vietnamese VSR** (ResNet3D + Zipformer, Wiley MSE 2025) [38]: 27.14 % WER
  on single-speaker tasks. Dataset availability: not found.
- **VLSP 2025** shared tasks are audio or text only; no AV task was found [40].
- **Does fine-tuning on a little target-language data help?**
  - Sato et al. adapted on a small set of real Japanese recordings, and SDR on real mixtures
    "improved significantly" [18].
  - An AVSEC-3 paper claims an English-trained AVSE model "can generalize well" to Mandarin,
    with no numbers given [11].
  - ViCocktail fine-tuned English AV models on 269 h of Vietnamese [27].
  - The REAL-TSE finding in [1] (real-data adaptation always helped) points the same way.
  - No study with a few hours of Vietnamese for AV-TSE was found.

## 5. Same or similar voice

- **Multimodal SpeakerBeam** (LRS3 mixtures, Facenet features at 25 fps) [17]. SDR in dB:

  | Clue | Different gender | Same gender |
  |---|---|---|
  | Audio clue | 9.8 | 6.8 |
  | Visual clue | 9.4 | 7.1 |
  | Both | 10.7 | 9.1 |

  Combining the clues helps most for same-gender mixtures [17].
- **VoiceVector** [20] (LRS3 2-speaker mixtures with noise). SDR in dB:

  | Enrolment vector built from | SDR |
  |---|---|
  | Clean audio | 14.4 |
  | Lips only | 11.1 |
  | Lips + face | 12.0 |
  | Noisy audio only | 6.3 |
  | Noisy audio + lips | 13.7 |

  Negative vectors of the other speaker add 13.8 → 14.5 dB [20]. Lips alone are weaker than a
  clean voiceprint. They rescue a noisy enrolment.
- **Occlusion.** Afouras et al. and Sato et al. combine lips with a voice clue, so the system
  falls back to the voice when the mouth is occluded [19][18].
- **Real-world challenge.** Similar voices are untested and called "an open question" [2].
- **Same speaker.** No study of mixtures of the same speaker's own utterances was found. The
  kiosk's 0–20 % result for that case [1] may reflect a staged test rather than real guests.

## 6. Low frame rate (12–15 fps)

- Every AV model checked here expects 25 fps: [2], [3], [10], [14] and [31].
- A large VSR data pipeline discarded clips below 23 fps [39].
- Common alignment practice is to repeat video frames or use nearest-neighbour upsampling to the
  audio rate [17][21]. The kiosk's 15 → 25 fps repetition follows it.
- **Robustness methods found:**
  - Frame-drop, freeze and blackout augmentation in training [3][2].
  - Decoder modality dropout (mWhisper-Flamingo) [31].
  - Decoupled attribution, where video never enters the separator [7].
  - Memory of the speaker's identity (MoMuSE, in [1]).
- No AV-TSE or AVSR study at 15 fps was found. The only figure below 25 fps is 12.5 fps in
  [1].

## Stage 0 result: TIGER separate-then-select — NO-GO (2026-11-14)

Plan `docs/superpowers/plans/2026-11-14-stage0-separate-then-select.md`; harness and outputs in
`output/separate-select-2026-11-14/` (git-ignored). 72 cases (12 staff order utterances x TTS /
real people / same person x 0 and +6 dB), TIGER-speech (MIT code, Apache-2.0 weights) on rolling
windows, guest stream picked per hop by voiceprint, mouth/loudness correlation, SyncNet, or a mix;
design C (the mix outside detected overlap). Scored with PhoWhisper-large as before.

| Method | Trend understood (ok) | CER | wrong stream | false overlap (solo) | delay |
|---|---|---|---|---|---|
| mix | 0.21 | 0.55 | — | — | 0 |
| BSRNN (today) | 0.26 | 0.46 | — | — | ~1.2 s |
| Falcon-Big (34 cases) | 0.38 | 0.43 | — | — | — |
| TIGER w4/h0.48, voice+mouth+SyncNet | **0.38** | 0.40 | 0.26 | 0.47 | 1.19 s |
| TIGER w2/h0.24, voice | 0.35 | 0.42 | 0.23 | 0.49 | 0.59 s |
| TIGER w2/h0.24, SyncNet only | 0.24 | 0.50 | 0.04 (abstains 91 %) | 0.49 | 0.59 s |

Limits: ok >= BSRNN + 0.10 (0.364), wrong stream <= 5 %, false overlap <= 2 %, delay <= 0.6 s.
No configuration met all four (VERDICT: NO-GO).
- Picking the guest's stream helps understanding: the best configurations reach Falcon-Big's
  0.38 (+12 points over BSRNN) with lower CER and leak.
- The overlap detector (two TIGER streams within 10 dB) fires on about half of solo speech
  (0.47-0.51): TIGER always returns two streams and the second holds café noise and residue.
  Under design C that would replace the guest's own audio half the time.
- Wrong picks are 23-30 % of judged decisions, mostly with the same-voice talker (~59 %); the
  voiceprint works for different voices (~4 % on TTS). SyncNet is rarely decisive (abstains up
  to 91 %); the mouth/loudness cue alone is the weakest.
- TIGER takes 228 ms per 2 s window (465 ms per 4 s) on the RTX 3060: the only configuration
  within 0.6 s keeps the GPU ~95 % busy if it runs continuously.
- What would have to change for a retry: a real overlap detector (e.g. a separator that reports
  who speaks when, such as pyannote PixIT, gated), a stronger lip cue for same-voice talkers, and
  a separator several times faster. Evidence limits: one speaker, synthetic other voices.

## Not found / uncertain

- **AVSEC.** The official AVSEC-1…4 results pages are unreachable (DNS failure), and no
  overview paper with rankings was found.
- **ISCSLP 2026.** The leaderboard (avse.renwenze.com) was not read. Rankings come from the
  paper [2] and DAVE's card [7]. Data licence: not stated [4].
- **Causality and latency** of AITD, audioman, DAVE/TIGER, Swift-Net and AVSEMamba: not stated.
- **DAVE and TIGER licences:**
  - DAVE: licences of the cue models (SyncNet, StableSyncNet, WeSpeaker CN-Celeb, FAN) and of
    AliMeeting/AISHELL-4; whether the released checkpoint itself saw MISP-Meeting data.
  - TIGER: the code licence is inconsistent between MIT and Apache [8]; EchoSet's licence is
    not stated.
- **Weights or licences not found:** RAVEN, Swift-Net, IsoNet, 3S-TSE, Gu et al., AITD,
  audioman and streaming AVSR [37].
- **Falcon-Big:** `JusperLee/Falcon` lists only `falcon.pt` (47.2 MB); the weights are in a
  separate repo, `JusperLee/Falcon-Big` (`falcon-big.pt`, 49.6 MB), which the kiosk's offline test
  downloaded on 2026-11-14 through Falcon Studio's runtime (correction by the main session). That
  repo's own licence tag was not checked; the Falcon README covers "the released weights".
- **ViCocktail:** the dataset, model and code licences are all unstated. Its fps is unstated.
- **Hardware:** miniDSP prices (HTTP 403); the XVF3800 USB channel map and beam-steering
  commands.
- **Same-speaker mixtures and 15 fps:** no AV-TSE study found for either.

## References

1. Earlier note: `docs/research/tse-replacement-models-2026-11-13.md` (this repo)
2. ISCSLP 2026 Real-World AVSE Challenge, arXiv 2608.23759 v3: https://arxiv.org/html/2608.23759v3
3. Real-World AVSE baseline repo (Apache-2.0): https://github.com/Real-World-AVSE/Baseline
4. Challenge site: https://real-world-avse.github.io/
5. DAVE paper, arXiv 2608.09288: https://arxiv.org/abs/2608.09288
6. DAVE code, LICENSE and cue list: https://github.com/TaurenMountain/DAVE
7. DAVE weights card (leaderboard, training pool): https://huggingface.co/TaurenMountain/DAVE
8. TIGER repo and weights: https://github.com/JusperLee/TIGER, https://huggingface.co/JusperLee/TIGER-speech (paper https://arxiv.org/abs/2410.01469)
9. Separate First, Then Associate, arXiv 2608.14812: https://arxiv.org/abs/2608.14812
10. AVSEMamba (AVSEC-4), arXiv 2508.13624: https://arxiv.org/html/2508.13624v2
11. AVSEC-3 proceedings: https://www.isca-archive.org/avsec_2024/ (cross-lingual: https://www.isca-archive.org/avsec_2024/dashtipour24_avsec.html; real-time: https://www.isca-archive.org/avsec_2024/gogate24_avsec.html)
12. MISP 2023 AVTSE challenge, arXiv 2309.08348: https://arxiv.org/html/2309.08348
13. NPU-MSXF MISP 2023 system, arXiv 2401.03697: https://arxiv.org/html/2401.03697
14. RAVEN paper and repo: https://arxiv.org/html/2507.21448v2, https://github.com/Bose/RAVEN
15. RAVEN live demo paper: https://arxiv.org/abs/2509.20741
16. Swift-Net, arXiv 2506.06689: https://arxiv.org/abs/2506.06689
17. Ochiai et al., Multimodal SpeakerBeam, Interspeech 2019: https://www.isca-archive.org/interspeech_2019/ochiai19_interspeech.html
18. Sato et al., Multimodal attention fusion for TSE: https://arxiv.org/abs/2102.01326
19. Afouras et al., My lips are concealed: https://arxiv.org/abs/1907.04975
20. Rahimi et al., VoiceVector: https://www.robots.ox.ac.uk/~vgg/publications/2024/Rahimi24/rahimi24.pdf
21. Gu et al., Multi-modal multi-channel target speech separation (JSTSP): https://arxiv.org/abs/2003.07032
22. IsoNet, arXiv 2605.14736: https://arxiv.org/abs/2605.14736
23. 3S-TSE, arXiv 2312.10979: https://arxiv.org/abs/2312.10979
24. GSS and beamforming toolkits (MIT): https://github.com/desh2608/gss, https://github.com/fgnt/pb_chime5, https://github.com/LCAV/pyroomacoustics
25. ReSpeaker XVF3800 product page and wiki: https://www.seeedstudio.com/ReSpeaker-XVF3800-USB-Mic-Array-p-6488.html, https://wiki.seeedstudio.com/respeaker_xvf3800_introduction/
26. ReSpeaker Mic Array v3.0: https://www.seeedstudio.com/ReSpeaker-Mic-Array-v3-0.html
27. ViCocktail paper, repo, data and model: https://arxiv.org/html/2506.04635v1, https://github.com/nguyenvulebinh/viCocktail, https://huggingface.co/datasets/nguyenvulebinh/ViCocktail, https://huggingface.co/nguyenvulebinh/AV-HuBERT-CTC-Attention-VI
28. Cocktail-Party AVSR paper, repo (LICENSE CC BY-NC 4.0) and weights: https://arxiv.org/html/2506.02178v1, https://github.com/nguyenvulebinh/AVSRCocktail, https://huggingface.co/nguyenvulebinh/AVSRCocktail
29. CHiME-9 MCoRec benchmark, arXiv 2510.23276: https://arxiv.org/abs/2510.23276
30. Auto-AVSR repo (licence section, model zoo): https://github.com/mpc001/auto_avsr
31. Whisper-Flamingo repo (BSD-3) and mWhisper-Flamingo paper: https://github.com/roudimit/whisper-flamingo, https://arxiv.org/html/2502.01547
32. MuAViC LICENSE (CC BY-NC 4.0): https://github.com/facebookresearch/muavic
33. AV-HuBERT licence agreement: https://github.com/facebookresearch/av_hubert/blob/main/LICENSE
34. Llama-AVSR paper and repo: https://arxiv.org/abs/2409.12319, https://github.com/umbertocappellazzo/Llama-AVSR
35. MMS-LLaMA paper and repo (LICENSE CC BY-NC 4.0): https://arxiv.org/abs/2503.11315, https://github.com/JeongHun0716/MMS-LLaMA
36. Zero-AVSR paper and repo (LICENSE.md CC BY-NC 4.0): https://arxiv.org/html/2503.06273v2, https://github.com/JeongHun0716/zero-avsr
37. Streaming AVSR with alignment regularization: https://arxiv.org/abs/2211.02133
38. Vietnamese sentence-level VSR (ResNet3D + Zipformer): https://doi.org/10.1155/mse/2087573
39. Large-scale visual speech recognition (frame-rate filtering): https://arxiv.org/abs/1807.05162
40. VLSP 2025 proceedings: https://aclanthology.org/2025.vlsp-1/

# AV_MossFormer2_TSE_16K model code (vendored)

- Source: ClearerVoice-Studio, <https://github.com/modelscope/ClearerVoice-Studio>,
  PyPI package `clearvoice` 0.1.2, directory `clearvoice/models/av_mossformer2_tse/`
  (not its `faceDetector/`: the kiosk's `Visual/` supplies the lip crops).
- License: Apache License 2.0 (package metadata `License-Expression: Apache-2.0`).
  `visual_frontend.py` keeps its own notice, Copyright 2020 Smeet Shah, MIT License.
  The mossformer blocks come from the same lineage as `tse/mossformer2/SOURCE.md` names
  (SpeechBrain `dual_path.py`, Apache-2.0; lucidrains' FLASH-pytorch, MIT).
- Files: `av_mossformer2.py`, `visual_frontend.py`, `__init__.py`, `mossformer/__init__.py`,
  `mossformer/utils/{__init__,conv_module,fsmn,normalization,one_path_flash_fsmn,Transformer}.py`.
- Changes from upstream: a header naming this source on each file; relative imports made
  absolute (`audio.infrastructure.tse.av_mossformer2.*`, required by `tests/test_architecture.py`);
  the unused `import torchaudio` dropped from `av_mossformer2.py`. 2026-12-06, for fp16
  (`tests/infrastructure/test_av_mossformer2_numerics.py`): `overlap_and_add` builds its frame
  indices as int64 on the signal's own device (upstream gave them the signal's dtype, wrong in
  fp16 above 2048, and copied them to `.cuda()` on every call); `FLASH_ShareA_FFConvM.forward`
  in `mossformer/utils/Transformer.py` runs `cal_attention` in fp32 with autocast off (its
  relu(q.k)^2 and whole-sequence sums overflow fp16). Both leave fp32 results bit-identical.
  Nothing else; upstream style kept, so the directory is excluded from ruff in
  `Audio/pyproject.toml`. The separator's tests inject a fake model.
- Upstream sha256 (clearvoice 0.1.2 wheel):
  - `av_mossformer2.py` 61a7f143eb321dba8197cb5767b871b29bd102a3ccbdb7365d79a285362c244a
  - `visual_frontend.py` 369e037b2d0c970875aba6b9859871626f0a16d249b6e0e8440d305a6c4499d4
  - `__init__.py`, `mossformer/__init__.py`, `mossformer/utils/__init__.py` (empty)
    e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855
  - `mossformer/utils/conv_module.py` 33b73cb4a4d9c8673bb0135b0f434a8257a12fbc1c1f12758e62fa19ba2a1253
  - `mossformer/utils/fsmn.py` a92c13d8fb7dd13a5507af405fe8f617908b46587c76f8055dad52743d378660
  - `mossformer/utils/normalization.py` 82d62ffefafa82b0737204a88af8a7877f8c21c72f4e460a45c047cdd70087ce
  - `mossformer/utils/one_path_flash_fsmn.py` 5c1927c9f1438940e8c83f72e4c17d7f55dc1ff9d055bb5091de1085fa9005a5
  - `mossformer/utils/Transformer.py` 9d52851fa69c5ba0b9099d920853ed15dcb172f9f831e36dfeb2edc27be7327c
- Runtime dependencies: torch, einops, `rotary-embedding-torch` (as `tse/mossformer2`).
- Weights: `alibabasglab/AV_MossFormer2_TSE_16K` `last_best_checkpoint.pt` (state dict key `model`,
  `module.` prefixes), kept untracked at `.runtime/models/av_mossformer2_tse_16k/` with a sha256
  manifest.
- Used by `audio.infrastructure.tse.av_mossformer2_separator.AvMossFormer2Separator`, built with
  ClearVoice's `AV_MossFormer2_TSE_16K.yaml` network values (lip cue, resnet18, `emb_size 256`;
  mossformer2 audio network, 24 intra layers, `encoder_out_nchannels 512`).

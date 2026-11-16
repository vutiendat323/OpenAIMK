# MossFormer2_SS_16K model code (vendored)

- Source: ClearerVoice-Studio, <https://github.com/modelscope/ClearerVoice-Studio>,
  PyPI package `clearvoice` 0.1.2, directory `clearvoice/models/mossformer2_ss/`.
- License: Apache License 2.0 (package metadata `License-Expression: Apache-2.0`).
  `mossformer2.py` is itself modified from SpeechBrain's `dual_path.py` (Apache-2.0);
  `mossformer2_block.py` from lucidrains' FLASH-pytorch (MIT); `layer_norm.py` keeps its
  Northwestern Polytechnical University copyright line.
- Files: `mossformer2.py`, `mossformer2_block.py`, `conv_module.py`, `fsmn.py`,
  `layer_norm.py`, `__init__.py`.
- Changes from upstream: a header naming this source on each file; relative imports made
  absolute (`audio.infrastructure.tse.mossformer2.*`, required by `tests/test_architecture.py`);
  the unused `from torchinfo import summary` dropped. Nothing else; upstream style kept, so the
  directory is excluded from ruff in `Audio/pyproject.toml`.
- Upstream sha256 (clearvoice 0.1.2 wheel):
  - `mossformer2.py` 66f14af8efc0758d8c79bd7d1054851558081c5f6f1150cdf133ae4b6ca9c442
  - `mossformer2_block.py` 2760c18c1eb68f8ba2f1160e9a46dc6adfbcb397a693dad27ae6e43e8a02faf0
  - `conv_module.py` b413aa0cb0df34742460a1f1af2e2cd1d2005900af8ac17e8de8675b8f80de86
  - `fsmn.py` 62c376b2708ac1c59853c13cbe9acb7ea011082c39f1a42e1af0f8213a00bb76
  - `layer_norm.py` d28fea41b3c5a2dd8bb7a1a8c1c97492fcc7eb88cc7b46283fc21e4dbf19f062
- Runtime dependencies: torch, einops, `rotary-embedding-torch` (0.9.2 in `Visual/.venv`;
  the 2026-11-16 evaluation ran 0.8.3).
- Weights: `alibabasglab/MossFormer2_SS_16K` `last_best_checkpoint.pt` (state dict key `model`),
  kept untracked at `.runtime/models/mossformer2_ss_16k/` with a sha256 manifest.
- Used by `audio.infrastructure.tse.mossformer2_separator.MossFormer2Separator`, built with
  ClearVoice's `MossFormer2_SS_16K.yaml` values: `encoder_embedding_dim 512`,
  `mossformer_sequence_dim 512`, `num_mossformer_layer 24`, `encoder_kernel_size 16`,
  `num_spks 2`.

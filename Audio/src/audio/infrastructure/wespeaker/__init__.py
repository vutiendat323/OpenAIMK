"""WeSpeaker / 3D-Speaker ONNX speaker embedding adapters."""

from .campp import CamPlusPlusEmbedder, kaldi_fbank_80

__all__ = ["CamPlusPlusEmbedder", "kaldi_fbank_80"]

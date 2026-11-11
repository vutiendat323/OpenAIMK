"""SyncNet lip-sync confidence (torch): is the audio the speech of the face in view?

Light-ASD is high whenever the mouth moves while anybody is heard; SyncNet compares the lip
movement with the audio itself (measured on the kiosk 2026-11-11, docs/PROGRESS.md). The network
and its weights are joonson/syncnet_python (code MIT, Joon Son Chung; the weights carry no stated
licence and stay local). One window is 1.52 s: 19 audio packets and 38 colour face views.
"""

from __future__ import annotations

import hashlib
import json
import os

import numpy as np
import torch
from torch import nn

from Visual.domain.lip_sync import confidence

SAMPLE_RATE = 16000
FRAMES = 38  # 25 per second
SAMPLES = FRAMES * 640  # 19 packets of 80 ms
_POSITIONS = FRAMES - 4  # five-frame positions in one window
_PAD_SAMPLES = 240  # so the MFCC has the 4 rows per frame every position needs


class SyncNetModel(nn.Module):
    """SyncNetModel.S of joonson/syncnet_python, layer for layer (state dict compatible)."""

    def __init__(self, features: int = 1024):
        super().__init__()
        c2, b2, relu, m2 = nn.Conv2d, nn.BatchNorm2d, nn.ReLU, nn.MaxPool2d
        self.netcnnaud = nn.Sequential(
            c2(1, 64, 3, 1, 1), b2(64), relu(True), m2((1, 1), (1, 1)),
            c2(64, 192, 3, 1, 1), b2(192), relu(True), m2((3, 3), (1, 2)),
            c2(192, 384, 3, padding=1), b2(384), relu(True),
            c2(384, 256, 3, padding=1), b2(256), relu(True),
            c2(256, 256, 3, padding=1), b2(256), relu(True), m2((3, 3), (2, 2)),
            c2(256, 512, (5, 4), padding=0), b2(512), relu(),
        )
        self.netfcaud = nn.Sequential(
            nn.Linear(512, 512), nn.BatchNorm1d(512), relu(), nn.Linear(512, features))
        self.netfclip = nn.Sequential(
            nn.Linear(512, 512), nn.BatchNorm1d(512), relu(), nn.Linear(512, features))
        c3, b3, m3 = nn.Conv3d, nn.BatchNorm3d, nn.MaxPool3d
        self.netcnnlip = nn.Sequential(
            c3(3, 96, (5, 7, 7), (1, 2, 2), 0), b3(96), relu(True), m3((1, 3, 3), (1, 2, 2)),
            c3(96, 256, (1, 5, 5), (1, 2, 2), (0, 1, 1)), b3(256), relu(True),
            m3((1, 3, 3), (1, 2, 2), (0, 1, 1)),
            c3(256, 256, (1, 3, 3), padding=(0, 1, 1)), b3(256), relu(True),
            c3(256, 256, (1, 3, 3), padding=(0, 1, 1)), b3(256), relu(True),
            c3(256, 256, (1, 3, 3), padding=(0, 1, 1)), b3(256), relu(True),
            m3((1, 3, 3), (1, 2, 2)),
            c3(256, 512, (1, 6, 6), padding=0), b3(512), relu(True),
        )

    def audio(self, x):
        return self.netfcaud(self.netcnnaud(x).flatten(1))

    def lips(self, x):
        return self.netfclip(self.netcnnlip(x).flatten(1))


def _check_manifest(model_path: str) -> None:
    manifest_path = model_path + ".json"
    if not os.path.isfile(manifest_path):
        raise FileNotFoundError(f"no manifest next to {model_path}: expected {manifest_path}")
    with open(manifest_path) as f:
        expected = json.load(f).get("sha256")
    digest = hashlib.sha256()
    with open(model_path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    if expected != digest.hexdigest():
        raise ValueError(f"{model_path} does not match sha256 in {manifest_path}")


class SyncNet:
    """Lip-sync confidence of one 1.52 s window. Not thread-safe: one worker calls it."""

    def __init__(self, model_path: str, device: str = "cpu", *, offset_frames: int = 0):
        from python_speech_features import mfcc  # optional; see requirements-asd.txt

        _check_manifest(model_path)
        self._mfcc = mfcc
        self._offset = int(offset_frames)
        self._device = torch.device(device)
        self._net = SyncNetModel().eval()
        self._net.load_state_dict(torch.load(model_path, map_location="cpu", weights_only=True))
        self._net.to(self._device)
        print(f"[sync] SyncNet on {self._device}, offset {self._offset:+d} frames")

    def confidence(self, pcm16: np.ndarray, views: np.ndarray) -> float:
        if pcm16.shape != (SAMPLES,) or pcm16.dtype != np.int16:
            raise ValueError(f"pcm16 must be int16 ({SAMPLES},), got {pcm16.dtype} {pcm16.shape}")
        if views.shape != (FRAMES, 224, 224, 3) or views.dtype != np.uint8:
            raise ValueError(
                f"views must be uint8 ({FRAMES},224,224,3), got {views.dtype} {views.shape}")
        padded = np.concatenate([pcm16.astype(np.float64), np.zeros(_PAD_SAMPLES)])
        cepstra = self._mfcc(padded, SAMPLE_RATE).T.astype(np.float32)  # (13, rows)
        video = torch.from_numpy(views.transpose(3, 0, 1, 2).astype(np.float32))  # (3, T, H, W)
        sound = torch.from_numpy(cepstra)
        with torch.inference_mode():
            lip = self._net.lips(
                torch.stack([video[:, i:i + 5] for i in range(_POSITIONS)]).to(self._device))
            aud = self._net.audio(
                torch.stack([sound[None, :, i * 4:i * 4 + 20] for i in range(_POSITIONS)])
                .to(self._device))
        value = confidence(lip.float().cpu().numpy(), aud.float().cpu().numpy(),
                           offset=self._offset)
        if not np.isfinite(value):
            raise ValueError("lip-sync confidence is not finite")
        return value

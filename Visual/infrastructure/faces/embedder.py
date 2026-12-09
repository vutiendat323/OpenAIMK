"""
Face embedding extractor for ReID-assisted tracking.

Wraps an ONNX face-embedding model (mobilefacenet, ArcFace variant, etc.).
Follows the same patterns as SCRFDFaceDetector — ONNX Runtime session,
CUDA/CPU provider selection, batched inference.
"""

from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np
import onnxruntime as ort

from Visual.infrastructure.faces.align import align_arcface
from Visual.infrastructure.trt_session import input_name, tensorrt_fp16_session

# Faces per engine call: the TensorRT engine's profile ends here, so a crowd runs in chunks.
MAX_BATCH = 8


class FaceEmbedder:
    """Extract L2-normalized face embeddings for appearance-based tracking."""

    def __init__(
        self,
        model_path: str,
        device: str = "cpu",
        input_size: Tuple[int, int] = (112, 112),
        preprocess: str = "insightface",
        tensorrt_cache: Optional[str] = None,
    ):
        """
        Args:
            model_path: Path to ONNX face embedding model.
            device: "cpu" or "cuda".
            input_size: Model input (width, height). Default (112, 112).
            tensorrt_cache: CUDA only: run on a TensorRT fp16 engine kept in this directory
                (2026-12-06: two faces 5.26 -> 1.38 ms); the CUDA EP when TensorRT cannot.

        Raises:
            FileNotFoundError: If model_path does not exist.
        """
        import os

        if not os.path.isfile(model_path):
            raise FileNotFoundError(
                f"Face embedder model not found: {model_path}"
            )

        self._input_size = input_size  # (W, H)
        # Both InsightFace and CVLFace AdaFace take RGB scaled to [-1, 1].
        if preprocess not in ("insightface", "adaface"):
            raise ValueError(f"unknown embedder preprocess: {preprocess}")
        self._preprocess = preprocess

        if device == "cuda":
            self._providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
        else:
            self._providers = ["CPUExecutionProvider"]

        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 2

        self._session = None
        if device == "cuda" and tensorrt_cache:
            w, h = input_size
            self._session = tensorrt_fp16_session(
                model_path, opts, self._providers, tensorrt_cache,
                {input_name(model_path): ((1, 3, h, w), (2, 3, h, w), (MAX_BATCH, 3, h, w))},
                "embed")
        if self._session is None:
            self._session = ort.InferenceSession(
                model_path,
                sess_options=opts,
                providers=self._providers,
            )
        self._input_name = self._session.get_inputs()[0].name
        self._output_name = self._session.get_outputs()[0].name

        # Validate we got the expected provider
        actual_provider = self._session.get_providers()[0]
        if device == "cuda" and actual_provider not in (
                "TensorrtExecutionProvider", "CUDAExecutionProvider"):
            import logging
            logging.getLogger(__name__).warning(
                "CUDA requested but not available for embedder, "
                "using %s", actual_provider
            )

    def warmup(self) -> None:
        """Run dummy inference to warm CUDA kernels and allocate memory."""
        target_w, target_h = self._input_size
        dummy = np.zeros((target_h, target_w, 3), dtype=np.uint8)
        self.extract(dummy, [(0, 0, target_w, target_h)])

    def extract(
        self,
        frame_bgr: np.ndarray,
        bboxes: List[Tuple[float, float, float, float]],
        landmarks: Optional[Sequence] = None,
    ) -> List[np.ndarray]:
        """
        Extract L2-normalized embeddings for each bbox.

        Args:
            frame_bgr: BGR image (H, W, 3), uint8.
            bboxes: List of (x1, y1, x2, y2) in pixel coordinates.
            landmarks: Optional five-point landmarks per bbox (or None per face). A face with
                landmarks is aligned to the ArcFace template; one without is box-cropped.

        Returns:
            List of 1-D numpy arrays, one per bbox (same order),
            L2-normalized so cosine similarity is a dot product.
            Returns empty list when bboxes is empty.
        """
        if len(bboxes) == 0:
            return []

        target_w, target_h = self._input_size
        h, w = frame_bgr.shape[:2]

        crops = []
        for i, (x1, y1, x2, y2) in enumerate(bboxes):
            points = landmarks[i] if landmarks is not None and i < len(landmarks) else None
            if points is not None:
                try:
                    aligned = align_arcface(frame_bgr, points)
                except ValueError:
                    aligned = None
                if aligned is not None:
                    crops.append(self._normalize(aligned))
                    continue
            # Clamp to frame bounds
            x1_c = max(0, int(x1))
            y1_c = max(0, int(y1))
            x2_c = min(w, int(x2))
            y2_c = min(h, int(y2))

            if x2_c <= x1_c or y2_c <= y1_c:
                # Degenerate bbox — use a 1-pixel fallback
                x1_c, y1_c = 0, 0
                x2_c, y2_c = max(1, w), max(1, h)

            crop = frame_bgr[y1_c:y2_c, x1_c:x2_c]
            crop_resized = cv2.resize(
                crop, (target_w, target_h), interpolation=cv2.INTER_LINEAR
            )
            crops.append(self._normalize(crop_resized))

        # Batch: (N, H, W, 3) → (N, 3, H, W)
        batch = np.stack(crops, axis=0)
        batch = np.transpose(batch, (0, 3, 1, 2))  # NHWC → NCHW

        # Inference, at most MAX_BATCH faces per call
        embeddings = np.concatenate([
            self._session.run([self._output_name],
                              {self._input_name: batch[i:i + MAX_BATCH]})[0]
            for i in range(0, len(batch), MAX_BATCH)
        ], axis=0)  # (N, D)

        # L2-normalize each embedding
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        norms = np.maximum(norms, 1e-12)  # avoid div-by-zero
        embeddings = embeddings / norms

        return [embeddings[i].copy() for i in range(len(bboxes))]

    @staticmethod
    def _normalize(crop_bgr: np.ndarray) -> np.ndarray:
        """112x112 BGR uint8 -> RGB float32 in [-1, 1], HWC."""
        rgb = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2RGB).astype(np.float32)
        return (rgb - 127.5) / 127.5

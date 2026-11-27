"""Five-point face alignment to the ArcFace 112x112 template.

Recognition models (InsightFace ArcFace, AdaFace) are trained on faces warped so the eyes, nose
and mouth corners land on these fixed points; a plain box crop costs them accuracy.
"""

import cv2
import numpy as np

# Left eye, right eye, nose tip, left mouth corner, right mouth corner (SCRFD's order).
ARCFACE_DST = np.array(
    [[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655],
     [70.7299, 92.2041]],
    dtype=np.float32,
)


def align_arcface(frame_bgr: np.ndarray, landmarks5) -> np.ndarray:
    """The 112x112 BGR crop whose five landmarks sit on ARCFACE_DST (similarity transform)."""
    src = np.asarray(landmarks5, dtype=np.float32).reshape(5, 2)
    matrix, _ = cv2.estimateAffinePartial2D(src, ARCFACE_DST, method=cv2.LMEDS)
    if matrix is None:
        raise ValueError("landmarks do not define a face")
    return cv2.warpAffine(frame_bgr, matrix, (112, 112), borderValue=0.0)

"""Visual worker: server camera first, browser camera as a fallback."""

import glob
import logging
import os
import signal
import subprocess
import time
from pathlib import Path

# 2026-11-11: in low light the C920 lengthened exposure past one frame and fell to 15 fps
# (`exposure_dynamic_framerate` 1), with 60 Hz anti-flicker on 50 Hz mains. The camera forgets
# these controls on replug or reboot, so every successful open sets them again.
C920_CONTROLS = "exposure_dynamic_framerate=0,power_line_frequency=1"


def tune_camera(by_id_dir="/dev/v4l/by-id", run=subprocess.run):
    """Hold the C920 at its full frame rate with 50 Hz anti-flicker; failure only warns."""
    logger = logging.getLogger(__name__)
    for device in sorted(glob.glob(os.path.join(by_id_dir, "*C920*-video-index0"))):
        try:
            result = run(
                ["v4l2-ctl", "-d", device, f"--set-ctrl={C920_CONTROLS}"],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            logger.warning("C920 exposure controls not set on %s: %s", device, error)
            continue
        if result.returncode != 0:
            logger.warning(
                "C920 exposure controls not set on %s: %s", device, result.stderr.strip()
            )


def run_local_camera(state, cfg, router, open_source, tune=tune_camera):
    """Keep capturing locally; browser input remains available during retries."""
    logger = logging.getLogger(__name__)
    capture = None
    next_attempt = 0.0
    try:
        while state.running:
            if capture is None and time.monotonic() >= next_attempt:
                try:
                    capture = open_source(cfg.camera_id, cfg.camera_width, cfg.camera_height)
                    tune()
                except (RuntimeError, OSError) as error:
                    logger.warning("Local camera unavailable; browser fallback ready: %s", error)
                    next_attempt = time.monotonic() + 2.0
            if capture is None:
                time.sleep(0.05)
                continue
            success, frame = capture.read()
            if not success:
                logger.warning("Local camera stopped; retrying with browser fallback available")
                capture.release()
                capture = None
                next_attempt = time.monotonic() + 2.0
                continue
            router.local_frame(frame, time.time())
    finally:
        if capture is not None:
            capture.release()


def asd_tensorrt_cache(environ, root):
    """Light-ASD's TensorRT engine directory, or "" (CUDA EP) when `TREND_ASD_TENSORRT=0`.

    2026-11-21: 3.5 ms per ASD window on TensorRT fp32 against 8.8 ms on the CUDA EP, same labeled
    scores (output/asd-tensorrt-2026-11-21/). Without TensorRT, Visual warns and uses the CUDA EP.
    """
    if environ.get("TREND_ASD_TENSORRT", "").strip() == "0":
        return ""
    return str(root / ".runtime/models/light_asd_trt")


def capture_buffer(environ):
    """The operator's ASD capture (`VISION_ASD_CAPTURE_DIR`, staff only; off by default).

    Returns the recording buffer that keeps every audio packet, face crop and colour face view of
    a voice session for Visual/tools/asd_capture.py, or None when the switch is not set.
    """
    directory = environ.get("VISION_ASD_CAPTURE_DIR", "").strip()
    if not directory:
        return None
    from Visual.tools.asd_capture import RecordingAVBuffer

    return RecordingAVBuffer(directory)


def main():
    from Visual.application.camera_router import CameraRouter
    from Visual.application.read_qr import QrScan
    from Visual.application.state import SharedState
    from Visual.config import Config
    from Visual.infrastructure.camera import open_camera
    from Visual.infrastructure.qr.zxing_reader import ZxingQrReader
    from Visual.main import build_models, start_workers
    from Visual.presentation.ws_server import VisionWSServer

    root = Path(__file__).resolve().parent.parent
    logging.basicConfig(level=logging.WARNING)
    cfg = Config(
        ws_port=9877,
        asd_provider="light_asd",
        asd_model_path=str(root / ".runtime/models/light_asd.onnx"),
        asd_tensorrt_cache=asd_tensorrt_cache(os.environ, root),
        # Lip sync beside ASD (2026-11-11); TREND_LIP_SYNC=0 turns it off. Optional: without the
        # weights Visual starts without it.
        sync_provider="none" if os.environ.get("TREND_LIP_SYNC", "").strip() == "0" else "syncnet",
        sync_model_path=str(root / ".runtime/models/syncnet_v2.model"),
        metric3d_input_size=(308, 532),
        use_calibration=False,
        use_undistort=False,
    )
    state = SharedState(cfg.mouth_scale)
    capture = capture_buffer(os.environ)
    if capture is not None:
        state.asd = capture
        print(
            "Kiosk Visual: ASD capture ON (records faces and audio of voice sessions)", flush=True
        )
    models = build_models(cfg)
    missing = [name for name, model in models.items() if model is None and name != "lip_sync"]
    if missing:
        raise RuntimeError("required_visual_models_unavailable: " + ", ".join(missing))
    start_workers(state, cfg, models)
    router = CameraRouter(
        state,
        width=cfg.camera_width,
        height=cfg.camera_height,
        remote_hfov_deg=cfg.remote_camera_hfov_deg,
        stale_after_secs=cfg.remote_camera_stale_secs,
        steady_frames=cfg.remote_camera_steady_frames,
        prefer_local=True,
    )
    server = VisionWSServer(
        state,
        host="127.0.0.1",
        port=9877,
        cfg=cfg,
        router=router,
        qr=QrScan(ZxingQrReader()),
    )
    server.start()

    def stop(*_):
        state.running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    print(
        "Kiosk Visual ready; server camera primary, browser fallback via 127.0.0.1:9877", flush=True
    )
    run_local_camera(state, cfg, router, open_camera)


if __name__ == "__main__":
    main()

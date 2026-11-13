"""The guest's own camera (device mode) over WebRTC.

The browser sends its camera as a WebRTC video track instead of JPEG packets on the
kiosk socket. The API decodes the track (aiortc), keeps at most 15 frames per second
(Visual analyses at most 15) and encodes each kept frame as a 640x480 JPEG, so Visual's
interface does not change. 30 fps (2026-11-05) made every connection's video stop after
about one second, so the device camera stays at 15.
"""

import asyncio
import logging
import time
from fractions import Fraction

import av
from aiortc import RTCConfiguration, RTCPeerConnection, RTCSessionDescription
from aiortc.jitterbuffer import JitterBuffer
from aiortc.mediastreams import MediaStreamError
from aiortc.utils import uint16_add

WIDTH, HEIGHT = 640, 480
MAX_FPS = 15
# Keep a frame when at least this long has passed since the last kept frame; the
# small margin keeps a 15 fps camera at 15 fps despite timing jitter.
MIN_INTERVAL = 1 / MAX_FPS - 0.005
# The same for frames paced on the camera's own timestamps, whose spacing wobbles by a few ms:
# a 30 fps camera still gives every other frame, a 15 fps one gives every frame.
SENDER_MIN_INTERVAL = 0.8 / MAX_FPS
JPEG_QSCALE = 5  # fixed quality (lower is better); ~0.7 ms per 640x480 frame
MAX_JPEG_BYTES = 256000  # the kiosk camera path accepts at most this size
RECEIVING_WINDOW = 1.0  # seconds without a frame before the socket fallback resumes
# A connection that stays up while its video stops (2026-11-05: 34 frames, then none for
# minutes) is dropped after this long; the browser then reconnects it, socket JPEGs meanwhile.
STALL_SECONDS = 2.0
# Pauses of at least this many ms are kept with their clock time (the last GAPS_KEPT), to line up
# with the network's latency (2026-11-13: three stalls in 4.5 min from a laptop, cause unknown).
GAP_MS = 500
# Frames held behind a lost packet are skipped after this long, and a keyframe asked for.
HOLD_SECONDS = 0.3
GAPS_KEPT = 20


class CameraJitterBuffer(JitterBuffer):
    """aiortc's video buffer, skipping frames held behind a lost packet after HOLD_SECONDS.

    aiortc holds every frame behind a packet that is lost for good until `capacity` packets have
    passed, then skips them and asks for a keyframe. 2026-11-13 (a laptop over the internet, run C,
    output/camera-fps-2026-11-13): every 0.7-2 s video pause was such a hold, at times the laptop's
    pings were lost too; the resend was lost as well. This buffer does the same skip, after
    HOLD_SECONDS instead (a resend normally arrives within tens of ms), and records each skip."""

    def __init__(self, on_skip, clock=time.monotonic, capacity=128):
        super().__init__(capacity=capacity, is_video=True)
        self.on_skip, self.clock = on_skip, clock
        self.out_at = None  # when the last frame left the buffer

    def _hole(self):
        """Position of a missing packet that newer packets wait behind, else None."""
        hole = None
        for count in range(self.capacity):
            packet = self._packets[(self._origin + count) % self.capacity]
            if packet is None and hole is None:
                hole = count
            elif packet is not None and hole is not None:
                return hole
        return None

    def add(self, packet):
        now = self.clock()
        if self.out_at is None:
            self.out_at = now
        overflow = False
        if self._origin is not None:
            delta = uint16_add(packet.sequence_number, -self._origin)
            misorder = uint16_add(self._origin, -packet.sequence_number)
            overflow = misorder >= delta and delta >= self.capacity
        pli, frame = super().add(packet)
        held = now - self.out_at
        if frame is None and not overflow and held > HOLD_SECONDS and self._origin is not None:
            hole = self._hole()
            if hole is not None:
                # As aiortc does on overflow: drop through the incomplete frame, ask for a keyframe.
                if self.smart_remove(hole + 1):
                    self._origin = packet.sequence_number
                frame, pli, overflow = self._remove_frame(packet.sequence_number), True, True
        if overflow:
            self.on_skip({"at": time.strftime("%H:%M:%S"), "held_ms": round(held * 1000, 1)})
        if frame is not None or overflow:
            self.out_at = now
        return pli, frame


def frame_time(frame, arrived):
    """(seconds, minimum spacing): the camera's capture time of the frame, else its arrival."""
    if frame.pts is not None and frame.time_base:
        return float(frame.pts * frame.time_base), SENDER_MIN_INTERVAL
    return arrived, MIN_INTERVAL


class CameraPeer:
    """One browser connection that sends the guest's camera."""

    def __init__(self, on_jpeg, clock=time.monotonic):
        self.on_jpeg = on_jpeg
        self.clock = clock
        self.pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
        self.reader = None
        self.encoder = None
        self.last_frame_at = None
        self.last_kept_at = None
        self.track_at = None  # when the video track began to be read
        self.metrics = {
            "frames": 0,
            "forwarded": 0,
            "send_errors": 0,
            "oversize": 0,
            "max_gap_ms": 0,
            "gaps": [],
            "skips": [],
        }

        @self.pc.on("connectionstatechange")
        def on_state():
            # Evidence for a camera that stops after a few frames (2026-11-05).
            self.metrics["state"] = self.pc.connectionState
            if self.pc.connectionState in ("failed", "closed", "disconnected"):
                logging.getLogger(__name__).warning(
                    "Device camera connection %s at %s after %s frames",
                    self.pc.connectionState,
                    time.strftime("%H:%M:%S"),
                    self.metrics["frames"],
                )

        @self.pc.on("track")
        def on_track(track):
            if track.kind == "video" and self.reader is None:
                self.reader = asyncio.create_task(self.read(track))

    def _skipped(self, skip):
        self.metrics["skips"] = [*self.metrics["skips"][-(GAPS_KEPT - 1) :], skip]

    async def answer(self, sdp):
        await self.pc.setRemoteDescription(RTCSessionDescription(sdp, "offer"))
        for transceiver in self.pc.getTransceivers():
            receiver = transceiver.receiver
            if transceiver.kind == "video" and hasattr(receiver, "_RTCRtpReceiver__jitter_buffer"):
                # Before any packet arrives (DTLS is not up yet); see CameraJitterBuffer.
                receiver._RTCRtpReceiver__jitter_buffer = CameraJitterBuffer(self._skipped)
        if not any(t.kind == "video" for t in self.pc.getTransceivers()):
            raise ValueError("camera_offer_without_video")
        await self.pc.setLocalDescription(await self.pc.createAnswer())
        if not any(
            t.kind == "video" and t.currentDirection in ("recvonly", "sendrecv")
            for t in self.pc.getTransceivers()
        ):
            raise ValueError("camera_offer_not_receivable")
        return self.pc.localDescription.sdp

    @property
    def connected(self):
        return self.pc.connectionState == "connected"

    def receiving(self):
        """True while video frames keep arriving; the socket JPEG path then stays idle."""
        return (
            self.last_frame_at is not None and self.clock() - self.last_frame_at < RECEIVING_WINDOW
        )

    def stalled(self, now):
        """True when this connection's video gave no frame for STALL_SECONDS.

        That includes a track that ended (2026-11-05: it ended after 34 frames each time
        while the page still counted the connection as up, so no camera reached Visual)."""
        since = self.last_frame_at if self.last_frame_at is not None else self.track_at
        return self.reader is not None and since is not None and now - since > STALL_SECONDS

    def encode(self, frame):
        if self.encoder is None:
            encoder = av.CodecContext.create("mjpeg", "w")
            encoder.width, encoder.height, encoder.pix_fmt = WIDTH, HEIGHT, "yuvj420p"
            encoder.time_base = Fraction(1, MAX_FPS)
            encoder.qmin = encoder.qmax = JPEG_QSCALE
            self.encoder = encoder
        image = frame.reformat(format="yuvj420p", width=WIDTH, height=HEIGHT)
        return b"".join(bytes(packet) for packet in self.encoder.encode(image))

    async def read(self, track):
        metrics = self.metrics
        self.track_at = self.clock()
        try:
            await self._read(track, metrics)
        except MediaStreamError:
            metrics["track_ended"] = True
            logging.getLogger(__name__).warning(
                "Device camera track ended at %s after %s frames (connection %s)",
                time.strftime("%H:%M:%S"),
                metrics["frames"],
                self.pc.connectionState,
            )

    async def _read(self, track, metrics):
        while True:
            frame = await track.recv()
            now = self.clock()
            metrics["frames"] += 1
            if self.last_frame_at is not None:
                gap = round((now - self.last_frame_at) * 1000, 1)
                metrics["max_gap_ms"] = max(metrics["max_gap_ms"], gap)
                if gap >= GAP_MS:
                    metrics["gaps"] = [
                        *metrics["gaps"][-(GAPS_KEPT - 1) :],
                        {"at": time.strftime("%H:%M:%S"), "ms": gap},
                    ]
            self.last_frame_at = now
            # Pace on when the camera captured the frame (its RTP timestamp), not on when the frame
            # arrived: over the internet frames arrive unevenly, and one that came less than 62 ms
            # after the previous was dropped (2026-11-13: 12 fps reached Visual of 14.9 received).
            stamp, spacing = frame_time(frame, now)
            if self.last_kept_at is not None and 0 <= stamp - self.last_kept_at < spacing:
                continue
            self.last_kept_at = stamp
            jpeg = await asyncio.to_thread(self.encode, frame)
            if len(jpeg) > MAX_JPEG_BYTES:
                metrics["oversize"] += 1
                continue
            try:
                await self.on_jpeg(jpeg)
            except Exception:
                # Visual may be reconnecting; the next frame tries again.
                metrics["send_errors"] += 1
                continue
            metrics["forwarded"] += 1

    async def close(self):
        if self.reader is not None:
            self.reader.cancel()
            await asyncio.gather(self.reader, return_exceptions=True)
            self.reader = None
        await self.pc.close()

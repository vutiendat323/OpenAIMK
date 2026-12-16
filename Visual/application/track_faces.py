"""Track faces: SCRFD -> ByteTrack -> PnP distance, reported to the Scene.

Handed the models it runs -- it never builds them -- so the loop runs in a
test with stand-ins.  main.py builds the real models and starts the thread.
"""

import time

import numpy as np

from Visual.application.active_speaker import prepare_face_crop, prepare_face_view
from Visual.application.ports import Embedder, FaceDetector, LipReader, Tracker
from Visual.application.state import SharedState
from Visual.config import Config
from Visual.domain.active_speaker import MAX_EXTRA_TRACKS
from Visual.domain.geometry import face_distance, iou

EXTRA_ASD_NEAR_M = 1.5


def _new_face_line(record: dict) -> str:
    """One console line per new id, numbers only: what it came closest to (resume check)."""
    def near(kind, tid, cos, extra):
        return f"{kind}=none" if tid is None else f"{kind}={tid} cos={cos:.3f} {extra}"
    lost = near("lost", record["lost_id"], record["lost_cos"],
                f"after={record['lost_for']:.1f}s" if record["lost_id"] is not None else "")
    kept = near("kept", record["kept_id"], record["kept_cos"],
                f"unseen={record['kept_unseen']}f" if record["kept_id"] is not None else "")
    return (f"[track] {time.strftime('%H:%M:%S')} new face id={record['id']} "
            f"resumed={'yes' if record['resumed'] else 'no'} {lost} {kept}")


def _track_loop(state: SharedState, cfg: Config, face_detector: FaceDetector,
                tracker: Tracker, embedder: Embedder | None = None,
                lip_reader: LipReader | None = None) -> None:
    """Detect, track and measure faces, and report each update to the Scene.

    *face_detector* has ``detect(frame) -> [FaceDetection]``; *tracker* has
    ``update(dets, embeddings=...)`` and ``active_tracks``; *embedder*, when
    given, has ``extract(frame, boxes)`` for appearance ReID.
    """
    min_period = 1.0 / cfg.track_max_fps if cfg.track_max_fps > 0 else 0.0
    configured = (cfg.camera_fx, cfg.camera_fy, cfg.camera_cx, cfg.camera_cy)
    matrix_for = None
    source = None

    last_asd_seq = None

    while state.running:
        snapshot = state.get_frame_snapshot()
        if snapshot is None:
            time.sleep(0.002)
            continue
        frame, frame_seq, frame_ts = snapshot
        # Tracks, distances and mouths belong to one camera: start clean when
        # the router switches between the C920 and a remote camera.
        frame_source = state.frame_source()
        if frame_source != source:
            if source is not None:
                tracker.clear()
                state.scene.reset()
                last_asd_seq = None
            source = frame_source
        # A remote camera publishes its own intrinsics; the C920 publishes none.
        intrinsics = state.frame_intrinsics() or configured
        if intrinsics != matrix_for:
            fx, fy, cx, cy = intrinsics
            camera_matrix = np.array([[fx, 0.0, cx], [0.0, fy, cy], [0.0, 0.0, 1.0]])
            matrix_for = intrinsics

        t0 = time.perf_counter()
        try:
            face_dets = face_detector.detect(frame)
        except Exception as e:
            print(f"[track] SCRFD error: {e}")
            face_dets = []

        dets = [d.to_tracker_tuple() for d in face_dets]

        track_embs = None
        if embedder is not None and dets:
            try:
                track_embs = embedder.extract(frame, [(d[0], d[1], d[2], d[3]) for d in dets],
                                              landmarks=[d.landmarks for d in face_dets])
            except Exception as e:
                print(f"[track] embedder error: {e}")

        if state.take_face_forget() and hasattr(tracker, "forget_lost"):
            tracker.forget_lost()
        tracked = tracker.update(dets, embeddings=track_embs)
        if hasattr(tracker, "gallery"):
            galleries = {}
            for t in tracker.active_tracks:
                gallery = tracker.gallery(t.id)
                if gallery is not None:
                    galleries[t.id] = gallery
            state.publish_embeddings(galleries)
            state.face_resumes = getattr(tracker, "resumes", 0)
        if hasattr(tracker, "take_new_faces"):
            for record in tracker.take_new_faces():
                print(_new_face_line(record), flush=True)

        # Distance from face geometry, at tracker rate, only for tracks a
        # detection confirmed this frame: a coasting box has no landmarks.
        face_distances = {}
        face_landmarks = {}
        confirmed = []  # (box area, track id, detection box)
        for t in tracker.active_tracks:
            if t.time_since_update or not face_dets:
                continue
            det = max(face_dets, key=lambda d: iou(d.bbox, t.bbox))
            if iou(det.bbox, t.bbox) < 0.5:
                continue
            if det.landmarks is not None:
                face_landmarks[t.id] = [[float(x), float(y)] for x, y in det.landmarks]
            x1, y1, x2, y2 = det.bbox[:4]
            confirmed.append(((x2 - x1) * (y2 - y1), t.id, det.bbox))
            z = face_distance(det.landmarks, camera_matrix, cfg.face_ipd_m)
            if z is not None:
                face_distances[t.id] = z

        if state.asd.active and frame_seq != last_asd_seq:
            last_asd_seq = frame_seq
            pinned = state.asd.pinned_track
            if pinned is not None:
                # The backend locked this customer: stay on them whether or
                # not they are nearest or visible, and without a PnP distance
                # (a turned head still has a mouth to read).
                chosen_id = pinned
                chosen_box = next((box for _, tid, box in confirmed if tid == pinned), None)
            else:
                # Nearest confirmed track with a PnP distance this pass; None
                # clears the selection (and its crop/result history).
                chosen_id, chosen_z, chosen_box = None, None, None
                for _, tid, box in confirmed:
                    z = face_distances.get(tid)
                    if z is not None and (chosen_z is None or z < chosen_z):
                        chosen_id, chosen_z, chosen_box = tid, z, box
            state.asd.select_track(chosen_id)
            if chosen_box is not None:
                try:
                    crop = prepare_face_crop(frame, chosen_box)
                except Exception as e:
                    print(f"[track] ASD crop error: {e}")
                    crop = None
                if crop is not None:
                    state.asd.push_crop(chosen_id, frame_ts, crop)
                    if state.asd.wants_colour:  # operator capture only
                        state.asd.push_colour(
                            chosen_id, frame_ts, prepare_face_view(frame, chosen_box))
            extras = [
                (face_distances[tid], tid, box)
                for _, tid, box in confirmed
                if tid != chosen_id and 0.0 < face_distances.get(tid, 0.0) < EXTRA_ASD_NEAR_M
            ]
            extras.sort(key=lambda item: item[0])
            for _, tid, box in extras[:MAX_EXTRA_TRACKS]:
                try:
                    extra_crop = prepare_face_crop(frame, box)
                except Exception as e:
                    print(f"[track] extra ASD crop error: {e}")
                    continue
                if extra_crop is not None:
                    state.asd.push_extra_crop(tid, frame_ts, extra_crop)

        state.scene.observe_faces(tracked, face_distances, face_landmarks,
                                  frame_seq=frame_seq, captured_at=frame_ts)
        if lip_reader is not None and confirmed:
            # The three largest faces: the customer is near (about 2 ms per face
            # on the GPU, 10 ms on the CPU).
            openings = {}
            for _, tid, box in sorted(confirmed, reverse=True)[:3]:
                try:
                    opening = lip_reader.opening(frame, box)
                except Exception as e:
                    print(f"[track] lip reader error: {e}")
                    opening = None
                if opening is not None:
                    openings[tid] = opening
            state.scene.observe_mouths(openings)
        # Lip reading included (2026-11-20: it was left out, so the console hid it).
        elapsed = time.perf_counter() - t0
        state.set_timing("track", elapsed * 1000.0)

        # Sleep only for the time the cap has left, so a slow inference
        # never has idle time added on top of it.
        if min_period:
            time.sleep(max(0.0, min_period - elapsed))

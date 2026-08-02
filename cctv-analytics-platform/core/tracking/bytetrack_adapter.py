"""
core/tracking/bytetrack_adapter.py -- ByteTrack Implementation of BaseTracker
==============================================================================
Wraps the supervision.ByteTrack backend behind the BaseTracker interface.
All ByteTrack-specific imports are contained in this file.
No other file in the business logic layer should import ByteTrack directly.

Registered as 'bytetrack' in TrackerFactory.
"""
import logging
import numpy as np
from supervision import ByteTrack, Detections
from core.tracking.base import BaseTracker, _register_tracker
from typing import Optional

logger = logging.getLogger("ByteTrackAdapter")

# Global class name -> internal ID mapping (collision-free across multi-model pipeline)
GLOBAL_CLASS_MAP = {
    "person": 0,
    "helmet": 1,
    "vest": 2,
    "car": 3,
    "motorbike": 4,
    "motorcycle": 4,   # alias: YOLO may output either form
    "bus": 5,
    "truck": 6,
    "fire": 7,
    "smoke": 8,
    "van": 9,
    "forklift": 10,
    "bicycle": 11,
}
REVERSE_GLOBAL_CLASS_MAP = {v: k for k, v in GLOBAL_CLASS_MAP.items()}


def _make_bytetrack(config: dict) -> ByteTrack:
    return ByteTrack(
        track_activation_threshold=config.get("track_activation_threshold", 0.40),
        lost_track_buffer=config.get("lost_track_buffer", 30),
        minimum_matching_threshold=config.get("minimum_matching_threshold", 0.80),
        frame_rate=config.get("frame_rate", 5),
        minimum_consecutive_frames=config.get("minimum_consecutive_frames", 1),
    )


@_register_tracker("bytetrack")
class ByteTrackAdapter(BaseTracker):
    """
    ByteTrack-based multi-object tracker.
    Encapsulates all supervision.ByteTrack calls.
    """

    def __init__(self):
        self._config: dict = {}
        self._tracker: Optional[ByteTrack] = None
        self._track_positions: dict = {}   # track_id -> [(timestamp, cx, cy)]
        self._track_stats: dict = {}       # track_id -> {hits, frames, confirmed, ...}

    # ------------------------------------------------------------------
    # BaseTracker interface
    # ------------------------------------------------------------------

    def initialize(self, config: dict) -> None:
        self._config = config
        self._tracker = _make_bytetrack(config)
        self._track_positions = {}
        self._track_stats = {}

    def update(
        self,
        detections: list,
        frame_id: int = 0,
        timestamp: float = 0.0,
        img_width: int = 1920,
        img_height: int = 1080,
    ) -> list:
        # Apply live config overrides (adaptive profile system)
        if self._tracker is not None:
            self._tracker.track_activation_threshold = self._config.get("track_activation_threshold", 0.40)
            self._tracker.det_thresh = self._tracker.track_activation_threshold + 0.1
            self._tracker.minimum_matching_threshold = self._config.get("minimum_matching_threshold", 0.80)
            self._tracker.minimum_consecutive_frames = self._config.get("minimum_consecutive_frames", 1)
            self._tracker.max_time_lost = int(self._config.get("lost_track_buffer", 30))

        if not detections:
            if self._tracker:
                self._tracker.update_with_detections(Detections.empty())
            return []

        xyxy = np.array([[d["x1"], d["y1"], d["x2"], d["y2"]] for d in detections], dtype=np.float32)
        confidence = np.array([d["confidence"] for d in detections], dtype=np.float32)
        class_id = np.array(
            [GLOBAL_CLASS_MAP.get(d.get("class_name", "unknown"), 99) for d in detections],
            dtype=int,
        )
        sv_dets = Detections(xyxy=xyxy, confidence=confidence, class_id=class_id)
        tracked = self._tracker.update_with_detections(sv_dets)

        # --- Post-tracker temporal promotion (3-of-5 frames) ---
        active_ids = {int(tracked.tracker_id[i]) for i in range(len(tracked))}

        for tid in list(self._track_stats.keys()):
            if tid not in active_ids:
                self._track_stats[tid]["absent_frames"] = self._track_stats[tid].get("absent_frames", 0) + 1
                if not self._track_stats[tid]["confirmed"] and self._track_stats[tid]["absent_frames"] > 5:
                    del self._track_stats[tid]
            else:
                self._track_stats[tid]["absent_frames"] = 0
                self._track_stats[tid]["frames"] += 1

        for tid in active_ids:
            if tid not in self._track_stats:
                self._track_stats[tid] = {"hits": 1, "frames": 1, "absent_frames": 0, "confirmed": False}
            else:
                self._track_stats[tid]["hits"] += 1
            if not self._track_stats[tid]["confirmed"] and self._track_stats[tid]["hits"] >= 3:
                self._track_stats[tid]["confirmed"] = True

        results = []
        for i in range(len(tracked)):
            x1, y1, x2, y2 = tracked.xyxy[i]
            tid = int(tracked.tracker_id[i])
            cid = int(tracked.class_id[i])
            conf = float(tracked.confidence[i])
            cx = (x1 + x2) / 2.0
            cy = (y1 + y2) / 2.0

            vx, vy = self._compute_velocity(tid, cx, cy, timestamp)

            # Static object suppression
            history = self._track_positions.get(tid, [])
            is_stationary = False
            if len(history) >= 2:
                _, prev_cx, prev_cy = history[-2]
                if np.sqrt((cx - prev_cx) ** 2 + (cy - prev_cy) ** 2) < 3.0:
                    is_stationary = True
            if tid in self._track_stats:
                if is_stationary:
                    self._track_stats[tid]["static_hits"] = self._track_stats[tid].get("static_hits", 0) + 1
                else:
                    self._track_stats[tid]["static_hits"] = 0

            # Skip tentative or long-stationary tracks
            if tid not in self._track_stats or not self._track_stats[tid]["confirmed"]:
                continue
            if self._track_stats.get(tid, {}).get("static_hits", 0) > 50:
                continue

            class_name = REVERSE_GLOBAL_CLASS_MAP.get(cid, "unknown")
            results.append({
                "track_id": tid,
                "bbox": {
                    "x1": float(x1), "y1": float(y1),
                    "x2": float(x2), "y2": float(y2),
                    "confidence": conf,
                    "class_id": cid,
                    "class_name": class_name,
                },
                "velocity_x": vx,
                "velocity_y": vy,
            })

        # Cleanup stale histories
        stale = [k for k, v in self._track_stats.items() if v.get("absent_frames", 0) > 30]
        for k in stale:
            del self._track_stats[k]
        stale_pos = [k for k in list(self._track_positions.keys()) if k not in self._track_stats]
        for k in stale_pos:
            del self._track_positions[k]

        return results

    def reset(self) -> None:
        self._tracker = _make_bytetrack(self._config)
        self._track_positions = {}
        self._track_stats = {}
        logger.info("ByteTrackAdapter reset.")

    def cleanup(self) -> None:
        self._tracker = None
        logger.debug("ByteTrackAdapter cleaned up.")

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _compute_velocity(self, track_id: int, cx: float, cy: float, timestamp: float):
        if track_id not in self._track_positions:
            self._track_positions[track_id] = []
        self._track_positions[track_id].append((timestamp, cx, cy))
        if len(self._track_positions[track_id]) > 10:
            self._track_positions[track_id] = self._track_positions[track_id][-10:]
        positions = self._track_positions[track_id]
        if len(positions) < 3:
            return 0.0, 0.0
        t_first, x_first, y_first = positions[0]
        t_last, x_last, y_last = positions[-1]
        dt = t_last - t_first
        if dt <= 0.2:
            return 0.0, 0.0
        if abs(x_last - x_first) < 5.0 and abs(y_last - y_first) < 5.0:
            return 0.0, 0.0
        return round((x_last - x_first) / dt, 2), round((y_last - y_first) / dt, 2)

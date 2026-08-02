import logging
import time
from typing import Dict, List, Optional, Callable
from core.tracking.base import TrackerFactory, BaseTracker
from shared.utils.profile_manager import profile_manager

logger = logging.getLogger("Tracker")

# ---------------------------------------------------------------------------
# NOTE: All ByteTrack-specific logic (GLOBAL_CLASS_MAP, NMS, velocity math,
# temporal promotion, static suppression) has been moved to:
#   core/tracking/bytetrack_adapter.py
#
# This file (tracker.py) now only manages:
#   - Per-camera BaseTracker lifecycle
#   - Video loop detection
#   - Reset callbacks to the Event Engine
#   - Adaptive profile injection into the tracker
# ---------------------------------------------------------------------------



class MultiCameraTracker:
    """
    Manages one BaseTracker instance per camera.

    Tracker backend is selected via TrackerFactory (default: 'bytetrack').
    To switch backends, set TRACKER_TYPE env var or pass tracker_type to __init__.
    Event Engine and Rule plugins never know which backend is active.
    """

    def __init__(self, tracker_type: str = "bytetrack"):
        import os
        self._tracker_type = os.environ.get("TRACKER_TYPE", tracker_type)
        self._trackers: Dict[str, BaseTracker] = {}   # camera_id -> BaseTracker
        self.last_frame_ids: Dict[str, int] = {}       # camera_id -> last frame_id
        self._reset_callbacks: list = []
        self.profile_manager = profile_manager
        logger.info(f"MultiCameraTracker initialized with backend: '{self._tracker_type}'")

    def register_reset_callback(self, callback) -> None:
        """Register a callback(camera_id) called when a video loop is detected."""
        self._reset_callbacks.append(callback)

    def _get_tracker(self, camera_id: str, profile: dict) -> BaseTracker:
        """Get or create a BaseTracker for this camera, initialised with the active profile."""
        if camera_id not in self._trackers:
            logger.info(f"Creating {self._tracker_type} tracker for camera: {camera_id}")
            tracker = TrackerFactory.create(
                self._tracker_type,
                config=profile.get("tracking", {}),
            )
            self._trackers[camera_id] = tracker
        return self._trackers[camera_id]

    def reset_camera(self, camera_id: str) -> None:
        """
        Fully reset all tracker state for a camera.
        Called on video loop detection or manual reset.
        """
        logger.info(f"[{camera_id}] Resetting {self._tracker_type} tracker.")
        if camera_id in self._trackers:
            self._trackers[camera_id].reset()
            del self._trackers[camera_id]
        self.last_frame_ids.pop(camera_id, None)
        # Notify downstream listeners (e.g., RuleEngine)
        for cb in self._reset_callbacks:
            try:
                cb(camera_id)
            except Exception as e:
                logger.error(f"Reset callback error for {camera_id}: {e}")

    def update(
        self,
        camera_id: str,
        detections: list,
        frame_id: int = 0,
        timestamp: float = 0.0,
        img_width: int = 1920,
        img_height: int = 1080,
        mode: str = "day",
    ) -> list:
        """
        Update tracker with detections for a camera.

        Args:
            camera_id:   Camera identifier.
            detections:  List of detection dicts from inference pipeline.
            frame_id:    Sequential frame counter (used for loop detection).
            timestamp:   Unix timestamp for velocity calculation.
            img_width:   Native frame width.
            img_height:  Native frame height.
            mode:        'day' or 'night' â€” selects adaptive profile.

        Returns:
            List of confirmed track dicts: [{track_id, bbox, velocity_x, velocity_y}, ...]
        """
        # --- Video loop detection ---
        last_fid = self.last_frame_ids.get(camera_id, 0)
        if frame_id > 0 and frame_id < last_fid:
            logger.info(
                f"[{camera_id}] Frame ID reset detected "
                f"(current: {frame_id}, last: {last_fid}). Triggering full reset."
            )
            self.reset_camera(camera_id)
        self.last_frame_ids[camera_id] = frame_id

        # --- Adaptive profile injection ---
        profile = self.profile_manager.get_profile(camera_id, mode)
        tracker = self._get_tracker(camera_id, profile)

        # Push the live profile config into the tracker so it can adapt dynamically
        # (ByteTrackAdapter reads these on each update call)
        if hasattr(tracker, '_config'):
            tracker._config = profile.get("tracking", tracker._config)

        # --- Pre-tracker sanitization (size + aspect ratio + confidence gate) ---
        sanitized = []
        min_bbox = profile.get("min_bbox", {})
        min_w = min_bbox.get("width", 16)
        min_h = min_bbox.get("height", 32)
        gate_conf = profile.get("minimum_confidence_gate", 0.25)

        for d in detections:
            x1, y1, x2, y2 = d['x1'], d['y1'], d['x2'], d['y2']
            w, h = x2 - x1, y2 - y1
            conf = d.get('confidence', 0.0)
            cls = d.get('class_name', '')

            if h < min_h or w < min_w:
                continue
            if conf < gate_conf:
                continue

            ar = h / w if w > 0 else 0
            if cls == 'person' and not (0.5 <= ar <= 5.0):
                continue
            elif cls in ['car', 'truck', 'bus'] and not (0.2 <= ar <= 3.0):
                continue
            elif cls == 'motorbike' and not (0.3 <= ar <= 3.0):
                continue

            sanitized.append(d)

        # --- Delegate to backend tracker ---
        return tracker.update(
            detections=sanitized,
            frame_id=frame_id,
            timestamp=timestamp,
            img_width=img_width,
            img_height=img_height,
        )


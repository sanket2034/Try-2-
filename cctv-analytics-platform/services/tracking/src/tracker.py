import numpy as np
import logging
import time
from supervision import ByteTrack, Detections

logger = logging.getLogger("Tracker")


class MultiCameraTracker:
    """Manages an independent ByteTrack instance per camera with velocity tracking."""

    def __init__(self):
        self.trackers = {}
        self.track_positions = {}   # camera_id -> {track_id: [(timestamp, cx, cy), ...]}
        self.last_frame_time = {}   # camera_id -> last timestamp (for dynamic FPS)

    def get_tracker(self, camera_id: str) -> ByteTrack:
        if camera_id not in self.trackers:
            logger.info(f"Initializing ByteTrack for camera: {camera_id}")
            self.trackers[camera_id] = ByteTrack(
                track_activation_threshold=0.2,   
                lost_track_buffer=60,             
                minimum_matching_threshold=0.05,  # Ultra-greedy for low-FPS stability
                frame_rate=5,                     
            )
            self.track_positions[camera_id] = {}
        return self.trackers[camera_id]

    def _compute_velocity(self, camera_id: str, track_id: int, cx: float, cy: float, timestamp: float):
        """Compute instantaneous velocity (px/sec) from position history."""
        history = self.track_positions[camera_id]
        if track_id not in history:
            history[track_id] = []

        history[track_id].append((timestamp, cx, cy))

        # Keep only last 10 positions
        if len(history[track_id]) > 10:
            history[track_id] = history[track_id][-10:]

        positions = history[track_id]
        if len(positions) < 2:
            return 0.0, 0.0

        # Average velocity over last few positions for smoothness
        t0, x0, y0 = positions[-2]
        t1, x1, y1 = positions[-1]
        dt = t1 - t0
        if dt <= 0:
            return 0.0, 0.0

        vx = (x1 - x0) / dt
        vy = (y1 - y0) / dt
        return round(vx, 2), round(vy, 2)

    def update(self, camera_id: str, detections: list, frame_id: int = 0,
               timestamp: float = 0.0, img_width: int = 1920, img_height: int = 1080) -> list:
        """
        Update tracker with detections for a camera.
        detections: list of dicts with x1,y1,x2,y2,confidence,class_id,class_name
        Returns list of tracked object dicts with velocity.
        """
        tracker = self.get_tracker(camera_id)

        if not detections:
            empty = Detections.empty()
            tracker.update_with_detections(empty)
            return []

        # Build supervision Detections object
        xyxy = np.array([[d['x1'], d['y1'], d['x2'], d['y2']] for d in detections], dtype=np.float32)
        confidence = np.array([d['confidence'] for d in detections], dtype=np.float32)
        class_id = np.array([d['class_id'] for d in detections], dtype=int)

        sv_dets = Detections(xyxy=xyxy, confidence=confidence, class_id=class_id)

        # Run ByteTrack update
        tracked = tracker.update_with_detections(sv_dets)
        
        results = []
        for i in range(len(tracked)):
            x1, y1, x2, y2 = tracked.xyxy[i]
            tid = int(tracked.tracker_id[i])
            cid = int(tracked.class_id[i])
            conf = float(tracked.confidence[i])

            # Center point for velocity calculation
            cx = (x1 + x2) / 2.0
            cy = (y1 + y2) / 2.0
            vx, vy = self._compute_velocity(camera_id, tid, cx, cy, timestamp)

            # Look up class_name from original detections by class_id
            class_name = "unknown"
            for d in detections:
                if d['class_id'] == cid:
                    class_name = d['class_name']
                    break

            results.append({
                "track_id": tid,
                "bbox": {
                    "x1": float(x1),
                    "y1": float(y1),
                    "x2": float(x2),
                    "y2": float(y2),
                    "confidence": conf,
                    "class_id": cid,
                    "class_name": class_name,
                },
                "velocity_x": vx,
                "velocity_y": vy,
            })

        # Cleanup stale position histories
        active_ids = {int(tracked.tracker_id[i]) for i in range(len(tracked))}
        stale = [k for k in self.track_positions.get(camera_id, {}) if k not in active_ids]
        for k in stale:
            del self.track_positions[camera_id][k]

        return results

import numpy as np
import logging
from shared.utils.geometry import point_in_polygon

logger = logging.getLogger("EventConfidenceEngine")

class EventConfidenceEngine:
    def __init__(self, confidence_cfg: dict):
        self.cfg = confidence_cfg or {}
        self.threshold = float(self.cfg.get("threshold", 0.0))
        
        # Load weights
        weights = self.cfg.get("weights", {})
        self.w_stability = float(weights.get("track_stability", 0.15))
        self.w_detection = float(weights.get("detection_confidence", 0.25))
        self.w_zone = float(weights.get("zone_confidence", 0.20))
        self.w_duration = float(weights.get("duration_confidence", 0.20))
        self.w_history = float(weights.get("history_confidence", 0.20))
        
        # Normalize weights to sum to 1.0 if they don't already
        total_w = self.w_stability + self.w_detection + self.w_zone + self.w_duration + self.w_history
        if total_w > 0:
            self.w_stability /= total_w
            self.w_detection /= total_w
            self.w_zone /= total_w
            self.w_duration /= total_w
            self.w_history /= total_w

    def calculate_confidence(self, camera_id: str, track_id: int, timestamp: float, event_type: str, metadata: dict, cam_history: dict, context: dict, plugin) -> dict:
        """
        Calculates confidence score (0-100) and breakdown for a given event.
        """
        if track_id not in cam_history:
            # FIXED: was returning 100.0, allowing any event to bypass confidence gating.
            # An event for a track with no history is suspicious — return 0.0 to suppress it.
            # Legitimate tracks always have history initialized before evaluate() is called.
            logger.warning(f"[{camera_id}] track_id={track_id} not in cam_history during confidence calc. Suppressing event.")
            return {
                "event_confidence": 0.0,
                "components": {
                    "track_stability": 0.0,
                    "detection_confidence": 0.0,
                    "zone_confidence": 0.0,
                    "duration_confidence": 0.0,
                    "history_confidence": 0.0
                }
            }

        hist = cam_history[track_id]

        # 1. Track Stability
        first_seen = hist.get("first_seen", timestamp)
        active_duration = timestamp - first_seen
        # If tracked for at least 5 seconds, stability is 100%
        track_stability = min(1.0, active_duration / 5.0) * 100.0

        # 2. Detection Confidence
        confidences_list = hist.get("confidences", [])
        if confidences_list:
            detection_confidence = float(np.mean(confidences_list)) * 100.0
        else:
            # Fallback to current bbox confidence
            curr_bbox = hist.get("metadata", {}).get("bbox", {})
            detection_confidence = float(curr_bbox.get("confidence", 1.0)) * 100.0

        # 3. Zone Confidence
        zone_id = metadata.get("zone_id")
        zone_confidence = 100.0  # Default if no zone is involved
        if zone_id:
            zones = context.get("zones", {}).get(camera_id, [])
            target_zone = next((z for z in zones if z['id'] == zone_id), None)
            if target_zone:
                poly = target_zone['polygon']
                # Get current bounding box
                curr_bbox = hist.get("metadata", {}).get("bbox", {})
                if curr_bbox:
                    x1, y1, x2, y2 = curr_bbox['x1'], curr_bbox['y1'], curr_bbox['x2'], curr_bbox['y2']
                    
                    # Test 4 key points of the box
                    pt_bottom_center = (int((x1 + x2) / 2.0), int(y2))
                    pt_center = (int((x1 + x2) / 2.0), int((y1 + y2) / 2.0))
                    pt_bottom_left = (int(x1), int(y2))
                    pt_bottom_right = (int(x2), int(y2))
                    
                    pts_inside = 0.0
                    if point_in_polygon(pt_bottom_center[0], pt_bottom_center[1], poly):
                        pts_inside += 50.0
                    if point_in_polygon(pt_center[0], pt_center[1], poly):
                        pts_inside += 30.0
                    if point_in_polygon(pt_bottom_left[0], pt_bottom_left[1], poly):
                        pts_inside += 10.0
                    if point_in_polygon(pt_bottom_right[0], pt_bottom_right[1], poly):
                        pts_inside += 10.0
                        
                    zone_confidence = pts_inside

        # 4. Duration Confidence
        violation_duration = 0.0
        if plugin and hasattr(plugin, "get_violation_duration"):
            violation_duration = plugin.get_violation_duration(camera_id, track_id, timestamp)
        
        min_duration = 0.0
        if plugin and hasattr(plugin, "config"):
            min_duration = plugin.config.get("min_duration_seconds", 0.0)

        if min_duration > 0.0:
            # 1.5x target duration gives 100% confidence
            duration_confidence = min(1.0, violation_duration / (min_duration * 1.5)) * 100.0
        else:
            duration_confidence = 100.0

        # 5. History Confidence
        history_confidence = 100.0
        if plugin:
            rule_id = plugin.rule_id
            history_list = hist.get("violation_history", {}).get(rule_id, [])
            if history_list:
                history_confidence = (sum(history_list) / len(history_list)) * 100.0

        # Calculate composite score
        event_confidence = (
            self.w_stability * track_stability +
            self.w_detection * detection_confidence +
            self.w_zone * zone_confidence +
            self.w_duration * duration_confidence +
            self.w_history * history_confidence
        )

        return {
            "event_confidence": round(event_confidence, 1),
            "components": {
                "track_stability": round(track_stability, 1),
                "detection_confidence": round(detection_confidence, 1),
                "zone_confidence": round(zone_confidence, 1),
                "duration_confidence": round(duration_confidence, 1),
                "history_confidence": round(history_confidence, 1)
            }
        }

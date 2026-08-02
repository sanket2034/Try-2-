import os
import yaml
import time
import logging

logger = logging.getLogger("ProfileManager")

def get_default_config_path() -> str:
    """Resolve the path to camera_profiles.yaml in both Docker and host environments."""
    docker_path = "/app/shared/camera_profiles.yaml"
    if os.path.exists(docker_path):
        return docker_path
    
    # Fallback to host workspace relative to this script
    local_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "camera_profiles.yaml"))
    return local_path

class CameraProfileManager:
    def __init__(self, config_path: str = None, reload_interval_sec: float = 2.0):
        self.config_path = config_path or get_default_config_path()
        self.reload_interval_sec = reload_interval_sec
        self.last_check_time = 0.0
        self.last_mtime = 0.0
        self.profiles = {}
        self._load_profiles()

    def _load_profiles(self):
        if not os.path.exists(self.config_path):
            logger.warning(f"camera_profiles.yaml not found at {self.config_path}. Using empty profiles (defaults will apply).")
            self.profiles = {}
            return
        
        try:
            with open(self.config_path, "r") as f:
                self.profiles = yaml.safe_load(f) or {}
                logger.info(f"Loaded camera profiles from {self.config_path}")
        except Exception as e:
            logger.error(f"Error loading camera profiles from {self.config_path}: {e}")

    def get_profile(self, camera_id: str, mode: str = "day") -> dict:
        """
        Retrieve parameters for a camera and mode (day/night).
        Includes hierarchical fallback: camera mode override -> default mode config -> hardcoded fallback.
        """
        # Periodic mtime check for reload
        now = time.time()
        if now - self.last_check_time > self.reload_interval_sec:
            self.last_check_time = now
            try:
                if os.path.exists(self.config_path):
                    mtime = os.path.getmtime(self.config_path)
                    if mtime != self.last_mtime:
                        self.last_mtime = mtime
                        self._load_profiles()
            except Exception as e:
                logger.error(f"Error checking camera profiles file mtime: {e}")

        # Standard hardcoded fallbacks
        fallback = {
            "confidence_threshold": 0.35 if mode == "day" else 0.50,
            "iou_threshold": 0.55 if mode == "day" else 0.45,
            "minimum_confidence_gate": 0.25,
            "min_bbox": {
                "width": 16,
                "height": 32
            },
            "tracking": {
                "track_activation_threshold": 0.40,
                "lost_track_buffer": 30,
                "minimum_matching_threshold": 0.80,
                "frame_rate": 5,
                "minimum_consecutive_frames": 1
            }
        }

        default_modes = self.profiles.get("default") or {}
        default_mode_cfg = (default_modes.get(mode) or default_modes.get("day")) or {}

        cameras_data = self.profiles.get("cameras") or {}
        camera_cfg = cameras_data.get(camera_id) or {}
        camera_mode_cfg = camera_cfg.get(mode) or {}

        # Resolve parameters hierarchically
        merged = {}
        
        # Merge basic params (confidence_threshold, iou_threshold, minimum_confidence_gate)
        for key in ["confidence_threshold", "iou_threshold", "minimum_confidence_gate"]:
            val = None
            if camera_mode_cfg:
                val = camera_mode_cfg.get(key)
            if val is None and default_mode_cfg:
                val = default_mode_cfg.get(key)
            if val is None:
                val = fallback[key]
            merged[key] = val

        # Merge min_bbox
        merged_min_bbox = dict(fallback["min_bbox"])
        if default_mode_cfg and "min_bbox" in default_mode_cfg:
            merged_min_bbox.update(default_mode_cfg["min_bbox"])
        if camera_mode_cfg and "min_bbox" in camera_mode_cfg:
            merged_min_bbox.update(camera_mode_cfg["min_bbox"])
        merged["min_bbox"] = merged_min_bbox

        # Merge tracking
        merged_tracking = dict(fallback["tracking"])
        if default_mode_cfg and "tracking" in default_mode_cfg:
            merged_tracking.update(default_mode_cfg["tracking"])
        if camera_mode_cfg and "tracking" in camera_mode_cfg:
            merged_tracking.update(camera_mode_cfg["tracking"])
        merged["tracking"] = merged_tracking

        return merged

# Global profile manager singleton
profile_manager = CameraProfileManager()

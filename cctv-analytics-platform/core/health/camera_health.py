import time
import logging
import os
import json
import uuid
import threading
from typing import Optional, Dict, Any, List

import cv2
import numpy as np

# Try importing standard schema. If running standalone/offline, we can fall back.
try:
    from shared.schemas.messages import EventMessage
except ImportError:
    EventMessage = None

logger = logging.getLogger("CameraHealthService")

_file_lock = threading.Lock()

def _write_camera_health(file_path: str, camera_id: str, health_data: dict):
    """Atomically write camera health to the central json file."""
    with _file_lock:
        data = {}
        if os.path.exists(file_path):
            try:
                with open(file_path, "r") as f:
                    data = json.load(f)
            except Exception as e:
                logger.warning(f"Failed to read existing camera health file {file_path}: {e}")
                data = {}
        
        data[camera_id] = health_data
        
        temp_path = file_path + ".tmp"
        try:
            # Ensure target directory exists
            os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
            with open(temp_path, "w") as f:
                json.dump(data, f, indent=2)
            os.replace(temp_path, file_path)
        except Exception as e:
            logger.error(f"Failed to write camera health to {file_path}: {e}")
            if os.path.exists(temp_path):
                try:
                    os.remove(temp_path)
                except Exception:
                    pass

class CameraHealthService:
    def __init__(
        self,
        camera_id: str,
        target_fps: float,
        redis_client: Optional[Any] = None,
        health_json_path: Optional[str] = None,
        sample_interval: int = 10,  # Run heavy image calculations every N updates
        frozen_threshold: float = 0.5,
        blur_threshold: float = 100.0,
        darkness_threshold: float = 20.0,
        fps_degradation_ratio: float = 0.7,
        latency_threshold_ms: float = 1000.0,
        debounce_duration: float = 10.0,
        disconnect_debounce_duration: float = 5.0,
    ):
        self.camera_id = camera_id
        self.target_fps = target_fps
        self.redis_client = redis_client
        
        # Path to camera_health.json
        if health_json_path is None:
            self.health_json_path = os.environ.get(
                "CAMERA_HEALTH_PATH",
                "/app/camera_health.json" if os.path.exists("/app") else "./camera_health.json"
            )
        else:
            self.health_json_path = health_json_path

        # Thresholds
        self.sample_interval = sample_interval
        self.frozen_threshold = frozen_threshold
        self.blur_threshold = blur_threshold
        self.darkness_threshold = darkness_threshold
        self.fps_degradation_ratio = fps_degradation_ratio
        self.latency_threshold_ms = latency_threshold_ms
        self.debounce_duration = debounce_duration
        self.disconnect_debounce_duration = disconnect_debounce_duration

        # Metrics State
        self.metrics = {
            "fps": float(target_fps),
            "latency_ms": 0.0,
            "blur_score": 100.0,
            "brightness": 128.0,
            "frozen": False,
            "disconnected": False,
            "tampered": False
        }

        # Health Alert States
        self.active_alerts = set()
        
        # Tracking variables for checks
        self.update_count = 0
        self.last_small_frame = None
        self.frame_timestamps = []
        
        # Debounce tracking: alert_type -> start_time
        self.alert_starts = {}

        # Last write timestamp to rate limit file IO (e.g. max once per 2 seconds)
        self.last_file_write_time = 0.0

        logger.info(f"Initialized CameraHealthService for camera: {camera_id}")

    def update(self, connected: bool, frame_bytes: Optional[bytes] = None, read_time_sec: float = 0.0, timestamp: Optional[float] = None):
        """Update metrics and compute health state."""
        if timestamp is None:
            timestamp = time.time()

        self.update_count += 1
        
        # 1. Connection check
        self._check_condition("disconnected", not connected, timestamp, self.disconnect_debounce_duration)
        self.metrics["disconnected"] = "disconnected" in self.active_alerts

        # 2. FPS degradation check
        self.frame_timestamps.append(timestamp)
        # Keep only the last 10 seconds of timestamps
        while self.frame_timestamps and timestamp - self.frame_timestamps[0] > 10.0:
            self.frame_timestamps.pop(0)

        if len(self.frame_timestamps) > 1:
            duration = timestamp - self.frame_timestamps[0]
            actual_fps = (len(self.frame_timestamps) - 1) / duration if duration > 0 else self.target_fps
        else:
            actual_fps = self.target_fps
        
        self.metrics["fps"] = round(actual_fps, 2)
        fps_degraded = actual_fps < (self.target_fps * self.fps_degradation_ratio)
        self._check_condition("fps_degradation", fps_degraded, timestamp, self.debounce_duration)

        # 3. Latency spike check
        latency_ms = read_time_sec * 1000.0
        self.metrics["latency_ms"] = round(latency_ms, 2)
        latency_spiked = latency_ms > self.latency_threshold_ms
        self._check_condition("latency_spike", latency_spiked, timestamp, self.debounce_duration)

        # 4. Image-based checks (Frozen, Blur, Darkness, Tampering)
        if connected and frame_bytes is not None and (self.update_count % self.sample_interval == 0):
            try:
                # Decode to grayscale
                nparr = np.frombuffer(frame_bytes, np.uint8)
                img = cv2.imdecode(nparr, cv2.IMREAD_GRAYSCALE)
                if img is not None:
                    h, w = img.shape[:2]
                    
                    # A. Darkness Check (Mean intensity on a downscaled image for speed)
                    small_dark = cv2.resize(img, (64, 64))
                    brightness = float(np.mean(small_dark))
                    self.metrics["brightness"] = round(brightness, 2)
                    is_dark = brightness < self.darkness_threshold
                    self._check_condition("darkness", is_dark, timestamp, self.debounce_duration)

                    # B. Blur Check (Laplacian variance on resized image)
                    blur_img = cv2.resize(img, (320, 240))
                    blur_score = float(cv2.Laplacian(blur_img, cv2.CV_64F).var())
                    self.metrics["blur_score"] = round(blur_score, 2)
                    is_blurry = blur_score < self.blur_threshold
                    self._check_condition("blur", is_blurry, timestamp, self.debounce_duration)

                    # C. Frozen Stream Check (Compare 64x64 MAD)
                    small_frozen = cv2.resize(img, (64, 64))
                    is_frozen = False
                    if self.last_small_frame is not None:
                        diff = cv2.absdiff(small_frozen, self.last_small_frame)
                        mad = float(np.mean(diff))
                        is_frozen = mad < self.frozen_threshold
                    
                    self.last_small_frame = small_frozen
                    self._check_condition("frozen", is_frozen, timestamp, self.debounce_duration)
                    self.metrics["frozen"] = "frozen" in self.active_alerts

            except Exception as e:
                logger.error(f"[{self.camera_id}] Error in image health analysis: {e}")

        # 5. Tampering Placeholder
        self.metrics["tampered"] = False
        self._check_condition("tampering", False, timestamp, self.debounce_duration)

        # 6. Save status and rate-limit file writes
        if timestamp - self.last_file_write_time >= 2.0:
            self._save_health_status(timestamp)
            self.last_file_write_time = timestamp

    def _check_condition(self, alert_type: str, condition_met: bool, timestamp: float, debounce_limit: float):
        """Track condition state, apply debounce, and emit events on transitions."""
        is_alert_active = alert_type in self.active_alerts

        if condition_met:
            # If we just started failing, record the start time
            if alert_type not in self.alert_starts:
                self.alert_starts[alert_type] = timestamp
            elif timestamp - self.alert_starts[alert_type] >= debounce_limit:
                # If we've failed long enough and alert isn't active, activate it
                if not is_alert_active:
                    self.active_alerts.add(alert_type)
                    self._emit_health_event(alert_type, raised=True, timestamp=timestamp)
        else:
            # Condition is met (healthy), reset start time
            if alert_type in self.alert_starts:
                del self.alert_starts[alert_type]
            # If the alert was active, clear it and alert resolution
            if is_alert_active:
                self.active_alerts.discard(alert_type)
                self._emit_health_event(alert_type, raised=False, timestamp=timestamp)

    def _emit_health_event(self, alert_type: str, raised: bool, timestamp: float):
        """Publish the health event to Redis stream and log it."""
        action = "RAISED" if raised else "RESOLVED"
        severity = "critical" if alert_type in ["disconnected", "frozen"] else "warning"
        
        description = f"Camera health alert {action}: '{alert_type}' on camera '{self.camera_id}'"
        logger.warning(description)

        if self.redis_client is not None:
            try:
                event_id = str(uuid.uuid4())
                payload = {
                    "event_id": event_id,
                    "camera_id": self.camera_id,
                    "timestamp": float(timestamp),
                    "event_type": f"CAMERA_HEALTH_{alert_type.upper()}",
                    "severity": severity,
                    "description": description,
                    "track_ids": [],
                    "metadata": {
                        "alert_type": alert_type,
                        "status": "raised" if raised else "resolved",
                        "metrics": self.metrics.copy()
                    }
                }
                
                # Publish to events_stream
                self.redis_client.publish_message("events_stream", payload, max_len=500)
                logger.info(f"[{self.camera_id}] Published health event {payload['event_type']} to Redis")
            except Exception as e:
                logger.error(f"[{self.camera_id}] Failed to publish health event to Redis: {e}")

    def _save_health_status(self, timestamp: float):
        """Format and write metrics/state to camera_health.json."""
        status = "healthy" if not self.active_alerts else "unhealthy"
        
        # Human-readable UTC time representation
        time_str = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(timestamp))
        
        health_data = {
            "status": status,
            "last_updated": time_str,
            "last_updated_epoch": timestamp,
            "metrics": self.metrics.copy(),
            "active_alerts": sorted(list(self.active_alerts))
        }

        _write_camera_health(self.health_json_path, self.camera_id, health_data)

    def shutdown(self):
        """Force save final status on exit."""
        self._save_health_status(time.time())

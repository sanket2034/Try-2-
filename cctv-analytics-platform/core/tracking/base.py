"""
core/tracking/base.py -- Tracker Abstraction
=============================================
Defines the hardware-agnostic BaseTracker interface.

Any multi-object tracking backend must implement BaseTracker.
Business logic (Event Engine, Rule plugins) must never import ByteTrack,
NvDCF, DeepSORT, or OC-SORT directly -- use TrackerFactory instead.

Current implementations:
  ByteTrackAdapter -- Wraps supervision.ByteTrack (default, CPU-friendly)

Future implementations (stubs in core/tracking/):
  NvDCFTracker     -- NVIDIA NvDCF via DeepStream Python bindings
  DeepSORTTracker  -- DeepSORT with Re-ID
  OCSORTTracker    -- OC-SORT

Contract:
  All implementations must return tracks as a list of dicts with these keys:
    track_id   (int)
    bbox       (dict: x1, y1, x2, y2, confidence, class_id, class_name)
    velocity_x (float)
    velocity_y (float)
  This is the TrackingMessage.TrackedObject schema. Do not add extra keys
  without also updating messages.py.
"""
from abc import ABC, abstractmethod
from typing import Optional


class BaseTracker(ABC):
    """
    Abstract multi-object tracker interface.

    One instance of BaseTracker is maintained per camera.
    The MultiCameraTracker in tracker.py manages one BaseTracker per camera_id.
    """

    @abstractmethod
    def initialize(self, config: dict) -> None:
        """
        Configure the tracker for a specific camera and profile.

        Args:
            config: Dict of tracker parameters. Keys depend on implementation
                    but must include:
                      track_activation_threshold (float)
                      lost_track_buffer          (int, frames)
                      minimum_matching_threshold (float)
                      frame_rate                 (int)
                      minimum_consecutive_frames (int)
        """
        pass

    @abstractmethod
    def update(
        self,
        detections: list,
        frame_id: int = 0,
        timestamp: float = 0.0,
        img_width: int = 1920,
        img_height: int = 1080,
    ) -> list:
        """
        Update the tracker with detections for one frame.

        Args:
            detections: List of detection dicts from the inference pipeline.
                        Each dict: {x1, y1, x2, y2, confidence, class_id, class_name}
            frame_id:   Sequential frame counter (used for loop detection).
            timestamp:  Unix timestamp for velocity calculation.
            img_width:  Native frame width for spatial calibration.
            img_height: Native frame height for spatial calibration.

        Returns:
            List of confirmed track dicts with keys:
              {track_id, bbox, velocity_x, velocity_y}
        """
        pass

    @abstractmethod
    def reset(self) -> None:
        """
        Flush all tracker state for this camera.
        Called when a video loop or stream restart is detected.
        """
        pass

    @abstractmethod
    def cleanup(self) -> None:
        """
        Release tracker resources.
        Called on graceful shutdown.
        """
        pass

    def get_tracks(self) -> list:
        """
        Return the last set of confirmed tracks without updating.
        Default: returns empty list. Override if the tracker caches state.
        """
        return []


# ---------------------------------------------------------------------------
# TrackerFactory -- Dependency Injection point
# ---------------------------------------------------------------------------

_TRACKER_REGISTRY: dict = {}


def _register_tracker(name: str):
    """Decorator to register a tracker class under a string key."""
    def decorator(cls):
        _TRACKER_REGISTRY[name] = cls
        return cls
    return decorator


class TrackerFactory:
    """
    Factory that maps a tracker_type string to a concrete BaseTracker class.

    Supported types (built-in):
      'bytetrack' -- ByteTrackAdapter (default)

    Future types:
      'nvdcf'     -- NvDCFTracker (NVIDIA NvDCF via DeepStream)
      'deepsort'  -- DeepSORTTracker
      'ocsort'    -- OCSORTTracker
    """

    @classmethod
    def create(cls, tracker_type: str = "bytetrack", config: Optional[dict] = None) -> BaseTracker:
        """
        Instantiate and initialise a BaseTracker.

        Args:
            tracker_type: String key. Defaults to 'bytetrack'.
            config:       Tracker configuration dict passed to initialize().

        Returns:
            Initialised BaseTracker instance.
        """
        cls._ensure_builtins_registered()
        if tracker_type not in _TRACKER_REGISTRY:
            raise ValueError(
                f"Unknown tracker type: '{tracker_type}'. "
                f"Registered types: {list(_TRACKER_REGISTRY.keys())}"
            )
        tracker = _TRACKER_REGISTRY[tracker_type]()
        tracker.initialize(config or {})
        return tracker

    @staticmethod
    def _ensure_builtins_registered():
        if "bytetrack" not in _TRACKER_REGISTRY:
            from core.tracking import bytetrack_adapter  # noqa: F401

    @classmethod
    def register(cls, name: str, tracker_cls: type) -> None:
        """Manually register a custom BaseTracker class."""
        _TRACKER_REGISTRY[name] = tracker_cls

"""
core/rules/base.py — Rule Plugin SDK Base Class
================================================
Every analytical rule in the platform must subclass BaseRulePlugin.

Lifecycle contract:
  1. __init__()      — Called once by RuleEngine at startup. Store config.
  2. initialize()    — Called after all plugins are loaded. Use for cross-plugin setup.
  3. evaluate()      — Called every frame for every camera. Core logic lives here.
  4. emit_event()    — Helper to produce a standardized event dict from within evaluate().
  5. cleanup()       — Called on graceful shutdown. Release resources.

Rules must never:
  - Import cv2, ByteTrack, CUDA, DeepStream, or TensorRT.
  - Hold pixel data.
  - Perform I/O (disk, network) — only return event dicts.
"""
from abc import ABC, abstractmethod
from typing import Optional


class BaseRulePlugin(ABC):
    """
    Abstract base class for all analytical rule plugins.

    All business logic for event detection lives in subclasses of this class.
    The Rule Engine discovers and invokes plugins — it never knows which
    tracker, detector, or hardware backend is running.
    """

    def __init__(self, rule_id: str, rule_cfg: dict):
        self.rule_id = rule_id
        self.config = rule_cfg

    def initialize(self) -> None:
        """
        Lifecycle hook called once after all plugins are loaded by the RuleEngine.
        Override to perform cross-plugin setup or load zone-specific state.
        Default: no-op.
        """
        pass

    def cleanup(self) -> None:
        """
        Lifecycle hook called on graceful shutdown.
        Override to release resources (e.g., open file handles, external connections).
        Default: no-op.
        """
        pass

    @abstractmethod
    def evaluate(
        self,
        camera_id: str,
        timestamp: float,
        tracks: list,
        track_history: dict,
        context: dict,
    ) -> list:
        """
        Evaluates the current frame of tracks against this rule.

        Args:
            camera_id:      ID of the camera this frame belongs to.
            timestamp:      Unix timestamp of the current frame.
            tracks:         List of confirmed tracked object dicts for this frame.
                            Each dict: {track_id, bbox, velocity_x, velocity_y}
            track_history:  Per-camera dict of track_id -> history data managed
                            by the RuleEngine. Read-only for plugins.
            context:        Dict containing:
                              'zones'       — {camera_id: [{'id', 'polygon'}, ...]}
                              'lines'       — {camera_id: [{'id', 'p1', 'p2', ...}, ...]}
                              'debug_tracks'— mutable debug state dict
                              'tracks'      — same as tracks arg (for cross-plugin reads)

        Returns:
            List of event dicts. Each dict should be built via self.emit_event().
            Return [] if no violations detected this frame.
        """
        pass

    def emit_event(
        self,
        camera_id: str,
        track_id: int,
        timestamp: float,
        event_type: str,
        severity: str,
        description: str,
        metadata: Optional[dict] = None,
    ) -> dict:
        """
        Produces a standardized event dict for downstream consumption.
        Use this inside evaluate() instead of constructing raw dicts.

        Args:
            camera_id:   Camera that generated the event.
            track_id:    ID of the violating track.
            timestamp:   Unix timestamp of the violation.
            event_type:  Snake_case event identifier (e.g., 'no_helmet', 'vehicle_intrusion').
            severity:    'info' | 'warning' | 'critical'
            description: Human-readable description of the violation.
            metadata:    Optional additional context dict (e.g., zone_id, confidence).

        Returns:
            Standardized event dict compatible with EventMessage schema.
        """
        return {
            "camera_id": camera_id,
            "track_id": track_id,
            "timestamp": timestamp,
            "event_type": event_type,
            "severity": severity,
            "description": description,
            "metadata": metadata or {},
        }

    def record_transition(
        self, camera_id: str, track_id: int, timestamp: float, state: str
    ) -> None:
        """Records a state machine transition to the timeline log."""
        from core.rules.timeline import TimelineRecorder
        TimelineRecorder.record(camera_id, track_id, timestamp, state)

    def reset_camera(self, camera_id: str) -> None:
        """
        Hook called when a stream reset is detected for camera_id.
        Override to flush per-camera state machines.
        Default: no-op.
        """
        pass

    def get_violation_duration(
        self, camera_id: str, track_id: int, timestamp: float
    ) -> float:
        """
        Returns the duration in seconds that this track has been in active violation.
        Default: 0.0 — override in stateful plugins (e.g., NoHelmetPlugin).
        """
        return 0.0

    def is_violating(self, camera_id: str, track_id: int) -> bool:
        """
        Returns True if this track is currently in active violation of this rule.
        Default: False — override in stateful plugins.
        """
        return False



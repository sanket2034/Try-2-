"""
shared/schemas/events.py -- Typed Event SDK
============================================
Defines BaseEvent and all domain-specific event subclasses.

Usage inside rule plugins:
    from shared.schemas.events import PPEEvent
    evt = PPEEvent(camera_id=..., track_id=..., ...).to_dict()
    return [evt]

All event dicts returned by plugins are compatible with:
  - EventMessage (shared/schemas/messages.py)
  - PostgreSQL events table (services/backend/src/models.py)
  - Redis events_stream payload

Lifecycle:
  Rule plugins construct a typed event subclass and call .to_dict().
  The resulting dict flows through RuleEngine -> events_stream -> Backend.
  The PostgreSQL metadata_json column stores the full metadata dict.
"""
import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Optional, Any


@dataclass
class BaseEvent:
    """
    Base event model for all analytical rule violations.

    Every event emitted by a rule plugin should be an instance of a
    subclass of BaseEvent. Call .to_dict() to get the wire format.
    """
    # Required fields (no defaults) — must come first in Python 3.8 dataclasses
    camera_id: str
    track_id: int
    timestamp: float
    event_type: str
    severity: str           # 'info' | 'warning' | 'critical'
    description: str
    # Optional fields with defaults
    event_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    zone_id: Optional[str] = None
    snapshot_url: Optional[str] = None
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """
        Serialize to a wire-format dict compatible with EventMessage schema.
        This is what rule plugins should return from evaluate().
        """
        d = {
            "event_id": self.event_id,
            "camera_id": self.camera_id,
            "track_id": self.track_id,
            "timestamp": self.timestamp,
            "event_type": self.event_type,
            "severity": self.severity,
            "description": self.description,
            "snapshot_url": self.snapshot_url,
            "metadata": {
                "zone_id": self.zone_id,
                **self.metadata,
            },
        }
        return d




def PPEEvent(
    camera_id: str,
    track_id: int,
    timestamp: float,
    description: str,
    ppe_type: str = "helmet",
    duration_seconds: float = 0.0,
    confidence: float = 0.0,
    zone_id: Optional[str] = None,
    severity: str = "critical",
) -> "BaseEvent":
    """
    Factory: PPE violation event (no helmet, no vest, etc.)
    Emitted by: NoHelmetPlugin, VestMissingPlugin.
    """
    evt = BaseEvent(
        camera_id=camera_id, track_id=track_id, timestamp=timestamp,
        event_type="ppe_violation", severity=severity, description=description,
        zone_id=zone_id,
    )
    evt.metadata.update({
        "ppe_type": ppe_type,
        "duration_seconds": duration_seconds,
        "confidence": confidence,
    })
    return evt


def VehicleEvent(
    camera_id: str,
    track_id: int,
    timestamp: float,
    description: str,
    vehicle_class: str = "car",
    velocity_x: float = 0.0,
    velocity_y: float = 0.0,
    duration_seconds: float = 0.0,
    zone_id: Optional[str] = None,
    severity: str = "warning",
) -> "BaseEvent":
    """
    Factory: Vehicle intrusion or zone violation event.
    Emitted by: ZoneEntryPlugin (vehicle_intrusion rule).
    """
    evt = BaseEvent(
        camera_id=camera_id, track_id=track_id, timestamp=timestamp,
        event_type="vehicle_intrusion", severity=severity, description=description,
        zone_id=zone_id,
    )
    evt.metadata.update({
        "vehicle_class": vehicle_class,
        "velocity_x": velocity_x,
        "velocity_y": velocity_y,
        "duration_seconds": duration_seconds,
    })
    return evt


def FireEvent(
    camera_id: str,
    track_id: int,
    timestamp: float,
    description: str,
    detection_class: str = "fire",
    confidence: float = 0.0,
    zone_id: Optional[str] = None,
    severity: str = "critical",
) -> "BaseEvent":
    """
    Factory: Fire or smoke detection event.
    Emitted by: FireDetectedPlugin.
    """
    evt = BaseEvent(
        camera_id=camera_id, track_id=track_id, timestamp=timestamp,
        event_type="fire_detected", severity=severity, description=description,
        zone_id=zone_id,
    )
    evt.metadata.update({
        "detection_class": detection_class,
        "confidence": confidence,
    })
    return evt


def ZoneEvent(
    camera_id: str,
    track_id: int,
    timestamp: float,
    description: str,
    direction: str = "entered",
    object_class: str = "person",
    zone_id: Optional[str] = None,
    severity: str = "info",
) -> "BaseEvent":
    """
    Factory: Generic zone entry/exit event.
    Emitted by: ZoneEntryPlugin (zone_entry rule).
    """
    evt = BaseEvent(
        camera_id=camera_id, track_id=track_id, timestamp=timestamp,
        event_type="zone_entry", severity=severity, description=description,
        zone_id=zone_id,
    )
    evt.metadata.update({
        "direction": direction,
        "object_class": object_class,
    })
    return evt


def LoiteringEvent(
    camera_id: str,
    track_id: int,
    timestamp: float,
    description: str,
    dwell_seconds: float = 0.0,
    threshold_seconds: float = 30.0,
    zone_id: Optional[str] = None,
    severity: str = "warning",
) -> "BaseEvent":
    """
    Factory: Loitering detection event.
    Emitted by: LoiteringPlugin.
    """
    evt = BaseEvent(
        camera_id=camera_id, track_id=track_id, timestamp=timestamp,
        event_type="loitering", severity=severity, description=description,
        zone_id=zone_id,
    )
    evt.metadata.update({
        "dwell_seconds": dwell_seconds,
        "threshold_seconds": threshold_seconds,
    })
    return evt


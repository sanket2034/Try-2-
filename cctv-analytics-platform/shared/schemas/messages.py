"""
shared/schemas/messages.py -- Inter-Service Message Contracts
=============================================================
Defines all typed Pydantic models for Redis stream payloads.

Stream topology:
  ingestion -> [frames_stream]     -> inference    (MetadataPacket)
  inference -> [detections_stream] -> tracking     (DetectionMessage)
  tracking  -> [tracking_stream]   -> event_engine (TrackingMessage)
  event_engine -> [events_stream]  -> backend      (EventMessage)

Frame byte transport (Phase 3 - Metadata-first):
  Frame JPEG bytes are NOT sent through the Redis stream.
  They are written to Redis key 'frame:{camera_id}' with a 5s TTL.
  Only the ingestion and inference services read pixel data.
  All downstream services consume metadata only.

Deprecation lifecycle for FrameMessage.image_bytes:
  Current  : Optional field, emits DeprecationWarning if set.
  Next     : Warn on publish AND consume if non-null.
  Future   : Field removed entirely once all publishers use MetadataPacket.
"""
import warnings
from pydantic import BaseModel, Field, model_validator
from typing import List, Optional, Dict, Any


# ---------------------------------------------------------------------------
# 1. Frames Stream
# ---------------------------------------------------------------------------
# Stream: `frames_stream`
# Published by: Ingestion Service
# Consumed by:  Inference Service
# ---------------------------------------------------------------------------

class FrameMessage(BaseModel):
    """
    DEPRECATED path: image_bytes inline in stream.
    Prefer MetadataPacket. FrameMessage is kept for backward compatibility.
    """
    camera_id: str = Field(..., description="Unique ID of the camera")
    frame_id: int = Field(..., description="Sequential frame number")
    timestamp: float = Field(..., description="Unix timestamp of when the frame was captured")
    image_bytes: Optional[bytes] = Field(
        None,
        description=(
            "[DEPRECATED] Raw JPEG binary data inline in the Redis stream. "
            "Use Redis key frame:{camera_id} instead. "
            "This field will be removed in a future release."
        )
    )
    frame_ref: Optional[str] = Field(None, description="Shared memory reference path to local frame")
    width: int
    height: int

    @model_validator(mode="after")
    def warn_if_image_bytes_set(self):
        """Emit a deprecation warning if image_bytes is populated in the stream."""
        if self.image_bytes is not None:
            warnings.warn(
                "FrameMessage.image_bytes is deprecated. "
                "Write frame bytes to Redis key 'frame:{camera_id}' with a 5s TTL "
                "and publish a MetadataPacket to frames_stream instead. "
                "image_bytes will be removed in a future release.",
                DeprecationWarning,
                stacklevel=3,
            )
        return self


class MetadataPacket(BaseModel):
    """
    Canonical metadata-only frame message for the frames_stream pipeline.

    Phase 3 replacement for FrameMessage.
    Contains frame metadata ONLY \u2014 no pixel data.
    Frame JPEG bytes live at Redis key 'frame:{camera_id}' (5s TTL).

    Inference reads bytes directly from Redis:
        img_bytes = redis_client.get_bytes(f'frame:{camera_id}')
    """
    camera_id: str
    frame_id: int
    timestamp: float
    width: int
    height: int
    backend: str = Field(default="opencv", description="Video source backend: opencv|file|gstreamer|deepstream")
    # image_bytes is intentionally absent. Pixel data stays local.



# 2. Detections Stream
# Stream: `detections_stream`
# Published by: Inference Service
# Consumed by: Tracking Service
class BoundingBox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float
    confidence: float
    class_id: int
    class_name: str

class DetectionMessage(BaseModel):
    camera_id: str
    frame_id: int
    timestamp: float
    width: int = 1920   # Native frame width — passed through from FrameMessage
    height: int = 1080  # Native frame height — passed through from FrameMessage
    detections: List[BoundingBox]
    mode: Optional[str] = "day"


# 3. Tracking Stream
# Stream: `tracking_stream`
# Published by: Tracking Service
# Consumed by: Event Engine
class TrackedObject(BaseModel):
    track_id: int = Field(..., description="Persistent ID from the tracker across frames")
    bbox: BoundingBox
    velocity_x: Optional[float] = None
    velocity_y: Optional[float] = None

class TrackingMessage(BaseModel):
    camera_id: str
    frame_id: int
    timestamp: float
    tracks: List[TrackedObject]


# 4. Events Stream
# Stream: `events_stream`
# Published by: Event Engine
# Consumed by: Backend (FastAPI WebSockets), Database Storer
class EventMessage(BaseModel):
    event_id: str = Field(..., description="UUID of the generated event")
    camera_id: str
    timestamp: float
    event_type: str = Field(..., description="e.g., 'line_cross', 'zone_intrusion', 'loitering', 'person_detected'")
    severity: str = Field(default="info", description="'info', 'warning', 'critical'")
    description: str
    track_ids: List[int] = Field(default_factory=list, description="IDs of tracked objects involved")
    snapshot_url: Optional[str] = Field(None, description="URL to the saved event snapshot")
    metadata: Dict[str, Any] = Field(default_factory=dict, description="Additional event context")

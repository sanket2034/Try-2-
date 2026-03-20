from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any


# 1. Frames Stream
# Stream: `frames_stream`
# Published by: Ingestion Service
# Consumed by: Inference Service
class FrameMessage(BaseModel):
    camera_id: str = Field(..., description="Unique ID of the camera")
    frame_id: int = Field(..., description="Sequential frame number")
    timestamp: float = Field(..., description="Unix timestamp of when the frame was captured")
    image_bytes: bytes = Field(..., description="Raw JPEG binary data")
    width: int
    height: int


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
    detections: List[BoundingBox]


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

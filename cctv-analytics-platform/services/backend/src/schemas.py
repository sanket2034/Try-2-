from pydantic import BaseModel, ConfigDict
from datetime import datetime
from typing import List, Dict, Any, Optional
from uuid import UUID

class EventBase(BaseModel):
    camera_id: str
    track_id: Optional[int] = None
    event_type: str
    timestamp: datetime
    severity: str
    description: str
    metadata_json: Dict[str, Any]

class EventCreate(EventBase):
    pass

class EventResponse(EventBase):
    id: UUID
    event_id: Optional[str] = None   # Original UUID from the event engine (for frontend dedup)
    
    model_config = ConfigDict(from_attributes=True)

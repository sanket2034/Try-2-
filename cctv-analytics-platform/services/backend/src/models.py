from sqlalchemy import Column, String, Integer, DateTime, JSON
from sqlalchemy.dialects.postgresql import UUID
import uuid
from .database import Base

class Event(Base):
    __tablename__ = "events"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    camera_id = Column(String, index=True)
    track_id = Column(Integer)
    event_type = Column(String, index=True)
    timestamp = Column(DateTime(timezone=True))
    severity = Column(String)
    description = Column(String)
    metadata_json = Column(JSON) # named metadata_json to avoid conflict with Base.metadata

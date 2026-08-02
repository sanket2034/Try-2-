from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List, Optional
from datetime import datetime
from ..database import get_db
from ..models import Event
from ..schemas import EventResponse

router = APIRouter(prefix="/events", tags=["events"])

@router.get("/", response_model=List[EventResponse])
async def get_events(
    limit: int = 100,
    since: Optional[datetime] = None,
    db: AsyncSession = Depends(get_db)
):
    query = select(Event).order_by(Event.timestamp.desc()).limit(limit)
    if since:
        query = select(Event).filter(Event.timestamp > since).order_by(Event.timestamp.desc()).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()


@router.get("/search", response_model=List[EventResponse])
async def search_events(
    camera_id: Optional[str] = None,
    event_type: Optional[str] = None,
    severity: Optional[str] = None,
    track_id: Optional[int] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    limit: int = 100,
    db: AsyncSession = Depends(get_db)
):
    query = select(Event)
    
    if camera_id:
        query = query.filter(Event.camera_id == camera_id)
    if event_type:
        query = query.filter(Event.event_type == event_type)
    if severity:
        query = query.filter(Event.severity == severity)
    if track_id is not None:
        query = query.filter(Event.track_id == track_id)
    if start_date:
        query = query.filter(Event.timestamp >= start_date)
    if end_date:
        query = query.filter(Event.timestamp <= end_date)
        
    query = query.order_by(Event.timestamp.desc()).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()

@router.get("/type/{event_type}", response_model=List[EventResponse])
async def get_events_by_type(event_type: str, limit: int = 100, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Event).filter(Event.event_type == event_type).order_by(Event.timestamp.desc()).limit(limit))
    return result.scalars().all()

@router.get("/{camera_id}", response_model=List[EventResponse])
async def get_events_by_camera(camera_id: str, limit: int = 100, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Event).filter(Event.camera_id == camera_id).order_by(Event.timestamp.desc()).limit(limit))
    return result.scalars().all()

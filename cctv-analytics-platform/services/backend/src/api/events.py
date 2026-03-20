from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from typing import List
from ..database import get_db
from ..models import Event
from ..schemas import EventResponse

router = APIRouter(prefix="/events", tags=["events"])

@router.get("/", response_model=List[EventResponse])
async def get_events(limit: int = 100, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Event).order_by(Event.timestamp.desc()).limit(limit))
    return result.scalars().all()

@router.get("/{camera_id}", response_model=List[EventResponse])
async def get_events_by_camera(camera_id: str, limit: int = 100, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Event).filter(Event.camera_id == camera_id).order_by(Event.timestamp.desc()).limit(limit))
    return result.scalars().all()

@router.get("/type/{event_type}", response_model=List[EventResponse])
async def get_events_by_type(event_type: str, limit: int = 100, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Event).filter(Event.event_type == event_type).order_by(Event.timestamp.desc()).limit(limit))
    return result.scalars().all()

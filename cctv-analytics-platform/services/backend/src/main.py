from fastapi import FastAPI
import asyncio
import logging
from .database import init_db
from .api import events, camera
from .redis_consumer import consume_events
from .api.websocket_tracking import router as ws_router

from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("BackendApp")

app = FastAPI(title="CCTV Analytics API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(events.router)
app.include_router(camera.router)
app.include_router(ws_router)

@app.on_event("startup")
async def startup_event():
    logger.info("Initializing database...")
    await init_db()
    
    logger.info("Starting Redis consumer background task...")
    asyncio.create_task(consume_events())

@app.get("/health")
async def health_check():
    return {"status": "healthy"}

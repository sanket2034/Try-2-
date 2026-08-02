import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
import asyncio
import logging
from .database import init_db
from .api import events, camera
from .redis_consumer import consume_events
from .api.websocket_tracking import router as ws_router
from .api.camera import start_cache_task, stop_cache_task

from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("BackendApp")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Manages application startup and shutdown lifecycle.
    Replaces deprecated @app.on_event("startup") / @app.on_event("shutdown").
    """
    # --- STARTUP ---
    logger.info("Initializing database...")
    await init_db()

    logger.info("Starting Redis consumer background task...")
    asyncio.create_task(consume_events())

    logger.info("Starting background frame cache proxy task...")
    redis_url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    start_cache_task(redis_url)

    yield  # Application runs here

    # --- SHUTDOWN ---
    logger.info("Stopping background frame cache proxy task...")
    stop_cache_task()


app = FastAPI(title="CCTV Analytics API", lifespan=lifespan)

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


@app.get("/health")
async def health_check():
    return {"status": "healthy"}


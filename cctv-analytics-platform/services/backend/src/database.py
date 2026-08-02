from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, declarative_base
import os

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql+asyncpg://admin:admin_password@postgres:5432/cctv_platform")

# echo=True floods logs with every INSERT — only enable in local debug mode
_sql_echo = os.environ.get("DEBUG", "").lower() in ("1", "true", "yes")
engine = create_async_engine(DATABASE_URL, echo=_sql_echo)
AsyncSessionLocal = sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)

Base = declarative_base()

async def get_db():
    async with AsyncSessionLocal() as session:
        yield session

import asyncio
import logging

logger = logging.getLogger("Database")

async def init_db():
    retries = 10
    while retries > 0:
        try:
            async with engine.begin() as conn:
                from . import models
                await conn.run_sync(Base.metadata.create_all)
                from sqlalchemy import text
                await conn.execute(text("ALTER TABLE events ADD COLUMN IF NOT EXISTS event_id VARCHAR"))
            logger.info("Database initialized successfully.")
            return
        except Exception as e:
            retries -= 1
            logger.warning(f"Database connection failed. Retrying in 2 seconds... ({retries} retries left). Error: {e}")
            await asyncio.sleep(2)
    
    logger.error("Could not connect to database after 10 attempts. Exiting.")
    raise Exception("Database connection failed.")

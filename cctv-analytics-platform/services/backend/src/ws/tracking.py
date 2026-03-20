import asyncio
import json
import logging
import os
from typing import List

import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

logger = logging.getLogger("WSTracking")

router = APIRouter(tags=["websocket"])


class ConnectionManager:
    """Manages active WebSocket connections and broadcasts messages."""

    def __init__(self) -> None:
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.append(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)

    async def broadcast(self, message: str) -> None:
        dead: List[WebSocket] = []
        for connection in self.active_connections:
            try:
                await connection.send_text(message)
            except Exception:
                dead.append(connection)
        for conn in dead:
            self.disconnect(conn)


manager = ConnectionManager()


@router.websocket("/ws/tracking")
async def tracking_ws(websocket: WebSocket) -> None:
    """
    WebSocket endpoint that subscribes to the Redis `tracking_stream`
    and broadcasts each tracking message to all connected clients.
    """
    await manager.connect(websocket)
    logger.info("Client connected")

    redis_url: str = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    redis_client: aioredis.Redis = await aioredis.from_url(
        redis_url, decode_responses=True
    )

    # Start reading from the *current* tail of the stream (only new messages)
    last_id: str = "$"

    try:
        while True:
            try:
                # XREAD with a 500 ms block to avoid a hot loop
                entries = await redis_client.xread(
                    {"tracking_stream": last_id}, block=500, count=100
                )

                if not entries:
                    # No new messages in this window — check if client is still alive
                    await asyncio.sleep(0)
                    continue

                # entries = [(stream_name, [(msg_id, fields_dict), ...])]
                for _stream, messages in entries:
                    for msg_id, fields in messages:
                        last_id = msg_id  # advance the cursor

                        # bbox may be stored as a JSON string
                        bbox = fields.get("bbox", "[]")
                        try:
                            bbox = json.loads(bbox)
                        except (json.JSONDecodeError, TypeError):
                            pass  # keep as-is if not valid JSON

                        # confidence / timestamp may be stored as strings
                        try:
                            confidence = float(fields.get("confidence", 0.0))
                        except (ValueError, TypeError):
                            confidence = 0.0

                        try:
                            timestamp = float(fields.get("timestamp", 0.0))
                        except (ValueError, TypeError):
                            timestamp = 0.0

                        payload = {
                            "camera_id": fields.get("camera_id", ""),
                            "track_id": fields.get("track_id", ""),
                            "class_name": fields.get("class_name", ""),
                            "bbox": bbox,
                            "confidence": confidence,
                            "timestamp": timestamp,
                        }

                        logger.info("Streaming tracking message")
                        await manager.broadcast(json.dumps(payload))

            except aioredis.RedisError as exc:
                logger.error("Redis error in tracking stream: %s", exc)
                await asyncio.sleep(2)

    except WebSocketDisconnect:
        logger.info("Client disconnected")
    finally:
        manager.disconnect(websocket)
        await redis_client.aclose()

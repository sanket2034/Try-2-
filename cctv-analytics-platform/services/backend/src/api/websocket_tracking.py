from fastapi import APIRouter, WebSocket, WebSocketDisconnect
import asyncio
import redis.asyncio as aioredis
import os
import msgpack
import logging

logger = logging.getLogger("TrackingWS")
router = APIRouter()


@router.websocket("/ws/tracking")
async def tracking_ws(websocket: WebSocket):
    await websocket.accept()
    logger.info("WebSocket client connected")

    redis_url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    # Binary mode required for msgpack
    redis_client = await aioredis.from_url(redis_url, decode_responses=False)

    # "$" means: only deliver messages written AFTER this connection was established
    last_id = "$"

    # Start a background task to receive from the websocket to detect client disconnects
    async def detect_disconnect():
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            logger.info("WebSocket disconnect detected in heartbeat task")
        except Exception as exc:
            logger.debug(f"Heartbeat task exception: {exc}")

    disconnect_task = asyncio.create_task(detect_disconnect())

    try:
        while not disconnect_task.done():
            entries = await redis_client.xread(
                {"tracking_stream": last_id},
                block=500,   # 500ms max wait — keeps UI responsive
                count=5,     # Limit burst to 5 frames per poll (avoids flooding browser)
            )

            if not entries:
                # No new data — let the loop breathe
                await asyncio.sleep(0.01)
                continue

            # Pick only the LATEST frame per camera to avoid sending stale frames
            latest_per_camera: dict[str, tuple] = {}

            for _stream, messages in entries:
                for entry_id, data in messages:
                    # Always advance the cursor regardless of parse success
                    last_id = entry_id.decode() if isinstance(entry_id, bytes) else entry_id

                    if b'data' not in data:
                        continue

                    try:
                        payload = msgpack.unpackb(data[b'data'], raw=False)
                    except Exception as exc:
                        logger.warning(f"msgpack decode error: {exc}")
                        continue

                    cam_id = payload.get("camera_id", "default")
                    latest_per_camera[cam_id] = (entry_id, payload)

            # Send one consolidated message per camera (latest frame only)
            for cam_id, (entry_id, payload) in latest_per_camera.items():
                frame_id  = payload.get("frame_id", 0)
                timestamp = float(payload.get("timestamp", 0))
                raw_tracks = payload.get("tracks", [])

                frame_tracks = []
                for track in raw_tracks:
                    bbox_obj = track.get("bbox", {})
                    vx = track.get("velocity_x", 0) or 0
                    vy = track.get("velocity_y", 0) or 0
                    frame_tracks.append({
                        "track_id":   int(track.get("track_id", 0)),
                        "class_name": bbox_obj.get("class_name", "unknown"),
                        "confidence": float(bbox_obj.get("confidence", 0)),
                        "velocity_x": float(vx),
                        "velocity_y": float(vy),
                        # bbox as [x1, y1, x2, y2] in native pixel coords (e.g. 1920×1080)
                        "bbox": [
                            bbox_obj.get("x1", 0),
                            bbox_obj.get("y1", 0),
                            bbox_obj.get("x2", 0),
                            bbox_obj.get("y2", 0),
                        ],
                    })

                await websocket.send_json({
                    "camera_id": cam_id,
                    "frame_id":  int(frame_id),
                    "timestamp": timestamp,
                    "tracks":    frame_tracks,
                })

    except WebSocketDisconnect:
        logger.info("WebSocket client disconnected")
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        if not disconnect_task.done():
            disconnect_task.cancel()
        await redis_client.aclose()
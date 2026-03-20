import asyncio
import logging
import os
import base64
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
import redis.asyncio as aioredis

logger = logging.getLogger("CameraStream")
router = APIRouter(prefix="/stream", tags=["camera"])

async def frame_generator(camera_id: str, redis_url: str):
    """
    Subscribes to Redis frames_stream and yields MJPEG frames.
    Always skips to the latest frame for the given camera to prevent stuttering.
    Paces delivery at ~10 FPS to prevent browser buffer overrun.
    """
    redis = await aioredis.from_url(redis_url, decode_responses=True)
    last_id = "$"
    TARGET_FPS = 10
    frame_interval = 1.0 / TARGET_FPS

    try:
        while True:
            frame_start = asyncio.get_event_loop().time()

            entries = await redis.xread(
                {"frames_stream": last_id},
                block=3000,
                count=20  # Read a batch and pick the latest
            )

            if not entries:
                continue

            # Find the latest frame for this camera
            latest_frame = None
            for stream, messages in entries:
                for msg_id, data in messages:
                    last_id = msg_id
                    if data.get("camera_id") == camera_id:
                        latest_frame = data

            if latest_frame:
                image_base64 = latest_frame.get("image_base64")
                if image_base64:
                    try:
                        frame_bytes = base64.b64decode(image_base64)
                        yield (b'--frame\r\n'
                               b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
                    except Exception as e:
                        logger.error(f"Error decoding frame: {e}")

            # Pace delivery to target FPS
            elapsed = asyncio.get_event_loop().time() - frame_start
            sleep_time = frame_interval - elapsed
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)

    except Exception as e:
        logger.error(f"Stream error for {camera_id}: {e}")
    finally:
        await redis.aclose()

@router.get("/camera/{camera_id}")
async def stream_camera(camera_id: str):
    redis_url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    return StreamingResponse(
        frame_generator(camera_id, redis_url),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )

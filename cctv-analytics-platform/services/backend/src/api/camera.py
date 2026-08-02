import asyncio
import logging
import os
import msgpack
import cv2
import numpy as np
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
import redis.asyncio as aioredis
from shared.utils.frame_store import frame_store

logger = logging.getLogger("CameraStream")
router = APIRouter(prefix="/stream", tags=["camera"])

LATEST_FRAMES = {}  # camera_id -> bytes
LATEST_DEBUG_TRACKS = {}  # camera_id -> list of track dicts
cache_lock = asyncio.Lock()
debug_cache_lock = asyncio.Lock()
background_task = None
debug_background_task = None

async def update_frame_cache(redis_url: str):
    """
    Reads frames_stream from Redis. For each frame message, resolves the JPEG bytes:
      1. If 'image_bytes' is in the payload, use it directly (legacy mode).
      2. Otherwise look up the pre-stored JPEG in Redis key 'frame:{camera_id}'.

    NOTE: frame_store (in-process dict) cannot share data between the ingestion
    container and the backend container. We therefore use Redis as the shared buffer.
    """
    logger.info("Starting background frame cache proxy task...")
    last_id = "$"
    retry_delay = 1.0

    while True:
        try:
            redis = await aioredis.from_url(
                redis_url,
                decode_responses=False,
                socket_timeout=10,
                socket_connect_timeout=5,
                socket_keepalive=True,
                health_check_interval=15,
            )
            await redis.ping()  # Verify connection before entering loop
            logger.info("Frame cache proxy connected to Redis.")
            retry_delay = 1.0  # Reset backoff on successful connect

            while True:
                entries = await redis.xread(
                    {"frames_stream": last_id},
                    block=500,
                    count=50
                )

                if not entries:
                    await asyncio.sleep(0.01)
                    continue

                async with cache_lock:
                    for stream, messages in entries:
                        for msg_id, data in messages:
                            last_id = msg_id
                            if b'data' in data:
                                try:
                                    payload = msgpack.unpackb(data[b'data'], raw=False)
                                    cam_id = payload.get("camera_id")
                                    if not cam_id:
                                        continue

                                    img_bytes = payload.get("image_bytes")
                                    if img_bytes:
                                        # Legacy: full frame in payload
                                        LATEST_FRAMES[cam_id] = img_bytes
                                    else:
                                        # Standard: fetch JPEG stored by ingestion
                                        frame_bytes = await redis.get(f"frame:{cam_id}")
                                        if frame_bytes:
                                            LATEST_FRAMES[cam_id] = frame_bytes
                                except Exception as e:
                                    logger.error(f"Failed to unpack background frame: {e}")

                await asyncio.sleep(0.005)

        except asyncio.CancelledError:
            logger.info("Background frame cache proxy task cancelled.")
            break
        except Exception as e:
            logger.error(f"Frame cache proxy error: {e}. Reconnecting in {retry_delay:.1f}s...")
            await asyncio.sleep(retry_delay)
            retry_delay = min(retry_delay * 1.5, 10.0)  # Exponential backoff capped at 10s


async def update_debug_cache(redis_url: str):
    """
    Subscribes to Redis debug_stream in the background.
    Caches the latest track status for developer mode overlays.
    """
    logger.info("Starting background debug cache proxy task...")
    last_id = "$"
    retry_delay = 1.0

    while True:
        try:
            redis = await aioredis.from_url(
                redis_url,
                decode_responses=False,
                socket_timeout=10,
                socket_connect_timeout=5,
                socket_keepalive=True,
                health_check_interval=15,
            )
            await redis.ping()
            logger.info("Debug cache proxy connected to Redis.")
            retry_delay = 1.0

            while True:
                entries = await redis.xread(
                    {"debug_stream": last_id},
                    block=500,
                    count=50
                )

                if not entries:
                    await asyncio.sleep(0.01)
                    continue

                async with debug_cache_lock:
                    for stream, messages in entries:
                        for msg_id, data in messages:
                            last_id = msg_id
                            if b'data' in data:
                                try:
                                    payload = msgpack.unpackb(data[b'data'], raw=False)
                                    cam_id = payload.get("camera_id")
                                    tracks = payload.get("tracks")
                                    if cam_id and tracks is not None:
                                        LATEST_DEBUG_TRACKS[cam_id] = tracks
                                except Exception as e:
                                    logger.error(f"Failed to unpack debug info: {e}")

                await asyncio.sleep(0.005)

        except asyncio.CancelledError:
            logger.info("Background debug cache proxy task cancelled.")
            break
        except Exception as e:
            logger.error(f"Debug cache proxy error: {e}. Reconnecting in {retry_delay:.1f}s...")
            await asyncio.sleep(retry_delay)
            retry_delay = min(retry_delay * 1.5, 10.0)

def start_cache_task(redis_url: str):
    global background_task, debug_background_task
    background_task = asyncio.create_task(update_frame_cache(redis_url))
    debug_background_task = asyncio.create_task(update_debug_cache(redis_url))

def stop_cache_task():
    if background_task:
        background_task.cancel()
    if debug_background_task:
        debug_background_task.cancel()

async def frame_generator(camera_id: str, debug_mode: bool = False):
    """
    Yields MJPEG frames directly from the local LATEST_FRAMES dictionary.
    Paces delivery and overlays developer rule debugger if debug_mode is True.
    """
    TARGET_FPS = 10
    frame_interval = 1.0 / TARGET_FPS
    last_yielded_bytes = None

    while True:
        frame_start = asyncio.get_event_loop().time()
        
        async with cache_lock:
            frame_val = LATEST_FRAMES.get(camera_id)
            
        frame_bytes = None
        if isinstance(frame_val, bytes):
            frame_bytes = frame_val
        elif isinstance(frame_val, str):
            frame_bytes = frame_store.read_frame(frame_val)
            
        async with debug_cache_lock:
            debug_tracks = LATEST_DEBUG_TRACKS.get(camera_id, [])

        if frame_bytes and frame_bytes != last_yielded_bytes:
            # Render debug overlays on the frame if developer mode is enabled
            if debug_mode:
                nparr = np.frombuffer(frame_bytes, np.uint8)
                img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                if img is not None:
                    for trk in debug_tracks:
                        bbox = trk.get("bbox", [0, 0, 0, 0])
                        x1, y1, x2, y2 = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
                        track_id = trk.get("track_id")
                        class_name = trk.get("class_name", "unknown")
                        zone_membership = trk.get("zone_membership", "NO")
                        helmet_overlap = trk.get("helmet_overlap", "N/A")
                        dwell_time = trk.get("dwell_time", 0.0)
                        rule_state = trk.get("rule_state", "NORMAL")
                        countdown = trk.get("countdown", 0.0)

                        # Bounding Box color based on active state
                        if rule_state == "ALERT_FIRED":
                            color = (0, 0, 255)  # Red
                        elif rule_state == "PENDING_ALERT":
                            color = (0, 165, 255)  # Orange
                        else:
                            color = (0, 255, 0)  # Green

                        # Draw bounding box
                        cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)

                        # Build debug info lines
                        lines = [
                            f"Track {track_id} ({class_name})",
                            f"Danger Zone: {zone_membership}",
                            f"Helmet overlap: {helmet_overlap}",
                            f"Dwell Time: {dwell_time:.1f} sec",
                            f"Rule State: {rule_state}"
                        ]
                        if rule_state == "PENDING_ALERT" and countdown > 0:
                            lines.append(f"Countdown: {countdown:.1f} sec remaining")

                        # Text card positioning
                        tx = x2 + 10
                        ty = y1
                        if tx + 240 > img.shape[1]:
                            tx = max(10, x1 - 250)

                        card_w = 240
                        card_h = len(lines) * 20 + 10

                        # Draw text background card (dark grey, translucent)
                        overlay = img.copy()
                        cv2.rectangle(overlay, (tx, ty), (tx + card_w, ty + card_h), (25, 25, 30), -1)
                        cv2.addWeighted(overlay, 0.85, img, 0.15, 0, img)
                        
                        # Draw visual card outline
                        cv2.rectangle(img, (tx, ty), (tx + card_w, ty + card_h), color, 1)

                        # Print each info line inside card
                        for idx, line in enumerate(lines):
                            cv2.putText(
                                img,
                                line,
                                (tx + 10, ty + (idx + 1) * 20),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.45,
                                (255, 255, 255),
                                1,
                                cv2.LINE_AA
                            )

                    ret, encoded_img = cv2.imencode('.jpg', img)
                    if ret:
                        frame_bytes = encoded_img.tobytes()

            last_yielded_bytes = frame_bytes
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
                   
        # Pace delivery to target FPS
        elapsed = asyncio.get_event_loop().time() - frame_start
        sleep_time = frame_interval - elapsed
        if sleep_time > 0:
            await asyncio.sleep(sleep_time)
        else:
            await asyncio.sleep(0.01)

@router.get("/camera/{camera_id}")
async def stream_camera(camera_id: str, debug: bool = False):
    developer_mode = (os.environ.get("DEVELOPER_MODE") == "true") or debug
    return StreamingResponse(
        frame_generator(camera_id, debug_mode=developer_mode),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )

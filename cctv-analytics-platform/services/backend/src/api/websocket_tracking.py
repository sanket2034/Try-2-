from fastapi import APIRouter, WebSocket
import asyncio
import redis.asyncio as aioredis
import os
import msgpack

router = APIRouter()

@router.websocket("/ws/tracking")
async def tracking_ws(websocket: WebSocket):
    await websocket.accept()
    print("WebSocket client connected")

    redis_url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    # Binary mode for msgpack
    redis_client = await aioredis.from_url(redis_url, decode_responses=False)

    last_id = "$"

    try:
        while True:
            entries = await redis_client.xread(
                {"tracking_stream": last_id},
                block=1000,
                count=10
            )

            if entries:
                for stream, messages in entries:
                    for entry_id, data in messages:
                        # Unpack msgpack from 'data' field
                        if b'data' in data:
                            try:
                                payload = msgpack.unpackb(data[b'data'], raw=False)
                            except Exception:
                                continue
                        else:
                            continue

                        camera_id = payload.get("camera_id")
                        frame_id = payload.get("frame_id", 0)
                        timestamp = float(payload.get("timestamp", 0))
                        tracks = payload.get("tracks", [])

                        # Build all bboxes for this frame in one message
                        frame_tracks = []
                        for track in tracks:
                            bbox_obj = track.get("bbox", {})
                            frame_tracks.append({
                                "track_id": int(track.get("track_id", 0)),
                                "class_name": bbox_obj.get("class_name", ""),
                                "confidence": float(bbox_obj.get("confidence", 0)),
                                "bbox": [
                                    bbox_obj.get("x1", 0),
                                    bbox_obj.get("y1", 0),
                                    bbox_obj.get("x2", 0),
                                    bbox_obj.get("y2", 0),
                                ],
                            })

                        # Send one message per frame with all tracks batched
                        await websocket.send_json({
                            "camera_id": camera_id,
                            "frame_id": int(frame_id),
                            "timestamp": timestamp,
                            "tracks": frame_tracks,
                        })
            else:
                await asyncio.sleep(0.01)

    except Exception as e:
        print("WebSocket error:", e)
    finally:
        await redis_client.aclose()
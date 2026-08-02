import asyncio
import logging
import os
from datetime import datetime, timezone
import redis.asyncio as aioredis
import msgpack
from sqlalchemy.ext.asyncio import AsyncSession
from .database import AsyncSessionLocal
from .models import Event
from .api.camera import LATEST_FRAMES, LATEST_DEBUG_TRACKS
from shared.utils.frame_store import frame_store
from shared.utils.storage_policy import storage_policy

import socket

logger = logging.getLogger("RedisConsumer")


async def consume_events():
    redis_url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    stream_name = "events_stream"
    group_name = "backend_group"
    consumer_name = f"backend_worker_{socket.gethostname()}"

    # Connect in binary mode for msgpack
    redis_client = aioredis.from_url(redis_url, decode_responses=False)

    # Retry group creation until Redis is ready
    while True:
        try:
            await redis_client.xgroup_create(
                name=stream_name, groupname=group_name, id="$", mkstream=True
            )
            logger.info(f"Consumer group {group_name} created for {stream_name}")
            break
        except aioredis.ResponseError as e:
            if "BUSYGROUP" in str(e):
                break
            logger.warning(f"ResponseError during group creation (Redis might be loading): {e}. Retrying in 2s...")
            await asyncio.sleep(2)
        except Exception as e:
            logger.warning(f"Error connecting to Redis for group creation: {e}. Retrying in 2s...")
            await asyncio.sleep(2)

    logger.info(f"Started consuming events from {stream_name}...")

    while True:
        try:
            entries = await redis_client.xreadgroup(
                groupname=group_name,
                consumername=consumer_name,
                streams={stream_name: ">"},
                count=10,
                block=2000,
            )

            if not entries:
                continue

            async with AsyncSessionLocal() as db:
                count = 0
                acked_ids = []
                for stream, messages in entries:
                    for msg_id, raw_payload in messages:
                        # Unpack msgpack payload from the 'data' field
                        if b'data' in raw_payload:
                            try:
                                payload = msgpack.unpackb(raw_payload[b'data'], raw=False)
                            except Exception as e:
                                logger.error(f"Failed to unpack msgpack: {e}")
                                continue
                        else:
                            continue

                        new_event = Event(
                            event_id=payload.get("event_id"),  # Original UUID from event engine
                            camera_id=payload["camera_id"],
                            track_id=payload["track_ids"][0] if payload.get("track_ids") else None,
                            event_type=payload["event_type"],
                            timestamp=datetime.fromtimestamp(
                                float(payload["timestamp"]), tz=timezone.utc
                            ),
                            severity=payload["severity"],
                            description=payload["description"],
                            metadata_json=payload.get("metadata", {}),
                        )
                        db.add(new_event)
                        count += 1
                        acked_ids.append(msg_id)

                        # Priority #4: Event Snapshots
                        # Phase 7: Gated by StoragePolicy — severity tier + rate limit
                        if storage_policy.should_save_snapshot(payload):
                          try:
                            # Base directory for events
                            events_base_dir = os.environ.get("EVENTS_DIR", "/app/events" if os.path.exists("/app") else "./events")
                            os.makedirs(events_base_dir, exist_ok=True)

                            # Find next event index
                            existing = [d for d in os.listdir(events_base_dir) if os.path.isdir(os.path.join(events_base_dir, d)) and d.startswith("event_")]
                            nums = []
                            for d in existing:
                                try:
                                    nums.append(int(d.split("_")[1]))
                                except ValueError:
                                    pass
                            next_idx = max(nums) + 1 if nums else 1
                            event_folder_name = f"event_{next_idx:03d}"
                            event_dir = os.path.join(events_base_dir, event_folder_name)
                            os.makedirs(event_dir, exist_ok=True)
                            
                            # 1. Save snapshot.jpg
                            cam_id = payload.get("camera_id")
                            img_val = LATEST_FRAMES.get(cam_id)
                            img_bytes = None
                            if isinstance(img_val, bytes):
                                img_bytes = img_val
                            elif isinstance(img_val, str):
                                img_bytes = frame_store.read_frame(img_val)
                                
                            if img_bytes:
                                with open(os.path.join(event_dir, "snapshot.jpg"), "wb") as sf:
                                    sf.write(img_bytes)
                            else:
                                logger.warning(f"No cached frame found for camera {cam_id}; snapshot.jpg not saved.")
                                
                            # 2. Save metadata.json
                            track_ids = payload.get("track_ids", [])
                            track_id = track_ids[0] if track_ids else None
                            
                            meta_to_save = {
                                "event_type": payload.get("event_type"),
                                "timestamp": payload.get("timestamp"),
                                "camera_id": cam_id,
                                "track_id": track_id,
                                "reason": payload.get("metadata", {}).get("reason", [payload.get("description", "No reason provided")]),
                                "event_confidence": payload.get("metadata", {}).get("event_confidence"),
                                "confidence_breakdown": payload.get("metadata", {}).get("confidence_breakdown")
                            }
                            import json
                            with open(os.path.join(event_dir, "metadata.json"), "w") as mf:
                                json.dump(meta_to_save, mf, indent=2)
                                
                            # 3. Save tracks.json
                            tracks_to_save = LATEST_DEBUG_TRACKS.get(cam_id, [])
                            with open(os.path.join(event_dir, "tracks.json"), "w") as tf:
                                json.dump(tracks_to_save, tf, indent=2)
                                
                            # 4. Save timeline.json
                            timeline_to_save = {
                                "track_id": int(track_id) if track_id is not None else None,
                                "camera_id": cam_id,
                                "timeline": payload.get("metadata", {}).get("timeline", [])
                            }
                            with open(os.path.join(event_dir, "timeline.json"), "w") as tlf:
                                json.dump(timeline_to_save, tlf, indent=2)
                                
                            logger.info(f"Successfully saved event snapshot, metadata, tracks, and timeline to {event_dir}")
                          except Exception as snapshot_err:
                            logger.error(f"Failed to save event snapshot: {snapshot_err}")
                        else:
                          logger.debug(
                            f"StoragePolicy: Skipped snapshot for "
                            f"{payload.get('event_type')} / {payload.get('severity')} "
                            f"(camera: {payload.get('camera_id')})"
                          )

                await db.commit()
                
                # Acknowledge messages in Redis only after database commit succeeds
                for msg_id in acked_ids:
                    await redis_client.xack(stream_name, group_name, msg_id)

                logger.info(f"Stored {count} events")

        except Exception as e:
            logger.error(f"Error in Redis consumer: {e}")
            await asyncio.sleep(5)

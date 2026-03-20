import asyncio
import logging
import os
import redis.asyncio as aioredis
import msgpack
from sqlalchemy.ext.asyncio import AsyncSession
from .database import AsyncSessionLocal
from .models import Event

import socket

logger = logging.getLogger("RedisConsumer")

async def consume_events():
    redis_url = os.environ.get("REDIS_URL", "redis://redis:6379/0")
    stream_name = "events_stream"
    group_name = "backend_group"
    consumer_name = f"backend_worker_{socket.gethostname()}"

    # Connect in binary mode for msgpack
    redis_client = aioredis.from_url(redis_url, decode_responses=False)

    # Create consumer group if it doesn't exist
    try:
        await redis_client.xgroup_create(
            name=stream_name, groupname=group_name, id="$", mkstream=True
        )
        logger.info(f"Consumer group {group_name} created for {stream_name}")
    except aioredis.ResponseError as e:
        if "BUSYGROUP" not in str(e):
            raise

    logger.info(f"Started consuming events from {stream_name}...")

    while True:
        try:
            entries = await redis_client.xreadgroup(
                groupname=group_name,
                consumername=consumer_name,
                streams={stream_name: ">"},
                count=10,
                block=5000,
            )

            if not entries:
                continue

            async with AsyncSessionLocal() as db:
                count = 0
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

                        await redis_client.xack(stream_name, group_name, msg_id)

                await db.commit()
                logger.info(f"Stored {count} events")

        except Exception as e:
            logger.error(f"Error in Redis consumer: {e}")
            await asyncio.sleep(5)

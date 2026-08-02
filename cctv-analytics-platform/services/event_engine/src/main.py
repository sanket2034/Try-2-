import os
import signal
import sys
import time
import logging
import uuid

# Explicitly add paths to resolve 'shared' and 'core' modules
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')))

from shared.utils.redis_client import RedisStreamClient
from shared.schemas.messages import TrackingMessage, EventMessage
from core.rules.engine import RuleEngine

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(levelname)s] - %(name)s: %(message)s'
)
logger = logging.getLogger("EventEngineApp")

running = True

def shutdown_handler(signum, frame):
    global running
    logger.info("Shutdown signal received, stopping...")
    running = False

def main():
    global running
    signal.signal(signal.SIGINT, shutdown_handler)
    signal.signal(signal.SIGTERM, shutdown_handler)

    redis_url = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
    
    tracking_stream = "tracking_stream"
    events_stream = "events_stream"
    group_name = "event_engine_group"
    consumer_name = os.environ.get('HOSTNAME', f'event_engine_{int(time.time())}')

    logger.info("Initializing Plugin-Based Rule Engine...")
    engine = RuleEngine()

    logger.info(f"Connecting to Redis at {redis_url}")
    redis_client = RedisStreamClient(redis_url=redis_url)
    redis_client.create_consumer_group(tracking_stream, group_name)

    logger.info(f"Starting event engine consumer loop as '{consumer_name}'")
    message_count = 0

    while running:
        messages = redis_client.consume_messages(
            stream_name=tracking_stream,
            group_name=group_name,
            consumer_name=consumer_name,
            count=10,
            block_ms=2000
        )

        if not messages:
            continue

        for msg in messages:
            if not running:
                break
                
            try:
                message_count += 1
                msg_id = msg['id']
                payload = msg['payload']

                # Handle camera reset sentinel published by tracking service on video loop.
                # Must be checked BEFORE TrackingMessage construction — the sentinel payload
                # contains a '_reset' key that Pydantic would reject with a ValidationError.
                if payload.get('_reset'):
                    cam_id = payload.get('camera_id', '')
                    logger.info(f"[{cam_id}] Received camera reset signal. Flushing RuleEngine state.")
                    engine.reset_camera(cam_id)
                    redis_client.acknowledge_message(tracking_stream, group_name, msg_id)
                    continue

                track_msg = TrackingMessage(**payload)
                camera_id = track_msg.camera_id
                timestamp = track_msg.timestamp
                
                if message_count % 100 == 0:
                    logger.info(f"Processed {message_count} messages. Latest frame: {track_msg.frame_id} from {camera_id} with {len(track_msg.tracks)} tracks")

                # Convert pydantic models to dicts for the engine
                tracks = [t.model_dump() for t in track_msg.tracks]
                
                # Evaluate rules using our plugin engine
                events_generated = engine.evaluate(camera_id, timestamp, tracks)
                
                # Publish debug info for developer mode overlays
                debug_tracks = getattr(engine, 'latest_debug_tracks', [])
                if debug_tracks:
                    redis_client.publish_message(
                        stream_name="debug_stream",
                        payload={
                            "camera_id": camera_id,
                            "frame_id": int(track_msg.frame_id),
                            "timestamp": float(timestamp),
                            "tracks": debug_tracks
                        },
                        max_len=100
                    )
                
                for evt in events_generated:
                    severity_map = {
                        'LOITERING': 'critical',
                        'WRONG_WAY': 'critical',
                        'SPEED_VIOLATION': 'critical',
                        'CROWD_FORMATION': 'warning',
                        'LINE_CROSSING': 'warning',
                        'OBJECT_REMOVED': 'warning',
                        'ZONE_ENTRY': 'info',
                        'ZONE_EXIT': 'info',
                        'PPE_VIOLATION': 'critical',
                        'FIRE_VIOLATION': 'critical'
                    }
                    severity = severity_map.get(evt['event_type'], 'info')

                    event_schema = EventMessage(
                        event_id=str(uuid.uuid4()),
                        camera_id=camera_id,
                        timestamp=timestamp,
                        event_type=evt['event_type'],
                        severity=severity,
                        description=evt['description'],
                        track_ids=[evt['track_id']],
                        metadata=evt.get('metadata', {})
                    )
                    
                    redis_client.publish_message(
                        stream_name=events_stream,
                        payload=event_schema.model_dump(),
                        max_len=500
                    )
                    
                    logger.info(f"[EVENT] {evt['event_type']} detected for track_id={evt['track_id']} camera={camera_id}")

                # Acknowledge tracking message
                redis_client.acknowledge_message(tracking_stream, group_name, msg_id)
                
            except Exception as e:
                logger.error(f"Error processing message {msg['id']}: {e}")

    logger.info("Event engine exited gracefully.")

if __name__ == "__main__":
    main()

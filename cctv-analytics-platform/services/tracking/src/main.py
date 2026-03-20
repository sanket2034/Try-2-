import os
import signal
import sys
import logging
import time
import sys
import os

# Explicitly add /app to path to resolve 'shared' module
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from pathlib import Path

# Add the project root to sys.path to resolve 'shared' and 'services' imports
project_root = Path(__file__).resolve().parent.parent.parent.parent
sys.path.append(str(project_root))

from shared.utils.redis_client import RedisStreamClient
from shared.schemas.messages import DetectionMessage, TrackingMessage, TrackedObject, BoundingBox
from src.tracker import MultiCameraTracker

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(levelname)s] - %(name)s: %(message)s'
)
logger = logging.getLogger("TrackingService")

running = True

def shutdown_handler(signum, frame):
    global running
    logger.info("Shutdown signal received, triggering graceful stop...")
    running = False

from concurrent.futures import ThreadPoolExecutor
from queue import Queue

class CameraTrackingWorker:
    def __init__(self, camera_id: str, redis_client: RedisStreamClient):
        self.camera_id = camera_id
        self.redis_client = redis_client
        self.queue = Queue(maxsize=10) # Backpressure per camera
        self.tracker = MultiCameraTracker()
        self.tracking_stream = "tracking_stream"

    def process_loop(self):
        logger.info(f"Worker for {self.camera_id} started.")
        while running:
            try:
                msg_data = self.queue.get(timeout=1.0)
                msg_id, det_payload = msg_data
                
                det_msg = DetectionMessage.model_construct(**det_payload)
                
                # Double-check latency before processing
                latency = time.time() - det_msg.timestamp
                if latency > 1.5: # Strict production limit
                    logger.warning(f"[{self.camera_id}] Skipping stale frame {det_msg.frame_id} ({latency:.1f}s delay)")
                    continue

                # Convert to dicts for tracker
                det_dicts = [d.model_dump() for d in det_msg.detections]
                
                start_time = time.time()
                tracked_outputs = self.tracker.update(
                    camera_id=self.camera_id,
                    detections=det_dicts,
                    frame_id=det_msg.frame_id,
                    timestamp=det_msg.timestamp,
                )
                
                # Build tracking message
                pydantic_tracks = [
                    TrackedObject(
                        track_id=trk['track_id'],
                        bbox=BoundingBox(**trk['bbox']),
                        velocity_x=trk.get('velocity_x'),
                        velocity_y=trk.get('velocity_y'),
                    ) for trk in tracked_outputs
                ]
                
                track_msg = TrackingMessage(
                    camera_id=self.camera_id,
                    frame_id=det_msg.frame_id,
                    timestamp=det_msg.timestamp,
                    tracks=pydantic_tracks
                )
                
                # Publish (msgpack binary)
                self.redis_client.publish_message(
                    stream_name=self.tracking_stream, 
                    payload=track_msg.model_dump(), 
                    max_len=5000 
                )
                
                logger.info(f"[{self.camera_id}] Published {len(pydantic_tracks)} tracks for frame {det_msg.frame_id} (latency: {latency:.2f}s)")
                
            except Exception as e:
                # Re-queue error or timeout is expected when idling
                if not isinstance(e, Queue.__module__.Empty):
                    logger.error(f"[{self.camera_id}] Worker error: {e}")

def main():
    global running
    signal.signal(signal.SIGINT, shutdown_handler)
    signal.signal(signal.SIGTERM, shutdown_handler)

    redis_url = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
    detections_stream = "detections_stream"
    group_name = "tracking_group"
    consumer_name = os.environ.get('HOSTNAME', f'tracking_worker_{int(time.time())}')

    logger.info(f"Connecting to Redis at {redis_url}")
    redis_client = RedisStreamClient(redis_url=redis_url)
    redis_client.create_consumer_group(detections_stream, group_name)
    
    workers = {} # camera_id -> CameraTrackingWorker
    executor = ThreadPoolExecutor(max_workers=20)

    logger.info(f"Starting tracking DISPATCHER loop as '{consumer_name}'")

    while running:
        messages = redis_client.consume_messages(
            stream_name=detections_stream,
            group_name=group_name,
            consumer_name=consumer_name,
            count=10, 
            block_ms=2000
        )

        if not messages:
            continue

        for msg in messages:
            try:
                msg_id = msg['id']
                payload = msg['payload']
                cam_id = payload.get('camera_id')
                
                if not cam_id:
                    redis_client.acknowledge_message(detections_stream, group_name, msg_id)
                    continue

                # Initialize worker for new camera on-the-fly
                if cam_id not in workers:
                    worker = CameraTrackingWorker(cam_id, redis_client)
                    workers[cam_id] = worker
                    executor.submit(worker.process_loop)
                
                # Dispatch to worker queue (non-blocking if possible)
                try:
                    workers[cam_id].queue.put_nowait((msg_id, payload))
                except Exception:
                    logger.warning(f"Worker queue for {cam_id} full! Dropping frame.")
                
                # ACK immediately so Dispatcher isn't blocked by worker speed
                redis_client.acknowledge_message(detections_stream, group_name, msg_id)
                
            except Exception as e:
                logger.error(f"Dispatcher error: {e}")

    logger.info("Tracking service exiting...")
    executor.shutdown(wait=False)

if __name__ == "__main__":
    main()

import os
import signal
import sys
import logging
import time
import sys
import os

# Explicitly add /app to path to resolve 'shared' module
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from shared.utils.redis_client import RedisStreamClient
from shared.schemas.messages import FrameMessage, DetectionMessage, BoundingBox
from src.detector import ObjectDetector

# Configure structured logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(levelname)s] - %(name)s: %(message)s'
)
logger = logging.getLogger("InferenceWorker")

running = True

def shutdown_handler(signum, frame):
    global running
    logger.info("Shutdown signal received, triggering graceful stop...")
    running = False

def main():
    global running
    signal.signal(signal.SIGINT, shutdown_handler)
    signal.signal(signal.SIGTERM, shutdown_handler)

    # Configuration mapped from Docker environment
    redis_url = os.environ.get('REDIS_URL', 'redis://localhost:6379/0')
    frames_stream = "frames_stream"
    detections_stream = "detections_stream"
    group_name = "inference_group"
    
    # Generate unique consumer name (useful for K8s pod scaling)
    consumer_name = os.environ.get('HOSTNAME', f'inference_worker_{int(time.time())}')

    logger.info(f"Connecting to Redis at {redis_url}")
    redis_client = RedisStreamClient(redis_url=redis_url)
    
    # Initialize detector (triggers model weights download if required)
    logger.info("Initializing Object Detector...")
    detector = ObjectDetector(model_name='yolov8n.pt', confidence_threshold=0.25)

    # Ensure Redis consumer group exists (creates the stream if missing)
    redis_client.create_consumer_group(frames_stream, group_name)

    logger.info(f"Starting inference consumer loop as '{consumer_name}'")

    while running:
        # Block for max 2 seconds waiting for new frames
        messages = redis_client.consume_messages(
            stream_name=frames_stream,
            group_name=group_name,
            consumer_name=consumer_name,
            count=5,
            block_ms=2000
        )

        if not messages:
            continue

        # ── Backpressure: keep only the latest frame per camera ──
        latest_per_camera = {}  # camera_id -> (index, msg)
        for i, msg in enumerate(messages):
            cam = msg['payload'].get('camera_id', '')
            latest_per_camera[cam] = (i, msg)

        latest_indices = {idx for idx, _ in latest_per_camera.values()}

        for i, msg in enumerate(messages):
            if not running:
                break

            msg_id = msg['id']

            # Skip stale frames — ACK but don't process
            if i not in latest_indices:
                redis_client.acknowledge_message(frames_stream, group_name, msg_id)
                continue
                
            try:
                payload = msg['payload']
                
                # Skip full Pydantic validation on trusted internal messages
                frame_msg = FrameMessage.model_construct(**payload)
                
                # Perform Object Detection
                start_time = time.time()
                raw_detections = detector.detect(frame_msg.image_bytes)
                duration_ms = (time.time() - start_time) * 1000
                
                # Build detection payload directly (skip Pydantic construction)
                det_payload = {
                    'camera_id': frame_msg.camera_id,
                    'frame_id': int(frame_msg.frame_id),
                    'timestamp': float(frame_msg.timestamp),
                    'detections': raw_detections,
                }
                
                redis_client.publish_message(
                    stream_name=detections_stream, 
                    payload=det_payload, 
                    max_len=10000
                )
                
                logger.info(f"Published {len(raw_detections)} detections for frame {frame_msg.frame_id} (inference took {duration_ms:.1f}ms)")
                
                redis_client.acknowledge_message(frames_stream, group_name, msg_id)
                
            except Exception as e:
                logger.error(f"Error processing message {msg['id']}: {e}")

    logger.info("Inference service loop exited.")

if __name__ == "__main__":
    main()

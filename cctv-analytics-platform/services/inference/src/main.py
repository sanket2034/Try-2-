import os
import signal
import sys
import logging
import time

# Explicitly add /app to path to resolve 'shared' and 'core' modules
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))


from shared.utils.redis_client import RedisStreamClient
from shared.schemas.messages import FrameMessage
from core.models.manager import LazyModelManager
from core.models.optimizer import ROIFilter
from core.config import load_vertical_zones
from shared.utils.frame_store import frame_store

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
    
    # Initialize detector using LazyModelManager
    logger.info("Initializing Lazy Model Manager...")
    detector = LazyModelManager()
    
    # Load zone configurations for ROI filtering
    zones_config = load_vertical_zones()
    zones = {}
    for z in zones_config.get('zones', []):
        cam_id = z['camera_id']
        if cam_id not in zones:
            zones[cam_id] = []
        zones[cam_id].append(z['polygon'])
    logger.info(f"Loaded ROI zones for cameras: {list(zones.keys())}")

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

        # Backpressure: keep only the latest frame per camera
        latest_per_camera = {}  # camera_id -> (index, msg)
        for i, msg in enumerate(messages):
            cam = msg['payload'].get('camera_id', '')
            latest_per_camera[cam] = (i, msg)

        latest_indices = {idx for idx, _ in latest_per_camera.values()}

        for i, msg in enumerate(messages):
            if not running:
                break

            msg_id = msg['id']

            # Skip stale frames - ACK but don't process
            if i not in latest_indices:
                redis_client.acknowledge_message(frames_stream, group_name, msg_id)
                continue
                
            try:
                payload = msg['payload']
                
                # Skip full Pydantic validation on trusted internal messages
                frame_msg = FrameMessage.model_construct(**payload)
                camera_id = frame_msg.camera_id
                
                start_time = time.time()
                
                # Resolve frame bytes — priority order:
                # 1. Redis key frame:{camera_id} (set by ingestion with 5s TTL) — cross-container safe
                # 2. frame_store (only works if inference & ingestion share the same process — rare)
                # 3. inline image_bytes in the stream message (legacy fallback)
                img_bytes = None
                
                # Priority 1: Read from Redis key (cross-container safe)
                try:
                    img_bytes = redis_client.get_bytes(f"frame:{camera_id}")
                except Exception:
                    pass
                
                # Priority 2: local frame_store (same-process only, usually None cross-container)
                if not img_bytes:
                    frame_ref = getattr(frame_msg, 'frame_ref', None)
                    if frame_ref:
                        img_bytes = frame_store.read_frame(frame_ref)
                
                # Priority 3: inline bytes in stream payload
                if not img_bytes:
                    img_bytes = frame_msg.image_bytes

                # Validate JPEG magic bytes before decode to prevent PIL corrupt-frame errors
                # that spam the logs (~5 errors/sec previously due to partial Redis writes)
                if img_bytes and len(img_bytes) > 3:
                    if not (img_bytes[0] == 0xFF and img_bytes[1] == 0xD8):
                        logger.debug(f"[{camera_id}] Skipping non-JPEG frame (bad magic bytes)")
                        redis_client.acknowledge_message(frames_stream, group_name, msg_id)
                        continue
                    
                img = detector.decode_image(img_bytes)
                
                if img is None:
                    redis_client.acknowledge_message(frames_stream, group_name, msg_id)
                    continue


                try:
                    # Run actual GPU model detection
                    raw_detections = detector.detect(
                        img,
                        camera_id=camera_id,
                        frame_id=int(frame_msg.frame_id)
                    )
                    inference_type = "gpu"

                    duration_ms = (time.time() - start_time) * 1000
                    
                    active_mode = detector.camera_states.get(camera_id, {}).get("mode", "day")
                    
                    # Build detection payload — include frame dimensions so tracker
                    # can calibrate spatial thresholds to the actual resolution.
                    det_payload = {
                        'camera_id': camera_id,
                        'frame_id': int(frame_msg.frame_id),
                        'timestamp': float(frame_msg.timestamp),
                        'width': int(getattr(frame_msg, 'width', 1920) or 1920),
                        'height': int(getattr(frame_msg, 'height', 1080) or 1080),
                        'detections': raw_detections,
                        'mode': active_mode,
                    }
                    
                    redis_client.publish_message(
                        stream_name=detections_stream, 
                        payload=det_payload, 
                        max_len=100
                    )
                    
                    logger.info(f"Published {len(raw_detections)} detections for frame {frame_msg.frame_id} (type: {inference_type}, took {duration_ms:.1f}ms)")
                    
                    redis_client.acknowledge_message(frames_stream, group_name, msg_id)
                finally:
                    img.close()
                
            except Exception as e:
                logger.error(f"Error processing message {msg['id']}: {e}")

    logger.info("Inference service loop exited.")

if __name__ == "__main__":
    main()

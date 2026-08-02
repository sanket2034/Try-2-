import time
import logging
from threading import Thread

from shared.utils.redis_client import RedisStreamClient
from shared.schemas.messages import FrameMessage
from core.ingestion.base import VideoSourceFactory
from core.health.camera_health import CameraHealthService
from shared.utils.frame_store import frame_store

class CameraWorker(Thread):
    def __init__(self, camera_config: dict, redis_client: RedisStreamClient):
        super().__init__(daemon=True)
        self.camera_id = camera_config['id']
        self.source = camera_config.get('source', 'rtsp')
        self.rtsp_url = camera_config.get('rtsp_url', '')
        self.file_path = camera_config.get('path', '')
        self.target_fps = camera_config.get('target_fps', camera_config.get('fps', 5))
        # Phase 1: source_type drives VideoSourceFactory selection.
        # 'opencv' is default (production). 'file', 'mock', 'gstreamer' are alternatives.
        self.source_type = camera_config.get('source_type', 'opencv')
        self.redis_client = redis_client
        self.running = False
        self.logger = logging.getLogger(f"CameraWorker-{self.camera_id}")
        self.health_service = CameraHealthService(
            camera_id=self.camera_id,
            target_fps=self.target_fps,
            redis_client=self.redis_client
        )

    def run(self):
        self.running = True
        frame_interval_sec = 1.0 / self.target_fps
        frame_counter = 0

        if self.source == "file":
            self.logger.info(f"Starting video file stream for {self.camera_id} at {self.file_path} ({self.target_fps} fps)")
            source_path = self.file_path
        else:
            self.logger.info(f"Starting RTSP camera stream for {self.camera_id} at {self.rtsp_url} ({self.target_fps} fps)")
            source_path = self.rtsp_url

        import os
        while self.running:
            actual_source = source_path
            if self.source == "file" and not os.path.exists(source_path):
                fallback_path = "/app/test_video.mp4"
                if os.path.exists(fallback_path):
                    self.logger.warning(f"Video file {source_path} not found. Falling back to {fallback_path}")
                    actual_source = fallback_path
                else:
                    self.logger.error(f"Video file {source_path} not found and fallback {fallback_path} does not exist!")

            self.logger.info(f"Attempting to connect to {actual_source}")
            # Phase 1: Use VideoSourceFactory — never instantiate OpenCVSource directly.
            cap = VideoSourceFactory.create(self.source_type)
            
            if not cap.connect(actual_source):
                self.logger.error(f"Failed to open {actual_source}. Retrying in 5 seconds...")
                self.health_service.update(connected=False)
                time.sleep(5)
                continue

            self.logger.info(f"Connected to {actual_source}")
            
            # Continuously grab frames but only process according to target FPS
            video_fps = cap.get_fps()
            skip_count = max(0, int(video_fps / self.target_fps) - 1)
            self.logger.info(f"[{self.camera_id}] Video FPS: {video_fps}, target FPS: {self.target_fps}. skip_count = {skip_count}")

            while self.running:
                start_read = time.time()
                ret, ingest_frame = cap.read_frame(skip_count=skip_count)
                read_duration = time.time() - start_read
                
                if not ret or ingest_frame is None:
                    self.health_service.update(connected=False, read_time_sec=read_duration)
                    if self.source == "file":
                        self.logger.info(f"End of video file {actual_source}. Looping... Resetting frame counter.")
                        # CRITICAL: Reset frame_counter so downstream loop detection (frame_id < last_id)
                        # triggers correctly in the tracker and rule engine.
                        frame_counter = 0
                        cap.connect(actual_source)
                        continue
                    else:
                        self.logger.warning(f"Connection lost or EOF for {actual_source}. Reconnecting...")
                        break
                
                current_time = time.time()
                frame_counter += 1
                self.health_service.update(
                    connected=True,
                    frame_bytes=ingest_frame.image_bytes,
                    read_time_sec=read_duration,
                    timestamp=current_time
                )
                self._process_and_publish(ingest_frame, frame_counter, current_time)

                # Sleep to match target FPS
                elapsed = time.time() - start_read
                sleep_time = (1.0 / self.target_fps) - elapsed
                if sleep_time > 0:
                    time.sleep(sleep_time)

            cap.release()
            
            # Short sleep before reconnect loop runs again
            if self.running:
                time.sleep(2)
        
        self.health_service.shutdown()

    def _process_and_publish(self, ingest_frame, frame_id: int, timestamp: float):
        try:
            # 1. Store frame locally to shared memory circular buffer
            frame_ref = frame_store.write_frame(self.camera_id, frame_id, ingest_frame.image_bytes)
            
            # 2. Bounded circular buffering: evict older frames to prevent RAM creep
            frame_store.evict_old_frames(self.camera_id, frame_id, keep_last_n=30)

            # 3. Store raw JPEG bytes in Redis under key frame:{camera_id} with 5s TTL.
            #    This is the cross-container frame sharing mechanism — the backend container
            #    cannot access the in-process frame_store dict, but CAN read from Redis.
            try:
                self.redis_client.set_bytes(
                    f"frame:{self.camera_id}",
                    ingest_frame.image_bytes,
                    ex=5  # expire after 5 seconds
                )
            except Exception as redis_err:
                self.logger.warning(f"Could not write frame to Redis key: {redis_err}")

            # 4. Create metadata-only message following schema
            msg = FrameMessage(
                camera_id=self.camera_id,
                frame_id=frame_id,
                timestamp=timestamp,
                image_bytes=None,  # Omit large payload from Redis stream
                frame_ref=frame_ref,
                width=ingest_frame.width,
                height=ingest_frame.height
            )

            # Publish to Redis
            stream_name = "frames_stream"
            msg_id = self.redis_client.publish_message(stream_name, msg.model_dump(), max_len=50)
            
            if msg_id:
                self.logger.debug(f"Published frame {frame_id} from {self.camera_id} to {stream_name}")
            else:
                self.logger.error(f"Failed to publish frame {frame_id} to Redis")

        except Exception as e:
            self.logger.error(f"Error processing frame: {e}")


    def stop(self):
        self.running = False

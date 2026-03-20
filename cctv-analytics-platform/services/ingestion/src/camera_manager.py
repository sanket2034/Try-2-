import cv2
import time
import base64
import logging
from threading import Thread

# Assuming running from the root of cctv-analytics-platform
from shared.utils.redis_client import RedisStreamClient
from shared.schemas.messages import FrameMessage

class CameraWorker(Thread):
    def __init__(self, camera_config: dict, redis_client: RedisStreamClient):
        super().__init__(daemon=True)
        self.camera_id = camera_config['id']
        self.source = camera_config.get('source', 'rtsp')
        self.rtsp_url = camera_config.get('rtsp_url', '')
        self.file_path = camera_config.get('path', '')
        self.target_fps = camera_config.get('target_fps', camera_config.get('fps', 5))
        self.redis_client = redis_client
        self.running = False
        self.logger = logging.getLogger(f"CameraWorker-{self.camera_id}")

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

        while self.running:
            self.logger.info(f"Attempting to connect to {source_path}")
            cap = cv2.VideoCapture(source_path)
            
            if not cap.isOpened():
                self.logger.error(f"Failed to open {source_path}. Retrying in 5 seconds...")
                time.sleep(5)
                continue

            self.logger.info(f"Connected to {source_path}")
            
            # Continuously grab frames but only process according to target FPS
            last_process_time = 0

            video_fps = cap.get(cv2.CAP_PROP_FPS)
            if video_fps <= 0:
                video_fps = 30.0

            while self.running and cap.isOpened():
                start_read = time.time()
                # Grab a frame. Often we grab without decoding to keep buffer empty,
                # but for simplicity, we do standard read() here.
                ret, frame = cap.read()
                
                if not ret:
                    if self.source == "file":
                        self.logger.info(f"End of video file {source_path}. Looping...")
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    else:
                        self.logger.warning(f"Connection lost or EOF for {source_path}. Reconnecting...")
                        break
                
                current_time = time.time()
                if (current_time - last_process_time) >= frame_interval_sec:
                    # Process frame
                    last_process_time = current_time
                    frame_counter += 1
                    
                    self._process_and_publish(frame, frame_counter, current_time)

                if self.source == "file":
                    # Sleep to match video's original frame rate
                    elapsed = time.time() - start_read
                    sleep_time = (1.0 / video_fps) - elapsed
                    if sleep_time > 0:
                        time.sleep(sleep_time)

            cap.release()
            
            # Short sleep before reconnect loop runs again
            if self.running:
                time.sleep(2)

    def _process_and_publish(self, frame, frame_id: int, timestamp: float):
        try:
            # Get dimensions
            h, w = frame.shape[:2]

            # Encode to JPEG
            encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), 80] # Quality (0-100)
            success, buffer = cv2.imencode('.jpg', frame, encode_param)
            
            if not success:
                self.logger.error("Failed to encode frame to jpeg")
                return

            # Create message following schema (msgpack friendly)
            msg = FrameMessage(
                camera_id=self.camera_id,
                frame_id=frame_id,
                timestamp=timestamp,
                image_bytes=buffer.tobytes(), # Raw binary bytes
                width=w,
                height=h
            )

            # Publish to Redis
            stream_name = "frames_stream"
            msg_id = self.redis_client.publish_message(stream_name, msg.model_dump(), max_len=1000)
            
            if msg_id:
                self.logger.debug(f"Published frame {frame_id} from {self.camera_id} to {stream_name}")
            else:
                self.logger.error(f"Failed to publish frame {frame_id} to Redis")

        except Exception as e:
            self.logger.error(f"Error processing frame: {e}")

    def stop(self):
        self.running = False

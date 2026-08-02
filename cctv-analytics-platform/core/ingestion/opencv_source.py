import cv2
import logging
from core.ingestion.base import IngestSource, IngestFrame, _register
from typing import Optional, Tuple

logger = logging.getLogger("OpenCVIngestSource")


@_register("opencv")
class OpenCVSource(IngestSource):
    """
    OpenCV-based video source. Production implementation for file loops and RTSP.
    Registered as 'opencv' in VideoSourceFactory.
    """

    def __init__(self):
        self.cap = None
        self._source_path: Optional[str] = None  # stored for reconnect()

    def connect(self, source_path: str) -> bool:
        self._source_path = source_path
        self.release()
        self.cap = cv2.VideoCapture(source_path)
        if not self.cap.isOpened():
            logger.error(f"Failed to open video source: {source_path}")
            return False
        return True

    def reconnect(self) -> bool:
        """
        Re-open the same source that was used in connect().
        Called by CameraWorker on EOS or stream drop.
        """
        if self._source_path is None:
            logger.error("reconnect() called before connect() — no source path stored.")
            return False
        logger.info(f"Reconnecting to: {self._source_path}")
        return self.connect(self._source_path)

    def read_frame(self, skip_count: int = 0) -> Tuple[bool, Optional[IngestFrame]]:
        if self.cap is None or not self.cap.isOpened():
            return False, None

        for _ in range(skip_count):
            # Fast grab (no CPU decode, very cheap)
            ret = self.cap.grab()
            if not ret:
                return False, None

        ret, frame = self.cap.read()
        if not ret or frame is None:
            return False, None

        try:
            h, w = frame.shape[:2]
            encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), 80]
            success, buffer = cv2.imencode('.jpg', frame, encode_param)
            if not success:
                logger.error("Failed to encode frame to jpeg")
                return False, None
            return True, IngestFrame(buffer.tobytes(), w, h)
        except Exception as e:
            logger.error(f"Error encoding frame in OpenCVSource: {e}")
            return False, None

    def release(self) -> None:
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def get_fps(self) -> float:
        if self.cap is None or not self.cap.isOpened():
            return 30.0
        fps = self.cap.get(cv2.CAP_PROP_FPS)
        return fps if fps > 0 else 30.0

    def get_metadata(self) -> dict:
        """
        Returns stream-level metadata from the OpenCV VideoCapture properties.
        Called by CameraWorker to populate FrameMessage / MetadataPacket.
        """
        if self.cap is None or not self.cap.isOpened():
            return {
                "width": 0,
                "height": 0,
                "fps": 0.0,
                "source": self._source_path or "",
                "backend": "opencv",
            }
        return {
            "width": int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(self.cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
            "fps": self.get_fps(),
            "source": self._source_path or "",
            "backend": "opencv",
            "frame_count": int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT)),
        }


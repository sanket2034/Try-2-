"""
core/ingestion/mock_source.py -- Synthetic Video Source for Tests
=================================================================
Generates synthetic solid-colour JPEG frames without requiring a real
video file or camera. Used in unit tests, CI pipelines, and validation suites.

Registered as 'mock' in VideoSourceFactory.
"""
import io
import logging
from PIL import Image
from core.ingestion.base import IngestSource, IngestFrame, _register
from typing import Optional, Tuple

logger = logging.getLogger("MockVideoSource")


@_register("mock")
class MockVideoSource(IngestSource):
    """
    Synthetic video source that generates solid-colour JPEG frames.
    No real camera or video file required -- frames are generated in memory.
    """

    def __init__(
        self,
        width: int = 640,
        height: int = 480,
        fps: float = 30.0,
        color: tuple = (128, 128, 128),
    ):
        self._width = width
        self._height = height
        self._fps = fps
        self._color = color
        self._connected = False
        self._frame_count = 0

    def connect(self, source_path: str) -> bool:
        self._connected = True
        self._frame_count = 0
        logger.debug(f"MockVideoSource connected (source_path ignored: '{source_path}')")
        return True

    def reconnect(self) -> bool:
        self._frame_count = 0
        self._connected = True
        return True

    def read_frame(self, skip_count: int = 0) -> Tuple[bool, Optional[IngestFrame]]:
        if not self._connected:
            return False, None
        self._frame_count += skip_count
        img = Image.new("RGB", (self._width, self._height), self._color)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=80)
        jpeg_bytes = buf.getvalue()
        img.close()
        self._frame_count += 1
        return True, IngestFrame(jpeg_bytes, self._width, self._height)

    def release(self) -> None:
        self._connected = False

    def get_fps(self) -> float:
        return self._fps

    def get_metadata(self) -> dict:
        return {
            "width": self._width,
            "height": self._height,
            "fps": self._fps,
            "source": "mock://synthetic",
            "backend": "mock",
            "frame_count": -1,
        }


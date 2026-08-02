"""
core/ingestion/base.py â€” Video Source Abstraction
==================================================
Defines the hardware-agnostic VideoSource interface.

Any video acquisition backend must implement IngestSource.
Business logic must never directly instantiate cv2.VideoCapture,
GStreamer pipelines, or DeepStream elements â€” use VideoSourceFactory instead.

Current implementations:
  OpenCVSource    â€” Production (file + RTSP via cv2.VideoCapture)
  FileVideoSource â€” Explicit file-loop wrapper (delegates to OpenCVSource)
  MockVideoSource â€” Synthetic frames for unit tests and CI

Future implementations (stubs in core/ingestion/):
  GStreamerSource  â€” GStreamer appsink pipeline
  DeepStreamSource â€” NVIDIA DeepStream element bridge
"""
from abc import ABC, abstractmethod
from typing import Optional, Tuple


class IngestFrame:
    """
    Lightweight value object carrying a single decoded video frame.
    Only the ingestion service and inference service should ever hold this object.
    All downstream services (tracking, event engine, backend) consume metadata only.
    """
    __slots__ = ("image_bytes", "width", "height")

    def __init__(self, image_bytes: bytes, width: int, height: int):
        self.image_bytes = image_bytes  # JPEG-encoded bytes
        self.width = width
        self.height = height


class IngestSource(ABC):
    """
    Abstract video source interface.

    Implementations wrap a specific acquisition backend (OpenCV, GStreamer,
    DeepStream) behind this uniform API so the rest of the pipeline never
    depends on a specific vendor or library.
    """

    @abstractmethod
    def connect(self, source_path: str) -> bool:
        """
        Open and initialise the video stream.

        Args:
            source_path: RTSP URL, file path, or device identifier.

        Returns:
            True if the connection succeeded, False otherwise.
        """
        pass

    @abstractmethod
    def read_frame(self, skip_count: int = 0) -> Tuple[bool, Optional[IngestFrame]]:
        """
        Decode and return the next frame from the stream.

        Args:
            skip_count: Number of frames to fast-skip before reading.
                        Use cap.grab() (no decode) for efficiency.

        Returns:
            (True, IngestFrame) on success, (False, None) on failure/EOS.
        """
        pass

    @abstractmethod
    def reconnect(self) -> bool:
        """
        Attempt to reconnect to the same source_path that was used in connect().
        Called automatically by CameraWorker on stream drop or EOS.

        Returns:
            True if reconnection succeeded, False otherwise.
        """
        pass

    @abstractmethod
    def release(self) -> None:
        """Release the underlying stream resource."""
        pass

    @abstractmethod
    def get_fps(self) -> float:
        """
        Return the nominal FPS of the video stream.
        Used by CameraWorker to calculate skip_count for frame pacing.
        """
        pass

    @abstractmethod
    def get_metadata(self) -> dict:
        """
        Return stream-level metadata as a dict.
        Minimum required keys:
          - 'width'  (int): native frame width in pixels
          - 'height' (int): native frame height in pixels
          - 'fps'    (float): nominal frame rate
          - 'source' (str): source path or identifier
          - 'backend' (str): backend name, e.g. 'opencv', 'gstreamer', 'deepstream'

        Additional keys are allowed and passed through to the MetadataPacket.
        """
        pass


# ---------------------------------------------------------------------------
# VideoSource Factory â€” Dependency Injection point
# ---------------------------------------------------------------------------
# New acquisition backends are registered here.
# Business logic always calls VideoSourceFactory.create(source_type)
# and never directly instantiates a concrete source class.

_SOURCE_REGISTRY: dict = {}


def _register(name: str):
    """Decorator to register a source class under a string key."""
    def decorator(cls):
        _SOURCE_REGISTRY[name] = cls
        return cls
    return decorator


class VideoSourceFactory:
    """
    Factory that maps a source_type string to a concrete IngestSource class.
    The mapping is driven by the camera config (cameras.yaml) field 'source_type'.

    Supported types (built-in):
      'opencv'      â€” OpenCVSource (default, production)
      'file'        â€” FileVideoSource (explicit file loop)
      'mock'        â€” MockVideoSource (unit tests / CI)

    Future types (registered when their module is imported):
      'gstreamer'   â€” GStreamerSource
      'deepstream'  â€” DeepStreamSource
    """

    @classmethod
    def create(cls, source_type: str = "opencv") -> IngestSource:
        """
        Instantiate and return an IngestSource for the given source_type.

        Args:
            source_type: String key matching a registered source class.
                         Defaults to 'opencv'.

        Returns:
            A fresh IngestSource instance (not yet connected).

        Raises:
            ValueError: If source_type is not registered.
        """
        # Lazy-import built-in implementations to avoid circular imports
        cls._ensure_builtins_registered()

        if source_type not in _SOURCE_REGISTRY:
            raise ValueError(
                f"Unknown video source type: '{source_type}'. "
                f"Registered types: {list(_SOURCE_REGISTRY.keys())}"
            )
        return _SOURCE_REGISTRY[source_type]()

    @staticmethod
    def _ensure_builtins_registered():
        """Import built-in sources so their @_register decorators fire."""
        if "opencv" not in _SOURCE_REGISTRY:
            # These imports trigger the @_register decorators defined in each file
            from core.ingestion import opencv_source  # noqa: F401
            from core.ingestion import mock_source    # noqa: F401
            from core.ingestion import file_source    # noqa: F401

    @classmethod
    def register(cls, name: str, source_cls: type) -> None:
        """
        Manually register a custom IngestSource class.
        Use this for GStreamerSource or DeepStreamSource until they are
        promoted to built-in implementations.

        Example:
            VideoSourceFactory.register('gstreamer', GStreamerSource)
        """
        _SOURCE_REGISTRY[name] = source_cls



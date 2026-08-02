"""
core/ingestion/gstreamer_source.py -- GStreamer Video Source Skeleton
=====================================================================
Functional skeleton for a GStreamer appsink-based video source.
Registered as 'gstreamer' in VideoSourceFactory.

This class:
  - Implements the full IngestSource interface
  - Logs a clear status message when instantiated
  - Returns False/None gracefully until implemented
  - Provides all TODO markers for a complete GStreamer implementation

To activate:
  1. Install GStreamer 1.x + gst-python (gi.repository.Gst)
  2. pip install gstreamer-python  (or use NVIDIA DeepStream's bundled gst-python)
  3. Replace the TODO sections below with real pipeline construction
  4. Register: VideoSourceFactory.register('gstreamer', GStreamerSource)
     OR set source_type: gstreamer in cameras.yaml

Typical GStreamer pipeline for RTSP:
  rtspsrc location={url} latency=200 ! rtph264depay ! h264parse ! avdec_h264 !
  videoconvert ! video/x-raw,format=RGB ! appsink name=appsink

Typical GStreamer pipeline for file:
  filesrc location={path} ! decodebin ! videoconvert !
  video/x-raw,format=RGB ! appsink name=appsink

Reference:
  https://gstreamer.freedesktop.org/documentation/
  https://lazka.github.io/pgi-docs/GstApp-1.0/classes/AppSink.html
"""
import logging
from core.ingestion.base import IngestSource, IngestFrame, _register
from typing import Optional, Tuple

logger = logging.getLogger("GStreamerSource")


@_register("gstreamer")
class GStreamerSource(IngestSource):
    """
    GStreamer appsink-based video source skeleton.
    Supports RTSP, file, V4L2, and any GStreamer-compatible input.

    Current status: SKELETON -- GStreamer not yet connected.
    Pipeline returns False / None until implementation is complete.
    """

    def __init__(self):
        self._pipeline = None          # TODO: gi.repository.Gst.Pipeline
        self._appsink = None           # TODO: gi.repository.GstApp.AppSink
        self._source_path: Optional[str] = None
        self._width: int = 0
        self._height: int = 0
        self._fps: float = 0.0
        logger.info(
            "GStreamerSource instantiated. "
            "GStreamer backend not yet implemented. "
            "See core/ingestion/gstreamer_source.py for implementation TODO."
        )

    def connect(self, source_path: str) -> bool:
        """
        TODO: Build and start a GStreamer pipeline for source_path.

        Steps when implementing:
          1. Call Gst.init(None) if not already initialized
          2. Determine if source_path is RTSP or file
          3. Build pipeline string (rtspsrc or filesrc -> decode -> appsink)
          4. self._pipeline = Gst.parse_launch(pipeline_str)
          5. self._appsink = self._pipeline.get_by_name('appsink')
          6. Configure appsink: emit-signals=True, max-buffers=1, drop=True
          7. Set pipeline to PLAYING state
          8. Wait for PLAYING or handle ERROR/EOS state changes
          9. Read width/height from pad caps
        """
        self._source_path = source_path
        logger.info(
            f"GStreamerSource.connect('{source_path}') called. "
            "TODO: build GStreamer pipeline."
        )
        return False   # Return True once implemented

    def reconnect(self) -> bool:
        """
        TODO: Set pipeline to NULL, then back to PLAYING.
        This handles RTSP drops more gracefully than destroying the pipeline.
        """
        logger.info("GStreamerSource.reconnect() called. TODO: restart pipeline state.")
        return False

    def read_frame(self, skip_count: int = 0) -> Tuple[bool, Optional[IngestFrame]]:
        """
        TODO: Pull a sample from the appsink.

        Steps when implementing:
          1. sample = self._appsink.try_pull_sample(timeout_ns=Gst.SECOND)
          2. if sample is None: return False, None
          3. buf = sample.get_buffer()
          4. success, info = buf.map(Gst.MapFlags.READ)
          5. raw_bytes = bytes(info.data)
          6. Encode raw_bytes (RGB) to JPEG: cv2.imencode or PIL
          7. buf.unmap(info)
          8. return True, IngestFrame(jpeg_bytes, self._width, self._height)
        """
        if self._pipeline is None:
            return False, None

        logger.debug("GStreamerSource.read_frame(): TODO pull appsink sample.")
        return False, None

    def release(self) -> None:
        """
        TODO: Set pipeline to NULL state and free resources.
          self._pipeline.set_state(Gst.State.NULL)
        """
        if self._pipeline is not None:
            logger.info("GStreamerSource.release(): TODO set pipeline to NULL.")
            self._pipeline = None
        self._appsink = None

    def get_fps(self) -> float:
        """
        TODO: Read FPS from appsink pad caps:
          caps = self._appsink.get_static_pad('sink').get_current_caps()
          fps_frac = caps.get_structure(0).get_fraction('framerate')
        """
        return self._fps if self._fps > 0 else 30.0

    def get_metadata(self) -> dict:
        return {
            "width": self._width,
            "height": self._height,
            "fps": self.get_fps(),
            "source": self._source_path or "",
            "backend": "gstreamer",
            "implemented": False,   # Signals to health checks this is a skeleton
        }


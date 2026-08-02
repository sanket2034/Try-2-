"""
core/ingestion/deepstream_source.py -- NVIDIA DeepStream Source Skeleton
=========================================================================
Functional skeleton for an NVIDIA DeepStream-based video source.
Registered as 'deepstream' in VideoSourceFactory.

DeepStream is the recommended path for NVIDIA Jetson Orin+ and
datacenter GPU appliances. It provides:
  - Hardware-accelerated decode (NVDEC)
  - Zero-copy frame passing to inference (NvBufSurface)
  - NvDCF tracker integration
  - Multi-stream management with nvstreammux

This skeleton:
  - Implements the full IngestSource interface
  - Returns False/None gracefully until implemented
  - Provides all TODO markers, config structure, and documentation
  - Matches the GStreamer skeleton pattern for easy migration

To activate:
  1. Install DeepStream SDK 6.x or later
  2. Install pyds (pip install pyds or from DeepStream samples)
  3. Implement the TODO sections below
  4. Set source_type: deepstream in cameras.yaml
  5. Set HARDWARE_PROFILE=orin in environment

Architecture note:
  In a full DeepStream implementation, the IngestSource interface is
  partially inverted: DeepStream manages its own pipeline and pushes
  decoded frames via probes/callbacks rather than pull-based read_frame().
  The adapter pattern handles this inversion:
    - connect(): builds and starts the pipeline
    - read_frame(): returns the most recent frame from a thread-safe buffer
    - A GStreamer probe on nvvideoconvert populates the buffer

Reference:
  https://docs.nvidia.com/metropolis/deepstream/dev-guide/
  https://github.com/NVIDIA-AI-IOT/deepstream_python_apps
"""
import logging
import threading
from collections import deque
from core.ingestion.base import IngestSource, IngestFrame, _register
from typing import Optional, Tuple

logger = logging.getLogger("DeepStreamSource")


@_register("deepstream")
class DeepStreamSource(IngestSource):
    """
    NVIDIA DeepStream-based video source skeleton.
    Supports RTSP, USB cameras, file, and NVIDIA hardware decoders.

    Current status: SKELETON -- DeepStream not yet connected.
    Pipeline returns False / None until implementation is complete.
    """

    # Configuration keys (pass via cameras.yaml or environment)
    DEFAULT_CONFIG = {
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "latency_ms": 200,           # RTSP buffer latency
        "nvbuf_memory_type": 0,      # 0=NVBUF_MEM_DEFAULT, 3=NVBUF_MEM_CUDA_UNIFIED
        "gpu_id": 0,
    }

    def __init__(self, config: Optional[dict] = None):
        self._config = {**self.DEFAULT_CONFIG, **(config or {})}
        self._pipeline = None          # TODO: Gst.Pipeline
        self._source_path: Optional[str] = None
        self._frame_buffer: deque = deque(maxlen=2)   # Thread-safe frame ring buffer
        self._lock = threading.Lock()
        self._running = False
        logger.info(
            "DeepStreamSource instantiated. "
            "NVIDIA DeepStream backend not yet implemented. "
            "See core/ingestion/deepstream_source.py for implementation TODO."
        )

    def connect(self, source_path: str) -> bool:
        """
        TODO: Build the DeepStream pipeline for source_path.

        Minimal pipeline:
          uridecodebin uri={source_path}
          -> nvvideoconvert
          -> video/x-raw(memory:NVMM),format=NV12
          -> [optional: nvstreammux for multi-stream]
          -> [probe here to extract NvDsBatchMeta]

        Steps:
          1. Gst.init(None)
          2. pipeline = Gst.Pipeline.new('ds-pipeline')
          3. source = Gst.ElementFactory.make('uridecodebin', 'source')
          4. nvvidconv = Gst.ElementFactory.make('nvvideoconvert', 'nvvidconv')
          5. capsfilter = Gst.ElementFactory.make('capsfilter', 'filter')
          6. caps = Gst.Caps.from_string('video/x-raw(memory:NVMM),format=NV12')
          7. appsink = Gst.ElementFactory.make('appsink', 'sink')
          8. Add probe on nvvidconv src pad for NvDsBatchMeta access
          9. pipeline.set_state(Gst.State.PLAYING)
        """
        self._source_path = source_path
        logger.info(
            f"DeepStreamSource.connect('{source_path}') called. "
            "TODO: build DeepStream GStreamer pipeline."
        )
        return False   # Return True once implemented

    def reconnect(self) -> bool:
        """
        TODO: Send EOS to pipeline, wait for NULL state, then restart.
        For RTSP: also handle rtspsrc reconnect-interval property.
        """
        logger.info("DeepStreamSource.reconnect() called. TODO: restart DS pipeline.")
        return False

    def read_frame(self, skip_count: int = 0) -> Tuple[bool, Optional[IngestFrame]]:
        """
        TODO: Return most recent frame from the thread-safe buffer.

        The buffer is populated by a GStreamer probe (registered in connect())
        that intercepts each NvDsBatchMeta and converts the NvBufSurface to JPEG:
          1. surface = pyds.get_nvds_buf_surface(hash(buf), 0)
          2. frame_rgb = np.array(surface, copy=True, order='C')
          3. Encode frame_rgb -> JPEG
          4. self._frame_buffer.append(IngestFrame(jpeg_bytes, w, h))

        read_frame() then simply pops from the buffer.
        """
        with self._lock:
            if self._frame_buffer:
                return True, self._frame_buffer.pop()
        return False, None

    def release(self) -> None:
        """
        TODO: Drain and destroy the DeepStream pipeline.
          self._pipeline.send_event(Gst.Event.new_eos())
          self._pipeline.set_state(Gst.State.NULL)
        """
        self._running = False
        if self._pipeline is not None:
            logger.info("DeepStreamSource.release(): TODO set pipeline to NULL.")
            self._pipeline = None

    def get_fps(self) -> float:
        return float(self._config.get("fps", 30))

    def get_metadata(self) -> dict:
        return {
            "width": self._config.get("width", 0),
            "height": self._config.get("height", 0),
            "fps": self.get_fps(),
            "source": self._source_path or "",
            "backend": "deepstream",
            "gpu_id": self._config.get("gpu_id", 0),
            "implemented": False,   # Signals to health checks this is a skeleton
        }


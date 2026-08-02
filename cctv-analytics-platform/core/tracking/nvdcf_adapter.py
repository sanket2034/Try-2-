"""
core/tracking/nvdcf_adapter.py -- NvDCF Tracker Skeleton (Future NVIDIA Backend)
==================================================================================
Functional skeleton for NVIDIA NvDCF tracker via DeepStream Python bindings.

This class:
  - Implements the full BaseTracker interface
  - Logs a clear migration message when instantiated
  - Falls back gracefully (returns empty tracks) so the pipeline keeps running
  - Provides all TODO markers needed for a future NvDCF implementation

To activate:
  1. Install DeepStream SDK and deepstream-python-apps bindings.
  2. Install pyds (NVIDIA DeepStream Python bindings).
  3. Replace the TODO sections below with real NvDCF pipeline calls.
  4. Register in TrackerFactory: TrackerFactory.register('nvdcf', NvDCFTracker)

Reference:
  https://docs.nvidia.com/metropolis/deepstream/dev-guide/text/DS_plugin_gst-nvtracker.html
  NvDCF config parameters: tracker_config.yml (see NVIDIA DeepStream samples)
"""
import logging
from core.tracking.base import BaseTracker, _register_tracker

logger = logging.getLogger("NvDCFTracker")


@_register_tracker("nvdcf")
class NvDCFTracker(BaseTracker):
    """
    NVIDIA NvDCF tracker skeleton.

    NvDCF (NVIDIA Discriminative Correlation Filter) is the recommended
    NVIDIA tracker for Jetson Orin and NVIDIA-based appliances.
    It runs on-device NPU/GPU with zero CPU overhead.

    Current status: SKELETON -- not yet implemented.
    The pipeline will continue running using ByteTrack as fallback.
    """

    def __init__(self):
        self._config: dict = {}
        self._initialized = False
        logger.warning(
            "NvDCFTracker instantiated but not yet implemented. "
            "Pipeline will return empty tracks. "
            "See core/tracking/nvdcf_adapter.py for implementation TODO."
        )

    def initialize(self, config: dict) -> None:
        """
        TODO: Initialize the NvDCF DeepStream tracker pipeline.

        Steps when implementing:
          1. Load NvDCF config from config['nvdcf_config_path'] (tracker_config.yml)
          2. Create GstElement: Gst.ElementFactory.make('nvtracker', 'tracker')
          3. Set ll-lib-file to libnvds_nvmultiobjecttracker.so
          4. Set ll-config-file to tracker_config.yml
          5. Link into GStreamer pipeline
        """
        self._config = config
        self._initialized = True
        logger.info(
            "NvDCFTracker.initialize() called. "
            "TODO: connect to DeepStream nvtracker GStreamer element."
        )

    def update(
        self,
        detections: list,
        frame_id: int = 0,
        timestamp: float = 0.0,
        img_width: int = 1920,
        img_height: int = 1080,
    ) -> list:
        """
        TODO: Feed detections to NvDCF and retrieve tracked outputs.

        Steps when implementing:
          1. Convert detection dicts to NvDsObjectMeta structures via pyds
          2. Attach to NvDsBatchMeta for the current frame buffer
          3. Let nvtracker process the buffer (automatic in GStreamer pipeline)
          4. Read tracker_id, bbox from NvDsObjectMeta output
          5. Convert back to the standard track dict format

        Fallback: Returns empty list until implemented.
        """
        if not self._initialized:
            return []

        logger.debug(
            f"NvDCFTracker.update() called with {len(detections)} detections -- "
            "returning empty (not yet implemented)."
        )
        # TODO: Replace with real NvDCF output
        return []

    def reset(self) -> None:
        """
        TODO: Signal nvtracker to reset its internal state for this camera.
        In practice: send a GST_EVENT_CUSTOM_DOWNSTREAM to flush tracker state.
        """
        logger.info("NvDCFTracker.reset() called. TODO: flush nvtracker state.")

    def cleanup(self) -> None:
        """
        TODO: Release DeepStream pipeline resources.
        Call gst_element_set_state(GST_STATE_NULL) on tracker element.
        """
        self._initialized = False
        logger.info("NvDCFTracker.cleanup() called. TODO: release nvtracker element.")

    def get_tracks(self) -> list:
        """Returns last known tracks -- empty until implemented."""
        return []

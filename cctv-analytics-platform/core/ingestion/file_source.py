"""
core/ingestion/file_source.py -- File-loop Video Source
========================================================
Explicit file-loop wrapper around OpenCVSource.
Registered as 'file' in VideoSourceFactory.

Differs from plain OpenCVSource in that:
  - It is labelled explicitly as a file source in metadata.
  - It provides a clean reconnect() that rewinds to frame 0 without re-opening.
  - CameraWorker can select this by setting source_type: file in cameras.yaml.
"""
import logging
import cv2
from core.ingestion.base import _register
from core.ingestion.opencv_source import OpenCVSource
from typing import Optional

logger = logging.getLogger("FileVideoSource")


@_register("file")
class FileVideoSource(OpenCVSource):
    """
    Video file source with explicit loop-rewind semantics.
    Delegates all decode/encode logic to OpenCVSource.
    Registered as 'file' in VideoSourceFactory.
    """

    def reconnect(self) -> bool:
        """
        On EOS, rewind to frame 0 instead of re-opening the file.
        This is faster than cap.release() + cap.open() for large files.
        """
        if self.cap is not None and self.cap.isOpened():
            self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            logger.debug(f"FileVideoSource rewound to frame 0: {self._source_path}")
            return True
        # Fall back to full reconnect if cap is not open
        return super().reconnect()

    def get_metadata(self) -> dict:
        meta = super().get_metadata()
        meta["backend"] = "file"
        return meta

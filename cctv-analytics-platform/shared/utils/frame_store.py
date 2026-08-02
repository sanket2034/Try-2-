import os
import logging
from abc import ABC, abstractmethod

logger = logging.getLogger("FrameStore")

def get_default_frames_dir() -> str:
    """Resolve frames directory path for Docker and host environments."""
    # If running in Docker (which typically has /app structure)
    if os.path.exists("/app"):
        return "/app/shared_frames"
    
    # Fallback to local workspace relative to this script
    local_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "shared_frames"))
    return local_dir

class FrameStoreInterface(ABC):
    @abstractmethod
    def write_frame(self, camera_id: str, frame_id: int, image_bytes: bytes) -> str:
        """
        Stores raw JPEG frame bytes and returns a unique reference string (frame_ref).
        """
        pass

    @abstractmethod
    def read_frame(self, frame_ref: str) -> bytes:
        """
        Retrieves the raw JPEG frame bytes using the reference string.
        Returns None if expired or not found.
        """
        pass

    @abstractmethod
    def evict_old_frames(self, camera_id: str, current_frame_id: int, keep_last_n: int = 30):
        """
        Evicts old frames for a given camera to maintain a bounded buffer size.
        """
        pass


class InlineRedisFrameStore(FrameStoreInterface):
    """
    Fallback implementation that passes raw image bytes inline.
    The frame_ref is just a marker (e.g. 'inline:...') and does not write to disk.
    """
    def write_frame(self, camera_id: str, frame_id: int, image_bytes: bytes) -> str:
        # Since we pass inline, we don't store locally. Return placeholder.
        return f"inline:{camera_id}:{frame_id}"

    def read_frame(self, frame_ref: str) -> bytes:
        # Cannot read without bytes supplied, this is a fallback only.
        return None

    def evict_old_frames(self, camera_id: str, current_frame_id: int, keep_last_n: int = 30):
        pass


class SharedMemoryFrameStore(FrameStoreInterface):
    """
    High-performance storage that writes frames to shared memory (/app/shared_frames or tmpfs mount).
    """
    def __init__(self, base_dir: str = None):
        self.base_dir = base_dir or get_default_frames_dir()
        try:
            os.makedirs(self.base_dir, exist_ok=True)
        except Exception as e:
            logger.error(f"Failed to create base directory for SharedMemoryFrameStore at {self.base_dir}: {e}")

    def _get_camera_dir(self, camera_id: str) -> str:
        cam_dir = os.path.join(self.base_dir, camera_id)
        os.makedirs(cam_dir, exist_ok=True)
        return cam_dir

    def _get_frame_path(self, camera_id: str, frame_id: int) -> str:
        return os.path.join(self._get_camera_dir(camera_id), f"{frame_id}.jpg")

    def write_frame(self, camera_id: str, frame_id: int, image_bytes: bytes) -> str:
        path = self._get_frame_path(camera_id, frame_id)
        try:
            with open(path, "wb") as f:
                f.write(image_bytes)
            # Return relative reference path from base_dir to save Redis space
            return f"{camera_id}/{frame_id}.jpg"
        except Exception as e:
            logger.error(f"[{camera_id}] Error writing frame {frame_id} to shared memory: {e}")
            return ""

    def read_frame(self, frame_ref: str) -> bytes:
        if not frame_ref or frame_ref.startswith("inline:"):
            return None
        
        path = os.path.join(self.base_dir, frame_ref)
        if not os.path.exists(path):
            return None
        
        try:
            with open(path, "rb") as f:
                return f.read()
        except Exception as e:
            logger.error(f"Error reading frame from reference {frame_ref}: {e}")
            return None

    def evict_old_frames(self, camera_id: str, current_frame_id: int, keep_last_n: int = 30):
        # Evict old frames using index arithmetic O(1) delete
        evict_id = current_frame_id - keep_last_n
        if evict_id <= 0:
            return
        
        path = self._get_frame_path(camera_id, evict_id)
        if os.path.exists(path):
            try:
                os.remove(path)
            except Exception as e:
                logger.error(f"[{camera_id}] Error evicting old frame {evict_id}: {e}")

        # Safety sweep: if we jump frames or restart, we want to make sure old files don't leak.
        # Run a directory clean-up sweep very occasionally (every 100 frames)
        if current_frame_id % 100 == 0:
            try:
                cam_dir = self._get_camera_dir(camera_id)
                files = os.listdir(cam_dir)
                # Keep only valid sequence files
                seq_files = []
                for f in files:
                    if f.endswith(".jpg"):
                        try:
                            seq_files.append((int(f.split(".")[0]), f))
                        except ValueError:
                            pass
                
                # If we have more than keep_last_n * 2 files, prune everything older than keep_last_n
                if len(seq_files) > keep_last_n * 2:
                    seq_files.sort()
                    to_delete = seq_files[:-keep_last_n]
                    for _, fname in to_delete:
                        try:
                            os.remove(os.path.join(cam_dir, fname))
                        except Exception:
                            pass
            except Exception as e:
                logger.error(f"[{camera_id}] Safety sweep clean-up failed: {e}")

# Global FrameStore default instance
frame_store = SharedMemoryFrameStore()

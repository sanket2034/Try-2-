import logging

logger = logging.getLogger("TimelineRecorder")

class TimelineRecorder:
    _timelines = {}  # (camera_id, track_id) -> list of {"timestamp": float, "state": str}
    _last_states = {}  # (camera_id, track_id) -> str

    @classmethod
    def record(cls, camera_id: str, track_id: int, timestamp: float, state: str):
        key = (camera_id, track_id)
        if key not in cls._timelines:
            cls._timelines[key] = []
            cls._last_states[key] = None
        
        # Only record if state has changed
        if cls._last_states[key] != state:
            cls._timelines[key].append({
                "timestamp": float(timestamp),
                "state": state
            })
            cls._last_states[key] = state
            logger.debug(f"[{camera_id}] Track #{track_id} state transition: {state}")

    @classmethod
    def get_timeline(cls, camera_id: str, track_id: int) -> list:
        return cls._timelines.get((camera_id, track_id), [])

    @classmethod
    def clear_track(cls, camera_id: str, track_id: int):
        cls._timelines.pop((camera_id, track_id), None)
        cls._last_states.pop((camera_id, track_id), None)

    @classmethod
    def clear_camera(cls, camera_id: str):
        keys_to_del = [k for k in cls._timelines if k[0] == camera_id]
        for k in keys_to_del:
            cls._timelines.pop(k, None)
            cls._last_states.pop(k, None)

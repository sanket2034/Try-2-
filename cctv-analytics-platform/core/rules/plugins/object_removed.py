import math
from core.rules.base import BaseRulePlugin

# Cooldown: don't fire OBJECT_REMOVED again for the same track_id within this many seconds
OBJECT_REMOVED_COOLDOWN_S = 30.0


class ObjectRemovedPlugin(BaseRulePlugin):
    def __init__(self, rule_id: str, config: dict):
        super().__init__(rule_id, config)
        self._fired_at: dict = {}   # (camera_id, track_id) -> timestamp when event was last fired

    def evaluate(self, camera_id: str, timestamp: float, tracks: list, track_history: dict, context: dict) -> list:
        events = []
        # Minimum time an object must remain static before being flagged
        static_threshold = self.config.get("static_threshold_seconds", 15)

        active_ids = set()
        for track in tracks:
            t_id = track['track_id']
            active_ids.add(t_id)

            history = track_history.get(t_id)
            if not history:
                continue

            velocity_x = track.get('velocity_x', 0) or 0
            velocity_y = track.get('velocity_y', 0) or 0
            speed = math.sqrt(velocity_x**2 + velocity_y**2)

            if 'was_static' not in history:
                history['was_static'] = False
                history['static_since'] = None

            if speed < 5.0:
                if not history['was_static']:
                    history['was_static'] = True
                    history['static_since'] = timestamp
            else:
                history['was_static'] = False
                history['static_since'] = None

        # Only fire for tracks that are GONE (not currently visible) AND were static long enough
        lost_tracks = [t for t in track_history if t not in active_ids]

        for t in lost_tracks:
            h = track_history[t]
            if not h.get('was_static') or not h.get('static_since'):
                continue
            if h.get('object_removed_fired', False):
                continue

            static_duration = timestamp - h['static_since']
            if static_duration < static_threshold:
                continue

            # Cooldown guard — prevent duplicate events for same track
            key = (camera_id, t)
            last_fired = self._fired_at.get(key, 0)
            if (timestamp - last_fired) < OBJECT_REMOVED_COOLDOWN_S:
                continue

            h['object_removed_fired'] = True
            self._fired_at[key] = timestamp
            cn = h.get('class_name', 'Object')
            events.append({
                'event_type': 'OBJECT_REMOVED',
                'track_id': t,
                'description': f"Static {cn} disappeared after {int(static_duration)}s",
                'metadata': {
                    'static_duration': round(static_duration, 1),
                    'class_name': cn,
                    'camera_id': camera_id
                }
            })

        # Cleanup fired_at entries for very old track_ids to prevent memory leak
        stale_keys = [k for k, ts in self._fired_at.items() if (timestamp - ts) > 120]
        for k in stale_keys:
            del self._fired_at[k]

        return events

    def reset_camera(self, camera_id: str):
        stale_keys = [k for k in self._fired_at if k[0] == camera_id]
        for k in stale_keys:
            self._fired_at.pop(k, None)
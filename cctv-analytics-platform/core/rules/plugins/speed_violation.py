import math
from core.rules.base import BaseRulePlugin

class SpeedViolationPlugin(BaseRulePlugin):
    def evaluate(self, camera_id: str, timestamp: float, tracks: list, track_history: dict, context: dict) -> list:
        events = []
        limit = self.config.get("limit_px_per_sec", 300)
        
        for track in tracks:
            t_id = track['track_id']
            bbox = track['bbox']
            history = track_history.get(t_id)
            if not history:
                continue

            velocity_x = track.get('velocity_x', 0) or 0
            velocity_y = track.get('velocity_y', 0) or 0
            speed = math.sqrt(velocity_x**2 + velocity_y**2)
            class_name = bbox.get('class_name', 'unknown')

            if speed > limit:
                if not history.get('speed_violation_fired', False):
                    history['speed_violation_fired'] = True
                    events.append({
                        'event_type': 'SPEED_VIOLATION',
                        'track_id': t_id,
                        'description': f"{class_name.title()} moving at high speed ({int(speed)} px/s)",
                        'metadata': {'speed': round(speed, 1), 'class_name': class_name,
                                     'velocity_x': velocity_x, 'velocity_y': velocity_y}
                    })
            else:
                history['speed_violation_fired'] = False

        return events
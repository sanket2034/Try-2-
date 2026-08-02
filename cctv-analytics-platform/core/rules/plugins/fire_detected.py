from core.rules.base import BaseRulePlugin

class FireDetectedPlugin(BaseRulePlugin):
    def __init__(self, rule_id: str, rule_cfg: dict):
        super().__init__(rule_id, rule_cfg)
        self.fire_start_times = {}  # camera_id -> float
        self.fired_states = {}      # camera_id -> bool

    def evaluate(self, camera_id: str, timestamp: float, tracks: list, track_history: dict, context: dict) -> list:
        events = []
        min_duration = self.config.get("min_duration_seconds", 2.0)
        
        has_fire = any(t['bbox'].get('class_name') in ('fire', 'smoke') for t in tracks)
        
        if has_fire:
            if camera_id not in self.fire_start_times or self.fire_start_times[camera_id] is None:
                self.fire_start_times[camera_id] = timestamp
                
            elapsed = timestamp - self.fire_start_times[camera_id]
            if elapsed >= min_duration and not self.fired_states.get(camera_id, False):
                self.fired_states[camera_id] = True
                events.append({
                    'event_type': 'FIRE_VIOLATION',
                    'track_id': -1,
                    'description': f"Fire/Smoke detected for more than {int(elapsed)}s",
                    'metadata': {'class_name': 'fire', 'camera_id': camera_id}
                })
        else:
            self.fire_start_times[camera_id] = None
            self.fired_states[camera_id] = False
            
        return events

    def reset_camera(self, camera_id: str):
        self.fire_start_times.pop(camera_id, None)
        self.fired_states.pop(camera_id, None)
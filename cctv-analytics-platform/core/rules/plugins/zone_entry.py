from shared.utils.geometry import point_in_polygon
import numpy as np
from core.rules.state_machine import BaseRuleStateMachine

class ZoneEntryPlugin(BaseRuleStateMachine):
    def __init__(self, rule_id: str, rule_cfg: dict):
        super().__init__(rule_id, rule_cfg)
        self.out_of_zone_timers = {} # (camera_id, t_id, zone_id) -> timestamp

    def check_violation_condition(self, camera_id: str, track: dict, timestamp: float, context: dict) -> bool:
        # Class filter: only process configured target classes (e.g. for vehicle_intrusion: cars, trucks)
        target_classes = self.config.get("target_classes", [])
        if target_classes and track['bbox'].get('class_name') not in target_classes:
            return False

        # Determine target zone_id
        target_zone_id = self.config.get("zone_id")
        if not target_zone_id:
            return False
            
        zones = context.get("zones", {}).get(camera_id, [])
        zone = next((z for z in zones if z['id'] == target_zone_id), None)
        if not zone:
            return False

        t_id = track['track_id']
        bbox = track['bbox']
        pt = (int((bbox['x1'] + bbox['x2']) / 2.0), int(bbox['y2'])) # bottom center
        
        is_inside = point_in_polygon(pt[0], pt[1], zone['polygon'])
        key = (camera_id, t_id, zone['id'])

        if is_inside:
            self.out_of_zone_timers.pop(key, None)
            return True
        else:
            # Check exit hysteresis
            if key not in self.out_of_zone_timers:
                # If they were violating, start exit timer
                state_info = self.track_states.get(camera_id, {}).get(t_id, {})
                if state_info.get("state") in ["PENDING", "ACTIVE"]:
                    self.out_of_zone_timers[key] = timestamp
            
            if key in self.out_of_zone_timers:
                elapsed_out = timestamp - self.out_of_zone_timers[key]
                if elapsed_out <= 1.5:
                    return True # Treat as still violating during grace period
                else:
                    self.out_of_zone_timers.pop(key, None)
            
            return False

    def build_event(self, camera_id: str, track: dict, timestamp: float, context: dict) -> dict:
        t_id = track['track_id']
        bbox = track['bbox']
        class_name = bbox.get('class_name', 'unknown')
        zone_id = self.config.get("zone_id")
        min_duration = self.config.get("min_duration_seconds", 0.0)
        
        return {
            'event_type': 'ZONE_ENTRY',
            'track_id': t_id,
            'description': f"{class_name.title()} entered {zone_id.replace('_', ' ')}",
            'metadata': {
                'zone_id': zone_id,
                'class_name': class_name,
                'camera_id': camera_id,
                'reason': [
                    f"{class_name} detected",
                    f"inside zone: {zone_id}",
                    f"duration > {min_duration} sec"
                ]
            }
        }

    def reset_camera(self, camera_id: str):
        super().reset_camera(camera_id)
        stale_out = [k for k in self.out_of_zone_timers if k[0] == camera_id]
        for k in stale_out:
            self.out_of_zone_timers.pop(k, None)
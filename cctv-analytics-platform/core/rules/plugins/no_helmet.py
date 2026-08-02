from shared.utils.geometry import point_in_polygon
import numpy as np
from core.rules.state_machine import BaseRuleStateMachine

class NoHelmetPlugin(BaseRuleStateMachine):
    def __init__(self, rule_id: str, rule_cfg: dict):
        super().__init__(rule_id, rule_cfg)
        self.out_of_zone_timers = {} # (camera_id, p_id) -> timestamp
        self.helmet_overlap_timers = {} # (camera_id, p_id) -> timestamp

    def check_violation_condition(self, camera_id: str, track: dict, timestamp: float, context: dict) -> bool:
        if track['bbox'].get('class_name') != 'person':
            return False
            
        zone_id = self.config.get("zone_id")
        zones = context.get("zones", {}).get(camera_id, [])
        target_zone = next((z for z in zones if z['id'] == zone_id), None) if zone_id else None

        p_bbox = track['bbox']
        p_id = track['track_id']
        key = (camera_id, p_id)
        
        # Check zone membership
        in_zone = True
        if target_zone:
            pt = (int((p_bbox['x1'] + p_bbox['x2']) / 2.0), int(p_bbox['y2']))
            if not point_in_polygon(pt[0], pt[1], target_zone['polygon']):
                if key not in self.out_of_zone_timers:
                    self.out_of_zone_timers[key] = timestamp
                elapsed_out = timestamp - self.out_of_zone_timers[key]
                if elapsed_out > 1.5: # 1.5s tolerance
                    in_zone = False
            else:
                self.out_of_zone_timers.pop(key, None)

        if not in_zone:
            return False

        # Check helmet overlap
        height = p_bbox['y2'] - p_bbox['y1']
        person_head_box = {
            'x1': p_bbox['x1'],
            'y1': p_bbox['y1'],
            'x2': p_bbox['x2'],
            'y2': p_bbox['y1'] + (height * 0.35)
        }

        all_tracks = context.get("tracks", [])
        helmets = [t for t in all_tracks if t['bbox'].get('class_name') == 'helmet']

        has_helmet = False
        for helmet in helmets:
            h_bbox = helmet['bbox']
            xA = max(person_head_box['x1'], h_bbox['x1'])
            yA = max(person_head_box['y1'], h_bbox['y1'])
            xB = min(person_head_box['x2'], h_bbox['x2'])
            yB = min(person_head_box['y2'], h_bbox['y2'])
            
            interArea = max(0, xB - xA) * max(0, yB - yA)
            if interArea > 0:
                h_area = (h_bbox['x2'] - h_bbox['x1']) * (h_bbox['y2'] - h_bbox['y1'])
                overlap = interArea / h_area
                if overlap > 0.4:
                    has_helmet = True
                    break

        if has_helmet:
            # Person IS wearing a helmet → safe, no violation.
            # Clear any lingering absence timer since helmet is confirmed.
            self.helmet_overlap_timers.pop(key, None)
            return False
        else:
            # Person is NOT wearing a helmet.
            # Use a short grace period (1.5s) to tolerate brief detection gaps
            # (e.g., helmet momentarily hidden by occlusion or YOLO miss).
            if key not in self.helmet_overlap_timers:
                self.helmet_overlap_timers[key] = timestamp  # start absence timer
            elapsed_no_helmet = timestamp - self.helmet_overlap_timers[key]
            # Only declare a violation after grace period expires
            return elapsed_no_helmet >= 1.5

    def build_event(self, camera_id: str, track: dict, timestamp: float, context: dict) -> dict:
        p_id = track['track_id']
        zone_id = self.config.get("zone_id")
        min_duration = self.config.get("min_duration_seconds", 3.0)
        
        # Calculate active violation duration for description
        dur = self.get_violation_duration(camera_id, p_id, timestamp)
        
        return {
            'event_type': 'PPE_VIOLATION',
            'track_id': p_id,
            'description': f"Person detected without helmet in danger zone for {int(dur)}s",
            'metadata': {
                'zone_id': zone_id,
                'class_name': 'person',
                'camera_id': camera_id,
                'reason': [
                    "person detected",
                    f"inside danger zone: {zone_id}",
                    "helmet overlap false",
                    f"duration > {min_duration} sec"
                ]
            }
        }

    def reset_camera(self, camera_id: str):
        super().reset_camera(camera_id)
        stale_out = [k for k in self.out_of_zone_timers if k[0] == camera_id]
        for k in stale_out:
            self.out_of_zone_timers.pop(k, None)
        stale_helmet = [k for k in self.helmet_overlap_timers if k[0] == camera_id]
        for k in stale_helmet:
            self.helmet_overlap_timers.pop(k, None)
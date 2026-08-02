from shared.utils.geometry import point_in_polygon
import numpy as np
from core.rules.base import BaseRulePlugin

class CrowdFormationPlugin(BaseRulePlugin):
    def __init__(self, rule_id: str, rule_cfg: dict):
        super().__init__(rule_id, rule_cfg)
        self.crowd_active = {} # camera_id -> dict of zone_id -> bool

    def evaluate(self, camera_id: str, timestamp: float, tracks: list, track_history: dict, context: dict) -> list:
        events = []
        threshold = self.config.get("threshold", 5)
        zone_id = self.config.get("zone_id")
        
        zones = context.get("zones", {}).get(camera_id, [])
        if not zones:
            return events

        if camera_id not in self.crowd_active:
            self.crowd_active[camera_id] = {}

        for zone in zones:
            if zone_id and zone['id'] != zone_id:
                continue

            poly = zone['polygon']
            count = 0
            for track in tracks:
                bbox = track['bbox']
                pt = (int((bbox['x1'] + bbox['x2']) / 2.0), int(bbox['y2']))
                if point_in_polygon(pt[0], pt[1], poly):
                    if bbox.get('class_name', '') == 'person':
                        count += 1

            prev_crowded = self.crowd_active[camera_id].get(zone['id'], False)

            if count >= threshold and not prev_crowded:
                self.crowd_active[camera_id][zone['id']] = True
                events.append({
                    'event_type': 'CROWD_FORMATION',
                    'track_id': -1,
                    'description': f"Crowd of {count} people in {zone['id'].replace('_', ' ')}",
                    'metadata': {'zone_id': zone['id'], 'count': count}
                })
            elif count < threshold:
                self.crowd_active[camera_id][zone['id']] = False

        return events

    def reset_camera(self, camera_id: str):
        self.crowd_active.pop(camera_id, None)
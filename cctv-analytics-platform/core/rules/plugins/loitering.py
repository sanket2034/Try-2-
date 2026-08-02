from core.rules.base import BaseRulePlugin
from shared.utils.geometry import point_in_polygon

class LoiteringPlugin(BaseRulePlugin):
    def evaluate(self, camera_id: str, timestamp: float, tracks: list, track_history: dict, context: dict) -> list:
        events = []
        threshold = self.config.get("min_duration_seconds", 30.0)
        zone_id = self.config.get("zone_id")
        
        # Load target class filter (optional)
        target_classes = self.config.get("target_classes", [])

        for track in tracks:
            t_id = track['track_id']
            bbox = track['bbox']
            history = track_history.get(t_id)
            if not history:
                continue

            # Class filter
            class_name = bbox.get('class_name', 'unknown')
            if target_classes and class_name not in target_classes:
                continue

            # FIXED: was using history['in_zones'] which is never populated.
            # Now uses direct point-in-polygon geometry check.
            is_in_target_zone = True
            if zone_id:
                zones = context.get("zones", {}).get(camera_id, [])
                target_zone = next((z for z in zones if z['id'] == zone_id), None)
                if target_zone:
                    pt_x = int((bbox['x1'] + bbox['x2']) / 2.0)
                    pt_y = int(bbox['y2'])  # bottom center
                    is_in_target_zone = point_in_polygon(pt_x, pt_y, target_zone['polygon'])
                else:
                    is_in_target_zone = False

            target_zone_id = zone_id if zone_id else "global"

            if is_in_target_zone:
                if 'zone_entry_times' not in history:
                    history['zone_entry_times'] = {}
                
                if target_zone_id not in history['zone_entry_times']:
                    history['zone_entry_times'][target_zone_id] = timestamp
                
                dwell_time = timestamp - history['zone_entry_times'][target_zone_id]
                if dwell_time > threshold and not history.get('loitering_triggered', False):
                    history['loitering_triggered'] = True
                    events.append({
                        'event_type': 'LOITERING',
                        'track_id': t_id,
                        'description': f"{class_name.title()} loitering for {int(dwell_time)}s",
                        'metadata': {'dwell_time': round(dwell_time, 1), 'class_name': class_name, 'zone_id': zone_id}
                    })
            else:
                history['loitering_triggered'] = False
                if 'zone_entry_times' in history:
                    history['zone_entry_times'].pop(target_zone_id, None)

        return events
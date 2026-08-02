import math
from core.rules.base import BaseRulePlugin

class LineCrossingPlugin(BaseRulePlugin):
    def _ccw(self, A, B, C):
        return (C[1]-A[1]) * (B[0]-A[0]) > (B[1]-A[1]) * (C[0]-A[0])

    def _intersect(self, A, B, C, D):
        return self._ccw(A,C,D) != self._ccw(B,C,D) and self._ccw(A,B,C) != self._ccw(A,B,D)

    def evaluate(self, camera_id: str, timestamp: float, tracks: list, track_history: dict, context: dict) -> list:
        events = []
        lines = context.get("lines", {}).get(camera_id, [])
        if not lines:
            return events

        for track in tracks:
            t_id = track['track_id']
            bbox = track['bbox']
            history = track_history.get(t_id)
            if not history or len(history.get('positions', [])) < 2:
                continue

            prev_pt = history['positions'][-2]
            curr_pt = history['positions'][-1]
            class_name = bbox.get('class_name', 'unknown')

            for line in lines:
                l_p1 = line['p1']
                l_p2 = line['p2']

                if self._intersect(prev_pt, curr_pt, l_p1, l_p2):
                    last_cross_key = f"crossed_{line['id']}"
                    last_cross = history.get(last_cross_key, 0)
                    
                    if (timestamp - last_cross) > 2.0:
                        history[last_cross_key] = timestamp
                        
                        events.append({
                            'event_type': 'LINE_CROSSING',
                            'track_id': t_id,
                            'description': f"{class_name.title()} crossed {line['id'].replace('_', ' ')}",
                            'metadata': {'line_id': line['id'], 'class_name': class_name}
                        })
        return events
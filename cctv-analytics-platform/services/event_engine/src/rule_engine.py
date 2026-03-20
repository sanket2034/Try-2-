import logging
import cv2
import numpy as np
import math

logger = logging.getLogger("RuleEngine")


class RuleEngine:
    def __init__(self, rules_config: dict):
        """
        Initializes the spatial rule engine.
        Supports 8 event types: ZONE_ENTRY, ZONE_EXIT, LINE_CROSSING,
        WRONG_WAY, LOITERING, CROWD_FORMATION, SPEED_VIOLATION, OBJECT_REMOVED.
        """
        # Thresholds
        self.loitering_threshold = rules_config.get('loitering_threshold_seconds', 30)
        self.crowd_threshold = rules_config.get('crowd_threshold', 5)
        self.speed_limit = rules_config.get('speed_limit_px_per_sec', 300)
        self.static_threshold = rules_config.get('static_threshold_seconds', 10)

        # Rule enable flags
        rules = rules_config.get('rules', {})
        self.loitering_enabled = rules.get('loitering', {}).get('enabled', True) if isinstance(rules.get('loitering'), dict) else rules.get('loitering', True)
        self.crowd_enabled = rules.get('crowd_formation', {}).get('enabled', True) if isinstance(rules.get('crowd_formation'), dict) else rules.get('crowd_formation', True)
        self.speed_enabled = rules.get('speed_violation', {}).get('enabled', True) if isinstance(rules.get('speed_violation'), dict) else rules.get('speed_violation', True)
        self.wrong_way_enabled = rules.get('wrong_way', {}).get('enabled', True) if isinstance(rules.get('wrong_way'), dict) else rules.get('wrong_way', True)
        self.object_removed_enabled = rules.get('object_removed', {}).get('enabled', True) if isinstance(rules.get('object_removed'), dict) else rules.get('object_removed', True)

        # Parse polygon zones
        self.zones = {}
        for z in rules_config.get('zones', []):
            cam_id = z['camera_id']
            if cam_id not in self.zones:
                self.zones[cam_id] = []
            pts = np.array(z['polygon'], np.int32)
            self.zones[cam_id].append({
                'id': z['id'],
                'polygon': pts
            })

        # Parse lines (with optional direction vector for WRONG_WAY detection)
        self.lines = {}
        for l in rules_config.get('lines', []):
            cam_id = l['camera_id']
            if cam_id not in self.lines:
                self.lines[cam_id] = []
            p1, p2 = l['points']
            # Direction vector: which side is "allowed"
            # If not specified, line crossing is bidirectional
            direction = l.get('allowed_direction', None)  # e.g. [0, 1] means downward allowed
            self.lines[cam_id].append({
                'id': l['id'],
                'p1': tuple(p1),
                'p2': tuple(p2),
                'allowed_direction': direction,
            })

        # State tracking: track_id -> dict of data
        self.track_history = {}
        
        # ID Hysteresis: new_id -> original_id mapping to survive tracker flicker
        self.id_mapping = {}
        self.lost_tracks_pool = {} # original_id -> {pos, time, class}

    def get_bottom_center(self, bbox):
        """Returns the (x,y) bottom center point of a bounding box."""
        x_center = (bbox['x1'] + bbox['x2']) / 2.0
        y_bottom = bbox['y2']
        return (int(x_center), int(y_bottom))

    def get_center(self, bbox):
        """Returns the (x,y) center point of a bounding box."""
        cx = (bbox['x1'] + bbox['x2']) / 2.0
        cy = (bbox['y1'] + bbox['y2']) / 2.0
        return (cx, cy)

    def _ccw(self, A, B, C):
        return (C[1]-A[1]) * (B[0]-A[0]) > (B[1]-A[1]) * (C[0]-A[0])

    def _intersect(self, A, B, C, D):
        """Return true if line segments AB and CD intersect."""
        return self._ccw(A,C,D) != self._ccw(B,C,D) and self._ccw(A,B,C) != self._ccw(A,B,D)

    def _cross_direction(self, prev_pt, curr_pt, line_p1, line_p2):
        """
        Determine which direction the object crossed the line.
        Returns a direction vector (dx, dy) of the crossing.
        """
        dx = curr_pt[0] - prev_pt[0]
        dy = curr_pt[1] - prev_pt[1]
        return (dx, dy)

    def evaluate(self, camera_id: str, timestamp: float, tracks: list) -> list:
        """
        Evaluates a frame of tracks against all configured rules.
        Returns a list of generated event dicts.
        """
        events = []
        current_frame_track_ids = set()

        for track in tracks:
            t_id = track['track_id']
            bbox = track['bbox']
            pt = self.get_bottom_center(bbox)
            cx, cy = self.get_center(bbox)
            velocity_x = track.get('velocity_x', 0) or 0
            velocity_y = track.get('velocity_y', 0) or 0
            speed = math.sqrt(velocity_x**2 + velocity_y**2)

            # ── ID HYSTERESIS: Resolve identity before processing ──
            actual_id = self.id_mapping.get(t_id, t_id)
            
            if actual_id == t_id:
                # Check if this "new" ID should be merged with a recently lost one
                for lost_id, lost_data in list(self.lost_tracks_pool.items()):
                    if (timestamp - lost_data['time']) > 5.0:
                        del self.lost_tracks_pool[lost_id]
                        continue
                    
                    # Spatial check: if center is within 50px
                    dist = math.sqrt((cx - lost_data['cx'])**2 + (cy - lost_data['cy'])**2)
                    if dist < 50.0 and bbox.get('class_name') == lost_data['class_name']:
                        logger.info(f"ID Hysteresis: Mapping NEW {t_id} to OLD {lost_id} (dist: {dist:.1f}px)")
                        self.id_mapping[t_id] = lost_id
                        actual_id = lost_id
                        del self.lost_tracks_pool[lost_id]
                        break
            
            current_frame_track_ids.add(actual_id)
            t_id = actual_id # Use resolved ID for all following logic

            # Initialize track history if new
            if t_id not in self.track_history:
                self.track_history[t_id] = {
                    'first_seen': timestamp,
                    'last_seen': timestamp,
                    'positions': [pt],
                    'in_zones': set(),
                    'metadata': track,
                    'was_static': False,
                    'static_since': None,
                    'class_name': bbox.get('class_name', 'unknown'),
                }
            else:
                self.track_history[t_id]['last_seen'] = timestamp
                self.track_history[t_id]['positions'].append(pt)
                if len(self.track_history[t_id]['positions']) > 30:
                    self.track_history[t_id]['positions'].pop(0)
                self.track_history[t_id]['metadata'] = track

            history = self.track_history[t_id]
            class_name = bbox.get('class_name', 'unknown')

            # ── 1. ZONE ENTRY & ZONE EXIT ──
            if camera_id in self.zones:
                for zone in self.zones[camera_id]:
                    poly = zone['polygon']
                    dist = cv2.pointPolygonTest(poly, pt, False)
                    is_inside = (dist >= 0)

                    if is_inside and zone['id'] not in history['in_zones']:
                        history['in_zones'].add(zone['id'])
                        events.append({
                            'event_type': 'ZONE_ENTRY',
                            'track_id': t_id,
                            'description': f"{class_name.title()} entered {zone['id'].replace('_', ' ')}",
                            'metadata': {'zone_id': zone['id'], 'class_name': class_name}
                        })
                    elif not is_inside and zone['id'] in history['in_zones']:
                        history['in_zones'].discard(zone['id'])
                        events.append({
                            'event_type': 'ZONE_EXIT',
                            'track_id': t_id,
                            'description': f"{class_name.title()} left {zone['id'].replace('_', ' ')}",
                            'metadata': {'zone_id': zone['id'], 'class_name': class_name}
                        })

            # ── 2. LINE CROSSING & WRONG WAY ──
            if camera_id in self.lines and len(history['positions']) >= 2:
                prev_pt = history['positions'][-2]
                curr_pt = history['positions'][-1]

                for line in self.lines[camera_id]:
                    l_p1 = line['p1']
                    l_p2 = line['p2']

                    if self._intersect(prev_pt, curr_pt, l_p1, l_p2):
                        last_cross = history.get(f"crossed_{line['id']}", 0)
                        if (timestamp - last_cross) > 2.0:
                            history[f"crossed_{line['id']}"] = timestamp

                            # Check direction for WRONG_WAY
                            cross_dir = self._cross_direction(prev_pt, curr_pt, l_p1, l_p2)
                            allowed = line.get('allowed_direction')

                            if self.wrong_way_enabled and allowed:
                                # Dot product: if negative, crossing against allowed direction
                                dot = cross_dir[0] * allowed[0] + cross_dir[1] * allowed[1]
                                if dot < 0:
                                    events.append({
                                        'event_type': 'WRONG_WAY',
                                        'track_id': t_id,
                                        'description': f"{class_name.title()} going wrong way at {line['id'].replace('_', ' ')}",
                                        'metadata': {'line_id': line['id'], 'class_name': class_name, 'direction': list(cross_dir)}
                                    })
                                    continue  # Don't also fire LINE_CROSSING

                            events.append({
                                'event_type': 'LINE_CROSSING',
                                'track_id': t_id,
                                'description': f"{class_name.title()} crossed {line['id'].replace('_', ' ')}",
                                'metadata': {'line_id': line['id'], 'class_name': class_name}
                            })

            # ── 3. LOITERING ──
            if self.loitering_enabled:
                dwell_time = timestamp - history['first_seen']
                if dwell_time > self.loitering_threshold and not history.get('loitering_triggered', False):
                    history['loitering_triggered'] = True
                    events.append({
                        'event_type': 'LOITERING',
                        'track_id': t_id,
                        'description': f"{class_name.title()} loitering for {int(dwell_time)}s",
                        'metadata': {'dwell_time': round(dwell_time, 1), 'class_name': class_name}
                    })

            # ── 4. SPEED VIOLATION ──
            if self.speed_enabled and speed > self.speed_limit:
                if not history.get('speed_violation_fired', False):
                    history['speed_violation_fired'] = True
                    events.append({
                        'event_type': 'SPEED_VIOLATION',
                        'track_id': t_id,
                        'description': f"{class_name.title()} moving at high speed ({int(speed)} px/s)",
                        'metadata': {'speed': round(speed, 1), 'class_name': class_name,
                                     'velocity_x': velocity_x, 'velocity_y': velocity_y}
                    })
                # Reset flag if speed drops
            elif self.speed_enabled:
                history['speed_violation_fired'] = False

            # ── 5. STATIC OBJECT TRACKING (for OBJECT_REMOVED) ──
            if self.object_removed_enabled:
                if speed < 5.0:
                    if not history['was_static']:
                        history['was_static'] = True
                        history['static_since'] = timestamp
                else:
                    history['was_static'] = False
                    history['static_since'] = None

        # ── 6. CROWD FORMATION ──
        if self.crowd_enabled and camera_id in self.zones:
            for zone in self.zones[camera_id]:
                poly = zone['polygon']
                count = 0
                for track in tracks:
                    bbox = track['bbox']
                    pt = self.get_bottom_center(bbox)
                    if cv2.pointPolygonTest(poly, pt, False) >= 0:
                        # Only count persons for crowd detection
                        if bbox.get('class_name', '') == 'person':
                            count += 1

                zone_crowd_key = f"crowd_{zone['id']}"
                prev_crowded = getattr(self, zone_crowd_key, False)

                if count >= self.crowd_threshold and not prev_crowded:
                    setattr(self, zone_crowd_key, True)
                    events.append({
                        'event_type': 'CROWD_FORMATION',
                        'track_id': -1,
                        'description': f"Crowd of {count} people in {zone['id'].replace('_', ' ')}",
                        'metadata': {'zone_id': zone['id'], 'count': count}
                    })
                elif count < self.crowd_threshold:
                    setattr(self, zone_crowd_key, False)

        # ── 7. OBJECT_REMOVED — detect when a static object vanishes ──
        if self.object_removed_enabled:
            lost_tracks = [t for t in self.track_history if t not in current_frame_track_ids]
            for t in lost_tracks:
                h = self.track_history[t]
                
                # Move to lost pool for potential hysteresis recovery
                cx, cy = self.get_center(h['metadata']['bbox'])
                self.lost_tracks_pool[t] = {
                    'cx': cx, 'cy': cy, 
                    'time': timestamp, 
                    'class_name': h.get('class_name')
                }

                if h.get('was_static') and h.get('static_since'):
                    static_duration = timestamp - h['static_since']
                    # Track was lost. Was it stationary long enough to be an 'object'?
                    # Require at least 30 frames (6s at 5fps) of static history
                    if static_duration > self.static_threshold: # Original line
                        cn = h.get('class_name', 'Object')
                        events.append({
                            'event_type': 'OBJECT_REMOVED',
                            'track_id': t,
                            'description': f"Static {cn} disappeared after {int(static_duration)}s",
                            'metadata': {'static_duration': round(static_duration, 1), 'class_name': cn}
                        })

        # Cleanup lost tracks to prevent memory leak
        lost_tracks = [t for t in self.track_history if t not in current_frame_track_ids]
        for t in lost_tracks:
            # If a track has been gone for > 10s, fully delete from history and mapping
            if (timestamp - self.track_history[t]['last_seen']) > 10.0:
                del self.track_history[t]
                # Cleanup ID mapping
                to_del = [k for k, v in self.id_mapping.items() if v == t]
                for k in to_del: del self.id_mapping[k]

        return events

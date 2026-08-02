import logging
import numpy as np
import math
from core.config import load_vertical_rules, load_vertical_zones, get_vertical_dir
from core.rules.registry import RULE_PLUGINS, discover_plugins
from core.rules.timeline import TimelineRecorder
from core.rules.confidence import EventConfidenceEngine
import os

logger = logging.getLogger("RuleEngine")

class RuleEngine:
    def __init__(self):
        """
        Initializes the spatial rule engine dynamically by loading the rules
        and zones config defined for the active vertical.
        """
        self.rules_config = load_vertical_rules()
        self.zones_config = load_vertical_zones()
        
        # Load confidence settings
        confidence_cfg = self.rules_config.get('confidence_settings', {})
        self.confidence_engine = EventConfidenceEngine(confidence_cfg)
        
        # Load rule plugins
        self.active_plugins = []
        rules = self.rules_config.get('rules', {})
        for rule_name, rule_cfg in rules.items():
            if rule_cfg.get('enabled', True):
                if rule_name in RULE_PLUGINS:
                    logger.info(f"Loading rule plugin: {rule_name} (config: {rule_cfg})")
                    # Instantiate plugin
                    plugin_cls = RULE_PLUGINS[rule_name]
                    plugin_inst = plugin_cls(rule_name, rule_cfg)
                    self.active_plugins.append(plugin_inst)
                else:
                    logger.warning(f"Unknown rule plugin '{rule_name}' in config. Skipping.")

        # Phase 5: Discover vertical-specific custom plugins before finalizing active list.
        # Vertical appliances can drop .py files in their vertical's plugins/ directory
        # and they will be auto-discovered and registered here without modifying registry.py.
        vertical_plugins_dir = os.path.join(get_vertical_dir(), "plugins")
        n_discovered = discover_plugins(vertical_plugins_dir)
        if n_discovered:
            logger.info(f"Discovered {n_discovered} vertical-specific plugin(s) from {vertical_plugins_dir}")

        # Always enable default zone entry/exit events if any zones are present
        if self.zones_config.get('zones') and not any(isinstance(p, RULE_PLUGINS['zone_entry']) for p in self.active_plugins):
            logger.info("Auto-loading default zone_entry/exit plugin")
            self.active_plugins.append(RULE_PLUGINS['zone_entry']('zone_entry', {'enabled': True}))

        # Phase 5: Call initialize() on all loaded plugins (lifecycle hook)
        for plugin in self.active_plugins:
            try:
                plugin.initialize()
            except Exception as e:
                logger.error(f"Plugin '{plugin.rule_id}' initialize() error: {e}")

        # Parse polygon zones
        self.zones = {}
        for z in self.zones_config.get('zones', []):
            cam_id = z['camera_id']
            if cam_id not in self.zones:
                self.zones[cam_id] = []
            pts = np.array(z['polygon'], np.int32)
            self.zones[cam_id].append({
                'id': z['id'],
                'polygon': pts
            })

        # Parse lines
        self.lines = {}
        for l in self.zones_config.get('lines', []):
            cam_id = l['camera_id']
            if cam_id not in self.lines:
                self.lines[cam_id] = []
            p1, p2 = l['points']
            direction = l.get('allowed_direction', None)
            self.lines[cam_id].append({
                'id': l['id'],
                'p1': tuple(p1),
                'p2': tuple(p2),
                'allowed_direction': direction,
            })

        # State tracking: camera_id -> track_id -> dict of data
        self.track_history = {}
        
        # ID Hysteresis: camera_id -> new_id -> original_id mapping to survive tracker flicker
        self.id_mapping = {}
        self.lost_tracks_pool = {} # camera_id -> original_id -> {pos, time, class}

    def shutdown(self) -> None:
        """
        Graceful shutdown — calls cleanup() on all active plugins.
        Called by the event_engine main loop on SIGTERM/SIGINT.
        """
        logger.info("RuleEngine shutting down — calling cleanup() on all plugins.")
        for plugin in self.active_plugins:
            try:
                plugin.cleanup()
            except Exception as e:
                logger.error(f"Plugin '{plugin.rule_id}' cleanup() error: {e}")

    def reset_camera(self, camera_id: str):
        """
        Flush all per-camera rule engine state when a video loop or stream restart is detected.
        This prevents stale track histories and ID mappings from poisoning fresh tracks.
        """
        logger.info(f"[{camera_id}] RuleEngine flushing all state for camera reset.")
        
        # Record RESET for all active tracks in history before clearing
        import time
        now = time.time()
        if camera_id in self.track_history:
            for t_id in list(self.track_history[camera_id].keys()):
                TimelineRecorder.record(camera_id, t_id, now, "RESET")
        TimelineRecorder.clear_camera(camera_id)

        self.track_history.pop(camera_id, None)
        self.id_mapping.pop(camera_id, None)
        self.lost_tracks_pool.pop(camera_id, None)
        
        # Call reset_camera on all active plugins
        for plugin in self.active_plugins:
            try:
                plugin.reset_camera(camera_id)
            except Exception as e:
                logger.error(f"Error resetting plugin {plugin.rule_id} for camera {camera_id}: {e}")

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

    def evaluate(self, camera_id: str, timestamp: float, tracks: list) -> list:
        """
        Evaluates a frame of tracks against all active rule plugins.
        Returns a list of generated event dicts.
        """
        events = []
        current_frame_track_ids = set()

        # Lazily initialize camera-scoped states
        if camera_id not in self.track_history:
            self.track_history[camera_id] = {}
        if camera_id not in self.id_mapping:
            self.id_mapping[camera_id] = {}
        if camera_id not in self.lost_tracks_pool:
            self.lost_tracks_pool[camera_id] = {}

        cam_history = self.track_history[camera_id]
        cam_mapping = self.id_mapping[camera_id]
        cam_lost_pool = self.lost_tracks_pool[camera_id]

        debug_tracks = {}

        # 1. ID HYSTERESIS & IDENTITY RESOLUTION
        for track in tracks:
            t_id = track['track_id']
            bbox = track['bbox']
            pt = self.get_bottom_center(bbox)
            cx, cy = self.get_center(bbox)

            actual_id = cam_mapping.get(t_id, t_id)
            
            if actual_id == t_id:
                # Check if this "new" ID should be merged with a recently lost one
                for lost_id, lost_data in list(cam_lost_pool.items()):
                    if (timestamp - lost_data['time']) > 8.0:  # 8s recovery window
                        del cam_lost_pool[lost_id]
                        continue

                    dist = math.sqrt((cx - lost_data['cx'])**2 + (cy - lost_data['cy'])**2)
                    # 120px threshold is ~6% of 1920px frame width — appropriate for 1080p
                    if dist < 120.0 and bbox.get('class_name') == lost_data['class_name']:
                        logger.info(f"ID Hysteresis: Mapping NEW {t_id} to OLD {lost_id} (dist: {dist:.1f}px)")
                        cam_mapping[t_id] = lost_id
                        actual_id = lost_id
                        del cam_lost_pool[lost_id]
                        break
            
            current_frame_track_ids.add(actual_id)
            track['track_id'] = actual_id  # Update ID for downstream rule checks

            # Initialize track history if new
            if actual_id not in cam_history:
                class_name = bbox.get('class_name', 'unknown')
                cam_history[actual_id] = {
                    'first_seen': timestamp,
                    'last_seen': timestamp,
                    'positions': [pt],
                    'in_zones': set(),
                    'metadata': track,
                    'class_name': class_name,
                    'confidences': [track['bbox']['confidence']],
                }
                TimelineRecorder.record(camera_id, actual_id, timestamp, f"{class_name.upper()}_DETECTED")
            else:
                cam_history[actual_id]['last_seen'] = timestamp
                cam_history[actual_id]['positions'].append(pt)
                if len(cam_history[actual_id]['positions']) > 30:
                    cam_history[actual_id]['positions'].pop(0)
                
                # Update confidence list
                if 'confidences' not in cam_history[actual_id]:
                    cam_history[actual_id]['confidences'] = []
                cam_history[actual_id]['confidences'].append(track['bbox']['confidence'])
                if len(cam_history[actual_id]['confidences']) > 30:
                    cam_history[actual_id]['confidences'].pop(0)
                    
                cam_history[actual_id]['metadata'] = track

            # Calculate default zone membership
            zone_membership = "NO"
            if camera_id in self.zones:
                from shared.utils.geometry import point_in_polygon
                for zone in self.zones[camera_id]:
                    if point_in_polygon(pt[0], pt[1], zone['polygon']):
                        zone_membership = "YES"
                        break

            # Calculate default dwell time
            h = cam_history[actual_id]
            dwell = timestamp - h.get('first_seen', timestamp) if h else 0.0

            debug_tracks[actual_id] = {
                "track_id": actual_id,
                "class_name": bbox.get('class_name', 'unknown'),
                "bbox": [bbox['x1'], bbox['y1'], bbox['x2'], bbox['y2']],
                "zone_membership": zone_membership,
                "helmet_overlap": "N/A",
                "dwell_time": float(dwell),
                "rule_state": "NORMAL",
                "countdown": 0.0
            }

        # 2. RUN PLUGINS
        context = {
            "zones": self.zones,
            "lines": self.lines,
            "debug_tracks": debug_tracks,
            "tracks": tracks
        }

        for plugin in self.active_plugins:
            try:
                evt_list = plugin.evaluate(camera_id, timestamp, tracks, cam_history, context)
                
                # Update violation history for all tracks active in this frame
                for track in tracks:
                    tid = track['track_id']
                    if tid in cam_history:
                        h = cam_history[tid]
                        if 'violation_history' not in h:
                            h['violation_history'] = {}
                        if plugin.rule_id not in h['violation_history']:
                            h['violation_history'][plugin.rule_id] = []
                        
                        is_viol = plugin.is_violating(camera_id, tid)
                        h['violation_history'][plugin.rule_id].append(is_viol)
                        if len(h['violation_history'][plugin.rule_id]) > 30:
                            h['violation_history'][plugin.rule_id].pop(0)

                if evt_list:
                    # Filter and score events against the confidence threshold
                    for evt in evt_list:
                        tid = evt.get("track_id")
                        if tid is not None:
                            conf_res = self.confidence_engine.calculate_confidence(
                                camera_id=camera_id,
                                track_id=tid,
                                timestamp=timestamp,
                                event_type=evt["event_type"],
                                metadata=evt.get("metadata", {}),
                                cam_history=cam_history,
                                context=context,
                                plugin=plugin
                            )
                            event_confidence = conf_res["event_confidence"]
                            
                            if "metadata" not in evt:
                                evt["metadata"] = {}
                            evt["metadata"]["event_confidence"] = event_confidence
                            evt["metadata"]["confidence_breakdown"] = conf_res["components"]
                            
                            if event_confidence >= self.confidence_engine.threshold:
                                events.append(evt)
                            else:
                                logger.info(f"[{camera_id}] Suppressed event {evt['event_type']} for track {tid} due to low confidence: {event_confidence} < {self.confidence_engine.threshold}")
                        else:
                            events.append(evt)
            except Exception as e:
                import traceback
                logger.error(f"Error executing rule plugin '{plugin.rule_id}': {e}\n{traceback.format_exc()}")

        # Store latest debug tracks for caller retrieval
        self.latest_debug_tracks = list(context["debug_tracks"].values())

        # 3. LOST TRACKS HANDLING & CLEANUP
        lost_tracks = [t for t in cam_history if t not in current_frame_track_ids]
        for t in lost_tracks:
            h = cam_history[t]
            
            # Add to lost pool for potential hysteresis recovery
            cx, cy = self.get_center(h['metadata']['bbox'])
            cam_lost_pool[t] = {
                'cx': cx, 'cy': cy, 
                'time': timestamp, 
                'class_name': h.get('class_name')
            }

            # Fully delete old histories if gone for > 10s to prevent memory leaks
            if (timestamp - h['last_seen']) > 10.0:
                TimelineRecorder.record(camera_id, t, timestamp, "RESET")
                TimelineRecorder.clear_track(camera_id, t)
                del cam_history[t]
                # Cleanup ID mapping
                to_del = [k for k, v in cam_mapping.items() if v == t]
                for k in to_del: 
                    del cam_mapping[k]

        # 4. ATTACH TIMELINES TO EVENTS
        for event in events:
            if "track_id" in event:
                if "metadata" not in event:
                    event["metadata"] = {}
                event["metadata"]["timeline"] = list(TimelineRecorder.get_timeline(camera_id, event["track_id"]))

        return events


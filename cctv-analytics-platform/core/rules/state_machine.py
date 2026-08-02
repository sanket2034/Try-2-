import time
import logging
from core.rules.base import BaseRulePlugin

logger = logging.getLogger("BaseRuleStateMachine")

class BaseRuleStateMachine(BaseRulePlugin):
    def __init__(self, rule_id: str, rule_cfg: dict):
        super().__init__(rule_id, rule_cfg)
        self.track_states = {} # camera_id -> track_id -> dict

    def evaluate(self, camera_id: str, timestamp: float, tracks: list, track_history: dict, context: dict) -> list:
        if camera_id not in self.track_states:
            self.track_states[camera_id] = {}
        
        cam_states = self.track_states[camera_id]
        events = []
        
        # Cleanup stale states for lost tracks
        stale_tids = [tid for tid in list(cam_states.keys()) if tid not in track_history]
        for tid in stale_tids:
            # Transition to RESET state before purging
            self._transition_to(camera_id, tid, timestamp, "RESET")
            cam_states.pop(tid, None)
            
        for track in tracks:
            tid = track["track_id"]
            if tid not in cam_states:
                cam_states[tid] = {
                    "state": "IDLE",
                    "state_entry_time": timestamp,
                    "violation_start_time": 0.0,
                    "cooldown_start_time": 0.0,
                    "alert_fired": False
                }
                
            state_info = cam_states[tid]
            is_violating = self.check_violation_condition(camera_id, track, timestamp, context)
            
            # State Machine transitions
            curr_state = state_info["state"]
            min_duration = self.config.get("min_duration_seconds", 0.0)
            cooldown_duration = self.config.get("cooldown_seconds", 5.0) # default 5s cooldown
            
            if curr_state == "IDLE":
                if is_violating:
                    self._transition_to(camera_id, tid, timestamp, "PENDING")
                    state_info["violation_start_time"] = timestamp
                    
            elif curr_state == "PENDING":
                if is_violating:
                    elapsed = timestamp - state_info["violation_start_time"]
                    if elapsed >= min_duration:
                        self._transition_to(camera_id, tid, timestamp, "ACTIVE")
                        state_info["alert_fired"] = False # will fire now
                else:
                    self._transition_to(camera_id, tid, timestamp, "IDLE")
                    
            elif curr_state == "ACTIVE":
                if not is_violating:
                    if cooldown_duration > 0:
                        self._transition_to(camera_id, tid, timestamp, "COOLDOWN")
                        state_info["cooldown_start_time"] = timestamp
                    else:
                        self._transition_to(camera_id, tid, timestamp, "IDLE")
                else:
                    # If still violating and alert has not been fired yet (or we fire once)
                    if not state_info["alert_fired"]:
                        state_info["alert_fired"] = True
                        evt = self.build_event(camera_id, track, timestamp, context)
                        if evt:
                            events.append(evt)
                            
            elif curr_state == "COOLDOWN":
                # In cooldown, ignore new violations until cooldown completes
                elapsed_cooldown = timestamp - state_info["cooldown_start_time"]
                if elapsed_cooldown >= cooldown_duration:
                    self._transition_to(camera_id, tid, timestamp, "IDLE")

            elif curr_state == "RESET":
                # FIXED: Track was reset (e.g. after stream gap). Recover immediately to IDLE
                # so it can be re-evaluated on the next frame without staying stuck.
                self._transition_to(camera_id, tid, timestamp, "IDLE")
                    
        return events

    def _transition_to(self, camera_id: str, track_id: int, timestamp: float, new_state: str):
        cam_states = self.track_states.setdefault(camera_id, {})
        state_info = cam_states.setdefault(track_id, {
            "state": "IDLE",
            "state_entry_time": timestamp,
            "violation_start_time": 0.0,
            "cooldown_start_time": 0.0,
            "alert_fired": False
        })
        old_state = state_info["state"]
        if old_state != new_state:
            state_info["state"] = new_state
            state_info["state_entry_time"] = timestamp
            self.record_transition(camera_id, track_id, timestamp, new_state)

    def check_violation_condition(self, camera_id: str, track: dict, timestamp: float, context: dict) -> bool:
        raise NotImplementedError

    def build_event(self, camera_id: str, track: dict, timestamp: float, context: dict) -> dict:
        raise NotImplementedError

    def get_violation_duration(self, camera_id: str, track_id: int, timestamp: float) -> float:
        cam_states = self.track_states.get(camera_id, {})
        if track_id in cam_states:
            state_info = cam_states[track_id]
            if state_info["state"] in ["PENDING", "ACTIVE"]:
                return timestamp - state_info["violation_start_time"]
        return 0.0

    def is_violating(self, camera_id: str, track_id: int) -> bool:
        cam_states = self.track_states.get(camera_id, {})
        if track_id in cam_states:
            return cam_states[track_id]["state"] in ["PENDING", "ACTIVE"]
        return False

    def reset_camera(self, camera_id: str):
        if camera_id in self.track_states:
            for tid in list(self.track_states[camera_id].keys()):
                self._transition_to(camera_id, tid, time.time(), "RESET")
            self.track_states.pop(camera_id, None)

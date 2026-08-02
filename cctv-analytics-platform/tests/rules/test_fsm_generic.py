import time
import pytest
from core.rules.state_machine import BaseRuleStateMachine

class MockRuleStateMachine(BaseRuleStateMachine):
    def __init__(self, rule_id, rule_cfg):
        super().__init__(rule_id, rule_cfg)
        self.should_violate = False

    def check_violation_condition(self, camera_id: str, track: dict, timestamp: float, context: dict) -> bool:
        return self.should_violate

    def build_event(self, camera_id: str, track: dict, timestamp: float, context: dict) -> dict:
        return {
            "event_type": "MOCK_ALERT",
            "track_id": track["track_id"],
            "description": "Mock alert triggered"
        }

def test_fsm_transitions_and_debounce():
    # Setup plugin with 3.0s min_duration_seconds and 5.0s cooldown_seconds
    cfg = {
        "enabled": True,
        "min_duration_seconds": 3.0,
        "cooldown_seconds": 5.0
    }
    plugin = MockRuleStateMachine("mock_rule", cfg)
    camera_id = "cam_test"
    track = {"track_id": 42}
    history = {42: True}
    context = {}

    # Initial state (t = 0.0, no violation)
    events = plugin.evaluate(camera_id, 0.0, [track], history, context)
    print(f"t=0.0: state={plugin.track_states[camera_id][42]['state']}, config={plugin.config}, start={plugin.track_states[camera_id][42]['violation_start_time']}")
    assert events == []
    assert plugin.track_states[camera_id][42]["state"] == "IDLE"

    # Start violation (t = 1.0, should transition to PENDING)
    plugin.should_violate = True
    events = plugin.evaluate(camera_id, 1.0, [track], history, context)
    print(f"t=1.0: state={plugin.track_states[camera_id][42]['state']}, start={plugin.track_states[camera_id][42]['violation_start_time']}")
    assert events == []
    assert plugin.track_states[camera_id][42]["state"] == "PENDING"
    assert plugin.track_states[camera_id][42]["violation_start_time"] == 1.0

    # Still violating (t = 3.0, elapsed = 2.0s < 3.0s, should remain PENDING)
    events = plugin.evaluate(camera_id, 3.0, [track], history, context)
    print(f"t=3.0: state={plugin.track_states[camera_id][42]['state']}, start={plugin.track_states[camera_id][42]['violation_start_time']}")
    assert events == []
    assert plugin.track_states[camera_id][42]["state"] == "PENDING"

    # Dwell time met (t = 4.1, elapsed = 3.1s >= 3.0s, should transition to ACTIVE)
    events = plugin.evaluate(camera_id, 4.1, [track], history, context)
    print(f"t=4.1: state={plugin.track_states[camera_id][42]['state']}, start={plugin.track_states[camera_id][42]['violation_start_time']}")
    assert events == []
    assert plugin.track_states[camera_id][42]["state"] == "ACTIVE"
    assert plugin.track_states[camera_id][42]["alert_fired"] is False

    # Next frame evaluation while ACTIVE fires the alert (t = 4.2)
    events = plugin.evaluate(camera_id, 4.2, [track], history, context)
    assert len(events) == 1
    assert events[0]["event_type"] == "MOCK_ALERT"
    assert plugin.track_states[camera_id][42]["state"] == "ACTIVE"
    assert plugin.track_states[camera_id][42]["alert_fired"] is True

    # Still violating in ACTIVE state (t = 5.0, should not fire alert again)
    events = plugin.evaluate(camera_id, 5.0, [track], history, context)
    assert events == []
    assert plugin.track_states[camera_id][42]["state"] == "ACTIVE"

    # Violation ceases (t = 6.0, should transition to COOLDOWN)
    plugin.should_violate = False
    events = plugin.evaluate(camera_id, 6.0, [track], history, context)
    assert events == []
    assert plugin.track_states[camera_id][42]["state"] == "COOLDOWN"
    assert plugin.track_states[camera_id][42]["cooldown_start_time"] == 6.0

    # Violation occurs during COOLDOWN (t = 8.0, elapsed = 2.0s < 5.0s, should ignore and remain COOLDOWN)
    plugin.should_violate = True
    events = plugin.evaluate(camera_id, 8.0, [track], history, context)
    assert events == []
    assert plugin.track_states[camera_id][42]["state"] == "COOLDOWN"

    # Cooldown completes (t = 11.1, elapsed = 5.1s >= 5.0s, transitions back to IDLE)
    events = plugin.evaluate(camera_id, 11.1, [track], history, context)
    assert events == []
    assert plugin.track_states[camera_id][42]["state"] == "IDLE"

    # Next frame evaluation while should_violate is True transitions to PENDING (t = 11.2)
    events = plugin.evaluate(camera_id, 11.2, [track], history, context)
    assert events == []
    assert plugin.track_states[camera_id][42]["state"] == "PENDING"

def test_fsm_reset_on_lost_track():
    plugin = MockRuleStateMachine("mock_rule", {"enabled": True})
    camera_id = "cam_test"
    track = {"track_id": 100}
    history = {100: True}
    context = {}

    # Initialize track in IDLE
    plugin.evaluate(camera_id, 0.0, [track], history, context)
    assert plugin.track_states[camera_id][100]["state"] == "IDLE"

    # Evaluate with empty tracks and empty history (track is lost)
    events = plugin.evaluate(camera_id, 1.0, [], {}, context)
    assert events == []
    assert 100 not in plugin.track_states[camera_id], "Stale track state should be cleaned up"

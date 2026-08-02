import time
import pytest
from core.rules.plugins.zone_entry import ZoneEntryPlugin

def test_zone_entry_and_grace_period_hysteresis(safety_zone, mock_car_track):
    # Rule configuration: min duration = 1.0s, safety_zone
    cfg = {
        "enabled": True,
        "min_duration_seconds": 1.0,
        "zone_id": "safety_zone"
    }
    
    plugin = ZoneEntryPlugin("vehicle_intrusion", cfg)
    camera_id = "test_camera"
    
    # Bottom center at (150, 190) -> inside safety_zone [[100, 100], [200, 100], [200, 200], [100, 200]]
    car_track = mock_car_track(track_id=3, x1=120, y1=120, x2=180, y2=190)
    
    # Context setup
    context = {
        "zones": {
            camera_id: [safety_zone]
        },
        "tracks": [car_track]
    }
    
    history = {3: True}

    # 1. t = 0.0 sec (State transitions from IDLE to PENDING)
    events = plugin.evaluate(camera_id, 0.0, [car_track], history, context)
    assert len(events) == 0
    assert plugin.track_states[camera_id][3]["state"] == "PENDING"

    # 2. t = 1.2 sec (Duration = 1.2 sec >= 1.0s. State transitions to ACTIVE)
    events = plugin.evaluate(camera_id, 1.2, [car_track], history, context)
    assert len(events) == 0
    assert plugin.track_states[camera_id][3]["state"] == "ACTIVE"

    # 3. Next frame (t = 1.3 sec) fires the alert while in ACTIVE state
    events = plugin.evaluate(camera_id, 1.3, [car_track], history, context)
    assert len(events) == 1
    assert events[0]["event_type"] == "ZONE_ENTRY"
    assert events[0]["track_id"] == 3
    assert plugin.track_states[camera_id][3]["state"] == "ACTIVE"

    # Move car track outside safety_zone (e.g. bottom center at (50, 50) -> outside)
    car_track_outside = mock_car_track(track_id=3, x1=20, y1=20, x2=80, y2=50)
    context_outside = {
        "zones": {
            camera_id: [safety_zone]
        },
        "tracks": [car_track_outside]
    }

    # 3. t = 2.0 sec (Exits zone. Grace period 1.5s starts. Since elapsed exit = 0.0s <= 1.5s, FSM remains ACTIVE)
    events = plugin.evaluate(camera_id, 2.0, [car_track_outside], history, context_outside)
    assert len(events) == 0
    assert plugin.track_states[camera_id][3]["state"] == "ACTIVE"
    assert plugin.out_of_zone_timers[(camera_id, 3, "safety_zone")] == 2.0

    # 4. t = 3.0 sec (Elapsed exit = 1.0s <= 1.5s, FSM remains ACTIVE)
    events = plugin.evaluate(camera_id, 3.0, [car_track_outside], history, context_outside)
    assert len(events) == 0
    assert plugin.track_states[camera_id][3]["state"] == "ACTIVE"

    # 5. t = 3.6 sec (Elapsed exit = 1.6s > 1.5s. Hysteresis grace period expires, transitions to COOLDOWN)
    events = plugin.evaluate(camera_id, 3.6, [car_track_outside], history, context_outside)
    assert len(events) == 0
    assert plugin.track_states[camera_id][3]["state"] == "COOLDOWN"
    assert (camera_id, 3, "safety_zone") not in plugin.out_of_zone_timers

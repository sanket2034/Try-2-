import time
import pytest
from core.rules.plugins.no_helmet import NoHelmetPlugin

def test_no_helmet_violation_example(danger_zone, mock_person_track):
    # Rule configuration
    cfg = {
        "enabled": True,
        "min_duration_seconds": 3.0,
        "zone_id": "danger_zone"
    }
    
    plugin = NoHelmetPlugin("no_helmet", cfg)
    camera_id = "test_camera"
    
    # Bbox: bottom center at (30, 90) which is inside danger_zone [[0,0], [100,0], [100,100], [0,100]]
    person_track = mock_person_track(track_id=1, x1=10, y1=10, x2=50, y2=90)
    
    # Context setup: danger_zone defined, no helmets present
    context = {
        "zones": {
            camera_id: [danger_zone]
        },
        "tracks": [person_track]
    }
    
    history = {1: True}

    # Evaluate over 4.6 seconds: t = 0.0 -> 1.5 -> 4.5 -> 4.6
    
    # 1. t = 0.0 sec (State remains IDLE due to 1.5s grace period for no-helmet)
    events = plugin.evaluate(camera_id, 0.0, [person_track], history, context)
    assert len(events) == 0
    assert plugin.track_states[camera_id][1]["state"] == "IDLE"

    # 2. t = 1.5 sec (Grace period met, transitions to PENDING)
    events = plugin.evaluate(camera_id, 1.5, [person_track], history, context)
    assert len(events) == 0
    assert plugin.track_states[camera_id][1]["state"] == "PENDING"

    # 3. t = 4.5 sec (Duration = 3 sec >= min_duration 3.0s, State transitions to ACTIVE)
    events = plugin.evaluate(camera_id, 4.5, [person_track], history, context)
    assert len(events) == 0
    assert plugin.track_states[camera_id][1]["state"] == "ACTIVE"

    # 4. Next frame (t = 4.6 sec) fires the alert while in ACTIVE state
    events = plugin.evaluate(camera_id, 4.6, [person_track], history, context)
    assert len(events) == 1
    assert events[0]["event_type"] == "PPE_VIOLATION"
    assert events[0]["track_id"] == 1
    assert plugin.track_states[camera_id][1]["state"] == "ACTIVE"

def test_no_helmet_compliant_wearer(danger_zone, mock_person_track, mock_helmet_track):
    cfg = {
        "enabled": True,
        "min_duration_seconds": 3.0,
        "zone_id": "danger_zone"
    }
    
    plugin = NoHelmetPlugin("no_helmet", cfg)
    camera_id = "test_camera"
    
    # Bottom center at (30, 90) -> inside danger_zone
    person_track = mock_person_track(track_id=1, x1=10, y1=10, x2=50, y2=90)
    # Helmet overlapping head box (10 to 10 + 80*0.35 = 38)
    helmet_track = mock_helmet_track(track_id=2, x1=15, y1=8, x2=45, y2=30)
    
    # Context setup: danger_zone and overlapping helmet track
    context = {
        "zones": {
            camera_id: [danger_zone]
        },
        "tracks": [person_track, helmet_track]
    }
    
    history = {1: True, 2: True}

    # Evaluate over 4 seconds: t = 0.0 -> 2.0 -> 4.0
    for t in [0.0, 2.0, 4.0]:
        events = plugin.evaluate(camera_id, t, [person_track], history, context)
        assert len(events) == 0
        # Should not transition to ACTIVE because wearer is wearing a helmet
        assert plugin.track_states[camera_id][1]["state"] != "ACTIVE"

"""
New tests covering gaps found in June 24-25 audit:
- ZoneEntryPlugin class filter (target_classes)
- FSM RESET -> IDLE recovery
- Non-vehicle suppression in vehicle_intrusion
- Confidence engine threshold gating

Run with: pytest tests/rules/test_audit_fixes.py -v
"""
import pytest
from core.rules.plugins.zone_entry import ZoneEntryPlugin
from core.rules.state_machine import BaseRuleStateMachine
from core.rules.confidence import EventConfidenceEngine


# ─── Helpers ───────────────────────────────────────────────────────────────

def _make_track(track_id, x1, y1, x2, y2, class_name, conf=0.85):
    return {
        "track_id": track_id,
        "bbox": {
            "x1": float(x1), "y1": float(y1),
            "x2": float(x2), "y2": float(y2),
            "confidence": conf,
            "class_id": 0,
            "class_name": class_name
        }
    }

SAFETY_ZONE = {
    "id": "safety_zone",
    "polygon": [[100, 100], [200, 100], [200, 200], [100, 200]]
}


# ─── C1: ZoneEntryPlugin class filter tests ────────────────────────────────

class TestClassFilter:
    """Verify target_classes filter correctly gates ZoneEntryPlugin."""

    def _make_plugin(self, target_classes):
        cfg = {
            "enabled": True,
            "min_duration_seconds": 0.0,
            "zone_id": "safety_zone",
            "target_classes": target_classes
        }
        return ZoneEntryPlugin("vehicle_intrusion", cfg)

    def _context(self):
        return {
            "zones": {"cam": [SAFETY_ZONE]},
            "tracks": []
        }

    def test_car_allowed_when_in_target_classes(self):
        """Car inside zone fires event when car is in target_classes."""
        plugin = self._make_plugin(["car", "truck"])
        car = _make_track(1, 120, 120, 180, 190, "car")  # bottom_center (150,190) inside zone

        history = {1: {"first_seen": 0.0, "last_seen": 0.5}}
        ctx = self._context()
        ctx["tracks"] = [car]

        # t=0: IDLE→PENDING
        plugin.evaluate("cam", 0.0, [car], history, ctx)
        # t=0.1: PENDING→ACTIVE (min_duration=0.0, so elapsed 0.1>=0.0)
        plugin.evaluate("cam", 0.1, [car], history, ctx)
        # t=0.2: ACTIVE fires event
        events = plugin.evaluate("cam", 0.2, [car], history, ctx)
        assert any(e["event_type"] == "ZONE_ENTRY" for e in events), \
            "Car in target_classes inside zone must fire ZONE_ENTRY"

    def test_person_blocked_when_not_in_target_classes(self):
        """Person inside zone must NOT fire vehicle_intrusion event."""
        plugin = self._make_plugin(["car", "truck"])
        person = _make_track(2, 120, 120, 180, 190, "person")

        history = {2: {"first_seen": 0.0, "last_seen": 5.0}}
        ctx = self._context()
        ctx["tracks"] = [person]

        for t in [0.0, 1.0, 5.0, 10.0]:
            events = plugin.evaluate("cam", t, [person], history, ctx)
            assert events == [], \
                f"Person must NOT trigger vehicle_intrusion at t={t}"

    def test_unknown_class_blocked(self):
        """Object with class 'unknown' must be blocked by any non-empty target_classes."""
        plugin = self._make_plugin(["car"])
        unknown = _make_track(3, 120, 120, 180, 190, "unknown")
        history = {3: {"first_seen": 0.0, "last_seen": 5.0}}
        ctx = self._context()
        ctx["tracks"] = [unknown]
        for t in [0.0, 2.0, 5.0]:
            assert plugin.evaluate("cam", t, [unknown], history, ctx) == []

    def test_empty_target_classes_allows_all(self):
        """Empty target_classes = no filter = any class can trigger."""
        plugin = self._make_plugin([])  # no filter
        person = _make_track(4, 120, 120, 180, 190, "person")
        history = {4: {"first_seen": 0.0, "last_seen": 0.5}}
        ctx = self._context()
        ctx["tracks"] = [person]

        plugin.evaluate("cam", 0.0, [person], history, ctx)  # IDLE→PENDING
        plugin.evaluate("cam", 0.1, [person], history, ctx)  # →ACTIVE
        events = plugin.evaluate("cam", 0.2, [person], history, ctx)
        # With no filter, person fires the event
        assert any(e["event_type"] == "ZONE_ENTRY" for e in events), \
            "Empty target_classes must allow any class to trigger zone entry"


# ─── C2: FSM RESET → IDLE recovery ────────────────────────────────────────

class MockFSM(BaseRuleStateMachine):
    def __init__(self, cfg, should_violate=False):
        super().__init__("mock", cfg)
        self.should_violate = should_violate

    def check_violation_condition(self, camera_id, track, timestamp, context):
        return self.should_violate

    def build_event(self, camera_id, track, timestamp, context):
        return {"event_type": "MOCK", "track_id": track["track_id"]}


class TestFSMResetRecovery:
    def test_reset_state_recovers_to_idle(self):
        """A track stuck in RESET must auto-recover to IDLE on next evaluate."""
        plugin = MockFSM({"min_duration_seconds": 1.0})
        cam = "cam_reset"
        track = {"track_id": 99}
        history = {99: True}

        # Initialize to IDLE
        plugin.evaluate(cam, 0.0, [track], history, {})
        assert plugin.track_states[cam][99]["state"] == "IDLE"

        # Manually force RESET state (simulating what engine does on track loss)
        plugin._transition_to(cam, 99, 1.0, "RESET")
        assert plugin.track_states[cam][99]["state"] == "RESET"

        # On next evaluate(), RESET should recover to IDLE
        plugin.should_violate = False
        plugin.evaluate(cam, 1.1, [track], history, {})
        assert plugin.track_states[cam][99]["state"] == "IDLE", \
            "Track in RESET must recover to IDLE on next frame"

    def test_reset_then_violation_detected(self):
        """After RESET→IDLE recovery, new violations are detected normally."""
        plugin = MockFSM({"min_duration_seconds": 0.5})
        cam = "cam_reset2"
        track = {"track_id": 77}
        history = {77: True}

        # Force reset
        plugin._transition_to(cam, 77, 0.0, "RESET")

        # Recover RESET→IDLE with no violation
        plugin.should_violate = False
        plugin.evaluate(cam, 0.1, [track], history, {})
        assert plugin.track_states[cam][77]["state"] == "IDLE"

        # Now violation starts
        plugin.should_violate = True
        plugin.evaluate(cam, 0.2, [track], history, {})
        assert plugin.track_states[cam][77]["state"] == "PENDING"

        # After min_duration
        plugin.evaluate(cam, 0.8, [track], history, {})
        assert plugin.track_states[cam][77]["state"] == "ACTIVE"


# ─── C3: Confidence Engine Tests ──────────────────────────────────────────

class TestConfidenceEngine:
    def _make_engine(self, threshold=50.0):
        cfg = {
            "threshold": threshold,
            "weights": {
                "track_stability": 0.15,
                "detection_confidence": 0.25,
                "zone_confidence": 0.20,
                "duration_confidence": 0.20,
                "history_confidence": 0.20
            }
        }
        return EventConfidenceEngine(cfg)

    def test_weights_sum_to_one_after_normalization(self):
        """Normalized weights must sum to exactly 1.0."""
        engine = self._make_engine()
        total = engine.w_stability + engine.w_detection + engine.w_zone + \
                engine.w_duration + engine.w_history
        assert abs(total - 1.0) < 1e-6, f"Weights sum to {total}, expected 1.0"

    def test_missing_track_returns_0_confidence(self):
        """When track history is missing, confidence defaults to 0.0 (fallback fix)."""
        engine = self._make_engine()
        result = engine.calculate_confidence(
            camera_id="cam", track_id=999, timestamp=5.0,
            event_type="TEST", metadata={},
            cam_history={},  # empty history
            context={}, plugin=None
        )
        assert result["event_confidence"] == 0.0

    def test_new_track_low_stability(self):
        """A brand-new track (0.1s old) must have low track_stability component."""
        engine = self._make_engine()
        history = {
            1: {
                "first_seen": 4.9,
                "last_seen": 5.0,
                "positions": [],
                "confidences": [0.9],
                "metadata": {"bbox": {"x1": 10, "y1": 10, "x2": 50, "y2": 50,
                                      "confidence": 0.9}}
            }
        }
        result = engine.calculate_confidence(
            camera_id="cam", track_id=1, timestamp=5.0,
            event_type="TEST", metadata={},
            cam_history=history, context={}, plugin=None
        )
        # active_duration = 0.1s → stability = min(1.0, 0.1/5.0) * 100 = 2.0
        assert result["components"]["track_stability"] < 10.0

    def test_threshold_gating(self):
        """Confidence below threshold must be flagged (caller should suppress event)."""
        engine = self._make_engine(threshold=80.0)
        history = {
            2: {
                "first_seen": 4.5,
                "last_seen": 5.0,
                "confidences": [0.5],
                "positions": [],
                "metadata": {"bbox": {"x1": 10, "y1": 10, "x2": 50, "y2": 50,
                                      "confidence": 0.5}}
            }
        }
        result = engine.calculate_confidence(
            camera_id="cam", track_id=2, timestamp=5.0,
            event_type="TEST", metadata={},
            cam_history=history, context={}, plugin=None
        )
        assert result["event_confidence"] < 80.0, \
            "Short-lived, low-confidence track should score below 80 threshold"

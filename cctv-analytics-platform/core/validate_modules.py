import os
import sys
from unittest.mock import MagicMock

# Mock the heavy ultralytics library
mock_ultralytics = MagicMock()
mock_yolo = MagicMock()
mock_ultralytics.YOLO = MagicMock(return_value=mock_yolo)
sys.modules['ultralytics'] = mock_ultralytics

# Add root paths
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

# Set ACTIVE_VERTICAL to construction
os.environ["ACTIVE_VERTICAL"] = "construction"

from core.config import load_vertical_config, load_vertical_rules, load_vertical_zones
from core.models.manager import LazyModelManager
from core.rules.engine import RuleEngine

def test_configs():
    print("--- Testing Configuration Loader ---")
    cfg = load_vertical_config()
    print("Vertical Config:", cfg)
    assert cfg["vertical"] == "construction"
    
    rules = load_vertical_rules()
    print("Vertical Rules:", rules)
    assert "no_helmet" in rules["rules"]
    
    zones = load_vertical_zones()
    print("Vertical Zones:", zones)
    assert len(zones["zones"]) > 0
    print("[PASS] Configuration Loader Verified!")

def test_model_manager():
    print("\n--- Testing Lazy Model Manager ---")
    manager = LazyModelManager()
    print("Enabled models config:", manager.enabled_models_cfg)
    assert "yolov8n" in manager.enabled_models_cfg
    assert "yolov8n_ppe" in manager.enabled_models_cfg
    
    from core.models.registry import MODEL_REGISTRY
    print("Model Registry yolov8n classes:", MODEL_REGISTRY["yolov8n"]["classes"])
    print("[PASS] Lazy Model Manager Verified!")

def test_rule_engine():
    print("\n--- Testing Rule Engine Plugin Orchestrator ---")
    engine = RuleEngine()
    print("Active rule plugins loaded:", [p.rule_id for p in engine.active_plugins])
    plugin_ids = {p.rule_id for p in engine.active_plugins}
    assert "no_helmet" in plugin_ids
    assert "vehicle_intrusion" in plugin_ids
    
    # Run evaluation with mock tracks
    # Mock person wearing helmet inside danger_zone (which is [200,400] to [1080,700])
    mock_tracks = [
        {
            "track_id": 1,
            "bbox": {"x1": 250, "y1": 450, "x2": 350, "y2": 650, "confidence": 0.85, "class_id": 0, "class_name": "person"},
            "velocity_x": 0.0,
            "velocity_y": 0.0
        },
        {
            "track_id": 2,
            "bbox": {"x1": 270, "y1": 430, "x2": 330, "y2": 480, "confidence": 0.90, "class_id": 1, "class_name": "helmet"},
            "velocity_x": 0.0,
            "velocity_y": 0.0
        }
    ]
    
    events = engine.evaluate("test_camera", 1000.0, mock_tracks)
    print("Generated events (wearing helmet):", events)
    event_types = {e["event_type"] for e in events}
    # Since person is wearing helmet, they entered danger_zone (ZONE_ENTRY event)
    # And they entered safety_zone too (which covers [100,200] to [600,500])
    # The person bbox bottom-center is (300, 650), which is inside danger_zone but not safety_zone (y2 is 650, safety_zone y goes up to 500)
    assert "ZONE_ENTRY" in event_types
    print("[PASS] Rule Engine Evaluation Verified!")

if __name__ == "__main__":
    try:
        test_configs()
        test_model_manager()
        test_rule_engine()
        print("\nALL MODULAR MODULES VERIFIED SUCCESSFULLY!")
    except Exception as e:
        print(f"\n[FAIL] Verification failed: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

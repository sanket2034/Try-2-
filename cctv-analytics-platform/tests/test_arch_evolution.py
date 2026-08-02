import os, sys, warnings
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
os.environ.setdefault("HARDWARE_PROFILE", "desktop")
os.environ.setdefault("DEPLOYMENT_ENV", "development")
os.environ.setdefault("ACTIVE_VERTICAL", "construction")
os.environ["FORCE_CPU"] = "1"

def test_phase5_rule_plugin_sdk():
    from core.rules.base import BaseRulePlugin
    assert hasattr(BaseRulePlugin, "initialize")
    assert hasattr(BaseRulePlugin, "cleanup")
    assert hasattr(BaseRulePlugin, "emit_event")

def test_phase5_plugin_registry():
    from core.rules.registry import RULE_PLUGINS, discover_plugins
    assert len(RULE_PLUGINS) >= 9
    assert discover_plugins("/nonexistent") == 0

def test_phase1_mock_video_source():
    from core.ingestion.base import VideoSourceFactory
    src = VideoSourceFactory.create("mock")
    assert src.connect("any")
    ok, frame = src.read_frame()
    assert ok and frame is not None and len(frame.image_bytes) > 0
    assert src.get_metadata()["backend"] == "mock"
    src.release(); assert src.reconnect()

def test_phase1_factory_rejects_unknown():
    from core.ingestion.base import VideoSourceFactory
    import pytest
    with pytest.raises(ValueError):
        VideoSourceFactory.create("nonexistent_xyz")

def test_phase2_bytetrack_factory():
    from core.tracking.base import TrackerFactory
    from core.tracking.bytetrack_adapter import ByteTrackAdapter
    bt = TrackerFactory.create("bytetrack", config={})
    assert isinstance(bt, ByteTrackAdapter)
    assert isinstance(bt.update([], frame_id=1, timestamp=1.0), list)
    bt.reset(); bt.cleanup()

def test_phase2_nvdcf_skeleton():
    from core.tracking.nvdcf_adapter import NvDCFTracker
    from core.tracking.base import TrackerFactory
    nvdcf = TrackerFactory.create("nvdcf", config={})
    assert isinstance(nvdcf, NvDCFTracker)
    assert nvdcf.update([]) == []

def test_phase2_factory_rejects_unknown():
    from core.tracking.base import TrackerFactory
    import pytest
    with pytest.raises(ValueError):
        TrackerFactory.create("unknown_xyz")

def test_phase6_event_sdk_ppe():
    from shared.schemas.events import PPEEvent
    evt = PPEEvent(camera_id="c", track_id=1, timestamp=1.0, description="No helmet")
    d = evt.to_dict()
    assert d["event_type"] == "ppe_violation" and d["severity"] == "critical"
    assert "event_id" in d

def test_phase6_event_sdk_fire():
    from shared.schemas.events import FireEvent
    d = FireEvent(camera_id="c", track_id=2, timestamp=2.0, description="Fire!").to_dict()
    assert d["event_type"] == "fire_detected"

def test_phase6_event_sdk_vehicle():
    from shared.schemas.events import VehicleEvent
    d = VehicleEvent(camera_id="c", track_id=3, timestamp=3.0, description="Intrusion", vehicle_class="forklift").to_dict()
    assert d["metadata"]["vehicle_class"] == "forklift"

def test_phase8_hardware_config():
    from core.config import load_hardware_config
    hw = load_hardware_config()
    assert "hardware" in hw
    assert hw["hardware"]["trt_precision"] in ("fp32", "fp16", "int8")

def test_phase8_deployment_config():
    from core.config import load_deployment_config
    dep = load_deployment_config()
    assert "storage" in dep and "snapshots" in dep["storage"]

def test_phase3_metadata_packet():
    from shared.schemas.messages import MetadataPacket
    pkt = MetadataPacket(camera_id="c", frame_id=1, timestamp=1.0, width=1920, height=1080)
    assert pkt.backend == "opencv"

def test_phase3_deprecation_warning():
    from shared.schemas.messages import FrameMessage
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        FrameMessage(camera_id="c", frame_id=1, timestamp=1.0, width=640, height=480, image_bytes=b"x")
        dw = [x for x in w if issubclass(x.category, DeprecationWarning)]
        assert len(dw) == 1

def test_phase7_dev_all_severities():
    from shared.utils.storage_policy import StoragePolicy
    p = StoragePolicy({"storage": {"snapshots": {"enabled": True, "all_severities": True, "rate_limit": {"cooldown_seconds": 0}}}})
    for s in ("info", "warning", "critical"):
        assert p.should_save_snapshot({"event_type": "t", "camera_id": "c", "severity": s})

def test_phase7_production_suppresses_info():
    from shared.utils.storage_policy import StoragePolicy
    p = StoragePolicy({"storage": {"snapshots": {"enabled": True, "all_severities": False,
        "severity_policy": {"critical": True, "warning": True, "info": False},
        "rate_limit": {"cooldown_seconds": 60}}}})
    assert not p.should_save_snapshot({"event_type": "x", "camera_id": "c", "severity": "info"})
    assert p.should_save_snapshot({"event_type": "a", "camera_id": "c", "severity": "critical"})

def test_phase7_rate_limits():
    from shared.utils.storage_policy import StoragePolicy
    p = StoragePolicy({"storage": {"snapshots": {"enabled": True, "all_severities": False,
        "severity_policy": {"critical": True, "warning": True, "info": False},
        "rate_limit": {"cooldown_seconds": 60}}}})
    ev = {"event_type": "ppe_violation", "camera_id": "cam99", "severity": "critical"}
    assert p.should_save_snapshot(ev)
    assert not p.should_save_snapshot(ev)

def test_phase9_hardware_context():
    from core.hardware.context import HardwareContext
    ctx = HardwareContext({"trt_precision": "fp32", "half_precision": False, "inference_imgsz": 640})
    assert ctx.get_device() == "cpu" and not ctx.supports_half()
    assert ctx.get_precision() == "fp32" and ctx.get_inference_imgsz() == 640

def test_phase10_gstreamer_skeleton():
    from core.ingestion.gstreamer_source import GStreamerSource
    gs = GStreamerSource()
    assert gs.connect("rtsp://x") is False
    ok, frame = gs.read_frame()
    assert not ok and frame is None
    assert gs.get_metadata()["backend"] == "gstreamer"

def test_phase10_deepstream_skeleton():
    from core.ingestion.deepstream_source import DeepStreamSource
    ds = DeepStreamSource()
    assert ds.connect("rtsp://x") is False
    ok, fr = ds.read_frame()
    assert not ok and ds.get_metadata()["backend"] == "deepstream"

def test_phase10_factory_registration():
    from core.ingestion.base import VideoSourceFactory
    from core.ingestion.gstreamer_source import GStreamerSource
    VideoSourceFactory.register("gstreamer", GStreamerSource)
    assert isinstance(VideoSourceFactory.create("gstreamer"), GStreamerSource)

def test_phase4_vertical_configs():
    import yaml
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    for v in ["manufacturing", "warehouse", "jewellery", "public_space"]:
        cfg = yaml.safe_load(open(os.path.join(root, "verticals", v, "configs", "config.yaml")))
        assert "trt_precision" in cfg and "models" in cfg

def test_phase4_hardware_configs():
    import yaml
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    for p in ["nano", "orin", "desktop"]:
        cfg = yaml.safe_load(open(os.path.join(root, "hardware", f"{p}.yaml")))
        assert "hardware" in cfg and cfg["hardware"]["trt_precision"] in ("fp32","fp16","int8")

def test_phase4_deployment_configs():
    import yaml
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    for e in ["development", "qa", "production"]:
        cfg = yaml.safe_load(open(os.path.join(root, "deployment", f"{e}.yaml")))
        assert "storage" in cfg and "snapshots" in cfg["storage"]
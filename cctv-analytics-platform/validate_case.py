import cv2
import json
import os
import sys
import time
import csv
import numpy as np

# Mock the heavy ultralytics library if it complains, but here we actually want to run it.
# Add workspace root to python path to resolve modules
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__))))

from core.models.manager import LazyModelManager
from services.tracking.src.tracker import MultiCameraTracker
from core.rules.engine import RuleEngine

def calculate_overlap(start1, end1, start2, end2):
    # Check if two temporal segments overlap
    return max(start1, start2) <= min(end1, end2)

def evaluate_case(case_dir, detector, tracker_instance, engine_instance):
    video_path = os.path.join(case_dir, "video.mp4")
    expected_path = os.path.join(case_dir, "expected_events.json")
    
    if not os.path.exists(video_path) or not os.path.exists(expected_path):
        print(f"Skipping {case_dir} (missing video or expected events)")
        return None

    with open(expected_path, "r") as f:
        expected_events = json.load(f)

    # Re-initialize camera state for fresh tracking on new video
    tracker_instance.reset_camera("test_camera")
    engine_instance.reset_camera("test_camera")

    cap = cv2.VideoCapture(video_path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps == 0 or fps is None or np.isnan(fps):
        fps = 25.0
        
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    
    frame_count = 0
    total_time = 0.0
    
    # Track active violations: rule_type -> track_id -> { "start": float, "last_seen": float }
    active_violations = {}
    actual_events = []
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
            
        timestamp = frame_count / fps
        frame_count += 1
        
        if frame_count % 10 == 0:
            print(f"  ... processing frame {frame_count} ({timestamp:.1f}s)", flush=True)
            
        # Profile pipeline latency
        start_t = time.time()
        
        # 1. YOLO Inference
        raw_dets = detector.detect(frame, camera_id="test_camera", frame_id=frame_count)
        
        # 2. ByteTrack Tracking
        det_payloads = []
        for d in raw_dets:
            det_payloads.append({
                "x1": d["x1"],
                "y1": d["y1"],
                "x2": d["x2"],
                "y2": d["y2"],
                "confidence": d["confidence"],
                "class_name": d["class_name"]
            })
            
        tracked_outputs = tracker_instance.update(
            camera_id="test_camera",
            detections=det_payloads,
            frame_id=frame_count,
            timestamp=timestamp,
            img_width=width,
            img_height=height
        )
        
        # 3. Rule Engine
        events_fired = engine_instance.evaluate("test_camera", timestamp, tracked_outputs)
        
        total_time += (time.time() - start_t)
        
        # Process active tracks and close finished violations
        frame_track_ids = {t["track_id"] for t in tracked_outputs}
        
        for rule_type in list(active_violations.keys()):
            for tid in list(active_violations[rule_type].keys()):
                if tid not in frame_track_ids:
                    # Target lost -> close event
                    v = active_violations[rule_type].pop(tid)
                    actual_events.append({
                        "type": rule_type,
                        "start": v["start"],
                        "end": v["last_seen"]
                    })
            if not active_violations[rule_type]:
                del active_violations[rule_type]

        # Process new events fired in this frame
        for evt in events_fired:
            rule_type = None
            if evt["event_type"] == "PPE_VIOLATION":
                rule_type = "no_helmet"
            elif evt["event_type"] == "ZONE_ENTRY" and evt["metadata"].get("zone_id") == "safety_zone":
                rule_type = "vehicle_intrusion"
                
            if rule_type:
                tid = evt["track_id"]
                if rule_type not in active_violations:
                    active_violations[rule_type] = {}
                if tid not in active_violations[rule_type]:
                    active_violations[rule_type][tid] = {
                        "start": timestamp,
                        "last_seen": timestamp
                    }

        # Keep alive active tracks
        for rule_type in active_violations:
            for tid in active_violations[rule_type]:
                if tid in frame_track_ids:
                    active_violations[rule_type][tid]["last_seen"] = timestamp

    cap.release()

    # Close any remaining active violations at the end of the video
    end_timestamp = frame_count / fps
    for rule_type in active_violations:
        for tid, v in active_violations[rule_type].items():
            actual_events.append({
                "type": rule_type,
                "start": v["start"],
                "end": end_timestamp
            })

    # Compare Expected vs Actual
    rule_name = os.path.basename(os.path.dirname(case_dir))
    actual_events = [act for act in actual_events if act["type"] == rule_name]
    
    matched_expected = set()
    matched_actual = set()
    
    tp = 0
    fp = 0
    fn = 0
    
    for i, exp in enumerate(expected_events):
        matched = False
        for j, act in enumerate(actual_events):
            # FIXED: Guard 'j not in matched_actual' prevents one actual event from
            # matching multiple expected events, which would inflate TP counts.
            if j not in matched_actual and exp["type"] == act["type"] and calculate_overlap(exp["start"], exp["end"], act["start"], act["end"]):
                matched_expected.add(i)
                matched_actual.add(j)
                matched = True
                break  # One expected can only be matched by one actual
        if matched:
            tp += 1
        else:
            fn += 1
            
    fp = len(actual_events) - len(matched_actual)
    
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    avg_latency_ms = (total_time / frame_count) * 1000.0 if frame_count > 0 else 0.0

    print(f"\n--- Case Directory: {case_dir} ---")
    print(f"Expected events: {len(expected_events)}")
    print(f"Actual events:   {len(actual_events)}")
    print(f"TP = {tp}, FP = {fp}, FN = {fn}")
    print(f"Precision = {precision:.1%}, Recall = {recall:.1%}")
    print(f"Avg Latency/Frame = {avg_latency_ms:.1f}ms")
    
    return {
        "expected_count": len(expected_events),
        "actual_count": len(actual_events),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "avg_latency_ms": avg_latency_ms
    }

def main():
    print("Initializing components for validation runner...")
    detector = LazyModelManager()
    tracker = MultiCameraTracker()
    engine = RuleEngine()

    validation_root = "validation/construction"
    rules = ["no_helmet", "vehicle_intrusion"]
    
    aggregated_results = {}
    for r in rules:
        aggregated_results[r] = {
            "tp": 0, "fp": 0, "fn": 0, "latencies": []
        }

    for rule in rules:
        rule_dir = os.path.join(validation_root, rule)
        if not os.path.exists(rule_dir):
            continue
            
        for case_id in sorted(os.listdir(rule_dir)):
            case_path = os.path.join(rule_dir, case_id)
            if not os.path.isdir(case_path):
                continue
                
            res = evaluate_case(case_path, detector, tracker, engine)
            if res:
                aggregated_results[rule]["tp"] += res["tp"]
                aggregated_results[rule]["fp"] += res["fp"]
                aggregated_results[rule]["fn"] += res["fn"]
                aggregated_results[rule]["latencies"].append(res["avg_latency_ms"])

    # Output CSV Benchmark Report
    csv_file = "benchmark_results.csv"
    with open(csv_file, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Rule", "Precision", "Recall", "Latency", "False Positives", "False Negatives"])
        
        for rule, stats in aggregated_results.items():
            tp = stats["tp"]
            fp = stats["fp"]
            fn = stats["fn"]
            precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
            recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            avg_lat = sum(stats["latencies"]) / len(stats["latencies"]) if stats["latencies"] else 0.0
            
            writer.writerow([
                rule,
                f"{precision:.1%}",
                f"{recall:.1%}",
                f"{avg_lat:.1f}ms",
                fp,
                fn
            ])
            
            print(f"\n==========================================")
            print(f"BENCHMARK RESULTS FOR RULE: {rule}")
            print(f"==========================================")
            print(f"Precision: {precision:.1%}")
            print(f"Recall:    {recall:.1%}")
            print(f"Latency:   {avg_lat:.1f}ms")
            print(f"False Positives: {fp}")
            print(f"False Negatives: {fn}")
            
    print(f"\nSaved benchmark results to {csv_file}")

if __name__ == "__main__":
    main()

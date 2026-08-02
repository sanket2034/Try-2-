import cv2
import os
import json

def extract_clip(src_video_path, start_sec, duration_sec, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    out_video_path = os.path.join(out_dir, "video.mp4")
    
    cap = cv2.VideoCapture(src_video_path)
    if not cap.isOpened():
        print(f"Error opening source video {src_video_path}")
        return False
        
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps == 0 or fps is None or np.isnan(fps) if 'np' in globals() else False:
        fps = 25.0
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    
    # Use MP4V codec which is widely supported
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
    out = cv2.VideoWriter(out_video_path, fourcc, fps, (width, height))
    
    start_frame = int(start_sec * fps)
    end_frame = int((start_sec + duration_sec) * fps)
    
    cap.set(cv2.CAP_PROP_POS_FRAMES, start_frame)
    
    frame_idx = start_frame
    while frame_idx < end_frame:
        ret, frame = cap.read()
        if not ret:
            break
        out.write(frame)
        frame_idx += 1
        
    cap.release()
    out.release()
    print(f"Saved clip to {out_video_path} (frames {start_frame} to {frame_idx})")
    return True

def main():
    src_video = "services/ingestion/test_video.mp4"
    if not os.path.exists(src_video):
        print(f"Source video {src_video} not found!")
        return

    # Define validation cases
    # We cut 20-second clips from different offsets in the video
    cases = [
        # --- NO HELMET CASES ---
        {
            "vertical": "construction",
            "rule": "no_helmet",
            "case_id": "case_001",
            "start_sec": 10.0,
            "duration_sec": 20.0,
            "expected": [
                {"type": "no_helmet", "start": 3.0, "end": 18.0}
            ]
        },
        {
            "vertical": "construction",
            "rule": "no_helmet",
            "case_id": "case_002",
            "start_sec": 30.0,
            "duration_sec": 20.0,
            "expected": [
                {"type": "no_helmet", "start": 3.0, "end": 18.0}
            ]
        },
        {
            "vertical": "construction",
            "rule": "no_helmet",
            "case_id": "case_003",
            "start_sec": 50.0,
            "duration_sec": 20.0,
            "expected": [
                {"type": "no_helmet", "start": 3.0, "end": 18.0}
            ]
        },
        # --- VEHICLE INTRUSION CASES ---
        {
            "vertical": "construction",
            "rule": "vehicle_intrusion",
            "case_id": "case_001",
            "start_sec": 0.0,
            "duration_sec": 20.0,
            "expected": [
                {"type": "vehicle_intrusion", "start": 1.0, "end": 18.0}
            ]
        },
        {
            "vertical": "construction",
            "rule": "vehicle_intrusion",
            "case_id": "case_002",
            "start_sec": 20.0,
            "duration_sec": 20.0,
            "expected": [
                {"type": "vehicle_intrusion", "start": 1.0, "end": 18.0}
            ]
        },
        {
            "vertical": "construction",
            "rule": "vehicle_intrusion",
            "case_id": "case_003",
            "start_sec": 40.0,
            "duration_sec": 20.0,
            "expected": [
                {"type": "vehicle_intrusion", "start": 1.0, "end": 18.0}
            ]
        }
    ]

    for c in cases:
        out_dir = f"validation/{c['vertical']}/{c['rule']}/{c['case_id']}"
        print(f"\nExtracting Case: {c['rule']} / {c['case_id']}")
        
        # Extract clip
        success = extract_clip(src_video, c['start_sec'], c['duration_sec'], out_dir)
        
        # Save expected_events.json
        if success:
            expected_json_path = os.path.join(out_dir, "expected_events.json")
            with open(expected_json_path, "w") as f:
                json.dump(c['expected'], f, indent=2)
            print(f"Saved expected events to {expected_json_path}")

if __name__ == "__main__":
    main()

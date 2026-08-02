import cv2
import numpy as np
from ultralytics import YOLO

def main():
    model = YOLO("yolov8n.pt")
    
    cap = cv2.VideoCapture("/app/test_video.mp4")
    ret, img = cap.read()
    if not ret:
        print("Failed to read video")
        return

    print(f"Image shape: {img.shape}")

    res_640 = model(img, imgsz=640, conf=0.20, classes=[0], verbose=False)[0]
    boxes_640 = res_640.boxes.xyxy.cpu().numpy()
    print(f"640px found {len(boxes_640)} people. First box: {boxes_640[0] if len(boxes_640) else 'None'}")

    res_1280 = model(img, imgsz=1280, conf=0.20, classes=[0], verbose=False)[0]
    boxes_1280 = res_1280.boxes.xyxy.cpu().numpy()
    print(f"1280px found {len(boxes_1280)} people. First box: {boxes_1280[0] if len(boxes_1280) else 'None'}")

if __name__ == "__main__":
    main()

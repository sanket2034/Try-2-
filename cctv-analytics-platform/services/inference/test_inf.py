import os
import cv2
import numpy as np
from ultralytics import YOLO

def main():
    print("Loading YOLOv8n...")
    model = YOLO("yolov8n.pt")
    
    img = np.zeros((1440, 2560, 3), dtype=np.uint8)
    
    print("\n--- Running Inference at imgsz=640 ---")
    results_640 = model(img, imgsz=640, conf=0.10, verbose=False)
    print("Shape of original:", img.shape)
    print("Orig shape in results:", results_640[0].orig_shape)
    
    print("\n--- Running Inference at imgsz=1280 ---")
    results_1280 = model(img, imgsz=1280, conf=0.10, verbose=False)
    print("Shape of original:", img.shape)
    print("Orig shape in results:", results_1280[0].orig_shape)

if __name__ == "__main__":
    main()

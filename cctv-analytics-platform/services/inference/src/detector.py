import cv2
import numpy as np
import logging
from ultralytics import YOLO

logger = logging.getLogger("Detector")

class ObjectDetector:
    def __init__(self, model_name='yolov8n.pt', confidence_threshold=0.25):
        """
        Initializes the YOLOv8 object detector.
        Downloads the model weights if not present locally.
        """
        self.confidence_threshold = confidence_threshold
        logger.info(f"Loading YOLO model: {model_name}")
        self.model = YOLO(model_name)
        
        # Explicitly move to dedicated GPU if available
        try:
            self.model.to('cuda:0')
            logger.info("YOLO model successfully bound to dedicated GPU (cuda:0)")
        except Exception as e:
            logger.warning(f"Could not bind to dedicated GPU, falling back to auto/CPU: {e}")

        # Mapping for required object classes (COCO dataset IDs)
        # 0: person, 2: car, 3: motorcycle (mapped to motorbike), 5: bus, 7: truck
        self.target_classes = {
            0: 'person',
            2: 'car',
            3: 'motorbike',
            5: 'bus',
            7: 'truck'
        }
        self.target_class_ids = list(self.target_classes.keys())
        logger.info(f"YOLO model loaded successfully. Target classes: {list(self.target_classes.values())}")

    def decode_image(self, img_bytes: bytes) -> np.ndarray:
        """Decodes JPEG binary bytes back to an OpenCV numpy array"""
        try:
            nparr = np.frombuffer(img_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
            return img
        except Exception as e:
            logger.error(f"Failed to decode binary image: {e}")
            return None

    def detect(self, img_bytes: bytes) -> list:
        """
        Runs YOLOv8 object detection on a binary JPEG image.
        Returns a list of bounding boxes.
        """
        img = self.decode_image(img_bytes)
        if img is None:
            return []

        # Run inference (YOLO automatically uses GPU if CUDA is available in PyTorch)
        results = self.model(img, classes=self.target_class_ids, conf=self.confidence_threshold, imgsz=640, verbose=False, half=True)
        
        detections = []
        for r in results:
            boxes = r.boxes
            for box in boxes:
                # Extract coordinates and metrics
                x1, y1, x2, y2 = box.xyxy[0].tolist()
                conf = float(box.conf[0])
                cls_id = int(box.cls[0])
                
                # Validate against target classes just in case
                if cls_id in self.target_classes:
                    detections.append({
                        "x1": x1,
                        "y1": y1,
                        "x2": x2,
                        "y2": y2,
                        "confidence": conf,
                        "class_id": cls_id,
                        "class_name": self.target_classes[cls_id]
                    })
                    
        return detections

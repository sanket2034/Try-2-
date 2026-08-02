import io
import logging
import os
import torch
import time
import numpy as np
from PIL import Image
from ultralytics import YOLO
from core.config import load_vertical_config
from core.models.registry import MODEL_REGISTRY
from core.hardware.context import get_hardware_context
from shared.utils.profile_manager import profile_manager

logger = logging.getLogger("LazyModelManager")


class LazyModelManager:
    def __init__(self):
        self.config = load_vertical_config()
        self.enabled_models_cfg = self.config.get("models", {})
        self.loaded_models = {}
        # Phase 9: Use HardwareContext instead of direct CUDA calls
        self._hw = get_hardware_context()
        logger.info(f"LazyModelManager device: {self._hw.get_device()}, "
                    f"precision: {self._hw.get_precision()}, "
                    f"half: {self._hw.supports_half()}")
        # Enable cudnn benchmark when on CUDA for conv kernel auto-tuning
        if self._hw.is_cuda():
            torch.backends.cudnn.benchmark = True
            logger.info("CUDA detected. Enabled torch.backends.cudnn.benchmark.")
        self.camera_states = {}  # camera_id -> {"is_grayscale": bool, "cooldown_until": float}
        self.profile_manager = profile_manager
        logger.info(f"LazyModelManager initialized with models config: {self.enabled_models_cfg}")


    def _get_model(self, model_id: str) -> YOLO:
        if model_id not in self.loaded_models:
            if model_id not in MODEL_REGISTRY:
                logger.error(f"Model ID '{model_id}' not found in registry. Skipping.")
                return None
            
            reg = MODEL_REGISTRY[model_id]
            weights_path = reg["weights"]
            trt_path = reg["trt_weights"]
            
            model_dir = os.environ.get("MODEL_DIR", "services/inference/models")
            
            # Locate weights or fallback
            if os.path.exists(trt_path):
                logger.info(f"Found TensorRT engine for {model_id} at {trt_path}. Loading TRT.")
                model_to_load = trt_path
            else:
                # Find local file path
                local_weights_path = weights_path
                if not os.path.exists(local_weights_path) and not os.path.isabs(local_weights_path):
                    full_weights_path = os.path.join(model_dir, weights_path)
                    if os.path.exists(full_weights_path):
                        local_weights_path = full_weights_path

                # Standard model list which YOLO can automatically download
                standard_models = ["yolov8n", "yolov8s", "yolov8m", "yolov8l", "yolov8x"]
                
                if os.path.exists(local_weights_path):
                    logger.info(f"Found local YOLO model weights for {model_id} at {local_weights_path}")
                    model_to_load = local_weights_path
                elif model_id in standard_models:
                    logger.info(f"Weights file '{weights_path}' not found locally. Since '{model_id}' is a standard YOLOv8 model, falling back to online download.")
                    model_to_load = weights_path
                else:
                    logger.error(f"Custom weights file '{weights_path}' not found under '{model_dir}'. Skipping loading custom model '{model_id}' to prevent incorrect class mapping fallback.")
                    return None

            # Load YOLO model and bind to correct device via HardwareContext
            model = YOLO(model_to_load)
            device = self._hw.get_device()
            try:
                model.to(device)
                logger.info(f"Model {model_id} successfully bound to {device}")
            except Exception as e:
                logger.warning(f"Could not bind model {model_id} to {device}: {e}")

                
            self.loaded_models[model_id] = model
            
        return self.loaded_models[model_id]

    def decode_image(self, img_bytes: bytes) -> Image.Image:
        try:
            return Image.open(io.BytesIO(img_bytes))
        except Exception as e:
            logger.error(f"Failed to decode binary image: {e}")
            return None

    def detect(self, img_input, camera_id: str = None, frame_id: int = None) -> list:
        if isinstance(img_input, bytes):
            img = self.decode_image(img_input)
        elif isinstance(img_input, np.ndarray):
            import cv2
            img_rgb = cv2.cvtColor(img_input, cv2.COLOR_BGR2RGB)
            img = Image.fromarray(img_rgb)
        else:
            img = img_input

        if img is None:
            return []

        # --- ADAPTIVE PROFILE SELECTION ---
        # Calculate grayscale status
        is_grayscale = False
        try:
            # Resize to small thumbnail for fast analysis
            small_img = img.resize((32, 32))
            try:
                arr = np.array(small_img, dtype=np.float32)
                if len(arr.shape) == 3 and arr.shape[2] == 3:
                    diff_rg = np.abs(arr[:, :, 0] - arr[:, :, 1]).mean()
                    diff_gb = np.abs(arr[:, :, 1] - arr[:, :, 2]).mean()
                    # If mean differences between channels are < 3.0, it is grayscale
                    is_grayscale = (diff_rg < 3.0) and (diff_gb < 3.0)
                else:
                    is_grayscale = True
            finally:
                small_img.close()
        except Exception as e:
            logger.warning(f"Error checking day/night transition: {e}")

        cam_id = camera_id or "unknown_camera"
        if cam_id not in self.camera_states:
            self.camera_states[cam_id] = {
                "history": [is_grayscale],
                "mode": "night" if is_grayscale else "day"
            }
            logger.info(f"[{cam_id}] Day/night initial state. Mode: {self.camera_states[cam_id]['mode']} (Grayscale: {is_grayscale})")
        else:
            state = self.camera_states[cam_id]
            state["history"].append(is_grayscale)
            if len(state["history"]) > 15:
                state["history"] = state["history"][-15:]
                
            grayscale_avg = sum(state["history"]) / len(state["history"])
            
            # Determine target mode
            old_mode = state["mode"]
            if grayscale_avg >= 0.80:
                state["mode"] = "night"
            elif grayscale_avg <= 0.20:
                state["mode"] = "day"
            # If in-between, we retain the old_mode (hysteresis) to prevent rapid toggling
            
            if old_mode != state["mode"]:
                logger.info(f"[{cam_id}] Day/night profile switched: {old_mode} -> {state['mode']} (average grayscale: {grayscale_avg:.2f})")

        # Determine parameters based on active profile
        active_mode = self.camera_states[cam_id]["mode"]
        profile = self.profile_manager.get_profile(cam_id, active_mode)
        current_conf = profile.get("confidence_threshold", 0.35)
        current_iou = profile.get("iou_threshold", 0.55)
            
        aggregated_detections = []
        
        for model_id, model_cfg in self.enabled_models_cfg.items():
            if not model_cfg.get("enabled", True):
                continue
                
            # --- OPTIMIZATION 1: Temporal Decimation ---
            decimation = model_cfg.get("temporal_decimation", 1)
            if decimation > 1 and frame_id is not None:
                if frame_id % decimation != 0:
                    logger.debug(f"Skipping model {model_id} for camera {camera_id} at frame {frame_id} (decimation: {decimation})")
                    continue

            # --- OPTIMIZATION 2: Gated Specialized Model Execution ---
            # Only run if a specific class_id was detected in the current frame by prior models
            gate_class_id = model_cfg.get("gate_class_id")
            if gate_class_id is not None:
                has_gate_object = any(det["class_id"] == gate_class_id for det in aggregated_detections)
                if not has_gate_object:
                    logger.debug(f"Skipping model {model_id} for camera {camera_id} at frame {frame_id} because gate_class_id {gate_class_id} not detected")
                    continue

            model = self._get_model(model_id)
            if model is None:
                continue
                
            target_class_ids = model_cfg.get("classes", [])
            conf_threshold = model_cfg.get("confidence_threshold", 0.25)
            # Override for primary detectors
            if model_id in ["yolov8n", "yolov8s", "yolov8m", "yolov8l", "yolov8x"]:
                conf_threshold = current_conf
                iou_val = current_iou
            else:
                iou_val = 0.60
            
            # --- OPTIMIZATION 3: Decoupled Resolution ---
            # Phase 9: Use HardwareContext for device + precision — no direct CUDA calls
            use_half = self._hw.supports_half()

            # Allow environment variable override, default to HardwareContext imgsz, fallback to 640
            imgsz = self._hw.get_inference_imgsz(default=model_cfg.get("imgsz", 640))

            # Class definitions lookup
            reg_classes = MODEL_REGISTRY[model_id]["classes"]

            # Map classes filter if specified
            with torch.inference_mode():
                device_arg = self._hw.get_device()
                results = model(
                    img,
                    classes=target_class_ids if target_class_ids else None,
                    conf=conf_threshold,
                    iou=iou_val,
                    imgsz=imgsz,
                    verbose=False,
                    half=use_half,
                    device=device_arg
                )

            
            box_count = sum(len(r.boxes) for r in results)
            logger.debug(f"YOLO raw detection count: {box_count} boxes (conf_threshold: {conf_threshold}, target_classes: {target_class_ids})")
            
            for r in results:
                boxes = r.boxes
                for box in boxes:
                    x1, y1, x2, y2 = box.xyxy[0].tolist()
                    conf = float(box.conf[0])
                    cls_id = int(box.cls[0])
                    
                    class_name = reg_classes.get(cls_id, f"class_{cls_id}")
                    
                    aggregated_detections.append({
                        "x1": x1,
                        "y1": y1,
                        "x2": x2,
                        "y2": y2,
                        "confidence": conf,
                        "class_id": cls_id,
                        "class_name": class_name
                    })
                    
        return aggregated_detections

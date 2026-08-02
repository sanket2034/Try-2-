import logging
from shared.utils.geometry import point_in_polygon

logger = logging.getLogger("OptimizationHelper")


class ROIFilter:
    """Filters or crops frame detections based on camera Region of Interest polygons."""
    @staticmethod
    def is_inside_roi(x: float, y: float, roi_polygon: list) -> bool:
        if not roi_polygon:
            return True
        return point_in_polygon(x, y, roi_polygon)

    @staticmethod
    def filter_detections(detections: list, roi_polygon: list) -> list:
        if not roi_polygon:
            return detections
        
        filtered = []
        for det in detections:
            # Bottom center point of detection box
            cx = (det["x1"] + det["x2"]) / 2.0
            cy = det["y2"]
            if ROIFilter.is_inside_roi(cx, cy, roi_polygon):
                filtered.append(det)
        return filtered

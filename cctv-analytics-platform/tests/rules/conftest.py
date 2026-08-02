import pytest

@pytest.fixture
def danger_zone():
    return {
        "id": "danger_zone",
        "polygon": [[0, 0], [100, 0], [100, 100], [0, 100]]
    }

@pytest.fixture
def safety_zone():
    return {
        "id": "safety_zone",
        "polygon": [[100, 100], [200, 100], [200, 200], [100, 200]]
    }

@pytest.fixture
def mock_person_track():
    def _create(track_id=1, x1=10, y1=10, x2=50, y2=90):
        # Center of bottom edge: (30, 90) - inside danger_zone
        return {
            "track_id": track_id,
            "bbox": {
                "x1": float(x1),
                "y1": float(y1),
                "x2": float(x2),
                "y2": float(y2),
                "confidence": 0.9,
                "class_id": 0,
                "class_name": "person"
            }
        }
    return _create

@pytest.fixture
def mock_helmet_track():
    def _create(track_id=2, x1=15, y1=8, x2=45, y2=30):
        # A helmet track overlapping head box (10 to 10 + 80*0.35 = 38)
        return {
            "track_id": track_id,
            "bbox": {
                "x1": float(x1),
                "y1": float(y1),
                "x2": float(x2),
                "y2": float(y2),
                "confidence": 0.85,
                "class_id": 1,
                "class_name": "helmet"
            }
        }
    return _create

@pytest.fixture
def mock_car_track():
    def _create(track_id=3, x1=120, y1=120, x2=180, y2=190):
        # Bottom center is (150, 190) - inside safety_zone
        return {
            "track_id": track_id,
            "bbox": {
                "x1": float(x1),
                "y1": float(y1),
                "x2": float(x2),
                "y2": float(y2),
                "confidence": 0.95,
                "class_id": 2,
                "class_name": "car"
            }
        }
    return _create

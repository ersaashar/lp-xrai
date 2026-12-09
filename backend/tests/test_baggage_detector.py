import json
import sqlite3
import numpy as np
from datetime import datetime, timedelta
import pytest
from app.core import config
from app.core.config import ConfigManager
import app.core.state as state
from app.services.storage import StorageManager, compute_baggage_crop_box
from app.services.baggage_detector import BaggageDetector
from app.api.config import get_config, update_config
from app.api.storage import list_baggage


class _MockConfigManager:
    def __init__(self, now, config_dict=None):
        self.now = now
        self.config_dict = config_dict or {}

    def get_now(self):
        return self.now

    def get(self, *keys, default=None):
        if not keys:
            return default
        current = self.config_dict
        for k in keys:
            if isinstance(current, dict) and k in current:
                current = current[k]
            else:
                return default
        return current


def test_baggage_detector_predict_and_warmup():
    detector = BaggageDetector(processor="cpu")
    detector.warmup()
    detector.set_settings(line_ratio=0.6, conf_thres=0.3)
    assert detector.line_ratio == 0.6
    assert detector.conf_thres == 0.3

    dummy_frame = np.zeros((360, 640, 3), dtype=np.uint8)
    result = detector.predict(dummy_frame)

    assert "detections" in result
    assert "count" in result
    assert "line_x" in result
    assert result["line_x"] == 0.6
    assert isinstance(result["detections"], list)
    assert isinstance(result["count"], int)


def test_save_baggage_capture_and_list(tmp_path):
    captures_dir = tmp_path / "captures"
    db_path = tmp_path / "test.db"
    now = datetime(2026, 10, 23, 14, 30, 0)
    mock_config = _MockConfigManager(now, {"device_info": {"pic_name": "TestOfficer"}})

    storage = StorageManager(
        base_dir=captures_dir,
        db_path=db_path,
        config_manager=mock_config,
    )

    frame = np.full((100, 100, 3), 120, dtype=np.uint8)
    detections = [
        {
            "class": "baggage",
            "confidence": 0.88,
            "bbox": [0.1, 0.1, 0.4, 0.4],
            "track_id": 1,
            "is_new": True,
        }
    ]

    filename_base = storage.save_baggage_capture(frame, detections, capture_type="auto")
    assert filename_base == "auto_baggage_143000"

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        all_rows = conn.execute("SELECT * FROM baggage ORDER BY id ASC").fetchall()

    assert len(all_rows) == 2
    clean_row = all_rows[0]
    labeled_row = all_rows[1]

    assert clean_row["type"] == "auto"
    assert clean_row["pic_name"] == "TestOfficer"
    assert "baggage/auto_baggage_143000.jpg" in clean_row["image_path"]
    assert (captures_dir / clean_row["image_path"]).exists()

    assert labeled_row["type"] == "auto-labeled"
    assert labeled_row["pic_name"] == "TestOfficer"
    assert "baggage-labeled/auto_baggage_143000.jpg" in labeled_row["image_path"]
    assert (captures_dir / labeled_row["image_path"]).exists()

    baggage_items = storage.list_baggage()
    assert len(baggage_items) == 1
    assert baggage_items[0]["type"] == "auto"
    assert len(baggage_items[0]["detections"]) == 1
    assert baggage_items[0]["detections"][0]["class"] == "baggage"
    assert baggage_items[0]["pic_name"] == "TestOfficer"


def test_update_metadata_routes_negative_ids_to_baggage(tmp_path):
    captures_dir = tmp_path / "captures"
    db_path = tmp_path / "test.db"
    now = datetime(2026, 10, 23, 14, 30, 0)
    mock_config = _MockConfigManager(now, {"device_info": {"pic_name": "TestOfficer"}})

    storage = StorageManager(
        base_dir=captures_dir,
        db_path=db_path,
        config_manager=mock_config,
    )

    frame = np.full((100, 100, 3), 120, dtype=np.uint8)
    capture_detections = [
        {"class": "laptop", "confidence": 0.7, "bbox": [0.1, 0.2, 0.3, 0.4]}
    ]
    storage.save_capture(frame, capture_detections, capture_type="manual")
    storage.save_baggage_capture(
        frame,
        [
            {
                "class": "baggage",
                "confidence": 0.88,
                "bbox": [0.1, 0.1, 0.4, 0.4],
                "track_id": 1,
            }
        ],
        capture_type="auto",
    )

    baggage_id = storage.list_baggage()[0]["id"]
    assert baggage_id == 1  # deliberately collides with captures.id 1

    new_detections = [
        {"class": "baggage", "confidence": 1.1, "bbox": [0.2, 0.2, 0.3, 0.3]}
    ]
    assert storage.update_metadata([-baggage_id], detections=new_detections) is True
    assert storage.list_baggage()[0]["detections"] == new_detections

    with sqlite3.connect(db_path) as conn:
        capture_row = conn.execute(
            "SELECT detections FROM captures WHERE id = ?", (baggage_id,)
        ).fetchone()
    assert json.loads(capture_row[0]) == capture_detections

    assert storage.update_metadata([1], validity="invalid") is True
    with sqlite3.connect(db_path) as conn:
        validity = conn.execute(
            "SELECT suspect_validity FROM captures WHERE id = 1"
        ).fetchone()[0]
    assert validity == "invalid"


def test_cleanup_baggage(tmp_path):
    captures_dir = tmp_path / "captures"
    db_path = tmp_path / "test.db"
    now = datetime(2026, 10, 23, 12, 0, 0)
    mock_config = _MockConfigManager(now)

    storage = StorageManager(
        base_dir=captures_dir,
        db_path=db_path,
        config_manager=mock_config,
    )

    old_clean_path = captures_dir / "2026/October/Week-4/15/baggage/old.jpg"
    old_clean_path.parent.mkdir(parents=True, exist_ok=True)
    old_clean_path.write_bytes(b"old_data")

    recent_clean_path = captures_dir / "2026/October/Week-4/22/baggage/recent.jpg"
    recent_clean_path.parent.mkdir(parents=True, exist_ok=True)
    recent_clean_path.write_bytes(b"recent_data")

    old_date = (now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
    recent_date = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO baggage (created_at, image_path, detections, type, sync_status) VALUES (?, ?, ?, ?, ?)",
            (
                old_date,
                "2026/October/Week-4/15/baggage/old.jpg",
                "[]",
                "auto",
                "synced",
            ),
        )
        conn.execute(
            "INSERT INTO baggage (created_at, image_path, detections, type, sync_status) VALUES (?, ?, ?, ?, ?)",
            (
                recent_date,
                "2026/October/Week-4/22/baggage/recent.jpg",
                "[]",
                "auto",
                "synced",
            ),
        )
        conn.commit()

    storage.cleanup_baggage(retention_days=7)

    assert not old_clean_path.exists()
    assert recent_clean_path.exists()

    with sqlite3.connect(db_path) as conn:
        remaining = conn.execute("SELECT id, image_path FROM baggage").fetchall()
    assert len(remaining) == 1
    assert remaining[0][1] == "2026/October/Week-4/22/baggage/recent.jpg"


def test_config_baggage_defaults():
    cm = ConfigManager()
    baggage_cfg = cm.get("baggage_detection")
    assert isinstance(baggage_cfg, dict)
    assert "enabled" in baggage_cfg
    assert "show_boxes" in baggage_cfg
    assert "confidence_threshold" in baggage_cfg
    assert "model_path" in baggage_cfg


@pytest.mark.anyio
async def test_baggage_api_routes(tmp_path, monkeypatch):
    captures_dir = tmp_path / "captures"
    db_path = tmp_path / "test.db"
    config_path = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    now = datetime(2026, 10, 23, 12, 0, 0)
    mock_config = _MockConfigManager(now, {"device_info": {"pic_name": "APIUser"}})

    storage = StorageManager(
        base_dir=captures_dir,
        db_path=db_path,
        config_manager=mock_config,
    )
    original_storage = state.storage
    original_mgr = state.config_manager
    try:
        state.storage = storage
        state.config_manager = ConfigManager()

        # Test storage API
        baggage_items = list_baggage()
        assert isinstance(baggage_items, list)
        assert len(baggage_items) == 0

        # Test config API GET
        cfg_data = await get_config()
        assert "baggage_detection" in cfg_data
        assert cfg_data["baggage_detection"]["enabled"] is True
        assert cfg_data["baggage_detection"]["show_boxes"] is False

        # Test config API POST
        update_payload = {
            "baggage_detection": {
                "enabled": False,
                "show_boxes": True,
                "confidence_threshold": 0.35,
            }
        }
        res_update = await update_config(update_payload)
        assert res_update.get("status") == "ok"

        updated_cfg = await get_config()
        assert updated_cfg["baggage_detection"]["enabled"] is False
        assert updated_cfg["baggage_detection"]["show_boxes"] is True
        assert updated_cfg["baggage_detection"]["confidence_threshold"] == 0.35
    finally:
        state.storage = original_storage
        state.config_manager = original_mgr


def test_compute_baggage_crop_box():
    canvas = np.full((200, 200, 3), 255, dtype=np.uint8)

    # YOLO bbox [0.4, 0.4, 0.2, 0.2] (corresponds to pixels 80 to 120)
    bboxes = [[0.4, 0.4, 0.2, 0.2]]
    crop_x1, crop_y1, crop_x2, crop_y2 = compute_baggage_crop_box(
        canvas, bboxes, padding=0
    )
    assert crop_x1 == 80
    assert crop_y1 == 80
    assert crop_x2 == 120
    assert crop_y2 == 120
    assert crop_x2 - crop_x1 == 40
    assert crop_y2 - crop_y1 == 40

    # Test padding=10
    p_x1, p_y1, p_x2, p_y2 = compute_baggage_crop_box(canvas, bboxes, padding=10)
    assert p_x1 == 70
    assert p_y1 == 70
    assert p_x2 == 130
    assert p_y2 == 130

    # Test empty bboxes fallback returns full frame
    empty_crop = compute_baggage_crop_box(canvas, [])
    assert empty_crop == (0, 0, 200, 200)


def test_save_baggage_capture_cropped_and_remapped(tmp_path):
    import cv2

    captures_dir = tmp_path / "captures"
    db_path = tmp_path / "test.db"
    now = datetime(2026, 10, 23, 14, 30, 0)
    mock_config = _MockConfigManager(
        now,
        {
            "device_info": {"pic_name": "TestOfficer"},
            "baggage_detection": {"trim_image": True, "trim_padding": 0},
        },
    )

    storage = StorageManager(
        base_dir=captures_dir,
        db_path=db_path,
        config_manager=mock_config,
    )

    frame = np.full((200, 200, 3), 255, dtype=np.uint8)
    detections = [
        {
            "class": "baggage",
            "confidence": 0.90,
            "bbox": [0.4, 0.4, 0.2, 0.2],
            "track_id": 42,
            "is_new": True,
        },
        {
            "class": "baggage",
            "confidence": 0.85,
            "bbox": [0.0, 0.0, 0.1, 0.1],
            "track_id": 43,
            "is_new": False,
        },
    ]

    storage.save_baggage_capture(frame, detections, capture_type="auto")

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM baggage ORDER BY id ASC").fetchall()

    clean_path = captures_dir / rows[0]["image_path"]
    labeled_path = captures_dir / rows[1]["image_path"]

    assert clean_path.exists()
    assert labeled_path.exists()

    clean_img = cv2.imread(str(clean_path))
    assert clean_img.shape == (40, 40, 3)
    labeled_img = cv2.imread(str(labeled_path))
    assert labeled_img.shape == (40, 40, 3)

    baggage_items = storage.list_baggage()
    assert len(baggage_items) == 1
    stored_dets = baggage_items[0]["detections"]
    assert len(stored_dets) == 1
    nb = stored_dets[0]["bbox"]
    assert nb == [0.0, 0.0, 1.0, 1.0]
    # With trim_image disabled, frame is saved in full dimensions
    mock_config.config_dict["baggage_detection"]["trim_image"] = False
    storage.save_baggage_capture(frame, detections, capture_type="auto")
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        all_rows = conn.execute("SELECT * FROM baggage ORDER BY id ASC").fetchall()
    full_path = captures_dir / all_rows[2]["image_path"]
    full_img = cv2.imread(str(full_path))
    assert full_img.shape == (200, 200, 3)

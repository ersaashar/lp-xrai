import sqlite3
import numpy as np
from datetime import datetime, timedelta
from app.services.storage import StorageManager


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


def test_save_snapshot_creates_file_and_db_row(tmp_path):
    captures_dir = tmp_path / "captures"
    db_path = tmp_path / "test.db"

    now = datetime(2026, 9, 28, 10, 15, 30)
    mock_config = _MockConfigManager(now)

    storage = StorageManager(
        base_dir=captures_dir,
        db_path=db_path,
        config_manager=mock_config,
    )

    frame = np.full((100, 100, 3), 128, dtype=np.uint8)
    storage.save_snapshot(frame)

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM snapshots").fetchall()

    assert len(rows) == 1
    assert rows[0]["sync_status"] == "pending"
    assert rows[0]["created_at"] == "2026-09-28 10:15:30"
    assert "/snapshot/" in rows[0]["image_path"]
    assert "/10/" in rows[0]["image_path"]
    saved_file = storage.base_dir / rows[0]["image_path"]
    assert saved_file.exists()


def test_save_snapshot_uses_configured_jpeg_quality(tmp_path, monkeypatch):
    import cv2

    snapshots_dir = tmp_path / "snapshots"
    db_path = tmp_path / "test.db"
    monkeypatch.setattr("app.services.storage.SNAPSHOTS_DIR", snapshots_dir)

    captured_params = []
    orig_imwrite = cv2.imwrite

    def mock_imwrite(path, img, params=None):
        captured_params.append(params)
        return orig_imwrite(path, img, params)

    monkeypatch.setattr("app.services.storage.cv2.imwrite", mock_imwrite)

    now = datetime(2026, 9, 28, 10, 15, 30)
    mock_config = _MockConfigManager(now, {"snapshot": {"jpeg_quality": 45}})

    storage = StorageManager(
        base_dir=tmp_path / "captures",
        db_path=db_path,
        config_manager=mock_config,
    )

    frame = np.full((100, 100, 3), 128, dtype=np.uint8)
    storage.save_snapshot(frame)

    assert len(captured_params) == 1
    assert captured_params[0] == [cv2.IMWRITE_JPEG_QUALITY, 45]


def test_save_snapshot_clamps_and_safely_falls_back_jpeg_quality(tmp_path, monkeypatch):
    import cv2

    snapshots_dir = tmp_path / "snapshots"
    db_path = tmp_path / "test.db"
    monkeypatch.setattr("app.services.storage.SNAPSHOTS_DIR", snapshots_dir)

    captured_params = []
    orig_imwrite = cv2.imwrite

    def mock_imwrite(path, img, params=None):
        captured_params.append(params)
        return orig_imwrite(path, img, params)

    monkeypatch.setattr("app.services.storage.cv2.imwrite", mock_imwrite)

    now = datetime(2026, 9, 28, 10, 15, 30)
    # Test clamped to 100
    mock_config = _MockConfigManager(now, {"snapshot": {"jpeg_quality": 200}})
    storage = StorageManager(
        base_dir=tmp_path / "captures", db_path=db_path, config_manager=mock_config
    )
    frame = np.full((10, 10, 3), 128, dtype=np.uint8)
    storage.save_snapshot(frame)
    assert captured_params[-1] == [cv2.IMWRITE_JPEG_QUALITY, 100]

    # Test clamped to 1
    mock_config.config_dict = {"snapshot": {"jpeg_quality": -5}}
    storage.save_snapshot(frame)
    assert captured_params[-1] == [cv2.IMWRITE_JPEG_QUALITY, 1]

    # Test bad string falls back to 80
    mock_config.config_dict = {"snapshot": {"jpeg_quality": "not-a-number"}}
    storage.save_snapshot(frame)
    assert captured_params[-1] == [cv2.IMWRITE_JPEG_QUALITY, 80]


def test_cleanup_snapshots_only_deletes_synced_and_expired(tmp_path, monkeypatch):
    snapshots_dir = tmp_path / "snapshots"
    db_path = tmp_path / "test.db"
    monkeypatch.setattr("app.services.storage.SNAPSHOTS_DIR", snapshots_dir)

    now = datetime(2026, 9, 28, 12, 0, 0)
    mock_config = _MockConfigManager(now)

    storage = StorageManager(
        base_dir=tmp_path / "captures",
        db_path=db_path,
        config_manager=mock_config,
    )

    # 1. Expired + synced -> should delete
    old_synced = snapshots_dir / "old_synced.jpg"
    old_synced.parent.mkdir(parents=True, exist_ok=True)
    old_synced.write_bytes(b"old_synced")

    # 2. Expired + pending -> should keep
    old_pending = snapshots_dir / "old_pending.jpg"
    old_pending.write_bytes(b"old_pending")

    # 3. Fresh + synced -> should keep
    fresh_synced = snapshots_dir / "fresh_synced.jpg"
    fresh_synced.write_bytes(b"fresh_synced")

    old_date = (now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
    fresh_date = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO snapshots (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            (old_date, "old_synced.jpg", "synced"),
        )
        conn.execute(
            "INSERT INTO snapshots (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            (old_date, "old_pending.jpg", "pending"),
        )
        conn.execute(
            "INSERT INTO snapshots (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            (fresh_date, "fresh_synced.jpg", "synced"),
        )
        conn.commit()

    storage.cleanup_snapshots(retention_days=7)

    assert not old_synced.exists()
    assert old_pending.exists()
    assert fresh_synced.exists()

    with sqlite3.connect(db_path) as conn:
        remaining = conn.execute("SELECT image_path FROM snapshots").fetchall()
    remaining_paths = [r[0] for r in remaining]
    assert "old_synced.jpg" not in remaining_paths
    assert "old_pending.jpg" in remaining_paths
    assert "fresh_synced.jpg" in remaining_paths


def test_retry_and_sync_stats_include_snapshots_and_baggage(tmp_path):
    db_path = tmp_path / "test.db"
    storage = StorageManager(
        base_dir=tmp_path / "captures",
        db_path=db_path,
    )

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO snapshots (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            ("2026-09-28 10:00:00", "fail1.jpg", "failed"),
        )
        conn.execute(
            "INSERT INTO snapshots (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            ("2026-09-28 10:01:00", "pend1.jpg", "pending"),
        )
        conn.execute(
            "INSERT INTO baggage (created_at, image_path, detections, sync_status) VALUES (?, ?, ?, ?)",
            ("2026-09-28 10:02:00", "fail_bag.jpg", "[]", "failed"),
        )
        conn.execute(
            "INSERT INTO baggage (created_at, image_path, detections, sync_status) VALUES (?, ?, ?, ?)",
            ("2026-09-28 10:03:00", "pend_bag.jpg", "[]", "pending"),
        )
        conn.commit()

    stats = storage.get_sync_stats()
    assert stats["pending_sync_count"] == 2
    assert stats["failed_sync_count"] == 2

    ok, count = storage.retry_sync()
    assert ok is True
    assert count == 2

    stats_after = storage.get_sync_stats()
    assert stats_after["pending_sync_count"] == 4
    assert stats_after["failed_sync_count"] == 0


def test_cleanup_captures_only_deletes_synced_and_expired(tmp_path, monkeypatch):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"
    monkeypatch.setattr("app.services.storage.CAPTURES_DIR", captures_dir)

    now = datetime(2026, 9, 28, 12, 0, 0)
    mock_config = _MockConfigManager(now)

    storage = StorageManager(
        base_dir=captures_dir,
        db_path=db_path,
        config_manager=mock_config,
    )

    old_synced = captures_dir / "old_synced.jpg"
    old_synced.write_bytes(b"old_synced")
    old_pending = captures_dir / "old_pending.jpg"
    old_pending.write_bytes(b"old_pending")
    fresh_synced = captures_dir / "fresh_synced.jpg"
    fresh_synced.write_bytes(b"fresh_synced")

    old_date = (now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
    fresh_date = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO captures (created_at, image_path, detections, sync_status) VALUES (?, ?, ?, ?)",
            (old_date, "old_synced.jpg", "[]", "synced"),
        )
        conn.execute(
            "INSERT INTO captures (created_at, image_path, detections, sync_status) VALUES (?, ?, ?, ?)",
            (old_date, "old_pending.jpg", "[]", "pending"),
        )
        conn.execute(
            "INSERT INTO captures (created_at, image_path, detections, sync_status) VALUES (?, ?, ?, ?)",
            (fresh_date, "fresh_synced.jpg", "[]", "synced"),
        )
        conn.commit()

    storage.cleanup_captures(retention_days=7)

    assert not old_synced.exists()
    assert old_pending.exists()
    assert fresh_synced.exists()

    with sqlite3.connect(db_path) as conn:
        remaining = conn.execute("SELECT image_path FROM captures").fetchall()
    remaining_paths = [r[0] for r in remaining]
    assert "old_synced.jpg" not in remaining_paths
    assert "old_pending.jpg" in remaining_paths
    assert "fresh_synced.jpg" in remaining_paths


def test_cleanup_baggage_only_deletes_synced_and_expired(tmp_path):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    now = datetime(2026, 9, 28, 12, 0, 0)
    mock_config = _MockConfigManager(now)

    storage = StorageManager(
        base_dir=captures_dir,
        db_path=db_path,
        config_manager=mock_config,
    )

    old_synced = captures_dir / "old_synced.jpg"
    old_synced.write_bytes(b"old_synced")
    old_pending = captures_dir / "old_pending.jpg"
    old_pending.write_bytes(b"old_pending")
    fresh_synced = captures_dir / "fresh_synced.jpg"
    fresh_synced.write_bytes(b"fresh_synced")

    old_date = (now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
    fresh_date = (now - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO baggage (created_at, image_path, detections, sync_status) VALUES (?, ?, ?, ?)",
            (old_date, "old_synced.jpg", "[]", "synced"),
        )
        conn.execute(
            "INSERT INTO baggage (created_at, image_path, detections, sync_status) VALUES (?, ?, ?, ?)",
            (old_date, "old_pending.jpg", "[]", "pending"),
        )
        conn.execute(
            "INSERT INTO baggage (created_at, image_path, detections, sync_status) VALUES (?, ?, ?, ?)",
            (fresh_date, "fresh_synced.jpg", "[]", "synced"),
        )
        conn.commit()

    storage.cleanup_baggage(retention_days=7)

    assert not old_synced.exists()
    assert old_pending.exists()
    assert fresh_synced.exists()

    with sqlite3.connect(db_path) as conn:
        remaining = conn.execute("SELECT image_path FROM baggage").fetchall()
    remaining_paths = [r[0] for r in remaining]
    assert "old_synced.jpg" not in remaining_paths
    assert "old_pending.jpg" in remaining_paths
    assert "fresh_synced.jpg" in remaining_paths


def test_cleanup_snapshots_unified_path_deletes_synced(tmp_path):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    now = datetime(2026, 9, 28, 12, 0, 0)
    mock_config = _MockConfigManager(now)

    storage = StorageManager(
        base_dir=captures_dir,
        db_path=db_path,
        config_manager=mock_config,
    )

    old_synced = captures_dir / "2026/September/Week-4/28/snapshot/10/old_synced.jpg"
    old_synced.parent.mkdir(parents=True, exist_ok=True)
    old_synced.write_bytes(b"old_synced")

    old_date = (now - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "INSERT INTO snapshots (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            (old_date, "2026/September/Week-4/28/snapshot/10/old_synced.jpg", "synced"),
        )
        conn.commit()

    storage.cleanup_snapshots(retention_days=7)
    assert not old_synced.exists()

    with sqlite3.connect(db_path) as conn:
        remaining = conn.execute("SELECT image_path FROM snapshots").fetchall()
    assert len(remaining) == 0

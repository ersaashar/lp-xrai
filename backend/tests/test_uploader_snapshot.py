import sqlite3
from unittest import mock
from app.services.uploader import Uploader


MIDDLEWARE_URL = "https://mock-cloud/site"
MIDDLEWARE_KEY = "testkey"


class _MockConfig:
    def __init__(self, now=None):
        self._now = now

    def get_now(self):
        return self._now

    def get(self, section, key=None):
        data = {
            "uploader": {"enabled": True, "mode": "realtime"},
            "device_info": {"machine_id": "M1", "hub_name": "H1"},
        }
        val = data.get(section)
        if key and isinstance(val, dict):
            return val.get(key)
        return val

    def get_middleware_credentials(self):
        return MIDDLEWARE_URL, MIDDLEWARE_KEY


def test_uploader_presign_uses_prefixed_base_and_key(tmp_path, monkeypatch):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)

    img_file = captures_dir / "2026/September/Week-5/30/manual/cap_presign.jpg"
    img_file.parent.mkdir(parents=True, exist_ok=True)
    img_file.write_bytes(b"image_bytes")

    cfg = _MockConfig()
    uploader = Uploader.__new__(Uploader)
    uploader.config = cfg
    uploader.base_dirs = {
        "capture": captures_dir,
        "recording": tmp_path / "recordings",
        "snapshot": tmp_path / "snapshots",
    }

    presign_calls = []

    def mock_post(url, json=None, headers=None, timeout=None):
        presign_calls.append((url, headers))
        resp = mock.Mock()
        resp.status_code = 200
        resp.json.return_value = {"url": "http://s3.mock/upload"}
        resp.text = "{}"
        return resp

    def mock_put(url, data=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.status_code = 200
        return resp

    monkeypatch.setattr("requests.post", mock_post)
    monkeypatch.setattr("requests.put", mock_put)

    result = uploader._upload_item(
        {"image_path": "2026/September/Week-5/30/manual/cap_presign.jpg"},
        "capture",
        s3_key="xrai/H1/M1/2026/September/Week-5/30/manual/cap_presign.jpg",
    )

    assert result is True
    assert presign_calls[0][0] == f"{MIDDLEWARE_URL}/presigned-url"
    assert presign_calls[0][1]["x-api-key"] == MIDDLEWARE_KEY


def test_uploader_processes_snapshot(tmp_path, monkeypatch):
    snapshots_dir = tmp_path / "snapshots"
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    snap_file = snapshots_dir / "2026/September/Week-5/30/13/snap_123.jpg"
    snap_file.parent.mkdir(parents=True, exist_ok=True)
    snap_file.write_bytes(b"dummy_jpeg_data")

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at timestamp NOT NULL,
                image_path TEXT NOT NULL,
                sync_status TEXT DEFAULT 'pending',
                s3_key TEXT DEFAULT NULL,
                sync_status_notified INTEGER DEFAULT 0
            )
        """)
        conn.execute(
            "INSERT INTO snapshots (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            (
                "2026-09-28 12:00:00",
                "2026/September/Week-5/30/13/snap_123.jpg",
                "pending",
            ),
        )
        conn.commit()

    cfg = _MockConfig()
    uploader = Uploader.__new__(Uploader)
    uploader.config = cfg
    uploader.running = True
    uploader.db_path = db_path
    uploader.base_dirs = {
        "capture": tmp_path / "captures",
        "recording": tmp_path / "recordings",
        "snapshot": snapshots_dir,
    }

    posted_payload = {}

    def mock_post(url, json=None, headers=None, timeout=None):
        nonlocal posted_payload
        if "/presigned-url" in url:
            posted_payload = json
        resp = mock.Mock()
        resp.status_code = 200
        resp.json.return_value = {"url": "http://s3.mock/upload"}
        resp.text = "{}"
        return resp

    def mock_put(url, data=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.status_code = 200
        return resp

    monkeypatch.setattr("requests.post", mock_post)
    monkeypatch.setattr("requests.put", mock_put)

    processed = uploader._process_batch("snapshots", "snapshot")
    assert processed is True
    assert (
        posted_payload["key"]
        == "xrai/H1/M1/2026/September/Week-5/30/snapshot/13/snap_123.jpg"
    )
    assert posted_payload["content_type"] == "image/jpeg"

    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT sync_status FROM snapshots WHERE id = 1").fetchone()
    assert row[0] == "synced"


def test_uploader_processes_legacy_snapshot(tmp_path, monkeypatch):
    snapshots_dir = tmp_path / "snapshots"
    snapshots_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    snap_file = snapshots_dir / "2026/09/snap_legacy.jpg"
    snap_file.parent.mkdir(parents=True, exist_ok=True)
    snap_file.write_bytes(b"dummy")

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at timestamp NOT NULL,
                image_path TEXT NOT NULL,
                sync_status TEXT DEFAULT 'pending',
                s3_key TEXT DEFAULT NULL,
                sync_status_notified INTEGER DEFAULT 0
            )
        """)
        conn.execute(
            "INSERT INTO snapshots (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            ("2026-09-28 12:00:00", "2026/09/snap_legacy.jpg", "pending"),
        )
        conn.commit()

    cfg = _MockConfig()
    uploader = Uploader.__new__(Uploader)
    uploader.config = cfg
    uploader.running = True
    uploader.db_path = db_path
    uploader.base_dirs = {
        "capture": tmp_path / "captures",
        "recording": tmp_path / "recordings",
        "snapshot": snapshots_dir,
    }

    posted_payload = {}

    def mock_post(url, json=None, headers=None, timeout=None):
        nonlocal posted_payload
        if "/presigned-url" in url:
            posted_payload = json
        resp = mock.Mock()
        resp.status_code = 200
        resp.json.return_value = {"url": "http://s3.mock/upload"}
        resp.text = "{}"
        return resp

    def mock_put(url, data=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.status_code = 200
        return resp

    monkeypatch.setattr("requests.post", mock_post)
    monkeypatch.setattr("requests.put", mock_put)

    processed = uploader._process_batch("snapshots", "snapshot")
    assert processed is True
    assert posted_payload["key"] == "xrai/H1/M1/snapshots/2026/09/snap_legacy.jpg"


def test_uploader_processes_capture(tmp_path, monkeypatch):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    cap_file = captures_dir / "2026/September/Week-5/30/manual/capture_123.jpg"
    cap_file.parent.mkdir(parents=True, exist_ok=True)
    cap_file.write_bytes(b"dummy")

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE captures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at timestamp NOT NULL,
                image_path TEXT NOT NULL,
                sync_status TEXT DEFAULT 'pending',
                s3_key TEXT DEFAULT NULL,
                sync_status_notified INTEGER DEFAULT 0
            )
        """)
        conn.execute(
            "INSERT INTO captures (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            (
                "2026-09-28 12:00:00",
                "2026/September/Week-5/30/manual/capture_123.jpg",
                "pending",
            ),
        )
        conn.commit()

    cfg = _MockConfig()
    uploader = Uploader.__new__(Uploader)
    uploader.config = cfg
    uploader.running = True
    uploader.db_path = db_path
    uploader.base_dirs = {
        "capture": captures_dir,
        "recording": tmp_path / "recordings",
        "snapshot": tmp_path / "snapshots",
    }

    posted_payload = {}

    def mock_post(url, json=None, headers=None, timeout=None):
        nonlocal posted_payload
        if "/presigned-url" in url:
            posted_payload = json
        resp = mock.Mock()
        resp.status_code = 200
        resp.json.return_value = {"url": "http://s3.mock/upload"}
        resp.text = "{}"
        return resp

    def mock_put(url, data=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.status_code = 200
        return resp

    monkeypatch.setattr("requests.post", mock_post)
    monkeypatch.setattr("requests.put", mock_put)

    processed = uploader._process_batch("captures", "capture")
    assert processed is True
    assert (
        posted_payload["key"]
        == "xrai/H1/M1/2026/September/Week-5/30/manual/capture_123.jpg"
    )


def test_uploader_processes_unified_snapshot(tmp_path, monkeypatch):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    snap_file = captures_dir / "2026/September/Week-5/30/snapshot/13/snap_123.jpg"
    snap_file.parent.mkdir(parents=True, exist_ok=True)
    snap_file.write_bytes(b"dummy_jpeg_data")

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at timestamp NOT NULL,
                image_path TEXT NOT NULL,
                sync_status TEXT DEFAULT 'pending',
                s3_key TEXT DEFAULT NULL,
                sync_status_notified INTEGER DEFAULT 0
            )
        """)
        conn.execute(
            "INSERT INTO snapshots (created_at, image_path, sync_status) VALUES (?, ?, ?)",
            (
                "2026-09-28 12:00:00",
                "2026/September/Week-5/30/snapshot/13/snap_123.jpg",
                "pending",
            ),
        )
        conn.commit()

    cfg = _MockConfig()
    uploader = Uploader.__new__(Uploader)
    uploader.config = cfg
    uploader.running = True
    uploader.db_path = db_path
    uploader.base_dirs = {
        "capture": captures_dir,
        "baggage": captures_dir,
        "recording": tmp_path / "recordings",
        "snapshot": captures_dir,
    }

    posted_payload = {}

    def mock_post(url, json=None, headers=None, timeout=None):
        nonlocal posted_payload
        if "/presigned-url" in url:
            posted_payload = json
        resp = mock.Mock()
        resp.status_code = 200
        resp.json.return_value = {"url": "http://s3.mock/upload"}
        resp.text = "{}"
        return resp

    def mock_put(url, data=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.status_code = 200
        return resp

    monkeypatch.setattr("requests.post", mock_post)
    monkeypatch.setattr("requests.put", mock_put)

    processed = uploader._process_batch("snapshots", "snapshot")
    assert processed is True
    assert (
        posted_payload["key"]
        == "xrai/H1/M1/2026/September/Week-5/30/snapshot/13/snap_123.jpg"
    )
    assert posted_payload["content_type"] == "image/jpeg"

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT sync_status, s3_key FROM snapshots WHERE id = 1"
        ).fetchone()
    assert row[0] == "synced"
    assert row[1] == "xrai/H1/M1/2026/September/Week-5/30/snapshot/13/snap_123.jpg"


def test_uploader_processes_baggage(tmp_path, monkeypatch):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    bag_file = captures_dir / "2026/October/Week-5/29/baggage/auto_baggage_100.jpg"
    bag_file.parent.mkdir(parents=True, exist_ok=True)
    bag_file.write_bytes(b"dummy_baggage_data")

    with sqlite3.connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE baggage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at timestamp NOT NULL,
                image_path TEXT NOT NULL,
                detections TEXT NOT NULL,
                type TEXT DEFAULT 'auto',
                sync_status TEXT DEFAULT 'pending',
                s3_key TEXT DEFAULT NULL,
                pic_name TEXT DEFAULT 'Unknown',
                sync_status_notified INTEGER DEFAULT 0
            )
        """)
        conn.execute(
            "INSERT INTO baggage (created_at, image_path, detections, sync_status) VALUES (?, ?, ?, ?)",
            (
                "2026-10-29 14:00:00",
                "2026/October/Week-5/29/baggage/auto_baggage_100.jpg",
                "[]",
                "pending",
            ),
        )
        conn.commit()

    cfg = _MockConfig()
    uploader = Uploader.__new__(Uploader)
    uploader.config = cfg
    uploader.running = True
    uploader.db_path = db_path
    uploader.base_dirs = {
        "capture": captures_dir,
        "baggage": captures_dir,
        "recording": tmp_path / "recordings",
        "snapshot": captures_dir,
    }

    posted_payload = {}

    def mock_post(url, json=None, headers=None, timeout=None):
        nonlocal posted_payload
        if "/presigned-url" in url:
            posted_payload = json
        resp = mock.Mock()
        resp.status_code = 200
        resp.json.return_value = {"url": "http://s3.mock/upload"}
        resp.text = "{}"
        return resp

    def mock_put(url, data=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.status_code = 200
        return resp

    monkeypatch.setattr("requests.post", mock_post)
    monkeypatch.setattr("requests.put", mock_put)

    processed = uploader._process_batch("baggage", "baggage")
    assert processed is True
    assert (
        posted_payload["key"]
        == "xrai/H1/M1/2026/October/Week-5/29/baggage/auto_baggage_100.jpg"
    )
    assert posted_payload["content_type"] == "image/jpeg"

    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            "SELECT sync_status, s3_key FROM baggage WHERE id = 1"
        ).fetchone()
    assert row[0] == "synced"
    assert row[1] == "xrai/H1/M1/2026/October/Week-5/29/baggage/auto_baggage_100.jpg"


def test_build_s3_key_snapshot_and_baggage():
    cfg = _MockConfig()
    uploader = Uploader.__new__(Uploader)
    uploader.config = cfg

    # 1. Already unified snapshot path: no duplicate snapshot
    k1 = uploader._build_s3_key(
        "2026/September/Week-5/30/snapshot/13/snap_123.jpg", "snapshot"
    )
    assert k1 == "xrai/H1/M1/2026/September/Week-5/30/snapshot/13/snap_123.jpg"

    # 2. Legacy 6-part snapshot path without snapshot folder: inserts snapshot at index 4
    k2 = uploader._build_s3_key("2026/September/Week-5/30/13/snap_123.jpg", "snapshot")
    assert k2 == "xrai/H1/M1/2026/September/Week-5/30/snapshot/13/snap_123.jpg"

    # 3. Short / flat snapshot path
    k3 = uploader._build_s3_key("2026/09/snap.jpg", "snapshot")
    assert k3 == "xrai/H1/M1/snapshots/2026/09/snap.jpg"

    # 4. Baggage path preserved directly
    k4 = uploader._build_s3_key(
        "2026/October/Week-5/29/baggage/auto_baggage_100.jpg", "baggage"
    )
    assert k4 == "xrai/H1/M1/2026/October/Week-5/29/baggage/auto_baggage_100.jpg"

    # 5. Capture path preserved directly
    k5 = uploader._build_s3_key("2026/September/Week-5/30/manual/cap_1.jpg", "capture")
    assert k5 == "xrai/H1/M1/2026/September/Week-5/30/manual/cap_1.jpg"

import sqlite3
from unittest import mock

from app.services.middleware_client import (
    check_and_log_interception,
    notify_sync_status_update,
)
from app.services.storage import StorageManager
from app.services.transactions_sync import _sync_once
from app.services.uploader import Uploader

MIDDLEWARE_URL = "https://middleware.mock:8443/site"
MIDDLEWARE_KEY = "test_secret_key"


class _MockConfig:
    def __init__(self, data=None, credentials=(MIDDLEWARE_URL, MIDDLEWARE_KEY)):
        self._data = data or {
            "device_info": {"hub_name": "hub_alpha", "machine_id": "pc_1"},
        }
        self._credentials = credentials

    def get(self, section, key=None):
        data = self._data.get(section, {})
        if key is not None:
            return data.get(key)
        return data

    def get_middleware_credentials(self):
        return self._credentials


def test_notify_sync_status_update_success(monkeypatch):
    posted_data = {}

    def mock_post(url, json=None, headers=None, timeout=None):
        nonlocal posted_data
        posted_data = {"url": url, "json": json, "headers": headers}
        resp = mock.Mock()
        resp.status_code = 200
        resp.text = '{"success": true}'
        return resp

    monkeypatch.setattr("requests.post", mock_post)

    result = notify_sync_status_update(
        middleware_url="https://middleware.mock:8443/site",
        middleware_key="test_key",
        client_id="hub_alpha:pc_1",
        table="captures",
        local_id=101,
        sync_status="synced",
        s3_key="xrai/hub_alpha/pc_1/manual/img.jpg",
    )
    assert result is True
    assert (
        posted_data["url"]
        == "https://middleware.mock:8443/site/api/transactions/captures/sync-status"
    )
    assert posted_data["headers"]["x-api-key"] == "test_key"
    assert posted_data["json"]["client_id"] == "hub_alpha:pc_1"
    assert posted_data["json"]["updates"] == [
        {
            "local_capture_id": 101,
            "local_id": 101,
            "table": "captures",
            "sync_status": "synced",
            "s3_key": "xrai/hub_alpha/pc_1/manual/img.jpg",
        }
    ]


def test_notify_sync_status_update_missing_config():
    result = notify_sync_status_update(
        middleware_url="",
        middleware_key="test_key",
        client_id="hub_alpha:pc_1",
        local_id=1,
    )
    assert result is False


def test_notify_sync_status_update_server_error(monkeypatch):
    def mock_post(url, json=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.status_code = 500
        resp.text = "Internal Server Error"
        return resp

    monkeypatch.setattr("requests.post", mock_post)

    result = notify_sync_status_update(
        middleware_url="https://middleware.mock:8443/site",
        middleware_key="test_key",
        client_id="hub_alpha:pc_1",
        local_id=1,
    )
    assert result is False


def test_uploader_persists_s3_key_and_notified_status(tmp_path, monkeypatch):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    img_file = captures_dir / "2026/September/Week-5/30/manual/cap_1.jpg"
    img_file.parent.mkdir(parents=True, exist_ok=True)
    img_file.write_bytes(b"image_bytes")

    StorageManager(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO captures (created_at, image_path, detections, type, sync_status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "2026-09-30 10:00:00",
                "2026/September/Week-5/30/manual/cap_1.jpg",
                "[]",
                "manual",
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

    notification_called = False

    def mock_post(url, json=None, headers=None, timeout=None):
        nonlocal notification_called
        resp = mock.Mock()
        resp.status_code = 200
        if "/presigned-url" in url:
            assert url == f"{MIDDLEWARE_URL}/presigned-url"
            resp.json.return_value = {"url": "http://s3.mock/upload"}
            resp.text = "{}"
        elif "/sync-status" in url:
            notification_called = True
            assert json["client_id"] == "hub_alpha:pc_1"
            assert json["updates"][0]["sync_status"] == "synced"
            assert (
                json["updates"][0]["s3_key"]
                == "xrai/hub_alpha/pc_1/2026/September/Week-5/30/manual/cap_1.jpg"
            )
            resp.text = '{"success": true}'
        return resp

    def mock_put(url, data=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.status_code = 200
        return resp

    monkeypatch.setattr("requests.post", mock_post)
    monkeypatch.setattr("requests.put", mock_put)

    processed = uploader._process_batch("captures", "capture")
    assert processed is True
    assert notification_called is True

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT sync_status, s3_key, sync_status_notified FROM captures WHERE id = 1"
        ).fetchone()
    assert row["sync_status"] == "synced"
    assert (
        row["s3_key"] == "xrai/hub_alpha/pc_1/2026/September/Week-5/30/manual/cap_1.jpg"
    )
    assert row["sync_status_notified"] == 1


def test_uploader_keeps_item_queued_without_middleware_credentials(
    tmp_path, monkeypatch
):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    img_file = captures_dir / "2026/September/Week-5/30/manual/cap_3.jpg"
    img_file.parent.mkdir(parents=True, exist_ok=True)
    img_file.write_bytes(b"image_bytes")

    StorageManager(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO captures (created_at, image_path, detections, type, sync_status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "2026-09-30 10:00:00",
                "2026/September/Week-5/30/manual/cap_3.jpg",
                "[]",
                "manual",
                "pending",
            ),
        )
        conn.commit()

    cfg = _MockConfig(credentials=None)
    uploader = Uploader.__new__(Uploader)
    uploader.config = cfg
    uploader.running = True
    uploader.db_path = db_path
    uploader.base_dirs = {
        "capture": captures_dir,
        "recording": tmp_path / "recordings",
        "snapshot": tmp_path / "snapshots",
    }

    def fail_post(*args, **kwargs):
        raise AssertionError("no middleware request without credentials")

    monkeypatch.setattr("requests.post", fail_post)

    processed = uploader._process_batch("captures", "capture")
    assert processed is False

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT sync_status, s3_key FROM captures WHERE id = 1"
        ).fetchone()
    assert row["sync_status"] == "pending"
    assert row["s3_key"] is None


def test_uploader_fallback_when_notification_fails(tmp_path, monkeypatch):
    captures_dir = tmp_path / "captures"
    captures_dir.mkdir(parents=True, exist_ok=True)
    db_path = tmp_path / "test.db"

    img_file = captures_dir / "2026/September/Week-5/30/manual/cap_2.jpg"
    img_file.parent.mkdir(parents=True, exist_ok=True)
    img_file.write_bytes(b"image_bytes")

    StorageManager(db_path=db_path)
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO captures (created_at, image_path, detections, type, sync_status)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                "2026-09-30 10:00:00",
                "2026/September/Week-5/30/manual/cap_2.jpg",
                "[]",
                "manual",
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

    def mock_post(url, json=None, headers=None, timeout=None):
        resp = mock.Mock()
        if "/presigned-url" in url:
            resp.status_code = 200
            resp.json.return_value = {"url": "http://s3.mock/upload"}
            resp.text = "{}"
        else:
            resp.status_code = 404
            resp.text = "Not Found"
        return resp

    def mock_put(url, data=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.status_code = 200
        return resp

    monkeypatch.setattr("requests.post", mock_post)
    monkeypatch.setattr("requests.put", mock_put)

    processed = uploader._process_batch("captures", "capture")
    assert processed is True

    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT sync_status, s3_key, sync_status_notified FROM captures WHERE id = 1"
        ).fetchone()
    assert row["sync_status"] == "synced"
    assert (
        row["s3_key"] == "xrai/hub_alpha/pc_1/2026/September/Week-5/30/manual/cap_2.jpg"
    )
    assert row["sync_status_notified"] == 0


def test_storage_dirty_sync_queries(tmp_path):
    db_path = tmp_path / "test.db"
    storage = StorageManager(db_path=db_path)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO captures (created_at, image_path, detections, type, sync_status, s3_key, sync_status_notified)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("2026-09-30 08:00:00", "p1.jpg", "[]", "manual", "synced", "s3/p1.jpg", 1),
        )
        conn.execute(
            """
            INSERT INTO captures (created_at, image_path, detections, type, sync_status, s3_key, sync_status_notified)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("2026-09-30 09:00:00", "p2.jpg", "[]", "manual", "synced", "s3/p2.jpg", 0),
        )
        conn.execute(
            """
            INSERT INTO captures (created_at, image_path, detections, type, sync_status, s3_key, sync_status_notified)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("2026-09-30 10:00:00", "p3.jpg", "[]", "manual", "pending", None, 0),
        )
        conn.commit()

    dirty = storage.list_captures_with_dirty_sync_status()
    assert len(dirty) == 1
    assert dirty[0]["local_capture_id"] == 2
    assert dirty[0]["sync_status"] == "synced"
    assert dirty[0]["s3_key"] == "s3/p2.jpg"

    updated = storage.mark_captures_sync_status_notified([2])
    assert updated == 1

    dirty_after = storage.list_captures_with_dirty_sync_status()
    assert len(dirty_after) == 0


def test_transactions_sync_dirty_pass(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    storage = StorageManager(db_path=db_path)
    cfg = _MockConfig()

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO captures (created_at, image_path, detections, type, sync_status, s3_key, sync_status_notified)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("2026-09-30 09:00:00", "p1.jpg", "[]", "manual", "synced", "s3/p1.jpg", 0),
        )
        conn.commit()

    storage.set_avsec_pic_cache_meta(
        "transactions_sync:last_updated_at", "2026-09-30 12:00:00"
    )
    storage.set_avsec_pic_cache_meta("transactions_sync:last_local_capture_id", "10")

    dirty_sync_called = False

    def mock_sync_batch(
        *,
        middleware_url,
        middleware_key,
        client_id,
        hub_name,
        machine_id,
        records,
        cursor=None,
        is_status_update=False,
    ):
        nonlocal dirty_sync_called
        assert middleware_url == MIDDLEWARE_URL
        assert middleware_key == MIDDLEWARE_KEY
        if is_status_update:
            dirty_sync_called = True
            assert len(records) == 1
            assert records[0]["local_capture_id"] == 1
            assert records[0]["sync_status"] == "synced"
            assert records[0]["s3_key"] == "s3/p1.jpg"
            return {
                "accepted_count": 1,
                "upserted_count": 1,
                "skipped_count": 0,
                "error_count": 0,
            }
        return {
            "next_cursor": None,
            "accepted_count": 0,
            "upserted_count": 0,
            "skipped_count": 0,
            "error_count": 0,
        }

    monkeypatch.setattr(
        "app.services.transactions_sync.sync_capture_transactions_batch",
        mock_sync_batch,
    )

    res = _sync_once(storage, cfg)
    assert res["status"] == "success"
    assert res["dirty_synced_count"] == 1
    assert dirty_sync_called is True

    dirty_remaining = storage.list_captures_with_dirty_sync_status()
    assert len(dirty_remaining) == 0

    assert (
        storage.get_avsec_pic_cache_meta("transactions_sync:last_updated_at")
        == "2026-09-30 12:00:00"
    )
    assert (
        storage.get_avsec_pic_cache_meta("transactions_sync:last_local_capture_id")
        == "10"
    )


def test_transactions_sync_skips_without_middleware_credentials(tmp_path, monkeypatch):
    db_path = tmp_path / "test.db"
    storage = StorageManager(db_path=db_path)
    cfg = _MockConfig(credentials=None)

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO captures (created_at, image_path, detections, type, sync_status)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("2026-09-30 09:00:00", "p1.jpg", "[]", "manual", "pending"),
        )
        conn.commit()

    def fail_sync(*args, **kwargs):
        raise AssertionError("no middleware request without credentials")

    monkeypatch.setattr(
        "app.services.transactions_sync.sync_capture_transactions_batch",
        fail_sync,
    )

    res = _sync_once(storage, cfg)
    assert res == {"status": "skipped", "reason": "middleware_not_configured"}
    assert (
        storage.get_avsec_pic_cache_meta("transactions_sync:last_status") == "skipped"
    )
    assert (
        storage.get_avsec_pic_cache_meta("transactions_sync:last_error")
        == "middleware_not_configured"
    )

    with sqlite3.connect(db_path) as conn:
        row = conn.execute("SELECT sync_status FROM captures WHERE id = 1").fetchone()
    assert row[0] == "pending"


def test_check_and_log_interception():
    resp_ok = mock.Mock()
    resp_ok.status_code = 200
    resp_ok.headers = {"content-type": "application/json"}
    resp_ok.text = '{"status": "ok"}'
    assert check_and_log_interception(resp_ok) is False

    resp_json_err = mock.Mock()
    resp_json_err.status_code = 403
    resp_json_err.headers = {"content-type": "application/json"}
    resp_json_err.text = '{"detail": "Invalid API Key"}'
    assert check_and_log_interception(resp_json_err) is False

    resp_html_block = mock.Mock()
    resp_html_block.status_code = 403
    resp_html_block.headers = {"content-type": "text/html; charset=UTF-8"}
    resp_html_block.text = (
        "<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'></head>"
    )
    resp_html_block.url = "https://edge.example.test:8443/heartbeat"
    custom_logger = mock.Mock()
    assert (
        check_and_log_interception(resp_html_block, custom_logger=custom_logger) is True
    )
    custom_logger.warning.assert_called_once()
    assert "Network Interception" in custom_logger.warning.call_args[0][0]
    assert "403" in custom_logger.warning.call_args[0][0]

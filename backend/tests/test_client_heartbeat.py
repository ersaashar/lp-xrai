from collections import namedtuple
import pytest
from datetime import datetime, timezone
import socket
from unittest.mock import MagicMock, patch

from app.core import config
from app.core.config import (
    ConfigManager,
    build_middleware_url,
)
from app.services.monitoring import MonitoringService, resolve_vpn_ip
from app.services.resources import (
    collect_resource_snapshot,
    resolve_windows_user,
)

MIDDLEWARE_URL = "https://middleware.example.test/site"
MIDDLEWARE_KEY = "secret"


def _heartbeat_config(credentials=(MIDDLEWARE_URL, MIDDLEWARE_KEY)):
    cfg = MagicMock()
    data = {
        "device_info": {"hub_name": "hub", "machine_id": "m1"},
        "camera": {"source": "cam"},
    }
    cfg.get.side_effect = lambda section, key=None: (
        data.get(section, {}).get(key) if key is not None else data.get(section, {})
    )
    cfg.get_middleware_credentials.return_value = credentials
    return cfg


def _heartbeat_service(cfg):
    service = MonitoringService.__new__(MonitoringService)
    service.config = cfg
    service.app_version = "test"
    service.status_lock = MagicMock()
    service._resolve_model_name = MagicMock(return_value="model")
    service.latest_status = {"meta": {"last_heartbeat_at": None, "last_error": None}}
    return service


def test_get_now_falls_back_to_utc_when_timezone_invalid(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    manager = ConfigManager()
    manager.config["device_info"]["timezone"] = "Fake/Invalid_Zone"

    now = manager.get_now()
    assert now.tzinfo == timezone.utc
    assert "+00:00" in now.isoformat() or "Z" in now.isoformat()


def test_get_now_uses_valid_timezone(tmp_path, monkeypatch):
    cfg_file = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", cfg_file)
    manager = ConfigManager()
    manager.config["device_info"]["timezone"] = "Asia/Jakarta"

    now = manager.get_now()
    assert str(now.tzinfo) == "Asia/Jakarta"
    assert "+07:00" in now.isoformat()


def test_heartbeat_records_error_when_config_missing():
    cfg = _heartbeat_config(credentials=None)
    service = _heartbeat_service(cfg)

    with patch("requests.post") as mock_post:
        service._send_heartbeat({}, 5.0, datetime.now(timezone.utc), {})

    assert mock_post.called is False
    assert service.latest_status["meta"]["last_heartbeat_at"] is None
    assert (
        service.latest_status["meta"]["last_error"]
        == "Heartbeat skipped: not configured"
    )


def test_heartbeat_does_not_update_timestamp_on_http_error():
    service = _heartbeat_service(_heartbeat_config())

    mock_resp = MagicMock(status_code=500, text="Internal Server Error")
    with patch("requests.post", return_value=mock_resp):
        service._send_heartbeat({}, 5.0, datetime.now(timezone.utc), {})

    assert service.latest_status["meta"]["last_heartbeat_at"] is None
    assert "Heartbeat failed (500)" in service.latest_status["meta"]["last_error"]


def test_heartbeat_updates_timestamp_on_http_success():
    service = _heartbeat_service(_heartbeat_config())

    mock_resp = MagicMock(status_code=200, text="ok")
    now = datetime.now(timezone.utc)
    with patch("requests.post", return_value=mock_resp):
        service._send_heartbeat({}, 5.0, now, {})

    assert service.latest_status["meta"]["last_heartbeat_at"] == now.isoformat()
    assert service.latest_status["meta"]["last_heartbeat_latency_ms"] is not None


def test_worker_subtracts_elapsed_time_from_sleep():
    cfg = MagicMock()
    cfg.get.side_effect = lambda *args: (
        {"interval_seconds": 10} if args[0] == "monitoring" else None
    )
    cfg.get_now.return_value = datetime.now(timezone.utc)

    service = MonitoringService.__new__(MonitoringService)
    service.config = cfg
    service.running = True
    service.status_lock = MagicMock()
    service.latest_status = {"meta": {}, "checks": {}}
    service.dark_streak = 0
    service._resolve_model_name = MagicMock(return_value="test_model")
    service._collect_checks = MagicMock(return_value=({}, {}))
    service._send_heartbeat = MagicMock()

    slept = []

    def fake_sleep(dur):
        slept.append(dur)
        service.running = False

    with patch("time.monotonic", side_effect=[100.0, 103.0]):
        with patch("time.sleep", side_effect=fake_sleep):
            service._worker()

    assert len(slept) == 1
    # 10s interval - 3s elapsed = 7s
    assert abs(slept[0] - 7.0) < 0.001


Addr = namedtuple("Addr", ["family", "address"])
Stat = namedtuple("Stat", ["isup"])


def test_resolve_vpn_ip_filters_link_local_and_disconnected():
    addrs = {"Pritunl": [Addr(socket.AF_INET, "169.254.137.78")]}
    stats = {"Pritunl": Stat(isup=True)}
    with (
        patch("psutil.net_if_addrs", return_value=addrs),
        patch("psutil.net_if_stats", return_value=stats),
    ):
        assert resolve_vpn_ip() is None


def test_resolve_vpn_ip_detects_active_pritunl():
    addrs = {"Pritunl": [Addr(socket.AF_INET, "10.128.0.55")]}
    stats = {"Pritunl": Stat(isup=True)}
    with (
        patch("psutil.net_if_addrs", return_value=addrs),
        patch("psutil.net_if_stats", return_value=stats),
    ):
        assert resolve_vpn_ip() == "10.128.0.55"


def test_resolve_vpn_ip_fallback_generic_adapter_name():
    addrs = {"Ethernet 2": [Addr(socket.AF_INET, "10.128.0.55")]}
    stats = {"Ethernet 2": Stat(isup=True)}
    with (
        patch("psutil.net_if_addrs", return_value=addrs),
        patch("psutil.net_if_stats", return_value=stats),
    ):
        assert resolve_vpn_ip() == "10.128.0.55"


def test_resolve_vpn_ip_client_not_started_returns_none():
    with (
        patch("psutil.net_if_addrs", return_value={}),
        patch("psutil.net_if_stats", return_value={}),
    ):
        assert resolve_vpn_ip() is None


def test_resolve_vpn_ip_respects_interface_override():
    addrs = {
        "Pritunl 1": [Addr(socket.AF_INET, "10.128.0.10")],
        "CustomTun": [Addr(socket.AF_INET, "10.128.0.20")],
    }
    stats = {
        "Pritunl 1": Stat(isup=True),
        "CustomTun": Stat(isup=True),
    }
    with (
        patch("psutil.net_if_addrs", return_value=addrs),
        patch("psutil.net_if_stats", return_value=stats),
    ):
        assert resolve_vpn_ip(interface_override="CustomTun") == "10.128.0.20"
        assert resolve_vpn_ip(interface_override="NonExistent") is None


def test_heartbeat_payload_includes_vpn_ip():
    service = _heartbeat_service(_heartbeat_config())
    service._resolve_vpn_ip = MagicMock(return_value="10.128.0.55")

    mock_resp = MagicMock(status_code=200, text="ok")
    now = datetime.now(timezone.utc)
    with patch("requests.post", return_value=mock_resp) as mock_post:
        service._send_heartbeat({}, 5.0, now, {})

    assert mock_post.called
    sent_json = mock_post.call_args[1]["json"]
    assert sent_json["meta"]["vpn_ip"] == "10.128.0.55"


def test_heartbeat_network_interception_warning():
    service = _heartbeat_service(
        _heartbeat_config(credentials=("https://edge.example.test:8443", "secret"))
    )
    service._resolve_vpn_ip = MagicMock(return_value="10.128.0.55")

    mock_resp = MagicMock(
        status_code=403,
        headers={"content-type": "text/html"},
        text="<!DOCTYPE html><html><body>Forbidden</body></html>",
        url="https://edge.example.test:8443/heartbeat",
    )
    now = datetime.now(timezone.utc)
    with (
        patch("requests.post", return_value=mock_resp),
        patch("app.services.monitoring.logger.warning") as mock_warn,
    ):
        service._send_heartbeat({}, 5.0, now, {})

    # Warning should have been logged for network interception
    warnings = [call.args[0] for call in mock_warn.call_args_list]
    assert any("[Network Interception]" in msg for msg in warnings)
    assert "Heartbeat failed (403)" in service.latest_status["meta"]["last_error"]


@pytest.mark.parametrize(
    "base_url,expected_heartbeat",
    [
        (
            "https://edge.example.test/datalogue/xrai",
            "https://edge.example.test/datalogue/xrai/heartbeat",
        ),
        (
            "https://edge.example.test/datalogue/xrai/",
            "https://edge.example.test/datalogue/xrai/heartbeat",
        ),
        (
            "https://edge.example.test:8443",
            "https://edge.example.test:8443/heartbeat",
        ),
    ],
)
def test_build_middleware_url_joins_base_and_endpoint(base_url, expected_heartbeat):
    assert build_middleware_url(base_url, "heartbeat") == expected_heartbeat
    assert build_middleware_url(base_url, "/heartbeat") == expected_heartbeat
    assert build_middleware_url(base_url, " heartbeat ") == expected_heartbeat


def test_build_middleware_url_returns_empty_without_base():
    assert build_middleware_url(None, "heartbeat") == ""
    assert build_middleware_url("", "heartbeat") == ""


def test_heartbeat_dispatch_keeps_deployment_prefix():
    service = _heartbeat_service(
        _heartbeat_config(
            credentials=(
                "https://edge.example.test/datalogue/xrai",
                "secret",
            )
        )
    )
    service._resolve_vpn_ip = MagicMock(return_value="10.128.0.55")

    mock_resp = MagicMock(status_code=200, text="ok")
    now = datetime.now(timezone.utc)
    with patch("requests.post", return_value=mock_resp) as mock_post:
        service._send_heartbeat({}, 5.0, now, {})

    assert mock_post.called
    dispatched_url = mock_post.call_args[0][0]
    assert dispatched_url == "https://edge.example.test/datalogue/xrai/heartbeat"
    assert mock_post.call_args[1]["headers"]["x-api-key"] == "secret"


def test_resolve_windows_user(monkeypatch):
    user = resolve_windows_user()
    assert isinstance(user, str)
    assert len(user) > 0

    with patch("getpass.getuser", side_effect=OSError("no user")):
        monkeypatch.setenv("USERNAME", "fallback_user")
        assert resolve_windows_user() == "fallback_user"

    with patch("getpass.getuser", side_effect=OSError("no user")):
        monkeypatch.delenv("USERNAME", raising=False)
        monkeypatch.setenv("USER", "posix_user")
        assert resolve_windows_user() == "posix_user"

    with patch("getpass.getuser", side_effect=OSError("no user")):
        monkeypatch.delenv("USERNAME", raising=False)
        monkeypatch.delenv("USER", raising=False)
        assert resolve_windows_user() == "unknown"


def test_collect_resource_snapshot_includes_disk():
    snapshot = collect_resource_snapshot()
    for key in ("disk_total_gb", "disk_used_gb", "disk_free_gb", "disk_used_percent"):
        assert key in snapshot
        assert isinstance(snapshot[key], float)
        assert snapshot[key] >= 0.0


def test_heartbeat_payload_includes_windows_user_and_storage():
    service = _heartbeat_service(_heartbeat_config())
    service._resolve_vpn_ip = MagicMock(return_value="10.128.0.55")
    service._resolve_windows_user = MagicMock(return_value="test_operator")

    mock_resp = MagicMock(status_code=200)
    now = datetime.now(timezone.utc)
    mock_resources = {
        "process_ram_mb": 50.0,
        "process_ram_percent": 1.2,
        "system_ram_percent": 45.0,
        "system_cpu_percent": 10.5,
        "disk_total_gb": 500.0,
        "disk_used_gb": 200.0,
        "disk_free_gb": 300.0,
        "disk_used_percent": 40.0,
    }

    with patch("requests.post", return_value=mock_resp) as mock_post:
        service._send_heartbeat({}, 5.0, now, mock_resources)

    assert mock_post.called
    sent_json = mock_post.call_args[1]["json"]
    meta = sent_json["meta"]
    assert meta["windows_user"] == "test_operator"
    assert meta["disk_total_gb"] == 500.0
    assert meta["disk_used_gb"] == 200.0
    assert meta["disk_free_gb"] == 300.0
    assert meta["disk_used_percent"] == 40.0

import asyncio
import json

import pytest
from fastapi import HTTPException

from app.core import config
from app.core.config import ConfigManager, normalize_auth_mode, normalize_processor_mode

MIDDLEWARE_URL = "https://edge.example.test/site/"
MIDDLEWARE_KEY = "test-middleware-key"


def _clear_middleware_env(monkeypatch):
    monkeypatch.delenv("XRAI_API_URL", raising=False)
    monkeypatch.delenv("XRAI_API_KEY", raising=False)


def _manager(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    return ConfigManager()


def _use_manager(manager):
    import app.core.state as state

    previous = (
        state.config_manager,
        state.detector,
        state.baggage_detector,
    )
    state.config_manager = manager
    state.detector = None
    state.baggage_detector = None
    return state, previous


def _restore_state(state, previous):
    (
        state.config_manager,
        state.detector,
        state.baggage_detector,
    ) = previous


def test_auth_mode_accepts_supported_values():
    assert normalize_auth_mode("online") == "online"
    assert normalize_auth_mode("disabled") == "disabled"


def test_auth_mode_accepts_disable_as_compatibility_alias():
    assert normalize_auth_mode("disable") == "disabled"


def test_auth_mode_fails_closed_for_missing_or_invalid_values():
    assert normalize_auth_mode(None) == "online"
    assert normalize_auth_mode("") == "online"
    assert normalize_auth_mode("offline") == "online"


def test_processor_mode_accepts_supported_values():
    assert normalize_processor_mode("auto") == "auto"
    assert normalize_processor_mode("GPU") == "gpu"
    assert normalize_processor_mode("cpu") == "cpu"


def test_processor_mode_defaults_invalid_values_to_auto():
    assert normalize_processor_mode(None) == "auto"
    assert normalize_processor_mode("cuda") == "auto"


def test_missing_config_file_is_created_with_defaults(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    manager = ConfigManager()

    saved = json.loads(config_path.read_text())
    assert saved == manager.config
    assert saved["auth"]["mode"] == "online"
    assert saved["inference"]["processor"] == "auto"
    assert saved["updates"]["auto_check"] is False


@pytest.mark.parametrize(
    "updates", [None, [], "false", {"auto_check": "false"}, {"auto_check": None}]
)
def test_invalid_update_preference_is_disabled(tmp_path, monkeypatch, updates):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"updates": updates}))
    monkeypatch.setattr(config, "CONFIG_PATH", path)
    manager = ConfigManager()
    assert manager.get("updates", "auto_check") is False
    assert json.loads(path.read_text())["updates"]["auto_check"] is False


def test_update_preference_rejects_invalid_post(tmp_path, monkeypatch):
    from app.api.config import update_config

    manager = _manager(tmp_path, monkeypatch)
    state, previous = _use_manager(manager)
    try:
        for updates in (None, [], {"auto_check": "false"}):
            with pytest.raises(HTTPException) as exc:
                asyncio.run(update_config({"updates": updates}))
            assert exc.value.status_code == 422
            assert exc.value.detail == "updates.auto_check must be a boolean"
            assert manager.get("updates", "auto_check") is False
        asyncio.run(
            update_config(
                {"updates": {"auto_check": True}, "auth": {"mode": "disabled"}}
            )
        )
        assert ConfigManager().get("updates", "auto_check") is True
        assert manager.get("auth", "mode") == "online"
    finally:
        _restore_state(state, previous)


def test_existing_config_is_backfilled_without_overwriting_values(
    tmp_path, monkeypatch
):
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "camera": {"source": 3, "width": 640, "height": 480},
                "inference": {
                    "model_path": "custom-model",
                    "confidence_threshold": 0.7,
                    "fps_limit": 5,
                },
            }
        )
    )
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    ConfigManager()

    saved = json.loads(config_path.read_text())
    assert saved["camera"]["source"] == 3
    assert saved["inference"]["model_path"] == "custom-model"
    assert saved["inference"]["confidence_threshold"] == 0.7
    assert saved["auth"]["mode"] == "online"
    assert saved["inference"]["processor"] == "auto"


def test_valid_modes_are_preserved(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    saved_config = {
        **config.DEFAULT_CONFIG,
        "auth": {"mode": "disabled"},
        "inference": {
            **config.DEFAULT_CONFIG["inference"],
            "processor": "gpu",
        },
    }
    config_path.write_text(json.dumps(saved_config))
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    ConfigManager()

    saved = json.loads(config_path.read_text())
    assert saved["auth"]["mode"] == "disabled"
    assert saved["inference"]["processor"] == "gpu"


def test_disable_auth_alias_is_normalized_and_persisted(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    saved_config = {
        **config.DEFAULT_CONFIG,
        "auth": {"mode": "disable"},
    }
    config_path.write_text(json.dumps(saved_config))
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    ConfigManager()

    saved = json.loads(config_path.read_text())
    assert saved["auth"]["mode"] == "disabled"


def test_invalid_modes_are_normalized_and_persisted(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    saved_config = {
        **config.DEFAULT_CONFIG,
        "auth": {"mode": "offline"},
        "inference": {
            **config.DEFAULT_CONFIG["inference"],
            "processor": "cuda",
        },
    }
    config_path.write_text(json.dumps(saved_config))
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    ConfigManager()

    saved = json.loads(config_path.read_text())
    assert saved["auth"]["mode"] == "online"
    assert saved["inference"]["processor"] == "auto"


def test_legacy_machine_id_is_migrated(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    saved_config = {
        **config.DEFAULT_CONFIG,
        "device_info": {
            **config.DEFAULT_CONFIG["device_info"],
            "xray_machine_id": "legacy-id",
        },
    }
    saved_config["device_info"].pop("machine_id")
    config_path.write_text(json.dumps(saved_config))
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    ConfigManager()

    saved = json.loads(config_path.read_text())
    assert saved["device_info"]["machine_id"] == "legacy_id"
    assert "xray_machine_id" not in saved["device_info"]


def test_malformed_config_is_not_overwritten(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    malformed = '{"auth":'
    config_path.write_text(malformed)
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    ConfigManager()

    assert config_path.read_text() == malformed


def test_legacy_cloud_section_is_removed_on_load(tmp_path, monkeypatch):
    _clear_middleware_env(monkeypatch)
    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "camera": {"source": 3},
                "cloud": {
                    "api_url": "https://legacy.example.test/old",
                    "api_key": "legacy-secret-key",
                },
            }
        )
    )
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    manager = ConfigManager()

    saved = json.loads(config_path.read_text())
    assert "cloud" not in manager.config
    assert "cloud" not in saved
    assert saved["camera"]["source"] == 3
    assert "legacy-secret-key" not in config_path.read_text()
    assert "legacy.example.test" not in config_path.read_text()
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]

    from app.api import config as api_config

    state, previous = _use_manager(manager)
    try:
        payload = asyncio.run(api_config.get_config())
    finally:
        _restore_state(state, previous)
    assert "cloud" not in payload
    assert payload["middleware_configured"] is False
    assert "legacy-secret-key" not in json.dumps(payload)
    assert "legacy.example.test" not in json.dumps(payload)


def test_legacy_cloud_section_cannot_be_written_back(tmp_path, monkeypatch):
    _clear_middleware_env(monkeypatch)
    manager = _manager(tmp_path, monkeypatch)

    manager.update(
        {
            "cloud": {"api_url": "https://forged.test", "api_key": "forged-key"},
            "camera": {"source": 2},
        }
    )

    saved = json.loads((tmp_path / "config.json").read_text())
    assert "cloud" not in saved
    assert saved["camera"]["source"] == 2

    reloaded = ConfigManager()
    assert reloaded.get("cloud") == {}
    assert reloaded.get("camera", "source") == 2


def test_middleware_credentials_requires_both_environment_variables(
    tmp_path, monkeypatch
):
    _clear_middleware_env(monkeypatch)
    manager = _manager(tmp_path, monkeypatch)
    assert manager.get_middleware_credentials() is None

    monkeypatch.setenv("XRAI_API_URL", MIDDLEWARE_URL)
    assert manager.get_middleware_credentials() is None

    monkeypatch.delenv("XRAI_API_URL")
    monkeypatch.setenv("XRAI_API_KEY", MIDDLEWARE_KEY)
    assert manager.get_middleware_credentials() is None


def test_middleware_credentials_preserve_https_base_prefix(tmp_path, monkeypatch):
    _clear_middleware_env(monkeypatch)
    manager = _manager(tmp_path, monkeypatch)
    monkeypatch.setenv("XRAI_API_URL", "  https://edge.example.test/site///  ")
    monkeypatch.setenv("XRAI_API_KEY", "  key-123  ")

    assert manager.get_middleware_credentials() == (
        "https://edge.example.test/site",
        "key-123",
    )


def test_middleware_credentials_accept_https_with_port(tmp_path, monkeypatch):
    _clear_middleware_env(monkeypatch)
    manager = _manager(tmp_path, monkeypatch)
    monkeypatch.setenv("XRAI_API_URL", "https://edge.example.test:8443/site")
    monkeypatch.setenv("XRAI_API_KEY", MIDDLEWARE_KEY)

    assert manager.get_middleware_credentials() == (
        "https://edge.example.test:8443/site",
        MIDDLEWARE_KEY,
    )


@pytest.mark.parametrize(
    "raw_url",
    [
        "",
        "http://edge.example.test/site",
        "edge.example.test/site",
        "https://edge.example.test:bad/site",
        "https://edge.example.test:0/site",
        "https://edge.example.test:70000/site",
        "https://user:pass@edge.example.test/site",
        "https://edge.example.test/site?token=1",
        "https://edge.example.test/site#frag",
        "https://edge.example.test/a b",
        "https://edge.example.test\\site",
    ],
)
def test_middleware_credentials_reject_invalid_urls(tmp_path, monkeypatch, raw_url):
    _clear_middleware_env(monkeypatch)
    manager = _manager(tmp_path, monkeypatch)
    monkeypatch.setenv("XRAI_API_URL", raw_url)
    monkeypatch.setenv("XRAI_API_KEY", MIDDLEWARE_KEY)

    assert manager.get_middleware_credentials() is None


@pytest.mark.parametrize(
    "raw_key",
    ["bad key", "bad\nkey", "kunci-ñ", "key\x7f", ""],
)
def test_middleware_credentials_reject_invalid_keys(tmp_path, monkeypatch, raw_key):
    _clear_middleware_env(monkeypatch)
    manager = _manager(tmp_path, monkeypatch)
    monkeypatch.setenv("XRAI_API_URL", MIDDLEWARE_URL)
    monkeypatch.setenv("XRAI_API_KEY", raw_key)

    assert manager.get_middleware_credentials() is None


def test_operator_proxy_returns_503_without_middleware_environment(
    tmp_path, monkeypatch
):
    _clear_middleware_env(monkeypatch)
    manager = _manager(tmp_path, monkeypatch)
    from app.api import config as api_config

    def fail_post(*args, **kwargs):
        raise AssertionError("upstream must not be called without credentials")

    monkeypatch.setattr(api_config, "_post_upstream", fail_post)
    state, previous = _use_manager(manager)
    try:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(
                api_config.auth_operator_verify(
                    {"name": "OPERATOR 1", "code": "654321"}
                )
            )
        assert exc.value.status_code == 503
        assert exc.value.detail == "middleware_not_configured"

        payload = asyncio.run(api_config.get_config())
        assert payload["middleware_configured"] is False
        assert "cloud" not in payload
    finally:
        _restore_state(state, previous)


@pytest.mark.parametrize(
    "present_variable",
    ["XRAI_API_URL", "XRAI_API_KEY"],
)
def test_operator_proxy_returns_503_with_partial_environment(
    tmp_path, monkeypatch, present_variable
):
    _clear_middleware_env(monkeypatch)
    monkeypatch.setenv(
        present_variable,
        MIDDLEWARE_URL if present_variable == "XRAI_API_URL" else MIDDLEWARE_KEY,
    )
    manager = _manager(tmp_path, monkeypatch)
    from app.api import config as api_config

    def fail_post(*args, **kwargs):
        raise AssertionError("upstream must not be called without credentials")

    monkeypatch.setattr(api_config, "_post_upstream", fail_post)
    state, previous = _use_manager(manager)
    try:
        with pytest.raises(HTTPException) as exc:
            asyncio.run(api_config.auth_operator_init({"name": "OPERATOR 1"}))
        assert exc.value.status_code == 503
        assert exc.value.detail == "middleware_not_configured"
    finally:
        _restore_state(state, previous)


def test_operator_proxy_uses_prefixed_base_without_persisting_credentials(
    tmp_path, monkeypatch
):
    _clear_middleware_env(monkeypatch)
    monkeypatch.setenv("XRAI_API_URL", "  https://edge.example.test/site/  ")
    monkeypatch.setenv("XRAI_API_KEY", "  super-secret-key  ")
    manager = _manager(tmp_path, monkeypatch)
    config_path = tmp_path / "config.json"
    from app.api import config as api_config

    calls = []

    class MockResponse:
        status_code = 200

        def json(self):
            return {"status": "ok"}

    def mock_post(url, *, headers, json_body, timeout=5):
        calls.append((url, headers, json_body, timeout))
        return MockResponse()

    monkeypatch.setattr(api_config, "_post_upstream", mock_post)
    state, previous = _use_manager(manager)
    try:
        assert asyncio.run(
            api_config.auth_operator_verify({"name": "OP", "code": "1"})
        ) == {"status": "ok"}
        assert asyncio.run(api_config.auth_operator_init({"name": "OP"})) == {
            "status": "ok"
        }

        assert calls[0][0] == (
            "https://edge.example.test/site/api/v1/auth/operator/verify"
        )
        assert calls[1][0] == (
            "https://edge.example.test/site/api/v1/auth/operator/init"
        )
        for _url, headers, _body, timeout in calls:
            assert headers["x-api-key"] == "super-secret-key"
            assert headers["Content-Type"] == "application/json"
            assert timeout == 5

        payload = asyncio.run(api_config.get_config())
        assert payload["middleware_configured"] is True
        assert "cloud" not in payload
        assert "super-secret-key" not in json.dumps(payload)
        assert "edge.example.test" not in json.dumps(payload)
    finally:
        _restore_state(state, previous)

    saved = config_path.read_text()
    assert "super-secret-key" not in saved
    assert "edge.example.test" not in saved
    assert "cloud" not in json.loads(saved)

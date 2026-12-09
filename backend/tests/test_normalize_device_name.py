import json
from app.core import config
from app.core.config import ConfigManager, normalize_device_name
import pytest
from app.api.config import get_config, update_config
import app.core.state as state


def test_normalize_device_name_cases():
    assert normalize_device_name("bdl/jaster") == "bdl_jaster"
    assert normalize_device_name("bdl jaster") == "bdl_jaster"
    assert normalize_device_name("bdl--jaster") == "bdl_jaster"
    assert normalize_device_name("  test  ") == "test"
    assert normalize_device_name("") is None
    assert normalize_device_name(None) is None
    assert normalize_device_name("already_clean") == "already_clean"


def test_config_update_normalizes_device_info(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    mgr = ConfigManager()
    mgr.update(
        {
            "device_info": {
                "hub_name": "bdl/jaster",
                "machine_id": "pc 4",
            }
        }
    )

    assert mgr.get("device_info", "hub_name") == "bdl_jaster"
    assert mgr.get("device_info", "machine_id") == "pc_4"

    saved = json.loads(config_path.read_text())
    assert saved["device_info"]["hub_name"] == "bdl_jaster"
    assert saved["device_info"]["machine_id"] == "pc_4"


def test_config_load_normalizes_dirty_device_info(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    initial_config = {
        "device_info": {
            "hub_name": "bdl/jaster",
            "machine_id": "pc 4",
        }
    }
    config_path.write_text(json.dumps(initial_config))
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)

    mgr = ConfigManager()

    assert mgr.get("device_info", "hub_name") == "bdl_jaster"
    assert mgr.get("device_info", "machine_id") == "pc_4"

    saved = json.loads(config_path.read_text())
    assert saved["device_info"]["hub_name"] == "bdl_jaster"
    assert saved["device_info"]["machine_id"] == "pc_4"


@pytest.mark.anyio
async def test_api_config_endpoint_normalizes_device_info(tmp_path, monkeypatch):
    config_path = tmp_path / "config.json"
    monkeypatch.setattr(config, "CONFIG_PATH", config_path)
    original_mgr = state.config_manager
    try:
        state.config_manager = ConfigManager()
        await update_config(
            {
                "device_info": {
                    "hub_name": "bdl/jaster",
                    "machine_id": "pc 4",
                }
            }
        )

        resp = await get_config()
        assert resp["device_info"]["hub_name"] == "bdl_jaster"
        assert resp["device_info"]["machine_id"] == "pc_4"
    finally:
        state.config_manager = original_mgr

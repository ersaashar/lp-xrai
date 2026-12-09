"""A GPU failure must be remembered so later launches do not retry it."""

import json

import pytest

from app.core.config import ConfigManager


@pytest.fixture
def manager(tmp_path, monkeypatch):
    import app.core.config as config_module

    config_path = tmp_path / "config.json"
    monkeypatch.setattr(config_module, "CONFIG_PATH", config_path)
    return ConfigManager(), config_path


def test_gpu_unavailable_defaults_to_false(manager):
    config, _ = manager

    assert config.get("inference", "gpu_unavailable") is False


def test_non_boolean_gpu_flag_is_normalized_to_false(manager):
    config, config_path = manager
    config_path.write_text(
        json.dumps({"inference": {"gpu_unavailable": "yes"}}), encoding="utf-8"
    )

    config.load()

    assert config.get("inference", "gpu_unavailable") is False
    assert (
        json.loads(config_path.read_text(encoding="utf-8"))["inference"][
            "gpu_unavailable"
        ]
        is False
    )


def test_persisted_gpu_failure_survives_reload(manager):
    config, config_path = manager
    config.update({"inference": {"gpu_unavailable": True}})

    reloaded = ConfigManager()
    reloaded.load()

    assert reloaded.get("inference", "gpu_unavailable") is True
    assert (
        json.loads(config_path.read_text(encoding="utf-8"))["inference"][
            "gpu_unavailable"
        ]
        is True
    )


def test_clearing_gpu_failure_reenables_gpu(manager):
    config, _ = manager
    config.update({"inference": {"gpu_unavailable": True}})

    config.update({"inference": {"gpu_unavailable": False}})

    assert config.get("inference", "gpu_unavailable") is False

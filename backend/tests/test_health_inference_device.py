"""Health must report the device inference actually runs on, not just that a detector exists."""

import asyncio

import app.core.state as state
from app.main import health


class _FakeDetector:
    def __init__(self, device):
        self.device = device


class _FakeConfigManager:
    def __init__(self, processor):
        self.processor = processor

    def get(self, section, key=None, default=None):
        if section == "inference" and key == "processor":
            return self.processor
        if section == "camera" and key == "source":
            return 1
        return default


def _health(device, processor, detector=True):
    state.camera = object()
    state.storage = object()
    state.detector = _FakeDetector(device) if detector else None
    state.uploader = None
    state.monitoring = None
    state.config_manager = _FakeConfigManager(processor)
    return asyncio.run(health())


def test_cpu_fallback_after_gpu_target_is_reported():
    payload = _health("cpu", "auto")

    assert payload["inference_device"] == "cpu"
    assert "inference_cpu_fallback" in payload["reasons"]


def test_forced_gpu_mode_fallback_is_reported():
    payload = _health("cpu", "gpu")

    assert "inference_cpu_fallback" in payload["reasons"]


def test_gpu_target_is_not_reported_as_fallback():
    payload = _health("intel:gpu", "auto")

    assert payload["inference_device"] == "intel:gpu"
    assert "inference_cpu_fallback" not in payload["reasons"]


def test_explicit_cpu_mode_is_not_a_fallback():
    payload = _health("cpu", "cpu")

    assert "inference_cpu_fallback" not in payload["reasons"]


def test_missing_detector_reports_unavailable_not_fallback():
    payload = _health(None, "auto", detector=False)

    assert "detector_unavailable" in payload["reasons"]
    assert "inference_cpu_fallback" not in payload["reasons"]

"""Detector must skip a GPU it has already failed on, and record new failures."""

import pytest

from app.services import baggage_detector, detector


class _FakeModel:
    def __init__(self, fail_on=None):
        self.fail_on = fail_on
        self.calls = []

    def predict(self, frame, imgsz=None, verbose=False, device=None, **kwargs):
        self.calls.append(device)
        if self.fail_on and device == self.fail_on:
            raise RuntimeError("[GPU] ProgramBuilder build failed!")
        return [type("R", (), {"boxes": None, "obb": None})()]


def _build(monkeypatch, module, cls, fail_on=None, gpu_unavailable=False):
    instance = cls.__new__(cls)
    instance.model = _FakeModel(fail_on)
    instance.model_path_resolved = "fake"
    instance.model_metadata = {"model_name": None, "description": None, "date": None}
    instance.processor = "auto"
    instance.allow_cpu_fallback = True
    instance.gpu_unavailable = gpu_unavailable
    instance.device = "cpu" if gpu_unavailable else "intel:gpu"
    return instance


@pytest.mark.parametrize(
    "module,cls",
    [
        (detector, detector.Detector),
        (baggage_detector, baggage_detector.BaggageDetector),
    ],
)
def test_gpu_skipped_when_remembered(monkeypatch, module, cls):
    instance = _build(monkeypatch, module, cls, gpu_unavailable=True)

    instance.warmup()

    assert instance.device == "cpu"
    assert instance.model.calls == ["cpu"]


@pytest.mark.parametrize(
    "module,cls",
    [
        (detector, detector.Detector),
        (baggage_detector, baggage_detector.BaggageDetector),
    ],
)
def test_gpu_failure_is_reported_and_falls_back(monkeypatch, module, cls):
    instance = _build(monkeypatch, module, cls, fail_on="intel:gpu")
    recorded = []

    instance.warmup(on_gpu_failure=lambda: recorded.append(True))

    assert recorded == [True]
    assert instance.device == "cpu"
    assert instance.model.calls == ["intel:gpu", "cpu"]


@pytest.mark.parametrize(
    "module,cls",
    [
        (detector, detector.Detector),
        (baggage_detector, baggage_detector.BaggageDetector),
    ],
)
def test_successful_gpu_warmup_records_nothing(monkeypatch, module, cls):
    instance = _build(monkeypatch, module, cls)
    recorded = []

    instance.warmup(on_gpu_failure=lambda: recorded.append(True))

    assert recorded == []
    assert instance.device == "intel:gpu"


@pytest.mark.parametrize(
    "module,cls",
    [
        (detector, detector.Detector),
        (baggage_detector, baggage_detector.BaggageDetector),
    ],
)
def test_persist_error_does_not_break_fallback(monkeypatch, module, cls):
    instance = _build(monkeypatch, module, cls, fail_on="intel:gpu")

    def boom():
        raise OSError("disk full")

    instance.warmup(on_gpu_failure=boom)

    assert instance.device == "cpu"
    assert instance.model.calls == ["intel:gpu", "cpu"]

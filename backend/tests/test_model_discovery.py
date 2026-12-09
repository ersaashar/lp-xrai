"""Model discovery: versioned folders and cwd-independent resolution."""
import sys
from pathlib import Path

from app.core import config
from app.services.detector import Detector

EXPECTED_INPUT = {"best": 640, "baggage": 512}


def _export(directory: Path, size: int) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "model.xml").write_text(f'<net><input shape="1,3,{size},{size}"/></net>')
    (directory / "model.bin").write_bytes(b"")


def _find(monkeypatch, tmp_path, *preferred):
    monkeypatch.setattr(config, "MODELS_DIR", tmp_path)
    return config._find_model_dir(*preferred)


def test_versioned_folder_matches_prefix(monkeypatch, tmp_path):
    _export(tmp_path / "best_int8_openvino_model7", 640)
    found = _find(monkeypatch, tmp_path, "best_int8_openvino_model")
    assert found.name == "best_int8_openvino_model7"


def test_threat_model_never_matches_baggage(monkeypatch, tmp_path):
    """Regression: a cross-match fed 640x640 frames to the 512x512 baggage model."""
    _export(tmp_path / "baggage_int8_openvino_model", 512)
    found = _find(monkeypatch, tmp_path, "best_int8_openvino_model")
    assert found.name == "best_int8_openvino_model"
    assert not any(found.glob("*.xml"))


def test_relative_config_path_ignores_cwd(monkeypatch, tmp_path):
    """Regression: models/best_... resolved against cwd and fell back to a missing default."""
    model_dir = tmp_path / "models" / "best_int8_openvino_model7"
    _export(model_dir, 640)
    monkeypatch.setattr("app.services.detector.BASE_DIR", tmp_path)
    monkeypatch.setattr("app.services.detector.MODEL_PATH", tmp_path / "missing")
    monkeypatch.chdir(tmp_path.parent)

    detector = Detector(model_path="models/best_int8_openvino_model7", processor="cpu")
    assert Path(detector.model_path_resolved) == model_dir.resolve()


if __name__ == "__main__":
    sys.exit(__import__("pytest").main([__file__, "-q"]))

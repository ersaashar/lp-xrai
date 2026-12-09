from ultralytics import YOLO
import cv2
import numpy as np
import time
import os
from pathlib import Path
import yaml
from app.core.logger import get_logger
from app.core.config import BAGGAGE_MODEL_PATH, BASE_DIR, normalize_processor_mode

logger = get_logger("BaggageDetector")


def load_model_metadata(model_path: str) -> dict[str, str | None]:
    metadata = {"model_name": None, "description": None, "date": None}
    metadata_path = Path(model_path) / "metadata.yaml"

    if not metadata_path.exists():
        logger.warning(f"Baggage model metadata file not found: {metadata_path}")
        return metadata

    try:
        with open(metadata_path, "r", encoding="utf-8") as f:
            parsed = yaml.safe_load(f) or {}

        if not isinstance(parsed, dict):
            logger.warning(
                f"Invalid metadata format in {metadata_path}: expected mapping"
            )
            return metadata

        model_name = parsed.get("model_name")
        description = parsed.get("description")
        model_date = parsed.get("date")

        metadata["model_name"] = str(model_name) if model_name is not None else None
        metadata["description"] = str(description) if description is not None else None
        metadata["date"] = str(model_date) if model_date is not None else None
        return metadata
    except Exception as e:
        logger.warning(
            f"Failed to parse baggage model metadata at {metadata_path}: {e}"
        )
        return metadata


class BaggageDetector:
    def __init__(self, model_path=None, processor=None, gpu_unavailable=False):
        """
        Initializes the YOLO model for baggage detection with tracking capabilities.
        Uses OpenVINO for high performance on Intel hardware.
        """
        # Resolve relative paths against BASE_DIR, not the cwd; the launcher may
        # start uvicorn from either place.
        resolved_path = None
        candidates = [
            model_path,
            BAGGAGE_MODEL_PATH,
            BASE_DIR.parent / "xray-baggage" / "model" / "baggage_openvino_int8_model",
        ]
        for candidate in candidates:
            if not candidate:
                continue
            path = Path(candidate)
            if not path.is_absolute():
                path = BASE_DIR / path
            if any(path.glob("*.xml")):
                resolved_path = str(path.resolve())
                break

        if not resolved_path:
            raise FileNotFoundError(
                f"Baggage OpenVINO model not found. Checked: {candidates}"
            )

        self.model_path_resolved = resolved_path
        logger.info(f"Loading Baggage AI Model from: {self.model_path_resolved}...")

        try:
            self.model = YOLO(self.model_path_resolved, task="detect")
            logger.info("Baggage AI Model structure loaded successfully")
        except Exception as e:
            logger.error(f"Failed to load YOLO baggage model: {e}")
            raise

        self.model_metadata = load_model_metadata(self.model_path_resolved)

        configured_processor = processor or os.environ.get("OPENVINO_DEVICE", "AUTO")
        self.processor = normalize_processor_mode(configured_processor)
        self.allow_cpu_fallback = self.processor == "auto"
        self.gpu_unavailable = bool(gpu_unavailable)

        if self.processor in {"auto", "gpu"} and not self.gpu_unavailable:
            self.device = "intel:gpu"
        else:
            self.device = "cpu"

        if self.gpu_unavailable and self.processor in {"auto", "gpu"}:
            logger.info(
                "Skipping GPU: a previous launch could not run inference on it "
                "(clear inference.gpu_unavailable in config.json to retry)"
            )

        try:
            import openvino as ov

            core = ov.Core()
            core.set_property(
                "CPU",
                {"INFERENCE_NUM_THREADS": 2, "PERFORMANCE_HINT": "LATENCY"},
            )
            # Touching the GPU plugin loads the driver; skip it when GPU is not used.
            if self.device != "cpu" and "GPU" in core.available_devices:
                core.set_property("GPU", {"PERFORMANCE_HINT": "LATENCY"})
        except Exception as e:
            logger.warning(f"Could not configure OpenVINO properties: {e}")

        logger.info(
            f"Targeting Baggage Inference Device: {self.device} "
            f"(Processor mode: {self.processor})"
        )

        self.track_history = {}  # {track_id: {"pos": (x, y), "last_seen": timestamp}}
        self.counted_ids = {}  # {track_id: timestamp}
        self.total_count = 0
        self.line_ratio = 0.5
        self.conf_thres = 0.25

        self.last_cleanup_time = time.time()
        self.cleanup_interval = 60
        self.id_max_age = 120

    def get_model_metadata(self) -> dict[str, str | None]:
        return dict(self.model_metadata)

    def _call(self, fn, *args, **kwargs):
        """Re-raise StopIteration, which asyncio.to_thread cannot transfer."""
        try:
            return fn(*args, **kwargs)
        except StopIteration as exc:
            raise RuntimeError(
                f"baggage inference failed on {self.device}: {exc}"
            ) from exc

    def warmup(self, on_gpu_failure=None):
        """Compile and prime the OpenVINO baggage model before live inference."""
        frame = np.zeros((512, 512, 3), dtype=np.uint8)
        started_at = time.monotonic()
        try:
            self._call(
                self.model.predict,
                frame,
                imgsz=512,
                verbose=False,
                device=self.device,
            )
        except Exception:
            if self.device != "cpu" and self.allow_cpu_fallback:
                logger.warning(
                    f"Baggage inference warmup failed on {self.device}; "
                    "using CPU for this session. "
                    "Later launches will skip the GPU until "
                    "inference.gpu_unavailable is cleared."
                )
                self.device = "cpu"
                if on_gpu_failure:
                    try:
                        on_gpu_failure()
                    except Exception as persist_error:
                        logger.warning(
                            f"Could not remember GPU failure: {persist_error}"
                        )
                self._call(
                    self.model.predict,
                    frame,
                    imgsz=512,
                    verbose=False,
                    device="cpu",
                )
            else:
                raise
        logger.info(
            f"Baggage inference warmup complete on {self.device} "
            f"in {(time.monotonic() - started_at) * 1000:.0f}ms"
        )

    def set_settings(self, line_ratio=None, conf_thres=None):
        if line_ratio is not None:
            self.line_ratio = float(line_ratio)
        if conf_thres is not None:
            self.conf_thres = float(conf_thres)

    def _cleanup_tracking_data(self):
        """Removes old track IDs to prevent memory leaks."""
        now = time.time()
        if now - self.last_cleanup_time < self.cleanup_interval:
            return

        expired_tracks = [
            tid
            for tid, data in self.track_history.items()
            if now - data["last_seen"] > self.id_max_age
        ]
        for tid in expired_tracks:
            del self.track_history[tid]

        expired_counts = [
            tid
            for tid, last_seen in self.counted_ids.items()
            if now - last_seen > self.id_max_age
        ]
        for tid in expired_counts:
            del self.counted_ids[tid]

        if expired_tracks or expired_counts:
            logger.info(
                f"Cleaned up {len(expired_tracks)} stale baggage tracks and {len(expired_counts)} count markers."
            )

        self.last_cleanup_time = now

    def predict(self, frame):
        """
        Runs baggage inference with tracking on a single frame.
        Returns dict containing detections list, total count, and line_x.
        """
        if frame is None:
            return {
                "detections": [],
                "count": self.total_count,
                "line_x": self.line_ratio,
            }

        self._cleanup_tracking_data()

        inf_frame = cv2.resize(frame, (512, 512))
        height, width = inf_frame.shape[:2]
        line_x = int(width * self.line_ratio)

        try:
            results = self._call(
                self.model.track,
                inf_frame,
                imgsz=512,
                persist=True,
                tracker="bytetrack.yaml",
                verbose=False,
                device=self.device,
            )
        except Exception as e:
            if self.device != "cpu" and self.allow_cpu_fallback:
                logger.warning(
                    f"Baggage inference failed on {self.device}: {e}. Falling back to CPU..."
                )
                self.device = "cpu"
                results = self._call(
                    self.model.track,
                    inf_frame,
                    imgsz=512,
                    persist=True,
                    tracker="bytetrack.yaml",
                    verbose=False,
                    device="cpu",
                )
            else:
                logger.error(f"Baggage inference failed on device {self.device}: {e}")
                return {
                    "detections": [],
                    "count": self.total_count,
                    "line_x": self.line_ratio,
                }

        result = results[0]
        detections = []
        now = time.time()

        if result.boxes is not None:
            for box in result.boxes:
                class_id = int(box.cls[0])
                class_name = (
                    result.names[class_id]
                    if result.names and class_id in result.names
                    else "baggage"
                )
                confidence = float(box.conf[0])

                if confidence < self.conf_thres:
                    continue

                x1, y1, x2, y2 = box.xyxy[0].tolist()
                cx = (x1 + x2) / 2.0
                cy = (y1 + y2) / 2.0

                is_new_baggage = False

                if box.id is not None:
                    track_id = int(box.id.item())

                    if track_id not in self.counted_ids:
                        if track_id in self.track_history:
                            prev_x, _ = self.track_history[track_id]["pos"]
                            if (prev_x < line_x <= cx) or (prev_x > line_x >= cx):
                                self.total_count += 1
                                self.counted_ids[track_id] = now
                                is_new_baggage = True

                    self.track_history[track_id] = {"pos": (cx, cy), "last_seen": now}
                    if track_id in self.counted_ids:
                        self.counted_ids[track_id] = now

                norm_bbox = [
                    x1 / width,
                    y1 / height,
                    (x2 - x1) / width,
                    (y2 - y1) / height,
                ]

                detections.append(
                    {
                        "class": class_name,
                        "confidence": confidence,
                        "bbox": norm_bbox,
                        "is_new": is_new_baggage,
                        "track_id": int(box.id.item()) if box.id is not None else -1,
                    }
                )

        return {
            "detections": detections,
            "count": self.total_count,
            "line_x": self.line_ratio,
        }

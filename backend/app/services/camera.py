import cv2
import threading
import time
from app.core.logger import get_logger

logger = get_logger("Camera")

cv2.setNumThreads(1)


class Camera:
    def __init__(self, source=0, config_manager=None):
        self.source = source
        self.config = config_manager

        self.lock = threading.Lock()
        self.last_frame = None
        self.last_frame_sequence = 0
        self.running = True
        self.metrics_started_at = time.monotonic()
        self.capture_count = 0
        self.preview_count = 0
        # Preview State
        self.preview_lock = threading.Lock()
        self.preview_frame = None
        self.preview_clients = 0
        self.preview_fps = 15
        self.preview_quality = 80

        # Snapshot State
        self.snapshot_enabled = False
        self.snapshot_callback = None
        self.snapshot_interval = 1.0
        # Initialize camera safely
        self.cap = self._open_capture(self.source)

        # Isolate capture from slower snapshot and preview work.
        self.thread = threading.Thread(target=self._update, daemon=True)
        self.snapshot_thread = threading.Thread(target=self._snapshot_loop, daemon=True)
        self.preview_thread = threading.Thread(target=self._preview_loop, daemon=True)
        self.thread.start()
        self.snapshot_thread.start()
        self.preview_thread.start()

    def _open_capture(self, source):
        src = int(source) if str(source).isdigit() else source
        cap = cv2.VideoCapture(src)

        if not cap.isOpened():
            cap.release()
            raise RuntimeError(f"Failed to open video source: {source}")

        # predefined width x height
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        native_fps = cap.get(cv2.CAP_PROP_FPS)
        if native_fps <= 0:
            native_fps = 30.0

        self.native_fps = native_fps
        logger.info(f"Camera opened. Hardware FPS: {self.native_fps}")

        return cap

    def set_source(self, source):
        if str(source) == str(self.source):
            return

        logger.info(f"Changing camera source to: {source}")

        with self.lock:
            try:
                new_cap = self._open_capture(source)
            except RuntimeError as e:
                logger.error(str(e))
                return  # keep old camera

            old_cap = self.cap
            self.cap = new_cap
            self.source = source

            if old_cap:
                old_cap.release()

            logger.info(f"New source hardware FPS: {self.native_fps}")

    def set_snapshot_config(self, enabled=True, callback=None):
        self.snapshot_enabled = enabled
        if callback:
            self.snapshot_callback = callback

    def _snapshot_loop(self):
        while self.running:
            if not self.snapshot_enabled or not self.snapshot_callback:
                time.sleep(0.5)
                continue
            frame = self.get_raw_frame()
            if frame is not None:
                try:
                    self.snapshot_callback(frame)
                except Exception as e:
                    logger.error(f"Snapshot callback error: {e}")
            time.sleep(self.snapshot_interval)

    def _update(self):
        while self.running:
            started_at = time.monotonic()
            with self.lock:
                cap = self.cap
                if cap is None:
                    time.sleep(0.1)
                    continue
                ret, frame = cap.read()

            if not ret:
                time.sleep(0.1)
                continue

            with self.lock:
                self.last_frame = frame
                self.last_frame_sequence += 1
                self.capture_count += 1

            native_fps = float(getattr(self, "native_fps", 30.0) or 30.0)
            cap_interval = 1.0 / max(1.0, native_fps)
            remaining = cap_interval - (time.monotonic() - started_at)
            time.sleep(max(0.005, remaining))

    def _preview_loop(self):
        last_sequence = -1

        while self.running:
            interval = 1.0 / self.preview_fps
            started_at = time.monotonic()
            with self.preview_lock:
                has_clients = self.preview_clients > 0
            if not has_clients:
                time.sleep(0.1)
                continue

            with self.lock:
                frame = self.last_frame
                sequence = self.last_frame_sequence

            if frame is not None and sequence != last_sequence:
                try:
                    ok, jpeg = cv2.imencode(
                        ".jpg",
                        frame,
                        [cv2.IMWRITE_JPEG_QUALITY, self.preview_quality],
                    )
                    if ok:
                        with self.preview_lock:
                            self.preview_frame = jpeg.tobytes()
                        self.preview_count += 1
                        last_sequence = sequence
                except Exception as e:
                    logger.error(f"Preview encoder error: {e}")

            remaining = interval - (time.monotonic() - started_at)
            if remaining > 0:
                time.sleep(remaining)

    def get_performance_stats(self):
        elapsed = max(0.001, time.monotonic() - self.metrics_started_at)
        return {
            "capture_fps": self.capture_count / elapsed,
            "preview_fps": self.preview_count / elapsed,
        }

    def get_frame(self):
        with self.preview_lock:
            return self.preview_frame

    def add_preview_client(self):
        with self.preview_lock:
            self.preview_clients += 1

    def remove_preview_client(self):
        with self.preview_lock:
            self.preview_clients = max(0, self.preview_clients - 1)

    def set_preview_fps(self, fps):
        self.preview_fps = max(5, min(15, int(fps)))

    def get_raw_frame(self):
        # VideoCapture returns a fresh ndarray and consumers do not mutate it.
        with self.lock:
            return self.last_frame

    def stop(self):
        logger.info("Stopping Camera service...")
        self.running = False

        for worker, name, timeout in (
            (self.thread, "capture", 2),
            (self.preview_thread, "preview", 2),
            (self.snapshot_thread, "snapshot", 2),
        ):
            if worker.is_alive():
                logger.info(f"Waiting for {name} thread to exit...")
                worker.join(timeout=timeout)

        with self.lock:
            if self.cap:
                self.cap.release()
                self.cap = None
        logger.info("Camera service stopped.")

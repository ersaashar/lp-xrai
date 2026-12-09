import asyncio
import threading
import time

import numpy as np

import app.core.state as state
from app.services.inference import run_inference, start_inference_loop


class _Detector:
    def __init__(self):
        self.active = 0
        self.max_active = 0
        self.lock = threading.Lock()

    def predict(self, _frame):
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        with self.lock:
            self.active -= 1
        return {"detections": [], "count": 0}


def test_inference_is_serialized_and_does_not_block_event_loop():
    async def scenario():
        detector = _Detector()
        previous = state.detector
        state.detector = detector
        heartbeat_count = 0

        async def heartbeat():
            nonlocal heartbeat_count
            for _ in range(8):
                await asyncio.sleep(0.01)
                heartbeat_count += 1

        frame = np.zeros((360, 640, 3), dtype=np.uint8)
        try:
            await asyncio.gather(
                run_inference(frame),
                run_inference(frame),
                heartbeat(),
            )
        finally:
            state.detector = previous

        assert detector.max_active == 1
        assert heartbeat_count == 8

    asyncio.run(scenario())


def test_inference_loop_mandatory_cooldown_and_pacing():
    timestamps = []

    class _MockConfig:
        def get(self, sec, key=None):
            if sec == "inference" and key == "fps_limit":
                return 5
            return {}

    class _MockCamera:
        def get_raw_frame(self):
            return np.zeros((100, 100, 3), dtype=np.uint8)

    class _PacedDetector:
        def predict(self, _frame):
            timestamps.append(time.monotonic())
            time.sleep(0.06)  # simulated inference
            return {"detections": [], "count": 0}

    class _MockClient:
        async def send_text(self, _msg):
            pass

    async def scenario():
        prev_config = state.config_manager
        prev_camera = state.camera
        prev_detector = state.detector
        prev_clients = set(state.connected_clients)

        client = _MockClient()
        state.config_manager = _MockConfig()
        state.camera = _MockCamera()
        state.detector = _PacedDetector()
        state.connected_clients.add(client)

        task = asyncio.create_task(start_inference_loop())
        try:
            await asyncio.sleep(0.5)
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            state.config_manager = prev_config
            state.camera = prev_camera
            state.detector = prev_detector
            state.connected_clients = prev_clients

        assert len(timestamps) >= 2
        intervals = [
            timestamps[i + 1] - timestamps[i] for i in range(len(timestamps) - 1)
        ]
        # Target 5 FPS = 200ms interval. With 60ms inference, interval should be ~200ms.
        # Mandatory cooldown is at least 30ms sleep between frames.
        assert all(intv >= 0.08 for intv in intervals)

    asyncio.run(scenario())

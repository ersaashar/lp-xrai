import threading
import time
import numpy as np
from unittest import mock
from app.services.camera import Camera


def _camera():
    instance = Camera.__new__(Camera)
    instance.running = True
    instance.lock = threading.Lock()
    instance.preview_lock = threading.Lock()
    instance.last_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    instance.last_frame_sequence = 0
    instance.snapshot_enabled = False
    instance.snapshot_callback = None
    instance.snapshot_interval = 0.1  # fast for test
    instance.preview_clients = 0
    instance.preview_frame = None
    return instance


def test_snapshot_loop_calls_callback():
    instance = _camera()
    instance.snapshot_enabled = True
    received = []
    instance.snapshot_callback = lambda frame: received.append(frame)

    t = threading.Thread(target=instance._snapshot_loop, daemon=True)
    t.start()
    time.sleep(0.35)
    instance.running = False
    t.join(timeout=2)

    assert len(received) >= 2
    assert received[0].shape == (720, 1280, 3)


def test_snapshot_disabled_does_not_call_callback():
    instance = _camera()
    instance.snapshot_enabled = False
    callback = mock.Mock()
    instance.snapshot_callback = callback

    t = threading.Thread(target=instance._snapshot_loop, daemon=True)
    t.start()
    time.sleep(0.3)
    instance.running = False
    t.join(timeout=2)

    callback.assert_not_called()


def test_preview_clients_reuse_cached_jpeg():
    instance = _camera()
    instance.preview_frame = b"cached-frame"
    first = instance.get_frame()
    second = instance.get_frame()
    assert first is second

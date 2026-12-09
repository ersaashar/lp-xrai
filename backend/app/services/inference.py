import asyncio
import json
import time
from collections import deque
import app.core.state as state
from app.core.logger import get_logger
from app.services.resources import collect_resource_snapshot
from starlette.websockets import WebSocketDisconnect

logger = get_logger("InferenceService")

_inference_lock = asyncio.Lock()
_inference_started_at = time.monotonic()
_inference_latencies = deque(maxlen=300)
_inference_timestamps = deque()


async def run_inference(frame):
    """Run serialized detector call(s) without blocking the event loop."""
    if frame is None:
        return {
            "detections": [],
            "count": 0,
            "line_x": 0.5,
            "baggage_detections": [],
            "baggage_count": 0,
            "show_baggage_boxes": True,
        }

    baggage_cfg = (
        (state.config_manager.get("baggage_detection") or {})
        if state.config_manager
        else {}
    )
    baggage_enabled = bool(baggage_cfg.get("enabled", False))
    show_baggage_boxes = bool(baggage_cfg.get("show_boxes", True))

    async with _inference_lock:
        started_at = time.monotonic()
        threat_result = {}
        if state.detector is not None:
            threat_result = await asyncio.to_thread(state.detector.predict, frame)

        baggage_result = None
        if baggage_enabled and state.baggage_detector is not None:
            baggage_result = await asyncio.to_thread(
                state.baggage_detector.predict, frame
            )

        completed_at = time.monotonic()
        _inference_latencies.append(completed_at - started_at)
        _inference_timestamps.append(completed_at)

        return {
            "detections": threat_result.get("detections", []),
            "count": threat_result.get("count", 0),
            "line_x": threat_result.get("line_x", 0.5),
            "baggage_detections": (
                baggage_result.get("detections", []) if baggage_result else []
            ),
            "baggage_count": baggage_result.get("count", 0) if baggage_result else 0,
            "show_baggage_boxes": show_baggage_boxes,
        }


def get_inference_performance_stats():
    now = time.monotonic()
    while _inference_timestamps and now - _inference_timestamps[0] > 60:
        _inference_timestamps.popleft()
    elapsed = max(0.001, min(60, now - _inference_started_at))
    latencies = sorted(_inference_latencies)
    if latencies:
        index = min(len(latencies) - 1, int(len(latencies) * 0.95))
        average_ms = sum(latencies) / len(latencies) * 1000
        p95_ms = latencies[index] * 1000
    else:
        average_ms = 0.0
        p95_ms = 0.0

    return {
        "inference_fps": len(_inference_timestamps) / elapsed,
        "average_inference_ms": average_ms,
        "p95_inference_ms": p95_ms,
    }


async def _broadcast(message: str):
    """Safely broadcast message to all connected clients."""
    if not state.connected_clients:
        return

    dead_clients = set()

    for client in list(state.connected_clients):
        try:
            await client.send_text(message)
        except (WebSocketDisconnect, RuntimeError):
            dead_clients.add(client)
        except Exception as e:
            logger.debug(f"Unexpected websocket error: {e}")
            dead_clients.add(client)

    # Remove disconnected clients safely
    for client in dead_clients:
        state.connected_clients.discard(client)


async def start_inference_loop():
    """Single background loop for AI inference and auto-captures."""
    logger.info("Starting Central Inference Service...")

    next_inference_time = 0.0
    last_metrics_log = time.monotonic()

    while True:
        try:
            # Start inference only when at least one client is actively connected.
            # This prioritizes live-view attachment before prediction/autocapture.
            if not state.connected_clients:
                last_metrics_log = time.monotonic()
                await asyncio.sleep(0.1)
                continue

            if not state.config_manager:
                await asyncio.sleep(1)
                continue

            fps_limit = state.config_manager.get("inference", "fps_limit") or 5
            fps_limit = max(1, min(10, int(fps_limit)))
            interval = 1.0 / fps_limit

            current_time = time.monotonic()
            if current_time < next_inference_time:
                await asyncio.sleep(min(0.01, next_inference_time - current_time))
                continue

            frame_processed = False
            if state.camera and (state.detector or state.baggage_detector):
                frame = state.camera.get_raw_frame()

                if frame is not None:
                    inference_started_at = time.monotonic()
                    results = await run_inference(frame)
                    elapsed = time.monotonic() - inference_started_at
                    # Auto-Capture Logic
                    new_threats = [
                        d for d in results.get("detections", []) if d.get("is_new")
                    ]

                    if new_threats and state.storage:
                        logger.info(
                            f"Auto-Capture Triggered: {len(new_threats)} new threat(s)"
                        )

                        filename = await asyncio.to_thread(
                            state.storage.save_capture,
                            frame,
                            results.get("detections", []),
                            capture_type="auto",
                        )

                        notification_msg = json.dumps(
                            {
                                "type": "notification",
                                "message": f"Auto-Captured: {filename}",
                            }
                        )

                        await _broadcast(notification_msg)

                    # Auto-Capture Logic (Baggage)
                    new_baggage = [
                        d
                        for d in results.get("baggage_detections", [])
                        if d.get("is_new")
                    ]

                    if new_baggage and state.storage:
                        logger.info(
                            f"Auto-Capture Baggage Triggered: {len(new_baggage)} new baggage item(s)"
                        )

                        filename = await asyncio.to_thread(
                            state.storage.save_baggage_capture,
                            frame,
                            results.get("baggage_detections", []),
                            capture_type="auto",
                        )

                        notification_msg = json.dumps(
                            {
                                "type": "notification",
                                "message": f"Auto-Captured Baggage: {filename}",
                            }
                        )

                        await _broadcast(notification_msg)

                    # Broadcast Detections
                    await _broadcast(json.dumps(results))

                    cooldown = 0.03
                    try:
                        res = collect_resource_snapshot()
                        if res.get("system_cpu_percent", 0.0) > 85.0:
                            cooldown += 0.05
                    except Exception:
                        pass

                    sleep_duration = max(cooldown, interval - elapsed)
                    next_inference_time = time.monotonic() + max(
                        0.0, interval - elapsed
                    )
                    await asyncio.sleep(sleep_duration)
                    frame_processed = True

            if time.monotonic() - last_metrics_log >= 60:
                inference_stats = get_inference_performance_stats()
                camera_stats = (
                    state.camera.get_performance_stats() if state.camera else {}
                )
                if state.camera:
                    target_preview_fps = (
                        8 if inference_stats["inference_fps"] < 5 else 15
                    )
                    state.camera.set_preview_fps(target_preview_fps)
                logger.info(
                    "PIPELINE | "
                    f"Inference: {inference_stats['inference_fps']:.1f} FPS "
                    f"(avg={inference_stats['average_inference_ms']:.0f}ms, "
                    f"p95={inference_stats['p95_inference_ms']:.0f}ms) | "
                    f"Capture: {camera_stats.get('capture_fps', 0):.1f} FPS | "
                    f"Preview: {camera_stats.get('preview_fps', 0):.1f} FPS"
                )
                last_metrics_log = time.monotonic()

            if not frame_processed:
                await asyncio.sleep(0.01)
        except Exception as e:
            logger.error(f"Inference Service Error: {e}")
            await asyncio.sleep(1)

import asyncio
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

import app.core.state as state
from app.core.local_auth import (
    TOKEN_HEADER,
    origin_allowed,
    websocket_authorized,
)
from app.core.logger import get_logger
from app.services.inference import run_inference

logger = get_logger("InferenceAPI")
router = APIRouter(tags=["Inference"])


@router.websocket("/ws/inference")
async def websocket_inference(websocket: WebSocket):
    provided = websocket.headers.get(TOKEN_HEADER) or websocket.query_params.get(
        "token"
    )
    if not origin_allowed(websocket.headers.get("origin")) or not (
        websocket_authorized(provided)
    ):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    state.connected_clients.add(websocket)
    logger.info(f"Client connected. Total: {len(state.connected_clients)}")

    try:
        while True:
            try:
                data_str = await asyncio.wait_for(websocket.receive_text(), timeout=0.1)
                data = json.loads(data_str)
                command = data.get("command")

                if command in ["capture", "capture_sanggah"]:
                    capture_type = "manual" if command == "capture" else "sanggah"
                    logger.info(f"Manual capture command: {capture_type}")

                    camera = state.camera
                    storage = state.storage
                    if camera is None or storage is None:
                        await websocket.send_json(
                            {
                                "type": "notification",
                                "code": "capture_service_not_ready",
                                "message": "Capture failed: camera or storage is not ready.",
                            }
                        )
                        continue

                    frame = camera.get_raw_frame()
                    if frame is None:
                        await websocket.send_json(
                            {
                                "type": "notification",
                                "code": "capture_no_frame",
                                "message": "Capture failed: no camera frame available.",
                            }
                        )
                        continue

                    current_results = await run_inference(frame)
                    filename = await asyncio.to_thread(
                        storage.save_capture,
                        frame,
                        current_results.get("detections", []),
                        capture_type=capture_type,
                    )
                    await websocket.send_json(
                        {
                            "type": "notification",
                            "code": "capture_saved",
                            "message": f"Capture Saved: {filename}",
                        }
                    )
            except (asyncio.TimeoutError, RuntimeError):
                pass

            await asyncio.sleep(0.01)

    except WebSocketDisconnect:
        state.connected_clients.discard(websocket)
        logger.info(f"Client disconnected. Remaining: {len(state.connected_clients)}")
    except Exception as e:
        state.connected_clients.discard(websocket)
        logger.error(f"WebSocket Error: {e}")

from fastapi import APIRouter
from fastapi.responses import StreamingResponse
import app.core.state as state
import time


router = APIRouter(tags=["Streaming"])


def gen_frames():
    """Video streaming generator function."""
    camera = state.camera
    if camera is None:
        return

    camera.add_preview_client()
    try:
        while True:
            frame_bytes = camera.get_frame()
            if frame_bytes:
                yield (
                    b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
                    + frame_bytes
                    + b"\r\n"
                )
                time.sleep(1 / camera.preview_fps)
            else:
                time.sleep(0.01)
    finally:
        camera.remove_preview_client()


@router.get("/video_feed")
def video_feed():
    """MJPEG Stream endpoint for the frontend."""
    return StreamingResponse(
        gen_frames(), media_type="multipart/x-mixed-replace; boundary=frame"
    )


@router.get("/api/ping")
def ping():
    return {"status": "ok"}

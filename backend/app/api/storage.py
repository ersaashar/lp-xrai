from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from typing import List, Optional

import app.core.state as state

router = APIRouter(prefix="/api", tags=["Storage"])


class UpdateMetadataRequest(BaseModel):
    ids: List[int]
    validity: Optional[str] = None
    detections: Optional[List[dict]] = None


class DuplicateBackfillStartRequest(BaseModel):
    force_resync: bool = False


@router.put("/captures/metadata")
def update_metadata(request: UpdateMetadataRequest):
    if not state.storage:
        raise HTTPException(status_code=500, detail="Storage not initialized")
    success = state.storage.update_metadata(
        request.ids, request.validity, request.detections
    )
    if success:
        return {"status": "ok", "updated_count": len(request.ids)}
    else:
        raise HTTPException(status_code=500, detail="Failed to update metadata")


@router.get("/captures")
def list_captures():
    if not state.storage:
        return []
    return state.storage.list_captures()


@router.get("/baggage")
def list_baggage():
    if not state.storage:
        return []
    return state.storage.list_baggage()


@router.post("/captures/duplicate-tags/sync")
async def sync_duplicate_tags():
    if not state.duplicate_sync:
        raise HTTPException(
            status_code=503, detail="Duplicate sync service unavailable"
        )

    try:
        result = state.duplicate_sync.sync_last_days(7)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Duplicate sync failed: {e}")


@router.post("/captures/duplicate-tags/backfill/start")
async def start_duplicate_tags_backfill(payload: DuplicateBackfillStartRequest):
    if not state.duplicate_backfill:
        raise HTTPException(
            status_code=503, detail="Duplicate backfill service unavailable"
        )
    try:
        return await state.duplicate_backfill.start(force_resync=payload.force_resync)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Backfill start failed: {e}")


@router.get("/captures/duplicate-tags/backfill/status")
async def duplicate_tags_backfill_status():
    if not state.duplicate_backfill:
        raise HTTPException(
            status_code=503, detail="Duplicate backfill service unavailable"
        )
    return state.duplicate_backfill.status_payload()


@router.post("/captures/duplicate-tags/backfill/cancel")
async def cancel_duplicate_tags_backfill():
    if not state.duplicate_backfill:
        raise HTTPException(
            status_code=503, detail="Duplicate backfill service unavailable"
        )
    return await state.duplicate_backfill.cancel()


@router.post("/sync/retry")
def retry_sync():
    if not state.storage:
        raise HTTPException(status_code=500, detail="Storage not initialized")

    success, result = state.storage.retry_sync()
    if success:
        return {
            "status": "ok",
            "message": f"Rescheduled {result} items for sync",
        }
    else:
        return {"status": "error", "message": result}


@router.get("/sync/stats")
def get_sync_stats():
    if not state.storage:
        raise HTTPException(status_code=500, detail="Storage not initialized")

    stats = state.storage.get_sync_stats()
    if stats:
        return stats
    else:
        raise HTTPException(status_code=500, detail="Failed to get sync stats")


@router.get("/captures/image/{file_path:path}")
def get_capture_image(file_path: str):
    if not state.storage:
        raise HTTPException(status_code=500, detail="Storage not initialized")

    abs_path = state.storage.resolve_capture_path(file_path)
    if not abs_path:
        raise HTTPException(
            status_code=404, detail="Capture not found or access denied"
        )

    response = FileResponse(abs_path)
    response.headers["Access-Control-Allow-Origin"] = "*"
    return response

from fastapi import APIRouter, HTTPException

import app.core.state as state

router = APIRouter(prefix="/api", tags=["Monitoring"])


@router.get("/monitoring/status")
async def get_monitoring_status():
    if not state.monitoring:
        raise HTTPException(status_code=503, detail="Monitoring service unavailable")
    return state.monitoring.get_status()

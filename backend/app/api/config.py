from fastapi import APIRouter, HTTPException
from typing import Any, Dict
import asyncio
import requests
import app.core.state as state
from app.core.logger import get_logger
from app.core.config import MODELS_DIR, build_middleware_url
from app.services.transactions_sync import get_transactions_sync_status

logger = get_logger("ConfigAPI")
router = APIRouter(prefix="/api", tags=["Config"])


def _resolve_cloud_config() -> tuple[str, str]:
    if not state.config_manager:
        raise HTTPException(status_code=503, detail="Config service unavailable")
    credentials = state.config_manager.get_middleware_credentials()
    if not credentials:
        raise HTTPException(status_code=503, detail="middleware_not_configured")
    return credentials


def _extract_upstream_detail(response: requests.Response) -> str:
    try:
        payload = response.json()
        detail = payload.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail
    except Exception:
        pass
    return "upstream_unavailable"


def _post_upstream(
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any],
    timeout: int = 5,
) -> requests.Response:
    return requests.post(url, headers=headers, json=json_body, timeout=timeout)


@router.get("/config")
async def get_config():
    """Returns the current configuration."""
    payload = dict(state.config_manager.config)
    payload["middleware_configured"] = bool(
        state.config_manager.get_middleware_credentials()
    )
    if state.detector and hasattr(state.detector, "get_model_metadata"):
        payload["model_metadata"] = state.detector.get_model_metadata()
    else:
        payload["model_metadata"] = {
            "model_name": None,
            "description": None,
            "date": None,
        }
    if state.baggage_detector and hasattr(state.baggage_detector, "get_model_metadata"):
        payload["baggage_model_metadata"] = state.baggage_detector.get_model_metadata()
    else:
        payload["baggage_model_metadata"] = {
            "model_name": None,
            "description": None,
            "date": None,
        }
    return payload


@router.get("/models")
async def list_models():
    """Returns available model folders under MODELS_DIR."""
    from app.services.detector import load_model_metadata

    models = []
    try:
        for model_dir in sorted(MODELS_DIR.iterdir()):
            if not model_dir.is_dir():
                continue
            if not (model_dir / "metadata.yaml").exists():
                continue
            metadata = load_model_metadata(str(model_dir))
            models.append(
                {
                    "path": str(model_dir.resolve()),
                    "folder_name": model_dir.name,
                    "model_name": metadata.get("model_name"),
                    "description": metadata.get("description"),
                    "date": metadata.get("date"),
                }
            )
        return {"models": models}
    except Exception as e:
        logger.error(f"Failed to list models: {e}")
        raise HTTPException(status_code=500, detail="Failed to list models")


@router.post("/config")
async def update_config(new_config: Dict[str, Any]):
    """Updates the configuration and applies changes to running services."""
    if "updates" in new_config:
        updates = new_config["updates"]
        if not isinstance(updates, dict) or (
            "auto_check" in updates and not isinstance(updates["auto_check"], bool)
        ):
            raise HTTPException(
                status_code=422, detail="updates.auto_check must be a boolean"
            )
    try:
        from app.services.detector import Detector

        # Authentication mode is deployment-controlled through config.json and
        # intentionally cannot be changed by the runtime Settings API.
        new_config = dict(new_config)
        if "auth" in new_config:
            new_config.pop("auth")
            logger.info(
                "Ignored runtime auth update; change auth.mode in config.json and restart"
            )

        old_model_path = state.config_manager.get("inference", "model_path")
        old_processor = state.config_manager.get("inference", "processor") or "auto"
        requested_inference = (
            new_config.get("inference")
            if isinstance(new_config.get("inference"), dict)
            else {}
        )
        requested_model_path = requested_inference.get("model_path")
        requested_processor = requested_inference.get("processor")
        model_path_changed = (
            requested_model_path is not None and requested_model_path != old_model_path
        )
        processor_changed = (
            requested_processor is not None and requested_processor != old_processor
        )

        new_detector = None
        if model_path_changed or processor_changed:
            next_model_path = requested_model_path or old_model_path
            next_processor = requested_processor or old_processor
            gpu_unavailable = bool(
                state.config_manager.get("inference", "gpu_unavailable")
            )
            new_detector = await asyncio.to_thread(
                Detector,
                next_model_path,
                processor=next_processor,
                gpu_unavailable=gpu_unavailable,
            )
            await asyncio.to_thread(
                new_detector.warmup,
                lambda: state.config_manager.update(
                    {"inference": {"gpu_unavailable": True}}
                ),
            )

        state.config_manager.update(new_config)

        if "camera" in new_config and state.camera:
            if "source" in new_config["camera"]:
                state.camera.set_source(new_config["camera"]["source"])

        if (model_path_changed or processor_changed) and new_detector:
            active_conf = state.config_manager.get("inference", "confidence_threshold")
            active_line = state.config_manager.get("tracking", "line_position")
            new_detector.set_settings(conf_thres=active_conf, line_ratio=active_line)
            state.detector = new_detector
            logger.info(
                "Detector hot-swapped: "
                f"model={new_detector.model_path_resolved}, "
                f"processor={new_detector.processor}"
            )

        if state.detector:
            if "inference" in new_config:
                conf = new_config["inference"].get("confidence_threshold")
                state.detector.set_settings(conf_thres=conf)

            if "tracking" in new_config:
                line_pos = new_config["tracking"].get("line_position")
                state.detector.set_settings(line_ratio=line_pos)

        if "snapshot" in new_config and state.camera:
            snap_cfg = new_config["snapshot"]
            enabled = snap_cfg.get("enabled", True)
            state.camera.set_snapshot_config(enabled=enabled)

        if "baggage_detection" in new_config:
            baggage_cfg = new_config["baggage_detection"]
            is_enabled = baggage_cfg.get("enabled")
            if is_enabled and state.baggage_detector is None:
                from app.services.baggage_detector import BaggageDetector
                from app.core.config import BAGGAGE_MODEL_PATH

                b_path = state.config_manager.get(
                    "baggage_detection", "model_path"
                ) or str(BAGGAGE_MODEL_PATH)
                b_proc = state.config_manager.get("inference", "processor") or "auto"
                gpu_unavailable = bool(
                    state.config_manager.get("inference", "gpu_unavailable")
                )
                new_baggage_detector = await asyncio.to_thread(
                    BaggageDetector,
                    b_path,
                    processor=b_proc,
                    gpu_unavailable=gpu_unavailable,
                )
                # Warm up before assigning; the inference loop calls it every frame.
                await asyncio.to_thread(
                    new_baggage_detector.warmup,
                    lambda: state.config_manager.update(
                        {"inference": {"gpu_unavailable": True}}
                    ),
                )
                state.baggage_detector = new_baggage_detector

            if state.baggage_detector:
                b_conf = baggage_cfg.get("confidence_threshold")
                b_line = new_config.get("tracking", {}).get("line_position")
                state.baggage_detector.set_settings(
                    conf_thres=b_conf, line_ratio=b_line
                )
        elif "tracking" in new_config and state.baggage_detector:
            line_pos = new_config["tracking"].get("line_position")
            state.baggage_detector.set_settings(line_ratio=line_pos)

        logger.info("Configuration updated and applied successfully")
        return {"status": "ok", "message": "Settings updated"}
    except Exception as e:
        logger.error(f"Failed to update config: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/config/pics")
def get_allowed_pics():
    if not state.storage:
        raise HTTPException(status_code=503, detail="Storage not initialized")

    pics = state.storage.list_avsec_pic_cache(active_only=True)
    return {
        "status": "success",
        "pics": pics,
        "sync_status": state.storage.get_avsec_pic_cache_meta("last_sync_status"),
        "synced_at": state.storage.get_avsec_pic_cache_meta("last_synced_at"),
    }


@router.get("/config/transactions-sync-status")
def get_transactions_sync_meta():
    if not state.storage:
        raise HTTPException(status_code=503, detail="Storage not initialized")
    return {
        "status": "success",
        "sync": get_transactions_sync_status(state.storage),
    }


@router.post("/auth/operator/init")
async def auth_operator_init(payload: Dict[str, Any]):
    middleware_url, api_key = _resolve_cloud_config()
    try:
        url = build_middleware_url(middleware_url, "api/v1/auth/operator/init")
        resp = await asyncio.to_thread(
            _post_upstream,
            url,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json_body=payload,
            timeout=5,
        )
    except requests.RequestException as e:
        raise HTTPException(status_code=502, detail=f"upstream_unavailable: {e}")
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=resp.status_code, detail=_extract_upstream_detail(resp)
        )
    return resp.json()


@router.post("/auth/operator/verify")
async def auth_operator_verify(payload: Dict[str, Any]):
    middleware_url, api_key = _resolve_cloud_config()
    try:
        url = build_middleware_url(middleware_url, "api/v1/auth/operator/verify")
        resp = await asyncio.to_thread(
            _post_upstream,
            url,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json_body=payload,
            timeout=5,
        )
    except requests.RequestException as e:
        raise HTTPException(status_code=502, detail=f"upstream_unavailable: {e}")
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=resp.status_code, detail=_extract_upstream_detail(resp)
        )
    return resp.json()


@router.post("/auth/operator/enroll/verify")
async def auth_operator_enroll_verify(payload: Dict[str, Any]):
    middleware_url, api_key = _resolve_cloud_config()
    try:
        url = build_middleware_url(middleware_url, "api/v1/auth/operator/enroll/verify")
        resp = await asyncio.to_thread(
            _post_upstream,
            url,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            json_body=payload,
            timeout=5,
        )
    except requests.RequestException as e:
        raise HTTPException(status_code=502, detail=f"upstream_unavailable: {e}")
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=resp.status_code, detail=_extract_upstream_detail(resp)
        )
    return resp.json()

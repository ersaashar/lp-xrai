import os
import sys
import asyncio
import signal
import threading
import time
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

# Environment Tweaks
os.environ["CUDA_VISIBLE_DEVICES"] = "-1"
os.environ["OPENVINO_DEVICE"] = "AUTO"
os.environ["KMP_BLOCKTIME"] = "0"
os.environ["OMP_WAIT_POLICY"] = "PASSIVE"
os.environ["OMP_NUM_THREADS"] = "2"
os.environ["MKL_NUM_THREADS"] = "2"
os.environ["OPENVINO_CPU_THREADS_NUM"] = "2"

# Core Imports
from app.core.config import ConfigManager, MODEL_PATH, BAGGAGE_MODEL_PATH, IS_FROZEN
from app.core.local_auth import (
    ALLOWED_ORIGINS,
    TOKEN_HEADER,
    client_token_valid,
    http_request_authorized,
    is_loopback_client,
)
from app.core.logger import get_logger
import app.core.state as state

# Service Imports
from app.services.camera import Camera
from app.services.storage import StorageManager
from app.services.detector import Detector
from app.services.baggage_detector import BaggageDetector
from app.services.uploader import Uploader
from app.services.monitoring import MonitoringService
from app.services.duplicate_sync import DuplicateTagSyncService
from app.services.duplicate_backfill import DuplicateBackfillService
from app.services.resources import collect_resource_snapshot
from app.services.inference import start_inference_loop
from app.services.middleware_client import startup_sync_avsec_pics_cache
from app.services.transactions_sync import (
    startup_sync_transactions,
    transactions_sync_loop,
)

# API Routers
from app.api.storage import router as storage_router
from app.api.config import router as config_router
from app.api.streaming import router as streaming_router
from app.api.inference import router as inference_router
from app.api.monitoring import router as monitoring_router

logger = get_logger("Main")


def _configure_camera_snapshot():
    if not state.camera or not state.config_manager:
        return

    def on_snapshot(frame):
        if state.storage:
            state.storage.save_snapshot(frame)

    snapshot_cfg = state.config_manager.get("snapshot") or {}
    state.camera.set_snapshot_config(
        enabled=snapshot_cfg.get("enabled", True),
        callback=on_snapshot,
    )


def initialize_camera() -> tuple[bool, str | None]:
    if not state.config_manager:
        return False, "config_unavailable"

    source = state.config_manager.get("camera", "source") or 1
    try:
        state.camera = Camera(source=source, config_manager=state.config_manager)
        _configure_camera_snapshot()
        logger.info(f"[Lifespan] Camera ready (source: {source})")
        return True, None
    except Exception as e:
        state.camera = None
        return False, str(e)


async def ensure_camera_ready_loop():
    last_error = None
    while True:
        try:
            if state.camera is None and state.config_manager:
                ok, err = initialize_camera()
                if not ok and err != last_error:
                    logger.warning(f"[CameraRetry] Camera not ready, will retry: {err}")
                    last_error = err
                elif ok:
                    last_error = None
            await asyncio.sleep(3)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"[CameraRetry] Unexpected error: {e}")
            await asyncio.sleep(3)


async def monitor_resources():
    while True:
        try:
            snapshot = collect_resource_snapshot()
            logger.info(
                "RESOURCE | RAM: "
                f"{snapshot['process_ram_mb']:.1f}MB ({snapshot['process_ram_percent']:.2f}%)"
                f" | System RAM: {snapshot['system_ram_percent']:.1f}%"
                f" | CPU: {snapshot['system_cpu_percent']:.1f}%"
            )
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Monitor Error: {e}")
        await asyncio.sleep(60)


async def janitor_loop():
    """Background task to clean up old synced snapshots and captures."""
    while True:
        try:
            if state.storage and state.config_manager:
                state.storage.retry_sync()

                snapshot_cfg = state.config_manager.get("snapshot") or {}
                snap_retention = snapshot_cfg.get("retention_days", 7)
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(
                    None, state.storage.cleanup_snapshots, snap_retention
                )
                await loop.run_in_executor(None, state.storage.cleanup_captures, 7)
                await loop.run_in_executor(None, state.storage.cleanup_baggage, 7)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Janitor Error: {e}")

        # Run every 6 hours
        await asyncio.sleep(6 * 3600)


async def startup_duplicate_sync():
    """
    Best-effort duplicate cache refresh.
    Never blocks startup and never raises outside this task.
    """
    if not state.duplicate_sync:
        return
    try:
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None, state.duplicate_sync.sync_last_days, 7
        )
        logger.info(f"[StartupDuplicateSync] {result}")
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.warning(f"[StartupDuplicateSync] Failed: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("--- [Lifespan] Starting XRAI Engine Initialization ---")
    # Clamp worker thread pools for lower-spec edge CPUs
    try:
        import cv2

        cv2.setNumThreads(1)
    except Exception as e:
        logger.warning(f"[Lifespan] cv2 thread clamp failed: {e}")

    try:
        import torch

        torch.set_num_threads(2)
    except Exception as e:
        logger.warning(f"[Lifespan] torch thread clamp failed: {e}")

    # Initialize Core
    state.config_manager = ConfigManager()
    logger.info("[Lifespan] ConfigManager initialized")
    if state.config_manager.get_middleware_credentials() is None:
        logger.warning(
            "[Lifespan] Middleware not configured: set XRAI_API_URL and XRAI_API_KEY environment variables"
        )

    # Initialize Services
    try:
        logger.info("[Lifespan] Initializing Storage...")
        state.storage = StorageManager(config_manager=state.config_manager)
        logger.info("[Lifespan] Storage ready")
    except Exception as e:
        logger.critical(f"[Lifespan] Storage failed: {e}")

    try:
        if state.storage and state.config_manager:
            credentials = state.config_manager.get_middleware_credentials()
            if credentials:
                middleware_url, middleware_key = credentials
                startup_sync_avsec_pics_cache(
                    storage=state.storage,
                    middleware_url=middleware_url,
                    middleware_key=middleware_key,
                )
            else:
                state.storage.set_avsec_pic_cache_meta("last_sync_status", "skipped")
                state.storage.set_avsec_pic_cache_meta(
                    "last_sync_error", "middleware_not_configured"
                )
    except Exception as e:
        logger.warning(f"[Lifespan] Startup AVSEC PIC sync failed: {e}")

    try:
        if state.storage and state.config_manager:
            tx_cfg = state.config_manager.get("transactions_sync") or {}
            tx_enabled = bool(tx_cfg.get("enabled", True))
            tx_batch_limit = int(tx_cfg.get("batch_limit", 200) or 200)
            if tx_enabled:
                startup_sync_transactions(
                    state.storage,
                    state.config_manager,
                    batch_limit=max(1, tx_batch_limit),
                )
            else:
                logger.info("[Lifespan] Transactions sync disabled by config")
    except Exception as e:
        logger.warning(f"[Lifespan] Startup transaction sync failed: {e}")

    try:
        logger.info("[Lifespan] Initializing Camera...")
        ok, err = initialize_camera()
        if not ok:
            logger.critical(f"[Lifespan] Camera failed: {err}")
    except Exception as e:
        logger.critical(f"[Lifespan] Camera failed: {e}")

    try:
        logger.info("[Lifespan] Initializing Detector (Loading AI Model)...")
        model_path = state.config_manager.get("inference", "model_path") or str(
            MODEL_PATH
        )
        processor = state.config_manager.get("inference", "processor") or "auto"
        gpu_unavailable = bool(state.config_manager.get("inference", "gpu_unavailable"))
        state.detector = Detector(
            model_path, processor=processor, gpu_unavailable=gpu_unavailable
        )
        await asyncio.to_thread(
            state.detector.warmup,
            lambda: state.config_manager.update(
                {"inference": {"gpu_unavailable": True}}
            ),
        )
        logger.info("[Lifespan] Detector ready")
    except Exception as e:
        logger.critical(f"[Lifespan] Detector failed: {e}")

    try:
        logger.info("[Lifespan] Initializing Baggage Detector...")
        baggage_cfg = state.config_manager.get("baggage_detection") or {}
        baggage_model_path = baggage_cfg.get("model_path") or str(BAGGAGE_MODEL_PATH)
        processor = state.config_manager.get("inference", "processor") or "auto"
        conf_thres = baggage_cfg.get("confidence_threshold", 0.25)
        gpu_unavailable = bool(state.config_manager.get("inference", "gpu_unavailable"))
        state.baggage_detector = BaggageDetector(
            baggage_model_path,
            processor=processor,
            gpu_unavailable=gpu_unavailable,
        )
        state.baggage_detector.set_settings(conf_thres=conf_thres)
        await asyncio.to_thread(
            state.baggage_detector.warmup,
            lambda: state.config_manager.update(
                {"inference": {"gpu_unavailable": True}}
            ),
        )
        logger.info("[Lifespan] Baggage Detector ready")
    except Exception as e:
        logger.warning(f"[Lifespan] Baggage Detector initialization failed: {e}")

    try:
        logger.info("[Lifespan] Initializing Uploader...")
        state.uploader = Uploader(state.config_manager)
        logger.info("[Lifespan] Uploader ready")
    except Exception as e:
        logger.error(f"[Lifespan] Uploader failed: {e}")

    try:
        logger.info("[Lifespan] Initializing Monitoring...")
        state.monitoring = MonitoringService(state.config_manager)
        logger.info("[Lifespan] Monitoring ready")
    except Exception as e:
        logger.error(f"[Lifespan] Monitoring failed: {e}")

    try:
        logger.info("[Lifespan] Initializing Duplicate Sync...")
        if state.storage and state.config_manager:
            state.duplicate_sync = DuplicateTagSyncService(
                config_manager=state.config_manager, storage=state.storage
            )
            state.duplicate_backfill = DuplicateBackfillService(
                storage=state.storage, duplicate_sync=state.duplicate_sync
            )
            logger.info("[Lifespan] Duplicate Sync ready")
    except Exception as e:
        logger.error(f"[Lifespan] Duplicate Sync failed: {e}")

    # Start Background Tasks
    logger.info("[Lifespan] Starting background tasks...")
    res_task = asyncio.create_task(monitor_resources())
    inf_task = asyncio.create_task(start_inference_loop())
    janitor_task = asyncio.create_task(janitor_loop())
    camera_retry_task = asyncio.create_task(ensure_camera_ready_loop())
    dup_sync_task = asyncio.create_task(startup_duplicate_sync())
    tx_cfg = state.config_manager.get("transactions_sync") or {}
    tx_enabled = bool(tx_cfg.get("enabled", True))
    tx_interval_seconds = int(tx_cfg.get("interval_seconds", 3600) or 3600)
    tx_batch_limit = int(tx_cfg.get("batch_limit", 200) or 200)
    tx_sync_task = None
    if tx_enabled:
        tx_sync_task = asyncio.create_task(
            transactions_sync_loop(
                state.storage,
                state.config_manager,
                interval_seconds=max(1, tx_interval_seconds),
                batch_limit=max(1, tx_batch_limit),
            )
        )

    logger.info("--- [Lifespan] XRAI Engine Initialization Complete ---")
    yield
    logger.info("--- [Lifespan] Shutting down XRAI Engine ---")

    if state.monitoring:
        state.monitoring.stop()
    if state.camera:
        state.camera.stop()

    res_task.cancel()
    inf_task.cancel()
    janitor_task.cancel()
    camera_retry_task.cancel()
    dup_sync_task.cancel()
    if tx_sync_task:
        tx_sync_task.cancel()
    await asyncio.gather(
        res_task,
        inf_task,
        janitor_task,
        camera_retry_task,
        dup_sync_task,
        *([tx_sync_task] if tx_sync_task else []),
        return_exceptions=True,
    )


# Shutdown Helper
def trigger_shutdown():
    """Logic to handle graceful shutdown, especially for packaged Windows apps."""
    time.sleep(0.5)
    logger.info("Graceful shutdown sequence initiated...")

    # 1. Manually stop the camera to close capture/snapshot threads and update DB
    # This is redundant with lifespan but critical if lifespan fails to trigger on Windows
    if state.camera:
        logger.info("Proactively stopping Camera service...")
        state.camera.stop()

    # 2. Trigger the system exit
    logger.info("Sending shutdown signal to process...")
    if sys.platform == "win32":
        # On Windows, we send a CTRL_BREAK_EVENT to ensure it bubbles up correctly
        os.kill(os.getpid(), signal.SIGTERM)
    else:
        os.kill(os.getpid(), signal.SIGINT)


# App Factory
app = FastAPI(lifespan=lifespan)


@app.post("/api/shutdown")
async def shutdown_server(request: Request):
    """Endpoint to trigger graceful shutdown from Electron."""
    if not is_loopback_client(request) or not client_token_valid(
        request.headers.get(TOKEN_HEADER)
    ):
        raise HTTPException(status_code=403, detail="forbidden")
    threading.Thread(target=trigger_shutdown, daemon=True).start()
    return {"status": "success", "message": "Backend shutting down..."}


# Development Cache Buster
@app.middleware("http")
async def add_no_cache_header(request, call_next):
    # Skip caching for dev environment
    response = await call_next(request)
    if not IS_FROZEN:
        response.headers["Cache-Control"] = (
            "no-store, no-cache, must-revalidate, max-age=0"
        )
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def require_local_token(request: Request, call_next):
    """Reject local API calls that lack the Electron launch token."""
    if not http_request_authorized(
        request.method, request.headers.get(TOKEN_HEADER), IS_FROZEN
    ):
        return JSONResponse({"detail": "forbidden"}, status_code=403)
    return await call_next(request)


# Routes
app.include_router(storage_router)
app.include_router(config_router)
app.include_router(streaming_router)
app.include_router(inference_router)
app.include_router(monitoring_router)


@app.get("/api/health")
async def health():
    services = {
        "camera": state.camera is not None,
        "storage": state.storage is not None,
        "detector": state.detector is not None,
        "uploader": state.uploader is not None,
        "monitoring": state.monitoring is not None,
    }
    ready = services["camera"] and services["storage"] and services["detector"]
    reasons = []

    if not services["camera"]:
        source = (
            state.config_manager.get("camera", "source")
            if state.config_manager
            else None
        )
        reasons.append(f"camera_unavailable(source={source})")
    if not services["storage"]:
        reasons.append("storage_unavailable")
    if not services["detector"]:
        reasons.append("detector_unavailable")

    # Warmup can silently drop a GPU target to CPU; surface what actually runs.
    processor = (
        state.config_manager.get("inference", "processor")
        if state.config_manager
        else None
    ) or "auto"
    device = getattr(state.detector, "device", None) if state.detector else None
    gpu_unavailable = bool(
        state.config_manager.get("inference", "gpu_unavailable")
        if state.config_manager
        else False
    )
    if device == "cpu" and processor in {"auto", "gpu"}:
        reasons.append(
            "inference_gpu_disabled" if gpu_unavailable else "inference_cpu_fallback"
        )

    return {
        "status": "ok" if ready else "degraded",
        "ready": ready,
        "version": os.getenv("XRAI_APP_VERSION", "dev").strip() or "dev",
        "services": services,
        "inference_device": device,
        "inference_processor": processor,
        "reasons": reasons,
    }


# Static Files (Web Hub)
if IS_FROZEN:
    # Check multiple possible locations for the 'dist' folder
    exe_dir = Path(sys.executable).parent.resolve()
    meipass_dir = Path(getattr(sys, "_MEIPASS", exe_dir)).resolve()

    possible_dists = [
        exe_dir / "dist",
        meipass_dir / "dist",
        exe_dir.parent / "dist",
    ]
    dist = next((p for p in possible_dists if p.exists()), exe_dir / "dist")
else:
    dist = (
        Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
    ).resolve()

if dist.exists():
    logger.info(f"Serving frontend from: {dist}")
    app.mount("/", StaticFiles(directory=str(dist), html=True), name="static")
else:
    logger.error(f"CRITICAL: Frontend dist directory NOT FOUND at {dist}")

    @app.get("/")
    def fallback():
        return {"error": "Frontend dist missing", "path": str(dist)}

import multiprocessing
import sys
import os

os.environ["TORCH_DISABLE_DYNAMO"] = "1"
os.environ["TORCHINDUCTOR_DISABLE"] = "1"
os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["KMP_BLOCKTIME"] = "0"
os.environ["OMP_WAIT_POLICY"] = "PASSIVE"
os.environ["OMP_NUM_THREADS"] = "2"
os.environ["MKL_NUM_THREADS"] = "2"
os.environ["OPENVINO_CPU_THREADS_NUM"] = "2"

# 1. MUST be at the very top for Nuitka + Multiprocessing
multiprocessing.freeze_support()


def setup_runtime_env():
    """Sets up paths and working directory when running as a compiled executable."""
    is_compiled = getattr(sys, "frozen", False) or "__compiled__" in globals()

    if is_compiled:
        if getattr(sys, "frozen", False):
            base_dir = os.path.dirname(sys.executable)
        else:
            base_dir = os.path.dirname(os.path.abspath(__file__))

        os.chdir(base_dir)

        if base_dir not in sys.path:
            sys.path.insert(0, base_dir)

    return is_compiled


if __name__ == "__main__":
    setup_runtime_env()

    from app.core.logger import get_logger

    logger = get_logger("Launcher")
    logger.info("=== LAUNCHER BOOTING ===")

    try:
        logger.info("Loading AI dependencies (Ultralytics/OpenVINO)...")

        import openvino as ov

        logger.info(f"OpenVINO Version: {ov.get_version()}")

        # Diagnostics: List available hardware
        core = ov.Core()
        devices = core.available_devices
        logger.info(f"OpenVINO Available Devices: {devices}")
        for d in devices:
            full_name = core.get_property(d, "FULL_DEVICE_NAME")
            logger.info(f"Device {d}: {full_name}")

        try:
            import cv2

            cv2.setNumThreads(1)
            import torch

            torch.set_num_threads(2)
            logger.info(
                f"Torch Version: {torch.__version__} (threads clamped to {torch.get_num_threads()})"
            )
        except Exception:
            logger.info("Torch not available (running without it)")
        logger.info("Initializing FastAPI application...")
        from app.main import app
        import uvicorn

        logger.info("Starting Uvicorn Server on 127.0.0.1:18000")
        uvicorn.run(
            app,
            host="127.0.0.1",
            port=18000,
            log_level="info",
            workers=1,
            loop="asyncio",
            lifespan="on",
        )
    except Exception as e:
        import traceback

        error_details = traceback.format_exc()
        logger.critical(f"FATAL BOOT ERROR: {e}")
        logger.critical(error_details)

        print("\n" + "!" * 60)
        print("CRITICAL ERROR DURING STARTUP:")
        print(error_details)
        print("!" * 60)
        input("\nPress Enter to exit...")

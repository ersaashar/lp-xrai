import getpass
import os
from pathlib import Path
import shutil

import psutil

from app.core.config import DATA_DIR


def resolve_windows_user() -> str:
    # ponytail: checks getpass and env vars; upgrade to win32api.GetUserNameEx if UPN required.
    try:
        user = getpass.getuser()
        if user:
            return str(user)
    except Exception:
        pass
    return os.environ.get("USERNAME") or os.environ.get("USER") or "unknown"


def collect_resource_snapshot(
    target_path: Path | str | None = None,
) -> dict[str, float]:
    process = psutil.Process(os.getpid())
    mem_info = process.memory_info()
    process_ram_mb = mem_info.rss / (1024 * 1024)

    system_mem = psutil.virtual_memory()
    system_ram_percent = float(system_mem.percent)
    system_cpu_percent = float(psutil.cpu_percent(interval=None))

    total_ram_bytes = float(system_mem.total) if system_mem.total else 0.0
    process_ram_percent = (
        (float(mem_info.rss) / total_ram_bytes * 100.0) if total_ram_bytes > 0 else 0.0
    )

    disk_total_gb = 0.0
    disk_used_gb = 0.0
    disk_free_gb = 0.0
    disk_used_percent = 0.0

    try:
        check_path = Path(target_path or DATA_DIR)
        if not check_path.exists():
            check_path = Path.cwd()
        usage = shutil.disk_usage(check_path)
        disk_total_gb = round(usage.total / (1024**3), 2)
        disk_used_gb = round(usage.used / (1024**3), 2)
        disk_free_gb = round(usage.free / (1024**3), 2)
        disk_used_percent = (
            round((usage.used / usage.total * 100.0), 2) if usage.total else 0.0
        )
    except Exception:
        pass

    return {
        "process_ram_mb": round(process_ram_mb, 2),
        "process_ram_percent": round(process_ram_percent, 2),
        "system_ram_percent": round(system_ram_percent, 2),
        "system_cpu_percent": round(system_cpu_percent, 2),
        "disk_total_gb": disk_total_gb,
        "disk_used_gb": disk_used_gb,
        "disk_free_gb": disk_free_gb,
        "disk_used_percent": disk_used_percent,
    }

import json
import ipaddress
import os
import re
import sys
from copy import deepcopy
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlsplit

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

from .logger import get_logger

logger = get_logger("ConfigManager")

IS_FROZEN = getattr(sys, "frozen", False) or "__compiled__" in globals()

if IS_FROZEN:
    logger.info("Environment: PRODUCTION (Frozen/Compiled)")
    DB_NAME = "xrai.db"

    # Use sys._MEIPASS for PyInstaller, or executable parent for Nuitka
    exe_dir = Path(sys.executable).parent.resolve()
    meipass_dir = Path(getattr(sys, "_MEIPASS", exe_dir)).resolve()

    logger.info(f"Executable Directory: {exe_dir}")
    logger.info(f"MEIPASS Directory: {meipass_dir}")

    # Search priority: meipass, then _internal subfolders, then exe folder
    possible_bases = [
        meipass_dir,
        meipass_dir / "_internal",
        exe_dir,
        exe_dir / "_internal",
        Path.cwd(),  # Fallback to current working directory
    ]

    BASE_DIR = meipass_dir  # Default fallback
    for p in possible_bases:
        if (p / "models").exists():
            BASE_DIR = p
            logger.info(f"Found 'models' directory at: {p}")
            break

    logger.info(f"Resolved BASE_DIR for assets: {BASE_DIR}")

    DATA_DIR = Path.home() / "Documents" / "xrai"
    MODELS_DIR = BASE_DIR / "models"

    CONFIG_PATH = DATA_DIR / "config.json"

else:
    logger.info("Environment: DEVELOPMENT (Source Code)")
    DB_NAME = "test.db"

    BASE_DIR = Path(__file__).resolve().parents[2]
    DATA_DIR = BASE_DIR / "data"
    MODELS_DIR = BASE_DIR / "models"

    CONFIG_PATH = BASE_DIR / "config.json"

logger.info(f"Data Directory: {DATA_DIR}")
logger.info(f"Database: {DB_NAME}")

try:
    logger.info(f"Verifying Data Directory: {DATA_DIR}")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    logger.info("Data Directory is ready.")
except Exception as e:
    logger.error(f"CRITICAL: Failed to create/access DATA_DIR: {e}")

CAPTURES_DIR = DATA_DIR / "captures"
RECORDINGS_DIR = DATA_DIR / "recordings"
SNAPSHOTS_DIR = DATA_DIR / "snapshots"
DB_DIR = DATA_DIR / "databases"
DB_PATH = DB_DIR / DB_NAME
MODEL_PATH = MODELS_DIR / "best_int8_openvino_model"
BAGGAGE_MODEL_PATH = MODELS_DIR / "baggage_int8_openvino_model"


def _find_model_dir(*preferred: str) -> Path:
    """Pick an existing OpenVINO export under models/ matching the given names.

    Model folders are versioned (best_int8_openvino_model7), so an exact name
    would miss them. Only same-prefix folders match; never another model.
    """
    for name in preferred:
        candidate = MODELS_DIR / name
        if any(candidate.glob("*.xml")):
            return candidate
    stem = preferred[0]
    try:
        for candidate in sorted(MODELS_DIR.iterdir()):
            if (
                candidate.is_dir()
                and candidate.name.startswith(stem)
                and any(candidate.glob("*.xml"))
            ):
                return candidate
    except OSError:
        pass
    return MODELS_DIR / preferred[0]


MODEL_PATH = _find_model_dir("best_int8_openvino_model", "best_int8_openvino_model7")
BAGGAGE_MODEL_PATH = _find_model_dir("baggage_int8_openvino_model")
if not BAGGAGE_MODEL_PATH.exists():
    _fallback_baggage = (
        BASE_DIR.parent / "xray-baggage" / "model" / "baggage_openvino_int8_model"
    )
    if _fallback_baggage.exists():
        BAGGAGE_MODEL_PATH = _fallback_baggage

try:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    logger.info("Subdirectories initialized.")
except Exception as e:
    logger.error(f"CRITICAL: Failed to create subdirectories: {e}")

DEFAULT_CONFIG = {
    "auth": {"mode": "online"},
    "updates": {"auto_check": False},
    "camera": {"source": 1, "width": 1280, "height": 720},
    "snapshot": {
        "enabled": True,
        "retention_days": 7,
        "jpeg_quality": 80,
    },
    "inference": {
        "model_path": str(MODEL_PATH),
        "processor": "auto",
        "confidence_threshold": 0.2,
        "fps_limit": 5,
        "gpu_unavailable": False,
    },
    "baggage_detection": {
        "enabled": True,
        "show_boxes": False,
        "confidence_threshold": 0.25,
        "model_path": str(BAGGAGE_MODEL_PATH),
        "trim_image": True,
        "trim_padding": 0,
    },
    "tracking": {"line_position": 0.5, "enabled": True},
    "device_info": {
        "hub_name": None,
        "machine_id": None,
        "timezone": "Asia/Jakarta",
        "pic_name": None,
    },
    "uploader": {
        "enabled": False,
        "mode": "realtime",
        "batch_schedule": "hourly",
        "daily_time": "00:00",
    },
    "transactions_sync": {
        "enabled": True,
        "interval_seconds": 3600,
        "batch_limit": 200,
    },
    "monitoring": {
        "interval_seconds": 30,
        "request_timeout_seconds": 5,
        "dark_threshold": 10.0,
        "dark_mean_threshold": 10.0,
        "dark_std_threshold": 8.0,
        "dark_pixel_ratio_threshold": 0.97,
        "consecutive_dark_frames": 3,
        "vpn_interface": "",
    },
}

AUTH_MODES = {"online", "disabled"}
PROCESSOR_MODES = {"auto", "gpu", "cpu"}


def normalize_auth_mode(value) -> str:
    """Fail closed when auth mode is missing or invalid."""
    if value == "disable":
        return "disabled"
    return value if value in AUTH_MODES else "online"


def normalize_processor_mode(value) -> str:
    """Use automatic processor selection when config is missing or invalid."""
    normalized = str(value or "").strip().lower()
    return normalized if normalized in PROCESSOR_MODES else "auto"


def normalize_device_name(value: str | None) -> str | None:
    """Replace non-alphanumeric characters (except underscores) with underscores, collapse runs, strip edges."""
    # ponytail: collapse runs and strip edges; add per-character whitelist if hyphen needed later
    if value is None:
        return None
    cleaned = re.sub(r"[^a-zA-Z0-9_]+", "_", str(value).strip())
    return cleaned.strip("_") or None


def get_hierarchical_path(date_obj):
    """Generates a hierarchical path: Year/Month/Week-N/Day"""
    year = date_obj.strftime("%Y")
    month = date_obj.strftime("%B")
    day = str(date_obj.day)
    week_num = (date_obj.day - 1) // 7 + 1
    week = f"Week-{week_num}"
    return Path(year) / month / week / day


def build_middleware_url(base_url: str | None, endpoint: str) -> str:
    if not base_url:
        return ""
    return f"{base_url.rstrip('/')}/{endpoint.strip().lstrip('/')}"


class ConfigManager:
    def __init__(self):
        self.config = deepcopy(DEFAULT_CONFIG)
        self.load()

    def get_middleware_credentials(self) -> tuple[str, str] | None:
        base = os.environ.get("XRAI_API_URL", "").strip().rstrip("/")
        key = os.environ.get("XRAI_API_KEY", "").strip()
        if not base or not key or "\\" in base or any(c.isspace() for c in base):
            return None
        if any(not 33 <= ord(c) <= 126 for c in key):
            return None
        try:
            parsed = urlsplit(base)
            if (
                parsed.scheme.lower() != "https"
                or not parsed.hostname
                or parsed.username is not None
                or parsed.password is not None
                or parsed.query
                or parsed.fragment
                or "?" in base
                or "#" in base
            ):
                return None
            port = parsed.port
            if port is not None and port == 0:
                return None
            host = parsed.hostname
            try:
                ipaddress.ip_address(host)
            except ValueError:
                labels = host.encode("idna").decode("ascii").rstrip(".").split(".")
                if any(
                    not re.fullmatch(
                        r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label
                    )
                    for label in labels
                ):
                    return None
        except (ValueError, UnicodeError):
            return None
        return base, key

    def get_now(self):
        """Returns current datetime object adjusted to the configured timezone."""
        tz_name = self.get("device_info", "timezone") or "UTC"

        if ZoneInfo is not None:
            try:
                return datetime.now(ZoneInfo(tz_name))
            except Exception as e:
                logger.error(f"Invalid timezone {tz_name}, falling back to UTC: {e}")

        return datetime.now(timezone.utc)

    def load(self):
        if not CONFIG_PATH.exists():
            self.save()
            return

        try:
            with open(CONFIG_PATH, "r") as f:
                saved = json.load(f)

            needs_save = "cloud" in saved
            if "updates" in saved:
                updates = saved["updates"]
                if not isinstance(updates, dict):
                    saved["updates"] = {"auto_check": False}
                    needs_save = True
                elif "auto_check" in updates and not isinstance(
                    updates["auto_check"], bool
                ):
                    updates["auto_check"] = False
                    needs_save = True

            # Migration: xray_machine_id -> machine_id
            if "device_info" in saved and isinstance(saved["device_info"], dict):
                if "xray_machine_id" in saved["device_info"]:
                    logger.info("Migrating 'xray_machine_id' to 'machine_id'")
                    saved["device_info"]["machine_id"] = saved["device_info"].pop(
                        "xray_machine_id"
                    )
                    needs_save = True

            for section, default_values in DEFAULT_CONFIG.items():
                if section not in saved:
                    needs_save = True
                    continue

                values = saved[section]
                if isinstance(default_values, dict):
                    if not isinstance(values, dict):
                        logger.warning(
                            f"Invalid {section} config format; using defaults"
                        )
                        needs_save = True
                        continue

                    if any(key not in values for key in default_values):
                        needs_save = True
                    self.config[section].update(values)
                else:
                    self.config[section] = values

            auth_mode = normalize_auth_mode(self.get("auth", "mode"))
            if auth_mode != self.get("auth", "mode"):
                needs_save = True
            self.config["auth"]["mode"] = auth_mode

            processor_mode = normalize_processor_mode(
                self.get("inference", "processor")
            )
            if processor_mode != self.get("inference", "processor"):
                needs_save = True
            self.config["inference"]["processor"] = processor_mode

            # Remembered GPU failure: only a real bool counts, anything else retries.
            gpu_unavailable = self.get("inference", "gpu_unavailable")
            if not isinstance(gpu_unavailable, bool):
                self.config["inference"]["gpu_unavailable"] = False
                needs_save = True

            device_info = self.config.get("device_info", {})
            for field in ("hub_name", "machine_id"):
                raw = device_info.get(field)
                if raw is not None:
                    normalized = normalize_device_name(raw)
                    if normalized != raw:
                        device_info[field] = normalized
                        needs_save = True

            if needs_save:
                self.save()
        except Exception as e:
            logger.error(f"Failed to load config: {e}")

    def save(self):
        with open(CONFIG_PATH, "w") as f:
            json.dump(self.config, f, indent=4)

    def get(self, section, key=None, default=None):
        """
        Retrieves a config value.
        If key is None, returns the entire section.
        """
        section_data = self.config.get(section, {})
        if key is None:
            return section_data
        return section_data.get(key, default)

    def update(self, new_config):
        """
        Updates config with new partial data.
        Example: {"inference": {"fps_limit": 5}}
        """
        for section, values in new_config.items():
            if section in self.config:
                if not isinstance(values, dict) or not isinstance(
                    self.config[section], dict
                ):
                    logger.warning(f"Ignoring invalid config section: {section}")
                    continue
                if section == "auth":
                    values = {
                        **values,
                        "mode": normalize_auth_mode(values.get("mode")),
                    }
                elif section == "inference" and "processor" in values:
                    values = {
                        **values,
                        "processor": normalize_processor_mode(values.get("processor")),
                    }
                elif section == "device_info":
                    values = dict(values)
                    for field in ("hub_name", "machine_id"):
                        if field in values and values[field] is not None:
                            values[field] = normalize_device_name(values[field])
                self.config[section].update(values)
        self.save()

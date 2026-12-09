import copy
from datetime import datetime
import ipaddress
import os
from pathlib import Path
import socket
import threading
import time
from typing import Any

import cv2
import numpy as np
import psutil
import requests
from app.core.logger import get_logger
from app.core.config import build_middleware_url
import app.core.state as state
from app.services.resources import (
    collect_resource_snapshot,
    resolve_windows_user,
)
from app.services.middleware_client import check_and_log_interception

logger = get_logger("Monitoring")


def resolve_vpn_ip(
    interface_override: str | None = None,
    vpn_subnets: tuple[str, ...] = ("10.0.0.0/8", "172.16.0.0/12"),
) -> str | None:
    """Resolve active Pritunl/OpenVPN/WireGuard IPv4 address on edge host."""
    # ponytail: inspects IPv4 only; add IPv6 if VPN dual-stack needed.
    try:
        addrs = psutil.net_if_addrs()
        stats = psutil.net_if_stats()

        def _is_up(name: str) -> bool:
            stat = stats.get(name)
            return bool(stat and stat.isup)

        def _extract_valid_ipv4(iface_addrs) -> list[ipaddress.IPv4Address]:
            valid: list[ipaddress.IPv4Address] = []
            for addr in iface_addrs:
                if getattr(addr, "family", None) != socket.AF_INET:
                    continue
                raw_addr = getattr(addr, "address", None)
                if not raw_addr:
                    continue
                try:
                    ip = ipaddress.ip_address(raw_addr)
                except ValueError:
                    continue
                if not isinstance(ip, ipaddress.IPv4Address):
                    continue
                if (
                    ip.is_loopback
                    or ip.is_link_local
                    or ip.is_unspecified
                    or ip.is_multicast
                ):
                    continue
                valid.append(ip)
            return valid

        # Tier 1: Adapter name matching
        override = (interface_override or "").strip()
        if override:
            override_lower = override.lower()
            matched_names = [name for name in addrs if override_lower in name.lower()]
            matched_names.sort(key=lambda n: not _is_up(n))
            for name in matched_names:
                for ip in _extract_valid_ipv4(addrs[name]):
                    return str(ip)
            return None

        vpn_keywords = ("pritunl", "openvpn", "wireguard", "wintun", "tun", "tap")
        matched_names = [
            name for name in addrs if any(kw in name.lower() for kw in vpn_keywords)
        ]
        matched_names.sort(key=lambda n: not _is_up(n))
        for name in matched_names:
            for ip in _extract_valid_ipv4(addrs[name]):
                return str(ip)

        # Tier 2: Subnet fallback on UP non-loopback adapters
        parsed_subnets = [ipaddress.ip_network(s, strict=False) for s in vpn_subnets]
        for name, iface_addrs in addrs.items():
            if not _is_up(name):
                continue
            for ip in _extract_valid_ipv4(iface_addrs):
                if any(ip in subnet for subnet in parsed_subnets):
                    return str(ip)

        return None
    except Exception as e:
        logger.debug(f"Failed to resolve VPN IP: {e}")
        return None


class MonitoringService:
    def __init__(self, config_manager):
        self.config = config_manager
        self.app_version = os.getenv("XRAI_APP_VERSION", "dev").strip() or "dev"
        self.running = False
        self.thread = None
        self.status_lock = threading.Lock()
        self.latest_status: dict[str, Any] = {
            "checks": {
                "xrai_app_health": False,
                "obs_running": False,
                "obs_virtual_camera_blackscreen": False,
            },
            "meta": {
                "camera_source": self.config.get("camera", "source"),
                "model_name": self._resolve_model_name(),
                "vpn_ip": None,
                "windows_user": None,
                "last_collected_at": None,
                "last_heartbeat_at": None,
                "last_error": None,
                "last_frame_stats": None,
            },
        }
        self.dark_streak = 0
        self.start()

    def _resolve_model_name(self) -> str | None:
        detector = state.detector
        if detector and hasattr(detector, "get_model_metadata"):
            try:
                model_name = (
                    detector.get_model_metadata().get("model_name") or ""
                ).strip()
                if model_name:
                    return model_name
            except Exception as e:
                logger.warning(f"Failed to read detector model metadata: {e}")

        model_path = (self.config.get("inference", "model_path") or "").strip()
        if not model_path:
            return None
        return Path(model_path).name or None

    def _resolve_vpn_ip(self) -> str | None:
        monitoring_cfg = self.config.get("monitoring")
        monitoring_cfg = monitoring_cfg if isinstance(monitoring_cfg, dict) else {}
        interface_override = (monitoring_cfg.get("vpn_interface") or "").strip() or None
        return resolve_vpn_ip(interface_override=interface_override)

    def _resolve_windows_user(self) -> str:
        return resolve_windows_user()

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()
        logger.info("Monitoring service started")

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        logger.info("Monitoring service stopped")

    def get_status(self):
        with self.status_lock:
            return copy.deepcopy(self.latest_status)

    def _worker(self):
        while self.running:
            try:
                cycle_start = time.monotonic()
                monitoring_cfg = self.config.get("monitoring") or {}
                interval_seconds = int(monitoring_cfg.get("interval_seconds", 30))
                timeout_seconds = float(
                    monitoring_cfg.get("request_timeout_seconds", 5)
                )
                dark_mean_threshold = float(
                    monitoring_cfg.get(
                        "dark_mean_threshold",
                        monitoring_cfg.get("dark_threshold", 10.0),
                    )
                )
                dark_std_threshold = float(
                    monitoring_cfg.get("dark_std_threshold", 8.0)
                )
                dark_pixel_ratio_threshold = float(
                    monitoring_cfg.get("dark_pixel_ratio_threshold", 0.97)
                )
                consecutive_dark_frames = int(
                    monitoring_cfg.get("consecutive_dark_frames", 3)
                )

                checks, frame_stats = self._collect_checks(
                    dark_mean_threshold,
                    dark_std_threshold,
                    dark_pixel_ratio_threshold,
                    consecutive_dark_frames,
                )
                resource_snapshot = collect_resource_snapshot()
                vpn_ip = self._resolve_vpn_ip()
                windows_user = self._resolve_windows_user()
                now = self.config.get_now()
                with self.status_lock:
                    self.latest_status["checks"] = checks
                    self.latest_status["meta"]["camera_source"] = self.config.get(
                        "camera", "source"
                    )
                    self.latest_status["meta"]["model_name"] = (
                        self._resolve_model_name()
                    )
                    self.latest_status["meta"]["vpn_ip"] = vpn_ip
                    self.latest_status["meta"]["windows_user"] = windows_user
                    self.latest_status["meta"]["dark_streak"] = self.dark_streak
                    self.latest_status["meta"]["last_frame_stats"] = frame_stats
                    self.latest_status["meta"]["resources"] = resource_snapshot
                    self.latest_status["meta"]["last_collected_at"] = now.isoformat()
                    self.latest_status["meta"]["last_error"] = None

                self._send_heartbeat(
                    checks,
                    timeout_seconds,
                    now,
                    resource_snapshot,
                    vpn_ip=vpn_ip,
                    windows_user=windows_user,
                )
                elapsed = time.monotonic() - cycle_start
                remaining = max(5, interval_seconds) - elapsed
                if remaining > 0:
                    time.sleep(remaining)
            except Exception as e:
                logger.error(f"Monitoring worker error: {e}")
                with self.status_lock:
                    self.latest_status["meta"]["last_error"] = str(e)
                time.sleep(5)

    def _collect_checks(
        self,
        dark_mean_threshold: float,
        dark_std_threshold: float,
        dark_pixel_ratio_threshold: float,
        consecutive_dark_frames: int,
    ) -> tuple[dict[str, bool], dict[str, Any]]:
        frame = state.camera.get_raw_frame() if state.camera else None

        xrai_app_health = (
            state.config_manager is not None
            and state.storage is not None
            and state.camera is not None
            and state.detector is not None
        )

        obs_running = False
        try:
            for proc in psutil.process_iter(["name"]):
                name = (proc.info.get("name") or "").lower()
                if name in {"obs64.exe", "obs.exe"}:
                    obs_running = True
                    break
        except Exception as e:
            logger.warning(f"OBS process check failed: {e}")

        frame_stats: dict[str, Any] = {
            "avg_luma": None,
            "std_luma": None,
            "dark_ratio": None,
            "is_dark_frame": False,
        }
        if frame is not None:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            avg_luma = float(np.mean(gray))
            std_luma = float(np.std(gray))
            dark_ratio = float(np.mean(gray <= dark_mean_threshold))

            is_dark_frame = (
                avg_luma <= dark_mean_threshold
                and std_luma <= dark_std_threshold
                and dark_ratio >= dark_pixel_ratio_threshold
            )
            frame_stats = {
                "avg_luma": round(avg_luma, 2),
                "std_luma": round(std_luma, 2),
                "dark_ratio": round(dark_ratio, 4),
                "is_dark_frame": is_dark_frame,
            }

            if is_dark_frame:
                self.dark_streak += 1
            else:
                self.dark_streak = 0
        else:
            self.dark_streak += 1

        blackscreen = self.dark_streak >= max(1, consecutive_dark_frames)

        return (
            {
                "xrai_app_health": xrai_app_health,
                "obs_running": obs_running,
                "obs_virtual_camera_blackscreen": blackscreen,
            },
            frame_stats,
        )

    def _send_heartbeat(
        self,
        checks: dict[str, bool],
        timeout_seconds: float,
        now: datetime,
        resource_snapshot: dict[str, float],
        vpn_ip: str | None = None,
        windows_user: str | None = None,
    ):
        credentials = self.config.get_middleware_credentials()
        if not credentials:
            logger.debug(
                "Heartbeat skipped: XRAI_API_URL or XRAI_API_KEY not configured"
            )
            with self.status_lock:
                self.latest_status["meta"]["last_error"] = (
                    "Heartbeat skipped: not configured"
                )
            return
        base_url, api_key = credentials

        heartbeat_url = build_middleware_url(base_url, "heartbeat")
        if vpn_ip is None:
            vpn_ip = self._resolve_vpn_ip()

        if windows_user is None:
            windows_user = self._resolve_windows_user()

        device_info = self.config.get("device_info") or {}
        machine_id = (device_info.get("machine_id") or "unknown_machine").strip()
        hub_name = (device_info.get("hub_name") or "unknown_hub").strip()
        client_id = f"{hub_name}:{machine_id}"

        payload = {
            "client_id": client_id,
            "hub_name": hub_name,
            "machine_id": machine_id,
            "app_version": self.app_version,
            "sent_at": now.isoformat(),
            "checks": checks,
            "meta": {
                "camera_source": self.config.get("camera", "source"),
                "model_name": self._resolve_model_name(),
                "vpn_ip": vpn_ip,
                "windows_user": windows_user,
                "pic_name": device_info.get("pic_name"),
                "process_ram_mb": resource_snapshot.get("process_ram_mb"),
                "process_ram_percent": resource_snapshot.get("process_ram_percent"),
                "system_ram_percent": resource_snapshot.get("system_ram_percent"),
                "system_cpu_percent": resource_snapshot.get("system_cpu_percent"),
                "disk_total_gb": resource_snapshot.get("disk_total_gb"),
                "disk_used_gb": resource_snapshot.get("disk_used_gb"),
                "disk_free_gb": resource_snapshot.get("disk_free_gb"),
                "disk_used_percent": resource_snapshot.get("disk_used_percent"),
            },
        }

        started = time.perf_counter()
        try:
            resp = requests.post(
                heartbeat_url,
                json=payload,
                headers={"x-api-key": api_key, "Content-Type": "application/json"},
                timeout=timeout_seconds,
            )
            latency_ms = round((time.perf_counter() - started) * 1000, 2)

            if resp.status_code >= 400:
                check_and_log_interception(resp, custom_logger=logger)
                raise RuntimeError(
                    f"Heartbeat failed ({resp.status_code}): {resp.text[:200]}"
                )

            with self.status_lock:
                self.latest_status["meta"]["last_heartbeat_at"] = now.isoformat()
                self.latest_status["meta"]["last_heartbeat_latency_ms"] = latency_ms
        except Exception as e:
            logger.warning(f"Heartbeat send failed: {e}")
            with self.status_lock:
                self.latest_status["meta"]["last_error"] = str(e)

import logging
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import TextIO


IS_FROZEN = getattr(sys, "frozen", False) or "__compiled__" in globals()

if IS_FROZEN:
    LOG_DIR = Path.home() / "Documents" / "xrai" / "logs"
else:
    LOG_DIR = Path(__file__).resolve().parents[2] / "data" / "logs"

LOG_FILE_PREFIX = "backend"
LOG_FILE_SUFFIX = ".log"
LOG_RETENTION_DAYS = 14


class DailyRotatingFileHandler(logging.Handler):
    """
    Writes one log file per day using the pattern backend_YYYYMMDD.log.
    Old files are pruned on startup to keep the log directory bounded.
    """

    def __init__(
        self,
        log_dir: Path,
        prefix: str = LOG_FILE_PREFIX,
        suffix: str = LOG_FILE_SUFFIX,
        retention_days: int = LOG_RETENTION_DAYS,
    ):
        super().__init__()
        self.log_dir = log_dir
        self.prefix = prefix
        self.suffix = suffix
        self.retention_days = retention_days
        self.current_day: str | None = None
        self.stream: TextIO | None = None
        self._date_pattern = re.compile(
            rf"^{re.escape(self.prefix)}_(\d{{8}}){re.escape(self.suffix)}$"
        )
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._cleanup_old_files()
        self._open_for_today()

    def _log_path_for_day(self, day: str) -> Path:
        return self.log_dir / f"{self.prefix}_{day}{self.suffix}"

    def _open_for_day(self, day: str) -> None:
        if self.stream:
            self.stream.close()
        self.current_day = day
        self.stream = open(self._log_path_for_day(day), mode="a", encoding="utf-8")
        self._cleanup_old_files()

    def _open_for_today(self) -> None:
        today = datetime.now().strftime("%Y%m%d")
        self._open_for_day(today)

    def _cleanup_old_files(self) -> None:
        cutoff = datetime.now() - timedelta(days=self.retention_days)
        for path in self.log_dir.glob(f"{self.prefix}_*{self.suffix}"):
            match = self._date_pattern.match(path.name)
            if not match:
                continue
            try:
                file_day = datetime.strptime(match.group(1), "%Y%m%d")
            except ValueError:
                continue
            if file_day < cutoff:
                try:
                    path.unlink()
                except OSError:
                    pass

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.acquire()
            try:
                msg_day = datetime.fromtimestamp(record.created).strftime("%Y%m%d")
                if msg_day != self.current_day:
                    self._open_for_day(msg_day)

                if self.stream is None:
                    self._open_for_day(msg_day)

                msg = self.format(record)
                self.stream.write(msg + "\n")
                self.stream.flush()
            finally:
                self.release()
        except Exception:
            self.handleError(record)

    def close(self) -> None:
        try:
            if self.stream:
                self.stream.close()
                self.stream = None
        finally:
            super().close()


def get_logger(name="XrayBackend"):
    """
    Configures and returns a production-grade logger.
    Ensures handlers are not duplicated if called multiple times.
    """
    logger = logging.getLogger(name)

    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    logger.propagate = False

    formatter = logging.Formatter(
        fmt="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = DailyRotatingFileHandler(LOG_DIR)
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    return logger

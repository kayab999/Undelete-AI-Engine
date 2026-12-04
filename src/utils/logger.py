import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_LEVEL_MAP = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


def _resolve_log_level(default: int = logging.INFO) -> int:
    raw = os.getenv("LOG_LEVEL", "").strip().upper()
    return _LEVEL_MAP.get(raw, default)


def _default_log_dir() -> str:
    """Packaged builds must not write into the AppImage or an arbitrary cwd."""
    if getattr(sys, "frozen", False):
        state = os.getenv("XDG_STATE_HOME", "").strip()
        base = Path(state) if state else Path.home() / ".local" / "state"
        return str(base / "undeletion-ai" / "logs")
    return "logs"


def setup_logger(
    name: str = "undelete_ai", log_level: int | None = None, log_dir: str | None = None
) -> logging.Logger:
    """
    Sets up a structured logger with both console and rotating file handlers.
    Log level can be set via LOG_LEVEL env var (DEBUG, INFO, WARNING, ERROR, CRITICAL).
    """
    logger = logging.getLogger(name)

    if logger.handlers:
        return logger

    level = log_level if log_level is not None else _resolve_log_level()
    logger.setLevel(level)

    log_path = Path(log_dir or _default_log_dir())
    log_path.mkdir(parents=True, exist_ok=True)

    log_file = log_path / f"{name}.log"

    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s"
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    file_handler = RotatingFileHandler(log_file, maxBytes=5 * 1024 * 1024, backupCount=5)
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


logger = setup_logger()
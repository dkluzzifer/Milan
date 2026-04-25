"""Centralised logging with rotating file handler and colored console output."""

from __future__ import annotations

import logging
import logging.handlers
import sys
from pathlib import Path
from typing import Optional

try:
    from colorama import Fore, Style, init as colorama_init

    colorama_init(autoreset=True)
    _COLORS = {
        "DEBUG": Fore.CYAN,
        "INFO": Fore.GREEN,
        "WARNING": Fore.YELLOW,
        "ERROR": Fore.RED,
        "CRITICAL": Fore.RED + Style.BRIGHT,
    }
    _RESET = Style.RESET_ALL
except Exception:  # colorama is optional
    _COLORS = {}
    _RESET = ""


class ColorFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = super().format(record)
        color = _COLORS.get(record.levelname, "")
        if color:
            return f"{color}{message}{_RESET}"
        return message


_initialized = False


def setup_logging(
    log_dir: str | Path = "logs",
    level: str = "INFO",
    max_files: int = 30,
) -> logging.Logger:
    """Configure root logger once. Subsequent calls are no-ops."""
    global _initialized
    logger = logging.getLogger("revolico")
    if _initialized:
        return logger

    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.propagate = False

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(
        ColorFormatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%H:%M:%S")
    )
    logger.addHandler(console_handler)

    file_handler = logging.handlers.TimedRotatingFileHandler(
        log_path / "revolico.log",
        when="midnight",
        backupCount=max_files,
        encoding="utf-8",
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    logger.addHandler(file_handler)

    _initialized = True
    return logger


def get_logger(name: Optional[str] = None) -> logging.Logger:
    base = logging.getLogger("revolico")
    if name:
        return base.getChild(name)
    return base

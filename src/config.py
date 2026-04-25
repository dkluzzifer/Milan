"""Configuration loader with validation and dot-access."""

from __future__ import annotations

import json
import os
from copy import deepcopy
from pathlib import Path
from typing import Any, Dict


CONFIG_PATH = Path(os.environ.get("REVOLICO_CONFIG", "config.json"))


class Config:
    """Wrapper that exposes config as attributes and supports dict access."""

    def __init__(self, data: Dict[str, Any], path: Path):
        self._data = data
        self._path = path

    @classmethod
    def load(cls, path: Path | str | None = None) -> "Config":
        target = Path(path) if path else CONFIG_PATH
        if not target.exists():
            raise FileNotFoundError(
                f"No se encontró el archivo de configuración: {target}. "
                "Copia config.json.example a config.json y edítalo."
            )
        with target.open("r", encoding="utf-8") as f:
            data = json.load(f)
        cfg = cls(data, target)
        cfg._validate()
        cfg._ensure_directories()
        return cfg

    def _validate(self) -> None:
        required_top = ["revolico", "schedule", "humanization", "browser", "logging"]
        for key in required_top:
            if key not in self._data:
                raise ValueError(f"Falta la sección '{key}' en config.json")

        creds = self._data["revolico"].get("credentials", {})
        if not creds.get("email") or not creds.get("password"):
            if not self._data.get("accounts"):
                raise ValueError(
                    "Debes definir credenciales (email/password) o entradas en 'accounts'"
                )

    def _ensure_directories(self) -> None:
        log_dir = Path(self._data["logging"]["log_dir"])
        screenshot_dir = Path(self._data["logging"]["screenshot_dir"])
        report_dir = Path(self._data["logging"]["report_dir"])
        session_file = Path(self._data["revolico"]["session_file"])

        for directory in (log_dir, screenshot_dir, report_dir, session_file.parent):
            directory.mkdir(parents=True, exist_ok=True)

    @property
    def raw(self) -> Dict[str, Any]:
        return deepcopy(self._data)

    def get(self, *keys, default=None):
        """Walk nested keys safely, e.g. cfg.get('telegram', 'bot_token')."""
        current: Any = self._data
        for key in keys:
            if isinstance(current, dict) and key in current:
                current = current[key]
            else:
                return default
        return current

    def accounts(self) -> list[Dict[str, str]]:
        """Return all accounts: explicit list or fallback to root credentials."""
        accounts = self._data.get("accounts") or []
        if accounts:
            return accounts
        creds = self._data["revolico"]["credentials"]
        return [
            {
                "name": "default",
                "email": creds["email"],
                "password": creds["password"],
                "session_file": self._data["revolico"]["session_file"],
            }
        ]

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __getattr__(self, key: str) -> Any:
        if key.startswith("_"):
            raise AttributeError(key)
        if key in self._data:
            return self._data[key]
        raise AttributeError(f"Config no tiene la clave '{key}'")

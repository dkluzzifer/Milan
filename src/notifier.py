"""Telegram notifier. Falls back to no-op when disabled."""

from __future__ import annotations

import asyncio
from typing import Optional

import requests

from .logger import get_logger


class TelegramNotifier:
    API = "https://api.telegram.org/bot{token}/{method}"

    def __init__(
        self,
        enabled: bool,
        token: Optional[str],
        chat_id: Optional[str],
        notify_on_success: bool = True,
        notify_on_error: bool = True,
    ):
        self.enabled = bool(enabled and token and chat_id)
        self.token = token
        self.chat_id = chat_id
        self.notify_on_success = notify_on_success
        self.notify_on_error = notify_on_error
        self.log = get_logger("telegram")

    @classmethod
    def from_config(cls, cfg) -> "TelegramNotifier":
        t = cfg.get("telegram", default={}) or {}
        return cls(
            enabled=t.get("enabled", False),
            token=t.get("bot_token"),
            chat_id=t.get("chat_id"),
            notify_on_success=t.get("notify_on_success", True),
            notify_on_error=t.get("notify_on_error", True),
        )

    async def send(self, text: str, *, level: str = "info") -> None:
        if not self.enabled:
            return
        if level == "info" and not self.notify_on_success:
            return
        if level == "error" and not self.notify_on_error:
            return

        await asyncio.to_thread(self._send_blocking, text)

    def _send_blocking(self, text: str) -> None:
        try:
            url = self.API.format(token=self.token, method="sendMessage")
            payload = {
                "chat_id": self.chat_id,
                "text": text[:4000],
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            }
            response = requests.post(url, json=payload, timeout=15)
            if response.status_code != 200:
                self.log.warning("Telegram respondió %s: %s", response.status_code, response.text)
        except Exception as exc:  # network errors must not break the run
            self.log.warning("No se pudo enviar mensaje a Telegram: %s", exc)

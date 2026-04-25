"""Asynchronous scheduler with humanised jitter between cycles."""

from __future__ import annotations

import asyncio
import random
from datetime import datetime, timedelta

from .config import Config
from .logger import get_logger
from .notifier import TelegramNotifier
from .runner import run_cycle


class Scheduler:
    """Loops `run_cycle` every N hours plus a randomised jitter."""

    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.log = get_logger("scheduler")
        self.notifier = TelegramNotifier.from_config(cfg)
        self.interval_hours = float(cfg.get("schedule", "interval_hours", default=6))
        self.jitter_minutes = int(cfg.get("schedule", "jitter_minutes", default=15))
        self.run_on_start = bool(cfg.get("schedule", "run_on_start", default=True))
        self._stop = asyncio.Event()

    def stop(self) -> None:
        self._stop.set()

    async def run_forever(self) -> None:
        if self.run_on_start:
            await self._safe_run_cycle()

        while not self._stop.is_set():
            wait_seconds = self._compute_wait_seconds()
            next_run = datetime.now() + timedelta(seconds=wait_seconds)
            self.log.info(
                "Próximo ciclo en %.1f minutos (%s)",
                wait_seconds / 60.0,
                next_run.strftime("%Y-%m-%d %H:%M:%S"),
            )
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=wait_seconds)
                break  # stop signal received
            except asyncio.TimeoutError:
                pass
            await self._safe_run_cycle()

    def _compute_wait_seconds(self) -> float:
        base = self.interval_hours * 3600.0
        jitter_range = self.jitter_minutes * 60.0
        jitter = random.uniform(-jitter_range, jitter_range)
        return max(60.0, base + jitter)

    async def _safe_run_cycle(self) -> None:
        try:
            self.log.info("Iniciando ciclo programado")
            results = await run_cycle(self.cfg, notifier=self.notifier)
            self.log.info(
                "Ciclo finalizado: %d resultados (%d exitosos)",
                len(results),
                sum(1 for r in results if r.success),
            )
        except Exception as exc:  # noqa: BLE001
            self.log.exception("Ciclo terminó con error: %s", exc)
            await self.notifier.send(f"❌ Error grave en ciclo: {exc}", level="error")

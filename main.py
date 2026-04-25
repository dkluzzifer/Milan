"""Revolico auto-renew CLI entry point.

Usage examples
--------------

    # Run a single cycle and exit
    python main.py run-once

    # Start the scheduler loop
    python main.py schedule

    # Force re-login (delete saved session)
    python main.py reset-session

    # Test Telegram credentials
    python main.py test-telegram
"""

from __future__ import annotations

import argparse
import asyncio
import signal
import sys
from pathlib import Path

from src.config import Config
from src.logger import setup_logging, get_logger
from src.notifier import TelegramNotifier
from src.runner import run_cycle
from src.scheduler import Scheduler


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Automatización profesional para renovar anuncios propios en Revolico."
    )
    parser.add_argument(
        "command",
        choices=["run-once", "schedule", "reset-session", "test-telegram"],
        help="Acción a ejecutar.",
    )
    parser.add_argument(
        "--config",
        default="config.json",
        help="Ruta al archivo de configuración (por defecto: config.json).",
    )
    parser.add_argument(
        "--account",
        help="Nombre de cuenta específica (cuando hay multi-cuenta configurada).",
    )
    return parser.parse_args()


def filter_account(cfg: Config, account_name: str | None) -> Config:
    if not account_name:
        return cfg
    matching = [a for a in cfg.accounts() if a.get("name") == account_name]
    if not matching:
        raise SystemExit(f"No existe la cuenta '{account_name}' en la configuración.")
    raw = cfg.raw
    raw["accounts"] = matching
    return Config(raw, cfg._path)  # type: ignore[attr-defined]


async def cmd_run_once(cfg: Config) -> int:
    results = await run_cycle(cfg)
    return 0 if all(r.success for r in results) or not results else 1


async def cmd_schedule(cfg: Config) -> int:
    scheduler = Scheduler(cfg)
    loop = asyncio.get_running_loop()

    def _shutdown(*_):
        get_logger("main").info("Señal recibida — deteniendo scheduler")
        scheduler.stop()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _shutdown)
        except NotImplementedError:
            # Windows fallback
            signal.signal(sig, _shutdown)

    await scheduler.run_forever()
    return 0


def cmd_reset_session(cfg: Config) -> int:
    log = get_logger("main")
    removed = 0
    for account in cfg.accounts():
        path = Path(account.get("session_file") or cfg["revolico"]["session_file"])
        if path.exists():
            path.unlink()
            log.info("Sesión eliminada: %s", path)
            removed += 1
    log.info("Total de sesiones eliminadas: %d", removed)
    return 0


async def cmd_test_telegram(cfg: Config) -> int:
    notifier = TelegramNotifier.from_config(cfg)
    if not notifier.enabled:
        get_logger("main").error("Telegram no está habilitado o faltan credenciales en config.json")
        return 1
    await notifier.send("✅ Test desde Revolico Auto-Renew", level="info")
    get_logger("main").info("Mensaje de prueba enviado")
    return 0


def main() -> int:
    args = parse_args()
    cfg = Config.load(args.config)
    setup_logging(
        log_dir=cfg["logging"]["log_dir"],
        level=cfg["logging"].get("level", "INFO"),
        max_files=cfg["logging"].get("max_log_files", 30),
    )
    log = get_logger("main")
    log.info("Revolico Auto-Renew iniciado (comando=%s)", args.command)

    cfg = filter_account(cfg, args.account)

    if args.command == "run-once":
        return asyncio.run(cmd_run_once(cfg))
    if args.command == "schedule":
        return asyncio.run(cmd_schedule(cfg))
    if args.command == "reset-session":
        return cmd_reset_session(cfg)
    if args.command == "test-telegram":
        return asyncio.run(cmd_test_telegram(cfg))
    return 1


if __name__ == "__main__":
    sys.exit(main())

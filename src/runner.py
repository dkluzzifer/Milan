"""Single-cycle execution: open browser, login, renew ads, save report."""

from __future__ import annotations

from typing import List

from playwright.async_api import async_playwright

from .ads_manager import AdsManager, RenewalResult, write_report
from .auth import RevolicoAuth, AuthenticationError
from .config import Config
from .humanizer import Humanizer, HumanProfile
from .logger import get_logger
from .notifier import TelegramNotifier


async def run_cycle(cfg: Config, notifier: TelegramNotifier | None = None) -> List[RenewalResult]:
    log = get_logger("runner")
    notifier = notifier or TelegramNotifier.from_config(cfg)
    profile = HumanProfile.from_config(cfg)
    aggregated: List[RenewalResult] = []

    async with async_playwright() as playwright:
        for account in cfg.accounts():
            account_name = account.get("name", account.get("email", "default"))
            humanizer = Humanizer(profile)
            auth = RevolicoAuth(cfg, account, humanizer)
            ads_manager = AdsManager(cfg, humanizer, account_name=account_name)

            log.info("=== Iniciando ciclo para cuenta %s ===", account_name)

            browser = None
            context = None
            try:
                browser = await auth.launch_browser(playwright)
                context = await auth.new_context(browser)
                page = await auth.ensure_logged_in(context)
                results = await _retry(
                    cfg,
                    log,
                    lambda: ads_manager.renew_all(page),
                )
                aggregated.extend(results)

                report_dir = cfg["logging"]["report_dir"]
                report_path = write_report(results, report_dir, account_name)
                log.info("Reporte generado: %s", report_path)

                successes = sum(1 for r in results if r.success)
                failures = sum(1 for r in results if not r.success)
                summary = (
                    f"<b>Revolico - {account_name}</b>\n"
                    f"Renovados: {successes}\n"
                    f"Fallidos: {failures}\n"
                    f"Total detectados: {len(results)}"
                )
                if results:
                    await notifier.send(summary, level="info")
                else:
                    log.info("No se detectaron anuncios renovables en este ciclo")

            except AuthenticationError as exc:
                log.error("Fallo de autenticación: %s", exc)
                await notifier.send(
                    f"⚠️ Error de login en cuenta <b>{account_name}</b>: {exc}",
                    level="error",
                )
            except Exception as exc:  # noqa: BLE001
                log.exception("Error inesperado en cuenta %s", account_name)
                await notifier.send(
                    f"❌ Error en cuenta <b>{account_name}</b>: {exc}",
                    level="error",
                )
            finally:
                if context is not None:
                    await context.close()
                if browser is not None:
                    await browser.close()

    return aggregated


async def _retry(cfg: Config, log, coro_factory):
    """Run an async callable with retry/backoff per config.retries."""
    import asyncio

    max_attempts = int(cfg.get("retries", "max_attempts", default=3))
    backoff = int(cfg.get("retries", "backoff_seconds", default=5))
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await coro_factory()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            log.warning(
                "Intento %d/%d falló: %s", attempt, max_attempts, exc
            )
            if attempt < max_attempts:
                await asyncio.sleep(backoff * attempt)
    assert last_exc is not None
    raise last_exc

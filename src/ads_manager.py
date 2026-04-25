"""Detects renewable ads in the user's Revolico account and renews them."""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, asdict, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from playwright.async_api import (
    Page,
    Locator,
    TimeoutError as PlaywrightTimeoutError,
)

from .humanizer import Humanizer
from .logger import get_logger


# Patterns recognised as a renew/resume action button on Revolico's "my ads" page.
RENEW_TEXT_PATTERNS = [
    r"renovar",
    r"renueva",
    r"reanudar",
    r"reactivar",
    r"republicar",
    r"volver a publicar",
    r"refrescar",
]

CONFIRMATION_TEXT_PATTERNS = [
    r"^s[ií]$",
    r"^aceptar$",
    r"^confirmar$",
    r"^ok$",
    r"^continuar$",
    r"^renovar$",
]


@dataclass
class RenewalResult:
    ad_id: str
    title: str
    success: bool
    message: str = ""
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat() + "Z")

    def to_dict(self):
        return asdict(self)


class AdsManager:
    """High level operations against the 'mis anuncios' page."""

    def __init__(self, cfg, humanizer: Humanizer, account_name: str = "default"):
        self.cfg = cfg
        self.humanizer = humanizer
        self.log = get_logger(f"ads[{account_name}]")
        self.account_name = account_name
        self.max_per_cycle = int(cfg.get("schedule", "max_renewals_per_cycle", default=50))

    # -- Public API -----------------------------------------------------------

    async def renew_all(self, page: Page) -> List[RenewalResult]:
        """Find all renewable ads on 'mis anuncios' and click renew on each."""
        await self._open_my_ads(page)
        results: List[RenewalResult] = []
        seen_ids: set[str] = set()

        page_index = 1
        while len(results) < self.max_per_cycle:
            ad_cards = await self._collect_ad_cards(page)
            if not ad_cards:
                self.log.info("No se encontraron tarjetas de anuncios en la página %d", page_index)
                break

            self.log.info("Página %d: %d anuncios visibles", page_index, len(ad_cards))

            renewable_found_this_page = 0
            for card in ad_cards:
                if len(results) >= self.max_per_cycle:
                    break

                ad_id, title = await self._extract_card_meta(card)
                if ad_id in seen_ids:
                    continue
                seen_ids.add(ad_id)

                renew_button = await self._find_renew_button(card)
                if renew_button is None:
                    continue

                renewable_found_this_page += 1
                self.log.info("Anuncio renovable detectado: id=%s título=%r", ad_id, title)

                result = await self._renew_single(page, card, renew_button, ad_id, title)
                results.append(result)

                # Refresh the cards list because DOM may have changed after the action.
                await self.humanizer.think()

            if renewable_found_this_page == 0:
                self.log.info("Sin anuncios renovables en página %d, deteniendo.", page_index)
                break

            if not await self._go_to_next_page(page):
                break
            page_index += 1
            await self.humanizer.settle()

        return results

    # -- Internals ------------------------------------------------------------

    async def _open_my_ads(self, page: Page) -> None:
        target = self.cfg["revolico"]["my_ads_url"]
        if page.url != target:
            self.log.debug("Navegando a %s", target)
            await page.goto(target, wait_until="domcontentloaded", timeout=45000)
        await self.humanizer.settle()
        await self.humanizer.jiggle_mouse(page, steps=3)

    async def _collect_ad_cards(self, page: Page) -> List[Locator]:
        """Try several layouts that Revolico has used for my-ads listings."""
        candidate_selectors = [
            "[data-cy*='ad-card']",
            "[data-testid*='ad-card']",
            "article[data-id]",
            "div.my-ads-list > *",
            "ul.my-ads > li",
            "div.ad-item",
            "tr.ad-row",
        ]
        for selector in candidate_selectors:
            locator = page.locator(selector)
            count = await locator.count()
            if count > 0:
                return [locator.nth(i) for i in range(count)]
        # Fallback: rows inside a table that contains a renew action.
        fallback = page.locator("tr:has(a:has-text('Renovar')), tr:has(button:has-text('Renovar'))")
        count = await fallback.count()
        if count > 0:
            return [fallback.nth(i) for i in range(count)]
        return []

    async def _extract_card_meta(self, card: Locator) -> tuple[str, str]:
        ad_id = ""
        for attr in ("data-id", "data-ad-id", "id"):
            try:
                value = await card.get_attribute(attr)
            except Exception:
                value = None
            if value:
                ad_id = value
                break
        if not ad_id:
            try:
                href = await card.locator("a").first.get_attribute("href")
                if href:
                    match = re.search(r"(\d{5,})", href)
                    if match:
                        ad_id = match.group(1)
            except Exception:
                pass
        if not ad_id:
            ad_id = f"unknown-{datetime.utcnow().timestamp():.0f}"

        title = ""
        for selector in ("h2", "h3", ".title", "[data-cy*='title']", "a"):
            try:
                handle = card.locator(selector).first
                if await handle.count() > 0:
                    title = (await handle.inner_text()).strip()
                    if title:
                        break
            except Exception:
                continue
        return ad_id, title or "(sin título)"

    async def _find_renew_button(self, card: Locator) -> Optional[Locator]:
        for pattern in RENEW_TEXT_PATTERNS:
            regex = re.compile(pattern, re.IGNORECASE)
            for tag in ("button", "a"):
                locator = card.locator(tag, has_text=regex)
                count = await locator.count()
                if count == 0:
                    continue
                for i in range(count):
                    candidate = locator.nth(i)
                    if await self._is_clickable(candidate):
                        return candidate
        return None

    async def _is_clickable(self, locator: Locator) -> bool:
        try:
            if not await locator.is_visible():
                return False
            if await locator.is_disabled():
                return False
            aria = await locator.get_attribute("aria-disabled")
            if aria and aria.lower() == "true":
                return False
            return True
        except Exception:
            return False

    async def _renew_single(
        self,
        page: Page,
        card: Locator,
        button: Locator,
        ad_id: str,
        title: str,
    ) -> RenewalResult:
        try:
            await card.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        await self.humanizer.think(0.6)

        try:
            await self.humanizer.click(button)
        except Exception as exc:
            await self._capture(page, f"renew_click_failed_{ad_id}")
            return RenewalResult(ad_id, title, False, f"click error: {exc}")

        confirm_ok = await self._confirm_if_needed(page)
        if not confirm_ok:
            await self._capture(page, f"renew_confirm_failed_{ad_id}")
            return RenewalResult(ad_id, title, False, "confirmación no realizada")

        await self.humanizer.settle()
        success_marker = await self._success_signal(page)
        if success_marker:
            self.log.info("✔ Renovado %s — %s", ad_id, title)
            return RenewalResult(ad_id, title, True, "renovado")

        self.log.warning("Renovación sin confirmación clara para %s", ad_id)
        return RenewalResult(ad_id, title, True, "renovado (sin confirmación visible)")

    async def _confirm_if_needed(self, page: Page) -> bool:
        """Detect & accept any modal/dialog asking for confirmation."""
        try:
            await page.wait_for_timeout(800)
        except Exception:
            pass

        # Native browser dialog handler - register once per page, idempotent.
        page.once("dialog", lambda dialog: asyncio.ensure_future(dialog.accept()))

        for pattern in CONFIRMATION_TEXT_PATTERNS:
            regex = re.compile(pattern, re.IGNORECASE)
            for tag in ("button", "a"):
                locator = page.locator(f"{tag}", has_text=regex)
                try:
                    count = await locator.count()
                except Exception:
                    count = 0
                for i in range(count):
                    candidate = locator.nth(i)
                    if await self._is_clickable(candidate):
                        try:
                            await self.humanizer.click(candidate)
                            return True
                        except Exception:
                            continue
        # No confirmation needed — treat as success.
        return True

    async def _success_signal(self, page: Page) -> bool:
        markers = [
            "text=Anuncio renovado",
            "text=Renovado correctamente",
            "text=publicación se ha actualizado",
            "text=actualizado correctamente",
            ".toast-success",
            ".alert-success",
            "[role='status']",
        ]
        for marker in markers:
            try:
                if await page.locator(marker).first.is_visible(timeout=1500):
                    return True
            except (PlaywrightTimeoutError, Exception):
                continue
        return False

    async def _go_to_next_page(self, page: Page) -> bool:
        next_selectors = [
            "a[rel='next']",
            "a:has-text('Siguiente')",
            "button:has-text('Siguiente')",
            "li.next > a",
        ]
        for selector in next_selectors:
            locator = page.locator(selector).first
            try:
                if await locator.count() == 0:
                    continue
                if not await self._is_clickable(locator):
                    continue
                await self.humanizer.click(locator)
                await page.wait_for_load_state("domcontentloaded", timeout=20000)
                return True
            except Exception:
                continue
        return False

    async def _capture(self, page: Page, label: str) -> None:
        try:
            screenshots_dir = Path(self.cfg["logging"]["screenshot_dir"])
            screenshots_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
            path = screenshots_dir / f"{label}_{stamp}.png"
            await page.screenshot(path=str(path), full_page=True)
            self.log.warning("Captura guardada en %s", path)
        except Exception as exc:
            self.log.warning("No se pudo capturar pantalla: %s", exc)


def write_report(results: List[RenewalResult], report_dir: str | Path, account: str) -> Path:
    report_path = Path(report_dir)
    report_path.mkdir(parents=True, exist_ok=True)
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    out = report_path / f"report_{account}_{stamp}.json"
    payload = {
        "account": account,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "total": len(results),
        "successful": sum(1 for r in results if r.success),
        "failed": sum(1 for r in results if not r.success),
        "items": [r.to_dict() for r in results],
    }
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return out

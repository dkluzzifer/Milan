"""Persistent login handling for Revolico using Playwright storage state."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    TimeoutError as PlaywrightTimeoutError,
)

from .humanizer import Humanizer
from .logger import get_logger


class AuthenticationError(RuntimeError):
    """Raised when Revolico login fails after retries."""


class RevolicoAuth:
    """Creates Playwright contexts with reused or fresh sessions."""

    def __init__(self, cfg, account: dict, humanizer: Humanizer):
        self.cfg = cfg
        self.account = account
        self.humanizer = humanizer
        self.log = get_logger(f"auth[{account.get('name', 'default')}]")
        self.session_file = Path(account.get("session_file") or cfg["revolico"]["session_file"])

    # -- Context lifecycle ----------------------------------------------------

    async def launch_browser(self, playwright: Playwright) -> Browser:
        browser_cfg = self.cfg["browser"]
        proxy_cfg = browser_cfg.get("proxy", {})
        launch_kwargs = {
            "headless": browser_cfg.get("headless", True),
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
                "--disable-dev-shm-usage",
            ],
        }
        if proxy_cfg.get("enabled"):
            launch_kwargs["proxy"] = {
                "server": proxy_cfg["server"],
                "username": proxy_cfg.get("username") or None,
                "password": proxy_cfg.get("password") or None,
            }
        return await playwright.chromium.launch(**launch_kwargs)

    async def new_context(self, browser: Browser) -> BrowserContext:
        browser_cfg = self.cfg["browser"]
        context_kwargs = {
            "user_agent": browser_cfg.get("user_agent"),
            "viewport": browser_cfg.get("viewport"),
            "locale": browser_cfg.get("locale", "es-ES"),
            "timezone_id": browser_cfg.get("timezone", "America/Havana"),
        }
        if self.session_file.exists() and self.session_file.stat().st_size > 0:
            context_kwargs["storage_state"] = str(self.session_file)
            self.log.info("Cargando sesión persistente desde %s", self.session_file)

        context = await browser.new_context(**context_kwargs)
        await context.add_init_script(
            """
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            window.chrome = { runtime: {} };
            Object.defineProperty(navigator, 'languages', { get: () => ['es-ES', 'es'] });
            Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] });
            """
        )
        return context

    # -- Login flow -----------------------------------------------------------

    async def ensure_logged_in(self, context: BrowserContext) -> Page:
        page = await context.new_page()
        if await self._is_logged_in(page):
            self.log.info("Sesión activa reutilizada correctamente")
            return page

        self.log.info("Sesión inválida o ausente, iniciando login")
        await self._perform_login(page)

        if not await self._is_logged_in(page):
            await self._capture_failure(page, "login_failed")
            raise AuthenticationError("No fue posible verificar el login")

        await self._save_session(context)
        return page

    async def _is_logged_in(self, page: Page) -> bool:
        my_ads_url = self.cfg["revolico"]["my_ads_url"]
        try:
            await page.goto(my_ads_url, wait_until="domcontentloaded", timeout=30000)
        except PlaywrightTimeoutError:
            self.log.warning("Timeout cargando %s", my_ads_url)
            return False

        current_url = page.url.lower()
        if "login" in current_url or "signin" in current_url or "ingresar" in current_url:
            return False

        markers = [
            "text=Mis anuncios",
            "text=Cerrar sesión",
            "text=Salir",
            "[href*='logout']",
            "[href*='cerrar']",
        ]
        for marker in markers:
            if await page.locator(marker).count() > 0:
                return True
        return False

    async def _perform_login(self, page: Page) -> None:
        login_url = self.cfg["revolico"]["login_url"]
        await page.goto(login_url, wait_until="domcontentloaded", timeout=45000)
        await self.humanizer.settle()

        email_locator = await self._first_match(
            page,
            [
                "input[name='email']",
                "input[type='email']",
                "input[name='username']",
                "input[id*='email']",
            ],
        )
        password_locator = await self._first_match(
            page,
            [
                "input[name='password']",
                "input[type='password']",
                "input[id*='pass']",
            ],
        )

        if email_locator is None or password_locator is None:
            await self._capture_failure(page, "login_form_not_found")
            raise AuthenticationError("No se encontraron los campos del formulario de login")

        await self.humanizer.type_text(email_locator, self.account["email"])
        await self.humanizer.think(0.5)
        await self.humanizer.type_text(password_locator, self.account["password"])
        await self.humanizer.think()

        submit = await self._first_match(
            page,
            [
                "button[type='submit']",
                "input[type='submit']",
                "button:has-text('Entrar')",
                "button:has-text('Iniciar')",
                "button:has-text('Ingresar')",
            ],
        )
        if submit is None:
            await self._capture_failure(page, "login_submit_not_found")
            raise AuthenticationError("No se encontró el botón de envío de login")

        async with page.expect_navigation(wait_until="domcontentloaded", timeout=45000):
            await self.humanizer.click(submit)
        await self.humanizer.settle()

    @staticmethod
    async def _first_match(page: Page, selectors: list[str]):
        for selector in selectors:
            locator = page.locator(selector).first
            try:
                if await locator.count() > 0:
                    return locator
            except Exception:
                continue
        return None

    async def _save_session(self, context: BrowserContext) -> None:
        self.session_file.parent.mkdir(parents=True, exist_ok=True)
        await context.storage_state(path=str(self.session_file))
        self.log.info("Sesión guardada en %s", self.session_file)

    async def _capture_failure(self, page: Page, label: str) -> None:
        screenshots_dir = Path(self.cfg["logging"]["screenshot_dir"])
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
        filename = screenshots_dir / f"{label}_{stamp}.png"
        try:
            await page.screenshot(path=str(filename), full_page=True)
            self.log.warning("Captura de error guardada en %s", filename)
        except Exception as exc:
            self.log.warning("No se pudo capturar pantalla: %s", exc)

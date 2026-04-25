"""Helpers to inject random human-like timings into Playwright actions."""

from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from typing import Iterable

from playwright.async_api import Page, ElementHandle, Locator


@dataclass
class HumanProfile:
    min_action_ms: int = 1200
    max_action_ms: int = 4500
    min_typing_ms: int = 60
    max_typing_ms: int = 180
    min_page_ms: int = 2500
    max_page_ms: int = 6000

    @classmethod
    def from_config(cls, cfg) -> "HumanProfile":
        h = cfg.get("humanization", default={}) or {}
        return cls(
            min_action_ms=h.get("min_action_delay_ms", 1200),
            max_action_ms=h.get("max_action_delay_ms", 4500),
            min_typing_ms=h.get("min_typing_delay_ms", 60),
            max_typing_ms=h.get("max_typing_delay_ms", 180),
            min_page_ms=h.get("min_page_delay_ms", 2500),
            max_page_ms=h.get("max_page_delay_ms", 6000),
        )


class Humanizer:
    """Coordinates random delays and humanlike typing/clicking."""

    def __init__(self, profile: HumanProfile):
        self.profile = profile

    async def think(self, scale: float = 1.0) -> None:
        ms = random.randint(self.profile.min_action_ms, self.profile.max_action_ms)
        await asyncio.sleep((ms / 1000.0) * scale)

    async def settle(self) -> None:
        ms = random.randint(self.profile.min_page_ms, self.profile.max_page_ms)
        await asyncio.sleep(ms / 1000.0)

    async def type_text(self, locator: Locator, text: str) -> None:
        await locator.click()
        await asyncio.sleep(random.uniform(0.15, 0.4))
        for char in text:
            await locator.type(char)
            await asyncio.sleep(
                random.uniform(
                    self.profile.min_typing_ms / 1000.0,
                    self.profile.max_typing_ms / 1000.0,
                )
            )

    async def click(self, target: Locator | ElementHandle) -> None:
        await asyncio.sleep(random.uniform(0.3, 1.1))
        await target.click()

    async def jiggle_mouse(self, page: Page, steps: int = 6) -> None:
        viewport = page.viewport_size or {"width": 1366, "height": 768}
        for _ in range(steps):
            x = random.randint(40, viewport["width"] - 40)
            y = random.randint(40, viewport["height"] - 40)
            await page.mouse.move(x, y, steps=random.randint(8, 20))
            await asyncio.sleep(random.uniform(0.05, 0.25))

    @staticmethod
    def shuffled(items: Iterable):
        items = list(items)
        random.shuffle(items)
        return items

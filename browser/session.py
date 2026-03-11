from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from datetime import datetime
from pathlib import Path

from playwright.async_api import Browser, BrowserContext, Page, async_playwright
from playwright_stealth import stealth_async

from config import BrowserSettings

logger = logging.getLogger(__name__)


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-") or "artifact"


class LinkedInBrowser:
    def __init__(self, settings: BrowserSettings):
        self.settings = settings
        self.playwright = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None

    async def start(self) -> Page:
        self.settings.cookies_path.parent.mkdir(parents=True, exist_ok=True)
        self.settings.screenshots_dir.mkdir(parents=True, exist_ok=True)
        self.settings.html_dir.mkdir(parents=True, exist_ok=True)
        self.settings.logs_dir.mkdir(parents=True, exist_ok=True)

        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(
            headless=not self.settings.headed,
            slow_mo=self.settings.slow_mo_ms,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--disable-features=IsolateOrigins,site-per-process",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--window-size=1920,1080",
                "--start-maximized",
            ],
        )
        self.context = await self.browser.new_context(
            viewport={
                "width": self.settings.viewport_width,
                "height": self.settings.viewport_height,
            },
            user_agent=self.settings.user_agent,
            locale=self.settings.locale,
            timezone_id=self.settings.timezone_id,
            geolocation={
                "latitude": self.settings.geolocation_latitude,
                "longitude": self.settings.geolocation_longitude,
            },
            permissions=["geolocation"],
        )
        await self._load_cookies()
        self.page = await self.context.new_page()
        await stealth_async(self.page)
        return self.page

    async def _load_cookies(self) -> None:
        if self.context is None or not self.settings.cookies_path.exists():
            return
        try:
            with open(self.settings.cookies_path, "r", encoding="utf-8") as handle:
                cookies = json.load(handle)
            if cookies:
                await self.context.add_cookies(cookies)
                logger.info("Loaded %s LinkedIn cookies.", len(cookies))
        except (OSError, json.JSONDecodeError):
            logger.warning("Unable to load saved cookies from %s.", self.settings.cookies_path)

    async def save_cookies(self) -> None:
        if self.context is None:
            return
        cookies = await self.context.cookies()
        self.settings.cookies_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.settings.cookies_path, "w", encoding="utf-8") as handle:
            json.dump(cookies, handle, indent=2)

    async def is_logged_in(self) -> bool:
        if self.page is None:
            return False
        await self.page.goto("https://www.linkedin.com/feed/", wait_until="domcontentloaded")
        await self.human_delay(1.5, 3.0)
        url = self.page.url
        if "/login" in url or "/authwall" in url:
            return False
        search_box = self.page.locator(
            'input[placeholder*="Search"], input[aria-label*="Search"]'
        )
        return await search_box.count() > 0

    async def login(self, email: str, password: str) -> None:
        if self.page is None:
            raise RuntimeError("Browser page is not initialized.")

        await self.page.goto("https://www.linkedin.com/login", wait_until="domcontentloaded")
        await self.human_delay(1.0, 2.0)
        await self.human_type(self.page.locator("#username"), email)
        await self.human_delay(0.5, 1.2)
        await self.human_type(self.page.locator("#password"), password)
        await self.human_delay(0.5, 1.0)
        await self.page.locator('button[type="submit"]').click()

        try:
            await self.page.wait_for_url("**/feed/**", timeout=60000)
            logger.info("LinkedIn login completed without manual intervention.")
        except Exception:
            logger.warning("Waiting for manual CAPTCHA/2FA completion.")
            await self.page.wait_for_url("**/feed/**", timeout=180000)

        await self.save_cookies()

    async def ensure_english_ui(self) -> None:
        if self.page is None:
            raise RuntimeError("Browser page is not initialized.")
        language = await self.page.evaluate(
            "document.documentElement.lang || navigator.language || ''"
        )
        language = (language or "").lower()
        if not language.startswith("en"):
            raise RuntimeError(
                f"LinkedIn must be set to English for this agent. Detected language: {language or 'unknown'}."
            )

    async def human_delay(self, min_seconds: float = 1.0, max_seconds: float = 3.0) -> None:
        await asyncio.sleep(random.uniform(min_seconds, max_seconds))

    async def human_type(self, locator, text: str) -> None:
        await locator.click()
        await locator.press_sequentially(text, delay=random.randint(45, 120))
        if random.random() < 0.2:
            await asyncio.sleep(random.uniform(0.2, 0.7))

    async def human_scroll(self, direction: str = "down", amount: int | None = None) -> None:
        if self.page is None:
            return
        amount = amount or random.randint(250, 650)
        delta = amount if direction == "down" else -amount
        await self.page.mouse.wheel(0, delta)
        await self.human_delay(0.4, 1.2)

    async def random_mouse_movement(self) -> None:
        if self.page is None:
            return
        x = random.randint(100, self.settings.viewport_width - 100)
        y = random.randint(100, self.settings.viewport_height - 100)
        await self.page.mouse.move(x, y)
        await self.human_delay(0.1, 0.3)

    async def capture_debug_artifacts(self, label: str) -> dict[str, str]:
        if self.page is None:
            return {}
        timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        safe_label = _slugify(label)
        screenshot_path = self.settings.screenshots_dir / f"{timestamp}-{safe_label}.png"
        html_path = self.settings.html_dir / f"{timestamp}-{safe_label}.html"
        await self.page.screenshot(path=str(screenshot_path), full_page=True)
        html_path.write_text(await self.page.content(), encoding="utf-8")
        return {
            "screenshot": str(screenshot_path),
            "html": str(html_path),
        }

    async def close(self) -> None:
        try:
            await self.save_cookies()
        finally:
            if self.context is not None:
                await self.context.close()
            if self.browser is not None:
                await self.browser.close()
            if self.playwright is not None:
                await self.playwright.stop()

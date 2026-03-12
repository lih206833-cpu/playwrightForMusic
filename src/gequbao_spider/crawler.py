from __future__ import annotations

import asyncio
import base64
import binascii
import logging
import random
import re
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, TypeVar
from urllib.parse import urljoin

from playwright.async_api import (
    Browser,
    BrowserContext,
    Locator,
    Page,
    TimeoutError as PlaywrightTimeoutError,
    async_playwright,
)
from tenacity import AsyncRetrying, stop_after_attempt, wait_exponential

from gequbao_spider.downloader import (
    build_target_path,
    sanitize_filename,
    save_playwright_download_async,
    save_via_api_request_async,
)
from gequbao_spider.keywords import load_keywords
from gequbao_spider.models import DownloadResult, DownloadStatus, SpiderTaskConfig

T = TypeVar("T")
R = TypeVar("R")


@dataclass(slots=True)
class SongTask:
    task_id: int
    keyword: str
    music_url: str


async def run_with_concurrency_limit(
    items: list[T],
    concurrency: int,
    worker: Callable[[T, int], Awaitable[R]],
) -> list[R]:
    if not items:
        return []

    semaphore = asyncio.Semaphore(concurrency)
    slot_pool: asyncio.Queue[int] = asyncio.Queue()
    for slot in range(1, concurrency + 1):
        slot_pool.put_nowait(slot)

    async def run_item(item: T) -> R:
        async with semaphore:
            slot = await slot_pool.get()
            try:
                return await worker(item, slot)
            finally:
                slot_pool.put_nowait(slot)

    return await asyncio.gather(*(run_item(item) for item in items))


class GequbaoCrawler:
    BASE_URL = "https://www.gequbao.com/"

    SEARCH_INPUT_SELECTORS = [
        "input[name='keyword']",
        "input[name='wd']",
        "input[type='search']",
        "input[type='text']",
    ]

    SEARCH_BUTTON_SELECTORS = [
        "button:has-text('\u641c\u7d22')",
        "button[type='submit']",
        "input[type='submit']",
    ]

    RESULT_LINK_SELECTOR = "a[href*='/music/']"

    DOWNLOAD_SELECTORS = [
        "a:has-text('\u4e0b\u8f7d\u6b4c\u66f2')",
        "a:has-text('\u4e0b\u8f7d')",
        "button:has-text('\u4e0b\u8f7d\u6b4c\u66f2')",
        "a[href*='download']",
        "a[download]",
    ]

    def __init__(self, config: SpiderTaskConfig, logger: logging.Logger | None = None) -> None:
        self.config = config
        self.logger = logger or logging.getLogger("gequbao_spider")

    def run(self) -> list[DownloadResult]:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self.run_async())
        raise RuntimeError("run() cannot be called from an active event loop; use run_async() instead")

    async def run_async(self) -> list[DownloadResult]:
        keywords = self._resolve_keywords()
        self.logger.info("Resolved %s keyword(s) for this run", len(keywords))

        with_precheck_failures: list[DownloadResult] = []

        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=self.config.headless)
            try:
                song_tasks, precheck_failures = await self._collect_song_tasks(browser, keywords)
                with_precheck_failures.extend(precheck_failures)

                if not song_tasks:
                    return with_precheck_failures

                self.logger.info(
                    "Expanded to %s song task(s), queue_concurrency=%s",
                    len(song_tasks),
                    self.config.queue_concurrency,
                )

                results = await run_with_concurrency_limit(
                    song_tasks,
                    self.config.queue_concurrency,
                    lambda song_task, slot: self._process_song_task(browser, song_task, slot),
                )
                with_precheck_failures.extend(results)
            finally:
                await browser.close()

        return with_precheck_failures

    def _resolve_keywords(self) -> list[str]:
        seed_keyword = None if self.config.keywords_file else self.config.keyword
        return load_keywords(seed_keyword, self.config.keywords_file)

    async def _collect_song_tasks(
        self,
        browser: Browser,
        keywords: list[str],
    ) -> tuple[list[SongTask], list[DownloadResult]]:
        tasks: list[SongTask] = []
        failures: list[DownloadResult] = []
        next_task_id = 1

        context = await browser.new_context(accept_downloads=False)
        page = await context.new_page()
        page.set_default_timeout(self.config.timeout_ms)

        try:
            for keyword in keywords:
                try:
                    await self._run_with_retry(
                        f"search flow [{keyword}]",
                        lambda kw=keyword: self._search_from_home(page, kw),
                    )
                    music_links = await self._collect_music_links(page, self.config.limit)
                except Exception as exc:
                    self.logger.exception("Search/collect failed for keyword=%s", keyword)
                    failures.append(
                        DownloadResult(
                            keyword=keyword,
                            title="unknown",
                            music_url="",
                            status=DownloadStatus.FAILED,
                            error=f"search failed: {exc}",
                        )
                    )
                    continue

                for music_url in music_links:
                    tasks.append(SongTask(task_id=next_task_id, keyword=keyword, music_url=music_url))
                    next_task_id += 1
        finally:
            await context.close()

        return tasks, failures

    async def _process_song_task(
        self,
        browser: Browser,
        song_task: SongTask,
        worker_slot: int,
    ) -> DownloadResult:
        context = await browser.new_context(accept_downloads=True)
        page = await context.new_page()
        page.set_default_timeout(self.config.timeout_ms)

        self.logger.info(
            "task_id=%s keyword=%s slot=%s status=QUEUING music_url=%s",
            song_task.task_id,
            song_task.keyword,
            worker_slot,
            song_task.music_url,
        )

        try:
            return await self._run_with_retry(
                f"process task_id={song_task.task_id}",
                lambda: self._process_single_music(page, context, song_task, worker_slot),
            )
        except Exception as exc:
            self.logger.exception(
                "task_id=%s keyword=%s slot=%s status=FAILED error=%s",
                song_task.task_id,
                song_task.keyword,
                worker_slot,
                exc,
            )
            return DownloadResult(
                keyword=song_task.keyword,
                title="unknown",
                music_url=song_task.music_url,
                status=DownloadStatus.FAILED,
                error=str(exc),
            )
        finally:
            await context.close()

    async def _run_with_retry(
        self,
        step_name: str,
        action: Callable[[], Awaitable[T]],
    ) -> T:
        retrying = AsyncRetrying(
            stop=stop_after_attempt(self.config.retries),
            wait=wait_exponential(multiplier=1, min=1, max=8),
            reraise=True,
        )
        async for attempt in retrying:
            with attempt:
                attempt_no = attempt.retry_state.attempt_number
                self.logger.info("Step '%s' attempt %s/%s", step_name, attempt_no, self.config.retries)
                return await action()
        raise RuntimeError(f"retry loop exhausted for step: {step_name}")

    async def _search_from_home(self, page: Page, keyword: str) -> None:
        await page.goto(self.BASE_URL, wait_until="domcontentloaded")
        await page.wait_for_load_state("networkidle")

        input_locator = await self._first_visible_locator(page, self.SEARCH_INPUT_SELECTORS)
        if input_locator is None:
            raise RuntimeError("search input not found on home page")

        await input_locator.fill(keyword)
        await input_locator.press("Enter")

        try:
            await page.wait_for_url("**/s/**", timeout=self.config.timeout_ms)
        except PlaywrightTimeoutError:
            button_locator = await self._first_visible_locator(page, self.SEARCH_BUTTON_SELECTORS)
            if button_locator is None:
                raise RuntimeError("search button not found and Enter did not trigger navigation")
            await button_locator.click()
            await page.wait_for_url("**/s/**", timeout=self.config.timeout_ms)

        await page.wait_for_load_state("networkidle")

    async def _collect_music_links(self, page: Page, limit: int) -> list[str]:
        locator = page.locator(self.RESULT_LINK_SELECTOR)
        count = await locator.count()

        links: list[str] = []
        seen: set[str] = set()
        for index in range(count):
            href = await locator.nth(index).get_attribute("href")
            if not href:
                continue
            absolute_url = urljoin(page.url, href)
            if "/music/" not in absolute_url or absolute_url in seen:
                continue
            seen.add(absolute_url)
            links.append(absolute_url)
            if len(links) >= limit:
                break

        if not links:
            raise RuntimeError("no music links found from search page")

        self.logger.info("Collected %s music link(s)", len(links))
        return links

    async def _process_single_music(
        self,
        page: Page,
        context: BrowserContext,
        song_task: SongTask,
        worker_slot: int,
    ) -> DownloadResult:
        await page.goto(song_task.music_url, wait_until="domcontentloaded")
        await page.wait_for_load_state("networkidle")

        title = await self._extract_title(page, song_task.music_url)
        download_locator = await self._first_visible_locator(page, self.DOWNLOAD_SELECTORS)
        if download_locator is None:
            return DownloadResult(
                keyword=song_task.keyword,
                title=title,
                music_url=song_task.music_url,
                status=DownloadStatus.FAILED,
                error="download button not found",
            )

        download_href = await self._resolve_download_href(page, download_locator)
        if self.config.dry_run:
            return DownloadResult(
                keyword=song_task.keyword,
                title=title,
                music_url=song_task.music_url,
                download_url=download_href,
                status=DownloadStatus.SKIPPED,
                error="dry-run enabled",
            )

        jitter = random.uniform(self.config.jitter_min_s, self.config.jitter_max_s)
        if jitter > 0:
            self.logger.info(
                "task_id=%s keyword=%s slot=%s jitter_seconds=%.2f before click",
                song_task.task_id,
                song_task.keyword,
                worker_slot,
                jitter,
            )
            await asyncio.sleep(jitter)

        keyword_dir = self.config.out_dir / sanitize_filename(song_task.keyword, max_length=80)

        try:
            async with page.expect_download(timeout=self.config.timeout_ms) as download_info:
                await download_locator.click()
            download = await download_info.value
            target_path = build_target_path(
                keyword_dir,
                title=title,
                suggested_filename=download.suggested_filename,
                download_url=download.url,
            )
            saved_path = await save_playwright_download_async(download, target_path)
            self.logger.info(
                "task_id=%s keyword=%s slot=%s status=DONE method=expect_download",
                song_task.task_id,
                song_task.keyword,
                worker_slot,
            )
            return DownloadResult(
                keyword=song_task.keyword,
                title=title,
                music_url=song_task.music_url,
                download_url=download.url,
                file_path=saved_path,
                status=DownloadStatus.SUCCESS,
            )
        except Exception as click_error:
            self.logger.warning(
                "task_id=%s keyword=%s slot=%s direct download capture failed: %s",
                song_task.task_id,
                song_task.keyword,
                worker_slot,
                click_error,
            )

        modal_direct_link, queue_wait_seconds = await self._wait_for_modal_direct_link(
            page,
            wait_timeout_ms=self.config.queue_timeout_ms,
        )
        if modal_direct_link:
            download_href = modal_direct_link
            self.logger.info(
                "task_id=%s keyword=%s slot=%s status=READY queue_wait_seconds=%.2f",
                song_task.task_id,
                song_task.keyword,
                worker_slot,
                queue_wait_seconds,
            )

        if not download_href:
            return DownloadResult(
                keyword=song_task.keyword,
                title=title,
                music_url=song_task.music_url,
                status=DownloadStatus.FAILED,
                error="download capture failed and no fallback href available",
            )

        try:
            self.logger.info(
                "task_id=%s keyword=%s slot=%s status=DOWNLOADING",
                song_task.task_id,
                song_task.keyword,
                worker_slot,
            )
            target_path = build_target_path(keyword_dir, title=title, download_url=download_href)
            saved_path = await save_via_api_request_async(
                context.request,
                download_url=download_href,
                target_path=target_path,
                timeout_ms=self.config.timeout_ms,
            )
            self.logger.info(
                "task_id=%s keyword=%s slot=%s status=DONE queue_wait_seconds=%.2f",
                song_task.task_id,
                song_task.keyword,
                worker_slot,
                queue_wait_seconds,
            )
            return DownloadResult(
                keyword=song_task.keyword,
                title=title,
                music_url=song_task.music_url,
                download_url=download_href,
                file_path=saved_path,
                status=DownloadStatus.SUCCESS,
            )
        except Exception as fallback_error:
            self.logger.warning(
                "task_id=%s keyword=%s slot=%s status=FAILED queue_wait_seconds=%.2f error=%s",
                song_task.task_id,
                song_task.keyword,
                worker_slot,
                queue_wait_seconds,
                fallback_error,
            )
            return DownloadResult(
                keyword=song_task.keyword,
                title=title,
                music_url=song_task.music_url,
                download_url=download_href,
                status=DownloadStatus.FAILED,
                error=f"fallback failed: {fallback_error}",
            )

    async def _wait_for_modal_direct_link(
        self,
        page: Page,
        wait_timeout_ms: int,
    ) -> tuple[str | None, float]:
        self.logger.info("Waiting for queued direct-link modal (up to %sms)", wait_timeout_ms)
        start = time.monotonic()
        deadline = start + (wait_timeout_ms / 1000.0)

        selectors = [
            ".jconfirm a[href*='.mp3']",
            ".jconfirm a[href*='trackmedia']",
            "a[href*='.mp3']",
        ]

        while time.monotonic() < deadline:
            for selector in selectors:
                locator = page.locator(selector).first
                if await locator.count() < 1:
                    continue

                href = await locator.get_attribute("href")
                if not href:
                    continue

                resolved = self._resolve_candidate_href(page.url, href)
                if resolved and ".mp3" in resolved.lower():
                    return resolved, (time.monotonic() - start)

            await page.wait_for_timeout(int(self.config.poll_interval_s * 1000))

        return None, (time.monotonic() - start)

    @staticmethod
    async def _first_visible_locator(page: Page, selectors: list[str]) -> Locator | None:
        for selector in selectors:
            locator = page.locator(selector).first
            if await locator.count() < 1:
                continue
            try:
                await locator.wait_for(state="visible", timeout=1500)
            except Exception:
                continue
            return locator
        return None

    @staticmethod
    async def _resolve_download_href(page: Page, locator: Locator | None) -> str | None:
        if locator is None:
            return None

        href = await locator.get_attribute("href")
        if not href:
            href = await locator.evaluate(
                """
                element => {
                    const parentAnchor = element.closest('a');
                    return parentAnchor ? parentAnchor.getAttribute('href') : null;
                }
                """
            )

        if not href:
            return None
        return GequbaoCrawler._resolve_candidate_href(page.url, href)

    @staticmethod
    def _resolve_candidate_href(page_url: str, href: str) -> str:
        href = href.strip()
        decoded = GequbaoCrawler._decode_base64_url(href)
        if decoded:
            return decoded
        if href.startswith(("http://", "https://")):
            return href
        if href.startswith("//"):
            return f"https:{href}"
        return urljoin(page_url, href)

    @staticmethod
    def _decode_base64_url(candidate: str) -> str | None:
        # gequbao may place the real download URL as a base64 string in href.
        if not re.fullmatch(r"[A-Za-z0-9_+=/-]+", candidate):
            return None

        padded = candidate + ("=" * (-len(candidate) % 4))
        decoders = (base64.b64decode, base64.urlsafe_b64decode)
        for decoder in decoders:
            try:
                decoded = decoder(padded.encode("utf-8"))
            except (binascii.Error, ValueError):
                continue

            url = decoded.decode("utf-8", errors="ignore").strip()
            if url.startswith(("http://", "https://")):
                return url
        return None

    @staticmethod
    async def _extract_title(page: Page, fallback_url: str) -> str:
        h1 = page.locator("h1").first
        if await h1.count() > 0:
            text = (await h1.text_content() or "").strip()
            if text:
                return text

        page_title = (await page.title() or "").strip()
        if page_title:
            return page_title

        return fallback_url.rstrip("/").split("/")[-1]

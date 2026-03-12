from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from playwright.async_api import APIRequestContext as AsyncAPIRequestContext
from playwright.async_api import Download as AsyncDownload
from playwright.sync_api import APIRequestContext, Download

INVALID_FILENAME_CHARS = re.compile(r"[<>:\"/\\|?*\x00-\x1f]")
WHITESPACE = re.compile(r"\s+")


def sanitize_filename(name: str, max_length: int = 180) -> str:
    cleaned = INVALID_FILENAME_CHARS.sub("_", name)
    cleaned = WHITESPACE.sub(" ", cleaned).strip(" ._")
    if not cleaned:
        cleaned = "audio"
    return cleaned[:max_length]


def ensure_unique_path(path: Path) -> Path:
    if not path.exists():
        return path

    stem = path.stem
    suffix = path.suffix
    parent = path.parent
    index = 1
    while True:
        candidate = parent / f"{stem}_{index}{suffix}"
        if not candidate.exists():
            return candidate
        index += 1


def _extension_from_url(download_url: str | None) -> str:
    if not download_url:
        return ".mp3"
    suffix = Path(urlparse(download_url).path).suffix.lower()
    return suffix if suffix else ".mp3"


def build_target_path(
    base_dir: Path,
    title: str,
    suggested_filename: str | None = None,
    download_url: str | None = None,
) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)

    if suggested_filename:
        suggested_path = Path(suggested_filename)
        stem = sanitize_filename(suggested_path.stem)
        suffix = suggested_path.suffix or _extension_from_url(download_url)
        return ensure_unique_path(base_dir / f"{stem}{suffix}")

    stem = sanitize_filename(title)
    suffix = _extension_from_url(download_url)
    return ensure_unique_path(base_dir / f"{stem}{suffix}")


def save_playwright_download(download: Download, target_path: Path) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    unique_path = ensure_unique_path(target_path)
    download.save_as(str(unique_path))
    return unique_path


async def save_playwright_download_async(download: AsyncDownload, target_path: Path) -> Path:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    unique_path = ensure_unique_path(target_path)
    await download.save_as(str(unique_path))
    return unique_path


def save_via_api_request(
    api_request: APIRequestContext,
    download_url: str,
    target_path: Path,
    timeout_ms: int,
) -> Path:
    response = api_request.get(download_url, timeout=timeout_ms)
    if not response.ok:
        raise RuntimeError(f"fallback download failed: {response.status} {response.status_text}")

    content_type = (response.headers.get("content-type") or "").lower()
    if "text/html" in content_type:
        raise RuntimeError("fallback URL returned HTML page, not a direct media file")

    body = response.body()
    if not body:
        raise RuntimeError("fallback response body is empty")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    unique_path = ensure_unique_path(target_path)
    unique_path.write_bytes(body)
    return unique_path


async def save_via_api_request_async(
    api_request: AsyncAPIRequestContext,
    download_url: str,
    target_path: Path,
    timeout_ms: int,
) -> Path:
    response = await api_request.get(download_url, timeout=timeout_ms)
    if not response.ok:
        raise RuntimeError(f"fallback download failed: {response.status} {response.status_text}")

    content_type = (response.headers.get("content-type") or "").lower()
    if "text/html" in content_type:
        raise RuntimeError("fallback URL returned HTML page, not a direct media file")

    body = await response.body()
    if not body:
        raise RuntimeError("fallback response body is empty")

    target_path.parent.mkdir(parents=True, exist_ok=True)
    unique_path = ensure_unique_path(target_path)
    unique_path.write_bytes(body)
    return unique_path

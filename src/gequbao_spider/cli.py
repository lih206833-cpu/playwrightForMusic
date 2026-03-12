from __future__ import annotations

import logging
from pathlib import Path

import typer

from gequbao_spider.crawler import GequbaoCrawler
from gequbao_spider.keywords import load_keywords
from gequbao_spider.models import DEFAULT_KEYWORD, DownloadStatus, SpiderTaskConfig

app = typer.Typer(help="Gequbao crawler and downloader")


@app.callback()
def root() -> None:
    """CLI root command group."""


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def configure_logger(log_dir: Path, level: str = "INFO") -> logging.Logger:
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("gequbao_spider")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    for handler in list(logger.handlers):
        logger.removeHandler(handler)

    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    file_handler = logging.FileHandler(log_dir / "gequbao.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def write_manifest(manifest_path: Path, results: list) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("a", encoding="utf-8") as handle:
        for result in results:
            handle.write(result.to_manifest_line())
            handle.write("\n")


@app.command()
def run(
    keyword: str | None = typer.Option(None, help="Search keyword"),
    keywords_file: Path | None = typer.Option(
        None,
        help="TXT/CSV file for batch keywords (mutually exclusive with --keyword)",
    ),
    limit: int = typer.Option(1, min=1, max=50, help="Downloads per keyword"),
    out: Path = typer.Option(Path("downloads"), help="Output directory"),
    headless: bool = typer.Option(True, "--headless/--no-headless", help="Run browser headless"),
    timeout: int = typer.Option(20_000, min=1_000, help="Timeout in milliseconds"),
    retries: int = typer.Option(3, min=1, max=10, help="Retry attempts per key step"),
    queue_concurrency: int = typer.Option(2, min=1, max=20, help="Max parallel song tasks"),
    poll_interval: float = typer.Option(1.0, min=0.1, help="Poll interval (seconds)"),
    queue_timeout: int = typer.Option(60_000, min=5_000, help="Queue timeout in milliseconds"),
    jitter_min: float = typer.Option(0.8, min=0.0, help="Min pre-click jitter in seconds"),
    jitter_max: float = typer.Option(2.0, min=0.0, help="Max pre-click jitter in seconds"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Only validate flow, skip file download"),
    log_level: str = typer.Option("INFO", help="Logging level"),
) -> None:
    root_dir = _project_root()
    logger = configure_logger(root_dir / "logs", level=log_level)

    try:
        resolved_keywords = load_keywords(keyword, keywords_file)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    out_dir = out if out.is_absolute() else (root_dir / out)
    config = SpiderTaskConfig(
        keyword=keyword or DEFAULT_KEYWORD,
        keywords_file=keywords_file,
        limit=limit,
        out_dir=out_dir,
        headless=headless,
        timeout_ms=timeout,
        retries=retries,
        queue_concurrency=queue_concurrency,
        poll_interval_s=poll_interval,
        queue_timeout_ms=queue_timeout,
        jitter_min_s=jitter_min,
        jitter_max_s=jitter_max,
        dry_run=dry_run,
    )

    logger.info("Task config: %s", config.model_dump(mode="json"))
    logger.info("Resolved %s keyword(s): %s", len(resolved_keywords), resolved_keywords)

    crawler = GequbaoCrawler(config=config, logger=logger)
    try:
        results = crawler.run()
    except Exception as exc:
        logger.exception("Crawler run failed: %s", exc)
        raise typer.Exit(code=1)

    manifest_path = config.out_dir / "manifest.jsonl"
    write_manifest(manifest_path, results)

    success_count = sum(1 for item in results if item.status == DownloadStatus.SUCCESS)
    skipped_count = sum(1 for item in results if item.status == DownloadStatus.SKIPPED)
    fail_count = sum(1 for item in results if item.status == DownloadStatus.FAILED)
    typer.echo(
        f"done | success={success_count} skipped={skipped_count} failed={fail_count} "
        f"manifest={manifest_path}"
    )

    if success_count == 0 and not dry_run:
        raise typer.Exit(code=1)


def main() -> None:
    app()


if __name__ == "__main__":
    main()

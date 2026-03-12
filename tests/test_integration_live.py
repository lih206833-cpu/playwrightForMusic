import os

import pytest

from gequbao_spider.crawler import GequbaoCrawler
from gequbao_spider.models import DownloadStatus, SpiderTaskConfig


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("RUN_LIVE_TESTS") != "1",
    reason="set RUN_LIVE_TESTS=1 to run live gequbao dry-run smoke test",
)
def test_live_dry_run_flow(tmp_path) -> None:
    config = SpiderTaskConfig(
        keyword="告白气球",
        limit=1,
        out_dir=tmp_path,
        headless=True,
        timeout_ms=30_000,
        retries=2,
        dry_run=True,
    )
    crawler = GequbaoCrawler(config=config)
    results = crawler.run()

    assert len(results) == 1
    assert "/music/" in results[0].music_url
    assert results[0].status in {DownloadStatus.SKIPPED, DownloadStatus.SUCCESS}


@pytest.mark.integration
@pytest.mark.skipif(
    os.getenv("RUN_LIVE_TESTS") != "1",
    reason="set RUN_LIVE_TESTS=1 to run live gequbao batch dry-run smoke test",
)
def test_live_batch_dry_run_flow(tmp_path) -> None:
    keyword_file = tmp_path / "keywords.csv"
    keyword_file.write_text("keyword\n告白气球\n水手\n告白气球\n", encoding="utf-8")

    config = SpiderTaskConfig(
        keyword="告白气球",
        keywords_file=keyword_file,
        limit=1,
        out_dir=tmp_path,
        headless=True,
        timeout_ms=30_000,
        retries=2,
        queue_concurrency=2,
        dry_run=True,
    )
    crawler = GequbaoCrawler(config=config)
    results = crawler.run()

    assert len(results) >= 2
    keyword_set = {item.keyword for item in results}
    assert {"告白气球", "水手"}.issubset(keyword_set)
    assert all(item.status in {DownloadStatus.SKIPPED, DownloadStatus.SUCCESS, DownloadStatus.FAILED} for item in results)

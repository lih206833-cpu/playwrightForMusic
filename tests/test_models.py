import json

import pytest

from gequbao_spider.models import DownloadResult, DownloadStatus, SpiderTaskConfig


def test_task_config_strips_keyword() -> None:
    config = SpiderTaskConfig(keyword="  告白气球  ")
    assert config.keyword == "告白气球"


def test_download_result_success_status_property() -> None:
    result = DownloadResult(
        keyword="告白气球",
        title="告白气球",
        music_url="https://www.gequbao.com/music/1",
        status=DownloadStatus.SUCCESS,
    )
    assert result.is_success is True


def test_manifest_line_serialization() -> None:
    result = DownloadResult(
        keyword="告白气球",
        title="告白气球",
        music_url="https://www.gequbao.com/music/1",
        status=DownloadStatus.SKIPPED,
        error="dry-run enabled",
    )
    payload = json.loads(result.to_manifest_line())
    assert payload["status"] == "skipped"
    assert payload["title"] == "告白气球"


def test_jitter_window_validation() -> None:
    with pytest.raises(ValueError, match="jitter_min_s"):
        SpiderTaskConfig(keyword="告白气球", jitter_min_s=3.0, jitter_max_s=1.0)

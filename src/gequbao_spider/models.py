from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator

DEFAULT_KEYWORD = "\u544a\u767d\u6c14\u7403"


class DownloadStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"


class SpiderTaskConfig(BaseModel):
    keyword: str = Field(default=DEFAULT_KEYWORD, min_length=1)
    limit: int = Field(default=1, ge=1, le=50)
    keywords_file: Path | None = None
    out_dir: Path = Field(default=Path("downloads"))
    headless: bool = True
    timeout_ms: int = Field(default=20_000, ge=1_000)
    retries: int = Field(default=3, ge=1, le=10)
    queue_concurrency: int = Field(default=2, ge=1, le=20)
    poll_interval_s: float = Field(default=1.0, gt=0.0, le=10.0)
    queue_timeout_ms: int = Field(default=60_000, ge=5_000, le=600_000)
    jitter_min_s: float = Field(default=0.8, ge=0.0, le=30.0)
    jitter_max_s: float = Field(default=2.0, ge=0.0, le=60.0)
    dry_run: bool = False

    @field_validator("keyword")
    @classmethod
    def normalize_keyword(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("keyword cannot be empty")
        return normalized

    @model_validator(mode="after")
    def validate_jitter_window(self) -> SpiderTaskConfig:
        if self.jitter_min_s > self.jitter_max_s:
            raise ValueError("jitter_min_s must be <= jitter_max_s")
        return self


class DownloadResult(BaseModel):
    keyword: str
    title: str
    music_url: str
    download_url: str | None = None
    file_path: Path | None = None
    status: DownloadStatus
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def is_success(self) -> bool:
        return self.status == DownloadStatus.SUCCESS

    def to_manifest_line(self) -> str:
        payload = self.model_dump(mode="json")
        return json.dumps(payload, ensure_ascii=False)

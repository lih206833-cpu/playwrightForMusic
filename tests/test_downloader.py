from pathlib import Path

import pytest

from gequbao_spider.downloader import (
    build_target_path,
    ensure_unique_path,
    sanitize_filename,
    save_via_api_request,
)


def test_sanitize_filename_removes_invalid_chars() -> None:
    original = 'a<>:"/\\|?*b\t\n'
    cleaned = sanitize_filename(original)
    assert cleaned == "a_________b"


def test_ensure_unique_path_generates_incremental_suffix(tmp_path: Path) -> None:
    target = tmp_path / "song.mp3"
    target.write_text("x", encoding="utf-8")
    unique = ensure_unique_path(target)
    assert unique.name == "song_1.mp3"


def test_build_target_path_uses_extension_from_url(tmp_path: Path) -> None:
    built = build_target_path(
        base_dir=tmp_path,
        title="告白气球",
        suggested_filename=None,
        download_url="https://example.com/test-track.wav",
    )
    assert built.suffix == ".wav"


class _FakeResponse:
    def __init__(self, content_type: str, body: bytes, ok: bool = True) -> None:
        self.headers = {"content-type": content_type}
        self._body = body
        self.ok = ok
        self.status = 200
        self.status_text = "OK"

    def body(self) -> bytes:
        return self._body


class _FakeRequest:
    def __init__(self, response: _FakeResponse) -> None:
        self.response = response

    def get(self, *_args, **_kwargs) -> _FakeResponse:
        return self.response


def test_save_via_api_request_rejects_html(tmp_path: Path) -> None:
    request = _FakeRequest(_FakeResponse("text/html; charset=utf-8", b"<html>no</html>"))
    with pytest.raises(RuntimeError, match="HTML page"):
        save_via_api_request(request, "https://example.com/x", tmp_path / "x.mp3", 1000)

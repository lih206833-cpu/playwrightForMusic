from gequbao_spider.crawler import GequbaoCrawler


def test_decode_base64_url_success() -> None:
    encoded = "aHR0cHM6Ly9wYW4ucXVhcmsuY24vcy82MGQxODVhY2QyYTc="
    decoded = GequbaoCrawler._decode_base64_url(encoded)
    assert decoded == "https://pan.quark.cn/s/60d185acd2a7"


def test_decode_base64_url_non_base64_returns_none() -> None:
    decoded = GequbaoCrawler._decode_base64_url("/music/4195")
    assert decoded is None

from pathlib import Path

import pytest

from gequbao_spider.keywords import load_keywords


def test_load_keywords_from_txt_dedupes_preserve_order(tmp_path: Path) -> None:
    keyword_file = tmp_path / "keywords.txt"
    keyword_file.write_text(
        "\n".join(
            [
                "# comment line",
                "告白气球",
                "  ",
                "水手",
                "告白气球",
                "shuishou",
                "ShuiShou",
            ]
        ),
        encoding="utf-8",
    )

    items = load_keywords(keyword=None, keywords_file=keyword_file)
    assert items == ["告白气球", "水手", "shuishou"]


def test_load_keywords_from_csv_skips_keyword_header(tmp_path: Path) -> None:
    keyword_file = tmp_path / "keywords.csv"
    keyword_file.write_text("keyword\n告白气球\n水手\n", encoding="utf-8")

    items = load_keywords(keyword=None, keywords_file=keyword_file)
    assert items == ["告白气球", "水手"]


def test_load_keywords_validates_input_shape(tmp_path: Path) -> None:
    keyword_file = tmp_path / "keywords.txt"
    keyword_file.write_text("告白气球\n", encoding="utf-8")

    with pytest.raises(ValueError, match="mutually exclusive"):
        load_keywords(keyword="告白气球", keywords_file=keyword_file)

    with pytest.raises(ValueError, match="must be provided"):
        load_keywords(keyword=None, keywords_file=None)

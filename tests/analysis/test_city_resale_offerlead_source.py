import pytest

from scripts.analysis.run_city_resale_offerlead_source import HEADER, TITLE, extract


def test_repeated_headers_and_separate_title_page():
    pages = [
        "2026年01月百城二手房市场月报",
        TITLE,
        HEADER * 2 + "\n北京\n45000\n-3.20%\n",
        "武汉\n10000\n0.1%\n",
    ]
    assert extract(pages, "2026-01", {"北京", "武汉"}) == {
        "北京": (3, "45000", "-3.20"),
        "武汉": (4, "10000", "0.1"),
    }
    with pytest.raises(ValueError, match="cover"):
        extract(pages, "2026-02", {"武汉"})
    pages[-1] += "北京\n45000\n-3.20%\n"
    with pytest.raises(ValueError, match="unmatched asking row"):
        extract(pages, "2026-01", {"北京"})


def test_wrong_label_excluded():
    with pytest.raises(ValueError, match="price headings"):
        extract(
            [
                "2025年1月百城二手房市场月报",
                TITLE + "城市等级城市热度同比" * 2,
                "北京\n44000\n1%",
            ],
            "2025-01",
            {"北京"},
        )

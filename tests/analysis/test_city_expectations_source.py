import pytest

from scripts.analysis import city_expectations_source as src

TITLE = "2024年第三季度城镇储户问卷调查报告"
TEXT = (
    TITLE
    + "对下季房价,10.3%的居民预期“上涨”,53.2%的居民预期“基本不变”,23.6%的居民预期“下降”,12.9%的居民“看不准”。"
)
PAGE = f'<title>{TITLE}</title>2025-03-21 19:00:05<a href="/diaochatongjisi/a.pdf">报告</a>'


def test_next_quarter_shares_not_consumer_prices():
    expected = {"up": 103, "flat": 532, "down": 236, "unsure": 129}
    assert src.extract(TITLE + "对下季物价,11.2%" + TEXT, "2024Q3", "") == expected
    assert len(src.QUARTERS) == 49
    assert src.quarter("2014年第1季度城镇储户问卷调查报告") == "2014Q1"


@pytest.mark.parametrize(
    "text",
    [
        TEXT + TEXT,
        TEXT.replace("10.3", "11"),
        TEXT.replace("23.6", "23.60"),
        TEXT.replace("房价", "物价"),
        TEXT.replace("第三", "第二"),
        TEXT.replace("城镇储户", "北京市城镇储户"),
    ],
)
def test_reject_malformed(text):
    with pytest.raises(ValueError):
        src.extract(text, "2024Q3", "")


def test_late_release_not_backdated():
    url, stamp = src.attachment(PAGE.encode(), "2024Q3", "2025-03-21")
    assert url == "https://www.pbc.gov.cn/diaochatongjisi/a.pdf"
    upper = PAGE.replace(".pdf", ".PDF")
    assert src.attachment(upper.encode(), "2024Q3", "2025-03-21")[0].endswith(".PDF")
    assert stamp.isoformat() == "2025-03-21T19:00:05+08:00"
    with pytest.raises(ValueError, match="release time"):
        src.attachment(PAGE.encode(), "2024Q3", "2024-09-30")


@pytest.mark.parametrize(
    "href",
    [
        "//example.org/a.pdf",
        "/diaochatongjisi/../a.pdf",
        "/other/a.pdf",
        "/diaochatongjisi/b.pdf?x",
    ],
)
def test_off_directory_attachment(href):
    with pytest.raises(ValueError, match="attachment"):
        src.attachment(
            PAGE.replace("/diaochatongjisi/a.pdf", href).encode(),
            "2024Q3",
            "2025-03-21",
        )


@pytest.mark.parametrize("k", ["2014Q3", "2015Q1"])
def test_visual_transcription_requires_exact_bytes(k):
    with pytest.raises(ValueError, match="visually"):
        src.decode(b"wrong", k)

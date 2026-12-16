from hashlib import sha256

import pytest

from scripts.analysis.city_liquidity_source import PERIOD, extract

HTML = """<h2>2024年9月金融统计数据报告</h2>2024-10-13 12:00:00
一、广义货币增长7% 9月末，广义货币（M2）余额300万亿元，同比增长7%。
狭义货币（M<sub>1</sub>）余额62.4万亿元，同比下降7.2%。
按新口径回溯后，M1增速为3%。"""


def parse(text):
    raw = text.encode()
    return extract(
        raw,
        {
            "snapshot_sha256": sha256(raw).hexdigest(),
            "observation_month": "2024-09",
            "published_at": "2024-10-13T12:00:00+08:00",
        },
    )


def test_primary_level_yoy_not_level_or_back_series():
    rows = parse(HTML)
    assert rows["m1"] == {"text": "下降7.2%", "tenths_pp": -72, "step_tenths_pp": 1}
    assert rows["m2"] == {"text": "增长7%", "tenths_pp": 70, "step_tenths_pp": 10}
    assert len(PERIOD) == 185 and (PERIOD[0], PERIOD[-1]) == ("2011-06", "2026-10")


def test_flat_clause_must_match_zero():
    s = HTML.replace("同比下降7.2%", "与上年同期持平，同比增长0%")
    assert parse(s)["m1"]["tenths_pp"] == 0
    with pytest.raises(ValueError, match="flat"):
        parse(s.replace("增长0%", "增长1%"))


@pytest.mark.parametrize(
    "old,new",
    [
        ("9月末", "年末"),
        ("9月末", "19月末"),
        ("2024年", "2025年"),
        ("12:00:00", "16:00:00"),
        ("同比下降", "环比下降"),
        ("300万亿元", "300亿元"),
        ("7.2%", "7.2个百分点"),
        ("7.2%", "7.21%"),
        ("M2", "M1"),
        ("7.2%", "7.2%。狭义货币(M1)余额100万亿元，同比增长3%"),
    ],
)
def test_bad_row_cannot_silently_substitute_a_back_series(old, new):
    with pytest.raises(ValueError):
        parse(HTML.replace(old, new))


def test_changed_input_fails_before_parse():
    with pytest.raises(ValueError, match="changed release"):
        extract(
            HTML.encode(), {"observation_month": "2024-09", "snapshot_sha256": "0" * 64}
        )

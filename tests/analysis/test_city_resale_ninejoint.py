"""New-home prints must describe the same week; horizons are for scoring only."""

from datetime import date

import pytest

from scripts.analysis.city_resale_ninejoint import confirmation, decide, summarize
from scripts.analysis.city_resale_ninejoint_source import extract


def test_new_home_is_not_cumulative_or_merely_an_untyped_city_total():
    tag = {"year": 2021, "week": 10}
    body = "2021年第10周，全国32城成交面积56万平米，同比下降5%，环比增加1%；累计同比增加8%。"
    assert extract(body, tag) == {"skip": "unconfirmed"}
    assert extract("新房：" + body, tag) == {"scope": "32城", "area": 56, "yoy_pct": -5}
    assert "skip" in extract("新房：" + body.replace("，同比", "，累计同比"), tag)
    assert "skip" in extract(body * 2, tag)
    with pytest.raises(ValueError, match="different observation week"):
        extract("新房：" + body.replace("第10", "第11"), tag)


def test_changes_in_scope_and_zeros_do_not_confirm():
    a = {"scope": "64城商品住宅", "yoy_pct": 5}
    assert confirmation([a] * 3, 1) == "missing"
    assert confirmation([a] * 3 + [{"skip": "unconfirmed"}], 1) == "missing"
    assert confirmation([a] * 3 + [dict(a, scope="68城商品住宅")], 1) == "missing"
    assert confirmation([a] * 3 + [dict(a, yoy_pct=0)], 1) == "no"


@pytest.mark.parametrize("move", [1, -1])
def test_local_and_national_are_separate(move):
    wave = {"ids": list("1234"), "sign": move}
    pools = {"joint": ["a", "b"], "market16": ["c"]}
    calls = {"a": -move, "b": -move, "c": 0}
    ticks = {k: [1000 - 2 * move, 1000 - move, 1000] for k in calls}
    ticks["a"][-1] += move
    news = {k: {"scope": "32城", "yoy_pct": move} for k in wave["ids"]}
    rows = decide(calls, ticks, pools, wave, news)
    assert {k: r["actions"] for k, r in rows.items()} == {"a": "PBCD", "b": "BD"}
    news["4"]["yoy_pct"] = -move
    rows = decide(calls, ticks, pools, wave, news)
    assert rows["a"]["actions"] == "CD" and rows["b"]["actions"] == "D"
    ticks["c"] = [1000] * 3
    assert not decide(calls, ticks, pools, wave, news)


def test_post_issue_price_path_does_not_count_zero_as_confirmation():
    row = {"origin": "2021-01-12", "city": "a", "net": 1, "move": 1, "delta": -1.0}
    cal = {
        date(2021, i, 1): (None, {"a": 1001 if i == 2 else 1000}) for i in range(2, 8)
    }
    result = summarize([row], cal)
    assert result["early"] == result["faded"] == 1
    assert result["late"] == result["drop"] == 0

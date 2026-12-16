from datetime import date

import pytest

from scripts.analysis.city_resale_fiscpool import decide, evidence, votes
from scripts.analysis.run_city_resale_fiscpool_source import parse


def test_distinguish_flow_and_ytd_keep_negative():
    pair = "人民币存款增加1万亿元。其中,住户存款增加200亿元,非金融企业存款增加100亿元,财政性存款减少20亿元,非银行业金融机构存款增加1.20万亿元。"
    text = "2月份" + pair + "前两个月," + pair.replace("减少20", "增加30")
    e = parse(text, "2018-02")
    assert e["F"]["monthly"]["flow_yi"] == -20 and e["F"]["ytd"]["flow_yi"] == 30
    assert e["B"]["monthly"]["tick_yi"] == 100
    with pytest.raises(ValueError):
        parse(text.replace("前两个月", "前四个月"), "2018-02")
    with pytest.raises(ValueError):
        parse(text + "非银行业金融机构存款增加8亿元。", "2018-02")


def test_unreported_is_not_zero():
    text = "当月人民币存款增加1万亿元。其中,住户存款增加200亿元,非金融企业存款增加100亿元,财政性存款减少20亿元。"
    assert parse(text, "2014-01")["B"] == {}
    with pytest.raises(ValueError):
        parse(text, "2015-01")
    assert not any(votes(-1, 0, 1).values())


def test_same_day_is_not_visible_and_old_period_is_rejected():
    cal: dict[date, tuple[date, dict]] = {date(2021, 1, 1): (date(2021, 2, 12), {})}
    panels = dict.fromkeys("FBC", cal)
    assert evidence(panels, "2021-02-12")["month"] is None
    assert evidence(panels, "2021-02-13")["month"] == "2021-01"
    assert not any(evidence(panels, "2021-05-01")["votes"].values())


@pytest.mark.parametrize("s", [-1, 1])
def test_mirrored_warning_only_changes_strictly_weak_majority(s):
    calls = {"a": s, "b": 2 * s, "c": 3 * s, "d": -s, "e": 0}
    out, meta = decide(calls, dict.fromkeys(calls, 1000), votes(s, s, -s))
    assert meta["majority"] == s and out["a"]["P"] == -s / 2
    assert out["a"]["X"] == s and out["b"]["A"] == -s
    for k in "bcde":
        assert out[k]["P"] == calls[k]
    assert votes(s, -s, -s)["P"] == 0


def test_tied_market_does_not_move():
    calls = {"a": 1, "b": -2, "c": 0}
    out, meta = decide(calls, {}, votes(1, 1, -1))
    assert meta["majority"] == 0
    assert all(set(out[k].values()) == {x} for k, x in calls.items())

from datetime import date

import pytest

from scripts.analysis.city_resale_fxbook import audit, flags, move, parse, signal

BODY = (
    "本外币贷款余额58.91万亿元,人民币贷款余额55.53万亿元,外币贷款余额5361亿美元。"
    "本外币存款余额81.96万亿元,人民币存款余额80.13万亿元,外币存款余额2899亿美元。"
)
NARROW = "对实体经济发放的人民币贷款余额为267.03万亿元。"


def test_reconcile_both_accounts_without_using_reported_rate():
    base = parse(BODY, "2012-01")
    other = parse(NARROW + BODY + "人民币汇率为1美元兑6.3100元人民币", "2025-09")
    assert base["fx"] == other["fx"] and base["gap"] == ["2461", "2463"]
    assert other["reported"] == "6.3100"
    with pytest.raises(ValueError, match="outside"):
        parse(BODY + "人民币汇率为1美元兑6.5000元人民币", "2012-01")
    with pytest.raises(ValueError, match="disjoint"):
        parse(BODY.replace("81.96", "82.96"), "2012-01")


@pytest.mark.parametrize(
    "bad", [BODY + BODY, NARROW + BODY, BODY.replace("亿美元", "亿元")]
)
def test_exclude_unmatched_balances(bad):
    with pytest.raises(ValueError):
        parse(bad, "2024-01")


def test_precision_and_same_day_are_not_signals():
    assert move(["3", "7"], ["1", "3"]) == 0
    book = {
        date(2024, m, 1): {"day": day, "fx": [a, a], "gap": [b, b]}
        for m, day, a, b in (
            (1, "2024-02-15", 7, 3),
            (4, "2024-05-15", 6, 2),
            (7, "2024-08-15", 7, 1),
        )
    }
    t = date(2024, 8, 1)
    assert signal(book, "2024-08-15", t) == {"skip": "stale"}
    q = signal(book, "2024-08-16", t)
    assert flags(1, 999, q) == "PABCD"
    assert flags(1, 1000, q) == "C"
    assert flags(-1, 999, q) == flags(0, 999, q) == ""
    book[date(2024, 1, 1)]["day"] = "2024-08-16"
    assert signal(book, "2024-08-16", t) == {"skip": "incomplete"}


def test_only_first_per_city_report():
    q = {"currency": 1, "balance": 1, "month": "2021-03"}
    c = {"forecast_sign": {"J": -1}, "tick": 1001, "flags": "PABC"}
    seq = [
        {"plans": q, "cities": {"k": {**c, "observed_sign": y}}, "origin": str(y)}
        for y in (1, -1)
    ]
    info = audit(seq, ["k"])
    assert info["first"] == {"n": 1, "net": 1}
    assert info["up"] == {"n": 2, "net": 0}

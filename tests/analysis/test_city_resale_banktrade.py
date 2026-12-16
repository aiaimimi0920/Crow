import json
from datetime import date

import pytest

from scripts.analysis.city_equity_source import COLUMNS
from scripts.analysis.city_resale_banktrade import count, flags, snapshot, stronger
from scripts.analysis.city_resale_banktrade_source import (
    BANK,
    LAUNCH,
    compare,
    market,
    parse,
)


def test_frozen_sources():
    dates, data, idx, taken = market()
    assert len(idx) == 9 and taken == "2026-12-15T14:38:05.982714+08:00"
    assert dates[0] == LAUNCH and len(dates) == 2753
    assert snapshot(dates, data, str(dates[63])) == {"skip": "history"}
    a = snapshot(dates, data, str(dates[64]))
    assert a["start"] == str(LAUNCH) and a["stop"] == str(dates[63])
    assert snapshot(dates, data, "2016-12-12") == {"skip": "conflict"}
    with pytest.raises(ValueError, match="ended"):
        snapshot(dates, data, "2026-05-01")


@pytest.mark.parametrize("value", [None, 0, -1, "1", True])
def test_bad_amount(value):
    row = ["2015-02-02", 1, 1, 1, 1, 1, 0, "0%", value, 1, None]
    source = {
        "code": 200,
        "total": 1,
        "data": {
            "indexCode": BANK,
            "indexName": "国证银行",
            "item": COLUMNS,
            "data": [row],
        },
    }
    with pytest.raises(ValueError, match="turnover"):
        parse(json.dumps(source), BANK, True)


def test_bad_month():
    d = date(2016, 10, 31)
    f = date(2016, 11, 30)
    with pytest.raises(ValueError, match="turnover"):
        compare(BANK, {d: (1, 1, 1), f: (1, 1, 1)}, {d: (1, 2, 1), f: (2, 1, 1)})


def test_high_shares_not_levels():
    s = [(10, 9, 10), (11, 9, 3), (10, 8, 7), (9, 9, 2)]
    b = [(10, 10, 10), (10, 10, 10), (10, 8, 10), (10, 11, 10)]
    assert count(range(4), s, b) == {
        "amount": -1,
        "volume": -1,
        "all": -1,
        "volume_days": 1,
        "amount_days": 1,
    }
    assert count(range(4), s, s)["volume_days"] == 0


def test_ablation():
    a = {"amount": -1, "volume": 1, "all": -3}
    q = {"bank": a, "property": a}
    assert flags(1, -1, q) == "PABCVW"
    assert flags(1, None, q) == "VW"
    assert flags(1, -1, {**q, "bank": {**a, "amount": 0}}) == "ACW"
    assert flags(0, 0, q) == flags(1, -1, {"skip": "conflict"}) == ""


def test_no_credit_for_tie():
    assert not stronger({"all": {"scores": {a: {"hits": 10} for a in "PABC"}}})

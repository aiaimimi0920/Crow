import json
import os
from datetime import date, timedelta
from pathlib import Path

import pytest

from scripts.analysis.city_resale_broker import decide, shift_test, signal
from scripts.analysis.city_resale_broker_source import ROOT, SHEET, extract, parse


def test_cutoffs_and_suspension():
    days = [str(date(2018, 8, 30) + timedelta(days=i)) for i in range(32)]
    a = {d: [100, 101] for d in days}
    b = {d: [200, 202] for d in days}
    data = {"sz000560": {"cents": a}, "sz002285": {"cents": b}}
    assert signal(data, days, days[21], 0) is None
    b[days[22]] = [200, 203]
    assert signal(data, days, days[22], 0)["relative"] == [0, 0, 0]
    assert signal(data, days, days[30], 7)["relative"] == [0, 0, -1]
    del b[days[12]]
    assert signal(data, days, days[23], 0) is None


def test_membership_and_disagreement():
    q = {"relative": [2, -1, 1], "own": [2, 1, -1]}
    assert decide("北京", -1, 1001, q) == "PBC"
    assert decide("武汉", -1, 1001, q) == "C"
    assert decide("宜昌", -1, 1001, q) == "D"
    assert decide("北京", -1, 1000, q) == ""
    assert decide("北京", 0, 1001, q) == ""
    assert decide("北京", -1, 1001, {**q, "own": [-2, 1, 1]}) == "B"
    assert decide("北京", -1, 1001, {**q, "relative": [2, 1, 0]}) == ""


def test_rotate_with_zero_and_gap():
    assert shift_test([1, None, 0, -1], [[1], [], [2], [-1]]) == {
        "n": 3,
        "mean": [2 / 3],
        "total": 4,
        "at_least": [2],
    }


def test_invalid_quote():
    sym = "sz000560"
    row = ["2020-01-02", "1", "1.03", "1.02", "1", "123"]
    obj = {
        "code": 0,
        "data": {sym: {"qt": {sym: ["", "我爱我家", "000560"]}, "day": [row]}},
    }
    with pytest.raises(ValueError, match="invalid broker session"):
        parse(obj, sym, "day", "2020-01-01", "2020-12-31")


@pytest.mark.skipif(
    not os.getenv("CROW_BROKER_CACHE"), reason="requires broker archive"
)
def test_rebuild_archive():
    assert extract(Path(os.environ["CROW_BROKER_CACHE"])) == json.loads(
        (ROOT / SHEET).read_bytes()
    )

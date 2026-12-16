import json
from datetime import date

import pytest

from scripts.analysis.city_resale_clamp import calls
from scripts.analysis.run_city_resale_clamp import SOURCE, local_day, parse
from src.analysis.six_month.__main__ import ROOT


def reports():
    return json.loads((ROOT / SOURCE).read_bytes())["reports"]


def test_clock_from_link_and_missing_creation():
    rows = reports()
    cities = {e["city"] for r in rows for e in r["events"]}
    sample, excluded = parse(rows, cities)
    assert set(excluded) == {"深圳", "南京", "西安"}
    assert sample["西安"][0]["ready"] == "2021-09-06"
    assert local_day("2021-09-05T00:01:00") == date(2021, 9, 6)
    events = sample["唐山"]
    for day, expected in [
        ("2020-10-12", 1),
        ("2020-10-13", -0.5),
        ("2021-01-12", -0.5),
        ("2021-01-13", 1),
    ]:
        r = calls(1, [1010] * 12, 1, date.fromisoformat(day), events, [], [])
        assert r["p"]["B"] == expected


def test_invalid_provenance():
    r = reports()[0]
    with pytest.raises(ValueError, match="event"):
        parse([r], set())
    with pytest.raises(ValueError, match="duplicate"):
        parse([r, r], {"宁波"})
    with pytest.raises(ValueError, match="late link"):
        parse([{**r, "stamp": 1650000000000}], {"宁波"})


def test_separate_signals_and_combination():
    event = {"sign": -1, "effective": None, "ready": "2020-10-10"}
    args = (1, [1020] * 6 + [1010] * 6, 1, date(2020, 11, 1))
    for j, wanted in enumerate(("BDAFM", "OM", "X")):
        groups = [[event] if i == j else [] for i in range(3)]
        p = calls(*args, *groups)["p"]
        assert {k for k, v in p.items() if v == -0.5} == set(wanted)
    with pytest.raises(ValueError, match="overlapping"):
        calls(*args, [event], [event], [])


def test_not_aligned_and_exact_threshold():
    events = [{"sign": -1, "effective": None, "ready": "2020-10-10"}]

    def judge(n, tick):
        return calls(
            n, [tick] * 12, 1010**12 - 1000**12, date(2020, 11, 1), events, [], []
        )

    assert judge(-1, 990)["reason"] == "same_or_flat"
    assert judge(1, 990)["reason"] == "not_aligned"
    r = judge(1, 1010)
    assert r["reason"] == "below_limit"
    assert r["p"]["B"] == 1 and r["p"]["F"] == -0.5
    assert judge(1, 1011)["reason"] == "trigger"
